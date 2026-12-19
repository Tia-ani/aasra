import base64
import importlib.util
import io
import os
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class FakeClientError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeS3Client:
    def __init__(self, objects: dict[str, bytes]):
        self.objects = objects
        self.calls = []

    def get_object(self, Bucket: str, Key: str):
        self.calls.append((Bucket, Key))
        if Key not in self.objects:
            raise FakeClientError("NoSuchKey")
        return {"Body": io.BytesIO(self.objects[Key])}


def _load_serve_module(fake_s3):
    fake_boto3 = types.SimpleNamespace(client=lambda _: fake_s3)
    fake_botocore = types.ModuleType("botocore")
    fake_botocore_exc = types.ModuleType("botocore.exceptions")
    fake_botocore_exc.ClientError = FakeClientError
    fake_botocore.exceptions = fake_botocore_exc

    saved = {k: sys.modules.get(k) for k in ("boto3", "botocore", "botocore.exceptions")}
    sys.modules["boto3"] = fake_boto3
    sys.modules["botocore"] = fake_botocore
    sys.modules["botocore.exceptions"] = fake_botocore_exc

    try:
        spec = importlib.util.spec_from_file_location(
            "serve_frontend_app", ROOT / "backend" / "serve_frontend" / "app.py"
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        for k, v in saved.items():
            if v is not None:
                sys.modules[k] = v
            else:
                sys.modules.pop(k, None)


class TestServeFrontend(unittest.TestCase):
    def setUp(self):
        os.environ["FRONTEND_BUCKET"] = "test-frontend-bucket"
        self.png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRfake-png"
        self.s3 = FakeS3Client(
            {
                "index.html": b"<html><body>Aasra</body></html>",
                "staff.html": b"<html><body>Staff</body></html>",
                "styles.css": b"body { color: #14213d; }",
                "app.js": b"console.log('ok');",
                "config.js": b"window.AASRA_CONFIG = {};",
                "logo.png": self.png_bytes,
            }
        )
        self.app = _load_serve_module(self.s3)

    def tearDown(self):
        os.environ.pop("FRONTEND_BUCKET", None)

    def test_root_without_trailing_slash_redirects_to_trailing_slash(self):
        resp = self.app.lambda_handler({"rawPath": "/prod", "pathParameters": {}}, None)
        self.assertEqual(resp["statusCode"], 302)
        self.assertEqual(resp["headers"]["Location"], "/prod/")
        self.assertEqual(self.s3.calls, [])

    def test_root_with_trailing_slash_serves_index_html(self):
        resp = self.app.lambda_handler({"rawPath": "/prod/", "pathParameters": {}}, None)
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(resp["headers"]["Content-Type"], "text/html; charset=utf-8")
        self.assertEqual(resp["headers"]["Cache-Control"], "no-cache")
        self.assertFalse(resp["isBase64Encoded"])
        self.assertIn("Aasra", resp["body"])

    def test_serves_css_js_and_config_with_correct_headers(self):
        r_css = self.app.lambda_handler({"pathParameters": {"file": "styles.css"}}, None)
        self.assertEqual(r_css["statusCode"], 200)
        self.assertEqual(r_css["headers"]["Content-Type"], "text/css; charset=utf-8")
        self.assertIn("max-age=", r_css["headers"]["Cache-Control"])

        r_js = self.app.lambda_handler({"pathParameters": {"file": "app.js"}}, None)
        self.assertEqual(r_js["statusCode"], 200)
        self.assertEqual(r_js["headers"]["Content-Type"], "application/javascript; charset=utf-8")

        r_cfg = self.app.lambda_handler({"pathParameters": {"file": "config.js"}}, None)
        self.assertEqual(r_cfg["statusCode"], 200)
        self.assertEqual(r_cfg["headers"]["Cache-Control"], "no-cache")

    def test_serves_binary_logo_base64_encoded(self):
        resp = self.app.lambda_handler({"pathParameters": {"file": "logo.png"}}, None)
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(resp["headers"]["Content-Type"], "image/png")
        self.assertTrue(resp["isBase64Encoded"])
        self.assertEqual(base64.b64decode(resp["body"]), self.png_bytes)

    def test_rejects_dotdot_and_disallowed_paths_without_calling_s3(self):
        for bad in ("../etc/passwd", "..%2Fsecret.html", "a/../index.html", "..", ".env", "app.py"):
            with self.subTest(bad=bad):
                resp = self.app.lambda_handler({"pathParameters": {"file": bad}}, None)
                self.assertEqual(resp["statusCode"], 400)
        self.assertEqual(self.s3.calls, [])

    def test_missing_file_returns_404(self):
        resp = self.app.lambda_handler({"pathParameters": {"file": "missing.html"}}, None)
        self.assertEqual(resp["statusCode"], 404)


if __name__ == "__main__":
    unittest.main()
