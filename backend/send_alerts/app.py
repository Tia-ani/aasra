"""Lambda handler for nightly EventBridge alerts and POST /alerts/send (staff only).

Message creation is kept separate from delivery so a real SMS sender (e.g. SNS
with DLT registration) can replace deliver_messages() later without changing
the matching or formatting logic.

Never stores or logs full phone numbers in the Outbox table.
"""

import hmac
import json
import os
import uuid
from datetime import datetime, timedelta, timezone

import boto3

dynamodb = boto3.resource("dynamodb")

OUTBOX_TTL_DAYS = 7
MAX_SHELTERS_PER_ALERT = 3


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


def mask_phone(phone: str) -> str:
    """Mask +91XXXXXXXXXX as +91 XXXXX XX210 (never store full numbers in Outbox)."""
    if not isinstance(phone, str) or len(phone) < 3:
        return "+91 XXXXX XXXXX"
    return f"+91 XXXXX XX{phone[-3:]}"


def _scan_all(table) -> list[dict]:
    items = []
    scan_kwargs = {}
    while True:
        result = table.scan(**scan_kwargs)
        items.extend(result.get("Items", []))
        last_key = result.get("LastEvaluatedKey")
        if not last_key:
            break
        scan_kwargs["ExclusiveStartKey"] = last_key
    return items


# ---------------------------------------------------------------------------
# 1. Message creation (pure logic — independent of delivery channel)
# ---------------------------------------------------------------------------

def build_alert_text_en(shelters: list[dict]) -> str:
    """Format up to 3 shelters into a short English SMS message."""
    parts = [
        f"{s['name']} ({s['area']}): {int(s['freeBeds'])}"
        for s in shelters[:MAX_SHELTERS_PER_ALERT]
    ]
    return "Aasra: beds free tonight - " + "; ".join(parts) + ". Help: 14461"


def build_alert_text_hi(shelters: list[dict]) -> str:
    """Format up to 3 shelters into a short Hindi SMS message using nameHi/areaHi (fallback to English)."""
    parts = []
    for s in shelters[:MAX_SHELTERS_PER_ALERT]:
        name_hi = (s.get("nameHi") or "").strip() or s["name"]
        area_hi = (s.get("areaHi") or "").strip() or s["area"]
        parts.append(f"{name_hi} ({area_hi}): {int(s['freeBeds'])}")
    return "आसरा: आज रात खाली बिस्तर - " + "; ".join(parts) + "। मदद: 14461"


def build_alert_text(shelters: list[dict]) -> str:
    """Backwards-compatible alias for English SMS text."""
    return build_alert_text_en(shelters)


def create_alert_messages(people: list[dict], shelters: list[dict]) -> list[dict]:
    """Generate bilingual alert payloads for active people with at least one free bed in their area."""
    shelters_by_area: dict[str, list[dict]] = {}
    for shelter in shelters:
        free_beds = int(shelter.get("freeBeds") or 0)
        area = (shelter.get("area") or "").strip()
        if free_beds > 0 and area:
            shelters_by_area.setdefault(area, []).append(shelter)

    for area_list in shelters_by_area.values():
        area_list.sort(
            key=lambda s: (-int(s.get("freeBeds") or 0), str(s.get("name") or ""))
        )

    messages = []
    for person in people:
        if person.get("status") != "active":
            continue
        area = (person.get("area") or "").strip()
        matching = shelters_by_area.get(area, [])[:MAX_SHELTERS_PER_ALERT]
        if not matching:
            continue
        text_en = build_alert_text_en(matching)
        text_hi = build_alert_text_hi(matching)
        messages.append(
            {
                "maskedPhone": mask_phone(person.get("phone", "")),
                "area": area,
                "textHi": text_hi,
                "textEn": text_en,
                "text": text_en,
            }
        )
    return messages


# ---------------------------------------------------------------------------
# 2. Delivery (simulated SMS outbox in DynamoDB — swap this for real SMS later)
# ---------------------------------------------------------------------------

def deliver_messages_to_outbox(outbox_table, messages: list[dict], now: datetime | None = None) -> int:
    """Persist simulated bilingual SMS messages to DynamoDB Outbox with a 7-day TTL."""
    now_dt = now or datetime.now(timezone.utc)
    created_at = now_dt.isoformat()
    expires_at = int((now_dt + timedelta(days=OUTBOX_TTL_DAYS)).timestamp())

    count = 0
    for msg in messages:
        item = {
            "messageId": str(uuid.uuid4()),
            "maskedPhone": msg["maskedPhone"],
            "area": msg["area"],
            "textHi": msg["textHi"],
            "textEn": msg["textEn"],
            "text": msg["text"],
            "createdAt": created_at,
            "expiresAt": expires_at,
        }
        outbox_table.put_item(Item=item)
        count += 1
    return count


def lambda_handler(event, context):
    is_http = _is_http_event(event)
    if is_http and not _is_authorized(event):
        return _response(401, {"error": "Unauthorized"})

    people_table_name = os.environ.get("PEOPLE_TABLE")
    shelters_table_name = os.environ.get("SHELTERS_TABLE")
    outbox_table_name = os.environ.get("OUTBOX_TABLE")
    if not people_table_name or not shelters_table_name or not outbox_table_name:
        if is_http:
            return _response(500, {"error": "Server configuration error"})
        raise RuntimeError("Missing required table environment variables")

    try:
        people = _scan_all(dynamodb.Table(people_table_name))
        shelters = _scan_all(dynamodb.Table(shelters_table_name))
        messages = create_alert_messages(people, shelters)
        created = deliver_messages_to_outbox(dynamodb.Table(outbox_table_name), messages)
    except Exception:
        if is_http:
            return _response(500, {"error": "Unable to generate alerts right now"})
        raise

    result = {
        "created": created,
        "simulatedNotice": "Simulated SMS: not sent to any phone",
    }
    if is_http:
        return _response(200, result)
    return result
