// Copyright (c) 2026, Amar Karthick P and contributors
// For license information, please see license.txt

const INTERNAL_REVISION = "Internal Revision (Non-Billable)";
const CUSTOMER_REVISION = "Customer Revision (Billable)";
const INITIAL_BASELINE = "Initial Baseline";

frappe.ui.form.on("Project Budget", {
	setup(frm) {
		frm.set_query("party_type", () => ({
			filters: {
				name: ["in", ["Lead", "Customer"]],
			},
		}));

		frm.set_query("item_code", "scope_of_work", () => ({
			filters: {
				item_group: "Scope of Work",
				disabled: 0,
			},
		}));

		frm.set_query("scope_of_work_template", () => ({
			filters: {
				is_active: 1,
			},
		}));
	},

	refresh(frm) {
		patch_amend_with_revision_dialog(frm);

		if (frm.is_new() && frm.doc.amended_from) {
			if (frappe._pb_pending_amend) {
				const pending = frappe._pb_pending_amend;
				frappe._pb_pending_amend = null;
				frm.set_value("revision_type", pending.revision_type);
				frm.set_value("revision_reason", pending.revision_reason);
			} else if (
				!frm.doc.revision_reason ||
				frm.doc.revision_type === INITIAL_BASELINE
			) {
				prompt_revision_details(frm, (values) => {
					frm.set_value("revision_type", values.revision_type);
					frm.set_value("revision_reason", values.revision_reason);
				});
			}
		}

		const is_internal = frm.doc.revision_type === INTERNAL_REVISION;
		const sow_grid = frm.fields_dict.scope_of_work?.grid;
		if (sow_grid) {
			sow_grid.cannot_add_rows = is_internal;
			sow_grid.cannot_delete_rows = is_internal;
			sow_grid.update_docfield_property("qty", "read_only", is_internal ? 1 : 0);
			sow_grid.update_docfield_property("item_code", "read_only", is_internal ? 1 : 0);
			sow_grid.refresh();
		}
	},

	party_type(frm) {
		frm.set_value("party", "");
		frm.set_value("party_name", "");
	},

	party(frm) {
		if (!frm.doc.party || !frm.doc.party_type) {
			frm.set_value("party_name", "");
			return;
		}
		const target_field = frm.doc.party_type === "Customer" ? "customer_name" : "lead_name";
		frappe.db.get_value(frm.doc.party_type, frm.doc.party, target_field, (r) => {
			if (r) {
				frm.set_value("party_name", r[target_field] || frm.doc.party);
			}
		});
	},

	scope_of_work_template(frm) {
		if (!frm.doc.scope_of_work_template || frm.doc.docstatus !== 0) return;

		frappe.call({
			method: "frappe.client.get",
			args: {
				doctype: "Scope of Work Template",
				name: frm.doc.scope_of_work_template,
			},
			callback(r) {
				if (!r.message) return;
				const template = r.message;
				frm.clear_table("scope_of_work");
				(template.scope_of_work || []).forEach((row) => {
					const child = frm.add_child("scope_of_work");
					child.item_code = row.item_code;
					child.item_name = row.item_name;
					child.description = row.description;
					child.uom = row.uom;
					child.qty = row.qty || 1;
				});
				frm.refresh_field("scope_of_work");
			},
		});
	},
});

function patch_amend_with_revision_dialog(frm) {
	if (frm._pb_amend_patched) return;
	frm._pb_amend_patched = true;

	const orig_amend = frm.amend_doc.bind(frm);
	frm.amend_doc = function () {
		prompt_revision_details(frm, (values) => {
			frappe._pb_pending_amend = values;
			orig_amend();
		});
	};
}

function prompt_revision_details(frm, on_confirm) {
	const d = new frappe.ui.Dialog({
		title: __("Project Budget Revision"),
		fields: [
			{
				fieldname: "revision_type",
				fieldtype: "Select",
				label: __("Revision Type"),
				options: [CUSTOMER_REVISION, INTERNAL_REVISION].join("\n"),
				reqd: 1,
			},
			{
				fieldname: "revision_reason",
				fieldtype: "Small Text",
				label: __("Reason"),
				reqd: 1,
			},
		],
		primary_action_label: __("Proceed to Amend"),
		primary_action(values) {
			if (!values.revision_type || !(values.revision_reason || "").trim()) {
				frappe.msgprint(__("Both Revision Type and Reason are required to amend."));
				return;
			}
			d.hide();
			on_confirm({
				revision_type: values.revision_type,
				revision_reason: values.revision_reason.trim(),
			});
		},
	});
	d.show();
}

frappe.ui.form.on("Project Budget Scope of Work", {
	qty(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (frm.doc.revision_type !== INTERNAL_REVISION) {
			frappe.model.set_value(cdt, cdn, "amount", flt(row.qty) * flt(row.selling_rate));
		}
	},

	budget(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.item_code) {
			frappe.msgprint(__("Please select a Scope of Work Item first."));
			return;
		}

		const proceed = () => open_budget_dialog(frm, cdt, cdn);

		if (frm.is_new() || frm.is_dirty()) {
			frm.save().then(() => {
				proceed();
			});
		} else {
			proceed();
		}
	},
});

function inject_budget_dialog_styles() {
	if (document.getElementById("pb-budget-dialog-styles")) return;
	const style = document.createElement("style");
	style.id = "pb-budget-dialog-styles";
	style.textContent = `
		.settings-dialog-wrapper .settings-dialog-panels {
			min-width: 0;
		}
		.pb-budget-dialog .settings-dialog-sidebar-header > span:first-child {
			display: none;
		}
		.pb-budget-dialog [data-fieldname="apply_margin"] {
			margin-top: 14px;
		}
	`;
	document.head.appendChild(style);
}

function open_budget_dialog(frm, cdt, cdn) {
	const sow_row = locals[cdt][cdn];
	inject_budget_dialog_styles();

	frappe.call({
		method: "naj.naj.doctype.scope_budget.scope_budget.get_or_create_scope_budget",
		args: {
			project_budget: frm.doc.name,
			sow_row_name: sow_row.name,
		},
		freeze: true,
		freeze_message: __("Loading Scope Budget..."),
		callback(r) {
			if (!r.message) return;
			show_budget_dialog(frm, sow_row, r.message);
		},
	});
}

function show_budget_dialog(frm, sow_row, sb_doc) {
	const is_readonly = frm.doc.docstatus !== 0;
	const is_internal = frm.doc.revision_type === INTERNAL_REVISION;
	const currency = frappe.defaults.get_default("currency") || "AED";

	let categories = [];
	try {
		categories = JSON.parse(sb_doc.categories_json || "[]") || [];
	} catch {
		categories = [];
	}
	const cat_map = new Map();
	categories.forEach((c) => {
		if (c && c.name) cat_map.set(c.name, { name: c.name, item_group: c.item_group || "" });
	});
	(sb_doc.items || []).forEach((item) => {
		const cat = item.category || "General";
		if (!cat_map.has(cat)) {
			cat_map.set(cat, { name: cat, item_group: "" });
		}
	});

	const state = {
		categories: Array.from(cat_map.values()),
		sb: Object.assign({}, sb_doc),
		items: (sb_doc.items || []).map((i) => Object.assign({}, i)),
	};

	let dialog;
	let syncing_budget_fields = false;

	function sync_category_panels_to_state() {
		if (!dialog) return;
		const updated_items = [];
		state.categories.forEach((cat) => {
			const panel = dialog.get_panel(`cat:${cat.name}`);
			const table_field = panel?.get_field("items");
			if (table_field?.grid) {
				(table_field.grid.data || []).forEach((row) => {
					updated_items.push(Object.assign({}, row, { category: cat.name }));
				});
			} else {
				state.items
					.filter((i) => i.category === cat.name)
					.forEach((row) => updated_items.push(row));
			}
		});
		state.items = updated_items;
	}

	function recalculate_all() {
		sync_category_panels_to_state();
		let actual_cost = 0;
		let items_total = 0;

		state.items.forEach((row) => {
			const qty = flt(row.qty);
			const unit_cost = flt(row.unit_cost);
			const margin_pct = flt(row.margin_percent);
			row.actual_amount = flt(qty * unit_cost, 2);

			if (is_internal) {
				if (row.billable_qty === undefined || row.billable_qty === null) {
					row.billable_qty = 0;
				}
				row.selling_rate = flt(row.selling_rate, 4);
				row.amount = flt(flt(row.billable_qty) * row.selling_rate, 2);
			} else {
				if (row.billable_qty === undefined || row.billable_qty === null) {
					row.billable_qty = qty;
				}
				row.selling_rate = flt(unit_cost * (1 + margin_pct / 100), 4);
				row.amount = flt(flt(row.billable_qty) * row.selling_rate, 2);
			}
			actual_cost += row.actual_amount;
			items_total += flt(row.amount);
		});

		state.sb.actual_cost = flt(actual_cost, 2);
		state.sb.items_total_amount = flt(items_total, 2);

		const base = state.sb.actual_cost;
		if (!is_internal && base > 0) {
			state.sb.overhead_amount = flt(base * (flt(state.sb.overhead_percent) / 100), 2);
			state.sb.contingency_amount = flt(base * (flt(state.sb.contingency_percent) / 100), 2);
			state.sb.engineering_overhead_amount = flt(
				base * (flt(state.sb.engineering_overhead_percent) / 100),
				2
			);
		}

		const total_overheads =
			flt(state.sb.overhead_amount) +
			flt(state.sb.contingency_amount) +
			flt(state.sb.engineering_overhead_amount);

		if (!is_internal) {
			state.sb.amount = flt(items_total + total_overheads, 2);
			const sow_qty = flt(state.sb.qty) || 1;
			state.sb.selling_rate = flt(state.sb.amount / sow_qty, 4);
		}

		state.sb.gross_profit_amount = flt(flt(state.sb.amount) - base, 2);
		state.sb.gross_profit_percent = state.sb.amount
			? flt((state.sb.gross_profit_amount / state.sb.amount) * 100, 2)
			: 0;

		state.sb.net_profit_amount = flt(state.sb.gross_profit_amount - total_overheads, 2);
		state.sb.net_profit_percent = state.sb.amount
			? flt((state.sb.net_profit_amount / state.sb.amount) * 100, 2)
			: 0;
	}

	const common_actions = () => {
		const actions = [];
		if (!is_readonly) {
			actions.push({
				label: __("Add Category"),
				click() {
					prompt_add_category();
				},
			});
			actions.push({
				label: __("Save"),
				variant: "solid",
				click() {
					save_budget();
				},
			});
		}
		return actions;
	};

	function make_details_tab() {
		return {
			id: "details",
			label: __("Details"),
			title: __("Details"),
			description: __("Scope of Work details and project references"),
			actions: common_actions(),
			fields: [
				{
					fieldname: "sow_item_code",
					fieldtype: "Data",
					label: __("Item Code"),
					default: state.sb.sow_item_code || "",
					read_only: 1,
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "sow_item_name",
					fieldtype: "Data",
					label: __("Item Name"),
					default: state.sb.sow_item_name || "",
					read_only: 1,
				},
				{ fieldtype: "Section Break" },
				{
					fieldname: "qty",
					fieldtype: "Float",
					label: __("Qty"),
					default: flt(state.sb.qty) || 1,
					read_only: is_readonly || is_internal ? 1 : 0,
					onchange() {
						state.sb.qty = flt(this.get_value()) || 1;
						recalculate_all();
					},
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "uom",
					fieldtype: "Data",
					label: __("UOM"),
					default: state.sb.uom || "",
					read_only: 1,
				},
				{ fieldtype: "Section Break", label: __("References") },
				{
					fieldname: "project_budget",
					fieldtype: "Data",
					label: __("Project Budget"),
					default: state.sb.project_budget || frm.doc.name || "",
					read_only: 1,
				},
				{
					fieldname: "party_name",
					fieldtype: "Data",
					label: __("Party"),
					default: state.sb.party_name || state.sb.party || "",
					read_only: 1,
				},
				{
					fieldname: "sales_order",
					fieldtype: "Data",
					label: __("Sales Order"),
					default: state.sb.sales_order || "",
					read_only: 1,
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "sb_name",
					fieldtype: "Data",
					label: __("Scope Budget"),
					default: state.sb.name || "",
					read_only: 1,
				},
				{
					fieldname: "project",
					fieldtype: "Data",
					label: __("Project"),
					default: state.sb.project || "",
					read_only: 1,
				},
				{
					fieldname: "company",
					fieldtype: "Data",
					label: __("Company"),
					default: state.sb.company || "",
					read_only: 1,
				},
				{ fieldtype: "Section Break" },
				{
					fieldname: "description",
					fieldtype: "Small Text",
					label: __("Description"),
					default: state.sb.description || "",
					read_only: is_readonly ? 1 : 0,
					onchange() {
						state.sb.description = this.get_value();
					},
				},
			],
		};
	}

	function make_category_tab(cat) {
		const cat_name = cat.name;
		const cat_rows = state.items
			.filter((i) => i.category === cat_name)
			.map((r) => Object.assign({}, r));

		const actions = common_actions();
		if (!is_readonly) {
			actions.unshift({
				label: __("Remove Category"),
				theme: "red",
				click() {
					sync_category_panels_to_state();
					const remaining = state.items.filter((i) => i.category === cat_name && i.item_code);
					if (remaining.length) {
						frappe.msgprint(__("Remove all items from this category before deleting it."));
						return;
					}
					state.categories = state.categories.filter((c) => c.name !== cat_name);
					state.items = state.items.filter((i) => i.category !== cat_name);
					dialog.reset(build_tabs(), "details");
				},
			});
		}

		const update_row_and_summary = (panel, row, old_qty) => {
			if (row) {
				const qty = flt(row.qty);
				const unit_cost = flt(row.unit_cost);
				const margin_pct = flt(row.margin_percent);
				row.actual_amount = flt(qty * unit_cost, 2);

				if (is_internal) {
					if (row.billable_qty === undefined || row.billable_qty === null) {
						row.billable_qty = 0;
					}
					row.selling_rate = flt(row.selling_rate, 4);
					row.amount = flt(flt(row.billable_qty) * row.selling_rate, 2);
				} else {
					if (row.billable_qty === undefined || row.billable_qty === null) {
						row.billable_qty = qty;
					} else if (old_qty !== undefined) {
						const delta = qty - flt(old_qty);
						row.billable_qty = Math.max(0, flt(row.billable_qty) + delta);
					}
					row.selling_rate = flt(unit_cost * (1 + margin_pct / 100), 4);
					row.amount = flt(flt(row.billable_qty) * row.selling_rate, 2);
				}
			}

			const grid = panel.get_field("items")?.grid;
			const rows = grid ? grid.data || [] : [];
			let actual_sum = 0;
			let total_sum = 0;
			rows.forEach((r) => {
				const q = flt(r.qty);
				const uc = flt(r.unit_cost);
				const mp = flt(r.margin_percent);
				r.actual_amount = flt(q * uc, 2);
				if (!is_internal) {
					if (r.billable_qty === undefined || r.billable_qty === null) {
						r.billable_qty = q;
					}
					r.selling_rate = flt(uc * (1 + mp / 100), 4);
					r.amount = flt(flt(r.billable_qty) * r.selling_rate, 2);
				}
				actual_sum += r.actual_amount;
				total_sum += flt(r.amount);
			});
			const margin_amt = flt(total_sum - actual_sum, 2);
			const eff_margin_pct = actual_sum > 0 ? flt((margin_amt / actual_sum) * 100, 2) : 0;

			panel.set_values({
				summary_margin_percent: eff_margin_pct,
				summary_margin_amount: margin_amt,
				summary_actual_amount: actual_sum,
				summary_total_amount: total_sum,
			});
		};

		let init_actual = 0;
		let init_total = 0;
		cat_rows.forEach((r) => {
			init_actual += flt(r.actual_amount);
			init_total += flt(r.amount);
		});
		const init_margin_amt = flt(init_total - init_actual, 2);
		const init_margin_pct = init_actual > 0 ? flt((init_margin_amt / init_actual) * 100, 2) : 0;

		return {
			id: `cat:${cat_name}`,
			label: cat_name,
			title: cat_name,
			description: __("Manage {0} items, costs, and budgets", [cat_name]),
			actions,
			fields: [
				{
					fieldname: "bulk_margin",
					fieldtype: "Percent",
					label: __("Margin % (All Items)"),
					default: init_margin_pct,
					read_only: is_readonly || is_internal ? 1 : 0,
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "apply_margin",
					fieldtype: "Button",
					label: __("Apply Margin to All Items"),
					hidden: is_readonly || is_internal ? 1 : 0,
					click() {
						const panel = dialog.get_panel(`cat:${cat_name}`);
						const pct = flt(panel.get_value("bulk_margin"));
						const grid = panel.get_field("items")?.grid;
						if (grid) {
							(grid.data || []).forEach((r) => {
								r.margin_percent = pct;
							});
							update_row_and_summary(panel);
							grid.refresh();
						}
					},
				},
				{ fieldtype: "Section Break" },
				{
					fieldname: "items",
					fieldtype: "Table",
					label: __("Items"),
					cannot_add_rows: is_readonly,
					cannot_delete_rows: is_readonly,
					in_place_edit: true,
					data: cat_rows,
					fields: [
						{
							fieldname: "item_code",
							fieldtype: "Link",
							options: "Item",
							label: __("Item Code"),
							in_list_view: 1,
							reqd: 1,
							columns: 2,
							get_query: () => {
								const filters = { disabled: 0 };
								if (cat.item_group) filters.item_group = cat.item_group;
								return { filters };
							},
							onchange() {
								const row = this.doc;
								const val = this.get_value();
								if (!row || !val) return;
								const panel = dialog.get_panel(`cat:${cat_name}`);
								frappe.call({
									method: "naj.naj.doctype.scope_estimation.scope_estimation.get_item_details_for_estimation",
									args: { item_code: val, company: state.sb.company },
									callback(res) {
										if (res.message) {
											row.item_name = res.message.item_name || "";
											row.uom = res.message.uom || "";
											row.item_group = res.message.item_group || "";
											row.description = res.message.description || "";
											row.unit_cost = flt(res.message.unit_cost);
											if (!row.qty) row.qty = 1;
											if (row.billable_qty === undefined || row.billable_qty === null) {
												row.billable_qty = is_internal ? 0 : row.qty;
											}
											if (row.margin_percent === undefined) {
												row.margin_percent = is_internal
													? 0
													: flt(panel.get_value("bulk_margin"));
											}
											update_row_and_summary(panel, row);
											panel.get_field("items")?.grid?.refresh();
										}
									},
								});
							},
						},
						{
							fieldname: "item_name",
							fieldtype: "Data",
							label: __("Item Name"),
							in_list_view: 1,
							columns: 2,
						},
						{
							fieldname: "uom",
							fieldtype: "Link",
							options: "UOM",
							label: __("UOM"),
							in_list_view: 1,
							columns: 1,
						},
						{
							fieldname: "qty",
							fieldtype: "Float",
							label: __("Qty"),
							in_list_view: 1,
							default: 1,
							columns: 1,
							onchange() {
								const panel = dialog.get_panel(`cat:${cat_name}`);
								const row = this.doc;
								const prev_qty = row._prev_qty !== undefined ? row._prev_qty : row.qty;
								update_row_and_summary(panel, row, prev_qty);
								row._prev_qty = flt(row.qty);
								panel.get_field("items")?.grid?.refresh();
							},
						},
						{
							fieldname: "billable_qty",
							fieldtype: "Float",
							label: __("Billable Qty"),
							read_only: is_readonly || is_internal ? 1 : 0,
							onchange() {
								const panel = dialog.get_panel(`cat:${cat_name}`);
								update_row_and_summary(panel, this.doc);
								panel.get_field("items")?.grid?.refresh();
							},
						},
						{
							fieldname: "unit_cost",
							fieldtype: "Currency",
							label: __("Unit Cost"),
							in_list_view: 1,
							columns: 1,
							onchange() {
								const panel = dialog.get_panel(`cat:${cat_name}`);
								update_row_and_summary(panel, this.doc);
								panel.get_field("items")?.grid?.refresh();
							},
						},
						{
							fieldname: "margin_percent",
							fieldtype: "Percent",
							label: __("Margin %"),
							in_list_view: 1,
							read_only: is_readonly || is_internal ? 1 : 0,
							columns: 1,
							onchange() {
								const panel = dialog.get_panel(`cat:${cat_name}`);
								update_row_and_summary(panel, this.doc);
								panel.get_field("items")?.grid?.refresh();
							},
						},
						{
							fieldname: "selling_rate",
							fieldtype: "Currency",
							label: __("Selling Rate"),
							in_list_view: 1,
							read_only: 1,
							columns: 1,
						},
						{
							fieldname: "amount",
							fieldtype: "Currency",
							label: __("Amount"),
							in_list_view: 1,
							read_only: 1,
							columns: 1,
						},
						{
							fieldname: "item_group",
							fieldtype: "Link",
							options: "Item Group",
							label: __("Item Group"),
							read_only: 1,
						},
						{
							fieldname: "description",
							fieldtype: "Small Text",
							label: __("Description"),
						},
					],
				},
				{ fieldtype: "Section Break", label: __("Category Summary") },
				{
					fieldname: "summary_margin_percent",
					fieldtype: "Percent",
					label: __("Margin %"),
					default: init_margin_pct,
					read_only: 1,
				},
				{
					fieldname: "summary_actual_amount",
					fieldtype: "Currency",
					label: __("Actual Amount"),
					default: init_actual,
					read_only: 1,
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "summary_margin_amount",
					fieldtype: "Currency",
					label: __("Margin Amount"),
					default: init_margin_amt,
					read_only: 1,
				},
				{
					fieldname: "summary_total_amount",
					fieldtype: "Currency",
					label: __("Total Amount"),
					default: init_total,
					read_only: 1,
				},
			],
			on_activate(panel) {
				const grid = panel.get_field("items")?.grid;
				if (grid) {
					(grid.data || []).forEach((r) => {
						r._prev_qty = flt(r.qty);
					});
				}
				update_row_and_summary(panel);
			},
		};
	}

	function sync_budget_panel_values(panel) {
		if (!panel || !panel.fieldgroup) return;
		recalculate_all();
		syncing_budget_fields = true;
		panel
			.set_values({
				overhead_percent: flt(state.sb.overhead_percent, 2),
				overhead_amount: flt(state.sb.overhead_amount, 2),
				contingency_percent: flt(state.sb.contingency_percent, 2),
				contingency_amount: flt(state.sb.contingency_amount, 2),
				engineering_overhead_percent: flt(state.sb.engineering_overhead_percent, 2),
				engineering_overhead_amount: flt(state.sb.engineering_overhead_amount, 2),
				actual_cost: flt(state.sb.actual_cost, 2),
				items_total_amount: flt(state.sb.items_total_amount, 2),
				gross_profit_percent: flt(state.sb.gross_profit_percent, 2),
				gross_profit_amount: flt(state.sb.gross_profit_amount, 2),
				net_profit_percent: flt(state.sb.net_profit_percent, 2),
				net_profit_amount: flt(state.sb.net_profit_amount, 2),
				selling_rate: flt(state.sb.selling_rate, 4),
				amount: flt(state.sb.amount, 2),
			})
			.finally(() => {
				syncing_budget_fields = false;
			});
	}

	function make_budget_tab() {
		const lock_selling = is_readonly || is_internal ? 1 : 0;

		const bind_pct = (pct_field, amt_field) =>
			function () {
				if (syncing_budget_fields || is_internal) return;
				const pct = flt(this.get_value());
				state.sb[pct_field] = pct;
				state.sb[amt_field] = flt(flt(state.sb.actual_cost) * (pct / 100), 2);
				sync_budget_panel_values(dialog.get_panel("budget"));
			};

		const bind_amt = (amt_field, pct_field) =>
			function () {
				if (syncing_budget_fields || is_internal) return;
				const amt = flt(this.get_value());
				state.sb[amt_field] = amt;
				const base = flt(state.sb.actual_cost);
				state.sb[pct_field] = base > 0 ? flt((amt / base) * 100, 4) : 0;
				sync_budget_panel_values(dialog.get_panel("budget"));
			};

		return {
			id: "budget",
			label: __("Budget"),
			title: __("Budget"),
			description: is_internal
				? __("Internal Revision: Actual cost & profit update while selling rate and amount stay locked")
				: __("Overheads, profitability, and final SOW selling rate"),
			actions: common_actions(),
			fields: [
				{
					fieldname: "overhead_percent",
					fieldtype: "Percent",
					label: __("Overhead %"),
					default: flt(state.sb.overhead_percent, 2),
					read_only: lock_selling,
					onchange: bind_pct("overhead_percent", "overhead_amount"),
				},
				{
					fieldname: "overhead_amount",
					fieldtype: "Currency",
					label: __("Overhead Amount"),
					default: flt(state.sb.overhead_amount, 2),
					read_only: lock_selling,
					onchange: bind_amt("overhead_amount", "overhead_percent"),
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "contingency_percent",
					fieldtype: "Percent",
					label: __("Contingency %"),
					default: flt(state.sb.contingency_percent, 2),
					read_only: lock_selling,
					onchange: bind_pct("contingency_percent", "contingency_amount"),
				},
				{
					fieldname: "contingency_amount",
					fieldtype: "Currency",
					label: __("Contingency Amount"),
					default: flt(state.sb.contingency_amount, 2),
					read_only: lock_selling,
					onchange: bind_amt("contingency_amount", "contingency_percent"),
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "engineering_overhead_percent",
					fieldtype: "Percent",
					label: __("Engineering Overhead %"),
					default: flt(state.sb.engineering_overhead_percent, 2),
					read_only: lock_selling,
					onchange: bind_pct("engineering_overhead_percent", "engineering_overhead_amount"),
				},
				{
					fieldname: "engineering_overhead_amount",
					fieldtype: "Currency",
					label: __("Engineering Overhead Amount"),
					default: flt(state.sb.engineering_overhead_amount, 2),
					read_only: lock_selling,
					onchange: bind_amt("engineering_overhead_amount", "engineering_overhead_percent"),
				},
				{ fieldtype: "Section Break", label: __("Cost & Profitability") },
				{
					fieldname: "actual_cost",
					fieldtype: "Currency",
					label: __("Actual Cost of SOW"),
					default: flt(state.sb.actual_cost, 2),
					read_only: 1,
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "gross_profit_percent",
					fieldtype: "Percent",
					label: __("Gross Profit %"),
					default: flt(state.sb.gross_profit_percent, 2),
					read_only: 1,
				},
				{
					fieldname: "gross_profit_amount",
					fieldtype: "Currency",
					label: __("Gross Profit Amount"),
					default: flt(state.sb.gross_profit_amount, 2),
					read_only: 1,
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "net_profit_percent",
					fieldtype: "Percent",
					label: __("Net Profit %"),
					default: flt(state.sb.net_profit_percent, 2),
					read_only: 1,
				},
				{
					fieldname: "net_profit_amount",
					fieldtype: "Currency",
					label: __("Net Profit Amount"),
					default: flt(state.sb.net_profit_amount, 2),
					read_only: 1,
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "selling_rate",
					fieldtype: "Currency",
					label: __("Selling Rate"),
					default: flt(state.sb.selling_rate, 4),
					read_only: 1,
				},
				{
					fieldname: "amount",
					fieldtype: "Currency",
					label: __("Amount"),
					default: flt(state.sb.amount, 2),
					read_only: 1,
				},
			],
			on_activate(panel) {
				sync_budget_panel_values(panel);
			},
		};
	}

	function build_tabs() {
		const groups = [
			{
				items: [make_details_tab()],
			},
			{
				items: state.categories.map((cat) => make_category_tab(cat)),
			},
			{
				items: [make_budget_tab()],
			},
		];
		return groups.filter((g) => g.items.length > 0);
	}

	function prompt_add_category() {
		let item_groups = [];
		let auto_matched_group = "";

		const find_matching_item_group = (val) => {
			const clean = (val || "").trim().toLowerCase();
			if (!clean) return "";
			const match = item_groups.find((g) => g.toLowerCase() === clean);
			return match || "";
		};

		const d = new frappe.ui.Dialog({
			title: __("Add Category"),
			fields: [
				{
					fieldname: "category_name",
					fieldtype: "Data",
					label: __("Category Name"),
					reqd: 1,
					description: __("e.g., Raw Materials, Supply Materials, Manpower"),
				},
				{
					fieldname: "item_group",
					fieldtype: "Link",
					label: __("Filter by Item Group (Optional)"),
					options: "Item Group",
				},
			],
			primary_action_label: __("Add"),
			primary_action(values) {
				const name = (values.category_name || "").trim();
				if (!name) return;
				const item_group = values.item_group || find_matching_item_group(name);
				sync_category_panels_to_state();
				if (!state.categories.some((c) => c.name.toLowerCase() === name.toLowerCase())) {
					state.categories.push({ name, item_group });
				}
				d.hide();
				dialog.reset(build_tabs(), `cat:${name}`);
			},
		});

		frappe.db.get_list("Item Group", { fields: ["name"], limit: 500 }).then((rows) => {
			item_groups = (rows || []).map((r) => r.name).filter(Boolean);
			const current = d.get_value("category_name");
			const match = find_matching_item_group(current);
			if (match && !d.get_value("item_group")) {
				auto_matched_group = match;
				d.set_value("item_group", match);
			}
		});

		d.show();

		d.get_field("category_name").$input.on("input", () => {
			const match = find_matching_item_group(d.get_value("category_name"));
			const current_group = d.get_value("item_group") || "";
			if (match) {
				auto_matched_group = match;
				if (current_group !== match) {
					d.set_value("item_group", match);
				}
			} else if (auto_matched_group && current_group === auto_matched_group) {
				auto_matched_group = "";
				d.set_value("item_group", "");
			}
		});
	}

	function save_budget() {
		recalculate_all();
		const payload = {
			name: state.sb.name,
			project_budget: frm.doc.name,
			qty: state.sb.qty,
			uom: state.sb.uom,
			description: state.sb.description,
			categories_json: JSON.stringify(state.categories),
			overhead_percent: state.sb.overhead_percent,
			overhead_amount: state.sb.overhead_amount,
			contingency_percent: state.sb.contingency_percent,
			contingency_amount: state.sb.contingency_amount,
			engineering_overhead_percent: state.sb.engineering_overhead_percent,
			engineering_overhead_amount: state.sb.engineering_overhead_amount,
			items: state.items.filter((i) => i.item_code),
		};

		frappe.call({
			method: "naj.naj.doctype.scope_budget.scope_budget.save_scope_budget",
			args: { data: payload },
			freeze: true,
			freeze_message: __("Saving Scope Budget..."),
			callback(r) {
				if (r.message) {
					dialog.hide();
					frm.reload_doc();
					frappe.show_alert({
						message: __("Scope Budget saved and Project Budget updated."),
						indicator: "green",
					});
				}
			},
		});
	}

	recalculate_all();
	dialog = new frappe.ui.SettingsDialog({
		title: __("Budget"),
		default_tab: "details",
		sidebar_header: {
			title: __("Budget"),
		},
		tabs: build_tabs(),
	});

	dialog.$wrapper.addClass("pb-budget-dialog");
	dialog.show();
}
