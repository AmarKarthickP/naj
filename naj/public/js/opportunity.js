frappe.ui.form.on("Opportunity", {
	refresh(frm) {
		if (!frm.is_new() && frm.doc.status !== "Lost") {
			frm.add_custom_button(
				__("Bill of Quantity"),
				() => {
					frappe.model.open_mapped_doc({
						method: "naj.naj.doctype.bill_of_quantity.bill_of_quantity.make_boq_from_opportunity",
						frm,
					});
				},
				__("Create")
			);

			const btn = frm.add_custom_button(
				__("Site Visit"),
				() => {
					frappe.model.open_mapped_doc({
						method: "naj.naj.doctype.site_visit.site_visit.make_site_visit_from_opportunity",
						frm,
					});
				},
				__("Create")
			);
			const menu = btn.closest(".dropdown-menu");
			if (menu.length) {
				menu.prepend(btn.closest("li").length ? btn.closest("li") : btn);
			}
		}
	},
});
