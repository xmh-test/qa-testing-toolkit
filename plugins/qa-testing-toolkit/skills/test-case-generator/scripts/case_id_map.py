"""Strict, offline case-id-map/1 checks. Never hash a filtered UI projection."""
from __future__ import annotations

import hashlib
import json
from pathlib import PurePosixPath
import re

from case_numbers import case_id, valid_code
from case_v4 import FP, HISTORICAL_IDS, key, safe_name, sorted_rows
from test_case_contract import require

SCHEMA = "case-id-map/1"
COMMIT = re.compile("[0-9a-f]{40}")
DIGEST = re.compile("[0-9a-f]{64}")


def content_sha256(row):
    raw = {k: v for k, v in row.items() if k != "case_id"}
    return hashlib.sha256(json.dumps(raw, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def project_path(path):
    parts = PurePosixPath(path).parts
    require(len(parts) == 1 or len(parts) == 2 and re.fullmatch(r"(?:[0-9]+-)?test_cases", parts[0]),
            f"{path} 应为仓库内项目目录，可带用例根目录前缀")
    for part in parts:
        safe_name(part, "项目目录")
    return PurePosixPath(path)


def checked_path(value, cid, project, module):
    require(isinstance(value, str), "对照路径须为字符串")
    path = PurePosixPath(value)
    require(path.as_posix() == value and not path.is_absolute() and len(path.parts) >= 4,
            f"对照路径不规范 {value}")
    for part in path.parts[:-1]:
        safe_name(part, "对照路径")
    safe_name(cid, "用例 ID")
    require(path.name == cid + ".json", f"{value} 与 {cid} 文件名不一致")
    count = 2 if re.fullmatch(r"(?:[0-9]+-)?test_cases", path.parts[0]) else 1
    base = PurePosixPath(*path.parts[:count+1])
    require(base.parent.name == project and base.name == module
            and len(path.parts) >= count + 3 and path.parts[count+1] == "cases",
            f"项目或模块与对照路径不符 {value}")
    if len(path.parts) > count + 3:
        require(FP.fullmatch(path.parts[count+2].partition("_")[0]), f"功能点目录不规范 {value}")
    return base


def fields(obj, names):
    require(isinstance(obj, dict) and set(obj) == set(names.split()), f"对照对象应且仅应包含 {names}")


def validate_map(doc):
    fields(doc, "schema_version input_branch source_commit project modules")
    require(doc["schema_version"] == SCHEMA and doc["input_branch"] == "main", "对照版本错误或输入分支不匹配")
    require(isinstance(doc["source_commit"], str) and COMMIT.fullmatch(doc["source_commit"]),
            "source_commit 需要 40 位小写十六进制提交号")
    project = safe_name(doc["project"], "项目")
    require(isinstance(doc["modules"], list) and doc["modules"], "对照模块列表为空")
    codes, names, mapped, paths = {}, set(), set(), [set(), set()]
    project_dir = None
    for group in doc["modules"]:
        fields(group, "module module_code entries")
        name = safe_name(group["module"], "模块")
        code = valid_code(group["module_code"], name)
        require(key(name) not in names, f"对照中模块重名 {name}")
        names.add(key(name))
        require(code not in codes, f"{code} 编码冲突 {codes.get(code)} 与 {name}")
        codes[code] = name
        seen = set()
        require(isinstance(group["entries"], list) and group["entries"], f"{name} 对照缺少条目")
        for index, item in enumerate(group["entries"], 1):
            fields(item, "old_id new_id old_path new_path content_sha256")
            old, new = item["old_id"], item["new_id"]
            require(new == case_id(code, index), f"{name} 新编号顺序或格式不正确 {new}")
            digest = item["content_sha256"]
            require(isinstance(digest, str) and DIGEST.fullmatch(digest), f"{name}/{new} 摘要格式错误")
            for i, (field, cid) in enumerate((("old_path", old), ("new_path", new))):
                path = item[field]
                base = checked_path(path, cid, project, name)
                project_dir = project_dir or base.parent
                require(base.parent == project_dir, f"{path} 与项目根目录不一致")
                require(key(path) not in paths[i], f"对照路径冲突 {path}")
                paths[i].add(key(path))
            require(PurePosixPath(item["old_path"]).parent == PurePosixPath(item["new_path"]).parent,
                    f"{name}/{old} 纯换号不得改变功能点目录")
            require(key(old) not in seen and key(new) not in mapped, f"{name}/{old} 重复映射")
            seen.add(key(old))
            mapped.add(key(new))
    return project_dir


def build_group(base, code, source):
    require(source.module_code is None, f"{base} 已使用模块编码，不能再次换号")
    entries = []
    for index, row in enumerate(sorted_rows(source.cases), 1):
        old, new = row["case_id"], case_id(code, index)
        require(not row.keys() & HISTORICAL_IDS, f"{base}/{old} 含旧编号字段，无法保持原始内容纯换号")
        path = PurePosixPath(base) / source.paths[old]
        entries.append(dict(old_id=old, new_id=new, old_path=str(path),
                            new_path=str(path.with_name(new + ".json")), content_sha256=content_sha256(row)))
    return dict(module=base.name, module_code=code, entries=entries)


def verify_group(base, group, source, target):
    """Both objects must have been loaded from independently selected, trusted snapshots."""
    require(base.name == group["module"], f"{base} 对照模块名不符")
    require(group == build_group(base, group["module_code"], source),
            f"{base} 旧编号、路径、覆盖范围、顺序或原始内容摘要不一致")
    require(target.module_code == group["module_code"] and target.last_case_no == len(group["entries"]),
            f"{base} 目标模块编码或流水高位不一致")
    index = {row["case_id"]: row for row in target.cases}
    require(set(index) == {e["new_id"] for e in group["entries"]}, f"{base} 新编号集合不完整")
    for item in group["entries"]:
        cid = item["new_id"]
        require(str(PurePosixPath(base) / target.paths[cid]) == item["new_path"], f"{base}/{cid} 新路径不一致")
        require(content_sha256(index[cid]) == item["content_sha256"], f"{base}/{cid} 内容变化，不能继承")
