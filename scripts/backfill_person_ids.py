#!/usr/bin/env python3
"""Backfill opaque personId (UUID) on existing People items that don't have one.

Idempotent: uses attribute_not_exists(personId) so existing IDs are never
overwritten. Never prints phone numbers.
"""

import argparse
import json
import subprocess
import uuid

try:
    import boto3
    from botocore.exceptions import ClientError
except ImportError:
    boto3 = None
    ClientError = Exception


def _backfill_with_boto3(table_name: str, region: str, profile: str) -> int:
    session = boto3.Session(profile_name=profile, region_name=region)
    table = session.resource("dynamodb").Table(table_name)

    items = []
    scan_kwargs = {"ProjectionExpression": "phone, personId"}
    while True:
        res = table.scan(**scan_kwargs)
        items.extend(res.get("Items", []))
        last_key = res.get("LastEvaluatedKey")
        if not last_key:
            break
        scan_kwargs["ExclusiveStartKey"] = last_key

    updated = 0
    for item in items:
        if item.get("personId"):
            continue
        new_id = str(uuid.uuid4())
        try:
            table.update_item(
                Key={"phone": item["phone"]},
                UpdateExpression="SET personId = :pid",
                ConditionExpression="attribute_exists(phone) AND attribute_not_exists(personId)",
                ExpressionAttributeValues={":pid": new_id},
            )
            updated += 1
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
    return updated


def _backfill_with_aws_cli(table_name: str, region: str, profile: str) -> int:
    scan_cmd = [
        "aws",
        "dynamodb",
        "scan",
        "--table-name",
        table_name,
        "--projection-expression",
        "phone, personId",
        "--region",
        region,
        "--profile",
        profile,
        "--output",
        "json",
    ]
    raw = subprocess.check_output(scan_cmd, text=True)
    items = json.loads(raw).get("Items", [])

    updated = 0
    for item in items:
        if "personId" in item and item["personId"].get("S"):
            continue
        phone = item["phone"]["S"]
        new_id = str(uuid.uuid4())
        subprocess.run(
            [
                "aws",
                "dynamodb",
                "update-item",
                "--table-name",
                table_name,
                "--key",
                json.dumps({"phone": {"S": phone}}),
                "--update-expression",
                "SET personId = :pid",
                "--condition-expression",
                "attribute_exists(phone) AND attribute_not_exists(personId)",
                "--expression-attribute-values",
                json.dumps({":pid": {"S": new_id}}),
                "--region",
                region,
                "--profile",
                profile,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        updated += 1
    return updated


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill personId on PeopleTable items.")
    parser.add_argument("--table", required=True, help="DynamoDB People table name")
    parser.add_argument("--region", default="ap-southeast-2", help="AWS region")
    parser.add_argument("--profile", default="aasra", help="AWS CLI profile")
    args = parser.parse_args()

    if boto3 is not None:
        count = _backfill_with_boto3(args.table, args.region, args.profile)
    else:
        count = _backfill_with_aws_cli(args.table, args.region, args.profile)

    print(f"Done. Backfilled personId on {count} item(s) in {args.table} ({args.region}).")


if __name__ == "__main__":
    main()
