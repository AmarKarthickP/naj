frappe.ui.form.on("Project", {
	refresh(frm) {
		if (!frm.is_new() && frappe.model.can_create("Stock Entry")) {
			frm.add_custom_button(
				__("Material Issue"),
				() => {
					frappe.model.open_mapped_doc({
						method: "naj.doc_events.project.make_material_issue",
						frm,
					});
				},
				__("Create")
			);
		}
	},
});
