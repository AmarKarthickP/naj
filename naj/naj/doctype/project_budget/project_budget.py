# Copyright (c) 2026, Amar Karthick P and contributors
# For license information, please see license.txt

import json

import frappe
from erpnext.controllers.accounts_controller import update_child_qty_rate
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, nowdate

INITIAL_BASELINE = "Initial Baseline"
CUSTOMER_REVISION = "Customer Revision (Billable)"
INTERNAL_REVISION = "Internal Revision (Non-Billable)"


class ProjectBudget(Document):
	def validate(self):
		self.validate_party()
		self.set_party_name()
		self.validate_revision()
		self.apply_scope_of_work_template()
		self.sync_from_scope_budgets()

	def on_submit(self):
		if self.revision_type == CUSTOMER_REVISION:
			self.update_sales_order_items()
			self.sync_sales_order_scope_items(is_internal=False)
		elif self.revision_type == INTERNAL_REVISION:
			self.sync_sales_order_scope_items(is_internal=True)

		self.update_project_estimated_costing()

	def on_cancel(self):
		pass

	def validate_party(self):
		if self.party_type and self.party_type not in ("Lead", "Customer"):
			frappe.throw(_("Party Type must be either Lead or Customer"))

	def set_party_name(self):
		if not self.party_type or not self.party:
			self.party_name = ""
			return
		if self.party_type == "Customer":
			self.party_name = frappe.db.get_value("Customer", self.party, "customer_name") or self.party
		elif self.party_type == "Lead":
			self.party_name = frappe.db.get_value("Lead", self.party, "lead_name") or self.party

	def validate_revision(self):
		if self.amended_from:
			if self.revision_type not in (CUSTOMER_REVISION, INTERNAL_REVISION):
				frappe.throw(
					_("Revision Type must be {0} or {1} when amending a Project Budget.").format(
						CUSTOMER_REVISION, INTERNAL_REVISION
					)
				)
			if not (self.revision_reason or "").strip():
				frappe.throw(_("Revision Reason is mandatory when amending a Project Budget."))
		else:
			if not self.revision_type:
				self.revision_type = INITIAL_BASELINE

	def apply_scope_of_work_template(self):
		if not self.scope_of_work_template or self.scope_of_work:
			return
		template = frappe.get_doc("Scope of Work Template", self.scope_of_work_template)
		for row in template.scope_of_work:
			self.append(
				"scope_of_work",
				{
					"item_code": row.item_code,
					"item_name": row.item_name,
					"description": row.description,
					"uom": row.uom,
					"qty": row.qty or 1,
				},
			)

	def sync_from_scope_budgets(self):
		"""Rebuild Project Budget Item rows and totals from linked Scope Budgets."""
		self.set("items", [])

		total_actual_cost = 0.0
		total_overheads = 0.0
		total_gross_profit = 0.0
		total_net_profit = 0.0
		total_amount = 0.0

		is_internal = self.revision_type == INTERNAL_REVISION

		for sow_row in self.scope_of_work:
			if sow_row.scope_budget and frappe.db.exists("Scope Budget", sow_row.scope_budget):
				sb = frappe.get_doc("Scope Budget", sow_row.scope_budget)

				sow_row.actual_cost = flt(sb.actual_cost, 2)
				if not is_internal:
					sow_row.selling_rate = flt(sb.selling_rate, 4)
					sow_row.amount = flt(sb.amount, 2)
				else:
					if not flt(sow_row.amount) and flt(sb.amount):
						sow_row.selling_rate = flt(sb.selling_rate, 4)
						sow_row.amount = flt(sb.amount, 2)
					else:
						sow_row.selling_rate = flt(sow_row.selling_rate, 4)
						sow_row.amount = flt(sow_row.amount, 2)

				sb_overheads = (
					flt(sb.overhead_amount)
					+ flt(sb.contingency_amount)
					+ flt(sb.engineering_overhead_amount)
				)
				total_actual_cost += flt(sb.actual_cost)
				total_overheads += sb_overheads
				total_amount += flt(sow_row.amount)

				if not is_internal:
					total_gross_profit += flt(sb.gross_profit_amount)
					total_net_profit += flt(sb.net_profit_amount)
				else:
					sow_gross = flt(sow_row.amount) - flt(sb.actual_cost)
					total_gross_profit += sow_gross
					total_net_profit += sow_gross - sb_overheads

				for item in sb.items:
					self.append(
						"items",
						{
							"scope_of_work": sow_row.item_code,
							"sow_row_name": sow_row.name,
							"category": item.category,
							"item_code": item.item_code,
							"item_name": item.item_name,
							"item_group": item.item_group,
							"description": item.description,
							"uom": item.uom,
							"qty": item.qty,
							"billable_qty": item.billable_qty,
							"unit_cost": item.unit_cost,
							"margin_percent": item.margin_percent,
							"selling_rate": item.selling_rate,
							"actual_amount": item.actual_amount,
							"amount": item.amount,
							"scope_budget": sb.name,
						},
					)
			else:
				if not is_internal:
					sow_row.amount = flt(flt(sow_row.qty) * flt(sow_row.selling_rate), 2)
				total_actual_cost += flt(sow_row.actual_cost)
				total_amount += flt(sow_row.amount)
				total_gross_profit += flt(sow_row.amount) - flt(sow_row.actual_cost)
				total_net_profit += flt(sow_row.amount) - flt(sow_row.actual_cost)

		self.total_actual_cost = flt(total_actual_cost, 2)
		self.total_overheads = flt(total_overheads, 2)
		self.total_gross_profit = flt(total_gross_profit, 2)
		self.total_net_profit = flt(total_net_profit, 2)
		self.total_amount = flt(total_amount, 2)

	def update_sales_order_items(self):
		"""Update Sales Order Items using ERPNext's update_child_qty_rate for Customer Revisions."""
		if not self.sales_order or not frappe.db.exists("Sales Order", self.sales_order):
			frappe.throw(_("Sales Order is required to apply a Customer Revision."))

		so = frappe.get_doc("Sales Order", self.sales_order)
		existing_by_name = {d.name: d for d in so.items}
		existing_by_item = {}
		for d in so.items:
			existing_by_item.setdefault(d.item_code, []).append(d)

		used_so_item_names = set()
		trans_items = []
		sow_rows_needing_link = []

		for sow_row in self.scope_of_work:
			so_item = None
			if sow_row.sales_order_item and sow_row.sales_order_item in existing_by_name:
				so_item = existing_by_name[sow_row.sales_order_item]
			elif sow_row.item_code in existing_by_item:
				for candidate in existing_by_item[sow_row.item_code]:
					if candidate.name not in used_so_item_names:
						so_item = candidate
						break

			row_payload = {
				"item_code": sow_row.item_code,
				"qty": flt(sow_row.qty),
				"rate": flt(sow_row.selling_rate, 4),
				"uom": sow_row.uom,
				"description": sow_row.description or sow_row.item_name,
				"delivery_date": str(
					(so_item.delivery_date if so_item else None)
					or so.delivery_date
					or nowdate()
				),
			}
			if so_item:
				row_payload["docname"] = so_item.name
				used_so_item_names.add(so_item.name)
				if sow_row.sales_order_item != so_item.name:
					sow_row.db_set("sales_order_item", so_item.name, update_modified=False)
			else:
				sow_rows_needing_link.append(sow_row)

			trans_items.append(row_payload)

		update_child_qty_rate("Sales Order", json.dumps(trans_items), self.sales_order)

		if sow_rows_needing_link:
			so.reload()
			linked_names = {r.sales_order_item for r in self.scope_of_work if r.sales_order_item}
			for sow_row in sow_rows_needing_link:
				for so_item in so.items:
					if so_item.item_code == sow_row.item_code and so_item.name not in linked_names:
						sow_row.db_set("sales_order_item", so_item.name, update_modified=False)
						linked_names.add(so_item.name)
						break

	def sync_sales_order_scope_items(self, is_internal: bool = False):
		"""Update Sales Order.custom_scope_items in place, validating against committed qty."""
		if not self.sales_order or not frappe.db.exists("Sales Order", self.sales_order):
			return

		so = frappe.get_doc("Sales Order", self.sales_order)
		if not frappe.get_meta("Sales Order").has_field("custom_scope_items"):
			return

		existing_rows = list(so.get("custom_scope_items") or [])
		row_names = [r.name for r in existing_rows]
		mr_requested_qty = _get_scope_qty_from_child("Material Request Item", row_names, ("custom_sales_order_scope_item", "custom_sales_order_scope_item_copy"))
		po_ordered_qty = _get_scope_qty_from_child("Purchase Order Item", row_names, ("custom_sales_order_scope_item", "custom_sales_order_scope_item_copy"))
		dn_delivered_qty = _get_scope_qty_from_child("Delivery Note Item", row_names, ("custom_against_sales_order_scope_item", "custom_sales_order_scope_item"))

		def row_committed_qty(row) -> float:
			return max(
				flt(row.get("requested_qty")),
				flt(row.get("delivered_qty")),
				flt(mr_requested_qty.get(row.name)),
				flt(po_ordered_qty.get(row.name)),
				flt(dn_delivered_qty.get(row.name)),
			)

		# Index existing rows by (scope_of_work, item_code, category)
		existing_map: dict[tuple, list] = {}
		for r in existing_rows:
			key = (r.scope_of_work, r.item_code, r.category or "")
			existing_map.setdefault(key, []).append(r)

		matched_names = set()
		for pb_item in self.items:
			key = (pb_item.scope_of_work, pb_item.item_code, pb_item.category or "")
			candidates = existing_map.get(key) or []
			existing = next((c for c in candidates if c.name not in matched_names), None)

			new_qty = flt(pb_item.qty)
			if existing:
				matched_names.add(existing.name)
				committed = row_committed_qty(existing)
				if new_qty < committed:
					frappe.throw(
						_(
							"Cannot reduce qty of {0} ({1}) to {2}; {3} is already requested, ordered, or delivered."
						).format(pb_item.item_code, pb_item.scope_of_work, new_qty, committed)
					)
				existing.qty = new_qty
				existing.unit_cost = flt(pb_item.unit_cost)
				existing.actual_amount = flt(pb_item.actual_amount, 2)
				existing.uom = pb_item.uom
				existing.description = pb_item.description
				existing.sow_row_name = pb_item.sow_row_name
				if not is_internal:
					existing.margin_percent = flt(pb_item.margin_percent)
					existing.selling_rate = flt(pb_item.selling_rate, 4)
					existing.amount = flt(pb_item.amount, 2)
			else:
				so.append(
					"custom_scope_items",
					{
						"scope_of_work": pb_item.scope_of_work,
						"sow_row_name": pb_item.sow_row_name,
						"category": pb_item.category,
						"item_code": pb_item.item_code,
						"item_name": pb_item.item_name,
						"item_group": pb_item.item_group,
						"description": pb_item.description,
						"uom": pb_item.uom,
						"qty": new_qty,
						"unit_cost": flt(pb_item.unit_cost),
						"margin_percent": 0.0 if is_internal else flt(pb_item.margin_percent),
						"selling_rate": 0.0 if is_internal else flt(pb_item.selling_rate, 4),
						"actual_amount": flt(pb_item.actual_amount, 2),
						"amount": 0.0 if is_internal else flt(pb_item.amount, 2),
					},
				)

		# Check removed rows
		remaining = []
		for r in so.get("custom_scope_items") or []:
			if not r.name or r.name in matched_names:
				remaining.append(r)
				continue
			committed = row_committed_qty(r)
			if committed > 0:
				frappe.throw(
					_(
						"Cannot remove {0} ({1}); {2} is already requested, ordered, or delivered."
					).format(r.item_code, r.scope_of_work, committed)
				)
		so.set("custom_scope_items", remaining)
		for idx, r in enumerate(so.get("custom_scope_items") or [], start=1):
			r.idx = idx

		so.flags.ignore_validate_update_after_submit = True
		so.save(ignore_permissions=True)

	def update_project_estimated_costing(self):
		if self.project and frappe.db.exists("Project", self.project):
			frappe.db.set_value(
				"Project",
				self.project,
				"estimated_costing",
				flt(self.total_actual_cost, 2),
				update_modified=False,
			)


def _get_scope_qty_from_child(
	child_doctype: str, row_names: list[str], candidate_fields: tuple[str, ...]
) -> dict[str, float]:
	"""Return submitted qty keyed by Sales Order scope item row name from a child table."""
	if not row_names:
		return {}

	meta = frappe.get_meta(child_doctype)
	scope_field = next((f for f in candidate_fields if meta.has_field(f)), None)
	if not scope_field:
		return {}

	rows = frappe.db.sql(
		f"""
		SELECT `{scope_field}` AS scope_item, SUM(qty) AS qty
		FROM `tab{child_doctype}`
		WHERE docstatus = 1
			AND `{scope_field}` IN %s
		GROUP BY `{scope_field}`
		""",
		(tuple(row_names),),
		as_dict=True,
	)
	return {r.scope_item: flt(r.qty) for r in rows}


def create_initial_project_budget_from_sales_order(so_doc):
	"""Auto-create and submit the Initial Baseline Project Budget when a Sales Order is submitted."""
	if frappe.db.exists("Project Budget", {"sales_order": so_doc.name, "docstatus": ["!=", 2]}):
		return None

	# Resolve Bill of Quantity from linked Scope Estimations on custom_scope_items
	boq_name = None
	scope_est_by_sow: dict[str, str] = {}
	for sc_item in so_doc.get("custom_scope_items") or []:
		if sc_item.get("scope_estimation"):
			if sc_item.scope_of_work and sc_item.scope_of_work not in scope_est_by_sow:
				scope_est_by_sow[sc_item.scope_of_work] = sc_item.scope_estimation
			if not boq_name:
				boq_name = frappe.db.get_value("Scope Estimation", sc_item.scope_estimation, "boq")

	if boq_name and so_doc.project and frappe.get_meta("Project").has_field("bill_of_quantity"):
		frappe.db.set_value("Project", so_doc.project, "bill_of_quantity", boq_name, update_modified=False)

	pb = frappe.get_doc(
		{
			"doctype": "Project Budget",
			"company": so_doc.company,
			"date": so_doc.transaction_date or nowdate(),
			"revision_type": INITIAL_BASELINE,
			"party_type": "Customer",
			"party": so_doc.customer,
			"party_name": so_doc.customer_name,
			"sales_order": so_doc.name,
			"project": so_doc.project,
			"bill_of_quantity": boq_name,
		}
	)

	for so_item in so_doc.items:
		se_name = scope_est_by_sow.get(so_item.item_code)
		sb_doc = _create_scope_budget_for_so_item(pb, so_doc, so_item, se_name)
		pb.append(
			"scope_of_work",
			{
				"item_code": so_item.item_code,
				"item_name": so_item.item_name,
				"description": so_item.description,
				"uom": so_item.uom,
				"qty": so_item.qty,
				"actual_cost": sb_doc.actual_cost,
				"selling_rate": sb_doc.selling_rate if se_name else so_item.rate,
				"amount": sb_doc.amount if se_name else so_item.amount,
				"scope_budget": sb_doc.name,
				"sales_order_item": so_item.name,
			},
		)

	pb.insert(ignore_permissions=True)
	for sow_row in pb.scope_of_work:
		if sow_row.scope_budget:
			frappe.db.set_value(
				"Scope Budget",
				sow_row.scope_budget,
				{"project_budget": pb.name, "pb_sow_row": sow_row.name},
				update_modified=False,
			)

	pb.submit()
	return pb


def _create_scope_budget_for_so_item(pb, so_doc, so_item, se_name: str | None):
	"""Create a Scope Budget from a Scope Estimation (or directly from a Sales Order Item)."""
	if se_name and frappe.db.exists("Scope Estimation", se_name):
		se = frappe.get_doc("Scope Estimation", se_name)
		sb = frappe.get_doc(
			{
				"doctype": "Scope Budget",
				"revision_type": INITIAL_BASELINE,
				"sow_item_code": so_item.item_code,
				"sow_item_name": so_item.item_name,
				"qty": so_item.qty or se.qty or 1,
				"uom": so_item.uom or se.uom,
				"company": so_doc.company,
				"party_type": "Customer",
				"party": so_doc.customer,
				"party_name": so_doc.customer_name,
				"sales_order": so_doc.name,
				"project": so_doc.project,
				"description": so_item.description or se.description,
				"categories_json": se.categories_json,
				"overhead_percent": se.overhead_percent,
				"overhead_amount": se.overhead_amount,
				"contingency_percent": se.contingency_percent,
				"contingency_amount": se.contingency_amount,
				"engineering_overhead_percent": se.engineering_overhead_percent,
				"engineering_overhead_amount": se.engineering_overhead_amount,
			}
		)
		for item in se.items:
			sb.append(
				"items",
				{
					"category": item.category,
					"item_code": item.item_code,
					"item_name": item.item_name,
					"item_group": item.item_group,
					"description": item.description,
					"uom": item.uom,
					"qty": item.qty,
					"billable_qty": item.qty,
					"unit_cost": item.unit_cost,
					"margin_percent": item.margin_percent,
					"selling_rate": item.selling_rate,
					"actual_amount": item.actual_amount,
					"amount": item.amount,
				},
			)
		sb.insert(ignore_permissions=True)
		return sb

	# Fallback if no Scope Estimation was linked (e.g., direct Sales Order without BOQ)
	matching_scope_items = [
		r
		for r in (so_doc.get("custom_scope_items") or [])
		if r.scope_of_work == so_item.item_code
	]
	categories = sorted({r.category for r in matching_scope_items if r.category})
	sb = frappe.get_doc(
		{
			"doctype": "Scope Budget",
			"revision_type": INITIAL_BASELINE,
			"sow_item_code": so_item.item_code,
			"sow_item_name": so_item.item_name,
			"qty": so_item.qty or 1,
			"uom": so_item.uom,
			"company": so_doc.company,
			"party_type": "Customer",
			"party": so_doc.customer,
			"party_name": so_doc.customer_name,
			"sales_order": so_doc.name,
			"project": so_doc.project,
			"description": so_item.description,
			"categories_json": json.dumps([{"name": c, "item_group": ""} for c in categories]),
		}
	)
	for r in matching_scope_items:
		sb.append(
			"items",
			{
				"category": r.category or "General",
				"item_code": r.item_code,
				"item_name": r.item_name,
				"item_group": r.item_group,
				"description": r.description,
				"uom": r.uom,
				"qty": r.qty,
				"billable_qty": r.qty,
				"unit_cost": r.unit_cost,
				"margin_percent": r.margin_percent,
				"selling_rate": r.selling_rate,
				"actual_amount": r.actual_amount,
				"amount": r.amount,
			},
		)
	sb.insert(ignore_permissions=True)
	return sb
