"""Lambda handler for POST /reports (public, strictly throttled).

Validates Delhi coordinates, optional note (<= 200 chars), and JPEG/PNG content
type. Creates a new report item (no reporter identity stored) and returns a
pre-signed S3 POST with a 3 MB size limit and 5-minute expiry.
"""

import json
import math
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from botocore.config import Config

dynamodb = boto3.resource("dynamodb")
s3_client = boto3.client(
    "s3",
    region_name=os.environ.get("AWS_REGION", "ap-southeast-2"),
    config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
)

# Delhi NCT bounding box
DELHI_LAT_MIN = 28.40
DELHI_LAT_MAX = 28.90
DELHI_LNG_MIN = 76.80
DELHI_LNG_MAX = 77.40

MAX_NOTE_LEN = 200
MAX_PHOTO_BYTES = 3 * 1024 * 1024  # 3 MB
PRESIGNED_EXPIRY_SECONDS = 300  # 5 minutes

ALLOWED_CONTENT_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
}


def _response(status_code: int, body: dict) -> dict:
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store",
        },
        "body": json.dumps(body),
    }


def _parse_coord(val) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    f = float(val)
    if not math.isfinite(f):
        return None
    return f


def lambda_handler(event, context):
    reports_table_name = os.environ.get("REPORTS_TABLE")
    photos_bucket = os.environ.get("PHOTOS_BUCKET")
    if not reports_table_name or not photos_bucket:
        return _response(500, {"error": "Server configuration error"})

    try:
        raw_body = event.get("body") or ""
        payload = json.loads(raw_body) if raw_body else {}
    except (ValueError, TypeError):
        return _response(400, {"error": "Invalid JSON body"})

    if not isinstance(payload, dict):
        return _response(400, {"error": "Invalid JSON body"})

    lat = _parse_coord(payload.get("lat"))
    lng = _parse_coord(payload.get("lng"))
    if lat is None or lng is None:
        return _response(400, {"error": "Valid numeric lat and lng are required"})

    if not (DELHI_LAT_MIN <= lat <= DELHI_LAT_MAX and DELHI_LNG_MIN <= lng <= DELHI_LNG_MAX):
        return _response(
            400,
            {"error": "Location must be inside the Delhi area (lat 28.40–28.90, lng 76.80–77.40)"},
        )

    raw_note = payload.get("note", "")
    if raw_note is None:
        raw_note = ""
    if not isinstance(raw_note, str):
        return _response(400, {"error": "Note must be text"})
    note = raw_note.strip()
    if len(note) > MAX_NOTE_LEN:
        return _response(400, {"error": f"Note must be {MAX_NOTE_LEN} characters or fewer"})

    content_type = payload.get("contentType")
    if not isinstance(content_type, str) or content_type not in ALLOWED_CONTENT_TYPES:
        return _response(400, {"error": "Photo contentType must be image/jpeg or image/png"})

    report_id = str(uuid.uuid4())
    photo_key = f"{uuid.uuid4()}{ALLOWED_CONTENT_TYPES[content_type]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    try:
        upload = s3_client.generate_presigned_post(
            Bucket=photos_bucket,
            Key=photo_key,
            Fields={"Content-Type": content_type},
            Conditions=[
                {"Content-Type": content_type},
                ["content-length-range", 1, MAX_PHOTO_BYTES],
            ],
            ExpiresIn=PRESIGNED_EXPIRY_SECONDS,
        )

        # Store NO reporter identity
        item = {
            "reportId": report_id,
            "lat": Decimal(str(round(lat, 6))),
            "lng": Decimal(str(round(lng, 6))),
            "photoKey": photo_key,
            "note": note,
            "status": "new",
            "shelterId": None,
            "createdAt": now_iso,
        }
        dynamodb.Table(reports_table_name).put_item(Item=item)
    except Exception:
        return _response(500, {"error": "Unable to create report right now"})

    return _response(
        201,
        {
            "reportId": report_id,
            "status": "new",
            "upload": upload,
        },
    )
