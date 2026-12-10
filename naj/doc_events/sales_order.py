import json

import frappe
from erpnext.buying.utils import get_qty_to_order
from erpnext.selling.doctype.sales_order.sales_order import (
	CROSS_PARTY_FIELD_NO_MAP,
	_get_bin_details,
	get_requested_item_qty,
	is_product_bundle,
	make_delivery_note as _erpnext_make_delivery_note,
	make_project,
	set_delivery_date,
)
from erpnext.setup.doctype.item_group.item_group import get_item_group_defaults
from erpnext.setup.utils import get_exchange_rate
from erpnext.stock.doctype.item.item import get_item_defaults
from erpnext.stock.get_item_details import ItemDetailsCtx, get_price_list_rate
from frappe import _
from frappe.model.mapper import get_mapped_doc
from frappe.utils import flt, getdate, nowdate

from naj.utils import (
	get_dn_scope_item_fieldname,
	get_mr_scope_item_fieldname,
	get_scope_conversion_factor,
)


def on_submit(doc, method=None):
	"""Create and link a Project and Initial Baseline Project Budget when a Sales Order is submitted."""
	from naj.naj.doctype.project_budget.project_budget import (
		create_initial_project_budget_from_sales_order,
	)

	if not doc.project and not frappe.db.exists("Project", {"sales_order": doc.name}):
		project = make_project(doc.name)
		project.insert(ignore_permissions=True)
		doc.db_set("project", project.name, update_modified=False)

		frappe.msgprint(
			_("Project {0} created").format(frappe.utils.get_link_to_form("Project", project.name)),
			alert=True,
		)
	elif not doc.project:
		existing_project = frappe.db.get_value("Project", {"sales_order": doc.name}, "name")
		if existing_project:
			doc.db_set("project", existing_project, update_modified=False)

	pb = create_initial_project_budget_from_sales_order(doc)
	if pb:
		frappe.msgprint(
			_("Project Budget {0} created").format(frappe.utils.get_link_to_form("Project Budget", pb.name)),
			alert=True,
		)


def _get_requested_scope_item_qty(sales_order: str, scope_item_field: str | None) -> dict[str, float]:
	"""Return total submitted Material Request stock_qty keyed by Sales Order scope item row name."""
	if not scope_item_field:
		return {}

	rows = frappe.db.sql(
		f"""
		SELECT `{scope_item_field}` AS scope_item, SUM(stock_qty) AS qty
		FROM `tabMaterial Request Item`
		WHERE docstatus = 1
			AND sales_order = %s
			AND IFNULL(`{scope_item_field}`, '') != ''
		GROUP BY `{scope_item_field}`
		""",
		(sales_order,),
		as_dict=True,
	)
	return {row.scope_item: flt(row.qty) for row in rows}


def _get_scope_qty_to_order(scope_items, scope_item_field: str | None) -> dict[str, float]:
	"""Return remaining qty to order (in each scope row's UOM) from submitted Purchase Orders."""
	if not scope_items:
		return {}

	ordered_stock_qty: dict[str, float] = {}
	if scope_item_field and frappe.get_meta("Purchase Order Item").has_field(scope_item_field):
		row_names = [row.name for row in scope_items]
		rows = frappe.db.sql(
			f"""
			SELECT `{scope_item_field}` AS scope_item, SUM(qty * conversion_factor) AS stock_qty
			FROM `tabPurchase Order Item`
			WHERE docstatus = 1
				AND `{scope_item_field}` IN %s
			GROUP BY `{scope_item_field}`
			""",
			(tuple(row_names),),
			as_dict=True,
		)
		ordered_stock_qty = {r.scope_item: flt(r.stock_qty) for r in rows}

	return {
		row.name: flt(
			flt(row.qty) - flt(ordered_stock_qty.get(row.name)) / get_scope_conversion_factor(row),
			row.precision("qty"),
		)
		for row in scope_items
	}


@frappe.whitelist()
def make_material_request(source_name: str, target_doc=None):
	"""Map Sales Order to Material Request, excluding Scope of Work items and including custom_scope_items."""
	requested_item_qty = get_requested_item_qty(source_name)
	scope_item_field = get_mr_scope_item_fieldname()
	requested_scope_item_qty = _get_requested_scope_item_qty(source_name, scope_item_field)

	def postprocess(source, target):
		if source.tc_name and frappe.db.get_value("Terms and Conditions", source.tc_name, "buying") != 1:
			target.tc_name = None
			target.terms = None

	def get_remaining_qty(so_item):
		return flt(
			flt(so_item.qty)
			- flt(requested_item_qty.get(so_item.name, {}).get("qty")) / (flt(so_item.conversion_factor) or 1)
			- max(flt(so_item.get("delivered_qty")), 0)
		)

	def get_remaining_packed_item_qty(so_item):
		parent = frappe.db.get_value(
			"Sales Order Item",
			so_item.parent_detail_docname,
			["delivered_qty", "qty"],
			as_dict=True,
		)
		components_per_unit = flt(so_item.qty) / (flt(parent.qty) or 1)

		return flt(
			flt(so_item.qty)
			- flt(requested_item_qty.get(so_item.name, {}).get("qty"))
			- max(flt(parent.delivered_qty) * components_per_unit, 0)
		)

	def get_remaining_scope_qty(scope_item):
		conversion_factor = get_scope_conversion_factor(scope_item)
		return flt(
			flt(scope_item.qty)
			- flt(requested_scope_item_qty.get(scope_item.name, 0.0)) / conversion_factor
			- max(flt(scope_item.get("delivered_qty")), 0)
		)

	def set_buying_rate_and_amount(target, source_parent):
		target.actual_qty = (
			_get_bin_details(target.item_code, target.warehouse, source_parent.company, True).get(
				"actual_qty", 0
			)
			if target.warehouse
			else 0
		)

		ctx = ItemDetailsCtx(target.as_dict().copy())
		ctx.update(
			{
				"company": source_parent.get("company"),
				"price_list": frappe.db.get_single_value("Buying Settings", "buying_price_list"),
				"currency": source_parent.get("currency"),
				"conversion_rate": source_parent.get("conversion_rate"),
			}
		)

		target.rate = flt(
			get_price_list_rate(ctx, item_doc=frappe.get_cached_doc("Item", target.item_code)).get(
				"price_list_rate"
			)
		)
		target.amount = target.qty * target.rate

	def update_item(source, target, source_parent):
		target.project = source_parent.project
		target.qty = (
			get_remaining_packed_item_qty(source)
			if source.parentfield == "packed_items"
			else get_remaining_qty(source)
		)
		target.stock_qty = flt(target.qty) * flt(target.conversion_factor)
		set_buying_rate_and_amount(target, source_parent)

	def update_scope_item(source, target, source_parent):
		target.project = source_parent.project
		target.sales_order = source_parent.name
		if scope_item_field:
			target.set(scope_item_field, source.name)

		target.schedule_date = source_parent.delivery_date or nowdate()
		target.warehouse = (
			target.warehouse
			or source_parent.set_warehouse
			or get_item_defaults(target.item_code, source_parent.company).get("default_warehouse")
		)
		target.stock_uom = frappe.get_cached_value("Item", target.item_code, "stock_uom")
		target.uom = source.uom or target.stock_uom
		target.conversion_factor = get_scope_conversion_factor(source)
		target.qty = get_remaining_scope_qty(source)
		target.stock_qty = flt(target.qty) * flt(target.conversion_factor)
		set_buying_rate_and_amount(target, source_parent)

	table_maps = {
		"Sales Order": {"doctype": "Material Request", "validation": {"docstatus": ["=", 1]}},
		"Packed Item": {
			"doctype": "Material Request Item",
			"field_map": {"parent": "sales_order", "uom": "stock_uom", "name": "packed_item"},
			"condition": lambda item: get_remaining_packed_item_qty(item) > 0,
			"postprocess": update_item,
		},
		"Sales Order Item": {
			"doctype": "Material Request Item",
			"field_map": {
				"name": "sales_order_item",
				"parent": "sales_order",
				"delivery_date": "schedule_date",
				"bom_no": "bom_no",
			},
			"condition": lambda item: item.item_group != "Scope of Work"
			and not frappe.db.exists("Product Bundle", {"name": item.item_code, "disabled": 0})
			and get_remaining_qty(item) > 0,
			"postprocess": update_item,
		},
	}

	scope_items_field = frappe.get_meta("Sales Order").get_field("custom_scope_items")
	scope_item_dt = scope_items_field.options if scope_items_field else None
	if scope_item_dt:
		scope_field_map = {"parent": "sales_order"}
		if scope_item_field:
			scope_field_map["name"] = scope_item_field
		table_maps[scope_item_dt] = {
			"doctype": "Material Request Item",
			"field_map": scope_field_map,
			"condition": lambda item: get_remaining_scope_qty(item) > 0,
			"postprocess": update_scope_item,
		}

	doc = get_mapped_doc(
		"Sales Order",
		source_name,
		table_maps,
		target_doc,
		postprocess,
	)
	if doc and doc.items:
		return doc

	frappe.throw(_("Material Request already created for the ordered quantity"))


@frappe.whitelist()
def get_pending_po_items(sales_order: str) -> list[dict]:
	"""Return pending SO items (excluding Scope of Work) and custom_scope_items for the PO dialog."""
	so = frappe.get_doc("Sales Order", sales_order)
	so.check_permission("read")

	pending_items = []
	qty_to_order = get_qty_to_order(so.items, "sales_order_item") if so.items else {}

	for d in so.items:
		if d.item_group == "Scope of Work":
			continue

		pending_qty = flt(qty_to_order.get(d.name, 0))
		if so.packed_items:
			packed = [pi for pi in so.packed_items if pi.parent_detail_docname == d.name]
			if packed:
				all_ordered = all(flt(pi.ordered_qty) >= flt(pi.qty) for pi in packed)
				pending_qty = 0 if all_ordered else flt(d.qty)

		if pending_qty > 0:
			pending_items.append(
				{
					"name": d.name,
					"item_code": d.item_code,
					"item_name": d.item_name,
					"pending_qty": pending_qty,
					"uom": d.uom,
					"supplier": d.supplier,
				}
			)

	scope_item_field = get_mr_scope_item_fieldname()
	scope_items = so.get("custom_scope_items") or []
	scope_qty_to_order = _get_scope_qty_to_order(scope_items, scope_item_field)

	for d in scope_items:
		pending_qty = flt(scope_qty_to_order.get(d.name, 0))
		if pending_qty > 0:
			pending_items.append(
				{
					"name": d.name,
					"item_code": d.item_code,
					"item_name": d.item_name,
					"pending_qty": pending_qty,
					"uom": d.uom,
					"supplier": d.get("supplier"),
				}
			)

	return pending_items


@frappe.whitelist()
def make_purchase_order(source_name, selected_items=None, target_doc=None):
	"""Create Purchase Orders from Sales Order, skipping Scope of Work items and mapping custom_scope_items."""
	if not selected_items:
		return

	if isinstance(selected_items, str):
		selected_items = json.loads(selected_items)

	sales_order = frappe.get_doc("Sales Order", source_name)
	sales_order.check_permission("read")

	scope_item_field = get_mr_scope_item_fieldname()
	qty_to_order = get_qty_to_order(sales_order.items, "sales_order_item") if sales_order.items else {}
	scope_items = sales_order.get("custom_scope_items") or []
	scope_qty_to_order = _get_scope_qty_to_order(scope_items, scope_item_field)

	items_to_map = {}
	scope_items_to_map = {}
	for item in selected_items:
		filters = {"name": item.get("name")} if item.get("name") else {"item_code": item.get("item_code")}
		so_rows = [r for r in sales_order.get("items", filters) if r.item_group != "Scope of Work"]
		if len(so_rows) == 1:
			items_to_map[so_rows[0].name] = item.get("supplier")
			continue

		scope_rows = sales_order.get("custom_scope_items", filters) if scope_items else []
		if len(scope_rows) == 1:
			scope_items_to_map[scope_rows[0].name] = item.get("supplier")
			continue

		frappe.throw(
			_("Select a valid Sales Order row for Item {0}.").format(
				frappe.bold(item.get("item_code") or item.get("name"))
			),
			title=_("Invalid Item Selection"),
		)

	suppliers = list(set(items_to_map.values()) | set(scope_items_to_map.values()))
	if not suppliers:
		suppliers = [None]

	def set_missing_values(source, target):
		target.supplier = supplier
		target.currency = frappe.db.get_value(
			"Supplier", filters={"name": supplier}, fieldname=["default_currency"]
		)
		company_currency = frappe.db.get_value(
			"Company", filters={"name": target.company}, fieldname=["default_currency"]
		)
		target.conversion_rate = get_exchange_rate(target.currency, company_currency, args="for_buying")

		target.apply_discount_on = ""
		target.additional_discount_percentage = 0.0
		target.discount_amount = 0.0
		target.shipping_rule = ""
		target.tc_name = ""
		target.terms = ""
		target.incoterm = ""
		target.named_place = ""
		target.payment_schedule = []

		default_price_list = frappe.get_value("Supplier", supplier, "default_price_list")
		if default_price_list:
			target.buying_price_list = default_price_list

		default_payment_terms = frappe.get_value("Supplier", supplier, "payment_terms")
		if default_payment_terms:
			target.payment_terms_template = default_payment_terms

		if any(item.delivered_by_supplier for item in target.items):
			if source.shipping_address_name:
				target.shipping_address = source.shipping_address_name
				target.shipping_address_display = source.shipping_address
			else:
				target.shipping_address = source.customer_address
				target.shipping_address_display = source.address_display

			target.customer_contact_person = source.contact_person
			target.customer_contact_display = source.contact_display
			target.customer_contact_mobile = source.contact_mobile
			target.customer_contact_email = source.contact_email
		else:
			target.customer = ""
			target.customer_name = ""

		target.run_method("set_missing_values")
		target.run_method("calculate_taxes_and_totals")

	def update_item(source, target, source_parent):
		target.schedule_date = max(getdate(source.delivery_date or nowdate()), getdate(nowdate()))
		target.qty = qty_to_order[source.name]
		target.stock_qty = target.qty * flt(source.conversion_factor)
		target.project = source_parent.project

	def update_item_for_packed_item(source, target, _):
		target.qty = flt(source.qty) - flt(source.ordered_qty)

	def update_scope_item(source, target, source_parent):
		target.schedule_date = max(getdate(source_parent.delivery_date or nowdate()), getdate(nowdate()))
		target.qty = scope_qty_to_order[source.name]
		target.stock_uom = frappe.get_cached_value("Item", target.item_code, "stock_uom")
		target.uom = source.uom or target.stock_uom
		target.conversion_factor = get_scope_conversion_factor(source)
		target.stock_qty = flt(target.qty) * flt(target.conversion_factor)
		target.project = source_parent.project
		target.sales_order = source_parent.name
		if scope_item_field:
			target.set(scope_item_field, source.name)
		target.warehouse = (
			target.warehouse
			or source_parent.set_warehouse
			or get_item_defaults(target.item_code, source_parent.company).get("default_warehouse")
		)

	def filter_items(item, sup):
		return (
			item.item_group != "Scope of Work"
			and qty_to_order.get(item.name, 0) > 0
			and not is_product_bundle(item.item_code)
			and item.name in items_to_map
			and items_to_map[item.name] == sup
		)

	scope_items_field = frappe.get_meta("Sales Order").get_field("custom_scope_items")
	scope_item_dt = scope_items_field.options if scope_items_field else None

	purchase_orders = []
	for supplier in suppliers:
		table_maps = {
			"Sales Order": {
				"doctype": "Purchase Order",
				"field_no_map": [*CROSS_PARTY_FIELD_NO_MAP],
				"validation": {"docstatus": ["=", 1]},
			},
			"Sales Order Item": {
				"doctype": "Purchase Order Item",
				"field_map": [
					["name", "sales_order_item"],
					["parent", "sales_order"],
					["stock_uom", "stock_uom"],
					["uom", "uom"],
					["conversion_factor", "conversion_factor"],
					["delivery_date", "schedule_date"],
				],
				"field_no_map": [
					"rate",
					"price_list_rate",
					"item_tax_template",
					"discount_percentage",
					"discount_amount",
					"mapped_additional_discount_amount",
					"pricing_rules",
					"margin_type",
					"margin_rate_or_amount",
				],
				"postprocess": update_item,
				"condition": lambda doc, s=supplier: filter_items(doc, s),
			},
			"Packed Item": {
				"doctype": "Purchase Order Item",
				"field_map": [
					["name", "sales_order_packed_item"],
					["parent", "sales_order"],
					["uom", "uom"],
					["conversion_factor", "conversion_factor"],
					["parent_item", "product_bundle"],
					["rate", "rate"],
				],
				"field_no_map": [
					"price_list_rate",
					"item_tax_template",
					"discount_percentage",
					"discount_amount",
					"supplier",
					"pricing_rules",
				],
				"postprocess": update_item_for_packed_item,
				"condition": lambda doc, s=supplier: doc.parent_detail_docname in items_to_map
				and items_to_map[doc.parent_detail_docname] == s
				and flt(doc.ordered_qty) < flt(doc.qty),
			},
		}

		if scope_item_dt:
			scope_field_map = [["parent", "sales_order"]]
			if scope_item_field:
				scope_field_map.append(["name", scope_item_field])
			table_maps[scope_item_dt] = {
				"doctype": "Purchase Order Item",
				"field_map": scope_field_map,
				"field_no_map": [
					"rate",
					"price_list_rate",
					"item_tax_template",
					"discount_percentage",
					"discount_amount",
					"supplier",
					"pricing_rules",
					"amount",
					"qty",
				],
				"postprocess": update_scope_item,
				"condition": lambda doc, s=supplier: scope_qty_to_order.get(doc.name, 0) > 0
				and doc.name in scope_items_to_map
				and scope_items_to_map[doc.name] == s,
			}

		doc = get_mapped_doc(
			"Sales Order",
			source_name,
			table_maps,
			target_doc,
			set_missing_values,
		)

		set_delivery_date(doc.items, source_name)
		if doc.supplier:
			doc.insert()
		purchase_orders.append(doc)

	return purchase_orders


def _get_delivered_scope_item_qty(scope_items, dn_scope_field: str | None) -> dict[str, float]:
	"""Return total delivered stock_qty (net of returns) keyed by Sales Order scope item row name."""
	if not scope_items or not dn_scope_field:
		return {}

	row_names = [row.name for row in scope_items]
	rows = frappe.db.sql(
		f"""
		SELECT `{dn_scope_field}` AS scope_item, SUM(stock_qty) AS stock_qty
		FROM `tabDelivery Note Item`
		WHERE docstatus = 1
			AND `{dn_scope_field}` IN %s
		GROUP BY `{dn_scope_field}`
		""",
		(tuple(row_names),),
		as_dict=True,
	)
	return {r.scope_item: flt(r.stock_qty) for r in rows}


@frappe.whitelist()
def make_delivery_note(source_name, target_doc=None, kwargs=None):
	"""Map Sales Order to Delivery Note, keeping Scope of Work items and adding custom_scope_items."""
	if isinstance(kwargs, str):
		kwargs = json.loads(kwargs)
	kwargs_dict = frappe._dict(kwargs or {})

	dn_doc = _erpnext_make_delivery_note(source_name, target_doc=target_doc, kwargs=kwargs)
	if not dn_doc or kwargs_dict.get("skip_item_mapping"):
		return dn_doc

	so = frappe.get_doc("Sales Order", source_name)
	scope_items = so.get("custom_scope_items") or []
	if not scope_items:
		return dn_doc

	dn_scope_field = get_dn_scope_item_fieldname()
	delivered_stock_qty = _get_delivered_scope_item_qty(scope_items, dn_scope_field)

	already_mapped_qty: dict[str, float] = {}
	if dn_scope_field:
		for existing in dn_doc.get("items") or []:
			ref = existing.get(dn_scope_field)
			if ref:
				already_mapped_qty[ref] = already_mapped_qty.get(ref, 0.0) + flt(existing.qty)

	project_cost_center = (
		frappe.db.get_value("Project", so.project, "cost_center") if so.project else None
	)

	added = False
	for scope_item in scope_items:
		conversion_factor = get_scope_conversion_factor(scope_item)
		remaining_qty = flt(
			flt(scope_item.qty)
			- flt(delivered_stock_qty.get(scope_item.name, 0.0)) / conversion_factor
			- flt(already_mapped_qty.get(scope_item.name, 0.0)),
			scope_item.precision("qty"),
		)
		if remaining_qty <= 0:
			continue

		stock_uom = frappe.get_cached_value("Item", scope_item.item_code, "stock_uom")
		uom = scope_item.uom or stock_uom
		item_defaults = get_item_defaults(scope_item.item_code, so.company)
		item_group_defaults = get_item_group_defaults(scope_item.item_code, so.company)
		warehouse = so.set_warehouse or item_defaults.get("default_warehouse")
		cost_center = (
			project_cost_center
			or item_defaults.get("selling_cost_center")
			or item_group_defaults.get("selling_cost_center")
			or dn_doc.get("cost_center")
		)

		rate = flt(scope_item.get("selling_rate"))
		conversion_rate = flt(so.conversion_rate) or 1.0
		row_dict = {
			"item_code": scope_item.item_code,
			"item_name": scope_item.item_name,
			"description": scope_item.description or scope_item.item_name,
			"qty": remaining_qty,
			"uom": uom,
			"stock_uom": stock_uom,
			"conversion_factor": conversion_factor,
			"stock_qty": flt(remaining_qty) * conversion_factor,
			"warehouse": warehouse,
			"cost_center": cost_center,
			"project": so.project,
			"against_sales_order": so.name,
			"rate": rate,
			"price_list_rate": rate,
			"base_rate": rate * conversion_rate,
			"amount": flt(remaining_qty) * rate,
			"base_amount": flt(remaining_qty) * rate * conversion_rate,
		}
		if dn_scope_field:
			row_dict[dn_scope_field] = scope_item.name

		dn_doc.append("items", row_dict)
		added = True

	if added:
		for idx, item in enumerate(dn_doc.items, start=1):
			item.idx = idx
		dn_doc.run_method("calculate_taxes_and_totals")

	return dn_doc
