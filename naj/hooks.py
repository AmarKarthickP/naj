app_name = "naj"
app_title = "NAJ"
app_publisher = "Amar Karthick P"
app_description = "Construction Company"
app_email = "amar@truesoft.ae"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "naj",
# 		"logo": "/assets/naj/logo.png",
# 		"title": "NAJ",
# 		"route": "/naj",
# 		"has_permission": "naj.api.permission.has_app_permission",
# 	}
# ]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `naj/dock/naj/naj.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/naj/css/naj.css"
# app_include_js = "/assets/naj/js/naj.js"

# include js, css files in header of web template
# web_include_css = "/assets/naj/css/naj.css"
# web_include_js = "/assets/naj/js/naj.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "naj/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
	"Opportunity": "public/js/opportunity.js",
	"Sales Order": "public/js/sales_order.js",
}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_kanban_js = {"doctype" : "public/js/doctype_kanban.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "naj/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "naj.utils.jinja_methods",
# 	"filters": "naj.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "naj.install.before_install"
# after_install = "naj.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "naj.uninstall.before_uninstall"
# after_uninstall = "naj.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "naj.utils.before_app_install"
# after_app_install = "naj.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "naj.utils.before_app_uninstall"
# after_app_uninstall = "naj.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "naj.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "naj.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "naj.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["naj.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"Sales Order": {
		"on_submit": "naj.doc_events.sales_order.on_submit",
	},
	"Material Request": {
		"on_submit": "naj.doc_events.material_request.update_scope_item_requested_qty",
		"on_cancel": "naj.doc_events.material_request.update_scope_item_requested_qty",
	},
	"Request for Quotation": {
		"before_validate": "naj.doc_events.request_for_quotation.before_validate",
	},
	"Supplier Quotation": {
		"before_validate": "naj.doc_events.supplier_quotation.before_validate",
	},
	"Purchase Order": {
		"before_validate": "naj.doc_events.purchase_order.before_validate",
	},
	"Delivery Note": {
		"on_submit": "naj.doc_events.delivery_note.update_scope_item_delivered_qty",
		"on_cancel": "naj.doc_events.delivery_note.update_scope_item_delivered_qty",
	},
}

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"naj.tasks.all"
# 	],
# 	"daily": [
# 		"naj.tasks.daily"
# 	],
# 	"hourly": [
# 		"naj.tasks.hourly"
# 	],
# 	"weekly": [
# 		"naj.tasks.weekly"
# 	],
# 	"monthly": [
# 		"naj.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "naj.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
extend_doctype_class = {
	"Delivery Note": "naj.doc_events.delivery_note.CustomDeliveryNoteMixin",
}

# Overriding Methods
# ------------------------------
#
override_whitelisted_methods = {
	"erpnext.selling.doctype.sales_order.sales_order.make_material_request": "naj.doc_events.sales_order.make_material_request",
	"erpnext.selling.doctype.sales_order.sales_order.make_purchase_order": "naj.doc_events.sales_order.make_purchase_order",
	"erpnext.selling.doctype.sales_order.sales_order.make_delivery_note": "naj.doc_events.sales_order.make_delivery_note",
	"erpnext.stock.doctype.material_request.material_request.make_request_for_quotation": "naj.doc_events.material_request.make_request_for_quotation",
	"erpnext.stock.doctype.material_request.material_request.make_supplier_quotation": "naj.doc_events.material_request.make_supplier_quotation",
	"erpnext.stock.doctype.material_request.material_request.make_purchase_order": "naj.doc_events.material_request.make_purchase_order",
	"erpnext.stock.doctype.material_request.material_request.make_purchase_order_based_on_supplier": "naj.doc_events.material_request.make_purchase_order_based_on_supplier",
	"erpnext.buying.doctype.request_for_quotation.request_for_quotation.make_supplier_quotation_from_rfq": "naj.doc_events.request_for_quotation.make_supplier_quotation_from_rfq",
	"erpnext.buying.doctype.supplier_quotation.supplier_quotation.make_purchase_order": "naj.doc_events.supplier_quotation.make_purchase_order",
}
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "naj.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["naj.utils.before_request"]
# after_request = ["naj.utils.after_request"]

# Job Events
# ----------
# before_job = ["naj.utils.before_job"]
# after_job = ["naj.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"naj.auth.validate"
# ]

# on_social_login = "naj.auth.on_social_login"

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

fixtures = [
    {"dt": "Role", "filters": [["name", "in", ["Site Engineer", "Operations Manager", "General Manager"]]]},
    {"dt": "Workflow State", "filters": [["name", "in", ["Cancelled", "Draft"]]]},
    {"dt": "Workflow Action Master", "filters": [["name", "in", ["Cancelled", "Draft"]]]},
    {"dt": "Workflow", "filters": [["document_type", "in", ["Material Request", "Purchase Order"]]]},
    {
        "dt": "Custom DocPerm",
        "filters": [["role", "in", ["Site Engineer", "Operations Manager", "General Manager", "Accounts User"]]],
    },

    # Construction
    {"dt": "Site Visit Type"}
]