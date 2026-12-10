# Copyright (c) 2026, Amar Karthick P and contributors
# For license information, please see license.txt

import json

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import flt, today

from naj.naj.doctype.bill_of_quantity.bill_of_quantity import make_quotation
from naj.naj.doctype.scope_budget.scope_budget import (
	get_or_create_scope_budget,
	save_scope_budget,
)
from naj.naj.doctype.scope_estimation.scope_estimation import (
	get_or_create_scope_estimation,
	save_scope_estimation,
)


class TestProjectBudget(UnitTestCase):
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

		raw_group = (
			frappe.db.get_value("Item Group", {"is_group": 0, "name": ["!=", "Scope of Work"]}, "name")
			or "Scope of Work"
		)
		self.sow_item = self._ensure_item("TEST-PB-SOW-001", "Excavation Works PB", "Scope of Work")
		self.mat_item = self._ensure_item("TEST-PB-MAT-001", "Cement Bag PB", raw_group)
		self.extra_item = self._ensure_item("TEST-PB-MAT-002", "Sand Bag PB", raw_group)

		self.customer = frappe.db.get_value("Customer", {}, "name")
		if not self.customer:
			cust = frappe.get_doc(
				{
					"doctype": "Customer",
					"customer_name": "Test PB Customer",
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

	def _create_boq_to_sales_order(self):
		boq = frappe.get_doc(
			{
				"doctype": "Bill of Quantity",
				"company": self.company,
				"date": today(),
				"party_type": "Customer",
				"party": self.customer,
				"scope_of_work": [{"item_code": self.sow_item, "qty": 1, "uom": self.uom}],
			}
		).insert()

		se_dict = get_or_create_scope_estimation(boq.name, boq.scope_of_work[0].name)
		save_scope_estimation(
			{
				"name": se_dict["name"],
				"qty": 1,
				"categories_json": json.dumps([{"name": "Materials"}]),
				"items": [
					{
						"category": "Materials",
						"item_code": self.mat_item,
						"item_name": "Cement Bag PB",
						"uom": self.uom,
						"qty": 10,
						"unit_cost": 100,
						"margin_percent": 20,
					}
				],
			}
		)
		boq.reload()
		boq.submit()

		qt = make_quotation(boq.name)
		qt.insert()
		qt.submit()

		from erpnext.selling.doctype.quotation.quotation import make_sales_order

		so = make_sales_order(qt.name)
		so.delivery_date = today()
		so.insert()
		so.submit()
		return boq, so

	def test_initial_baseline_internal_and_customer_revisions(self):
		boq, so = self._create_boq_to_sales_order()
		so.reload()

		# 1. Project & Initial Baseline Project Budget created on SO submit
		self.assertTrue(so.project)
		pb_name = frappe.db.get_value(
			"Project Budget", {"sales_order": so.name, "docstatus": 1}, "name"
		)
		self.assertTrue(pb_name)
		pb = frappe.get_doc("Project Budget", pb_name)
		self.assertEqual(pb.revision_type, "Initial Baseline")
		self.assertEqual(pb.bill_of_quantity, boq.name)
		self.assertEqual(flt(pb.total_actual_cost, 2), 1000.0)
		self.assertEqual(flt(pb.total_amount, 2), 1200.0)

		if frappe.get_meta("Project").has_field("bill_of_quantity"):
			self.assertEqual(frappe.db.get_value("Project", so.project, "bill_of_quantity"), boq.name)

		# 2. Cancel & Amend -> Internal Revision (Non-Billable)
		pb.cancel()
		pb_internal = frappe.copy_doc(pb)
		pb_internal.docstatus = 0
		pb_internal.amended_from = pb.name
		pb_internal.revision_type = "Internal Revision (Non-Billable)"
		pb_internal.revision_reason = "Missed 2 extra bags during estimation"
		pb_internal.insert()

		sb_dict = get_or_create_scope_budget(pb_internal.name, pb_internal.scope_of_work[0].name)
		save_scope_budget(
			{
				"name": sb_dict["name"],
				"project_budget": pb_internal.name,
				"items": [
					{
						"category": "Materials",
						"item_code": self.mat_item,
						"item_name": "Cement Bag PB",
						"uom": self.uom,
						"qty": 12,
						"unit_cost": 100,
						"margin_percent": 20,
					}
				],
			}
		)
		pb_internal.reload()
		# Actual cost increases to 1200, selling amount stays locked at 1200, profit becomes 0
		self.assertEqual(flt(pb_internal.total_actual_cost, 2), 1200.0)
		self.assertEqual(flt(pb_internal.total_amount, 2), 1200.0)
		self.assertEqual(flt(pb_internal.total_gross_profit, 2), 0.0)

		# Cancelled PB snapshot must remain untouched (still qty 10)
		pb_cancelled = frappe.get_doc("Project Budget", pb.name)
		self.assertEqual(flt(pb_cancelled.items[0].qty), 10.0)
		self.assertEqual(flt(pb_cancelled.total_actual_cost, 2), 1000.0)

		so_total_before = flt(so.total, 2)
		pb_internal.submit()

		so.reload()
		# SO items & total must NOT change on Internal Revision
		self.assertEqual(flt(so.total, 2), so_total_before)
		# SO custom_scope_items qty must update to 12
		self.assertEqual(flt(so.custom_scope_items[0].qty), 12.0)

		# 3. Cancel & Amend -> Customer Revision (Billable)
		# Add 3 extra qty of mat_item (so total qty 15, billable_qty should become 13, keeping 2 non-billable!)
		pb_internal.cancel()
		pb_cust = frappe.copy_doc(pb_internal)
		pb_cust.docstatus = 0
		pb_cust.amended_from = pb_internal.name
		pb_cust.revision_type = "Customer Revision (Billable)"
		pb_cust.revision_reason = "Customer requested 3 additional bags"
		pb_cust.insert()

		sb_dict2 = get_or_create_scope_budget(pb_cust.name, pb_cust.scope_of_work[0].name)
		save_scope_budget(
			{
				"name": sb_dict2["name"],
				"project_budget": pb_cust.name,
				"qty": 1,
				"items": [
					{
						"name": sb_dict2["items"][0]["name"],
						"category": "Materials",
						"item_code": self.mat_item,
						"item_name": "Cement Bag PB",
						"uom": self.uom,
						"qty": 15,
						"unit_cost": 100,
						"margin_percent": 20,
					}
				],
			}
		)
		pb_cust.reload()
		# Actual cost = 15 * 100 = 1500; Billable = 13 * 120 = 1560 (2 internal bags remain unbilled)
		self.assertEqual(flt(pb_cust.total_actual_cost, 2), 1500.0)
		self.assertEqual(flt(pb_cust.total_amount, 2), 1560.0)
		pb_cust.submit()

		so.reload()
		self.assertEqual(flt(so.items[0].amount, 2), 1560.0)
		self.assertEqual(flt(so.custom_scope_items[0].qty), 15.0)

		# 4. Reduction below committed qty (via Material Request) must be blocked
		from naj.doc_events.sales_order import make_material_request

		mr = make_material_request(so.name)
		mr.schedule_date = today()
		for item in mr.items:
			item.schedule_date = today()
			item.qty = 14.0
		mr.insert()
		mr.submit()
		pb_cust.cancel()
		pb_reduce = frappe.copy_doc(pb_cust)
		pb_reduce.docstatus = 0
		pb_reduce.amended_from = pb_cust.name
		pb_reduce.revision_type = "Internal Revision (Non-Billable)"
		pb_reduce.revision_reason = "Try reducing below requested qty"
		pb_reduce.insert()
		sb_dict3 = get_or_create_scope_budget(pb_reduce.name, pb_reduce.scope_of_work[0].name)
		save_scope_budget(
			{
				"name": sb_dict3["name"],
				"project_budget": pb_reduce.name,
				"items": [
					{
						"category": "Materials",
						"item_code": self.mat_item,
						"item_name": "Cement Bag PB",
						"uom": self.uom,
						"qty": 10,
						"unit_cost": 100,
						"margin_percent": 20,
					}
				],
			}
		)
		pb_reduce.reload()
		with self.assertRaises(frappe.ValidationError):
			pb_reduce.submit()
