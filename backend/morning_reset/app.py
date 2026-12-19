"""Lambda handler for daily morning reset (11:00 AM IST / 05:30 UTC) and POST /reset/morning.

Resets all "sheltered" people back to "active", clears their shelterId, and
restores 1 free bed to their shelter only if freeBeds < capacity. Never touches
"opted_out" people. Idempotent and safe to run multiple times.
"""

import hmac
import json
import os
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

dynamodb = boto3.resource("dynamodb")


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


def _is_http_event(event: dict) -> bool:
    if not isinstance(event, dict):
        return False
    if "requestContext" in event and "http" in (event.get("requestContext") or {}):
        return True
    if "httpMethod" in event:
        return True
    return False


def _is_authorized(event: dict) -> bool:
    expected = os.environ.get("STAFF_PASSCODE", "")
    if not expected:
        return False
    provided = _get_header(event.get("headers") or {}, "x-staff-passcode")
    if not provided:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def _scan_sheltered_people(people_table) -> list[dict]:
    items = []
    scan_kwargs = {
        "FilterExpression": "#st = :sheltered",
        "ExpressionAttributeNames": {"#st": "status"},
        "ExpressionAttributeValues": {":sheltered": "sheltered"},
    }
    while True:
        result = people_table.scan(**scan_kwargs)
        items.extend(result.get("Items", []))
        last_key = result.get("LastEvaluatedKey")
        if not last_key:
            break
        scan_kwargs["ExclusiveStartKey"] = last_key
    return items


def run_morning_reset(people_table, shelters_table, now_iso: str) -> dict:
    """Reset every sheltered person to active and restore beds (capped at capacity)."""
    sheltered_people = _scan_sheltered_people(people_table)
    reset_count = 0
    beds_restored = 0

    for person in sheltered_people:
        if person.get("status") != "sheltered":
            continue

        shelter_id = person.get("shelterId")
        try:
            people_table.update_item(
                Key={"phone": person["phone"]},
                UpdateExpression="SET #st = :active, shelterId = :nullVal, updatedAt = :now",
                ConditionExpression="attribute_exists(phone) AND #st = :sheltered",
                ExpressionAttributeNames={"#st": "status"},
                ExpressionAttributeValues={
                    ":active": "active",
                    ":sheltered": "sheltered",
                    ":nullVal": None,
                    ":now": now_iso,
                },
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                # Already reset by another run — skip safely
                continue
            raise

        reset_count += 1

        if isinstance(shelter_id, str) and shelter_id.strip():
            try:
                shelters_table.update_item(
                    Key={"shelterId": shelter_id.strip()},
                    UpdateExpression="SET freeBeds = freeBeds + :one, updatedAt = :now",
                    ConditionExpression="attribute_exists(shelterId) AND freeBeds < #cap",
                    ExpressionAttributeNames={"#cap": "capacity"},
                    ExpressionAttributeValues={
                        ":one": 1,
                        ":now": now_iso,
                    },
                )
                beds_restored += 1
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                    # Shelter already at full capacity or missing — never exceed capacity
                    continue
                raise

    return {"reset": reset_count, "bedsRestored": beds_restored}


def lambda_handler(event, context):
    is_http = _is_http_event(event)
    if is_http and not _is_authorized(event):
        return _response(401, {"error": "Unauthorized"})

    people_table_name = os.environ.get("PEOPLE_TABLE")
    shelters_table_name = os.environ.get("SHELTERS_TABLE")
    if not people_table_name or not shelters_table_name:
        if is_http:
            return _response(500, {"error": "Server configuration error"})
        raise RuntimeError("Missing required table environment variables")

    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        result = run_morning_reset(
            dynamodb.Table(people_table_name),
            dynamodb.Table(shelters_table_name),
            now_iso,
        )
    except Exception:
        if is_http:
            return _response(500, {"error": "Unable to run morning reset right now"})
        raise

    if is_http:
        return _response(200, result)
    return result
