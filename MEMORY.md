# NAJ Construction ERP — Architecture & Development Memory

> **App**: `naj` (`/home/amarkarthickp/frappe-bench/apps/naj`)  
> **Target Site**: `naj.localhost`  
> **Module**: `NAJ`  
> **Stack**: Frappe Framework v16 + ERPNext v16  
> **Rule**: Built completely from scratch in `naj`. Ignore any other existing construction apps in the bench.

### Custom Fields & Property Setters Convention
When creating `Custom Field` or `Property Setter` records on existing/standard DocTypes:
1. **Do NOT set `is_system_generated = 1`** (keep `is_system_generated` as `0` / unset).
2. **Prefix `fieldname` with `custom_`** (e.g., `custom_site_visit`, `custom_scope_of_work`).
3. **Set `module` to `NAJ`** (or ask the user if the target module is unclear).

---

## 1. End-to-End Business Flow

```text
Lead
  └─▶ Opportunity
        └─▶ Site Visit
              └─▶ Drawing Submission
                    └─▶ BOQ (Detailed, Revisable up to Quotation)
                          └─▶ Quotation
                                └─▶ Sales Order (Contractual Lock)
                                      ├─▶ Project
                                      │     └─▶ Project Budget (Post-SO Revisable BOQ / Cost Control)
                                      └─▶ Standard ERPNext Sales & Buying Flow
                                            ├─ Buying: Material Request ─▶ RFQ ─▶ Supplier Quotation ─▶ Purchase Order ─▶ Purchase Receipt ─▶ Purchase Invoice ─▶ Payment
                                            ├─ Stock:  Material Transfer to Site Warehouse ─▶ Material Issue to Project / Scope
                                            ├─ Subcontracting: Subcontract PO ─▶ Work Measurement / Progress ─▶ Purchase Invoice
                                            └─ Sales:  Progress Billing / Sales Invoice ─▶ Payment Entry
```

---

## 2. Core Design Principles

1. **BOQ vs. Project Budget Separation**:
   - **BOQ** is the pre-contractual estimation & tendering document used up to **Quotation** (and referenced by **Sales Order**). Pre-SO revisions happen on the BOQ.
   - **Project Budget** is the post-Sales Order, execution-stage **revisable BOQ**. Once a Sales Order is confirmed, the BOQ is locked as the contractual baseline, and all post-SO scope/quantity/rate revisions, variations, and cost-control checks happen in **Project Budget**.
2. **Construction-Grade BOQ Detail**:
   - Organized by **Scope of Work** (WBS / Work Packages / Sections).
   - Every item against a Scope of Work is classified by construction **Item / Resource Category**:
     - `Raw Materials` (cement, steel, aggregates, blocks, pipes, cables, etc.)
     - `Equipment` (scaffolding, formwork, tools, safety gear, survey equipment, etc.)
     - `Machinery` (excavators, cranes, mixers, generators, compactors — hired or owned)
     - `Subcontract` (specialist labor/turnkey packages: MEP, HVAC, waterproofing, piling, etc.)
     - `Accessories` (fittings, fasteners, valves, consumables, adhesives, etc.)
     - `Manpower` (skilled/unskilled labor, masons, electricians, foremen, engineers)
     - *(Optional additional categories: `Preliminaries / Overheads`, `Testing & Commissioning`, `Transport & Logistics`)*
   - Supports **Rate Analysis / Cost-to-Sell**: Direct Resource Cost + Overheads + Margin/Markup = Selling Rate.
3. **Seamless ERPNext Integration**:
   - From **Sales Order** onward, leverage standard ERPNext Sales, Buying, Stock, Projects, and Accounting modules rather than reinventing ERP transactions.
   - Link construction context (`Project`, `Project Budget`, `Scope of Work`, `Resource Category`) onto standard ERPNext documents (`Material Request`, `Purchase Order`, `Purchase Receipt`, `Purchase Invoice`, `Stock Entry`, `Sales Invoice`) for real-time **Budget vs. Committed vs. Actual** tracking.

---

## 3. Module & DocType Architecture (Planned)

### Phase A — Pre-Sales & Engineering (`naj` Custom DocTypes + ERPNext Links)
1. **Lead & Opportunity** *(Standard ERPNext)*
   - Custom fields/links to track Site Location, Project Type, Estimated Area/Value, and quick actions to create `Site Visit`.
2. **Site Visit** *(Custom DocType — `NAJ`)*
   - Linked to `Opportunity` (and `Lead` / `Customer`).
   - Captures: Visit Date, Assigned `Site Engineer`, Site Address/Location, Site Conditions, Measurements & Survey Checklist (child table), Site Photos/Attachments, Findings/Remarks, Approval/Sign-off Status.
3. **Drawing Submission** *(Custom DocType — `NAJ`)*
   - Linked to `Opportunity`, `Site Visit`, and optionally `Project` (post-award).
   - Captures: Drawing Register / Drawing No, Revision (`R0`, `R1`, ...), Discipline (`Architectural`, `Structural`, `MEP`, `Civil`, `Interior`, etc.), Submission Date, Submitted To (Client/Consultant), Approval Status (`Draft`, `Submitted`, `Under Review`, `Approved`, `Approved with Comments`, `Revise & Resubmit`, `Rejected`), Drawing Attachments, Review Comments.

### Phase B — Detailed BOQ & Tendering
4. **Scope of Work** *(Custom Master DocType — `NAJ`)*
   - Reusable master/hierarchy of construction scopes (e.g., `01 - Preliminaries`, `02 - Earthwork & Excavation`, `03 - Substructure`, `04 - Superstructure`, `05 - Masonry & Plastering`, `06 - MEP Works`, `07 - Finishing`).
5. **BOQ Resource Category** *(Master / Select: `Raw Materials`, `Equipment`, `Machinery`, `Subcontract`, `Accessories`, `Manpower`, etc.)*
5. **BOQ** (`BOQ`, `BOQ Item`, `BOQ Scope Summary`) *(Submittable Custom DocType — `NAJ`)*
   - Linked to `Opportunity`, `Site Visit`, `Drawing Submission`, `Customer`/`Lead`.
   - **Revision Control**: Uses Frappe's built-in Cancel & Amend (`amended_from`) for pre-Quotation revisions.
   - **Scope of Work Summary** (child table / section grouping): Scope of Work, Cost Total, Margin, Selling Total.
   - **BOQ Items / Resource Breakdown** (child table):
     - `Scope of Work`
     - `Resource Category` (`Raw Materials`, `Equipment`, `Machinery`, `Subcontract`, `Accessories`, `Manpower`)
     - `Item` (link to ERPNext `Item`) / Description
     - `UOM`, `Quantity`, `Wastage %` (optional), `Effective Qty`
     - `Cost Rate`, `Cost Amount`
     - `Markup %` / `Profit Amount`, `Selling Rate`, `Selling Amount`
   - **BOQ Rate Analysis** *(optional/per-item breakdown if a client-facing BOQ Pay Item is composed of multiple underlying resources)*.
   - **Button**: `Create Quotation` (maps BOQ into ERPNext `Quotation`).
7. **Quotation** *(Standard ERPNext)*
   - Linked to `BOQ` and `Opportunity`.
   - Can pull Scope of Work summary items or detailed BOQ items into `Quotation Item`.

### Phase C — Sales Order, Project & Post-SO Project Budget
8. **Sales Order** *(Standard ERPNext)*
   - Created from `Quotation`, preserving link to `BOQ`.
   - On Submit: creates/links ERPNext `Project` and initializes `Project Budget` from the `BOQ`.
9. **Project** *(Standard ERPNext)*
   - Linked to `Sales Order`, `BOQ`, `Customer`, `Cost Center`, and site `Warehouse`.
   - Tasks / WBS created from `BOQ` Scope of Work.
8. **Project Budget** (`Project Budget`, `Project Budget Item`) *(Submittable Custom DocType — `NAJ`)*
    - **Purpose**: Post-Sales Order revisable BOQ and live cost-control ledger.
    - Linked to `Project`, `Sales Order`, original `BOQ`.
    - **Revision / Variation Control**:
      - `Revision No`, `Previous Budget`, `Variation Reason / Change Order Ref`, `Status` (`Draft`, `Pending Approval`, `Approved`, `Superseded`).
      - Tracks `Original Budget Amount` vs. `Revised Budget Amount` vs. `Variance`.
    - **Budget Lines** (by `Scope of Work` + `Resource Category` + `Item`/Cost Head):
      - `Original Qty` / `Original Rate` / `Original Amount`
      - `Revised Qty` / `Revised Rate` / `Revised Amount`
      - `Committed Qty & Amount` (Approved `Material Request` / `Purchase Order`)
      - `Actual Qty & Amount` (`Purchase Invoice` / `Stock Entry` Material Issue / `Timesheet` / `Journal Entry`)
      - `Balance / Available Amount` (`Revised Budget - Committed - Actual` without double-counting PO->PI)
    - **Budget Control Rules**: Configurable per category/project (`Warn` or `Stop` when MR/PO exceeds available budget, with override approval by `Operations Manager` / `General Manager`).

### Phase D — Standard ERPNext Sales & Buying Flow Integration
11. **Buying & Procurement**:
    - `Material Request` -> `RFQ` -> `Supplier Quotation` -> `Purchase Order` -> `Purchase Receipt` -> `Purchase Invoice`.
    - Custom fields on `Material Request` & `Purchase Order`: `Project Budget`, `Scope of Work`, `Resource Category`.
    - Real-time budget check on Submit/Workflow transition.
12. **Subcontracting & Labor / Machinery**:
    - Subcontract `Purchase Order` linked to `Scope of Work` and `Project Budget`.
    - `Timesheet` / Manpower & Machinery logs feeding actual cost into `Project` and `Project Budget`.
13. **Sales & Progress Billing**:
    - `Sales Order` -> Progress Billing / `Sales Invoice` (linked to `Project` & `Scope of Work` completion % or milestones).

---

## 4. Existing State in `apps/naj` (Baseline)

From `apps/naj/naj/fixtures/`:
- **Roles**: `Site Engineer`, `Operations Manager`, `General Manager`
- **Workflows**:
  - `Material Request` workflow (`Draft` -> `Pending` [Site Engineer] -> `Approved` / `Rejected` [Operations Manager] -> `Cancelled`)
  - `Purchase Order` workflow
- **Custom DocPerms** for `Site Engineer`, `Operations Manager`, `General Manager`, `Accounts User`.

---

## 5. Finalized Design Decisions

- **BOQ Structure**: Direct **Scope of Work → Categorized Items** (`Raw Materials`, `Equipment`, `Machinery`, `Subcontract`, `Accessories`, `Manpower`, `Preliminaries / Overheads`). Each BOQ line item belongs to a `Scope of Work` and a `Resource Category` with Cost Rate, Markup %, and Selling Rate.
- **BOQ → Quotation Mapping**: Grouped at **Scope of Work** level so the client sees clean Scope of Work line items and selling totals without exposing internal resource cost breakdowns.
- **Project Budget Control**: When a `Material Request` or `Purchase Order` exceeds the available `Project Budget`, **hard-block** for `Site Engineer` (requiring a `Project Budget` revision), while allowing `Operations Manager` / `General Manager` to override with a logged reason or approve a budget revision.

---

## 6. Build Roadmap

- [x] **Step 1**: Finalize BOQ structure & Budget Control rules.
- [x] **Step 2**: Build Phase A (`Site Visit`, `Drawing Submission`, and `Lead`/`Opportunity` links & custom fields).
- [x] **Step 3**: Build Phase B (`Scope of Work`, `BOQ` with full resource categories & revisions, `BOQ` -> `Quotation` mapping).
- [x] **Step 4**: Build Phase C (`Sales Order` -> `Project` -> `Project Budget` auto-creation, revision/variation workflow, and `Committed`/`Actual` rollups).
- [x] **Step 5**: Build Phase D (ERPNext Buying/Stock/Billing hooks, budget enforcement on `Material Request` & `Purchase Order`, and E2E verification on `naj.localhost`).
