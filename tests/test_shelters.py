import importlib.util
import json
import os
import sys
import types
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestStep1Shelters(unittest.TestCase):
    def test_seed_json_has_thirteen_valid_shelters(self):
        seed_path = ROOT / "seed" / "shelters.json"
        data = json.loads(seed_path.read_text(encoding="utf-8"))
        shelters = data["shelters"]
        self.assertEqual(len(shelters), 13)
        seen_ids = set()
        seen_codes = set()
        for s in shelters:
            for field in ("shelterId", "nsCode", "name", "nameHi", "area", "areaHi", "address", "capacity", "freeBeds"):
                self.assertIn(field, s)
            self.assertTrue(s["nameHi"].strip())
            self.assertTrue(s["areaHi"].strip())
            self.assertNotIn(s["shelterId"], seen_ids)
            self.assertNotIn(s["nsCode"], seen_codes)
            seen_ids.add(s["shelterId"])
            seen_codes.add(s["nsCode"])
            self.assertTrue(s["address"].endswith(", Delhi"))
            self.assertGreater(s["capacity"], 0)
            self.assertGreaterEqual(s["freeBeds"], 0)
            self.assertLessEqual(s["freeBeds"], s["capacity"])
            if s.get("lat") is not None or s.get("lng") is not None:
                self.assertTrue(28.4 <= s["lat"] <= 28.9)
                self.assertTrue(76.8 <= s["lng"] <= 77.4)

    def test_seed_converter_handles_decimals_and_null_coords(self):
        fake_boto3 = types.SimpleNamespace(Session=None)
        old_boto3 = sys.modules.get("boto3")
        sys.modules["boto3"] = fake_boto3
        try:
            seed_mod = _load_module("seed_shelters", ROOT / "scripts" / "seed_shelters.py")
        finally:
            if old_boto3 is not None:
                sys.modules["boto3"] = old_boto3
            else:
                sys.modules.pop("boto3", None)

        item_with_coords = seed_mod.to_dynamodb_item(
            {
                "shelterId": "ns-007",
                "nsCode": "007",
                "name": "Lahori Gate",
                "area": "Old Delhi",
                "address": "Lahori Gate, Delhi",
                "lat": 28.65771,
                "lng": 77.2181,
                "capacity": 350,
                "freeBeds": 8,
            },
            "2026-12-18T00:00:00+00:00",
        )
        self.assertEqual(item_with_coords["lat"], Decimal("28.65771"))
        self.assertEqual(item_with_coords["lng"], Decimal("77.2181"))

        item_null_coords = seed_mod.to_dynamodb_item(
            {
                "shelterId": "ns-022",
                "nsCode": "022",
                "name": "Phool Mandi Building, Mori Gate",
                "area": "Old Delhi",
                "address": "Phool Mandi Building, Mori Gate, Delhi",
                "lat": None,
                "lng": None,
                "capacity": 250,
                "freeBeds": 5,
            },
            "2026-12-18T00:00:00+00:00",
        )
        self.assertNotIn("lat", item_null_coords)
        self.assertNotIn("lng", item_null_coords)

    def test_get_shelters_lambda_returns_sorted_json(self):
        sample_items = [
            {
                "shelterId": "ns-013",
                "nsCode": "013",
                "name": "Prop. NO. 10615, Jhandewalan Road",
                "area": "Karol Bagh",
                "address": "Prop. NO. 10615, Jhandewalan Road, Delhi",
                "lat": Decimal("28.65129706"),
                "lng": Decimal("77.21088028"),
                "capacity": Decimal("90"),
                "freeBeds": Decimal("3"),
            },
            {
                "shelterId": "ns-025",
                "nsCode": "025",
                "name": "At Property No.1546-51/VIII (Gali Borian), Ajmere Gate",
                "area": "Old Delhi",
                "address": "At Property No.1546-51/VIII (Gali Borian), Ajmere Gate, Delhi",
                "lat": Decimal("28.64153"),
                "lng": Decimal("77.23611"),
                "capacity": Decimal("120"),
                "freeBeds": Decimal("20"),
            },
        ]

        class FakeTable:
            def scan(self, **kwargs):
                return {"Items": sample_items}

        class FakeResource:
            def Table(self, name):
                return FakeTable()

        old_boto3 = sys.modules.get("boto3")
        sys.modules["boto3"] = types.SimpleNamespace(resource=lambda _: FakeResource())
        os.environ["SHELTERS_TABLE"] = "TestShelters"
        try:
            app_mod = _load_module("shelters_app", ROOT / "backend" / "shelters" / "app.py")
            resp = app_mod.lambda_handler({}, None)
        finally:
            os.environ.pop("SHELTERS_TABLE", None)
            if old_boto3 is not None:
                sys.modules["boto3"] = old_boto3
            else:
                sys.modules.pop("boto3", None)

        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual([s["shelterId"] for s in body["shelters"]], ["ns-025", "ns-013"])
        self.assertEqual(body["shelters"][0]["freeBeds"], 20)
        self.assertIsInstance(body["shelters"][0]["lat"], float)
        self.assertIn("simulated", body["simulatedNotice"].lower())


if __name__ == "__main__":
    unittest.main()
