"""Atomic publication, including deliberate I/O faults and races in tmp_path only."""

import os
import stat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest
from xborder import export_publish as publisher
from xborder.export import ExportError
from xborder.export_publish import publish_package

from tests.test_export_artifacts import package_args, read_package, reject


@pytest.fixture
def old(tmp_path):
    path = tmp_path / "old"
    path.mkdir()
    original = {name: b"old\r\n" + name.encode() for name in ("envelope.json", "bundle.json", "report.md")}
    for name, data in original.items():
        (path / name).write_bytes(data)
    yield path
    assert {p.name: p.read_bytes() for p in path.iterdir()} == original


def test_new_package_only(tmp_path, old, monkeypatch):
    monkeypatch.chdir(tmp_path)
    args = package_args(Path("new-1_A"))
    args["out_path"] = str(tmp_path / args["out_path"])
    result = publish_package(**args)
    target = tmp_path / "new-1_A"
    assert set(tmp_path.iterdir()) == {old, target}
    assert Path(result["package_dir"]) == target
    assert read_package(target, args) == args["envelope"]


@pytest.mark.parametrize("kind", ["empty", "old", "file", "case"])
def test_existing_target_untouched(tmp_path, old, kind):
    target = tmp_path / kind
    if kind == "empty":
        target.mkdir()
    elif kind == "file":
        target.write_bytes(b"existing")
    elif kind == "case":
        target = tmp_path / "OLD"
    before = set(tmp_path.iterdir())
    reject(package_args(target), "invalid_path")
    assert set(tmp_path.iterdir()) == before
    if kind == "file":
        assert target.read_bytes() == b"existing"
    if kind == "empty":
        assert not list(target.iterdir())


@pytest.mark.parametrize("name", ["bad name", "a.b", "中文"])
def test_local_package_name_is_not_an_artifact_reference(tmp_path, name):
    target = tmp_path / name
    args = package_args(target)
    result = publish_package(**args)
    assert Path(result["package_dir"]) == target
    assert list(tmp_path.iterdir()) == [target]
    assert read_package(target, args) == args["envelope"]


@pytest.mark.parametrize("name", [
    "NUL", "con", "com1", "LPT9", "a.", "a ", "CON.txt", "nul .txt", "lpt2.tar.gz",
    "COM¹.log", "conout$", "a\tb", "a\x7fb", "a\x00b", "a:b", "bad*name",
])
def test_bad_package_name(tmp_path, name):
    reject(package_args(tmp_path / name), "invalid_path")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("name", ["", ".", ".."])
def test_package_component_before_path_normalization(tmp_path, name):
    args = package_args(tmp_path / "unused")
    for key, file in (("json_path", "envelope.json"), ("out_path", "report.md")):
        args[key] = f"{tmp_path}/unused/{name}/{file}"
    reject(args, "invalid_path")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("path", [
    "other/report.md", "New/report.md", "new/Report.md", "new/other.md", "new/../other/report.md",
])
def test_paths_must_name_one_new_package(tmp_path, path):
    args = package_args(tmp_path / "new")
    args["out_path"] = tmp_path / path
    reject(args, "invalid_path")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("relative", ["sub/../new", "new/../new", "./sub/./../new"])
def test_local_dot_segments_use_the_same_normalized_target(tmp_path, monkeypatch, relative):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "sub").mkdir()
    target = tmp_path / "new"
    args = package_args(target)
    args["json_path"] = f"{relative}/envelope.json"
    args["out_path"] = tmp_path / "new/../new/report.md"
    assert Path(publish_package(**args)["package_dir"]) == target
    assert read_package(target, args) == args["envelope"]
    reject(args, "invalid_path")
    assert read_package(target, args) == args["envelope"]


def test_missing_parent_and_wrong_envelope_filename(tmp_path):
    reject(package_args(tmp_path / "missing" / "new"), "invalid_path")
    args = package_args(tmp_path / "new")
    args["json_path"] = tmp_path / "new" / "Envelope.json"
    reject(args, "invalid_path")
    assert not list(tmp_path.iterdir())


def make_link(link, old):
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(old), str(link))
    else:
        link.symlink_to(old, target_is_directory=True)


def remove_link(link):
    if os.name == "nt":
        link.rmdir()
    else:
        link.unlink()


def test_link_target_and_ancestor(tmp_path, old):
    link = tmp_path / "redirect"
    make_link(link, old)
    try:
        reject(package_args(link), "invalid_path")
        reject(package_args(link / "new"), "invalid_path")
        reject(package_args(link / ".." / "new"), "invalid_path")
        reject(package_args(tmp_path / "unused/../redirect/new"), "invalid_path")
        reject(package_args(tmp_path / "unused/../redirect/../new"), "invalid_path")
        assert link.samefile(old)
        assert set(tmp_path.iterdir()) == {link, old}
    finally:
        remove_link(link)


def test_symlink_mode_alone_rejects_ancestor(tmp_path, old, monkeypatch):
    # Exercise S_IFLNK even on Windows without requiring CreateSymbolicLink privilege.
    lstat = Path.lstat

    def inject_symlink(path):
        if path == old:
            return os.stat_result((stat.S_IFLNK, *lstat(path)[1:]))
        return lstat(path)

    monkeypatch.setattr(Path, "lstat", inject_symlink)
    reject(package_args(old / "new"), "invalid_path")


def test_redirect_during_validation_cannot_receive_a_package(tmp_path, old, monkeypatch):
    parent = tmp_path / "parent"
    parent.mkdir()
    prepare = publisher._prepare

    def redirect(*args):
        result = prepare(*args)
        parent.rmdir()
        make_link(parent, old)
        return result

    monkeypatch.setattr(publisher, "_prepare", redirect)
    try:
        reject(package_args(parent / "new"), "write_error")
        assert parent.samefile(old)
    finally:
        remove_link(parent)


@pytest.mark.parametrize("position", [1, 2, 3])
def test_partial_write_is_private_and_cleaned(tmp_path, old, monkeypatch, position):
    target = tmp_path / "new"
    write = publisher._write
    seen = []

    def fail(path, data):
        assert path.parent.parent == tmp_path and not target.exists()
        seen.append(path.name)
        if len(seen) == position:
            write(path, data[:15])
            raise OSError("injected write failure")
        write(path, data)

    monkeypatch.setattr(publisher, "_write", fail)
    reject(package_args(target), "write_error")
    assert len(seen) == position and list(tmp_path.iterdir()) == [old]


@pytest.mark.parametrize("file", ["report.md", "bundle.json", "envelope.json"])
def test_readback_detects_corruption(tmp_path, old, monkeypatch, file):
    write = publisher._write

    def corrupt(path, data):
        write(path, data + b" " if path.name == file else data)

    monkeypatch.setattr(publisher, "_write", corrupt)
    reject(package_args(tmp_path / "new"), "write_error")
    assert list(tmp_path.iterdir()) == [old]


@pytest.mark.parametrize("exception", [OSError, KeyboardInterrupt])
def test_failure_before_rename(tmp_path, old, monkeypatch, exception):
    target = tmp_path / "new"
    args = package_args(target)
    observed = []

    def fail(stage, destination):
        observed.append((stage, destination))
        raise exception("injected interruption")

    monkeypatch.setattr(publisher, "_rename_exclusive", fail)
    if exception is KeyboardInterrupt:
        with pytest.raises(KeyboardInterrupt):
            publish_package(**args)
    else:
        reject(args, "publish_error")
    assert len(observed) == 1
    stage, destination = observed[0]
    assert destination == target and stage.name.startswith(".xborder-")
    assert list(tmp_path.iterdir()) == [old]


def test_empty_directory_created_after_last_check_is_not_replaced(tmp_path, old, monkeypatch):
    rename = publisher._rename_exclusive
    target = tmp_path / "new"

    def race(stage, destination):
        destination.mkdir()
        rename(stage, destination)

    monkeypatch.setattr(publisher, "_rename_exclusive", race)
    reject(package_args(target), "publish_error")
    assert set(tmp_path.iterdir()) == {old, target}
    assert not list(target.iterdir())


def test_concurrent_rename_has_one_complete_winner(tmp_path, old, monkeypatch):
    target = tmp_path / "new"
    rename = publisher._rename_exclusive
    ready = Barrier(2, timeout=30)

    def synchronized(stage, destination):
        ready.wait()  # Both publishers have finished readback and their final existence check.
        rename(stage, destination)

    def run(args):
        try:
            return publish_package(**args)
        except ExportError as exc:
            return exc

    monkeypatch.setattr(publisher, "_rename_exclusive", synchronized)
    cases = [package_args(target, product) for product in ("stock", "reit")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, cases))
    winners = [i for i, result in enumerate(results) if isinstance(result, dict)]
    assert len(winners) == 1
    winner = winners[0]
    loser = results[1 - winner]
    assert (loser.status, loser.error_code) == ("error", "publish_error")
    assert Path(results[winner]["package_dir"]) == target
    assert set(tmp_path.iterdir()) == {target, old}
    assert read_package(target, cases[winner]) == cases[winner]["envelope"]
