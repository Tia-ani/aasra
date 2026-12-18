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
SYNTHETIC_PHONE = "+91" + "9" + ("0" * 6) + "210"
PERSON_ID = "11111111-2222-4333-8444-555555555555"


class FakeClientError(Exception):
    def __init__(self, code: str, cancellation_reasons=None):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}
        if cancellation_reasons is not None:
            self.response["CancellationReasons"] = cancellation_reasons


class FakePeopleTable:
    def __init__(self, items=None):
        self.items = dict(items) if items else {}

    def scan(self, **kwargs):
        items = list(self.items.values())
        expr = kwargs.get("FilterExpression")
        if expr == "personId = :pid":
            pid = kwargs["ExpressionAttributeValues"][":pid"]
            items = [i for i in items if i.get("personId") == pid]
        return {"Items": items}

    def update_item(self, **kwargs):
        phone = kwargs["Key"]["phone"]
        person = self.items.get(phone)
        if not person:
            raise FakeClientError("ConditionalCheckFailedException")
        vals = kwargs["ExpressionAttributeValues"]
        if "#st <> :opted_out" in kwargs.get("ConditionExpression", "") and person.get("status") == "opted_out":
            raise FakeClientError("ConditionalCheckFailedException")
        person["status"] = vals[":opted_out"]
        person["optedOutAt"] = vals[":now"]
        person["updatedAt"] = vals[":now"]
        return {}


class FakeSheltersTable:
    def __init__(self, items=None):
        self.items = dict(items) if items else {}

    def scan(self, **kwargs):
        return {"Items": list(self.items.values())}


class FakeOutboxTable:
    def __init__(self):
        self.items = []

    def put_item(self, **kwargs):
        self.items.append(dict(kwargs["Item"]))
        return {}


class FakeDynamoDBClient:
    """Simulates atomic DynamoDB TransactWriteItems for arrived/left transitions."""

    def __init__(self, people_table: FakePeopleTable, shelters_table: FakeSheltersTable):
        self.people_table = people_table
        self.shelters_table = shelters_table

    def transact_write_items(self, TransactItems):
        person_op = TransactItems[0]["Update"]
        shelter_op = TransactItems[1]["Update"]

        phone = person_op["Key"]["phone"]["S"]
        shelter_id = shelter_op["Key"]["shelterId"]["S"]
        person = self.people_table.items.get(phone)
        shelter = self.shelters_table.items.get(shelter_id)

        reasons = [{"Code": "None"}, {"Code": "None"}]

        # Check arrived vs left transaction conditions atomically before mutating anything
        p_vals = person_op["ExpressionAttributeValues"]
        s_expr = shelter_op["UpdateExpression"]

        if ":sheltered" in p_vals and ":active" in p_vals and "freeBeds - :one" in s_expr:
            # ARRIVED
            if not person or person.get("status") != "active":
                reasons[0] = {"Code": "ConditionalCheckFailed"}
            if not shelter or int(shelter.get("freeBeds", 0)) < 1:
                reasons[1] = {"Code": "ConditionalCheckFailed"}
            if any(r["Code"] != "None" for r in reasons):
                raise FakeClientError("TransactionCanceledException", reasons)

            person["status"] = "sheltered"
            person["shelterId"] = p_vals[":sid"]["S"]
            person["updatedAt"] = p_vals[":now"]["S"]
            shelter["freeBeds"] = Decimal(str(int(shelter["freeBeds"]) - 1))
            shelter["updatedAt"] = shelter_op["ExpressionAttributeValues"][":now"]["S"]
            return {}

        if ":active" in p_vals and ":sheltered" in p_vals and "freeBeds + :one" in s_expr:
            # LEFT
            if (
                not person
                or person.get("status") != "sheltered"
                or person.get("shelterId") != p_vals[":prevSid"]["S"]
            ):
                reasons[0] = {"Code": "ConditionalCheckFailed"}
            if not shelter or int(shelter.get("freeBeds", 0)) >= int(shelter.get("capacity", 0)):
                reasons[1] = {"Code": "ConditionalCheckFailed"}
            if any(r["Code"] != "None" for r in reasons):
                raise FakeClientError("TransactionCanceledException", reasons)

            person["status"] = "active"
            person["shelterId"] = None
            person["updatedAt"] = p_vals[":now"]["S"]
            shelter["freeBeds"] = Decimal(str(int(shelter["freeBeds"]) + 1))
            shelter["updatedAt"] = shelter_op["ExpressionAttributeValues"][":now"]["S"]
            return {}

        raise AssertionError("Unexpected transaction shape")


def _load_modules(people_table, shelters_table, outbox_table, ddb_client):
    tables = {
        "TestPeople": people_table,
        "TestShelters": shelters_table,
        "TestOutbox": outbox_table,
    }
    fake_boto3 = types.SimpleNamespace(
        resource=lambda _: types.SimpleNamespace(Table=lambda name: tables[name]),
        client=lambda _: ddb_client,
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
        spec1 = importlib.util.spec_from_file_location(
            "update_person_app", ROOT / "backend" / "update_person" / "app.py"
        )
        update_mod = importlib.util.module_from_spec(spec1)
        spec1.loader.exec_module(update_mod)

        spec2 = importlib.util.spec_from_file_location(
            "send_alerts_app_step5", ROOT / "backend" / "send_alerts" / "app.py"
        )
        alerts_mod = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(alerts_mod)
        return update_mod, alerts_mod
    finally:
        for k, v in saved.items():
            if v is not None:
                sys.modules[k] = v
            else:
                sys.modules.pop(k, None)


def _patch_event(person_id=PERSON_ID, body=None, passcode=TEST_PASSCODE):
    headers = {}
    if passcode is not None:
        headers["X-Staff-Passcode"] = passcode
    return {
        "pathParameters": {"personId": person_id},
        "headers": headers,
        "body": json.dumps(body) if body is not None else "",
    }


class TestUpdatePersonTransitions(unittest.TestCase):
    def setUp(self):
        os.environ["PEOPLE_TABLE"] = "TestPeople"
        os.environ["SHELTERS_TABLE"] = "TestShelters"
        os.environ["OUTBOX_TABLE"] = "TestOutbox"
        os.environ["STAFF_PASSCODE"] = TEST_PASSCODE

        self.people_table = FakePeopleTable(
            {
                SYNTHETIC_PHONE: {
                    "phone": SYNTHETIC_PHONE,
                    "personId": PERSON_ID,
                    "area": "Old Delhi",
                    "status": "active",
                    "shelterId": None,
                    "consentAt": "2026-12-18T10:00:00+00:00",
                    "createdAt": "2026-12-18T10:00:00+00:00",
                }
            }
        )
        self.shelters_table = FakeSheltersTable(
            {
                "ns-007": {
                    "shelterId": "ns-007",
                    "name": "Lahori Gate",
                    "area": "Old Delhi",
                    "capacity": Decimal("350"),
                    "freeBeds": Decimal("2"),
                },
                "ns-022": {
                    "shelterId": "ns-022",
                    "name": "Mori Gate",
                    "area": "Old Delhi",
                    "capacity": Decimal("250"),
                    "freeBeds": Decimal("0"),
                },
                "ns-full": {
                    "shelterId": "ns-full",
                    "name": "Full Cap Shelter",
                    "area": "Old Delhi",
                    "capacity": Decimal("10"),
                    "freeBeds": Decimal("10"),
                },
            }
        )
        self.outbox_table = FakeOutboxTable()
        self.ddb_client = FakeDynamoDBClient(self.people_table, self.shelters_table)
        self.app, self.alerts_app = _load_modules(
            self.people_table, self.shelters_table, self.outbox_table, self.ddb_client
        )

    def tearDown(self):
        for var in ("PEOPLE_TABLE", "SHELTERS_TABLE", "OUTBOX_TABLE", "STAFF_PASSCODE"):
            os.environ.pop(var, None)

    def test_auth_and_validation_errors(self):
        r401 = self.app.lambda_handler(
            _patch_event(body={"action": "opt_out"}, passcode="wrong"), None
        )
        self.assertEqual(r401["statusCode"], 401)

        r400 = self.app.lambda_handler(_patch_event(body={"action": "invalid"}), None)
        self.assertEqual(r400["statusCode"], 400)

        r404 = self.app.lambda_handler(
            _patch_event(person_id="does-not-exist", body={"action": "opt_out"}), None
        )
        self.assertEqual(r404["statusCode"], 404)

    def test_arrived_decrements_beds_and_left_increments_beds_without_exposing_phone(self):
        # 1. Arrived at ns-007 (freeBeds: 2 -> 1)
        r_arrived = self.app.lambda_handler(
            _patch_event(body={"action": "arrived", "shelterId": "ns-007"}), None
        )
        self.assertEqual(r_arrived["statusCode"], 200)
        self.assertNotIn(SYNTHETIC_PHONE, r_arrived["body"])
        self.assertNotIn(SYNTHETIC_PHONE[-10:], r_arrived["body"])
        person = json.loads(r_arrived["body"])["person"]
        self.assertEqual(person["status"], "sheltered")
        self.assertEqual(person["shelterId"], "ns-007")
        self.assertEqual(self.shelters_table.items["ns-007"]["freeBeds"], Decimal("1"))

        # Cannot arrive again while already sheltered
        r_dup = self.app.lambda_handler(
            _patch_event(body={"action": "arrived", "shelterId": "ns-007"}), None
        )
        self.assertEqual(r_dup["statusCode"], 409)
        self.assertEqual(self.shelters_table.items["ns-007"]["freeBeds"], Decimal("1"))

        # 2. Left ns-007 (freeBeds: 1 -> 2, status -> active, shelterId -> None)
        r_left = self.app.lambda_handler(_patch_event(body={"action": "left"}), None)
        self.assertEqual(r_left["statusCode"], 200)
        person = json.loads(r_left["body"])["person"]
        self.assertEqual(person["status"], "active")
        self.assertIsNone(person["shelterId"])
        self.assertEqual(self.shelters_table.items["ns-007"]["freeBeds"], Decimal("2"))

        # Cannot leave again while active
        r_left_again = self.app.lambda_handler(_patch_event(body={"action": "left"}), None)
        self.assertEqual(r_left_again["statusCode"], 409)
        self.assertEqual(self.shelters_table.items["ns-007"]["freeBeds"], Decimal("2"))

    def test_arrived_rejects_when_shelter_has_zero_beds(self):
        resp = self.app.lambda_handler(
            _patch_event(body={"action": "arrived", "shelterId": "ns-022"}), None
        )
        self.assertEqual(resp["statusCode"], 409)
        self.assertEqual(self.people_table.items[SYNTHETIC_PHONE]["status"], "active")
        self.assertEqual(self.shelters_table.items["ns-022"]["freeBeds"], Decimal("0"))

    def test_left_rejects_if_shelter_already_at_capacity(self):
        self.people_table.items[SYNTHETIC_PHONE]["status"] = "sheltered"
        self.people_table.items[SYNTHETIC_PHONE]["shelterId"] = "ns-full"

        resp = self.app.lambda_handler(_patch_event(body={"action": "left"}), None)
        self.assertEqual(resp["statusCode"], 409)
        self.assertEqual(self.shelters_table.items["ns-full"]["freeBeds"], Decimal("10"))
        self.assertEqual(self.people_table.items[SYNTHETIC_PHONE]["status"], "sheltered")

    def test_opt_out_is_permanent_and_blocks_all_future_actions(self):
        r_opt = self.app.lambda_handler(_patch_event(body={"action": "opt_out"}), None)
        self.assertEqual(r_opt["statusCode"], 200)
        self.assertEqual(json.loads(r_opt["body"])["person"]["status"], "opted_out")

        for action_body in (
            {"action": "arrived", "shelterId": "ns-007"},
            {"action": "left"},
            {"action": "opt_out"},
        ):
            with self.subTest(action_body=action_body):
                resp = self.app.lambda_handler(_patch_event(body=action_body), None)
                self.assertEqual(resp["statusCode"], 409)

    def test_alerts_stop_when_sheltered_resume_when_left_and_stop_permanently_on_opt_out(self):
        eb_event = {"source": "aws.events"}

        # Active -> receives alert
        res1 = self.alerts_app.lambda_handler(eb_event, None)
        self.assertEqual(res1["created"], 1)

        # Arrived (sheltered) -> receives NO new alert
        self.assertEqual(
            self.app.lambda_handler(
                _patch_event(body={"action": "arrived", "shelterId": "ns-007"}), None
            )["statusCode"],
            200,
        )
        res2 = self.alerts_app.lambda_handler(eb_event, None)
        self.assertEqual(res2["created"], 0)

        # Left (active again) -> alerts RESUME
        self.assertEqual(
            self.app.lambda_handler(_patch_event(body={"action": "left"}), None)["statusCode"],
            200,
        )
        res3 = self.alerts_app.lambda_handler(eb_event, None)
        self.assertEqual(res3["created"], 1)

        # Opted out -> receives NO new alert permanently
        self.assertEqual(
            self.app.lambda_handler(_patch_event(body={"action": "opt_out"}), None)["statusCode"],
            200,
        )
        res4 = self.alerts_app.lambda_handler(eb_event, None)
        self.assertEqual(res4["created"], 0)


if __name__ == "__main__":
    unittest.main()
