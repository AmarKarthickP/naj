import frappe
from erpnext.buying.doctype.supplier_quotation.supplier_quotation import (
	make_purchase_order as _erpnext_make_purchase_order,
)

from naj.utils import populate_scope_item_on_buying_doc, with_scope_items


def before_validate(doc, method=None):
	populate_scope_item_on_buying_doc(doc)


@frappe.whitelist()
def make_purchase_order(source_name, target_doc=None, args=None):
	return with_scope_items(_erpnext_make_purchase_order(source_name, target_doc=target_doc, args=args))
