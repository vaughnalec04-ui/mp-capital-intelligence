# Operational discovery — MP Materials Invoice Manager

Use this in a working session with accounts payable, procurement, project controls,
site management and contractor administration. Ask participants to walk through
records in their actual systems. Capture observed behavior separately from the
written policy. An answer is complete when the authoritative source, owner,
decision and evidence can be named.

## First session: establish a real end-to-end case

Bring three examples: a routine paid invoice, a disputed or adjusted invoice, and
an invoice with a revision or credit. Include the invoice packet, PO history,
service-entry evidence, approval history and AP status where available. Follow
each example from receipt through its final financial disposition.

Record the same fields for each example: system identifiers, timestamps, actor,
decision, supporting evidence, financial state and the next system updated.
Avoid relying on screenshots alone when a structured export exists.

## Priority 0 — required before financial decisions can be automated

| Owner | Specific question | Product or architecture decision informed |
| --- | --- | --- |
| AP + procurement | For one paid invoice, show its arrival channel, registration record, review decisions, service-entry acceptance, AP posting and payment clearing. Which event changes each state? | Invoice state machine; authoritative event timestamps; separation of reviewed, approved, posted and paid. |
| SAP functional owner | Which identifiers uniquely identify the supplier, company code, invoice, PO, PO item, service entry and accounting document? Which identifiers change on reversal or resubmission? | Canonical identity keys, joins, idempotency and reversal handling. |
| Procurement + project controls | When an invoice packet and SAP show different PO values, which dated record governs the service period? Can you provide PO change history, not just today's balance? | Effective-dated commitment model and overrun logic. |
| AP | How do you distinguish a corrected invoice, a replacement, a split submission and a new obligation with a reused invoice number? Show a real example of each that occurs here. | Invoice-family relationships and duplicate-detection thresholds. |
| AP | How are credits linked to original invoices? Show where issued, posted, applied and cash-settled credits are visible. | Credit reconciliation and prevention of double-counted savings. |
| Contract owner | Which document establishes the governing agreement and rate schedule for a particular service date? How are amendments, effective dates, signatures and retroactive changes recorded? | Reference applicability, version precedence and execution-status model. |
| Contract owner + finance | For a rate discrepancy, what proves a wrong charge rather than a missing schedule, wrong skill assignment, allowed premium or later amendment? | Deterministic rule prerequisites; evidence needed to confirm an exception. |
| Site timekeeping + MyTrack owner | Which MyTrack exports expose raw badge events, computed time, pay/rate buckets, shifts and manual changes? What is the authoritative time zone and overnight-shift convention? | Attendance reconciliation, worker-day boundaries and prevention of repeated-time double counting. |
| Contractor administration | Who can request and approve a lunch or rounding override? Can you show original value, changed value, reason, approver and decision time? | Override-rate denominator, approval evidence and retrospective review controls. |
| Finance controller | Who can approve an invoice, dispute a line, authorize an adjustment and release payment? Which actions require separation of duties or a second approval? | Permission model and approval gates; actions that must remain proposals. |
| AP + legal/contract owner | What minimum evidence makes a discrepancy actionable with the contractor? What evidence is required to close it as resolved or to dismiss it? | Exception lifecycle, required closure fields and resolution quality. |
| Finance controller | Define potential exposure, prevented overpayment, applied credit, recovered cash and realized savings. At what event can each be recorded, and how do we prevent overlap? | Financial measurement model; prohibition on summing unrelated finding amounts. |

## Priority 1 — make the daily investigation workflow useful

| Owner | Specific question | Product or architecture decision informed |
| --- | --- | --- |
| AP reviewers | Which invoice formats and supporting schedules recur most often? What percentage is scanned, tabular or a consolidated charge without employee-level detail? | Parser priorities, OCR requirements and realistic automation coverage. |
| AP reviewers | Show the five checks you repeat on most invoices. How long does each take, and which consumes the most rework? | First automation targets and measurable time-saved baseline. |
| Procurement | For each PO type, which support is mandatory and which exceptions are contractually permitted? Where are those requirements recorded? | Conditional missing-document rules instead of a universal checklist. |
| Project manager + finance | Who owns rate issues, attendance issues, missing support, PO discrepancies and contract interpretation? Who takes over during absence? | Routing rules, ownership defaults and escalation paths. |
| Contractor manager | How is a disputed charge sent to the contractor, how is their response received, and where is the agreed outcome recorded? | Local dispute records now; approved communications/writeback interfaces later. |
| AP | When an invoice is partially disputed, can the undisputed portion proceed? How are line-level holds and subsequent releases represented? | Line-item workflow, partial resolution and approval prerequisites. |
| Finance controller | Is an adjustment made through a credit, a revised invoice, a debit memo or a journal entry? Who chooses the mechanism and who posts it? | Proposed-adjustment types and target-system adapter contracts. |
| Project controls | Which deliverables, installed quantities or accepted milestones measure actual output? Who accepts them and at what granularity can they be matched to hours and cost? | Supported productivity metrics and exclusion of unsupported labor-efficiency claims. |
| Site management | Which approved staffing plan applies to each project, phase and shift? How are temporary deviations approved? | Contract/plan-specific staffing comparisons; no generic industry ratio treated as a rule. |
| Procurement + AP | When a question depends on an earlier invoice packet, how do reviewers find that reference today? Can a reference govern several projects or invoices? | Reusable reference retrieval and cross-document relationships. |
| Project controls | Which dates should drive each view: service date, timesheet date, invoice date, posting date or payment date? How should partial periods and late allocations be compared? | Date dimensions, period comparisons and denominator definitions. |
| Site leadership + finance | Which internal projects and assets belong to Independence, 10X or shared work? Who validates that mapping? | Safe linkage between site milestones, internal costs and public commitments. |

## Priority 2 — production access, reliability and adoption

| Owner | Specific question | Product or architecture decision informed |
| --- | --- | --- |
| SAP owner + IT | Which approved read APIs or exports are available for PO history, service entries, AP invoices and clearing? What are their refresh intervals and pagination/change semantics? | Connector design, incremental sync, freshness and retry strategy. |
| SharePoint owner | Which libraries are in scope, how do versions and permissions work, and which documents must remain restricted by project or role? | Document-level authorization, synchronization and permission-aware retrieval. |
| Security + IT | Which model endpoints, regions, retention settings and data classifications are approved? Can company content be sent to each candidate provider? | Allowed provider configuration, deployment boundaries and model-independent data policy. |
| Security + finance | Which identity provider and groups represent reviewers, investigators, approvers and administrators? What must be retained in an immutable audit system? | Authentication, server-enforced permissions and production audit retention. |
| SAP owner + finance | For each proposed external action, name the target transaction/API, required authorization, test tenant, approval evidence, idempotency key and reconciliation response. | Authorized writeback adapters and safe retry/reconciliation; no simulated success. |
| Operations owner | What volumes and peak upload sizes occur, what latency is acceptable, and who owns failed imports or unavailable sources? | Job queue, worker sizing, monitoring and support ownership. |
| Finance analytics | What false-positive rate and missed-case risk are acceptable for each control? Which historical cases form the evaluation set? | Control-specific acceptance gates, human review thresholds and regression fixtures. |
| Executive sponsor | Which three questions should leadership answer in under a minute? What evidence would justify expanding the pilot? | Executive assessment content, success criteria and rollout decision. |

## Decisions to leave the session with

1. A source-of-truth map by field and event, including effective-date semantics.
2. A small control catalog with prerequisites, expected values, exception owners
   and examples of legitimate exceptions.
3. A permission matrix separating investigation, proposal, authorization and
   external execution.
4. Definitions for exposure, prevented overpayment and realized savings, with
   overlap and credit treatment documented.
5. A prioritized sample set and access plan for the next implementation cycle.

The local application can capture investigation decisions and proposed actions
now. Descriptive reviewer names are not authenticated identities; local records
do not establish SAP approval, payment, a sent communication or a realized saving.
