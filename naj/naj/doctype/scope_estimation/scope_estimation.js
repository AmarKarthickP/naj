// Copyright (c) 2026, Amar Karthick P and contributors
// For license information, please see license.txt

frappe.ui.form.on("Scope Estimation", {
	setup(frm) {
		frm.set_query("party_type", () => ({
			filters: { name: ["in", ["Lead", "Customer"]] },
		}));
	},
});
