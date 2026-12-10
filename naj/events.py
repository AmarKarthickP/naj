import frappe
from erpnext.selling.doctype.sales_order.sales_order import make_project
from frappe import _


def on_sales_order_submit(doc, method=None):
	"""Create and link a Project when a Sales Order is submitted, if not already linked."""
	if doc.project or frappe.db.exists("Project", {"sales_order": doc.name}):
		return

	project = make_project(doc.name)
	project.insert(ignore_permissions=True)
	doc.project = project.name

	frappe.msgprint(
		_("Project {0} created").format(frappe.utils.get_link_to_form("Project", project.name)),
		alert=True,
	)
