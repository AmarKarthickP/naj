import frappe
from frappe.utils import flt

from naj.utils import get_dn_scope_item_fieldname


class CustomDeliveryNoteMixin:
	def _run_without_scope_items(self, method_fn):
		"""Run a Delivery Note validation method on non-scope rows only."""
		dn_scope_field = get_dn_scope_item_fieldname()
		if not dn_scope_field:
			return method_fn()

		non_scope_items = [d for d in self.get("items") or [] if not d.get(dn_scope_field)]
		if not non_scope_items:
			return

		original_items = self.items
		self.items = non_scope_items
		try:
			return method_fn()
		finally:
			self.items = original_items

	def validate_items(self):
		"""Allow non-sales scope items (mapped from custom_scope_items) on Delivery Note."""
		return self._run_without_scope_items(super().validate_items)

	def validate_sales_order_references(self):
		"""Allow scope items to reference against_sales_order without so_detail."""
		return self._run_without_scope_items(super().validate_sales_order_references)


def update_scope_item_delivered_qty(doc, method=None):
	"""Sync delivered_qty on Sales Order Scope Item rows if the child table supports it."""
	dn_scope_field = get_dn_scope_item_fieldname()
	if not dn_scope_field:
		return

	scope_items_field = frappe.get_meta("Sales Order").get_field("custom_scope_items")
	scope_item_dt = scope_items_field.options if scope_items_field else None
	if not scope_item_dt or not frappe.get_meta(scope_item_dt).has_field("delivered_qty"):
		return

	scope_row_names = {d.get(dn_scope_field) for d in doc.get("items") or [] if d.get(dn_scope_field)}
	if not scope_row_names:
		return

	rows = frappe.db.sql(
		f"""
		SELECT `{dn_scope_field}` AS scope_item, SUM(stock_qty) AS qty
		FROM `tabDelivery Note Item`
		WHERE docstatus = 1
			AND `{dn_scope_field}` IN %s
		GROUP BY `{dn_scope_field}`
		""",
		(tuple(scope_row_names),),
		as_dict=True,
	)
	qty_by_row = {row.scope_item: flt(row.qty) for row in rows}

	for row_name in scope_row_names:
		frappe.db.set_value(scope_item_dt, row_name, "delivered_qty", qty_by_row.get(row_name, 0.0))
