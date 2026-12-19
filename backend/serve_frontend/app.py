"""Read-only Lambda handler serving static frontend files from private S3 via API Gateway.

Allows only safe top-level static assets, rejects any path containing "..",
handles binary files (e.g. logo.png) via base64 encoding, and sets sensible
Content-Type and Cache-Control headers.
"""

import base64
import os
from urllib.parse import unquote

import boto3
from botocore.exceptions import ClientError

s3_client = boto3.client("s3")

CONTENT_TYPES = {
    ".html": ("text/html; charset=utf-8", False, "no-cache"),
    ".css": ("text/css; charset=utf-8", False, "public, max-age=300"),
    ".js": ("application/javascript; charset=utf-8", False, "public, max-age=300"),
    ".json": ("application/json; charset=utf-8", False, "no-cache"),
    ".png": ("image/png", True, "public, max-age=86400"),
    ".svg": ("image/svg+xml", False, "public, max-age=86400"),
    ".ico": ("image/x-icon", True, "public, max-age=86400"),
}

NO_CACHE_FILES = {"config.js"}


def _text_response(status_code: int, message: str) -> dict:
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "text/plain; charset=utf-8",
            "Cache-Control": "no-store",
        },
        "body": message,
        "isBase64Encoded": False,
    }


def _safe_filename(raw_name: str) -> str | None:
    """Validate requested filename. Rejects path traversal ('..'), slashes, and unknown extensions."""
    if not isinstance(raw_name, str):
        return None
    decoded = unquote(raw_name).strip()
    if not decoded:
        return "index.html"
    if ".." in raw_name or ".." in decoded:
        return None
    if "/" in decoded or "\\" in decoded or "\x00" in decoded:
        return None
    _, ext = os.path.splitext(decoded.lower())
    if ext not in CONTENT_TYPES:
        return None
    return decoded


def lambda_handler(event, context):
    bucket_name = os.environ.get("FRONTEND_BUCKET")
    if not bucket_name:
        return _text_response(500, "Server configuration error")

    raw_path = event.get("rawPath") or ""
    path_params = event.get("pathParameters") or {}
    requested = path_params.get("file")

    # Ensure /prod redirects to /prod/ so relative links (styles.css, staff.html) resolve under /prod/
    if not requested and raw_path and not raw_path.endswith("/"):
        return {
            "statusCode": 302,
            "headers": {
                "Location": raw_path + "/",
                "Cache-Control": "no-store",
            },
            "body": "",
            "isBase64Encoded": False,
        }

    filename = _safe_filename(requested or "index.html")
    if not filename:
        return _text_response(400, "Invalid file path")

    _, ext = os.path.splitext(filename.lower())
    content_type, is_binary, cache_control = CONTENT_TYPES[ext]
    if filename in NO_CACHE_FILES:
        cache_control = "no-cache"

    try:
        obj = s3_client.get_object(Bucket=bucket_name, Key=filename)
        data = obj["Body"].read()
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in ("NoSuchKey", "404", "AccessDenied"):
            return _text_response(404, "Not found")
        return _text_response(500, "Unable to load asset")
    except Exception:
        return _text_response(500, "Unable to load asset")

    if is_binary:
        body = base64.b64encode(data).decode("ascii")
    else:
        body = data.decode("utf-8")

    return {
        "statusCode": 200,
        "headers": {
            "Content-Type": content_type,
            "Cache-Control": cache_control,
            "X-Content-Type-Options": "nosniff",
        },
        "body": body,
        "isBase64Encoded": is_binary,
    }
