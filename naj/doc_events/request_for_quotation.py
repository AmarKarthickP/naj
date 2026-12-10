import frappe
from erpnext.buying.doctype.request_for_quotation.request_for_quotation import (
	make_supplier_quotation_from_rfq as _erpnext_make_supplier_quotation_from_rfq,
)

from naj.utils import populate_scope_item_on_buying_doc, with_scope_items


def before_validate(doc, method=None):
	populate_scope_item_on_buying_doc(doc)


@frappe.whitelist()
def make_supplier_quotation_from_rfq(source_name, target_doc=None, for_supplier=None):
	return with_scope_items(
		_erpnext_make_supplier_quotation_from_rfq(
			source_name, target_doc=target_doc, for_supplier=for_supplier
		)
	)
