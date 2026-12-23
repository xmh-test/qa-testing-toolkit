#!/usr/bin/env python3
"""Read-only module discovery using ACM's directory and batch rules."""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys

sys.dont_write_bytecode = True
from test_case_contract import require, valid_platforms
from case_v4 import is_v3, json_file, read_v4
from check_case_links import folder_identity, material_paths


def timestamp(path):
    pattern = r"(?<!\d)(\d{4})[-_]?(\d{2})[-_]?(\d{2})(?:[T_ -]?(\d{2})[:_-]?(\d{2})[:_-]?(\d{2}))?(?!\d)"
    matches = list(re.finditer(pattern, PurePosixPath(path).stem))
    if len(matches) == 1:
        try:
            return datetime(*(int(v or 0) for v in matches[0].groups()))
        except ValueError:
            pass
    return None


def select(paths):
    if len(paths) == 1:
        return paths[0]
    stamps = [timestamp(p) for p in paths]
    if (all(stamps) and len({PurePosixPath(p).parent for p in paths}) == 1
            and stamps.count(max(stamps)) == 1):
        return paths[stamps.index(max(stamps))]
    return None


def discover(root, project=None, module=None, platform=None, *, legacy_batches=False):
    """Locate a unique input before filtering by platform. Never fold a broken V4 into V3."""
    root = Path(root).resolve(strict=True)
    require(root.is_dir(), "根目录无效")
    groups, errors = defaultdict(list), []
    def fail(exc):
        raise exc
    for directory, dirs, files in os.walk(root, onerror=fail):
        base = Path(directory)
        dirs[:] = sorted(d for d in dirs if d.lower() != ".git" and not (base / d).is_symlink()
                         and not (base / d / ".git").exists()
                         and not (d == "cases" and "module.json" in files))
        for name in sorted(files):
            p = base / name
            if p.suffix.lower() != ".json":
                continue
            rel = p.relative_to(root).as_posix()
            program, mod = folder_identity(rel)
            if (project and program != project) or (module and mod != module):
                continue
            location = (program, mod)
            doc = None
            try:
                doc = json_file(p)
                if is_v3(doc):
                    meta = doc.get("metadata")
                    require(isinstance(meta, dict), "需要 metadata")
                    target = meta.get("platform")
                    require(valid_platforms(target), "平台无效")
                    groups[location].append((rel, target, meta))
                elif name == "module.json":
                    groups[location].append((rel, None, None))
                elif name == "cases.json":
                    require(False, "需要 V3 用例对象")
            except (OSError, ValueError) as exc:
                if name in ("module.json", "cases.json") or is_v3(doc):
                    errors.append({"path": rel, "error": str(exc)})
                    if name == "module.json":
                        groups[location].append((rel, None, None))

    rows = []
    for (program, mod), docs in sorted(groups.items()):
        grouped = defaultdict(dict)
        legacy = legacy_batches and all(t is not None for _, t, _ in docs)
        for rel, target, meta in docs:
            grouped[target if legacy else None][rel] = (target, meta)
        for group, documents in grouped.items():
            paths = list(documents)
            current = select(paths) if legacy else paths[0] if len(paths) == 1 else None
            row = dict(project=program, module=mod, candidates=paths, current=current,
                       status="selected" if current else "ambiguous")
            if not current:
                errors.append(dict(path=paths[0], error=f"同模块存在多个入口：{paths}"))
                rows.append(row)
                continue
            target, meta = documents[current]
            try:
                if target is None:
                    data = read_v4(root / current, root)
                    union = data.report()["platforms"]
                    if platform and platform not in union:
                        continue
                    row.update(version="4.0", platforms=union, count=len(data.cases))
                    if data.module_code:
                        row.update(module_code=data.module_code, last_case_no=data.last_case_no)
                    linked, notes = data.linked, data.warnings
                else:
                    if platform and target != platform:
                        continue
                    row.update(version="3.0", platform=target)
                    linked, notes = material_paths(root, current, meta, [])
                row["materials"] = {k: v.relative_to(root).as_posix() for k, v in linked.items()}
                row["warnings"] = notes
            except (OSError, ValueError) as exc:
                row["status"] = "invalid_reference"
                errors.append({"path": current, "error": str(exc)})
            rows.append(row)
    return {"modules": rows, "errors": errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--legacy-batches", action="store_true", help="仅兼容旧批次工具，平台接入不使用")
    for key in ("project", "module", "platform"):
        parser.add_argument("--" + key)
    args = parser.parse_args()
    try:
        result = discover(**vars(args))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["errors"]) or not result["modules"]
               or any(not m["current"] for m in result["modules"]))


if __name__ == "__main__":
    raise SystemExit(main())
