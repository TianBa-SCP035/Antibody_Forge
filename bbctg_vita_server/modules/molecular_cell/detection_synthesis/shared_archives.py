"""只展开检测单清单内的测序包。目录与文件名来自包内，磁盘写入由应用控制。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
import zipfile

from utils.uploads import contained_path

SUFFIXES = {".rar", ".zip"}
MAX_DEPTH = 5
MAX_ENTRIES = 6000
MAX_FILES = 3000
MAX_BYTES = 500 * 1024 * 1024
CHUNK = 1024 * 1024


@dataclass
class Budget:
    entries: int = 0
    files: int = 0
    size: int = 0

    def entry(self):
        self.entries += 1
        if self.entries > MAX_ENTRIES:
            raise ValueError("共享解包累计条目超过 6000 项")

    def reserve(self, size):
        self.files += 1
        if self.files > MAX_FILES:
            raise ValueError("共享解包累计文件超过 3000 个")
        if size < 0 or self.size + size > MAX_BYTES:
            raise ValueError("共享解包累计大小超过 500 MB")


def _zip_members(path, budget):
    from .shared_mirror import decode_zip_filename

    with zipfile.ZipFile(path) as source:
        for item in source.infolist():
            budget.entry()
            if stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise ValueError("不支持压缩包中的链接或特殊文件")
            if item.is_dir():
                continue
            if item.flag_bits & 1 or item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise ValueError("请使用未加密的普通 ZIP")
            with source.open(item) as stream:
                yield decode_zip_filename(item), item.file_size, iter(lambda: stream.read(CHUNK), b"")


def _rar_members(path, budget):
    # 不调用解压命令，不按压缩包提供的文件属性落盘。
    import libarchive

    with path.open("rb") as stream:
        magic = stream.read(8)
        if not magic.startswith((b"Rar!\x1a\x07\x00", b"Rar!\x1a\x07\x01\x00")):
            raise ValueError("无效 RAR 文件")
    fmt = "rar" if magic[6] == 0 else "rar5"
    with libarchive.file_reader(str(path), format_name=fmt, filter_name="none") as source:
        for item in source:
            budget.entry()
            if item.issym or item.islnk or not (item.isdir or item.isreg):
                raise ValueError("不支持 RAR 中的链接或特殊文件")
            if item.isdir:
                continue
            name = item.pathname
            if isinstance(name, bytes):
                name = name.decode("gb18030")
            yield name, item.size, item.get_blocks(block_size=CHUNK)


def expand(path, dest, prepare, budget, *, depth=1):
    """递归写入临时工作区。通过全部检查后由调用方发布。"""
    from .shared_mirror import _skip_archive_entry, _unique_rel_posix

    if depth > MAX_DEPTH:
        raise ValueError("共享解包嵌套层级过多")
    source = _rar_members if path.suffix.lower() == ".rar" else _zip_members
    nested = []
    used = set()
    for name, size, chunks in source(path, budget):
        raw = name.replace(chr(92), "/")
        parts = PurePosixPath(raw).parts
        if not parts or raw.startswith("/") or ".." in parts or ":" in parts[0] or len(parts) > 64:
            raise ValueError("压缩包里的路径不合法")
        if _skip_archive_entry(raw):
            continue
        budget.reserve(size)
        rel = _unique_rel_posix(list(parts), used)
        target = contained_path(dest, rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as output:
            for block in chunks:
                budget.size += len(block)
                if budget.size > MAX_BYTES:
                    raise ValueError("共享解包累计大小超过 500 MB")
                output.write(block)
            if output.tell() != size:
                raise ValueError("压缩包成员不完整")
        prepare(target)
        if target.suffix.lower() in SUFFIXES:
            nested.append(target)
    for child in nested:
        folder = available_folder(child)
        expand(child, folder, prepare, budget, depth=depth + 1)


def available_folder(source):
    from .shared_mirror import clean_dir_segment

    base = clean_dir_segment(source.stem, max_len=100) or "archive"
    candidate = source.parent / base
    n = 1
    while candidate.exists() or candidate.is_symlink():
        n += 1
        candidate = source.parent / f"{base}_{n}"
    return candidate

PREFIX = "expanded:"


def expand_tracked(root, originals, previous, prepare, *, force=False):
    """只处理清单中列出的原始包。共享目录中人工放入的其他文件保持原状。"""
    result = {}
    pending = {}
    budgets = {}
    for key, rel in originals.items():
        if Path(rel).suffix.lower() not in SUFFIXES:
            continue
        prefix = f"{PREFIX}{key}/"
        cached = {k: v for k, v in previous.items() if k.startswith(prefix)}
        if not force and previous.get(key) == rel and cached and all(
            contained_path(root, v).is_file() for v in cached.values()
        ):
            result.update(cached)
            continue
        pending[key] = rel

    if not pending:
        return result

    with tempfile.TemporaryDirectory(prefix="vita-expand-") as tmp:
        staged = []
        for index, (key, rel) in enumerate(pending.items()):
            src = contained_path(root, rel)
            # 外层 ZIP 已拆成单文件，同一外层目录内的所有嵌套包共用配额。
            group = PurePosixPath(rel).parts[0]
            work = Path(tmp) / str(index)
            expand(src, work, prepare, budgets.setdefault(group, Budget()))
            staged.append((key, src, work))

        created = []
        try:
            for key, src, work in staged:
                if not work.exists():
                    continue
                folder = available_folder(src)
                folder.mkdir()
                created.append(folder)
                for path in work.rglob("*"):
                    if not path.is_file():
                        continue
                    relative = path.relative_to(work)
                    dest = contained_path(folder, relative)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with path.open("rb") as reader, dest.open("xb") as writer:
                        shutil.copyfileobj(reader, writer, CHUNK)
                    result[f"{PREFIX}{key}/{relative.as_posix()}"] = dest.relative_to(root.resolve()).as_posix()
        except Exception:
            for folder in created:
                shutil.rmtree(folder, ignore_errors=True)
            raise
    return result
