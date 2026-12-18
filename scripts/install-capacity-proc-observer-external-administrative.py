#!/usr/bin/python3
"""Closed successor installer for the external-administrative /proc observer."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import stat
from types import ModuleType
from typing import Any


INSTALLER = Path(__file__).resolve()
ENGINE = INSTALLER.with_name("install-capacity-proc-observer-builder-a838bd33.py")
ENGINE_SHA256 = "9c16c2183e744d039b1527f63661e5958d8509e984081993368db40400e0bb35"
SOURCE = INSTALLER.with_name("capacity-proc-observer.py")
SOURCE_SHA256 = "6c0f1945f206e2149db1c3ce16ef9aa25bbbbb28db0df82f8a450ea275d68b12"
PREDECESSOR_SHA256 = "13310318a4b7880cdce82d30e87e2c961a0a3e94096677ca510eeb1fb1cb1906"
TARGET_BASE = Path("/usr/local")
TARGET = TARGET_BASE / "libexec/re7online/capacity-proc-observer.py"
TEMPORARY = TARGET.with_name(".capacity-proc-observer.py.external-administrative.installing")
SUDOERS = Path("/etc/sudoers.d/re7online-capacity-proc-observer")
SUDOERS_SHA256 = "a19288231bba38b704692c44fea08c710747fca3c28faacc76423cf5bea13e26"
ROOT_UID = 0
ROOT_GID = 0


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def closed_regular(path: Path, expected: str | None, mode: int) -> tuple[bytes, os.stat_result]:
    before = path.lstat()
    if (path.is_symlink() or not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or
            (before.st_uid, before.st_gid) != (ROOT_UID, ROOT_GID) or
            stat.S_IMODE(before.st_mode) != mode):
        raise RuntimeError("IDENTITY:" + str(path))
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        opened = os.fstat(fd); chunks: list[bytes] = []
        while block := os.read(fd, 1024 * 1024):
            chunks.append(block)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    current = path.lstat()
    identity = lambda item: (item.st_dev, item.st_ino, item.st_mode, item.st_uid,
                             item.st_gid, item.st_size, item.st_mtime_ns,
                             item.st_ctime_ns, item.st_nlink)
    raw = b"".join(chunks)
    if (len({identity(item) for item in (before, opened, after, current)}) != 1 or
            (expected is not None and digest(raw) != expected)):
        raise RuntimeError("IDENTITY:" + str(path))
    return raw, current


def projection(path: Path, raw: bytes, info: os.stat_result) -> dict[str, Any]:
    return {"path": str(path), "sha256": digest(raw), "device": info.st_dev,
            "inode": info.st_ino, "uid": info.st_uid, "gid": info.st_gid,
            "mode": f"{stat.S_IMODE(info.st_mode):04o}"}


def load_engine():
    raw, _ = closed_regular(ENGINE, ENGINE_SHA256, 0o600)
    module = ModuleType("_closed_observer_installer_engine")
    module.__file__ = str(ENGINE)
    exec(compile(raw, str(ENGINE), "exec"), module.__dict__)
    return module


def install() -> dict[str, Any]:
    if (os.geteuid(), os.getegid()) != (ROOT_UID, ROOT_GID):
        raise RuntimeError("ROOT_REQUIRED")
    installer_raw, _ = closed_regular(INSTALLER, None, 0o600)
    source_raw, _ = closed_regular(SOURCE, SOURCE_SHA256, 0o600)
    _sudoers_raw, sudoers = closed_regular(SUDOERS, SUDOERS_SHA256, 0o440)
    try:
        target_raw, target_info = closed_regular(TARGET, SOURCE_SHA256, 0o500)
    except RuntimeError:
        target_raw, target_info = closed_regular(TARGET, PREDECESSOR_SHA256, 0o500)
    previous = projection(TARGET, target_raw, target_info)

    engine = load_engine()
    engine.INSTALLER = INSTALLER
    engine.SOURCE = SOURCE
    engine.SOURCE_SHA256 = SOURCE_SHA256
    engine.PREDECESSOR_SHA256 = PREDECESSOR_SHA256
    engine.INSTALLED_V5_PREDECESSOR_SHA256 = PREDECESSOR_SHA256
    engine.TARGET_BASE = TARGET_BASE
    engine.TARGET = TARGET
    engine.TEMPORARY = TEMPORARY
    engine.ROOT_UID = ROOT_UID
    engine.ROOT_GID = ROOT_GID
    result = engine.install()
    result.update({
        "kind": "EXTERNAL_ADMINISTRATIVE_PROC_OBSERVER_INSTALLATION",
        "installerSha256": digest(installer_raw),
        "engineSha256": ENGINE_SHA256,
        "previous": previous,
        "sudoers": projection(SUDOERS, _sudoers_raw, sudoers),
        "sudoersChanged": False,
    })
    if result["helper"]["sha256"] != digest(source_raw):
        raise RuntimeError("INSTALLED_HELPER_IDENTITY")
    return result


def main() -> None:
    os.write(1, canonical(install()))


if __name__ == "__main__":
    main()
