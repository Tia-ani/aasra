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
    def __init__(self, code: str, cancellation_reasons=None):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}
        if cancellation_reasons is not None:
            self.response["CancellationReasons"] = cancellation_reasons


class FakeConfig:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


class FakeReportsTable:
    def __init__(self, items=None):
        self.items = dict(items) if items else {}

    def put_item(self, Item):
        self.items[Item["reportId"]] = dict(Item)
        return {}

    def get_item(self, Key):
        item = self.items.get(Key["reportId"])
        return {"Item": dict(item)} if item else {}

    def scan(self, **kwargs):
        return {"Items": [dict(i) for i in self.items.values()]}

    def update_item(self, **kwargs):
        rid = kwargs["Key"]["reportId"]
        item = self.items.get(rid)
        if not item:
            raise FakeClientError("ConditionalCheckFailedException")
        cond = kwargs.get("ConditionExpression", "")
        vals = kwargs["ExpressionAttributeValues"]

        if "#st = :new" in cond:
            if item.get("status") != "new":
                raise FakeClientError("ConditionalCheckFailedException")
            item["status"] = vals[":verified"]
            item["updatedAt"] = vals[":now"]
        elif "#st <> :closed" in cond:
            if item.get("status") == "closed":
                raise FakeClientError("ConditionalCheckFailedException")
            item["status"] = vals[":closed"]
            item["photoKey"] = vals[":nullVal"]
            item["closedAt"] = vals[":now"]
            item["updatedAt"] = vals[":now"]
        else:
            raise AssertionError("Unexpected condition expression")

        return {"Attributes": dict(item)}


class FakeSheltersTable:
    def __init__(self, items=None):
        self.items = dict(items) if items else {}


class FakeDynamoDBClient:
    def __init__(self, reports_table: FakeReportsTable, shelters_table: FakeSheltersTable):
        self.reports_table = reports_table
        self.shelters_table = shelters_table

    def transact_write_items(self, TransactItems):
        r_op = TransactItems[0]["Update"]
        s_op = TransactItems[1]["Update"]

        rid = r_op["Key"]["reportId"]["S"]
        sid = s_op["Key"]["shelterId"]["S"]
        report = self.reports_table.items.get(rid)
        shelter = self.shelters_table.items.get(sid)

        reasons = [{"Code": "None"}, {"Code": "None"}]
        if not report or report.get("status") != "verified":
            reasons[0] = {"Code": "ConditionalCheckFailed"}
        if not shelter or int(shelter.get("freeBeds", 0)) < 1:
            reasons[1] = {"Code": "ConditionalCheckFailed"}
        if any(r["Code"] != "None" for r in reasons):
            raise FakeClientError("TransactionCanceledException", reasons)

        report["status"] = "assigned"
        report["shelterId"] = sid
        report["updatedAt"] = r_op["ExpressionAttributeValues"][":now"]["S"]
        shelter["freeBeds"] = Decimal(str(int(shelter["freeBeds"]) - 1))
        shelter["updatedAt"] = s_op["ExpressionAttributeValues"][":now"]["S"]
        return {}


class FakeS3Client:
    def __init__(self):
        self.presigned_posts = []
        self.presigned_urls = []
        self.deleted_keys = []

    def generate_presigned_post(self, **kwargs):
        self.presigned_posts.append(kwargs)
        return {
            "url": f"https://{kwargs['Bucket']}.s3.ap-southeast-2.amazonaws.com/",
            "fields": {"key": kwargs["Key"], "Content-Type": kwargs["Fields"]["Content-Type"]},
        }

    def generate_presigned_url(self, ClientMethod, Params, ExpiresIn):
        self.presigned_urls.append((ClientMethod, Params, ExpiresIn))
        return f"https://{Params['Bucket']}.s3.ap-southeast-2.amazonaws.com/{Params['Key']}?sig=fake"

    def delete_object(self, Bucket, Key):
        self.deleted_keys.append((Bucket, Key))
        return {}


def _load_report_modules(reports_table, shelters_table, ddb_client, s3_client):
    tables = {"TestReports": reports_table, "TestShelters": shelters_table}

    def make_client(service, **kwargs):
        if service == "s3":
            return s3_client
        if service == "dynamodb":
            return ddb_client
        raise KeyError(service)

    fake_boto3 = types.SimpleNamespace(
        resource=lambda _: types.SimpleNamespace(Table=lambda name: tables[name]),
        client=make_client,
    )
    fake_botocore = types.ModuleType("botocore")
    fake_botocore_exc = types.ModuleType("botocore.exceptions")
    fake_botocore_exc.ClientError = FakeClientError
    fake_botocore_cfg = types.ModuleType("botocore.config")
    fake_botocore_cfg.Config = FakeConfig
    fake_botocore.exceptions = fake_botocore_exc
    fake_botocore.config = fake_botocore_cfg

    keys = ("boto3", "botocore", "botocore.exceptions", "botocore.config")
    saved = {k: sys.modules.get(k) for k in keys}
    sys.modules["boto3"] = fake_boto3
    sys.modules["botocore"] = fake_botocore
    sys.modules["botocore.exceptions"] = fake_botocore_exc
    sys.modules["botocore.config"] = fake_botocore_cfg

    try:
        mods = {}
        for name, rel in (
            ("create", "backend/create_report/app.py"),
            ("list", "backend/list_reports/app.py"),
            ("update", "backend/update_report/app.py"),
        ):
            spec = importlib.util.spec_from_file_location(f"report_{name}_app", ROOT / rel)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mods[name] = mod
        return mods["create"], mods["list"], mods["update"]
    finally:
        for k, v in saved.items():
            if v is not None:
                sys.modules[k] = v
            else:
                sys.modules.pop(k, None)


class TestReportsFlow(unittest.TestCase):
    def setUp(self):
        os.environ["REPORTS_TABLE"] = "TestReports"
        os.environ["SHELTERS_TABLE"] = "TestShelters"
        os.environ["PHOTOS_BUCKET"] = "test-photos-bucket"
        os.environ["STAFF_PASSCODE"] = TEST_PASSCODE

        self.reports_table = FakeReportsTable()
        self.shelters_table = FakeSheltersTable(
            {
                "ns-007": {"shelterId": "ns-007", "freeBeds": Decimal("3"), "capacity": Decimal("350")},
                "ns-empty": {"shelterId": "ns-empty", "freeBeds": Decimal("0"), "capacity": Decimal("90")},
            }
        )
        self.ddb_client = FakeDynamoDBClient(self.reports_table, self.shelters_table)
        self.s3_client = FakeS3Client()
        self.create_app, self.list_app, self.update_app = _load_report_modules(
            self.reports_table, self.shelters_table, self.ddb_client, self.s3_client
        )

    def tearDown(self):
        for var in ("REPORTS_TABLE", "SHELTERS_TABLE", "PHOTOS_BUCKET", "STAFF_PASSCODE"):
            os.environ.pop(var, None)

    def test_create_report_validates_delhi_bounds_note_and_content_type(self):
        bad_cases = [
            {"lat": 19.076, "lng": 72.877, "contentType": "image/jpeg"},  # Mumbai
            {"lat": "28.65", "lng": 77.22, "contentType": "image/jpeg"},  # string coord
            {"lat": 28.65, "lng": 77.22, "contentType": "image/gif"},  # bad mime
            {"lat": 28.65, "lng": 77.22, "contentType": "image/jpeg", "note": "x" * 201},
        ]
        for payload in bad_cases:
            with self.subTest(payload=payload):
                resp = self.create_app.lambda_handler({"body": json.dumps(payload)}, None)
                self.assertEqual(resp["statusCode"], 400)
        self.assertEqual(self.reports_table.items, {})

    def test_create_report_succeeds_with_presigned_post_and_no_reporter_identity(self):
        resp = self.create_app.lambda_handler(
            {
                "body": json.dumps(
                    {
                        "lat": 28.65771,
                        "lng": 77.2181,
                        "note": "Near Lahori Gate",
                        "contentType": "image/jpeg",
                    }
                )
            },
            None,
        )
        self.assertEqual(resp["statusCode"], 201)
        body = json.loads(resp["body"])
        rid = body["reportId"]
        self.assertEqual(body["status"], "new")
        self.assertIn("upload", body)

        # Verify pre-signed POST enforces 3 MB max and 5-minute expiry
        call = self.s3_client.presigned_posts[0]
        self.assertEqual(call["ExpiresIn"], 300)
        self.assertIn(["content-length-range", 1, 3 * 1024 * 1024], call["Conditions"])
        self.assertTrue(call["Key"].endswith(".jpg"))

        stored = self.reports_table.items[rid]
        self.assertEqual(stored["status"], "new")
        self.assertEqual(stored["note"], "Near Lahori Gate")
        self.assertNotIn("ip", stored)
        self.assertNotIn("phone", stored)

    def test_list_reports_requires_passcode_and_returns_newest_first_with_signed_links(self):
        r401 = self.list_app.lambda_handler({"headers": {"X-Staff-Passcode": "wrong"}}, None)
        self.assertEqual(r401["statusCode"], 401)

        self.reports_table.items["old"] = {
            "reportId": "old",
            "lat": Decimal("28.65"),
            "lng": Decimal("77.21"),
            "photoKey": None,
            "note": "Old closed",
            "status": "closed",
            "shelterId": "ns-007",
            "createdAt": "2026-12-18T10:00:00+00:00",
        }
        self.reports_table.items["new"] = {
            "reportId": "new",
            "lat": Decimal("28.66"),
            "lng": Decimal("77.22"),
            "photoKey": "abc.jpg",
            "note": "New report",
            "status": "new",
            "shelterId": None,
            "createdAt": "2026-12-19T10:00:00+00:00",
        }

        resp = self.list_app.lambda_handler({"headers": {"X-Staff-Passcode": TEST_PASSCODE}}, None)
        self.assertEqual(resp["statusCode"], 200)
        reports = json.loads(resp["body"])["reports"]
        self.assertEqual([r["reportId"] for r in reports], ["new", "old"])
        self.assertIn("google.com/maps", reports[0]["mapsUrl"])
        self.assertIsNotNone(reports[0]["photoUrl"])
        self.assertIsNone(reports[1]["photoUrl"])

    def test_rescue_transitions_verify_assign_atomic_bed_decrement_and_close_deletes_photo(self):
        # Create report
        c_resp = self.create_app.lambda_handler(
            {"body": json.dumps({"lat": 28.6577, "lng": 77.2181, "contentType": "image/png"})},
            None,
        )
        rid = json.loads(c_resp["body"])["reportId"]
        photo_key = self.reports_table.items[rid]["photoKey"]
        headers = {"X-Staff-Passcode": TEST_PASSCODE}

        # Cannot assign before verifying
        r_premature = self.update_app.lambda_handler(
            {"pathParameters": {"id": rid}, "headers": headers, "body": json.dumps({"action": "assign", "shelterId": "ns-007"})},
            None,
        )
        self.assertEqual(r_premature["statusCode"], 409)
        self.assertEqual(self.shelters_table.items["ns-007"]["freeBeds"], Decimal("3"))

        # Verify: new -> verified
        r_verify = self.update_app.lambda_handler(
            {"pathParameters": {"id": rid}, "headers": headers, "body": json.dumps({"action": "verify"})},
            None,
        )
        self.assertEqual(r_verify["statusCode"], 200)
        self.assertEqual(json.loads(r_verify["body"])["report"]["status"], "verified")

        # Cannot assign shelter with 0 free beds
        r_zero = self.update_app.lambda_handler(
            {"pathParameters": {"id": rid}, "headers": headers, "body": json.dumps({"action": "assign", "shelterId": "ns-empty"})},
            None,
        )
        self.assertEqual(r_zero["statusCode"], 409)
        self.assertEqual(self.reports_table.items[rid]["status"], "verified")
        self.assertEqual(self.shelters_table.items["ns-empty"]["freeBeds"], Decimal("0"))

        # Assign valid shelter: verified -> assigned, freeBeds 3 -> 2
        r_assign = self.update_app.lambda_handler(
            {"pathParameters": {"id": rid}, "headers": headers, "body": json.dumps({"action": "assign", "shelterId": "ns-007"})},
            None,
        )
        self.assertEqual(r_assign["statusCode"], 200)
        self.assertEqual(self.reports_table.items[rid]["status"], "assigned")
        self.assertEqual(self.reports_table.items[rid]["shelterId"], "ns-007")
        self.assertEqual(self.shelters_table.items["ns-007"]["freeBeds"], Decimal("2"))

        # Close: assigned -> closed, deletes photo from S3
        r_close = self.update_app.lambda_handler(
            {"pathParameters": {"id": rid}, "headers": headers, "body": json.dumps({"action": "close"})},
            None,
        )
        self.assertEqual(r_close["statusCode"], 200)
        close_body = json.loads(r_close["body"])
        self.assertEqual(close_body["report"]["status"], "closed")
        self.assertTrue(close_body["photoDeleted"])
        self.assertEqual(self.s3_client.deleted_keys, [("test-photos-bucket", photo_key)])
        self.assertIsNone(self.reports_table.items[rid]["photoKey"])

        # Cannot close again
        r_close2 = self.update_app.lambda_handler(
            {"pathParameters": {"id": rid}, "headers": headers, "body": json.dumps({"action": "close"})},
            None,
        )
        self.assertEqual(r_close2["statusCode"], 409)


if __name__ == "__main__":
    unittest.main()
