import frappe
from erpnext.stock.get_item_details import get_conversion_factor
from frappe.utils import flt

_SCOPE_ITEM_SOURCE_CHAIN = (
	("supplier_quotation_item", "Supplier Quotation Item"),
	("request_for_quotation_item", "Request for Quotation Item"),
	("material_request_item", "Material Request Item"),
)


def get_mr_scope_item_fieldname() -> str | None:
	"""Return the Material Request Item fieldname that links back to a Sales Order scope item row."""
	meta = frappe.get_meta("Material Request Item")
	for fieldname in ("custom_sales_order_scope_item", "custom_sales_order_scope_item_copy"):
		if meta.has_field(fieldname):
			return fieldname
	return None


def get_dn_scope_item_fieldname() -> str | None:
	"""Return the Delivery Note Item fieldname that links back to a Sales Order scope item row."""
	meta = frappe.get_meta("Delivery Note Item")
	for fieldname in ("custom_against_sales_order_scope_item", "custom_sales_order_scope_item"):
		if meta.has_field(fieldname):
			return fieldname
	return None


def get_scope_conversion_factor(scope_item) -> float:
	"""Return conversion factor between the scope item UOM and the item's stock UOM."""
	stock_uom = frappe.get_cached_value("Item", scope_item.item_code, "stock_uom")
	uom = scope_item.uom or stock_uom
	if not uom or uom == stock_uom:
		return 1.0
	return flt(get_conversion_factor(scope_item.item_code, uom).get("conversion_factor")) or 1.0


def populate_scope_item_on_buying_doc(doc):
	"""Copy custom_sales_order_scope_item from linked MR / RFQ / SQ item rows onto target items."""
	if not doc or not doc.get("items"):
		return

	target_child_dt = f"{doc.doctype} Item"
	if not frappe.get_meta(target_child_dt).has_field("custom_sales_order_scope_item"):
		return

	rows_to_fill = [d for d in doc.items if not d.get("custom_sales_order_scope_item")]
	if not rows_to_fill:
		return

	for ref_field, source_dt in _SCOPE_ITEM_SOURCE_CHAIN:
		if not frappe.get_meta(source_dt).has_field("custom_sales_order_scope_item"):
			continue

		ref_names = {d.get(ref_field) for d in rows_to_fill if d.get(ref_field)}
		if not ref_names:
			continue

		scope_by_ref = dict(
			frappe.get_all(
				source_dt,
				filters={"name": ("in", list(ref_names))},
				fields=["name", "custom_sales_order_scope_item"],
				as_list=True,
			)
		)
		for row in rows_to_fill:
			if not row.get("custom_sales_order_scope_item") and row.get(ref_field):
				val = scope_by_ref.get(row.get(ref_field))
				if val:
					row.custom_sales_order_scope_item = val


def with_scope_items(doc):
	"""Populate custom_sales_order_scope_item on a mapped buying document and return it."""
	populate_scope_item_on_buying_doc(doc)
	return doc
