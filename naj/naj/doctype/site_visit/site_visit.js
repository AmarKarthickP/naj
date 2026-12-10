// Copyright (c) 2026, NAJ and contributors
// For license information, please see license.txt

frappe.ui.form.on("Site Visit", {
	setup(frm) {
		frm.set_query("party_type", () => ({
			filters: {
				name: ["in", ["Lead", "Customer"]],
			},
		}));

		frm.set_query("visit_type", () => ({
			filters: {
				is_active: 1,
			},
		}));

		frm.set_query("opportunity", () => {
			if (!frm.doc.party_type || !frm.doc.party) {
				return {};
			}
			return {
				filters: {
					opportunity_from: frm.doc.party_type,
					party_name: frm.doc.party,
				},
			};
		});

		frm.set_query("project", () => {
			if (frm.doc.party_type === "Customer" && frm.doc.party) {
				return {
					filters: {
						customer: frm.doc.party,
					},
				};
			}
			return {};
		});
	},

	refresh(frm) {
		const is_locked = ["Completed", "Cancelled"].includes(frm.doc.status);
		frm.trigger("toggle_locked_fields");

		if (!frm.is_new()) {
			frappe.contacts.render_address_and_contact(frm);
			add_select_existing_buttons(frm);
		} else {
			frappe.contacts.clear_address_and_contact(frm);
			render_unsaved_address_and_contact_notice(frm);
		}

		if (frm.is_new()) {
			return;
		}

		if (frm.doc.status === "Scheduled") {
			frm.add_custom_button(__("Check-In"), () => {
				run_geolocation_action(frm, {
					method: "check_in",
					freeze_message: __("Checking in..."),
					alert_message: __("Checked in to site"),
					indicator: "orange",
				});
			}).addClass("btn-primary");
		}

		if (frm.doc.status === "In Progress") {
			frm.add_custom_button(__("Check-Out"), () => {
				run_geolocation_action(frm, {
					method: "check_out",
					freeze_message: __("Checking out..."),
					alert_message: __("Site Visit completed"),
					indicator: "green",
				});
			}).addClass("btn-primary");
		}

		if (frm.doc.status !== "Cancelled" && frm.doc.status == "Completed" && frm.doc.visit_outcome == "Proceed to Quotation") {
			frm.add_custom_button(__("Bill of Quantity"), () => {
				frappe.model.open_mapped_doc({
					method: "naj.naj.doctype.bill_of_quantity.bill_of_quantity.make_boq_from_site_visit",
					frm,
				});
			}, __("Create"));
		}

		if (frm.doc.status === "Completed" && frm.doc.visit_outcome == "Follow-up Required") {
			frm.add_custom_button(__("Follow-up Site Visit"), () => {
				frappe.model.open_mapped_doc({
					method: "naj.naj.doctype.site_visit.site_visit.make_follow_up_visit",
					frm,
				});
			}, __("Create"));
		}

		if (is_locked) {
			frm.set_intro(
				__("This Site Visit is {0}. Core scheduling and execution fields are locked.", [
					frm.doc.status,
				]),
				frm.doc.status === "Completed" ? "green" : "red"
			);
		}
	},

	toggle_locked_fields(frm) {
		const locked = ["Completed", "Cancelled"].includes(frm.doc.status);
		const fields = [
			"visit_type",
			"company",
			"party_type",
			"party",
			"opportunity",
			"project",
			"follow_up_from",
			"scheduled_start",
			"scheduled_end",
			"lead_engineer",
			"actual_start",
			"actual_end",
		];
		fields.forEach((f) => frm.set_df_property(f, "read_only", locked ? 1 : 0));
	},

	party_type(frm) {
		frm.set_value("party", "");
		frm.set_value("party_name", "");
		clear_party_links(frm);
	},

	party(frm) {
		clear_party_links(frm);
		if (!frm.doc.party_type || !frm.doc.party) {
			frm.set_value("party_name", "");
			return;
		}
		if (frm.doc.party_type === "Lead") {
			frappe.db.get_value("Lead", frm.doc.party, ["lead_name", "company_name"], (r) => {
				if (r) {
					frm.set_value("party_name", r.company_name || r.lead_name || frm.doc.party);
				}
			});
		} else if (frm.doc.party_type === "Customer") {
			frappe.db.get_value("Customer", frm.doc.party, "customer_name", (r) => {
				if (r) {
					frm.set_value("party_name", r.customer_name || frm.doc.party);
				}
			});
		}
	},
});

function render_unsaved_address_and_contact_notice(frm) {
	const items = [
		{
			wrapper_field: "address_html",
			icon: "map-pin",
			title: __("Save to add or link an Address"),
			description: __("Save this Site Visit first to manage addresses."),
		},
		{
			wrapper_field: "contact_html",
			icon: "user",
			title: __("Save to add or link a Contact"),
			description: __("Save this Site Visit first to manage contacts."),
		},
	];

	for (const { wrapper_field, icon, title, description } of items) {
		const field = frm.fields_dict[wrapper_field];
		if (!field) continue;
		$(field.wrapper).html(
			frappe.ui.empty_state.html({
				icon,
				title,
				description,
			})
		);
	}
}

function add_select_existing_buttons(frm) {
	const groups = [
		{ doctype: "Address", wrapper_field: "address_html", button_selector: ".btn-address" },
		{ doctype: "Contact", wrapper_field: "contact_html", button_selector: ".btn-contact" },
	];

	for (const { doctype, wrapper_field, button_selector } of groups) {
		const field = frm.fields_dict[wrapper_field];
		if (!field) continue;

		const $wrapper = $(field.wrapper);
		const $new_btn = $wrapper.find(button_selector);
		if (!$new_btn.length) continue;

		$wrapper.find(`.btn-select-existing-${doctype.toLowerCase()}`).remove();
		const $existing_btn = $(
			frappe.ui.button.html({
				label: __("Select Existing"),
				icon: "link",
				size: "sm",
				css_class: `btn-select-existing-${doctype.toLowerCase()} ml-2`,
			})
		);
		$existing_btn.on("click", () => open_select_existing_dialog(frm, doctype));
		$new_btn.after($existing_btn);
	}
}

function open_select_existing_dialog(frm, doctype) {
	const has_party = Boolean(frm.doc.party_type && frm.doc.party);
	const fieldname = doctype.toLowerCase();
	const query_method =
		doctype === "Address"
			? "frappe.contacts.doctype.address.address.address_query"
			: "frappe.contacts.doctype.contact.contact.contact_query";

	const fields = [];
	if (has_party) {
		fields.push({
			fieldname: "filter_by_party",
			fieldtype: "Check",
			label: __("Filter by {0} ({1})", [
				frm.doc.party_type,
				frm.doc.party_name || frm.doc.party,
			]),
			default: 1,
			onchange: () => {
				dialog.set_value(fieldname, "");
			},
		});
	}

	fields.push({
		fieldname,
		fieldtype: "Link",
		label: __(doctype),
		options: doctype,
		reqd: 1,
		get_query: () => {
			if (has_party && dialog.get_value("filter_by_party")) {
				return {
					query: query_method,
					filters: {
						link_doctype: frm.doc.party_type,
						link_name: frm.doc.party,
					},
				};
			}
			return {};
		},
	});

	const dialog = new frappe.ui.Dialog({
		title: __("Select Existing {0}", [__(doctype)]),
		fields,
		primary_action_label: __("Link {0}", [__(doctype)]),
		primary_action(values) {
			dialog.hide();
			frm.call("link_existing_address_or_contact", {
				doctype,
				name: values[fieldname],
			}).then(() => {
				frappe.show_alert({
					message: __("{0} linked", [__(doctype)]),
					indicator: "green",
				});
				frm.reload_doc();
			});
		},
	});

	dialog.show();
}

function clear_party_links(frm) {
	frm.set_value("opportunity", "");
	frm.set_value("project", "");
}

function run_geolocation_action(frm, { method, freeze_message, alert_message, indicator }) {
	frappe.dom.freeze(freeze_message);
	capture_geolocation(async (geo_json) => {
		try {
			await frm.call(method, { location: geo_json });
			await frm.reload_doc();
			frappe.show_alert({ message: alert_message, indicator });
		} finally {
			frappe.dom.unfreeze();
		}
	});
}

function capture_geolocation(callback) {
	if (!navigator.geolocation) {
		callback(null);
		return;
	}
	navigator.geolocation.getCurrentPosition(
		(pos) => {
			const geojson = JSON.stringify({
				type: "FeatureCollection",
				features: [
					{
						type: "Feature",
						properties: {},
						geometry: {
							type: "Point",
							coordinates: [pos.coords.longitude, pos.coords.latitude],
						},
					},
				],
			});
			callback(geojson);
		},
		() => {
			callback(null);
		},
		{ enableHighAccuracy: true, timeout: 8000 }
	);
}
