# Copyright (c) 2026, NAJ and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.contacts.address_and_contact import load_address_and_contact
from frappe.model.document import Document
from frappe.model.mapper import get_mapped_doc
from frappe.utils import get_datetime, now_datetime, time_diff_in_seconds


ALLOWED_PARTY_TYPES = ("Lead", "Customer")


class SiteVisit(Document):
	def onload(self):
		load_address_and_contact(self)

	def after_insert(self):
		if self.follow_up_from and self.follow_up_from != self.name and frappe.db.exists(
			"Site Visit", self.follow_up_from
		):
			self.copy_address_and_contact_links()
			parent_visit = frappe.get_doc("Site Visit", self.follow_up_from)
			visit_link = frappe.utils.get_link_to_form("Site Visit", self.name)
			parent_visit.add_comment(
				"Comment",
				_("Follow-up Site Visit created: {0}").format(visit_link),
			)

	def copy_address_and_contact_links(self):
		for doctype in ("Address", "Contact"):
			has_existing = frappe.db.exists(
				"Dynamic Link",
				{
					"parenttype": doctype,
					"link_doctype": self.doctype,
					"link_name": self.name,
				},
			)
			if has_existing:
				continue

			linked_names = frappe.get_all(
				"Dynamic Link",
				filters={
					"parenttype": doctype,
					"link_doctype": self.doctype,
					"link_name": self.follow_up_from,
				},
				pluck="parent",
			)
			for name in linked_names:
				doc = frappe.get_doc(doctype, name)
				doc.append("links", {"link_doctype": self.doctype, "link_name": self.name})
				doc.save(ignore_permissions=True)

	def validate(self):
		self.validate_party()
		self.validate_dates()
		self.validate_status_requirements()
		self.stamp_signature_time()
		self.warn_engineer_overlap()

	def validate_party(self):
		if self.party_type and self.party_type not in ALLOWED_PARTY_TYPES:
			frappe.throw(_("Party Type must be either Lead or Customer."))

		if not (self.party_type and self.party):
			self.party_name = ""
			return

		if self.party_type == "Lead":
			lead = frappe.db.get_value(
				"Lead", self.party, ["lead_name", "company_name"], as_dict=True
			)
			if lead:
				self.party_name = lead.company_name or lead.lead_name or self.party
		elif self.party_type == "Customer":
			self.party_name = (
				frappe.db.get_value("Customer", self.party, "customer_name") or self.party
			)

	def validate_dates(self):
		if self.scheduled_start and self.scheduled_end:
			if get_datetime(self.scheduled_end) < get_datetime(self.scheduled_start):
				frappe.throw(_("Scheduled End cannot be before Scheduled Start."))

		if self.actual_start and self.actual_end:
			start_dt = get_datetime(self.actual_start)
			end_dt = get_datetime(self.actual_end)
			if end_dt < start_dt:
				frappe.throw(_("Actual End cannot be before Actual Start."))
			self.duration_minutes = int(time_diff_in_seconds(end_dt, start_dt) // 60)
		else:
			self.duration_minutes = 0

	def validate_status_requirements(self):
		if self.status == "Scheduled":
			if not self.scheduled_start:
				frappe.throw(_("Scheduled Start is required when status is Scheduled."))
			if not self.lead_engineer:
				frappe.throw(_("Lead Engineer is required when status is Scheduled."))

		if self.status == "Cancelled" and not self.cancellation_reason:
			frappe.throw(_("Please provide a Cancellation Reason."))

	def stamp_signature_time(self):
		if self.customer_signature and not self.signed_on:
			self.signed_on = now_datetime()
		elif not self.customer_signature:
			self.signed_on = None

	def warn_engineer_overlap(self):
		if not (self.lead_engineer and self.scheduled_start) or self.status in (
			"Completed",
			"Cancelled",
		):
			return

		end_window = self.scheduled_end or self.scheduled_start
		overlaps = frappe.db.sql(
			"""
			SELECT name, scheduled_start, scheduled_end
			FROM `tabSite Visit`
			WHERE name != %(name)s
				AND lead_engineer = %(lead_engineer)s
				AND status IN ('Scheduled', 'In Progress')
				AND scheduled_start IS NOT NULL
				AND scheduled_start <= %(end_window)s
				AND COALESCE(scheduled_end, scheduled_start) >= %(start_window)s
			LIMIT 5
			""",
			{
				"name": self.name or "",
				"lead_engineer": self.lead_engineer,
				"start_window": self.scheduled_start,
				"end_window": end_window,
			},
			as_dict=True,
		)

		if overlaps:
			visit_links = ", ".join(
				frappe.utils.get_link_to_form("Site Visit", d.name) for d in overlaps
			)
			frappe.msgprint(
				_("Lead Engineer {0} has overlapping Site Visit(s): {1}").format(
					frappe.bold(self.lead_engineer), visit_links
				),
				title=_("Schedule Overlap Warning"),
				indicator="orange",
			)

	@frappe.whitelist()
	def check_in(self, location: str | None = None):
		if self.status not in ("Draft", "Scheduled"):
			frappe.throw(_("Check-In is only allowed from Draft or Scheduled status."))

		self.actual_start = self.actual_start or now_datetime()
		if location:
			self.checkin_location = location
		self.status = "In Progress"
		self.save()
		return self.as_dict()

	@frappe.whitelist()
	def check_out(self, location: str | None = None):
		if self.status != "In Progress":
			frappe.throw(_("Check-Out is only allowed when Site Visit is In Progress."))

		self.actual_end = self.actual_end or now_datetime()
		if location:
			self.checkout_location = location
		self.status = "Completed"
		self.save()
		return self.as_dict()


	@frappe.whitelist()
	def link_existing_address_or_contact(self, doctype: str, name: str):
		if doctype not in ("Address", "Contact"):
			frappe.throw(_("Can only link an Address or a Contact."))

		self.check_permission("write")
		doc = frappe.get_doc(doctype, name)
		doc.check_permission("write")

		already_linked = any(
			link.link_doctype == self.doctype and link.link_name == self.name
			for link in doc.links
		)
		if not already_linked:
			doc.append("links", {"link_doctype": self.doctype, "link_name": self.name})
			doc.save()


@frappe.whitelist()
def make_follow_up_visit(source_name: str):
	def set_missing_values(source, target):
		target.status = "Scheduled" if source.follow_up_date and source.lead_engineer else "Draft"
		target.scheduled_start = source.follow_up_date
		target.scheduled_end = None
		target.actual_start = None
		target.actual_end = None
		target.duration_minutes = 0
		target.checkin_location = None
		target.checkout_location = None
		target.customer_signature = None
		target.signed_on = None
		target.signed_by = None
		target.signee_designation = None
		target.signee_phone = None
		target.visit_outcome = None
		target.follow_up_date = None
		target.cancellation_reason = None

	return get_mapped_doc(
		"Site Visit",
		source_name,
		{
			"Site Visit": {
				"doctype": "Site Visit",
				"field_map": {
					"name": "follow_up_from",
					"company": "company",
					"visit_type": "visit_type",
					"priority": "priority",
					"party_type": "party_type",
					"party": "party",
					"party_name": "party_name",
					"opportunity": "opportunity",
					"project": "project",
					"city": "city",
					"state": "state",
					"country": "country",
					"lead_engineer": "lead_engineer",
					"lead_user": "lead_user",
				},
			}
		},
		target_doc=None,
		postprocess=set_missing_values,
	)


@frappe.whitelist()
def make_site_visit_from_opportunity(source_name: str):
	def set_missing_values(source, target):
		target.status = "Draft"
		target.validate_party()

	return get_mapped_doc(
		"Opportunity",
		source_name,
		{
			"Opportunity": {
				"doctype": "Site Visit",
				"field_map": {
					"name": "opportunity",
					"company": "company",
					"opportunity_from": "party_type",
					"party_name": "party",
					"customer_name": "party_name",
				},
			}
		},
		target_doc=None,
		postprocess=set_missing_values,
	)
