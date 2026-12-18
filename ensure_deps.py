"""Fill missing Python / frontend packages listed in lockfiles. Used by start_dev.sh/.bat."""

from __future__ import annotations

import hashlib
import importlib.metadata as metadata
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REQUIREMENTS = ROOT / "bbctg_vita_server" / "requirements.txt"
WEB_ROOT = ROOT / "bbctg_vita_web"
WEB_APP = WEB_ROOT / "apps" / "antibody_vita"
PNPM_LOCK = WEB_ROOT / "pnpm-lock.yaml"
NODE_MODULES = WEB_ROOT / "node_modules"
LOCK_STAMP = NODE_MODULES / ".antibody-forge-pnpm-lock.sha256"


def _requirement_specs() -> list[tuple[str, str]]:
    specs: list[tuple[str, str]] = []
    for raw in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        name = line.split(";", 1)[0].strip().split("[", 1)[0]
        for sep in ("===", "==", ">=", "<=", "!=", "~=", ">", "<"):
            if sep in name:
                name = name.split(sep, 1)[0]
                break
        name = name.strip()
        if name:
            specs.append((name, line))
    return specs


def _missing_python_specs() -> list[str]:
    missing: list[str] = []
    for name, spec in _requirement_specs():
        try:
            metadata.version(name)
        except metadata.PackageNotFoundError:
            missing.append(spec)
    return missing


def _ensure_python() -> None:
    missing = _missing_python_specs()
    if not missing:
        print("Python packages OK")
        return
    print("Installing missing Python packages: " + ", ".join(missing))
    subprocess.run(
        [sys.executable, "-m", "pip", "install", *missing],
        check=True,
    )


def _lock_fingerprint() -> str:
    return hashlib.sha256(PNPM_LOCK.read_bytes()).hexdigest()


def _frontend_ready() -> bool:
    def local_file(path: Path) -> bool:
        target = path.resolve(strict=True)
        return target.is_relative_to(WEB_ROOT) and target.is_file()

    try:
        for project in (WEB_ROOT, WEB_APP):
            modules = project / "node_modules"
            if modules.resolve(strict=True) != modules:
                return False
            manifest = json.loads((project / "package.json").read_text(encoding="utf-8"))
            for name in {*manifest.get("dependencies", {}), *manifest.get("devDependencies", {})}:
                directory = (modules / name).resolve(strict=True)
                package = directory / "package.json"
                if not directory.is_relative_to(WEB_ROOT) or not local_file(package):
                    return False
                installed = json.loads(package.read_text(encoding="utf-8"))
                if not isinstance(installed, dict) or installed.get("name") != name:
                    return False
        shim = Path(".bin") / ("vite.cmd" if os.name == "nt" else "vite")
        app_shim = WEB_APP / "node_modules" / shim
        return (
            local_file(NODE_MODULES / "vite" / "bin" / "vite.js")
            and local_file(NODE_MODULES / shim)
            and os.access(NODE_MODULES / shim, os.X_OK)
            and (not os.path.lexists(app_shim) or (local_file(app_shim) and os.access(app_shim, os.X_OK)))
            and not LOCK_STAMP.is_symlink()
        )
    except (OSError, RuntimeError, ValueError):
        return False


def _workspace_modules() -> list[Path]:
    # pnpm installs the whole workspace. Stop at package roots, never walk node_modules.
    modules = [NODE_MODULES]
    pending = [WEB_ROOT / group for group in ("apps", "internal", "packages", "scripts")]
    while pending:
        project = pending.pop()
        if project.resolve() != project:
            raise RuntimeError("Refusing to install through a linked workspace directory")
        if (project / "package.json").is_file():
            modules.append(project / "node_modules")
        elif project.is_dir():
            pending.extend(p for p in project.iterdir() if p.name != "node_modules" and p.is_dir())
    return modules


def _install_frontend(pnpm: str, fingerprint: str) -> None:
    # Rename the entries themselves (including dangling links), never their targets.
    directories = _workspace_modules()
    backup = Path(tempfile.mkdtemp(prefix=".pnpm-repair-", dir=WEB_ROOT))
    moved: list[tuple[Path, Path]] = []
    try:
        for index, modules in enumerate(directories):
            old = backup / str(index)
            if os.path.lexists(modules):
                modules.rename(old)
            moved.append((modules, old))
        subprocess.run(
            [pnpm, "install", "--frozen-lockfile", "--prefer-offline"],
            cwd=WEB_ROOT, check=True,
        )
        if not _frontend_ready():
            raise RuntimeError("Frontend dependencies missing or outside this workspace after pnpm install")
        LOCK_STAMP.write_text(fingerprint + "\n", encoding="utf-8")
    except BaseException:
        for modules, old in reversed(moved):
            if os.path.lexists(modules):
                modules.rename(backup / f"failed-{old.name}")
            if os.path.lexists(old):
                old.rename(modules)
        shutil.rmtree(backup)
        raise
    shutil.rmtree(backup)


def _ensure_frontend() -> None:
    pnpm = shutil.which("pnpm")
    if not pnpm:
        raise FileNotFoundError("pnpm not found on PATH")

    if WEB_ROOT.resolve() != WEB_ROOT or WEB_APP.resolve() != WEB_APP:
        raise RuntimeError("Refusing to install through a linked frontend directory")
    fingerprint = _lock_fingerprint()
    if (
        _frontend_ready()
        and LOCK_STAMP.is_file()
        and LOCK_STAMP.read_text(encoding="utf-8").strip() == fingerprint
    ):
        print("Frontend packages OK")
        return

    print("Installing frontend packages from pnpm-lock.yaml")
    _install_frontend(pnpm, fingerprint)


def main() -> int:
    _ensure_python()
    _ensure_frontend()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
    except subprocess.CalledProcessError as exc:
        print(f"Dependency install failed with exit code {exc.returncode}", file=sys.stderr)
        raise SystemExit(exc.returncode) from exc
