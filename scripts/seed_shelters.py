#!/usr/bin/env python3
"""Seed the Aasra DynamoDB Shelters table from seed/shelters.json.

Shelter names, NS codes, areas, capacities, and coordinates come from public
DUSIB listings. freeBeds values in the seed file are SIMULATED for prototype
testing only and do not represent live DUSIB occupancy.
"""

import argparse
import json
import subprocess
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

try:
    import boto3
except ImportError:
    boto3 = None

DEFAULT_SEED_FILE = Path(__file__).resolve().parent.parent / "seed" / "shelters.json"


def to_dynamodb_item(shelter: dict, now_iso: str) -> dict:
    """Convert a shelter JSON record into a DynamoDB-compatible item."""
    item = {
        "shelterId": shelter["shelterId"],
        "nsCode": shelter["nsCode"],
        "name": shelter["name"],
        "area": shelter["area"],
        "address": shelter["address"],
        "capacity": int(shelter["capacity"]),
        # freeBeds is SIMULATED for demo/prototype testing (not live data).
        "freeBeds": int(shelter["freeBeds"]),
        "updatedAt": now_iso,
    }
    if shelter.get("nameHi"):
        item["nameHi"] = shelter["nameHi"]
    if shelter.get("areaHi"):
        item["areaHi"] = shelter["areaHi"]
    if shelter.get("lat") is not None:
        item["lat"] = Decimal(str(shelter["lat"]))
    if shelter.get("lng") is not None:
        item["lng"] = Decimal(str(shelter["lng"]))
    return item


def _to_ddb_attribute_map(item: dict) -> dict:
    """Convert a plain Python/Decimal dict to DynamoDB JSON attribute format for AWS CLI."""
    attrs = {}
    for k, v in item.items():
        if isinstance(v, (int, Decimal)):
            attrs[k] = {"N": str(v)}
        else:
            attrs[k] = {"S": str(v)}
    return attrs


def _put_via_aws_cli(table_name: str, item: dict, region: str, profile: str) -> None:
    payload = json.dumps(_to_ddb_attribute_map(item))
    subprocess.run(
        [
            "aws",
            "dynamodb",
            "put-item",
            "--table-name",
            table_name,
            "--item",
            payload,
            "--region",
            region,
            "--profile",
            profile,
        ],
        check=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed DynamoDB Shelters table.")
    parser.add_argument("--table", required=True, help="DynamoDB Shelters table name")
    parser.add_argument("--region", default="ap-southeast-2", help="AWS region")
    parser.add_argument("--profile", default="aasra", help="AWS CLI profile")
    parser.add_argument("--file", default=str(DEFAULT_SEED_FILE), help="Path to seed JSON")
    args = parser.parse_args()

    with open(args.file, "r", encoding="utf-8") as f:
        data = json.load(f)

    shelters = data["shelters"]
    now_iso = datetime.now(timezone.utc).isoformat()

    table = None
    if boto3 is not None:
        session = boto3.Session(profile_name=args.profile, region_name=args.region)
        table = session.resource("dynamodb").Table(args.table)

    for shelter in shelters:
        item = to_dynamodb_item(shelter, now_iso)
        if table is not None:
            table.put_item(Item=item)
        else:
            _put_via_aws_cli(args.table, item, args.region, args.profile)
        print(f"Seeded {item['shelterId']} ({item['name']}) — simulated freeBeds={item['freeBeds']}")

    print(f"Done. Seeded {len(shelters)} shelters into {args.table} ({args.region}).")


if __name__ == "__main__":
    main()
