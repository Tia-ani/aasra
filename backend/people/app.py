"""Lambda handler for POST /people and GET /people (staff only).

Registers a person's test phone number with explicit consent and a valid area
from the Shelters table. Never logs or returns full phone numbers.
"""

import hmac
import json
import os
import re
import uuid
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

dynamodb = boto3.resource("dynamodb")

TEN_DIGIT_INDIAN_MOBILE = re.compile(r"^[6-9]\d{9}$")
E164_INDIAN_MOBILE = re.compile(r"^\+91[6-9]\d{9}$")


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


def normalize_indian_mobile(raw) -> str | None:
    """Validate a 10-digit Indian mobile number (starts 6-9) and return +91XXXXXXXXXX."""
    if not isinstance(raw, str):
        return None
    cleaned = re.sub(r"[\s-]+", "", raw.strip())
    if TEN_DIGIT_INDIAN_MOBILE.match(cleaned):
        return f"+91{cleaned}"
    if E164_INDIAN_MOBILE.match(cleaned):
        return cleaned
    return None


def mask_phone(phone: str) -> str:
    """Mask +91XXXXXXXXXX as +91 XXXXX XX210 (never expose full phone numbers)."""
    if not isinstance(phone, str) or len(phone) < 3:
        return "+91 XXXXX XXXXX"
    return f"+91 XXXXX XX{phone[-3:]}"


def _to_public_person(item: dict) -> dict:
    return {
        "personId": item.get("personId"),
        "maskedPhone": mask_phone(item.get("phone", "")),
        "area": item.get("area"),
        "status": item.get("status"),
        "shelterId": item.get("shelterId"),
        "consentAt": item.get("consentAt"),
        "createdAt": item.get("createdAt"),
    }


def _get_valid_areas(shelters_table) -> set[str]:
    areas = set()
    scan_kwargs = {"ProjectionExpression": "area"}
    while True:
        result = shelters_table.scan(**scan_kwargs)
        for item in result.get("Items", []):
            area = item.get("area")
            if isinstance(area, str) and area.strip():
                areas.add(area.strip())
        last_key = result.get("LastEvaluatedKey")
        if not last_key:
            break
        scan_kwargs["ExclusiveStartKey"] = last_key
    return areas


def _handle_list(people_table) -> dict:
    try:
        items = []
        scan_kwargs = {}
        while True:
            result = people_table.scan(**scan_kwargs)
            items.extend(result.get("Items", []))
            last_key = result.get("LastEvaluatedKey")
            if not last_key:
                break
            scan_kwargs["ExclusiveStartKey"] = last_key

        people = [_to_public_person(item) for item in items]
        people.sort(key=lambda p: p.get("createdAt") or "", reverse=True)
        return _response(200, {"people": people})
    except Exception:
        return _response(500, {"error": "Unable to load registered people right now"})


def _handle_register(event: dict, people_table, shelters_table) -> dict:
    try:
        raw_body = event.get("body") or ""
        payload = json.loads(raw_body) if raw_body else {}
    except (ValueError, TypeError):
        return _response(400, {"error": "Invalid JSON body"})

    if not isinstance(payload, dict):
        return _response(400, {"error": "Invalid JSON body"})

    if payload.get("consent") is not True:
        return _response(400, {"error": "Explicit consent is required to register a phone number"})

    normalized_phone = normalize_indian_mobile(payload.get("phone"))
    if not normalized_phone:
        return _response(
            400,
            {"error": "Enter a valid 10-digit Indian mobile number starting with 6-9"},
        )

    raw_area = payload.get("area")
    area = raw_area.strip() if isinstance(raw_area, str) else ""
    if not area:
        return _response(400, {"error": "Area is required"})

    try:
        valid_areas = _get_valid_areas(shelters_table)
    except Exception:
        return _response(500, {"error": "Unable to verify shelter areas right now"})

    if area not in valid_areas:
        return _response(400, {"error": "Unknown area — pick an area from the shelter list"})

    now_iso = datetime.now(timezone.utc).isoformat()
    item = {
        "phone": normalized_phone,
        "personId": str(uuid.uuid4()),
        "area": area,
        "status": "active",
        "shelterId": None,
        "consentAt": now_iso,
        "createdAt": now_iso,
    }

    try:
        people_table.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(phone)",
        )
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code == "ConditionalCheckFailedException":
            return _response(409, {"error": "This phone number is already registered"})
        return _response(500, {"error": "Unable to register person right now"})
    except Exception:
        return _response(500, {"error": "Unable to register person right now"})

    return _response(201, {"person": _to_public_person(item)})


def lambda_handler(event, context):
    if not _is_authorized(event):
        return _response(401, {"error": "Unauthorized"})

    people_table_name = os.environ.get("PEOPLE_TABLE")
    shelters_table_name = os.environ.get("SHELTERS_TABLE")
    if not people_table_name or not shelters_table_name:
        return _response(500, {"error": "Server configuration error"})

    people_table = dynamodb.Table(people_table_name)
    shelters_table = dynamodb.Table(shelters_table_name)

    method = (
        (event.get("requestContext") or {}).get("http", {}).get("method")
        or event.get("httpMethod")
        or ""
    ).upper()

    if method == "GET":
        return _handle_list(people_table)
    if method == "POST":
        return _handle_register(event, people_table, shelters_table)
    return _response(405, {"error": "Method not allowed"})
