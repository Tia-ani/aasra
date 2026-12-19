"""Lambda handler for PATCH /reports/{id} (staff only).

Supports three actions:
- "verify": new -> verified
- "assign" (with shelterId): verified -> assigned, atomically decrements
  shelter freeBeds by 1 (rejects with 409 if freeBeds is 0)
- "close": any non-closed status -> closed, and deletes the private photo from S3
"""

import hmac
import json
import os
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

dynamodb = boto3.resource("dynamodb")
dynamodb_client = boto3.client("dynamodb")
s3_client = boto3.client("s3")


def _convert_decimals(obj):
    if isinstance(obj, list):
        return [_convert_decimals(i) for i in obj]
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


def _handle_verify(report: dict, reports_table, now_iso: str) -> dict:
    if report.get("status") != "new":
        return _response(409, {"error": "Only new reports can be verified"})

    try:
        res = reports_table.update_item(
            Key={"reportId": report["reportId"]},
            UpdateExpression="SET #st = :verified, updatedAt = :now",
            ConditionExpression="attribute_exists(reportId) AND #st = :new",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={
                ":verified": "verified",
                ":new": "new",
                ":now": now_iso,
            },
            ReturnValues="ALL_NEW",
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return _response(409, {"error": "Report status changed; please refresh"})
        return _response(500, {"error": "Unable to verify report right now"})
    except Exception:
        return _response(500, {"error": "Unable to verify report right now"})

    return _response(200, {"report": _convert_decimals(res.get("Attributes", {}))})


def _handle_assign(
    report: dict,
    shelter_id,
    reports_table_name: str,
    shelters_table_name: str,
    now_iso: str,
) -> dict:
    if report.get("status") != "verified":
        return _response(409, {"error": "Report must be verified before assigning a shelter"})

    if not isinstance(shelter_id, str) or not shelter_id.strip():
        return _response(400, {"error": "shelterId is required for assign action"})
    shelter_id = shelter_id.strip()

    try:
        dynamodb_client.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": reports_table_name,
                        "Key": {"reportId": {"S": report["reportId"]}},
                        "UpdateExpression": "SET #st = :assigned, shelterId = :sid, updatedAt = :now",
                        "ConditionExpression": "attribute_exists(reportId) AND #st = :verified",
                        "ExpressionAttributeNames": {"#st": "status"},
                        "ExpressionAttributeValues": {
                            ":assigned": {"S": "assigned"},
                            ":verified": {"S": "verified"},
                            ":sid": {"S": shelter_id},
                            ":now": {"S": now_iso},
                        },
                    }
                },
                {
                    "Update": {
                        "TableName": shelters_table_name,
                        "Key": {"shelterId": {"S": shelter_id}},
                        "UpdateExpression": "SET freeBeds = freeBeds - :one, updatedAt = :now",
                        "ConditionExpression": "attribute_exists(shelterId) AND freeBeds >= :one",
                        "ExpressionAttributeValues": {
                            ":one": {"N": "1"},
                            ":now": {"S": now_iso},
                        },
                    }
                },
            ]
        )
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code == "TransactionCanceledException":
            reasons = exc.response.get("CancellationReasons") or []
            if len(reasons) >= 2 and reasons[1].get("Code") == "ConditionalCheckFailed":
                return _response(409, {"error": "Selected shelter not found or has 0 free beds"})
            return _response(409, {"error": "Report must be verified before assigning a shelter"})
        return _response(500, {"error": "Unable to assign shelter right now"})
    except Exception:
        return _response(500, {"error": "Unable to assign shelter right now"})

    updated = _convert_decimals(dict(report))
    updated["status"] = "assigned"
    updated["shelterId"] = shelter_id
    updated["updatedAt"] = now_iso
    return _response(200, {"report": updated})


def _handle_close(report: dict, reports_table, photos_bucket: str, now_iso: str) -> dict:
    if report.get("status") == "closed":
        return _response(409, {"error": "Report is already closed"})

    prev_photo_key = report.get("photoKey")

    try:
        res = reports_table.update_item(
            Key={"reportId": report["reportId"]},
            UpdateExpression="SET #st = :closed, photoKey = :nullVal, closedAt = :now, updatedAt = :now",
            ConditionExpression="attribute_exists(reportId) AND #st <> :closed",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={
                ":closed": "closed",
                ":nullVal": None,
                ":now": now_iso,
            },
            ReturnValues="ALL_NEW",
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return _response(409, {"error": "Report is already closed"})
        return _response(500, {"error": "Unable to close report right now"})
    except Exception:
        return _response(500, {"error": "Unable to close report right now"})

    photo_deleted = False
    if isinstance(prev_photo_key, str) and prev_photo_key:
        try:
            s3_client.delete_object(Bucket=photos_bucket, Key=prev_photo_key)
            photo_deleted = True
        except Exception:
            # S3 7-day lifecycle rule still guarantees cleanup even if delete fails
            photo_deleted = False

    return _response(
        200,
        {
            "report": _convert_decimals(res.get("Attributes", {})),
            "photoDeleted": photo_deleted,
        },
    )


def lambda_handler(event, context):
    if not _is_authorized(event):
        return _response(401, {"error": "Unauthorized"})

    reports_table_name = os.environ.get("REPORTS_TABLE")
    shelters_table_name = os.environ.get("SHELTERS_TABLE")
    photos_bucket = os.environ.get("PHOTOS_BUCKET")
    if not reports_table_name or not shelters_table_name or not photos_bucket:
        return _response(500, {"error": "Server configuration error"})

    path_params = event.get("pathParameters") or {}
    report_id = (path_params.get("id") or "").strip()
    if not report_id:
        return _response(400, {"error": "Missing report id"})

    try:
        raw_body = event.get("body") or ""
        payload = json.loads(raw_body) if raw_body else {}
    except (ValueError, TypeError):
        return _response(400, {"error": "Invalid JSON body"})

    if not isinstance(payload, dict):
        return _response(400, {"error": "Invalid JSON body"})

    action = payload.get("action")
    if action not in ("verify", "assign", "close"):
        return _response(400, {"error": "Action must be one of: verify, assign, close"})

    reports_table = dynamodb.Table(reports_table_name)
    try:
        res = reports_table.get_item(Key={"reportId": report_id})
        report = res.get("Item")
    except Exception:
        return _response(500, {"error": "Unable to load report right now"})

    if not report:
        return _response(404, {"error": "Report not found"})

    now_iso = datetime.now(timezone.utc).isoformat()

    if action == "verify":
        return _handle_verify(report, reports_table, now_iso)
    if action == "assign":
        return _handle_assign(
            report, payload.get("shelterId"), reports_table_name, shelters_table_name, now_iso
        )
    return _handle_close(report, reports_table, photos_bucket, now_iso)
