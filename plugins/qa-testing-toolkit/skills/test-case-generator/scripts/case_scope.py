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
from test_case_contract import PLATFORMS, no_duplicate_keys, require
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


def discover(root, project=None, module=None, platform=None):
    root = Path(root).resolve(strict=True)
    require(root.is_dir(), "根目录无效")
    groups, errors = defaultdict(dict), []
    def onerror(exc):
        raise exc
    for directory, dirs, files in os.walk(root, onerror=onerror):
        base = Path(directory)
        dirs[:] = sorted(d for d in dirs if d.lower() != ".git"
                         and not (base/d).is_symlink() and not (base/d/".git").exists())
        for name in sorted(files):
            p = base / name
            if p.suffix.lower() != ".json" or p.is_symlink() or not p.is_file():
                continue
            rel = p.relative_to(root).as_posix()
            program, mod = folder_identity(rel)
            if (project and program != project) or (module and mod != module):
                continue
            try:
                doc = json.loads(p.read_text(encoding="utf-8"), object_pairs_hook=no_duplicate_keys)
                if not isinstance(doc, dict) or "cases" not in doc:
                    require(name != "cases.json", "缺少 cases")
                    continue
                meta = doc.get("metadata")
                require(doc.get("schema_version") == "3.0" and isinstance(doc["cases"], list)
                        and isinstance(meta, dict), "需要 V3 用例对象")
                target = meta.get("platform")
                require(isinstance(target, str) and set(target.split("|")) <= set(PLATFORMS)
                        and len(target.split("|")) == len(set(target.split("|"))), "平台无效")
                if not platform or target == platform:
                    groups[program, mod, target][rel] = meta
            except (OSError, ValueError) as exc:
                errors.append({"path": rel, "error": str(exc)})
    rows = []
    for (program, mod, target), documents in sorted(groups.items()):
        paths = list(documents)
        current = select(paths)
        row = dict(project=program, module=mod, platform=target, candidates=paths,
                   current=current, status="selected" if current else "ambiguous")
        if current:
            try:
                linked, notes = material_paths(root, current, documents[current], [])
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
