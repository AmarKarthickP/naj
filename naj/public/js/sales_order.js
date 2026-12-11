frappe.ui.form.on("Sales Order", {
	setup() {
		if (!erpnext?.selling?.SalesOrderController || erpnext.selling.SalesOrderController._naj_po_patched) {
			return;
		}
		erpnext.selling.SalesOrderController._naj_po_patched = true;

		erpnext.selling.SalesOrderController.prototype.make_purchase_order = function () {
			const me = this;

			frappe.call({
				method: "naj.doc_events.sales_order.get_pending_po_items",
				args: { sales_order: me.frm.doc.name },
				freeze: true,
				callback(r) {
					const po_items = r.message || [];
					if (!po_items.length) {
						frappe.throw({
							message: __("Purchase Order already created for all Sales Order items"),
							title: __("Note"),
						});
					}

					const dialog = new frappe.ui.Dialog({
						title: __("Select Items"),
						size: "large",
						fields: [
							{
								fieldname: "set_supplier",
								fieldtype: "Link",
								label: __("Set Supplier"),
								options: "Supplier",
								onchange() {
									const supplier = dialog.get_value("set_supplier");
									const items_table = dialog.fields_dict.items_for_po.grid;
									const selected_items = items_table.get_selected_children();

									selected_items.forEach((item) => {
										item.supplier = supplier;
										items_table.refresh();
									});
								},
							},
							{ fieldtype: "Column Break" },
							{ fieldtype: "Section Break" },
							{
								fieldname: "items_for_po",
								fieldtype: "Table",
								label: __("Select Items"),
								cannot_add_rows: true,
								cannot_delete_rows: true,
								fields: [
									{
										fieldtype: "Data",
										fieldname: "item_code",
										label: __("Item"),
										read_only: 1,
										in_list_view: 1,
									},
									{
										fieldtype: "Data",
										fieldname: "item_name",
										label: __("Item name"),
										read_only: 1,
										in_list_view: 1,
									},
									{
										fieldtype: "Float",
										fieldname: "pending_qty",
										label: __("Pending Qty"),
										read_only: 1,
										in_list_view: 1,
									},
									{
										fieldtype: "Link",
										read_only: 1,
										fieldname: "uom",
										label: __("UOM"),
										options: "UOM",
										in_list_view: 1,
									},
									{
										fieldtype: "Link",
										fieldname: "supplier",
										label: __("Supplier"),
										reqd: 1,
										options: "Supplier",
										in_list_view: 1,
									},
								],
							},
						],
						primary_action_label: __("Create Purchase Order"),
						primary_action(args) {
							if (!args) return;

							const selected_items = dialog.fields_dict.items_for_po.grid.get_selected_children();
							if (selected_items.length === 0) {
								frappe.throw({
									message: __("Please select Items from the Table"),
									title: __("Items Required"),
									indicator: "blue",
								});
							}

							if (selected_items.some((item) => !item.supplier)) {
								frappe.throw({
									message: __("Supplier is required for all selected Items"),
									title: __("Supplier Required"),
									indicator: "blue",
								});
							}

							dialog.hide();
							return frappe.call({
								method: "erpnext.selling.doctype.sales_order.sales_order.make_purchase_order",
								freeze_message: __("Creating Purchase Order ..."),
								args: {
									source_name: me.frm.doc.name,
									selected_items: selected_items,
								},
								freeze: true,
								callback(res) {
									if (!res.exc) {
										if (res.message.length === 1) {
											frappe.model.sync(res.message[0]);
											frappe.set_route("Form", res.message[0].doctype, res.message[0].name);
										} else {
											frappe.route_options = {
												sales_order: me.frm.doc.name,
											};
											frappe.set_route("List", "Purchase Order");
										}
									}
								},
							});
						},
					});

					dialog.fields_dict["items_for_po"].df.data = po_items;
					dialog.get_field("items_for_po").refresh();
					dialog.wrapper.find(".grid-heading-row .grid-row-check").click();
					dialog.show();
				},
			});
		};
	},

	refresh(frm) {
		if (
			frm.doc.docstatus === 1 &&
			frm.doc.status !== "Closed" &&
			frm.doc.status !== "On Hold" &&
			frappe.model.can_create("Stock Entry")
		) {
			frm.add_custom_button(
				__("Material Issue"),
				() => {
					frappe.model.open_mapped_doc({
						method: "naj.doc_events.sales_order.make_material_issue",
						frm,
					});
				},
				__("Create")
			);
		}
	},
});
