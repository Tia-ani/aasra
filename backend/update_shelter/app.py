"""Lambda handler for PATCH /shelters/{id} (staff only).

Updates simulated freeBeds (integer, 0..capacity) and updatedAt using a
conditional DynamoDB UpdateItem so this function needs only dynamodb:UpdateItem.
"""

import hmac
import json
import os
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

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


def _get_header(headers: dict, name: str) -> str:
    if not headers:
        return ""
    target = name.lower()
    for key, value in headers.items():
        if key.lower() == target and isinstance(value, str):
            return value
    return ""


def _is_authorized(event: dict) -> bool:
    expected = os.environ.get("STAFF_PASSCODE", "")
    if not expected:
        return False
    provided = _get_header(event.get("headers") or {}, "x-staff-passcode")
    if not provided:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def lambda_handler(event, context):
    if not _is_authorized(event):
        return _response(401, {"error": "Unauthorized"})

    table_name = os.environ.get("SHELTERS_TABLE")
    if not table_name:
        return _response(500, {"error": "Server configuration error"})

    path_params = event.get("pathParameters") or {}
    shelter_id = (path_params.get("id") or "").strip()
    if not shelter_id:
        return _response(400, {"error": "Missing shelter id"})

    try:
        raw_body = event.get("body") or ""
        payload = json.loads(raw_body) if raw_body else {}
    except (ValueError, TypeError):
        return _response(400, {"error": "Invalid JSON body"})

    if not isinstance(payload, dict) or "freeBeds" not in payload:
        return _response(400, {"error": "freeBeds is required"})

    free_beds = payload["freeBeds"]
    # Reject booleans (bool is a subclass of int in Python), floats, strings, None
    if isinstance(free_beds, bool) or not isinstance(free_beds, int):
        return _response(400, {"error": "freeBeds must be an integer"})

    if free_beds < 0:
        return _response(400, {"error": "freeBeds must be 0 or greater"})

    now_iso = datetime.now(timezone.utc).isoformat()
    table = dynamodb.Table(table_name)

    try:
        result = table.update_item(
            Key={"shelterId": shelter_id},
            UpdateExpression="SET freeBeds = :freeBeds, updatedAt = :updatedAt",
            ConditionExpression="attribute_exists(shelterId) AND :freeBeds <= #cap",
            ExpressionAttributeNames={"#cap": "capacity"},
            ExpressionAttributeValues={
                ":freeBeds": free_beds,
                ":updatedAt": now_iso,
            },
            ReturnValues="ALL_NEW",
        )
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code == "ConditionalCheckFailedException":
            return _response(400, {"error": "Shelter not found or freeBeds exceeds capacity"})
        return _response(500, {"error": "Unable to update shelter right now"})
    except Exception:
        return _response(500, {"error": "Unable to update shelter right now"})

    updated = _convert_decimals(result.get("Attributes", {}))
    return _response(
        200,
        {
            "shelter": updated,
            "simulatedNotice": "Free-bed counts are simulated for this prototype.",
        },
    )
