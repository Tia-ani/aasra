"""Lambda handler for GET /reports (staff only).

Returns reports newest first, each with a short-lived signed photo URL (unless
closed) and a Google Maps link to lat,lng.
"""

import hmac
import json
import os
from decimal import Decimal

import boto3
from botocore.config import Config

dynamodb = boto3.resource("dynamodb")
s3_client = boto3.client(
    "s3",
    region_name=os.environ.get("AWS_REGION", "ap-southeast-2"),
    config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
)

PHOTO_LINK_EXPIRY_SECONDS = 300  # 5 minutes


def _convert_number(val):
    if isinstance(val, Decimal):
        return int(val) if val % 1 == 0 else float(val)
    return val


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

    reports_table_name = os.environ.get("REPORTS_TABLE")
    photos_bucket = os.environ.get("PHOTOS_BUCKET")
    if not reports_table_name or not photos_bucket:
        return _response(500, {"error": "Server configuration error"})

    try:
        table = dynamodb.Table(reports_table_name)
        items = []
        scan_kwargs = {}
        while True:
            result = table.scan(**scan_kwargs)
            items.extend(result.get("Items", []))
            last_key = result.get("LastEvaluatedKey")
            if not last_key:
                break
            scan_kwargs["ExclusiveStartKey"] = last_key

        items.sort(key=lambda r: r.get("createdAt") or "", reverse=True)

        reports = []
        for item in items:
            lat = _convert_number(item.get("lat"))
            lng = _convert_number(item.get("lng"))
            status = item.get("status")
            photo_key = item.get("photoKey")

            photo_url = None
            if status != "closed" and isinstance(photo_key, str) and photo_key:
                photo_url = s3_client.generate_presigned_url(
                    "get_object",
                    Params={"Bucket": photos_bucket, "Key": photo_key},
                    ExpiresIn=PHOTO_LINK_EXPIRY_SECONDS,
                )

            maps_url = (
                f"https://www.google.com/maps/search/?api=1&query={lat},{lng}"
                if lat is not None and lng is not None
                else None
            )

            reports.append(
                {
                    "reportId": item.get("reportId"),
                    "lat": lat,
                    "lng": lng,
                    "mapsUrl": maps_url,
                    "photoUrl": photo_url,
                    "note": item.get("note") or "",
                    "status": status,
                    "shelterId": item.get("shelterId"),
                    "createdAt": item.get("createdAt"),
                    "updatedAt": item.get("updatedAt"),
                }
            )

        return _response(
            200,
            {
                "reports": reports,
                "simulatedNotice": "Simulated rescue team: prototype, not connected to DUSIB.",
            },
        )
    except Exception:
        return _response(500, {"error": "Unable to load reports right now"})
