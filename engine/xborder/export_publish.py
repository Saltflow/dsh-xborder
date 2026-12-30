"""Validate and publish a single three-file XBorder package without replacement."""

import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

from . import export_contract
from .export import ExportError, _require, _same_json, project_envelope, sha256

_DEVICE = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", re.I)
_INVALID_NAME = re.compile(r'[\x00-\x1f\x7f-\x9f<>:"/\\|?*]')
_FILES = ("report.md", "bundle.json", "envelope.json")


def _invalid_path(message):
    raise ExportError("error", "invalid_path", message)


def _link(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _destination(path, filename):
    text = os.fspath(path)
    if not isinstance(text, str) or text.replace("\\", "/").startswith("//") or not text.endswith(filename):
        _invalid_path(f"需要本机文件路径 {filename}")
    # Check the local package component before Path collapses empty and dot segments.
    parts = text.replace("\\", "/").rsplit("/", 2)
    if len(parts) < 2 or parts[-2] in ("", ".", ".."):
        _invalid_path("需指定新的本机包目录")
    file = Path(text)
    if file.name != filename or (file.anchor and not file.is_absolute()):
        _invalid_path(f"非法输出路径 {text}")
    local = Path.cwd() / file.parent
    if ".." in local.parts:
        # Reject existing redirects even in segments cancelled by a later '..'.
        for ancestor in reversed(local.parents):
            if ancestor.name == "..":
                continue
            try:
                info = Path(os.path.normpath(ancestor)).lstat()
            except FileNotFoundError:
                continue  # The normalized destination still requires every parent.
            if _link(info) or not stat.S_ISDIR(info.st_mode):
                _invalid_path(f"父路径必须是非链接目录 {ancestor}")
    target = Path(os.path.normpath(local))
    name = target.name
    if (not name or name.endswith((".", " ")) or _INVALID_NAME.search(name)
            or _DEVICE.fullmatch(name.partition(".")[0].rstrip(" "))):
        _invalid_path(f"非法包目录名 {target.name!r}")
    _check_parents(target)
    return target


def _check_parents(target):
    for parent in reversed(target.parents):
        info = parent.lstat()
        if _link(info) or not stat.S_ISDIR(info.st_mode):
            raise OSError(f"父路径必须是已有的非链接目录 {parent}")


def _check_free(target):
    # Listing also catches dangling links and case collisions on case-sensitive volumes.
    with os.scandir(target.parent) as entries:
        if any(e.name.casefold() == target.name.casefold() for e in entries):
            raise FileExistsError(f"目标已存在或名称冲突 {target}")


def package_target(json_path, out_path):
    """Preflight only. The final rename must independently enforce no replacement."""
    try:
        target = _destination(json_path, "envelope.json")
        report = _destination(out_path, "report.md")
        if target.name != report.name or not target.parent.samefile(report.parent):
            _invalid_path("快照与报告必须在同一个新包目录")
        _check_free(target)
        return target
    except (TypeError, ValueError, OSError) as exc:
        _invalid_path(f"无法使用包路径 {exc}")


def _prepare(envelope, markdown, raw):
    _require(isinstance(markdown, bytes) and isinstance(raw, bytes), "报告和原件须为字节")
    report = markdown.replace(b"\r\n", b"\n")
    _require(b"\r" not in report, "报告含非法换行")
    artifacts = envelope["artifacts"]
    md, bundle = artifacts["markdown"], artifacts["raw"]
    if md["path"] != "report.md" or bundle["path"] != "bundle.json":
        _invalid_path("包内引用仅允许 report.md 和 bundle.json")
    _require(sha256(report) == md["sha256"], "report.md 摘要不符")
    _require(sha256(raw) == bundle["sha256"], "bundle.json 摘要不符")
    sections = md["sections"]
    _require(isinstance(sections, dict) and all(
        isinstance(key, str) and key and type(line) is int and line > 0
        for key, line in sections.items()), "章节索引结构无效")

    # Reproject from the supplied original without fetching data or rerunning models.
    from .export_reference import SCHEMA, project_reference
    from .export_fund import SCHEMA as FUND_SCHEMA, project_fund

    from .export_grid import SCHEMA as GRID, project_grid
    project = {SCHEMA: project_reference, FUND_SCHEMA: project_fund, GRID: project_grid}.get(envelope.get("schema"))
    if project:
        expected = project(raw, report)
        _require(_same_json(expected, envelope), "快照与原件或报告标题索引不一致")
        snapshot = json.dumps(expected, ensure_ascii=False, sort_keys=True, allow_nan=False)
        return {"report.md": report, "bundle.json": raw, "envelope.json": snapshot.encode("utf-8")}, []

    expected = project_envelope(
        json.loads(raw.decode("utf-8")), markdown=report, raw_bytes=raw,
        markdown_path="report.md", raw_path="bundle.json",
        producer_version=envelope["producer_version"],
    )
    index = expected["artifacts"]["markdown"]["sections"]
    expected["artifacts"]["markdown"]["sections"] = sections.copy()
    _require(_same_json(expected, envelope), "快照与原件投影不一致")
    warnings = []
    if not index or index != sections:
        reason = "标题缺失、为空或重复" if not index else "索引与报告标题或行号不符"
        warnings.append(f"章节定位不可用，请打开完整报告（{reason}）")
        expected["artifacts"]["markdown"]["sections"] = {}
        error = next(export_contract.export_validator(expected["schema"]).iter_errors(expected), None)
        if error:
            raise ExportError("error", "validation_error", f"{error.json_path}: {error.message}")
    snapshot = json.dumps(expected, ensure_ascii=False, sort_keys=True, allow_nan=False)
    return {"report.md": report, "bundle.json": raw, "envelope.json": snapshot.encode("utf-8")}, warnings


def _rename_exclusive(stage, target):
    if os.name == "nt":
        # Windows os.rename uses MoveFileExW without MOVEFILE_REPLACE_EXISTING.
        os.rename(stage, target)
        return
    if sys.platform == "linux":
        import ctypes

        rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
        if rename is not None:
            at_fdcwd, noreplace = -100, 1
            if rename(at_fdcwd, os.fsencode(stage), at_fdcwd, os.fsencode(target), noreplace):
                err = ctypes.get_errno()
                raise OSError(err, os.strerror(err), str(target))
            return
    raise OSError("当前平台无法保证原子且不覆盖的目录改名")


def _write(path, data):
    with path.open("xb") as stream:
        if stream.write(data) != len(data):
            raise OSError(f"{path.name} 写入不完整")


def _verify(stage, files):
    if {entry.name for entry in stage.iterdir()} != set(_FILES):
        raise OSError("暂存文件清单不符")
    for name, data in files.items():
        path = stage / name
        info = path.lstat()
        if _link(info) or not stat.S_ISREG(info.st_mode) or path.read_bytes() != data:
            raise OSError(f"{name} 回读不符")


def _owned(stage, identity):
    info = stage.lstat()
    if _link(info) or not os.path.samestat(info, identity):
        raise OSError("暂存目录被替换")


def _cleanup(stage, identity):
    # Never follow a replacement link or recursively remove unexpected contents.
    _owned(stage, identity)
    for name in _FILES:
        (stage / name).unlink(missing_ok=True)
    stage.rmdir()


def publish_package(envelope, *, markdown: bytes, raw: bytes, json_path, out_path) -> dict:
    """Publish at the requested destination or raise ExportError before success."""
    target = package_target(json_path, out_path)
    try:
        files, warnings = _prepare(envelope, markdown, raw)
    except RuntimeError as exc:
        code = "dependency_error" if "requires" in str(exc) else "validation_error"
        raise ExportError("error", code, str(exc)) from exc
    except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError) as exc:
        raise ExportError("error", "validation_error", f"产物无效或缺失字段 {exc}") from exc

    stage = identity = None
    code = "write_error"
    try:
        _check_parents(target)
        # Only the requested destination and a published receipt identify a finished package.
        stage = Path(tempfile.mkdtemp(prefix=".xborder-", dir=target.parent))
        identity = stage.lstat()
        for name, data in files.items():
            _owned(stage, identity)
            _write(stage / name, data)
        _owned(stage, identity)
        _verify(stage, files)
        code = "publish_error"
        _check_parents(target)
        _owned(stage, identity)
        _check_free(target)
        _rename_exclusive(stage, target)
    except BaseException as exc:
        detail = str(exc)
        if identity is not None:
            try:
                _cleanup(stage, identity)
            except OSError as cleanup_error:
                detail += f"；暂存目录未清理 {stage}：{cleanup_error}"
        if not isinstance(exc, Exception):
            raise
        raise ExportError("error", code, detail) from exc
    return {"package_dir": str(target), "warnings": warnings,
            "envelope_sha256": sha256(files["envelope.json"])}
