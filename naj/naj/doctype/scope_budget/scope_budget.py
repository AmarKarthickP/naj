# Copyright (c) 2026, Amar Karthick P and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

INTERNAL_REVISION = "Internal Revision (Non-Billable)"


class ScopeBudget(Document):
	def validate(self):
		self.set_party_name()
		self.calculate_items()
		self.calculate_budget()

	def set_party_name(self):
		if not self.party_type or not self.party:
			self.party_name = ""
			return
		if self.party_type == "Customer":
			self.party_name = frappe.db.get_value("Customer", self.party, "customer_name") or self.party
		elif self.party_type == "Lead":
			self.party_name = frappe.db.get_value("Lead", self.party, "lead_name") or self.party

	def calculate_items(self):
		actual_cost = 0.0
		items_total = 0.0
		is_internal = self.revision_type == INTERNAL_REVISION

		for row in self.items:
			qty = flt(row.qty)
			unit_cost = flt(row.unit_cost)
			margin_percent = flt(row.margin_percent)

			row.actual_amount = flt(qty * unit_cost, 2)

			if is_internal:
				if row.billable_qty is None:
					row.billable_qty = 0.0
				row.selling_rate = flt(row.selling_rate, 4)
				row.amount = flt(flt(row.billable_qty) * row.selling_rate, 2)
			else:
				if row.billable_qty is None:
					row.billable_qty = qty
				billable_qty = flt(row.billable_qty)
				row.selling_rate = flt(unit_cost * (1.0 + margin_percent / 100.0), 4)
				row.amount = flt(billable_qty * row.selling_rate, 2)

			actual_cost += row.actual_amount
			items_total += flt(row.amount)

		self.actual_cost = flt(actual_cost, 2)
		self.items_total_amount = flt(items_total, 2)

	def calculate_budget(self):
		base = flt(self.actual_cost)
		is_internal = self.revision_type == INTERNAL_REVISION

		if not is_internal:
			for pct_field, amt_field in (
				("overhead_percent", "overhead_amount"),
				("contingency_percent", "contingency_amount"),
				("engineering_overhead_percent", "engineering_overhead_amount"),
			):
				pct = flt(self.get(pct_field))
				amt = flt(self.get(amt_field))

				if base > 0:
					if self.has_value_changed(amt_field) and not self.has_value_changed(pct_field):
						self.set(pct_field, flt((amt / base) * 100.0, 4))
					else:
						self.set(amt_field, flt(base * pct / 100.0, 2))
				else:
					self.set(amt_field, flt(amt, 2))

		total_overheads = (
			flt(self.overhead_amount)
			+ flt(self.contingency_amount)
			+ flt(self.engineering_overhead_amount)
		)

		if not is_internal:
			self.amount = flt(flt(self.items_total_amount) + total_overheads, 2)
			sow_qty = flt(self.qty) or 1.0
			self.selling_rate = flt(self.amount / sow_qty, 4)
		else:
			self.amount = flt(self.amount, 2)
			self.selling_rate = flt(self.selling_rate, 4)

		self.gross_profit_amount = flt(flt(self.amount) - base, 2)
		self.gross_profit_percent = (
			flt((self.gross_profit_amount / self.amount) * 100.0, 2) if self.amount else 0.0
		)

		self.net_profit_amount = flt(self.gross_profit_amount - total_overheads, 2)
		self.net_profit_percent = (
			flt((self.net_profit_amount / self.amount) * 100.0, 2) if self.amount else 0.0
		)


def _build_snapshot_dict(pb_doc, sow_row):
	"""Return a read-only Scope Budget dict from a Submitted/Cancelled Project Budget snapshot."""
	sb_meta = {}
	if sow_row.scope_budget and frappe.db.exists("Scope Budget", sow_row.scope_budget):
		sb_doc = frappe.get_doc("Scope Budget", sow_row.scope_budget)
		sb_meta = {
			"name": sb_doc.name,
			"categories_json": sb_doc.categories_json,
			"overhead_percent": sb_doc.overhead_percent,
			"overhead_amount": sb_doc.overhead_amount,
			"contingency_percent": sb_doc.contingency_percent,
			"contingency_amount": sb_doc.contingency_amount,
			"engineering_overhead_percent": sb_doc.engineering_overhead_percent,
			"engineering_overhead_amount": sb_doc.engineering_overhead_amount,
		}

	items = [
		{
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
		}
		for item in pb_doc.items
		if item.sow_row_name == sow_row.name
		or (not item.sow_row_name and item.scope_of_work == sow_row.item_code)
	]

	categories = sorted({i["category"] for i in items if i.get("category")})
	categories_json = sb_meta.get("categories_json") or json.dumps(
		[{"name": c, "item_group": ""} for c in categories]
	)

	actual_cost = flt(sow_row.actual_cost, 2)
	amount = flt(sow_row.amount, 2)
	total_overheads = (
		flt(sb_meta.get("overhead_amount"))
		+ flt(sb_meta.get("contingency_amount"))
		+ flt(sb_meta.get("engineering_overhead_amount"))
	)
	gross_profit = flt(amount - actual_cost, 2)
	net_profit = flt(gross_profit - total_overheads, 2)

	return {
		"name": sb_meta.get("name") or sow_row.scope_budget or "",
		"project_budget": pb_doc.name,
		"pb_sow_row": sow_row.name,
		"revision_type": pb_doc.revision_type,
		"sow_item_code": sow_row.item_code,
		"sow_item_name": sow_row.item_name,
		"qty": sow_row.qty or 1,
		"uom": sow_row.uom,
		"company": pb_doc.company,
		"party_type": pb_doc.party_type,
		"party": pb_doc.party,
		"party_name": pb_doc.party_name,
		"sales_order": pb_doc.sales_order,
		"project": pb_doc.project,
		"description": sow_row.description,
		"categories_json": categories_json,
		"items": items,
		"overhead_percent": flt(sb_meta.get("overhead_percent")),
		"overhead_amount": flt(sb_meta.get("overhead_amount"), 2),
		"contingency_percent": flt(sb_meta.get("contingency_percent")),
		"contingency_amount": flt(sb_meta.get("contingency_amount"), 2),
		"engineering_overhead_percent": flt(sb_meta.get("engineering_overhead_percent")),
		"engineering_overhead_amount": flt(sb_meta.get("engineering_overhead_amount"), 2),
		"actual_cost": actual_cost,
		"items_total_amount": flt(sum(flt(i["amount"]) for i in items), 2),
		"gross_profit_amount": gross_profit,
		"gross_profit_percent": flt((gross_profit / amount) * 100.0, 2) if amount else 0.0,
		"net_profit_amount": net_profit,
		"net_profit_percent": flt((net_profit / amount) * 100.0, 2) if amount else 0.0,
		"selling_rate": flt(sow_row.selling_rate, 4),
		"amount": amount,
	}


@frappe.whitelist()
def get_or_create_scope_budget(project_budget: str, sow_row_name: str):
	"""Return the Scope Budget for a Project Budget SOW row, creating one if missing."""
	pb_doc = frappe.get_doc("Project Budget", project_budget)
	sow_row = next((r for r in pb_doc.scope_of_work if r.name == sow_row_name), None)
	if not sow_row:
		frappe.throw(
			_("Scope of Work row {0} not found in Project Budget {1}").format(sow_row_name, project_budget)
		)

	if pb_doc.docstatus != 0:
		return _build_snapshot_dict(pb_doc, sow_row)

	if sow_row.scope_budget and frappe.db.exists("Scope Budget", sow_row.scope_budget):
		sb_doc = frappe.get_doc("Scope Budget", sow_row.scope_budget)
		changed = False
		for attr, val in (
			("project_budget", pb_doc.name),
			("pb_sow_row", sow_row.name),
			("revision_type", pb_doc.revision_type),
			("sales_order", pb_doc.sales_order),
			("project", pb_doc.project),
		):
			if sb_doc.get(attr) != val:
				sb_doc.set(attr, val)
				changed = True

		if pb_doc.revision_type != INTERNAL_REVISION:
			if flt(sb_doc.qty) != flt(sow_row.qty):
				sb_doc.qty = sow_row.qty
				changed = True
			if sb_doc.sow_item_code != sow_row.item_code:
				sb_doc.sow_item_code = sow_row.item_code
				sb_doc.sow_item_name = sow_row.item_name
				sb_doc.uom = sow_row.uom
				changed = True

		if changed:
			sb_doc.save(ignore_permissions=True)
		return sb_doc.as_dict()

	sb_doc = frappe.get_doc(
		{
			"doctype": "Scope Budget",
			"project_budget": pb_doc.name,
			"pb_sow_row": sow_row.name,
			"revision_type": pb_doc.revision_type,
			"sow_item_code": sow_row.item_code,
			"sow_item_name": sow_row.item_name,
			"qty": sow_row.qty or 1,
			"uom": sow_row.uom,
			"company": pb_doc.company,
			"party_type": pb_doc.party_type,
			"party": pb_doc.party,
			"party_name": pb_doc.party_name,
			"sales_order": pb_doc.sales_order,
			"project": pb_doc.project,
			"description": sow_row.description,
			"categories_json": json.dumps([]),
		}
	)
	sb_doc.insert(ignore_permissions=True)

	frappe.db.set_value("Project Budget Scope of Work", sow_row.name, "scope_budget", sb_doc.name)
	return sb_doc.as_dict()


@frappe.whitelist()
def save_scope_budget(data):
	"""Save Scope Budget from the Budget Dialog and sync back to the Draft Project Budget."""
	if isinstance(data, str):
		data = json.loads(data)

	sb_name = data.get("name")
	if not sb_name or not frappe.db.exists("Scope Budget", sb_name):
		frappe.throw(_("Scope Budget record not found"))

	pb_name = data.get("project_budget")
	if not pb_name or not frappe.db.exists("Project Budget", pb_name):
		frappe.throw(_("Project Budget record not found"))

	pb_doc = frappe.get_doc("Project Budget", pb_name)
	if pb_doc.docstatus != 0:
		frappe.throw(_("Only Draft Project Budgets can be updated."))

	sb_doc = frappe.get_doc("Scope Budget", sb_name)
	sb_doc.project_budget = pb_doc.name
	sb_doc.revision_type = pb_doc.revision_type
	sb_doc.sales_order = pb_doc.sales_order
	sb_doc.project = pb_doc.project

	is_internal = pb_doc.revision_type == INTERNAL_REVISION

	if is_internal:
		for field in ("description", "categories_json"):
			if field in data:
				sb_doc.set(field, data.get(field))
	else:
		for field in (
			"qty",
			"uom",
			"description",
			"categories_json",
			"overhead_percent",
			"overhead_amount",
			"contingency_percent",
			"contingency_amount",
			"engineering_overhead_percent",
			"engineering_overhead_amount",
		):
			if field in data:
				sb_doc.set(field, data.get(field))

	if "items" in data:
		existing_by_name = {r.name: r for r in sb_doc.items}
		existing_by_key = {(r.category, r.item_code): r for r in sb_doc.items}
		sb_doc.set("items", [])

		for item in data.get("items") or []:
			if not item.get("item_code"):
				continue
			old_row = existing_by_name.get(item.get("name")) or existing_by_key.get(
				(item.get("category") or "General", item.get("item_code"))
			)
			new_qty = flt(item.get("qty"))

			if is_internal:
				billable_qty = flt(old_row.billable_qty) if old_row else 0.0
				margin_percent = flt(old_row.margin_percent) if old_row else 0.0
				selling_rate = flt(old_row.selling_rate, 4) if old_row else 0.0
			else:
				if item.get("billable_qty") is not None:
					billable_qty = max(0.0, flt(item.get("billable_qty")))
				elif old_row:
					delta = new_qty - flt(old_row.qty)
					billable_qty = max(0.0, flt(old_row.billable_qty) + delta)
				else:
					billable_qty = new_qty
				margin_percent = flt(item.get("margin_percent"))
				selling_rate = flt(item.get("selling_rate"), 4)

			sb_doc.append(
				"items",
				{
					"category": item.get("category") or "General",
					"item_code": item.get("item_code"),
					"item_name": item.get("item_name"),
					"item_group": item.get("item_group"),
					"description": item.get("description"),
					"uom": item.get("uom"),
					"qty": new_qty,
					"billable_qty": billable_qty,
					"unit_cost": flt(item.get("unit_cost")),
					"margin_percent": margin_percent,
					"selling_rate": selling_rate,
				},
			)

	sb_doc.save(ignore_permissions=True)

	# Sync only the active Draft Project Budget
	pb_doc.reload()
	for sow_row in pb_doc.scope_of_work:
		if sow_row.scope_budget == sb_doc.name:
			if not is_internal:
				sow_row.qty = sb_doc.qty
			sow_row.description = sb_doc.description
	pb_doc.sync_from_scope_budgets()
	pb_doc.save(ignore_permissions=True)

	return {
		"scope_budget": sb_doc.as_dict(),
		"project_budget": pb_doc.as_dict(),
	}
