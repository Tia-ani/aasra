import importlib.util
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def _load_demo_reset():
    spec = importlib.util.spec_from_file_location("demo_reset", ROOT / "scripts" / "demo_reset.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestDemoReset(unittest.TestCase):
    def setUp(self):
        self.mod = _load_demo_reset()
        self.sample_resources = {
            "SheltersTableName": "aasra-SheltersTable-TEST",
            "PeopleTableName": "aasra-PeopleTable-TEST",
            "OutboxTableName": "aasra-OutboxTable-TEST",
            "ReportsTableName": "aasra-ReportsTable-TEST",
            "PhotosBucketName": "aasra-photosbucket-test",
        }

    def test_confirm_reset_requires_exact_word_RESET(self):
        self.assertFalse(
            self.mod.confirm_reset(self.sample_resources, "aasra", "ap-southeast-2", input_fn=lambda _: "no")
        )
        self.assertFalse(
            self.mod.confirm_reset(self.sample_resources, "aasra", "ap-southeast-2", input_fn=lambda _: "reset")
        )
        self.assertTrue(
            self.mod.confirm_reset(self.sample_resources, "aasra", "ap-southeast-2", input_fn=lambda _: "RESET")
        )

    def test_get_stack_resources_rejects_missing_outputs(self):
        with mock.patch.object(
            self.mod, "_aws_json", return_value=[{"OutputKey": "SheltersTableName", "OutputValue": "t1"}]
        ):
            with self.assertRaises(RuntimeError):
                self.mod.get_stack_resources("aasra", "ap-southeast-2", "aasra")

    def test_clear_table_deletes_only_scanned_keys(self):
        fake_scan = {
            "Items": [
                {"reportId": {"S": "r-1"}},
                {"reportId": {"S": "r-2"}},
            ]
        }
        with mock.patch.object(self.mod, "_aws_json", return_value=fake_scan), mock.patch.object(
            self.mod, "_aws_run"
        ) as run_mock:
            count = self.mod.clear_table("aasra-ReportsTable-TEST", "reportId", "ap-southeast-2", "aasra")

        self.assertEqual(count, 2)
        self.assertEqual(run_mock.call_count, 2)
        first_args = run_mock.call_args_list[0].args[0]
        self.assertIn("aasra-ReportsTable-TEST", first_args)
        self.assertIn("delete-item", first_args)

    def test_reset_shelters_creates_or_updates_all_seed_shelters_via_put_item(self):
        seed_file = ROOT / "seed" / "shelters.json"
        with mock.patch.object(self.mod, "_aws_run") as run_mock:
            count = self.mod.reset_shelters("aasra-SheltersTable-TEST", seed_file, "ap-southeast-2", "aasra")

        self.assertEqual(count, 13)
        self.assertEqual(run_mock.call_count, 13)
        for call in run_mock.call_args_list:
            args = call.args[0]
            self.assertIn("put-item", args)
            self.assertIn("aasra-SheltersTable-TEST", args)


if __name__ == "__main__":
    unittest.main()
