"""Lambda handler for GET /outbox (staff only).

Returns newest simulated SMS messages first (max 50), with masked phone numbers
only. Never returns a full phone number.
"""

import hmac
import json
import os
from decimal import Decimal

import boto3

dynamodb = boto3.resource("dynamodb")

MAX_OUTBOX_ITEMS = 50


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


def _to_public_message(item: dict) -> dict:
    expires = item.get("expiresAt")
    if isinstance(expires, Decimal):
        expires = int(expires)
    text_en = item.get("textEn") or item.get("text")
    return {
        "messageId": item.get("messageId"),
        "maskedPhone": item.get("maskedPhone"),
        "area": item.get("area"),
        "textHi": item.get("textHi"),
        "textEn": text_en,
        "text": item.get("text") or text_en,
        "createdAt": item.get("createdAt"),
        "expiresAt": expires,
    }


def lambda_handler(event, context):
    if not _is_authorized(event):
        return _response(401, {"error": "Unauthorized"})

    table_name = os.environ.get("OUTBOX_TABLE")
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

        messages = [_to_public_message(item) for item in items]
        messages.sort(key=lambda m: m.get("createdAt") or "", reverse=True)
        messages = messages[:MAX_OUTBOX_ITEMS]

        return _response(
            200,
            {
                "messages": messages,
                "simulatedNotice": "Simulated SMS: not sent to any phone",
            },
        )
    except Exception:
        return _response(500, {"error": "Unable to load outbox right now"})
