# Copyright (c) 2026, Amar Karthick P and contributors
# For license information, please see license.txt

import json

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import flt, today

from naj.naj.doctype.bill_of_quantity.bill_of_quantity import (
	make_boq_from_opportunity,
	make_boq_from_site_visit,
	make_quotation,
)
from naj.naj.doctype.scope_estimation.scope_estimation import (
	get_or_create_scope_estimation,
	save_scope_estimation,
)


class TestBillofQuantity(UnitTestCase):
	def setUp(self):
		self.company = frappe.db.get_single_value("Global Defaults", "default_company") or frappe.db.get_value(
			"Company", {}, "name"
		)
		self.uom = frappe.db.get_value("UOM", {"name": "Nos"}, "name") or frappe.db.get_value("UOM", {}, "name")

		if not frappe.db.exists("Item Group", "Scope of Work"):
			parent_group = frappe.db.get_value("Item Group", {"is_group": 1}, "name") or "All Item Groups"
			frappe.get_doc(
				{
					"doctype": "Item Group",
					"item_group_name": "Scope of Work",
					"parent_item_group": parent_group,
				}
			).insert(ignore_permissions=True)

		self.sow_item = self._ensure_item("TEST-SOW-001", "Excavation Works", "Scope of Work")
		raw_group = frappe.db.get_value("Item Group", {"is_group": 0, "name": ["!=", "Scope of Work"]}, "name") or "Scope of Work"
		self.mat_item = self._ensure_item("TEST-MAT-001", "Cement Bag", raw_group)
		self.labor_item = self._ensure_item("TEST-LAB-001", "Mason Labor", raw_group)

		self.customer = frappe.db.get_value("Customer", {}, "name")
		if not self.customer:
			cust = frappe.get_doc(
				{
					"doctype": "Customer",
					"customer_name": "Test BOQ Customer",
					"customer_type": "Company",
				}
			).insert(ignore_permissions=True)
			self.customer = cust.name

	def _ensure_item(self, item_code, item_name, item_group):
		if not frappe.db.exists("Item", item_code):
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": item_code,
					"item_name": item_name,
					"item_group": item_group,
					"stock_uom": self.uom,
					"is_stock_item": 0,
				}
			).insert(ignore_permissions=True)
		return item_code

	def test_boq_scope_estimation_and_quotation_flow(self):
		boq = frappe.get_doc(
			{
				"doctype": "Bill of Quantity",
				"company": self.company,
				"date": today(),
				"party_type": "Customer",
				"party": self.customer,
				"scope_of_work": [
					{
						"item_code": self.sow_item,
						"qty": 2,
						"uom": self.uom,
					}
				],
			}
		).insert()

		sow_row = boq.scope_of_work[0]
		se_dict = get_or_create_scope_estimation(boq.name, sow_row.name)
		self.assertTrue(se_dict.get("name"))

		# Raw Materials: 10 * 100 = 1000 actual, 10% margin -> 1100
		# Manpower: 5 * 200 = 1000 actual, 20% margin -> 1200
		# Total actual_cost = 2000, items_total_amount = 2300
		# Overhead 10% = 200, Contingency 5% = 100, Eng Overhead 50 (amount) -> total overheads = 350
		# Total Amount = 2300 + 350 = 2650, Selling Rate = 2650 / 2 = 1325
		# Gross Profit = 2650 - 2000 = 650, Net Profit = 650 - 350 = 300
		res = save_scope_estimation(
			{
				"name": se_dict["name"],
				"qty": 2,
				"categories_json": json.dumps([{"name": "Raw Materials"}, {"name": "Manpower"}]),
				"overhead_percent": 10,
				"contingency_percent": 5,
				"engineering_overhead_amount": 50,
				"items": [
					{
						"category": "Raw Materials",
						"item_code": self.mat_item,
						"qty": 10,
						"unit_cost": 100,
						"margin_percent": 10,
					},
					{
						"category": "Manpower",
						"item_code": self.labor_item,
						"qty": 5,
						"unit_cost": 200,
						"margin_percent": 20,
					},
				],
			}
		)

		se = res["scope_estimation"]
		self.assertEqual(flt(se["actual_cost"], 2), 2000.0)
		self.assertEqual(flt(se["items_total_amount"], 2), 2300.0)
		self.assertEqual(flt(se["overhead_amount"], 2), 200.0)
		self.assertEqual(flt(se["contingency_amount"], 2), 100.0)
		self.assertEqual(flt(se["engineering_overhead_percent"], 2), 2.5)
		self.assertEqual(flt(se["amount"], 2), 2650.0)
		self.assertEqual(flt(se["selling_rate"], 2), 1325.0)
		self.assertEqual(flt(se["gross_profit_amount"], 2), 650.0)
		self.assertEqual(flt(se["net_profit_amount"], 2), 300.0)

		boq.reload()
		self.assertEqual(len(boq.items), 2)
		self.assertEqual(flt(boq.scope_of_work[0].selling_rate, 2), 1325.0)
		self.assertEqual(flt(boq.scope_of_work[0].amount, 2), 2650.0)
		self.assertEqual(flt(boq.total_actual_cost, 2), 2000.0)
		self.assertEqual(flt(boq.total_overheads, 2), 350.0)
		self.assertEqual(flt(boq.total_gross_profit, 2), 650.0)
		self.assertEqual(flt(boq.total_net_profit, 2), 300.0)
		self.assertEqual(flt(boq.total_amount, 2), 2650.0)

		boq.submit()
		self.assertEqual(boq.status, "Submitted")

		quotation = make_quotation(boq.name)
		self.assertEqual(quotation.doctype, "Quotation")
		self.assertEqual(len(quotation.items), 1)
		self.assertEqual(quotation.items[0].item_code, self.sow_item)
		self.assertEqual(flt(quotation.items[0].qty), 2.0)
		self.assertEqual(flt(quotation.items[0].rate, 2), 1325.0)

	def test_create_boq_from_opportunity_and_site_visit(self):
		opp = frappe.get_doc(
			{
				"doctype": "Opportunity",
				"opportunity_from": "Customer",
				"party_name": self.customer,
				"company": self.company,
			}
		).insert(ignore_permissions=True)

		boq_from_opp = make_boq_from_opportunity(opp.name)
		self.assertEqual(boq_from_opp.doctype, "Bill of Quantity")
		self.assertEqual(boq_from_opp.opportunity, opp.name)
		self.assertEqual(boq_from_opp.party_type, "Customer")
		self.assertEqual(boq_from_opp.party, self.customer)

		visit_type = frappe.db.get_value("Site Visit Type", {"is_active": 1}, "name")
		if not visit_type:
			visit_type = frappe.get_doc(
				{"doctype": "Site Visit Type", "visit_type": "Initial Survey", "is_active": 1}
			).insert(ignore_permissions=True).name

		sv = frappe.get_doc(
			{
				"doctype": "Site Visit",
				"visit_type": visit_type,
				"company": self.company,
				"party_type": "Customer",
				"party": self.customer,
				"opportunity": opp.name,
			}
		).insert(ignore_permissions=True)

		boq_from_sv = make_boq_from_site_visit(sv.name)
		self.assertEqual(boq_from_sv.doctype, "Bill of Quantity")
		self.assertEqual(boq_from_sv.site_visit, sv.name)
		self.assertEqual(boq_from_sv.opportunity, opp.name)
		self.assertEqual(boq_from_sv.party, self.customer)
