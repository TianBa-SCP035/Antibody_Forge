"""文件响应使用模拟 SDK；不连接 DRM 服务或业务库。"""

import asyncio
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import unquote

from fastapi.testclient import TestClient

from core.config import Settings
from db.session import get_db
from integrations import drm_service as drm
from main import create_app
from modules.auth.dependencies import get_current_user
from modules.auth.permissions import UserContext, get_user_context
from modules.immunology.serum import scheme_export
from modules.immunology.titer import service as titer


class DownloadTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        settings = Settings(
            _env_file=None, repository_root=self.root, drm_user_id="user", drm_encrypt_owner_id="owner",
            drm_encrypt_secret_level_id=3, drm_server_host="localhost", drm_server_port=1, drm_password="test",
        )
        self.sdk = Mock()
        self.sdk.is_drm_encrypted_file.side_effect = lambda path, **kw: path.read_bytes().startswith(b"DRM:")

        def encrypt(path, **kwargs):
            path.write_bytes(b"DRM:" + path.read_bytes()[::-1])
            return True

        self.sdk.encrypt_file_if_needed.side_effect = encrypt
        for name, result in (
            ("get_settings", settings), ("is_feature_enabled", True),
            ("_has_native_library", True), ("_load_drm_module", self.sdk),
        ):
            p = patch.object(drm, name, return_value=result)
            p.start()
            self.addCleanup(p.stop)

        self.app = create_app()
        self.app.dependency_overrides[get_db] = lambda: Mock()
        self.app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
        self.app.dependency_overrides[get_user_context] = lambda: UserContext(
            id=1, username="user", display_name="user", roles=[],
            permissions={"serum.page.detail", "serum.page.titer"}, is_superuser=False,
        )
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)

    def tearDown(self):
        self.assertEqual(list((self.root / "tmp" / "drm_download").glob("*")), [])

    def test_authenticated_browser_exports(self):
        url = "/api/system/files/encrypt"
        for filename in ("统计.xlsx", "结论.csv"):
            response = self.client.post(url, files={"file": (filename, b"example")})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content, b"DRM:elpmaxe")
            self.assertEqual(response.headers["x-vita-drm"], "encrypted")
            self.assertIn(filename, unquote(response.headers["content-disposition"]))
            self.assertIn("no-store", response.headers["cache-control"])
        self.assertEqual(self.sdk.encrypt_file_if_needed.call_args.kwargs["owner_id"], "owner")
        self.assertEqual(self.sdk.encrypt_file_if_needed.call_args.kwargs["secret_level_id"], 3)
        self.assertEqual(self.client.post(url, files={"file": ("file.zip", b"x")}).status_code, 422)
        del self.app.dependency_overrides[get_current_user]
        self.assertEqual(self.client.post(url, files={"file": ("file.csv", b"x")}).status_code, 401)

    def test_affinity_stored_file_requires_page_and_returns_only_ciphertext(self):
        url = "/api/discovery/affinity-detection/files/1"
        self.assertEqual(self.client.get(url).status_code, 403)
        self.app.dependency_overrides[get_user_context] = lambda: UserContext(
            id=1, username="user", display_name="user", roles=[],
            permissions={"discovery.page.affinity_detection"}, is_superuser=False,
        )
        path = self.root / "source"
        path.write_bytes(b"example")
        with patch("modules.discovery.affinity_detection.service.file_download") as lookup:
            for name in ("结果.zip", "图片.PNG", "结果.xlsx", "记录.docx"):
                lookup.return_value = (path, name)
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.content, b"DRM:elpmaxe")
                self.assertEqual(response.headers["x-vita-drm"], "encrypted")
                self.assertIn(name, unquote(response.headers["content-disposition"]))
                self.assertEqual(path.read_bytes(), b"example")
            with patch.object(drm, "is_feature_enabled", return_value=False):
                blocked = self.client.get(url)
                self.assertEqual(blocked.status_code, 503)
                self.assertNotIn(b"example", blocked.content)

    def test_failure_never_sends_plaintext(self):
        for failure in (
            patch.object(drm, "is_feature_enabled", return_value=False),
            patch.object(drm, "_has_native_library", return_value=False),
            patch.object(drm, "_load_drm_module", return_value=None),
            patch.object(self.sdk, "encrypt_file_if_needed", return_value=True),  # 返回成功但文件未加密
            patch.object(self.sdk, "encrypt_file_if_needed", side_effect=RuntimeError("SDK failure")),
            patch.object(self.sdk, "is_drm_encrypted_file", side_effect=RuntimeError("SDK failure")),
        ):
            with failure:
                res = self.client.post("/api/system/files/encrypt", files={"file": ("a.csv", b"private-content")})
                self.assertEqual(res.status_code, 503)
                self.assertEqual(res.json()["errorCode"], "drm_download_failed")
                self.assertNotIn("content-disposition", res.headers)
                self.assertNotIn("x-vita-drm", res.headers)
                self.assertNotIn(b"private-content", res.content)
                self.assertNotIn(b"SDK failure", res.content)

    def test_attachment_preview_and_existing_ciphertext(self):
        path = self.root / "original.xlsx"
        path.write_bytes(b"source")
        record = SimpleNamespace(file_name="原件.xlsx")
        url = "/api/serum/titer/file/download?id=1"
        with patch.object(titer, "get_download_record", return_value=(record, path)):
            preview = self.client.get(url + "&preview=true", headers={"X-Vita-Preview": "1"})
            self.assertEqual(preview.content, b"source")
            self.assertEqual(preview.headers["content-disposition"], "inline")
            self.assertNotIn("x-vita-drm", preview.headers)
            self.assertEqual(self.client.get(url + "&preview=true").content, b"DRM:ecruos")
            self.assertEqual(path.read_bytes(), b"source")
            record.file_name = "原件.zip"
            archive = self.client.get(url + "&preview=true", headers={"X-Vita-Preview": "1"})
            self.assertEqual(archive.content, b"DRM:ecruos")
            path.write_bytes(b"DRM:existing")
            self.sdk.encrypt_file_if_needed.reset_mock()
            self.assertEqual(self.client.get(url).content, b"DRM:existing")
            self.sdk.encrypt_file_if_needed.assert_not_called()
            with patch.object(drm, "_load_drm_module", return_value=None):
                self.assertEqual(self.client.get(url).status_code, 503)
            self.assertEqual(path.read_bytes(), b"DRM:existing")

    def test_pdf_print_and_export(self):
        url = "/api/serum/export_scheme_pdf"
        with patch.object(scheme_export, "export_scheme_pdf_response", return_value=(BytesIO(b"pdf"), "方案.pdf")):
            self.assertEqual(self.client.post(url, json={"id": 1}).content, b"DRM:fdp")
            preview = self.client.post(url, json={"id": 1}, headers={"X-Vita-Preview": "1"})
            self.assertEqual(preview.headers["content-disposition"], "inline")
            self.assertEqual(preview.content, b"pdf")

    def test_cleanup_after_disconnect(self):
        path = self.root / "original.json"
        path.write_bytes(b"example")
        response = drm.encrypted_download(Mock(), path, path.name)

        async def receive():
            # 新版 Starlette 会同时监听接收端；本用例由发送端模拟断线。
            await asyncio.Event().wait()

        async def disconnect(_message):
            raise ConnectionError()

        with self.assertRaises(ConnectionError):
            asyncio.run(response({"type": "http", "method": "GET", "headers": []}, receive, disconnect))
        self.assertEqual(path.read_bytes(), b"example")
