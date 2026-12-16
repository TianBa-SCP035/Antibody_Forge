from __future__ import annotations

import importlib
import logging
import os
import shutil
import tempfile
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import Header
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from core.config import PROJECT_ROOT, get_settings
from core.errors import BusinessError
from modules.system.features import is_feature_enabled


DRM_FEATURE_CODE = "feature.drm_file_security"
PreviewHeader = Annotated[bool, Header(alias="X-Vita-Preview")]
IMAGE_PREVIEW_SUFFIXES = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg"}
PREVIEW_HEADERS = {"Cache-Control": "private, no-store", "Content-Disposition": "inline", "X-Content-Type-Options": "nosniff"}


class DownloadEncryptionError(BusinessError):
    status_code = 503

    def __init__(self) -> None:
        super().__init__("文件加密未完成，已停止下载，请联系管理员检查 DRM 配置或服务", error_code="drm_download_failed")


def office_still_encrypted(db: Session, file_path: str | Path) -> bool | None:
    """DRM 能判断时返回文件是否仍是密文。模块不可用时返回 None。"""

    runtime = _get_drm_runtime(db)
    if runtime is None:
        return None
    drm_module = _load_drm_module()
    if drm_module is None or not hasattr(drm_module, "is_drm_encrypted_file"):
        return None
    try:
        return bool(drm_module.is_drm_encrypted_file(Path(file_path), **runtime["sdk_kwargs"]))
    except Exception:
        logging.exception("DRM encrypted check failed: %s", file_path)
        return None


def decrypt_upload_file_if_available(
    db: Session,
    file_path: str | Path,
    decrypt_user_id: str | None = None,
) -> bool:
    """DRM 模块启用且可用时解密上传文件。

    解密成功返回 True，跳过或失败返回 False；失败只记日志，不阻断上传。
    """

    runtime = _get_drm_runtime(db)
    if runtime is None:
        return False

    drm_module = _load_drm_module()
    if drm_module is None:
        return False

    applicant_id = (decrypt_user_id or "").strip() or runtime["sdk_kwargs"]["user_id"]

    try:
        return bool(
            drm_module.decrypt_file_if_needed(
                Path(file_path),
                decrypt_user_id=applicant_id,
                **runtime["sdk_kwargs"],
            )
        )
    except Exception:
        logging.exception("DRM upload decrypt failed, upload continues: %s", file_path)
        return False


def _encrypt_download(db: Session, path: Path) -> None:
    runtime = _get_drm_runtime(db)
    if runtime is None:
        raise DownloadEncryptionError()
    drm_module = _load_drm_module()
    if drm_module is None:
        raise DownloadEncryptionError()
    sdk_kwargs = runtime["sdk_kwargs"]
    if drm_module.is_drm_encrypted_file(path, **sdk_kwargs) is True:
        return
    settings = get_settings()
    drm_module.encrypt_file_if_needed(
        path,
        owner_id=(settings.drm_encrypt_owner_id or "").strip() or settings.drm_user_id,
        secret_level_id=settings.drm_encrypt_secret_level_id,
        **sdk_kwargs,
    )
    if drm_module.is_drm_encrypted_file(path, **sdk_kwargs) is not True:
        raise DownloadEncryptionError()


class _TemporaryFileResponse(FileResponse):
    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            remove_temp_file(Path(self.path))


def encrypted_download(db: Session, source: bytes | Path, filename: str) -> Response:
    """所有附件只发送经 SDK 确认的密文。磁盘文件分块复制、发送，不修改原件。"""
    temp_path = None
    try:
        temp_dir = Path(get_settings().repository_root) / "tmp" / "drm_download"
        temp_dir.mkdir(parents=True, exist_ok=True)
        suffix = Path(filename).suffix
        if not suffix[1:].isalnum() or len(suffix) > 20:
            suffix = ".bin"
        with tempfile.NamedTemporaryFile(dir=temp_dir, suffix=suffix, delete=False) as temp:
            temp_path = Path(temp.name)
            if isinstance(source, bytes):
                temp.write(source)
            else:
                with Path(source).open("rb") as stream:
                    shutil.copyfileobj(stream, temp)
        _encrypt_download(db, temp_path)
        headers = {
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Vita-DRM": "encrypted",
        }
        if isinstance(source, bytes):
            return Response(temp_path.read_bytes(), media_type="application/octet-stream", headers=headers)
        response = _TemporaryFileResponse(temp_path, media_type="application/octet-stream", headers=headers)
        temp_path = None  # 响应接管清理，包括发送中途断开。
        return response
    except DownloadEncryptionError:
        logging.warning("DRM unavailable or ciphertext not confirmed; download blocked")
        raise
    except Exception:
        logging.exception("DRM encryption failed; download blocked")
        raise DownloadEncryptionError() from None
    finally:
        if temp_path is not None:
            remove_temp_file(temp_path)


def image_response(db: Session, path: Path, name: str, preview: bool) -> Response:
    if preview and Path(name).suffix.lower() in IMAGE_PREVIEW_SUFFIXES:
        return FileResponse(path, filename=name, headers=PREVIEW_HEADERS)
    return encrypted_download(db, path, name)


def remove_temp_file(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        logging.warning("Failed to remove DRM temp file: %s", path)


def _get_drm_runtime(db: Session) -> dict[str, Any] | None:
    settings = get_settings()
    if not is_feature_enabled(db, DRM_FEATURE_CODE):
        return None
    if not settings.drm_enabled:
        return None

    lib_dir = _resolve_lib_dir(settings.drm_lib_dir)
    if not _has_native_library(lib_dir):
        logging.warning("DRM 功能已开启，但未找到动态库，跳过: %s", lib_dir)
        return None

    if not _has_server_config(settings):
        logging.warning(
            "DRM 功能已开启，但环境变量未配置完整（需 DRM_SERVER_HOST/PORT/USER_ID/PASSWORD）"
        )
        return None

    return {
        "sdk_kwargs": {
            "lib_dir": lib_dir,
            "server_ssl": settings.drm_server_ssl,
            "server_host": settings.drm_server_host,
            "server_port": settings.drm_server_port,
            "user_id": settings.drm_user_id,
            "password": settings.drm_password,
            "config_path": settings.drm_config_path,
        },
    }


def _load_drm_module() -> Any | None:
    try:
        return importlib.import_module("integrations.drm")
    except Exception as exc:
        logging.warning("DRM module is not available: %s", exc)
        return None


def _resolve_lib_dir(configured: str) -> Path:
    if configured:
        path = Path(os.path.expandvars(configured)).expanduser()
        return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()
    return Path(__file__).resolve().parent / "drm" / "lib"


def _has_native_library(lib_dir: Path) -> bool:
    if not lib_dir.exists():
        return False
    if os.name == "nt":
        return (lib_dir / "DrmEdiC.dll").exists()
    return (lib_dir / "libdrmedi.so").exists() and (lib_dir / "libhttpcomm.so").exists()


def _has_server_config(settings: Any) -> bool:
    return bool(settings.drm_server_host and settings.drm_server_port and settings.drm_user_id and settings.drm_password)
