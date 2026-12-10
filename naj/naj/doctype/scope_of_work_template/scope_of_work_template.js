// Copyright (c) 2026, Amar Karthick P and contributors
// For license information, please see license.txt

frappe.ui.form.on("Scope of Work Template", {
	setup(frm) {
		frm.set_query("item_code", "scope_of_work", () => ({
			filters: {
				item_group: "Scope of Work",
				disabled: 0,
			},
		}));
	},
});
