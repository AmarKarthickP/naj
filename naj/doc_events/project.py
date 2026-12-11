import frappe
from frappe import _

from naj.doc_events.sales_order import build_material_issue_from_sales_order


@frappe.whitelist()
def make_material_issue(source_name: str, target_doc=None):
	"""Create a Material Issue Stock Entry from the Project's linked Sales Order scope items only."""
	sales_order = frappe.db.get_value("Project", source_name, "sales_order") or frappe.db.get_value(
		"Sales Order", {"project": source_name, "docstatus": 1}, "name"
	)
	if not sales_order:
		frappe.throw(_("No submitted Sales Order is linked to Project {0}.").format(source_name))

	return build_material_issue_from_sales_order(sales_order, project_name=source_name)
