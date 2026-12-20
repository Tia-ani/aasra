#!/usr/bin/env python3
"""Reset the Aasra demo stack to a clean state for recording or testing.

Reads table and bucket names strictly from the specified CloudFormation stack's
outputs so it NEVER touches anything outside this stack. Asks for explicit
confirmation before making any changes.

Actions performed after confirmation:
1. Resets SheltersTable items to fixed simulated demo counts from seed/shelters.json.
2. Deletes all items in PeopleTable, OutboxTable, and ReportsTable.
3. Deletes all objects in PhotosBucket.
"""

import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_SEED_FILE = Path(__file__).resolve().parent.parent / "seed" / "shelters.json"

REQUIRED_OUTPUTS = (
    "SheltersTableName",
    "PeopleTableName",
    "OutboxTableName",
    "ReportsTableName",
    "PhotosBucketName",
)


def _aws_json(args: list[str], region: str, profile: str) -> dict | list:
    cmd = ["aws", *args, "--region", region, "--profile", profile, "--output", "json"]
    raw = subprocess.check_output(cmd, text=True)
    return json.loads(raw) if raw.strip() else {}


def _aws_run(args: list[str], region: str, profile: str) -> None:
    cmd = ["aws", *args, "--region", region, "--profile", profile]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)


def get_stack_resources(stack_name: str, region: str, profile: str) -> dict[str, str]:
    data = _aws_json(
        [
            "cloudformation",
            "describe-stacks",
            "--stack-name",
            stack_name,
            "--query",
            "Stacks[0].Outputs",
        ],
        region,
        profile,
    )
    outputs = {o["OutputKey"]: o["OutputValue"] for o in (data or [])}
    missing = [k for k in REQUIRED_OUTPUTS if not outputs.get(k)]
    if missing:
        raise RuntimeError(f"Missing required stack outputs on '{stack_name}': {', '.join(missing)}")
    return {k: outputs[k] for k in REQUIRED_OUTPUTS}


def _to_ddb_shelter_item(shelter: dict, now_iso: str) -> dict:
    item = {
        "shelterId": {"S": str(shelter["shelterId"])},
        "nsCode": {"S": str(shelter["nsCode"])},
        "name": {"S": str(shelter["name"])},
        "area": {"S": str(shelter["area"])},
        "address": {"S": str(shelter["address"])},
        "capacity": {"N": str(int(shelter["capacity"]))},
        # Simulated demo free-bed count
        "freeBeds": {"N": str(int(shelter["freeBeds"]))},
        "updatedAt": {"S": now_iso},
    }
    if shelter.get("nameHi"):
        item["nameHi"] = {"S": str(shelter["nameHi"])}
    if shelter.get("areaHi"):
        item["areaHi"] = {"S": str(shelter["areaHi"])}
    if shelter.get("lat") is not None:
        item["lat"] = {"N": str(shelter["lat"])}
    if shelter.get("lng") is not None:
        item["lng"] = {"N": str(shelter["lng"])}
    return item


def reset_shelters(table_name: str, seed_file: Path, region: str, profile: str) -> int:
    data = json.loads(seed_file.read_text(encoding="utf-8"))
    shelters = data["shelters"]
    now_iso = datetime.now(timezone.utc).isoformat()
    for shelter in shelters:
        item = _to_ddb_shelter_item(shelter, now_iso)
        _aws_run(
            ["dynamodb", "put-item", "--table-name", table_name, "--item", json.dumps(item)],
            region,
            profile,
        )
    return len(shelters)


def clear_table(table_name: str, key_name: str, region: str, profile: str) -> int:
    deleted = 0
    last_key = None
    while True:
        scan_args = [
            "dynamodb",
            "scan",
            "--table-name",
            table_name,
            "--projection-expression",
            "#pk",
            "--expression-attribute-names",
            json.dumps({"#pk": key_name}),
        ]
        if last_key:
            scan_args.extend(["--exclusive-start-key", json.dumps(last_key)])
        res = _aws_json(scan_args, region, profile)
        for item in res.get("Items", []):
            key_obj = {key_name: item[key_name]}
            _aws_run(
                [
                    "dynamodb",
                    "delete-item",
                    "--table-name",
                    table_name,
                    "--key",
                    json.dumps(key_obj),
                ],
                region,
                profile,
            )
            deleted += 1
        last_key = res.get("LastEvaluatedKey")
        if not last_key:
            break
    return deleted


def clear_photos_bucket(bucket_name: str, region: str, profile: str) -> None:
    _aws_run(["s3", "rm", f"s3://{bucket_name}", "--recursive"], region, profile)


def confirm_reset(resources: dict[str, str], stack_name: str, region: str, input_fn=input) -> bool:
    print(f"\nAbout to reset stack '{stack_name}' in {region}:")
    print(f"  - Reset shelters (simulated demo counts): {resources['SheltersTableName']}")
    print(f"  - Delete ALL items in People table:       {resources['PeopleTableName']}")
    print(f"  - Delete ALL items in Outbox table:       {resources['OutboxTableName']}")
    print(f"  - Delete ALL items in Reports table:      {resources['ReportsTableName']}")
    print(f"  - Delete ALL photos in S3 bucket:         {resources['PhotosBucketName']}\n")
    answer = input_fn("Type RESET to continue (anything else cancels): ").strip()
    return answer == "RESET"


def main() -> None:
    parser = argparse.ArgumentParser(description="Reset Aasra demo tables and photos bucket.")
    parser.add_argument("--stack-name", default="aasra", help="CloudFormation stack name")
    parser.add_argument("--region", default="ap-southeast-2", help="AWS region")
    parser.add_argument("--profile", default="aasra", help="AWS CLI profile")
    parser.add_argument("--seed-file", default=str(DEFAULT_SEED_FILE), help="Path to seed/shelters.json")
    args = parser.parse_args()

    resources = get_stack_resources(args.stack_name, args.region, args.profile)
    if not confirm_reset(resources, args.stack_name, args.region):
        print("Cancelled. No changes were made.")
        return

    shelters_count = reset_shelters(
        resources["SheltersTableName"], Path(args.seed_file), args.region, args.profile
    )
    people_deleted = clear_table(resources["PeopleTableName"], "phone", args.region, args.profile)
    outbox_deleted = clear_table(resources["OutboxTableName"], "messageId", args.region, args.profile)
    reports_deleted = clear_table(resources["ReportsTableName"], "reportId", args.region, args.profile)
    clear_photos_bucket(resources["PhotosBucketName"], args.region, args.profile)

    print("Demo reset complete:")
    print(f"  - Shelters reset:  {shelters_count}")
    print(f"  - People deleted:  {people_deleted}")
    print(f"  - Outbox deleted:  {outbox_deleted}")
    print(f"  - Reports deleted: {reports_deleted}")
    print(f"  - Photos cleared:  s3://{resources['PhotosBucketName']}")


if __name__ == "__main__":
    main()
