"""Isolated checks for the frontend installer; no network or real pnpm."""

import os
import subprocess
from unittest.mock import Mock

import pytest

import ensure_deps as deps


def _populate():
    vite = deps.NODE_MODULES / "vite"
    (vite / "bin").mkdir(parents=True)
    (vite / "package.json").write_text('{"name":"vite"}')
    (vite / "bin/vite.js").write_text("// vite")
    shim = deps.NODE_MODULES / ".bin" / ("vite.cmd" if os.name == "nt" else "vite")
    shim.parent.mkdir()
    shim.write_text("vite")
    shim.chmod(0o755)
    ui = deps.WEB_APP / "node_modules/@test/ui"
    ui.mkdir(parents=True)
    (ui / "package.json").write_text('{"name":"@test/ui"}')


@pytest.fixture
def installer(tmp_path, monkeypatch):
    web = tmp_path / "web"
    app = web / "apps/antibody_vita"
    app.mkdir(parents=True)
    monkeypatch.setattr(deps, "WEB_ROOT", web)
    monkeypatch.setattr(deps, "WEB_APP", app)
    monkeypatch.setattr(deps, "NODE_MODULES", web / "node_modules")
    monkeypatch.setattr(deps, "LOCK_STAMP", deps.NODE_MODULES / ".stamp")
    monkeypatch.setattr(deps, "PNPM_LOCK", web / "pnpm-lock.yaml")
    (web / "package.json").write_text('{"devDependencies":{"vite":"catalog:"}}')
    (app / "package.json").write_text('{"dependencies":{"@test/ui":"workspace:*"}}')
    deps.PNPM_LOCK.write_text("locked")
    _populate()
    deps.LOCK_STAMP.write_text(deps._lock_fingerprint())
    monkeypatch.setattr(deps.shutil, "which", lambda _: "pnpm")
    run = Mock()
    monkeypatch.setattr(deps.subprocess, "run", run)
    return run


@pytest.mark.parametrize("case", ["root", "app", "direct", "dangling", "vite", "lock"])
def test_repair_once_and_preserve_foreign_tree(installer, tmp_path, case):
    other = tmp_path / "foreign"
    if case in ("root", "app", "direct", "dangling"):
        path = {
            "root": deps.NODE_MODULES,
            "app": deps.WEB_APP / "node_modules",
            "direct": deps.WEB_APP / "node_modules/@test/ui",
            "dangling": deps.NODE_MODULES / "vite",
        }[case]
        path.rename(other)
        target = tmp_path / "gone" if case == "dangling" else other
        if os.name == "nt":
            subprocess.check_call(["cmd", "/c", "mklink", "/J", str(path), str(target)])
        else:
            path.symlink_to(target, target_is_directory=True)
    elif case == "vite":
        (deps.NODE_MODULES / "vite/bin/vite.js").unlink()
    else:
        deps.PNPM_LOCK.write_text("changed")
    before = {p: p.read_bytes() for p in other.rglob("*") if p.is_file()}

    def install(cmd, cwd, check):
        assert cmd == ["pnpm", "install", "--frozen-lockfile", "--prefer-offline"]
        assert cwd == deps.WEB_ROOT and check
        assert not any(os.path.lexists(p) for p in deps._workspace_modules())
        _populate()

    installer.side_effect = install
    deps._ensure_frontend()
    deps._ensure_frontend()
    installer.assert_called_once()
    assert deps.LOCK_STAMP.read_text().strip() == deps._lock_fingerprint()
    assert {p: p.read_bytes() for p in other.rglob("*") if p.is_file()} == before


@pytest.mark.parametrize("failed", [True, False])
def test_failed_install_or_incomplete_repair_restores_old_tree(installer, failed):
    old = deps.LOCK_STAMP.read_bytes()
    (deps.NODE_MODULES / "vite/bin/vite.js").unlink()

    def install(*args, **kwargs):
        deps.NODE_MODULES.mkdir()
        (deps.NODE_MODULES / "partial").touch()
        if failed:
            raise subprocess.CalledProcessError(1, "pnpm")

    installer.side_effect = install
    with pytest.raises(subprocess.CalledProcessError if failed else RuntimeError):
        deps._ensure_frontend()
    assert deps.LOCK_STAMP.read_bytes() == old
    assert (deps.WEB_APP / "node_modules/@test/ui/package.json").is_file()
    assert not (deps.NODE_MODULES / "partial").exists()
