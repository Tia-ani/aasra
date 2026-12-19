import importlib.util
import json
import os
import sys
import types
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEST_PASSCODE = "unit-test-only-dummy-value"
PHONE_SHELTERED_1 = "+91" + "9" + ("0" * 6) + "401"
PHONE_SHELTERED_AT_CAP = "+91" + "9" + ("0" * 6) + "402"
PHONE_OPTED_OUT = "+91" + "9" + ("0" * 6) + "403"
PHONE_ACTIVE = "+91" + "9" + ("0" * 6) + "404"


class FakeClientError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakePeopleTable:
    def __init__(self, items):
        self.items = {i["phone"]: dict(i) for i in items}

    def scan(self, **kwargs):
        items = list(self.items.values())
        if kwargs.get("FilterExpression") == "#st = :sheltered":
            items = [i for i in items if i.get("status") == "sheltered"]
        return {"Items": items}

    def update_item(self, **kwargs):
        phone = kwargs["Key"]["phone"]
        person = self.items.get(phone)
        if not person or person.get("status") != "sheltered":
            raise FakeClientError("ConditionalCheckFailedException")
        vals = kwargs["ExpressionAttributeValues"]
        person["status"] = vals[":active"]
        person["shelterId"] = vals[":nullVal"]
        person["updatedAt"] = vals[":now"]
        return {}


class FakeSheltersTable:
    def __init__(self, items):
        self.items = {i["shelterId"]: dict(i) for i in items}

    def update_item(self, **kwargs):
        sid = kwargs["Key"]["shelterId"]
        shelter = self.items.get(sid)
        if not shelter or int(shelter["freeBeds"]) >= int(shelter["capacity"]):
            raise FakeClientError("ConditionalCheckFailedException")
        vals = kwargs["ExpressionAttributeValues"]
        shelter["freeBeds"] = Decimal(str(int(shelter["freeBeds"]) + int(vals[":one"])))
        shelter["updatedAt"] = vals[":now"]
        return {}


def _load_reset_module(people_table, shelters_table):
    tables = {"TestPeople": people_table, "TestShelters": shelters_table}
    fake_boto3 = types.SimpleNamespace(
        resource=lambda _: types.SimpleNamespace(Table=lambda name: tables[name])
    )
    fake_botocore = types.ModuleType("botocore")
    fake_botocore_exc = types.ModuleType("botocore.exceptions")
    fake_botocore_exc.ClientError = FakeClientError
    fake_botocore.exceptions = fake_botocore_exc

    saved = {k: sys.modules.get(k) for k in ("boto3", "botocore", "botocore.exceptions")}
    sys.modules["boto3"] = fake_boto3
    sys.modules["botocore"] = fake_botocore
    sys.modules["botocore.exceptions"] = fake_botocore_exc

    try:
        spec = importlib.util.spec_from_file_location(
            "morning_reset_app", ROOT / "backend" / "morning_reset" / "app.py"
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        for k, v in saved.items():
            if v is not None:
                sys.modules[k] = v
            else:
                sys.modules.pop(k, None)


def _http_event(passcode=TEST_PASSCODE):
    headers = {}
    if passcode is not None:
        headers["X-Staff-Passcode"] = passcode
    return {
        "requestContext": {"http": {"method": "POST"}},
        "headers": headers,
    }


class TestMorningReset(unittest.TestCase):
    def setUp(self):
        os.environ["PEOPLE_TABLE"] = "TestPeople"
        os.environ["SHELTERS_TABLE"] = "TestShelters"
        os.environ["STAFF_PASSCODE"] = TEST_PASSCODE

        self.people_table = FakePeopleTable(
            [
                {"phone": PHONE_SHELTERED_1, "area": "Old Delhi", "status": "sheltered", "shelterId": "ns-007"},
                {"phone": PHONE_SHELTERED_AT_CAP, "area": "Old Delhi", "status": "sheltered", "shelterId": "ns-full"},
                {"phone": PHONE_OPTED_OUT, "area": "Old Delhi", "status": "opted_out", "shelterId": None},
                {"phone": PHONE_ACTIVE, "area": "Karol Bagh", "status": "active", "shelterId": None},
            ]
        )
        self.shelters_table = FakeSheltersTable(
            [
                {"shelterId": "ns-007", "capacity": Decimal("350"), "freeBeds": Decimal("10")},
                {"shelterId": "ns-full", "capacity": Decimal("20"), "freeBeds": Decimal("20")},
            ]
        )
        self.app = _load_reset_module(self.people_table, self.shelters_table)

    def tearDown(self):
        for var in ("PEOPLE_TABLE", "SHELTERS_TABLE", "STAFF_PASSCODE"):
            os.environ.pop(var, None)

    def test_sheltered_becomes_active_beds_restored_capped_at_capacity_and_opted_out_untouched(self):
        resp = self.app.lambda_handler(_http_event(), None)
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["reset"], 2)
        self.assertEqual(body["bedsRestored"], 1)

        # Sheltered people became active with shelterId cleared
        self.assertEqual(self.people_table.items[PHONE_SHELTERED_1]["status"], "active")
        self.assertIsNone(self.people_table.items[PHONE_SHELTERED_1]["shelterId"])
        self.assertEqual(self.people_table.items[PHONE_SHELTERED_AT_CAP]["status"], "active")
        self.assertIsNone(self.people_table.items[PHONE_SHELTERED_AT_CAP]["shelterId"])

        # Beds incremented on ns-007 (10 -> 11), capped at capacity on ns-full (20 -> 20)
        self.assertEqual(self.shelters_table.items["ns-007"]["freeBeds"], Decimal("11"))
        self.assertEqual(self.shelters_table.items["ns-full"]["freeBeds"], Decimal("20"))

        # Opted-out and already-active people untouched
        self.assertEqual(self.people_table.items[PHONE_OPTED_OUT]["status"], "opted_out")
        self.assertNotIn("updatedAt", self.people_table.items[PHONE_OPTED_OUT])
        self.assertEqual(self.people_table.items[PHONE_ACTIVE]["status"], "active")
        self.assertNotIn("updatedAt", self.people_table.items[PHONE_ACTIVE])

    def test_running_twice_changes_nothing_on_second_run(self):
        first = self.app.lambda_handler({"source": "aws.events"}, None)
        self.assertEqual(first["reset"], 2)
        self.assertEqual(first["bedsRestored"], 1)

        second = self.app.lambda_handler({"source": "aws.events"}, None)
        self.assertEqual(second["reset"], 0)
        self.assertEqual(second["bedsRestored"], 0)
        self.assertEqual(self.shelters_table.items["ns-007"]["freeBeds"], Decimal("11"))
        self.assertEqual(self.shelters_table.items["ns-full"]["freeBeds"], Decimal("20"))
        self.assertEqual(self.people_table.items[PHONE_OPTED_OUT]["status"], "opted_out")

    def test_wrong_or_missing_passcode_returns_401(self):
        for bad_pass in ("wrong-value", None):
            with self.subTest(bad_pass=bad_pass):
                resp = self.app.lambda_handler(_http_event(bad_pass), None)
                self.assertEqual(resp["statusCode"], 401)
                self.assertEqual(json.loads(resp["body"]), {"error": "Unauthorized"})
        self.assertEqual(self.people_table.items[PHONE_SHELTERED_1]["status"], "sheltered")


if __name__ == "__main__":
    unittest.main()
