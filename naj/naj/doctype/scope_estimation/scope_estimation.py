# Copyright (c) 2026, Amar Karthick P and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class ScopeEstimation(Document):
	def validate(self):
		self.set_party_name()
		self.calculate_items()
		self.calculate_estimation()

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

		for row in self.items:
			qty = flt(row.qty)
			unit_cost = flt(row.unit_cost)
			margin_percent = flt(row.margin_percent)

			row.actual_amount = flt(qty * unit_cost, 2)
			row.selling_rate = flt(unit_cost * (1.0 + margin_percent / 100.0), 4)
			row.amount = flt(qty * row.selling_rate, 2)

			actual_cost += row.actual_amount
			items_total += row.amount

		self.actual_cost = flt(actual_cost, 2)
		self.items_total_amount = flt(items_total, 2)

	def calculate_estimation(self):
		base = flt(self.actual_cost)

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

		self.amount = flt(flt(self.items_total_amount) + total_overheads, 2)
		sow_qty = flt(self.qty) or 1.0
		self.selling_rate = flt(self.amount / sow_qty, 4)

		self.gross_profit_amount = flt(self.amount - base, 2)
		self.gross_profit_percent = flt((self.gross_profit_amount / self.amount) * 100.0, 2) if self.amount else 0.0

		self.net_profit_amount = flt(self.gross_profit_amount - total_overheads, 2)
		self.net_profit_percent = flt((self.net_profit_amount / self.amount) * 100.0, 2) if self.amount else 0.0


@frappe.whitelist()
def get_or_create_scope_estimation(boq: str, sow_row_name: str):
	"""Return the Scope Estimation for a BOQ SOW row, creating one if missing."""
	boq_doc = frappe.get_doc("Bill of Quantity", boq)
	sow_row = next((r for r in boq_doc.scope_of_work if r.name == sow_row_name), None)
	if not sow_row:
		frappe.throw(_("Scope of Work row {0} not found in Bill of Quantity {1}").format(sow_row_name, boq))

	if sow_row.scope_estimation and frappe.db.exists("Scope Estimation", sow_row.scope_estimation):
		se_doc = frappe.get_doc("Scope Estimation", sow_row.scope_estimation)
		# Keep SOW qty/uom/item synced from BOQ row
		changed = False
		if flt(se_doc.qty) != flt(sow_row.qty):
			se_doc.qty = sow_row.qty
			changed = True
		if se_doc.sow_item_code != sow_row.item_code:
			se_doc.sow_item_code = sow_row.item_code
			se_doc.sow_item_name = sow_row.item_name
			se_doc.uom = sow_row.uom
			changed = True
		if changed:
			se_doc.save()
		return se_doc.as_dict()

	se_doc = frappe.get_doc(
		{
			"doctype": "Scope Estimation",
			"boq": boq_doc.name,
			"boq_sow_row": sow_row.name,
			"sow_item_code": sow_row.item_code,
			"sow_item_name": sow_row.item_name,
			"qty": sow_row.qty or 1,
			"uom": sow_row.uom,
			"company": boq_doc.company,
			"party_type": boq_doc.party_type,
			"party": boq_doc.party,
			"party_name": boq_doc.party_name,
			"opportunity": boq_doc.opportunity,
			"site_visit": boq_doc.site_visit,
			"description": sow_row.description,
			"categories_json": json.dumps([]),
		}
	)
	se_doc.insert()

	frappe.db.set_value("Bill of Quantity Scope of Work", sow_row.name, "scope_estimation", se_doc.name)
	return se_doc.as_dict()


@frappe.whitelist()
def save_scope_estimation(data):
	"""Save Scope Estimation from the Estimate Dialog and sync back to Bill of Quantity."""
	if isinstance(data, str):
		data = json.loads(data)

	se_name = data.get("name")
	if not se_name or not frappe.db.exists("Scope Estimation", se_name):
		frappe.throw(_("Scope Estimation record not found"))

	se_doc = frappe.get_doc("Scope Estimation", se_name)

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
			se_doc.set(field, data.get(field))

	if "items" in data:
		se_doc.set("items", [])
		for item in data.get("items") or []:
			if not item.get("item_code"):
				continue
			se_doc.append(
				"items",
				{
					"category": item.get("category") or "General",
					"item_code": item.get("item_code"),
					"item_name": item.get("item_name"),
					"item_group": item.get("item_group"),
					"description": item.get("description"),
					"uom": item.get("uom"),
					"qty": flt(item.get("qty")) or 1,
					"unit_cost": flt(item.get("unit_cost")),
					"margin_percent": flt(item.get("margin_percent")),
				},
			)

	se_doc.save()

	boq_doc = None
	if se_doc.boq and frappe.db.exists("Bill of Quantity", se_doc.boq):
		boq_doc = frappe.get_doc("Bill of Quantity", se_doc.boq)
		boq_doc.sync_from_scope_estimations()
		boq_doc.save()

	return {
		"scope_estimation": se_doc.as_dict(),
		"boq_modified": boq_doc.modified if boq_doc else None,
	}


@frappe.whitelist()
def get_item_details_for_estimation(item_code: str, company: str | None = None):
	"""Fetch Item Name, UOM, Item Group, Description, and default Unit Cost for Estimate Dialog."""
	if not item_code:
		return {}

	item = frappe.db.get_value(
		"Item",
		item_code,
		["item_name", "stock_uom", "item_group", "description", "valuation_rate", "last_purchase_rate"],
		as_dict=True,
	)
	if not item:
		return {}

	unit_cost = flt(item.last_purchase_rate) or flt(item.valuation_rate)
	if not unit_cost:
		price = frappe.db.get_value(
			"Item Price",
			{"item_code": item_code, "buying": 1},
			"price_list_rate",
		)
		unit_cost = flt(price)

	return {
		"item_name": item.item_name,
		"uom": item.stock_uom,
		"item_group": item.item_group,
		"description": item.description,
		"unit_cost": unit_cost,
	}
