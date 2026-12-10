# Copyright (c) 2026, Amar Karthick P and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.mapper import get_mapped_doc
from frappe.utils import flt


class BillofQuantity(Document):
	def validate(self):
		self.validate_party()
		self.set_party_name()
		self.apply_scope_of_work_template()
		self.sync_from_scope_estimations()

	def on_submit(self):
		self.db_set("status", "Submitted")

	def on_cancel(self):
		self.db_set("status", "Cancelled")

	def after_delete(self):
		se_names = [r.scope_estimation for r in self.scope_of_work if r.scope_estimation]
		for name in se_names:
			if frappe.db.exists("Scope Estimation", name):
				frappe.delete_doc("Scope Estimation", name, ignore_permissions=True)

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

	def sync_from_scope_estimations(self):
		"""Rebuild Bill of Quantity Item rows and BOQ totals from linked Scope Estimations."""
		self.set("items", [])

		total_actual_cost = 0.0
		total_overheads = 0.0
		total_gross_profit = 0.0
		total_net_profit = 0.0
		total_amount = 0.0

		for sow_row in self.scope_of_work:
			if sow_row.scope_estimation and frappe.db.exists("Scope Estimation", sow_row.scope_estimation):
				se = frappe.get_doc("Scope Estimation", sow_row.scope_estimation)

				# Keep SOW row quantities/amounts aligned with Scope Estimation
				sow_row.actual_cost = flt(se.actual_cost, 2)
				sow_row.selling_rate = flt(se.selling_rate, 4)
				sow_row.amount = flt(se.amount, 2)

				se_overheads = (
					flt(se.overhead_amount)
					+ flt(se.contingency_amount)
					+ flt(se.engineering_overhead_amount)
				)
				total_actual_cost += flt(se.actual_cost)
				total_overheads += se_overheads
				total_gross_profit += flt(se.gross_profit_amount)
				total_net_profit += flt(se.net_profit_amount)
				total_amount += flt(se.amount)

				for item in se.items:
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
							"unit_cost": item.unit_cost,
							"margin_percent": item.margin_percent,
							"selling_rate": item.selling_rate,
							"actual_amount": item.actual_amount,
							"amount": item.amount,
							"scope_estimation": se.name,
						},
					)
			else:
				sow_row.amount = flt(flt(sow_row.qty) * flt(sow_row.selling_rate), 2)
				total_actual_cost += flt(sow_row.actual_cost)
				total_amount += flt(sow_row.amount)

		self.total_actual_cost = flt(total_actual_cost, 2)
		self.total_overheads = flt(total_overheads, 2)
		self.total_gross_profit = flt(total_gross_profit, 2)
		self.total_net_profit = flt(total_net_profit, 2)
		self.total_amount = flt(total_amount, 2)


@frappe.whitelist()
def make_quotation(source_name: str, target_doc=None):
	"""Map a Submitted Bill of Quantity into an ERPNext Quotation at Scope of Work level."""
	def set_missing_values(source, target):
		target.quotation_to = source.party_type
		target.party_name = source.party
		target.opportunity = source.opportunity
		target.run_method("set_missing_values")
		target.run_method("calculate_taxes_and_totals")

	doc = get_mapped_doc(
		"Bill of Quantity",
		source_name,
		{
			"Bill of Quantity": {
				"doctype": "Quotation",
				"field_map": {
					"company": "company",
					"valid_till": "valid_till",
				},
				"field_no_map": ["status"],
				"validation": {"docstatus": ["=", 1]},
			},
			"Bill of Quantity Scope of Work": {
				"doctype": "Quotation Item",
				"field_map": {
					"item_code": "item_code",
					"item_name": "item_name",
					"description": "description",
					"qty": "qty",
					"uom": "uom",
					"selling_rate": "rate",
					"amount": "amount",
				},
			},
			"Bill of Quantity Item": {
				"doctype": "Quotation Scope Item",
			},
		},
		target_doc,
		set_missing_values,
	)
	return doc


@frappe.whitelist()
def make_boq_from_site_visit(source_name: str, target_doc=None):
	"""Map a Site Visit into a new Bill of Quantity."""
	def set_missing_values(source, target):
		target.status = "Draft"
		target.set_party_name()

	return get_mapped_doc(
		"Site Visit",
		source_name,
		{
			"Site Visit": {
				"doctype": "Bill of Quantity",
				"field_map": {
					"name": "site_visit",
					"company": "company",
					"party_type": "party_type",
					"party": "party",
					"party_name": "party_name",
					"opportunity": "opportunity",
				},
			}
		},
		target_doc,
		set_missing_values,
	)


@frappe.whitelist()
def make_boq_from_opportunity(source_name: str, target_doc=None):
	"""Map an Opportunity into a new Bill of Quantity."""
	def set_missing_values(source, target):
		target.status = "Draft"
		target.set_party_name()

	return get_mapped_doc(
		"Opportunity",
		source_name,
		{
			"Opportunity": {
				"doctype": "Bill of Quantity",
				"field_map": {
					"name": "opportunity",
					"company": "company",
					"opportunity_from": "party_type",
					"party_name": "party",
					"customer_name": "party_name",
				},
			}
		},
		target_doc,
		set_missing_values,
	)
