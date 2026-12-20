import importlib.util
import json
import os
import sys
import types
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEST_PASSCODE = "unit-test-only-dummy-value"
PHONE_ACTIVE_OLD_DELHI = "+91" + "9" + ("0" * 6) + "210"
PHONE_SHELTERED = "+91" + "9" + ("0" * 6) + "211"
PHONE_OPTED_OUT = "+91" + "9" + ("0" * 6) + "212"
PHONE_ACTIVE_KAROL_BAGH = "+91" + "8" + ("0" * 6) + "315"


class FakeTable:
    def __init__(self, items=None):
        self.items = list(items) if items else []

    def scan(self, **kwargs):
        return {"Items": list(self.items)}

    def put_item(self, **kwargs):
        self.items.append(dict(kwargs["Item"]))
        return {}


def _load_module(mod_name: str, rel_path: str, tables: dict):
    fake_boto3 = types.SimpleNamespace(
        resource=lambda _: types.SimpleNamespace(Table=lambda name: tables[name])
    )
    old_boto3 = sys.modules.get("boto3")
    sys.modules["boto3"] = fake_boto3
    try:
        spec = importlib.util.spec_from_file_location(mod_name, ROOT / rel_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        if old_boto3 is not None:
            sys.modules["boto3"] = old_boto3
        else:
            sys.modules.pop("boto3", None)


def _http_event(method="POST", passcode=TEST_PASSCODE):
    headers = {}
    if passcode is not None:
        headers["X-Staff-Passcode"] = passcode
    return {
        "requestContext": {"http": {"method": method}},
        "headers": headers,
    }


class TestAlertsAndOutbox(unittest.TestCase):
    def setUp(self):
        os.environ["PEOPLE_TABLE"] = "TestPeople"
        os.environ["SHELTERS_TABLE"] = "TestShelters"
        os.environ["OUTBOX_TABLE"] = "TestOutbox"
        os.environ["STAFF_PASSCODE"] = TEST_PASSCODE

        self.people_table = FakeTable(
            [
                {"phone": PHONE_ACTIVE_OLD_DELHI, "area": "Old Delhi", "status": "active"},
                {"phone": PHONE_SHELTERED, "area": "Old Delhi", "status": "sheltered"},
                {"phone": PHONE_OPTED_OUT, "area": "Old Delhi", "status": "opted_out"},
                {"phone": PHONE_ACTIVE_KAROL_BAGH, "area": "Karol Bagh", "status": "active"},
            ]
        )
        self.shelters_table = FakeTable(
            [
                {
                    "shelterId": "ns-007",
                    "name": "Lahori Gate",
                    "nameHi": "लाहौरी गेट",
                    "area": "Old Delhi",
                    "areaHi": "पुरानी दिल्ली",
                    "freeBeds": Decimal("8"),
                },
                {
                    "shelterId": "ns-011",
                    "name": "Fatehpuri",
                    "nameHi": "फतेहपुरी रेलवे स्टेशन",
                    "area": "Old Delhi",
                    "areaHi": "पुरानी दिल्ली",
                    "freeBeds": Decimal("12"),
                },
                {
                    "shelterId": "ns-022",
                    "name": "Mori Gate",
                    "nameHi": "फूल मंडी, मोरी गेट",
                    "area": "Old Delhi",
                    "areaHi": "पुरानी दिल्ली",
                    "freeBeds": Decimal("5"),
                },
                {
                    "shelterId": "ns-025",
                    "name": "Ajmere Gate",
                    "nameHi": "गली बोरियां, अजमेरी गेट",
                    "area": "Old Delhi",
                    "areaHi": "पुरानी दिल्ली",
                    "freeBeds": Decimal("20"),
                },
                {
                    "shelterId": "ns-013",
                    "name": "Jhandewalan",
                    "area": "Karol Bagh",
                    "freeBeds": Decimal("3"),
                },
            ]
        )
        self.outbox_table = FakeTable()
        self.tables = {
            "TestPeople": self.people_table,
            "TestShelters": self.shelters_table,
            "TestOutbox": self.outbox_table,
        }
        self.send_app = _load_module("send_alerts_app", "backend/send_alerts/app.py", self.tables)
        self.outbox_app = _load_module("outbox_app", "backend/outbox/app.py", self.tables)

    def tearDown(self):
        for var in ("PEOPLE_TABLE", "SHELTERS_TABLE", "OUTBOX_TABLE", "STAFF_PASSCODE"):
            os.environ.pop(var, None)

    def test_only_active_people_get_messages_max_3_shelters_area_matched_and_no_full_phone(self):
        resp = self.send_app.lambda_handler(_http_event("POST"), None)
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["created"], 2)

        self.assertEqual(len(self.outbox_table.items), 2)
        by_area = {item["area"]: item for item in self.outbox_table.items}

        # Old Delhi active person gets top 3 shelters by freeBeds (20, 12, 8 — Mori Gate with 5 excluded)
        old_delhi_msg = by_area["Old Delhi"]
        self.assertEqual(old_delhi_msg["maskedPhone"], "+91 XXXXX XX210")
        self.assertEqual(
            old_delhi_msg["textEn"],
            "Aasra: beds free tonight - Ajmere Gate (Old Delhi): 20; Fatehpuri (Old Delhi): 12; Lahori Gate (Old Delhi): 8. Help: 14461",
        )
        self.assertEqual(old_delhi_msg["text"], old_delhi_msg["textEn"])
        self.assertEqual(
            old_delhi_msg["textHi"],
            "आसरा: आज रात खाली बिस्तर - गली बोरियां, अजमेरी गेट (पुरानी दिल्ली): 20; फतेहपुरी रेलवे स्टेशन (पुरानी दिल्ली): 12; लाहौरी गेट (पुरानी दिल्ली): 8। मदद: 14461",
        )

        # Karol Bagh shelter has NO nameHi/areaHi -> Hindi SMS falls back cleanly to English name & area
        kb_msg = by_area["Karol Bagh"]
        self.assertEqual(kb_msg["maskedPhone"], "+91 XXXXX XX315")
        self.assertEqual(
            kb_msg["textEn"],
            "Aasra: beds free tonight - Jhandewalan (Karol Bagh): 3. Help: 14461",
        )
        self.assertEqual(
            kb_msg["textHi"],
            "आसरा: आज रात खाली बिस्तर - Jhandewalan (Karol Bagh): 3। मदद: 14461",
        )
        self.assertIn("Jhandewalan", kb_msg["textHi"])
        self.assertIn("3", kb_msg["textHi"])
        self.assertIn("14461", kb_msg["textHi"])

        # Verify TTL is ~7 days from now and NO full phone number exists anywhere in Outbox
        now_ts = int(datetime.now(timezone.utc).timestamp())
        for item in self.outbox_table.items:
            self.assertNotIn("phone", item)
            serialized = json.dumps(item)
            for full_phone in (
                PHONE_ACTIVE_OLD_DELHI,
                PHONE_SHELTERED,
                PHONE_OPTED_OUT,
                PHONE_ACTIVE_KAROL_BAGH,
            ):
                self.assertNotIn(full_phone, serialized)
                self.assertNotIn(full_phone[-10:], serialized)
            ttl_delta = item["expiresAt"] - now_ts
            self.assertGreater(ttl_delta, 6 * 86400)
            self.assertLessEqual(ttl_delta, 7 * 86400 + 60)

    def test_no_free_beds_creates_no_message(self):
        self.shelters_table.items = [
            {"shelterId": "ns-007", "name": "Lahori Gate", "area": "Old Delhi", "freeBeds": Decimal("0")},
            {"shelterId": "ns-013", "name": "Jhandewalan", "area": "Karol Bagh", "freeBeds": Decimal("0")},
        ]
        resp = self.send_app.lambda_handler(_http_event("POST"), None)
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(json.loads(resp["body"])["created"], 0)
        self.assertEqual(self.outbox_table.items, [])

    def test_wrong_or_missing_passcode_returns_401_on_send_and_outbox(self):
        for bad_pass in ("wrong-value", None):
            with self.subTest(bad_pass=bad_pass):
                r_send = self.send_app.lambda_handler(_http_event("POST", bad_pass), None)
                self.assertEqual(r_send["statusCode"], 401)
                self.assertEqual(json.loads(r_send["body"]), {"error": "Unauthorized"})

                r_outbox = self.outbox_app.lambda_handler(_http_event("GET", bad_pass), None)
                self.assertEqual(r_outbox["statusCode"], 401)
                self.assertEqual(json.loads(r_outbox["body"]), {"error": "Unauthorized"})
        self.assertEqual(self.outbox_table.items, [])

    def test_eventbridge_schedule_trigger_runs_without_http_passcode(self):
        eb_event = {"source": "aws.events", "detail-type": "Scheduled Event"}
        result = self.send_app.lambda_handler(eb_event, None)
        self.assertEqual(result["created"], 2)
        self.assertEqual(len(self.outbox_table.items), 2)

    def test_get_outbox_newest_first_max_50_and_never_exposes_phone(self):
        for i in range(60):
            self.outbox_table.items.append(
                {
                    "messageId": f"msg-{i:02d}",
                    "maskedPhone": "+91 XXXXX XX210",
                    "area": "Old Delhi",
                    "text": f"Aasra: beds free tonight - Shelter {i}",
                    "createdAt": f"2026-12-18T12:{i:02d}:00+00:00",
                    "expiresAt": Decimal("1800000000"),
                }
            )

        resp = self.outbox_app.lambda_handler(_http_event("GET"), None)
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        messages = body["messages"]
        self.assertEqual(len(messages), 50)
        self.assertEqual(messages[0]["messageId"], "msg-59")
        self.assertEqual(messages[-1]["messageId"], "msg-10")
        for msg in messages:
            self.assertNotIn("phone", msg)
            self.assertEqual(msg["maskedPhone"], "+91 XXXXX XX210")


if __name__ == "__main__":
    unittest.main()
