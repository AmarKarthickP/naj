from naj.utils import populate_scope_item_on_buying_doc


def before_validate(doc, method=None):
	populate_scope_item_on_buying_doc(doc)
