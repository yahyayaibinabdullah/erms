# Write an illustrated specification

**Revision 1.1** · [Agent prompt library](../README.md)

Use the [plain text](write-illustrated-specification.txt) for copying or the
[PDF](write-illustrated-specification.pdf) for upload.
Replace the three inputs or give them in your message.

For a worked example, read the [Move Orders specification](../../../specs/physical-move-orders.md).
Compare the [shared shelf illustration](../../../specs/assets/physical-move-orders/shelf-capacity.svg)
with the [clickable example](../../../mockups/move-orders/index.html#mixed).
See how the same counts explain the physical problem and the proposed interface.

## Prompt revision history

| Revision | Date | Change |
| --- | --- | --- |
| 1.1 | 2026-12-30 | Require workload estimates so implementers can select algorithms and verify UI, API and SQL designs at the expected scale. |
| 1.0 | 2026-12-30 | Added the 12-section structure, 12 quality checks and Move Orders examples to the library. |

---

## Task

Write an illustrated specification for [feature] in [product]. Save it and its
examples in [folder]. Use the supplied context. Stop at design review until I
authorize implementation.

Write for approvers, operators, implementers and maintainers, including future
agents. Aim for 70% ASD-STE100 style. Use short, active sentences and consistent
terms. Explain why each rule matters.

Check current behavior against approved specifications. Separate facts, proposals and
open questions. Never invent rules, approvals or costs. Use consistent, realistic
fictional data throughout.

### Standard document structure

**Header.** Include title, document ID, draft version number, status, author,
revision date, approver, approval date and links to related specifications and
documents. Mark missing approvals as pending.

**Navigation.** Link all sections and subsections in the table of contents. End each
section with a link to the contents. End each subsection with a link to its parent or
the contents.

Keep these 12 sections in order. If one does not apply, say why.

### Table of contents

1. [Purpose and scope](#1-purpose-and-scope)
2. [Terms and definitions](#2-terms-and-definitions)
3. [Problem and context](#3-problem-and-context)
    - [3.1 Operating environment and workload](#31-operating-environment-and-workload)
4. [Design decisions and rationale](#4-design-decisions-and-rationale)
5. [Functional requirements](#5-functional-requirements)
6. [User interface and workflows](#6-user-interface-and-workflows)
7. [Reports, forms and printed outputs](#7-reports-forms-and-printed-outputs)
8. [Technical considerations](#8-technical-considerations)
9. [Security and operational considerations](#9-security-and-operational-considerations)
10. [Decisions requiring approval](#10-decisions-requiring-approval)
11. [Acceptance checks](#11-acceptance-checks)
12. [Revision history](#12-revision-history)

### 1. Purpose and scope

State the objective, audience, expected outcome, inclusions, exclusions and
dependencies.

[↑ Contents](#table-of-contents)

### 2. Terms and definitions

Define terms, abbreviations and units. Give examples to distinguish similar concepts.

[↑ Contents](#table-of-contents)

### 3. Problem and context

Use illustrations and diagrams to explain the problem before showing screens. Show
the people, actions, risks and outcome. Use charts or infographics to clarify
quantities or impact.

#### 3.1 Operating environment and workload

Use a table to compare current measurements with estimates for the forecast period.
Give the scope, units, source, date and assumptions for each figure.

- **Users.** Total users of this feature and typical and peak concurrent users.
- **Data.** Counts of aggregations, records, digital components, Sites, physical
  spaces, boxes and other relevant objects. Include growth, the largest Site or
  branch and typical and maximum counts per parent.
- **Files.** Minimum, average and maximum expected file sizes by file type.
- **Activity.** Typical and peak request rates, result counts, page and batch
  sizes and competing jobs.
- **Deployment.** Relevant CPU, memory, storage, network and database constraints.

Mark unknowns. Ask for missing figures that could change the design. Keep workload
estimates separate from product limits and approved performance targets.

[↑ Problem and context](#3-problem-and-context)

[↑ Contents](#table-of-contents)

### 4. Design decisions and rationale

Compare options under the same conditions. Use tables for benefits, drawbacks, risks,
costs and impact. Explain each major choice with an example. Label estimates and
assumptions.

[↑ Contents](#table-of-contents)

### 5. Functional requirements

Give each rule a stable ID. Specify conditions, permitted and blocked actions,
results and what must stay unchanged. Use decision trees for branching rules. Cover
normal, boundary and failure cases.

[↑ Contents](#table-of-contents)

### 6. User interface and workflows

Follow the product design. Include captioned screenshots and clickable HTML mockups.
Give steps and expected results for success, failure, correction, Back and Reset.
Check paging and accessibility. Where applicable, verify English (LTR), Arabic (RTL)
and mixed text.

[↑ Contents](#table-of-contents)

### 7. Reports, forms and printed outputs

Supply a reusable template and a populated sample for each output. Explain fields,
placeholders and totals. Show actual paper size and page breaks.

[↑ Contents](#table-of-contents)

### 8. Technical considerations

Identify affected modules, data and interfaces. Use the figures in section 3.1 to
justify algorithms, UI paging, API request and response sizes, SQL access paths
and indexes. Explain how the work grows with data volume and concurrency.
Where useful, include short code examples or pseudocode with inputs, results and errors.

[↑ Contents](#table-of-contents)

### 9. Security and operational considerations

Cover permissions, privacy, audit, concurrency, retries, partial work, recovery and
performance. For settings, specify path, scope, unit, default, valid values and
effect on existing work.

[↑ Contents](#table-of-contents)

### 10. Decisions requiring approval

List each open question, options, recommendation, consequences and approval status in
a table. Link affected rules. If none remain, say so.

[↑ Contents](#table-of-contents)

### 11. Acceptance checks

Link each requirement to its module or proposed change and a check ID. Give
conditions, action, expected result and prohibited side effects. Cover denied access
and recovery. Specify representative and peak workloads from section 3.1 and the
targets to check. Distinguish planned and executed checks.

[↑ Contents](#table-of-contents)

### 12. Revision history

Record version, date, author, changes, reasons and approval evidence. Update affected
rules, examples, mockups and checks after each decision.

[↑ Contents](#table-of-contents)

### Mandatory specification quality checklist

Open all links, inspect rendered examples and try every mockup. Before handoff, mark
each check Pass, Gap or Not applicable. Cite evidence, explain exceptions and fix
gaps where possible.

- [ ] **01** Clear language follows the 70% ASD-STE100 style target.
- [ ] **02** The header is complete and references are correct.
- [ ] **03** Purpose and scope come first. All 12 sections are in order.
- [ ] **04** Terms and units are defined and consistent.
- [ ] **05** All navigation and reference links work.
- [ ] **06** Major decisions explain alternatives, rationale, costs and impact. Workload figures support UI, API and SQL choices.
- [ ] **07** Templates and populated samples are complete and readable.
- [ ] **08** Visuals explain the problem. Images render and interactive scenarios work.
- [ ] **09** Code examples agree with the rules and expected results.
- [ ] **10** Examples, forms, templates, mockups and reports use consistent, realistic data.
- [ ] **11** The approval section identifies all pending decisions.
- [ ] **12** Each requirement has a traceable check and accurate test status. Checks cover the expected workloads.

Link the specification, mockups and samples. Return the completed checklist
separately. Identify unresolved gaps and decisions that need my approval.

[↑ Contents](#table-of-contents)
