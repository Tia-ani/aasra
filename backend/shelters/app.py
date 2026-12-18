"""Lambda handler for GET /shelters (public)."""

import json
import os
from decimal import Decimal

import boto3

dynamodb = boto3.resource("dynamodb")


def _convert_decimals(obj):
    if isinstance(obj, list):
        return [_convert_decimals(item) for item in obj]
    if isinstance(obj, dict):
        return {k: _convert_decimals(v) for k, v in obj.items()}
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    return obj


def _response(status_code: int, body: dict) -> dict:
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store",
        },
        "body": json.dumps(body),
    }


def lambda_handler(event, context):
    table_name = os.environ.get("SHELTERS_TABLE")
    if not table_name:
        return _response(500, {"error": "Server configuration error"})

    try:
        table = dynamodb.Table(table_name)
        items = []
        scan_kwargs = {}
        while True:
            result = table.scan(**scan_kwargs)
            items.extend(result.get("Items", []))
            last_key = result.get("LastEvaluatedKey")
            if not last_key:
                break
            scan_kwargs["ExclusiveStartKey"] = last_key

        shelters = _convert_decimals(items)
        shelters.sort(key=lambda s: (-int(s.get("freeBeds", 0)), s.get("name", "")))

        return _response(
            200,
            {
                "shelters": shelters,
                "simulatedNotice": "Free-bed counts are simulated for this prototype.",
            },
        )
    except Exception:
        return _response(500, {"error": "Unable to load shelters right now"})
