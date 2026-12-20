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


class FakeClientError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


def _load_update_module(fake_table):
    fake_boto3 = types.SimpleNamespace(
        resource=lambda _: types.SimpleNamespace(Table=lambda _name: fake_table)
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
            "update_shelter_app", ROOT / "backend" / "update_shelter" / "app.py"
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


class FakeSheltersTable:
    def __init__(self, items=None):
        self.items = items or {
            "ns-007": {
                "shelterId": "ns-007",
                "nsCode": "007",
                "name": "Lahori Gate",
                "nameHi": "लाहौरी गेट",
                "area": "Old Delhi",
                "areaHi": "पुरानी दिल्ली",
                "address": "Lahori Gate, Delhi",
                "capacity": Decimal("350"),
                "freeBeds": Decimal("8"),
            }
        }
        self.last_call = None

    def update_item(self, **kwargs):
        self.last_call = kwargs
        shelter_id = kwargs["Key"]["shelterId"]
        free_beds = kwargs["ExpressionAttributeValues"][":freeBeds"]
        updated_at = kwargs["ExpressionAttributeValues"][":updatedAt"]

        item = self.items.get(shelter_id)
        if item is None or free_beds > int(item["capacity"]):
            raise FakeClientError("ConditionalCheckFailedException")

        updated = dict(item)
        updated["freeBeds"] = Decimal(str(free_beds))
        updated["updatedAt"] = updated_at
        self.items[shelter_id] = updated
        return {"Attributes": updated}


def _make_event(shelter_id="ns-007", body=None, passcode=TEST_PASSCODE):
    headers = {}
    if passcode is not None:
        headers["X-Staff-Passcode"] = passcode
    return {
        "pathParameters": {"id": shelter_id},
        "headers": headers,
        "body": json.dumps(body) if body is not None else "",
    }


class TestUpdateShelter(unittest.TestCase):
    def setUp(self):
        os.environ["SHELTERS_TABLE"] = "TestShelters"
        os.environ["STAFF_PASSCODE"] = TEST_PASSCODE
        self.table = FakeSheltersTable()
        self.app = _load_update_module(self.table)

    def tearDown(self):
        os.environ.pop("SHELTERS_TABLE", None)
        os.environ.pop("STAFF_PASSCODE", None)

    def test_wrong_passcode_returns_401_without_details(self):
        resp = self.app.lambda_handler(
            _make_event(body={"freeBeds": 10}, passcode="wrong-value"), None
        )
        self.assertEqual(resp["statusCode"], 401)
        self.assertEqual(json.loads(resp["body"]), {"error": "Unauthorized"})
        self.assertIsNone(self.table.last_call)

    def test_missing_passcode_returns_401_without_details(self):
        resp = self.app.lambda_handler(
            _make_event(body={"freeBeds": 10}, passcode=None), None
        )
        self.assertEqual(resp["statusCode"], 401)
        self.assertEqual(json.loads(resp["body"]), {"error": "Unauthorized"})
        self.assertIsNone(self.table.last_call)

    def test_negative_beds_returns_400(self):
        resp = self.app.lambda_handler(_make_event(body={"freeBeds": -1}), None)
        self.assertEqual(resp["statusCode"], 400)
        self.assertIsNone(self.table.last_call)

    def test_beds_above_capacity_returns_400(self):
        resp = self.app.lambda_handler(_make_event(body={"freeBeds": 351}), None)
        self.assertEqual(resp["statusCode"], 400)
        self.assertIn("capacity", json.loads(resp["body"])["error"].lower())

    def test_non_integer_values_return_400(self):
        for bad_val in (3.5, "10", True, False, None, []):
            with self.subTest(bad_val=bad_val):
                resp = self.app.lambda_handler(_make_event(body={"freeBeds": bad_val}), None)
                self.assertEqual(resp["statusCode"], 400)

    def test_valid_update_succeeds_and_returns_updated_shelter(self):
        resp = self.app.lambda_handler(_make_event(body={"freeBeds": 15}), None)
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["shelter"]["shelterId"], "ns-007")
        self.assertEqual(body["shelter"]["freeBeds"], 15)
        self.assertEqual(body["shelter"]["nameHi"], "लाहौरी गेट")
        self.assertEqual(body["shelter"]["areaHi"], "पुरानी दिल्ली")
        self.assertIn("updatedAt", body["shelter"])
        self.assertIn("attribute_exists(shelterId)", self.table.last_call["ConditionExpression"])
        self.assertIn(":freeBeds <= #cap", self.table.last_call["ConditionExpression"])
        self.assertEqual(self.table.last_call["ExpressionAttributeNames"], {"#cap": "capacity"})

    def test_zero_beds_is_allowed(self):
        resp = self.app.lambda_handler(_make_event(body={"freeBeds": 0}), None)
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(json.loads(resp["body"])["shelter"]["freeBeds"], 0)


if __name__ == "__main__":
    unittest.main()
