# -*- coding: utf-8 -*-
"""Agent 3 专属工具包单元测试。"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = AGENT_DIR.parents[1]
sys.path.insert(0, str(AGENT_DIR))
sys.path.insert(0, str(REPO_ROOT / "skills"))

from compliance_skill import (  # noqa: E402
    ComplianceSkill,
    ITEM_CATEGORY,
    ITEM_DATE,
    ITEM_HOTEL_CAP,
    ITEM_HEADER,
    ITEM_TRAVEL_PERIOD,
    RULE_AMOUNT_EXCEEDS,
    RULE_CATEGORY_NOT_ALLOWED,
    RULE_DATE_OUT_OF_PERIOD,
    VERDICT_CATEGORY_NOT_ALLOWED,
    VERDICT_DATE_MISMATCH,
    VERDICT_MANUAL,
    VERDICT_MISSING_FIELD,
    VERDICT_OVER_CAP,
    parse_clauses,
    parse_trip_period,
)

POLICIES = json.loads((REPO_ROOT / "data" / "policies.json").read_text(encoding="utf-8"))["versions"]
V2023_CLAUSES = ["V2023-A3", "V2023-B1", "V2023-C1"]
V2024_CLAUSES = ["V2024-A3", "V2024-B1", "V2024-C1"]
TRIP_PERIOD = {"start": "2023-06-10", "end": "2023-06-20"}


def judge(fields, version="V2023", clause_ids=None, trip_period=TRIP_PERIOD, expense_date=None):
    return ComplianceSkill().judge(
        fields=fields,
        clause_ids=V2023_CLAUSES if clause_ids is None and version == "V2023" else (clause_ids or V2024_CLAUSES),
        policy_version_key=version,
        policy_versions=POLICIES,
        trip_period=trip_period,
        expense_date=expense_date,
        receipt_id="R-TEST",
    )


class TestClauseParsing(unittest.TestCase):
    def test_parse_v2023_and_v2024_limits(self):
        c23 = parse_clauses(V2023_CLAUSES, "V2023", POLICIES)
        c24 = parse_clauses(V2024_CLAUSES, "V2024", POLICIES)
        self.assertEqual(c23["caps"]["hotel"], (500.0, "V2023-A3"))
        self.assertEqual(c24["caps"]["hotel"], (600.0, "V2024-A3"))
        self.assertEqual(c23["allowed_categories"], {"rail", "air", "hotel"})
        self.assertEqual(c24["allowed_categories"], {"rail", "air", "hotel", "taxi"})
        self.assertEqual(c23["header_required_clause"], "V2023-C1")

    def test_parse_trip_period_formats(self):
        self.assertEqual(
            parse_trip_period("2023-06-10~2023-06-20"),
            parse_trip_period({"start": "2023-06-10", "end": "2023-06-20"}),
        )
        self.assertEqual(
            parse_trip_period("2023-06-10 to 2023-06-20"),
            parse_trip_period({"start": "2023-06-10", "end": "2023-06-20"}),
        )
        self.assertIsNone(parse_trip_period("2023-06-20~2023-06-10"))
        self.assertIsNone(parse_trip_period("not a period"))


class TestAmountJudgement(unittest.TestCase):
    def test_over_cap_reports_excess_and_clause(self):
        marks = judge({"date": "2023-06-15", "amount": 720.0, "category": "hotel", "nights": 1, "header": "Lab"})
        cap = next(m for m in marks if m["item"] == ITEM_HOTEL_CAP)
        self.assertEqual(cap["verdict"], VERDICT_OVER_CAP)
        self.assertEqual(cap["flag"], VERDICT_OVER_CAP)
        self.assertEqual(cap["exceeds_by"], 220.0)
        self.assertEqual(cap["excess"], 220.0)
        self.assertEqual(cap["clause"], "V2023-A3")
        self.assertEqual(cap["rule_ref"], "V2023-A3")
        self.assertEqual(cap["limit"], 500.0)
        self.assertIn(RULE_AMOUNT_EXCEEDS, cap["hit_rules"])

    def test_boundary_550_v2023_exceeds_but_v2024_passes(self):
        fields = {"date": "2023-12-31", "amount": 550.0, "category": "hotel", "nights": 1, "header": "Lab"}
        m23 = judge(fields, version="V2023", clause_ids=V2023_CLAUSES, trip_period=None)
        m24 = judge(fields, version="V2024", clause_ids=V2024_CLAUSES, trip_period=None)
        self.assertEqual([m["exceeds_by"] for m in m23 if m["item"] == ITEM_HOTEL_CAP], [50.0])
        self.assertEqual([m for m in m24 if m["item"] == ITEM_HOTEL_CAP], [])

    def test_exact_cap_and_multi_nights(self):
        exact = judge({"date": "2023-06-15", "amount": 500.0, "category": "hotel", "nights": 1, "header": "Lab"})
        self.assertEqual([m for m in exact if m["item"] == ITEM_HOTEL_CAP], [])
        multi = judge({"date": "2023-06-15", "amount": 1200.0, "category": "hotel", "nights": 2, "header": "Lab"})
        self.assertEqual([m["exceeds_by"] for m in multi if m["item"] == ITEM_HOTEL_CAP], [200.0])

    def test_missing_or_invalid_amount_and_nights_are_manual(self):
        no_amount = judge({"date": "2023-06-15", "category": "hotel", "nights": 1, "header": "Lab"})
        self.assertEqual([m["verdict"] for m in no_amount if m["item"] == "amount"], [VERDICT_MANUAL])
        bad_nights = judge({"date": "2023-06-15", "amount": 700.0, "category": "hotel", "nights": 0, "header": "Lab"})
        self.assertEqual([m["verdict"] for m in bad_nights if m["item"] == "nights"], [VERDICT_MANUAL])


class TestDateCategoryHeaderJudgement(unittest.TestCase):
    def test_date_out_of_trip_period(self):
        marks = judge({"date": "2023-06-25", "amount": 300.0, "category": "hotel", "header": "Lab"})
        date_mark = next(m for m in marks if m["item"] == ITEM_DATE)
        self.assertEqual(date_mark["verdict"], VERDICT_DATE_MISMATCH)
        self.assertIn(RULE_DATE_OUT_OF_PERIOD, date_mark["hit_rules"])

    def test_trip_period_missing_is_manual_not_guessed(self):
        marks = judge(
            {"date": "2023-06-15", "amount": 300.0, "category": "hotel", "header": "Lab"},
            trip_period=None,
        )
        self.assertEqual([m["verdict"] for m in marks if m["item"] == ITEM_TRAVEL_PERIOD], [VERDICT_MANUAL])

    def test_receipt_date_conflicts_with_expense_date(self):
        marks = judge(
            {"date": "2023-06-15", "amount": 300.0, "category": "hotel", "header": "Lab"},
            expense_date="2023-06-16",
        )
        self.assertEqual([m["verdict"] for m in marks if m["item"] == ITEM_DATE], [VERDICT_MANUAL])

    def test_category_allowed_differs_by_version(self):
        fields = {"date": "2024-06-10", "amount": 35.0, "category": "taxi", "header": "Lab"}
        m23 = judge(fields, version="V2023", clause_ids=V2023_CLAUSES, trip_period=None)
        m24 = judge(fields, version="V2024", clause_ids=V2024_CLAUSES, trip_period=None)
        cat23 = next(m for m in m23 if m["item"] == ITEM_CATEGORY)
        self.assertEqual(cat23["verdict"], VERDICT_CATEGORY_NOT_ALLOWED)
        self.assertEqual(cat23["clause"], "V2023-B1")
        self.assertIn(RULE_CATEGORY_NOT_ALLOWED, cat23["hit_rules"])
        self.assertEqual([m for m in m24 if m["item"] == ITEM_CATEGORY], [])

    def test_missing_header_is_marked(self):
        marks = judge({"date": "2023-06-15", "amount": 300.0, "category": "hotel", "header": ""})
        header = next(m for m in marks if m["item"] == ITEM_HEADER)
        self.assertEqual(header["verdict"], VERDICT_MISSING_FIELD)
        self.assertEqual(header["clause"], "V2023-C1")


if __name__ == "__main__":
    unittest.main()
