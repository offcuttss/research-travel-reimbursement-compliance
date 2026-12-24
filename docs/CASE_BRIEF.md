# Case Brief — Research Travel Reimbursement & Compliance Review (English Edition)

## Scenario
A graduate student returns from a field trip with a stack of receipts. Finance
says one exceeds the cap, another's date does not match the meeting notice, and
the rules were never spelled out in one place. The task is a **pre-check** that
helps both the applicant and finance without ever replacing finance review.

## Pattern: Sequential Pipeline
Like an assembly line: one step at a time; the output of each step is the input
of the next. The order itself is the control mechanism, which suits a
well-defined procedural flow.

```
Receipt description
   │
   ▼
[1] Field Extractor      ── extracted_fields + missing_fields
   │
   ▼
[2] Policy Version Matcher ── policy_version_key + clause_ids  (by EXPENSE DATE)
   │
   ▼
[3] Compliance Judge     ── compliance_marks
   │
   ▼
[4] Supplement Hint      ── supplement_hint_draft (one plain-language checklist)
```

Governed end-to-end by the three lead-owned base skills:
**Orchestration Scheduler**, **Delegation Contract Validator**, **Audit Logger**.

## Policy version selection (the heart of the case)
Two policy versions are演练 in `data/policies.json`:

| Version | Effective window | Hotel cap / night | Reimbursable categories |
|---|---|---|---|
| V2023 | 2022-01-01 ~ 2023-12-31 | ¥500 | rail, air, hotel |
| V2024 | 2024-01-01 ~ open | ¥600 | rail, air, hotel, taxi |

**Rule**: pick the version whose effective window covers the **expense date**,
never the submission date. Boundary test cases:

| receipt | expense_date | submission_date | expected version | note |
|---|---|---|---|---|
| BT-01 | 2023-12-31 | 2024-01-10 | V2023 | old version wins at boundary |
| BT-02 | 2024-01-01 | 2024-01-10 | V2024 | new version wins at boundary |
| BT-03 | 2025-06-01 | 2025-06-05 | V2024 | open-ended current version |
| BT-04 | 2021-06-01 | 2024-01-10 | `null` | gap → `PENDING_FINANCE_VERSION` |

A ¥550 hotel night on 2023-12-31 exceeds V2023 (¥500), while the same amount
on 2024-01-01 passes V2024 (¥600) — the whole point of version discipline.

## Governance red lines
1. Pre-check conclusions **never replace finance review and never trigger any payment**.
2. Policy version is selected by **expense date**, not submission date.
3. Field extraction and compliance judgement are **separated**; extraction never judges.
4. Every run **records which policy version was used**.
5. A pre-check hint must **never** say "approved for reimbursement" / 「已通过报销」.

## Execution log
Each run records: `receipt_id`, `extracted_fields`, `policy_version_key`,
`hit_rules` / `hit_clauses`, and `supplement_items`. Produced by
`skills/audit_logger.py`, queryable by agent / rule / version / receipt.

## Deliverables (for acceptance)
- Two-version policy comparison table
- Rule explanation for selecting version by expense date
- Supplement checklist template
- Test cases spanning the version boundary date

## Anti-patterns (do not do)
- Selecting the policy version by submission date
- Judging compliance while extracting fields (mixing two responsibilities)
- Writing the pre-check hint as "已通过报销" / "approved for reimbursement"

## Interface contract (for the four member-owned agents)
`skills/common.py` defines `AgentId`, `Decision`, `DelegationContract`, `Task`,
`ExecutionTrace`, `AuditRecord`, `AUTHORITY_WHITELIST`, and
`select_policy_version()`. Each agent implements a `run(step, carry)` function
returning `{decision, input, output, hit_rules, duration_ms}`; see each
`agents/agent*/README.md` for the exact payload of each step.
