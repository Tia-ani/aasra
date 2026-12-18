import importlib.util
import json
import os
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEST_PASSCODE = "unit-test-only-dummy-value"
SYNTHETIC_LOCAL_NUMBER = "9" + ("0" * 6) + "210"
SYNTHETIC_E164_NUMBER = "+91" + SYNTHETIC_LOCAL_NUMBER


class FakeClientError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakePeopleTable:
    def __init__(self):
        self.items = {}
        self.last_put = None

    def put_item(self, **kwargs):
        self.last_put = kwargs
        item = kwargs["Item"]
        phone = item["phone"]
        if kwargs.get("ConditionExpression") == "attribute_not_exists(phone)" and phone in self.items:
            raise FakeClientError("ConditionalCheckFailedException")
        self.items[phone] = dict(item)
        return {}

    def scan(self, **kwargs):
        return {"Items": list(self.items.values())}


class FakeSheltersTable:
    def __init__(self, areas=None):
        self.areas = areas if areas is not None else ["Old Delhi", "Karol Bagh"]

    def scan(self, **kwargs):
        return {"Items": [{"area": a} for a in self.areas]}


def _load_people_module(people_table, shelters_table):
    def get_table(name):
        if name == "TestPeople":
            return people_table
        if name == "TestShelters":
            return shelters_table
        raise KeyError(name)

    fake_boto3 = types.SimpleNamespace(
        resource=lambda _: types.SimpleNamespace(Table=get_table)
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
            "people_app", ROOT / "backend" / "people" / "app.py"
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


def _make_event(method="POST", body=None, passcode=TEST_PASSCODE):
    headers = {}
    if passcode is not None:
        headers["X-Staff-Passcode"] = passcode
    return {
        "requestContext": {"http": {"method": method}},
        "headers": headers,
        "body": json.dumps(body) if body is not None else "",
    }


class TestPeopleEndpoints(unittest.TestCase):
    def setUp(self):
        os.environ["PEOPLE_TABLE"] = "TestPeople"
        os.environ["SHELTERS_TABLE"] = "TestShelters"
        os.environ["STAFF_PASSCODE"] = TEST_PASSCODE
        self.people_table = FakePeopleTable()
        self.shelters_table = FakeSheltersTable()
        self.app = _load_people_module(self.people_table, self.shelters_table)

    def tearDown(self):
        os.environ.pop("PEOPLE_TABLE", None)
        os.environ.pop("SHELTERS_TABLE", None)
        os.environ.pop("STAFF_PASSCODE", None)

    def test_wrong_and_missing_passcode_return_401(self):
        for bad_pass in ("wrong-value", None):
            with self.subTest(bad_pass=bad_pass):
                resp = self.app.lambda_handler(
                    _make_event(
                        "POST",
                        {"phone": SYNTHETIC_LOCAL_NUMBER, "area": "Old Delhi", "consent": True},
                        passcode=bad_pass,
                    ),
                    None,
                )
                self.assertEqual(resp["statusCode"], 401)
                self.assertEqual(json.loads(resp["body"]), {"error": "Unauthorized"})
        self.assertEqual(self.people_table.items, {})

    def test_bad_phone_returns_400(self):
        for bad_phone in ("5" + "0" * 9, "12345", "abcdefghij", "", None, 123456):
            with self.subTest(bad_phone=bad_phone):
                resp = self.app.lambda_handler(
                    _make_event(
                        "POST",
                        {"phone": bad_phone, "area": "Old Delhi", "consent": True},
                    ),
                    None,
                )
                self.assertEqual(resp["statusCode"], 400)
        self.assertEqual(self.people_table.items, {})

    def test_missing_or_false_consent_returns_400(self):
        for body in (
            {"phone": SYNTHETIC_LOCAL_NUMBER, "area": "Old Delhi"},
            {"phone": SYNTHETIC_LOCAL_NUMBER, "area": "Old Delhi", "consent": False},
            {"phone": SYNTHETIC_LOCAL_NUMBER, "area": "Old Delhi", "consent": "true"},
        ):
            with self.subTest(body=body):
                resp = self.app.lambda_handler(_make_event("POST", body), None)
                self.assertEqual(resp["statusCode"], 400)
        self.assertEqual(self.people_table.items, {})

    def test_unknown_area_returns_400(self):
        resp = self.app.lambda_handler(
            _make_event(
                "POST",
                {"phone": SYNTHETIC_LOCAL_NUMBER, "area": "Unknown Area", "consent": True},
            ),
            None,
        )
        self.assertEqual(resp["statusCode"], 400)
        self.assertIn("area", json.loads(resp["body"])["error"].lower())
        self.assertEqual(self.people_table.items, {})

    def test_valid_registration_stores_e164_and_returns_masked_only(self):
        resp = self.app.lambda_handler(
            _make_event(
                "POST",
                {"phone": SYNTHETIC_LOCAL_NUMBER, "area": "Old Delhi", "consent": True},
            ),
            None,
        )
        self.assertEqual(resp["statusCode"], 201)
        raw_response = resp["body"]
        self.assertNotIn(SYNTHETIC_LOCAL_NUMBER, raw_response)
        self.assertNotIn(SYNTHETIC_E164_NUMBER, raw_response)

        body = json.loads(raw_response)
        person = body["person"]
        self.assertTrue(person["personId"])
        self.assertEqual(person["maskedPhone"], "+91 XXXXX XX210")
        self.assertEqual(person["area"], "Old Delhi")
        self.assertEqual(person["status"], "active")
        self.assertIsNone(person["shelterId"])
        self.assertIn("consentAt", person)
        self.assertIn("createdAt", person)
        self.assertNotIn("phone", person)

        stored = self.people_table.items[SYNTHETIC_E164_NUMBER]
        self.assertEqual(stored["phone"], SYNTHETIC_E164_NUMBER)
        self.assertEqual(stored["status"], "active")
        self.assertIsNone(stored["shelterId"])

    def test_duplicate_phone_returns_409_and_does_not_overwrite(self):
        first = self.app.lambda_handler(
            _make_event(
                "POST",
                {"phone": SYNTHETIC_LOCAL_NUMBER, "area": "Old Delhi", "consent": True},
            ),
            None,
        )
        self.assertEqual(first["statusCode"], 201)
        original_record = dict(self.people_table.items[SYNTHETIC_E164_NUMBER])

        second = self.app.lambda_handler(
            _make_event(
                "POST",
                {"phone": SYNTHETIC_LOCAL_NUMBER, "area": "Karol Bagh", "consent": True},
            ),
            None,
        )
        self.assertEqual(second["statusCode"], 409)
        self.assertEqual(self.people_table.items[SYNTHETIC_E164_NUMBER], original_record)

    def test_list_people_returns_masked_phones_only(self):
        self.app.lambda_handler(
            _make_event(
                "POST",
                {"phone": SYNTHETIC_LOCAL_NUMBER, "area": "Old Delhi", "consent": True},
            ),
            None,
        )
        resp = self.app.lambda_handler(_make_event("GET"), None)
        self.assertEqual(resp["statusCode"], 200)
        self.assertNotIn(SYNTHETIC_LOCAL_NUMBER, resp["body"])
        self.assertNotIn(SYNTHETIC_E164_NUMBER, resp["body"])
        people = json.loads(resp["body"])["people"]
        self.assertEqual(len(people), 1)
        self.assertEqual(people[0]["maskedPhone"], "+91 XXXXX XX210")
        self.assertNotIn("phone", people[0])


if __name__ == "__main__":
    unittest.main()
