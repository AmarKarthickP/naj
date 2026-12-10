import frappe
from erpnext.stock.doctype.material_request.material_request import (
	make_purchase_order as _erpnext_make_purchase_order,
	make_purchase_order_based_on_supplier as _erpnext_make_purchase_order_based_on_supplier,
	make_request_for_quotation as _erpnext_make_request_for_quotation,
	make_supplier_quotation as _erpnext_make_supplier_quotation,
)
from frappe.utils import flt

from naj.utils import get_mr_scope_item_fieldname, with_scope_items


def update_scope_item_requested_qty(doc, method=None):
	"""Sync requested_qty on Sales Order Scope Item rows if the child table supports it."""
	scope_item_field = get_mr_scope_item_fieldname()
	if not scope_item_field:
		return

	scope_items_field = frappe.get_meta("Sales Order").get_field("custom_scope_items")
	scope_item_dt = scope_items_field.options if scope_items_field else None
	if not scope_item_dt or not frappe.get_meta(scope_item_dt).has_field("requested_qty"):
		return

	scope_row_names = {
		d.get(scope_item_field) for d in doc.get("items") or [] if d.get(scope_item_field)
	}
	if not scope_row_names:
		return

	rows = frappe.db.sql(
		f"""
		SELECT `{scope_item_field}` AS scope_item, SUM(stock_qty) AS qty
		FROM `tabMaterial Request Item`
		WHERE docstatus = 1
			AND `{scope_item_field}` IN %s
		GROUP BY `{scope_item_field}`
		""",
		(tuple(scope_row_names),),
		as_dict=True,
	)
	qty_by_row = {row.scope_item: flt(row.qty) for row in rows}

	for row_name in scope_row_names:
		frappe.db.set_value(scope_item_dt, row_name, "requested_qty", qty_by_row.get(row_name, 0.0))


@frappe.whitelist()
def make_request_for_quotation(source_name: str, target_doc=None):
	return with_scope_items(_erpnext_make_request_for_quotation(source_name, target_doc=target_doc))


@frappe.whitelist()
def make_supplier_quotation(source_name: str, target_doc=None):
	return with_scope_items(_erpnext_make_supplier_quotation(source_name, target_doc=target_doc))


@frappe.whitelist()
def make_purchase_order(source_name: str, target_doc=None, args: str | dict | None = None):
	return with_scope_items(_erpnext_make_purchase_order(source_name, target_doc=target_doc, args=args))


@frappe.whitelist()
def make_purchase_order_based_on_supplier(source_name, target_doc=None, args=None):
	return with_scope_items(
		_erpnext_make_purchase_order_based_on_supplier(source_name, target_doc=target_doc, args=args)
	)
