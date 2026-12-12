#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""收件箱对账：inbox 顶层只放「尚未开工」的源件。

身份只看 sha256，不看文件名。文件一旦被某工作区 ``source/`` 归档，inbox 副本
即视为已处理，应当当次移入 ``inbox/ignore/``；不删字节、不等交付。

用法：
    python3 docs/check_inbox.py          # 只报告；有已归档件留顶层 → 退出码 1
    python3 docs/check_inbox.py --apply  # 移入 inbox/ignore/（同名不覆盖）
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INBOX = ROOT / "inbox"
IGNORE = INBOX / "ignore"
WORKSPACES = ROOT / "workspaces"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def archive_index() -> dict[str, str]:
    """sha256 → slug，取自各工作区 source/ 的实际字节。"""
    index: dict[str, str] = {}
    for path in sorted(WORKSPACES.glob("*/source/*")):
        if path.is_file():
            index.setdefault(sha256(path), path.parent.parent.name)
    return index


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="把已归档件移入 inbox/ignore/")
    args = parser.parse_args()
    if not INBOX.is_dir():
        print("没有 inbox/ 目录")
        return 0

    index = archive_index()
    pending = [path for path in sorted(INBOX.iterdir()) if path.is_file()]
    actionable: list[tuple[Path, str]] = []
    fresh: list[Path] = []
    for path in pending:
        slug = index.get(sha256(path))
        if slug:
            actionable.append((path, slug))
        else:
            fresh.append(path)

    print(f"inbox 顶层 {len(pending)} 件；已归档工作区源件索引 {len(index)} 个")
    for path in fresh:
        print(f"  未开工  {path.name}")
    for path, slug in actionable:
        print(f"  已归档  {path.name} → {slug}（应移入 inbox/ignore/）")

    if args.apply and actionable:
        IGNORE.mkdir(parents=True, exist_ok=True)
        for path, slug in actionable:
            target = IGNORE / path.name
            counter = 1
            while target.exists():
                target = IGNORE / f"{path.stem} (dup {slug} {counter}){path.suffix}"
                counter += 1
            shutil.move(str(path), str(target))
            print(f"  已移动  {path.name} → {target.relative_to(ROOT)}")
        actionable = []

    if actionable:
        print("❌ 有已归档源件仍留在 inbox 顶层（inbox 只放未开工件）")
        return 1
    print("✅ inbox 顶层无已归档源件")
    return 0


if __name__ == "__main__":
    sys.exit(main())
