"""Lambda handler for PATCH /people/{personId} (staff only).

Supports three actions on a registered person identified by opaque personId:
- "arrived" (with shelterId): active -> sheltered, atomically decrements shelter freeBeds by 1 (rejects if 0).
- "left": sheltered -> active, clears shelterId, atomically increments shelter freeBeds by 1 (never > capacity).
- "opt_out": permanently sets status to opted_out; no further transitions allowed.

Never logs or returns full phone numbers.
"""

import hmac
import json
import os
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

dynamodb = boto3.resource("dynamodb")
dynamodb_client = boto3.client("dynamodb")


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


def mask_phone(phone: str) -> str:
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
        "updatedAt": item.get("updatedAt"),
    }


def _find_person_by_id(people_table, person_id: str) -> dict | None:
    scan_kwargs = {
        "FilterExpression": "personId = :pid",
        "ExpressionAttributeValues": {":pid": person_id},
    }
    while True:
        result = people_table.scan(**scan_kwargs)
        items = result.get("Items", [])
        if items:
            return items[0]
        last_key = result.get("LastEvaluatedKey")
        if not last_key:
            break
        scan_kwargs["ExclusiveStartKey"] = last_key
    return None


def _handle_arrived(
    person: dict,
    shelter_id: str,
    people_table_name: str,
    shelters_table_name: str,
    now_iso: str,
) -> dict:
    if person.get("status") != "active":
        return _response(409, {"error": "Only active people can be marked as staying at a shelter"})

    if not isinstance(shelter_id, str) or not shelter_id.strip():
        return _response(400, {"error": "shelterId is required for arrived action"})
    shelter_id = shelter_id.strip()

    try:
        dynamodb_client.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": people_table_name,
                        "Key": {"phone": {"S": person["phone"]}},
                        "UpdateExpression": "SET #st = :sheltered, shelterId = :sid, updatedAt = :now",
                        "ConditionExpression": "attribute_exists(phone) AND #st = :active",
                        "ExpressionAttributeNames": {"#st": "status"},
                        "ExpressionAttributeValues": {
                            ":sheltered": {"S": "sheltered"},
                            ":active": {"S": "active"},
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
            return _response(409, {"error": "Could not mark as staying here — please refresh and try again"})
        return _response(500, {"error": "Unable to update person right now"})
    except Exception:
        return _response(500, {"error": "Unable to update person right now"})

    updated = dict(person)
    updated["status"] = "sheltered"
    updated["shelterId"] = shelter_id
    updated["updatedAt"] = now_iso
    return _response(200, {"person": _to_public_person(updated)})


def _handle_left(
    person: dict,
    people_table_name: str,
    shelters_table_name: str,
    now_iso: str,
) -> dict:
    if person.get("status") != "sheltered" or not person.get("shelterId"):
        return _response(409, {"error": "Only a person currently staying at a shelter can be marked as left"})

    current_shelter_id = person["shelterId"]

    try:
        dynamodb_client.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": people_table_name,
                        "Key": {"phone": {"S": person["phone"]}},
                        "UpdateExpression": "SET #st = :active, shelterId = :nullVal, updatedAt = :now",
                        "ConditionExpression": "attribute_exists(phone) AND #st = :sheltered AND shelterId = :prevSid",
                        "ExpressionAttributeNames": {"#st": "status"},
                        "ExpressionAttributeValues": {
                            ":active": {"S": "active"},
                            ":sheltered": {"S": "sheltered"},
                            ":prevSid": {"S": current_shelter_id},
                            ":nullVal": {"NULL": True},
                            ":now": {"S": now_iso},
                        },
                    }
                },
                {
                    "Update": {
                        "TableName": shelters_table_name,
                        "Key": {"shelterId": {"S": current_shelter_id}},
                        "UpdateExpression": "SET freeBeds = freeBeds + :one, updatedAt = :now",
                        "ConditionExpression": "attribute_exists(shelterId) AND freeBeds < #cap",
                        "ExpressionAttributeNames": {"#cap": "capacity"},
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
                return _response(409, {"error": "Shelter bed count is already at full capacity"})
            return _response(409, {"error": "Could not mark as left — please refresh and try again"})
        return _response(500, {"error": "Unable to update person right now"})
    except Exception:
        return _response(500, {"error": "Unable to update person right now"})

    updated = dict(person)
    updated["status"] = "active"
    updated["shelterId"] = None
    updated["updatedAt"] = now_iso
    return _response(200, {"person": _to_public_person(updated)})


def _handle_opt_out(person: dict, people_table, now_iso: str) -> dict:
    try:
        people_table.update_item(
            Key={"phone": person["phone"]},
            UpdateExpression="SET #st = :opted_out, optedOutAt = :now, updatedAt = :now",
            ConditionExpression="attribute_exists(phone) AND #st <> :opted_out",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={
                ":opted_out": "opted_out",
                ":now": now_iso,
            },
        )
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code == "ConditionalCheckFailedException":
            return _response(409, {"error": "This person has already opted out permanently"})
        return _response(500, {"error": "Unable to opt out person right now"})
    except Exception:
        return _response(500, {"error": "Unable to opt out person right now"})

    updated = dict(person)
    updated["status"] = "opted_out"
    updated["updatedAt"] = now_iso
    return _response(200, {"person": _to_public_person(updated)})


def lambda_handler(event, context):
    if not _is_authorized(event):
        return _response(401, {"error": "Unauthorized"})

    people_table_name = os.environ.get("PEOPLE_TABLE")
    shelters_table_name = os.environ.get("SHELTERS_TABLE")
    if not people_table_name or not shelters_table_name:
        return _response(500, {"error": "Server configuration error"})

    path_params = event.get("pathParameters") or {}
    person_id = (path_params.get("personId") or "").strip()
    if not person_id:
        return _response(400, {"error": "Missing personId"})

    try:
        raw_body = event.get("body") or ""
        payload = json.loads(raw_body) if raw_body else {}
    except (ValueError, TypeError):
        return _response(400, {"error": "Invalid JSON body"})

    if not isinstance(payload, dict):
        return _response(400, {"error": "Invalid JSON body"})

    action = payload.get("action")
    if action not in ("arrived", "left", "opt_out"):
        return _response(400, {"error": "Action must be one of: arrived, left, opt_out"})

    people_table = dynamodb.Table(people_table_name)
    try:
        person = _find_person_by_id(people_table, person_id)
    except Exception:
        return _response(500, {"error": "Unable to look up person right now"})

    if not person:
        return _response(404, {"error": "Person not found"})

    if person.get("status") == "opted_out":
        return _response(409, {"error": "This person has permanently opted out and cannot be changed"})

    now_iso = datetime.now(timezone.utc).isoformat()

    if action == "arrived":
        return _handle_arrived(
            person, payload.get("shelterId", ""), people_table_name, shelters_table_name, now_iso
        )
    if action == "left":
        return _handle_left(person, people_table_name, shelters_table_name, now_iso)
    return _handle_opt_out(person, people_table, now_iso)
