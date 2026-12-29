"""V4 input boundary. Share validation, path checks and ordering across skills."""
from __future__ import annotations

import json
import os
import posixpath
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from case_numbers import KEYS, numbering, serial

PLATFORM_TAGS = frozenset({"web", "mobile", "desktop", "api"})
PRIORITIES = ("P0", "P1", "P2", "P3")
EXECUTION_METHODS = {
    "backend_unit": "后端单元测试",
    "backend_api": "后端接口测试",
    "frontend_unit": "前端单元测试",
    "frontend_component": "前端组件测试",
}
STEP_FIELDS = {"action", "expected", "execution_methods"}
FIELDS = {"case_id", "functional_point_id", "title", "case_type", "priority", "precondition",
          "steps", "platforms", "destructive", "backend_required", "tags", "cleanup",
          "requirement_ids", "acceptance_criteria_ids"}
RESERVED = KEYS | {"schema_version", "program", "module", "functional_module", "directory",
            "expected", "platform", "metadata", "cases", "execution_methods"}
HISTORICAL_IDS = {"old_id", "old_case_id", "original_case_id", "legacy_case_id"}
POINT_NAMES = {"functional_point_name", "functional_point", "point_name"}
ROOT_WRAPPER = re.compile(r"(?:[0-9]+-)?test_cases")
FP = re.compile(r"FP-\d+")
INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
DEVICE = re.compile(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?")


class ValidationError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValidationError(message)


def no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"JSON 存在重复字段：{key}")
        result[key] = value
    return result


def content_path(root: Path, relative: str) -> Path:
    """Reject filesystem indirection before reading any referenced content."""
    parts = PurePosixPath(relative).parts
    require(bool(parts) and not relative.startswith(("/", "-")), "文件路径无效")
    require(not any(part == ".." or part.lower() == ".git" for part in parts),
            f"文件引用越界或访问 .git：{relative}")
    current = root
    for part in parts:
        current /= part
        require(not current.is_symlink(), f"禁止符号链接：{relative}")
        if current.is_dir():
            require(not (current / ".git").exists(), f"禁止嵌套仓库或子模块：{relative}")
    return current


def reference_candidates(cases_path: str, reference: str) -> list[str]:
    require(bool(reference.strip()) and ":" not in reference and "\\" not in reference
            and not reference.startswith("/"), "文件引用必须为内容根目录内相对路径")
    require(not any(part.lower() == ".git" for part in reference.split("/")), "禁止访问 .git")
    local = posixpath.normpath(posixpath.join(str(PurePosixPath(cases_path).parent), reference))
    if reference.startswith(("./", "../")):
        return [local]
    return list(dict.fromkeys([local, posixpath.normpath(reference)]))


def key(value):
    return unicodedata.normalize("NFC", value).casefold()


def safe_name(value, label):
    require(isinstance(value, str) and value.strip() == value and value
            and not INVALID.search(value) and not value.endswith(".") and not DEVICE.fullmatch(value)
            and key(value) != ".git" and len(value.encode("utf-8")) <= 250,
            f"{label} 不是安全的文件名：{value!r}")
    return value


def json_file(path):
    path = Path(path)
    require(not path.is_symlink() and path.is_file(), f"{path} 必须为普通文件")
    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_duplicate_keys)
    except (ValueError, OSError) as exc:
        raise ValidationError(f"{path} JSON 读取失败，{exc}") from exc


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def method_label(step):
    if "execution_methods" not in step:
        return "未分析"
    return "、".join(EXECUTION_METHODS[k] for k in step["execution_methods"]) or "无需单独验证"


def method_steps(row):
    """Derive a case's recommendations and one-based step numbers without storing a second list."""
    result = {}
    for i, step in enumerate(row["steps"], 1):
        for method in step.get("execution_methods", ()):
            result.setdefault(method, []).append(i)
    return result


def validate_case(case, path, folder=None, *, new=False):
    require(isinstance(case, dict), f"{path} 用例必须是对象")
    label = f"{path} [{case.get('case_id', '?')}]"
    cid = safe_name(case.get("case_id"), f"{label} case_id")
    fp = case.get("functional_point_id")
    if "functional_point_id" in case:
        require(isinstance(fp, str) and FP.fullmatch(fp), f"{label} functional_point_id 无效：{fp!r}")
    else:
        require(not POINT_NAMES & case.keys(),
                f"{label} 无分类用例不得填写功能点名称")
    # None is a draft without a path. An empty folder denotes a direct cases/ leaf.
    if folder is not None:
        require(Path(path).name == cid + ".json", f"{label} 文件名与 case_id 不一致")
        if folder:
            safe_name(folder, f"{label} 功能点目录")
            require(folder.partition("_")[0] == fp, f"{label} 目录 {folder} 与 functional_point_id {fp} 冲突")
        else:
            require(fp is None, f"{label} cases 根目录下用例不得填写 functional_point_id")
    aliases = HISTORICAL_IDS & case.keys()
    require(not aliases, f"{label} 仅允许当前编号，请移除 {sorted(aliases)}")
    forbidden = RESERVED & case.keys()
    require(not forbidden, f"{label} V4 不允许字段 {sorted(forbidden)}")
    if new:
        require(not case.keys() - FIELDS, f"{label} 新生成用例含未知字段 {sorted(case.keys() - FIELDS)}")
    for name in ("title", "case_type"):
        require(nonempty(case.get(name)), f"{label} {name} 必须是非空文本")
    require(case.get("priority") in PRIORITIES, f"{label} priority 应为 P0 至 P3")
    for name in ("precondition", "cleanup", "platforms", "tags", "requirement_ids", "acceptance_criteria_ids"):
        if name not in case and name not in ("precondition", "platforms"):
            continue
        values = case.get(name)
        require(isinstance(values, list) and all(map(nonempty, values)), f"{label} {name} 必须为文本数组")
        if name in ("platforms", "tags"):
            require(len(values) == len(set(values)), f"{label} {name} 不得重复")
    require(case["platforms"] and set(case["platforms"]) <= PLATFORM_TAGS,
            f"{label} platforms 至少一个有效适用端")
    require(not (set(case.get("tags", [])) & (PLATFORM_TAGS | {"destructive"})),
            f"{label} tags 仅允许自定义业务标签")
    for name in ("destructive", "backend_required"):
        if name == "destructive" or name in case:
            require(type(case.get(name)) is bool, f"{label} {name} 必须为布尔值")
    require(isinstance(case.get("steps"), list) and case["steps"], f"{label} steps 必须为非空数组")
    for i, step in enumerate(case["steps"]):
        for name in ("action", "expected"):
            require(isinstance(step, dict) and nonempty(step.get(name)),
                    f"{label} steps[{i}].{name} 必须是非空文本")
        if "execution_methods" in step:
            methods = step["execution_methods"]
            where = f"{label} 步骤 {i+1} steps[{i}].execution_methods"
            require(isinstance(methods, list), f"{where} 必须是数组，未分析时省略")
            for method in methods:
                require(isinstance(method, str) and method in EXECUTION_METHODS,
                        f"{where} 无效值 {method!r}，允许 {', '.join(EXECUTION_METHODS)}")
            require(len(methods) == len(set(methods)), f"{where} 不得重复")
        if new:
            require(not step.keys() - STEP_FIELDS, f"{label} steps[{i}] 含未知字段")
    return case


def entry_metadata(doc, path):
    require(isinstance(doc, dict) and doc.get("schema_version") == "4.0",
            f"{path} 只支持带模块编码的 V4 入口，schema_version 应为 4.0")
    meta = doc.get("metadata", {})
    require(isinstance(meta, dict), f"{path} metadata 应为对象")
    forbidden = {"platform", "platforms", "program", "module", "cases", "count", "generated_at",
                 "updated_at", "case_count", "directory", "functional_module", "timestamp", "files",
                 "execution_methods"}
    bad = forbidden & (doc.keys() | meta.keys())
    require(not bad, f"{path} 模块入口不允许字段 {sorted(bad)}")
    require(isinstance(meta.get("artifacts", {}), dict), f"{path} metadata.artifacts 应为对象")
    numbering(doc, path)
    return meta


def materials(root, path, meta, warnings):
    """Only return unambiguous local targets. Never dereference arbitrary source text."""
    linked = {}
    for name, target in (("summary", meta.get("artifacts", {}).get("summary")), ("source", meta.get("source"))):
        label = f"{path} metadata.{'artifacts.' if name == 'summary' else ''}{name}"
        if target in (None, ""):
            continue
        require(nonempty(target), f"{label} 应为文本")
        ref = target.strip()
        if name == "source":
            if re.match(r"^https?://", ref):
                continue
            ref = ref.split("；", 1)[0].strip()
            if "/" not in ref and "\\" not in ref and not Path(ref).suffix:
                continue
        else:
            require(ref.lower().endswith((".md", ".markdown")), f"{label} 需引用 Markdown")
        try:
            require(not ref.startswith(("~", "/")), "禁止本机绝对路径")
            candidates = [content_path(root, item) for item in reference_candidates(path.relative_to(root).as_posix(), ref)]
            matches = [item for item in candidates if item.is_file()]
            require(len(matches) <= 1, f"引用歧义，候选 {matches}")
            require(not any(p.exists() and not p.is_file() for p in candidates), "引用目标必须为普通文件")
            if matches:
                if name == "summary":
                    require("\x00" not in matches[0].read_text(encoding="utf-8"), "总结必须是 UTF-8 文本")
                linked[name] = matches[0]
            else:
                warnings.append(f"{label} 未找到 {ref}")
        except (ValueError, OSError) as exc:
            raise ValidationError(f"{label} {ref}，{exc}") from exc
    require(len(set(linked.values())) == len(linked), f"{path} metadata.source 与总结重合")
    return linked


def canonical(case):
    row = {k: v for k, v in case.items() if k in FIELDS}
    row["steps"] = [{k: v for k, v in step.items() if k in STEP_FIELDS} for step in case["steps"]]
    return row


@dataclass
class CaseSet:
    path: Path
    module_code: str
    last_case_no: int
    version = "4.0"
    cases: list = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    paths: dict = field(default_factory=dict)
    points: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    linked: dict = field(default_factory=dict)
    single: bool = False

    @classmethod
    def from_entry(cls, doc, path, *, single=None):
        meta = entry_metadata(doc, path)
        return cls(single or path, doc["module_code"], doc["last_case_no"],
                   metadata=meta, single=single is not None)

    @property
    def platforms(self):
        return sorted({p for c in self.cases for p in c["platforms"]})

    def report(self):
        return dict(version=self.version, count=len(self.cases), cases=[canonical(c) for c in self.cases],
                    execution_method_steps={c["case_id"]: method_steps(c) for c in self.cases},
                    warnings=self.warnings, paths=self.paths, module_code=self.module_code,
                    last_case_no=self.last_case_no,
                    platforms=self.platforms,
                    priorities=dict(Counter(c["priority"] for c in self.cases)))


def id_order(value):
    # Numeric runs sort naturally across the 999/1000 boundary. Preserve spelling for ties.
    return tuple(int(s) if i % 2 else s for i, s in enumerate(re.split(r"(\d+)", value))), value


def sorted_rows(rows):
    def sort_key(c):
        fp, cid = id_order(c.get("functional_point_id", "")), id_order(c["case_id"])
        return "functional_point_id" not in c, fp[0], cid[0], fp[1], cid[1]
    return sorted(rows, key=sort_key)


def collect(items, module, result):
    """items are (module-relative path, object) pairs, from disk or one Git tree."""
    seen = {}
    conflicts = []
    entries = []
    spellings = {}
    for rel, case in items:
        path = module / rel
        reject_aggregate(case, path)
        if isinstance(case, dict) and ("workflow_mode" in case and "comments" in case
                                      or "assertions" in case and "steps" not in case and "title" not in case):
            if not path.name.lower().startswith("tc-"):
                continue
        if not isinstance(case, dict) or not ({"case_id", "functional_point_id", "steps"} & case.keys()):
            if not path.name.lower().startswith("tc-"):
                continue
        cid = case.get("case_id") if isinstance(case, dict) else None
        if nonempty(cid):
            if key(cid) in seen:
                conflicts.append(f"case_id 重复或大小写冲突 {cid}：{seen[key(cid)]} 与 {path}")
            seen[key(cid)] = path
        entries.append((path, case))
    require(not conflicts, "\n".join(conflicts))
    for path, case in entries:
        parts = path.relative_to(module).parts
        require(len(parts) >= 2 and parts[0] == "cases", f"{path} 缺少 cases 目录")
        for i, part in enumerate(parts):
            safe_name(part[:-5] if i == len(parts) - 1 else part, f"{path} 路径")
            actual = "/".join(parts[:i + 1])
            other = spellings.setdefault(key(actual), actual)
            require(other == actual, f"{path} 路径规范化冲突 {other} 与 {actual}")
        folder = parts[1] if len(parts) > 2 else ""
        validate_case(case, path, folder)
        n = serial(case["case_id"], result.module_code, path)
        require(n <= result.last_case_no, f"{path} 编号 {n} 大于 last_case_no {result.last_case_no}")
        fp, cid = case.get("functional_point_id"), case["case_id"]
        if fp is not None:
            old = result.points.setdefault(fp, folder)
            require(old == folder, f"{path} [{cid}] {fp} 目录冲突：{old} 与 {folder}")
        result.cases.append(case)
        result.paths[cid] = path.relative_to(module).as_posix()
    require(result.cases, f"{module}/cases 未找到有效用例")
    result.cases = sorted_rows(result.cases)
    return result


def walk_files(folder, *, skip_cases=False):
    def fail(exc):
        raise exc
    for directory, dirs, files in os.walk(folder, onerror=fail):
        base = Path(directory)
        if skip_cases and base == folder and "cases" in dirs:
            dirs.remove("cases")
        for name in sorted(dirs + files):
            path = base / name
            require(not path.is_symlink() and name.lower() != ".git", f"{path} 禁止符号链接或嵌套仓库")
        dirs.sort()
        for name in sorted(files):
            if name.lower().endswith(".json"):
                yield base / name


def reject_aggregate(doc, path):
    """Recognize conflicting inputs without interpreting or converting their contents."""
    if isinstance(doc, list):
        is_cases = any(isinstance(row, dict) and "steps" in row
                       and ("title" in row or "case_id" in row) for row in doc)
    else:
        is_cases = isinstance(doc, dict) and "cases" in doc and (
            "schema_version" in doc or "metadata" in doc)
    require(not is_cases, f"{path} 不支持旧格式汇总用例，须使用新版编号 V4 的 module.json 与单条文件")


def check_entries(module):
    """Never initialize or silently select V4 alongside an old case collection."""
    for path in walk_files(module, skip_cases=True):
        if path == module / "module.json":
            continue
        try:
            doc = json_file(path)
        except ValidationError:
            if path.name in {"cases.json", "module.json"}:
                raise
            continue
        reject_aggregate(doc, path)
        require(path.name != "module.json", f"{path} 不允许嵌套模块入口")


def read_v4(path, root=None):
    path = Path(os.path.abspath(path))
    require(not path.is_symlink(), f"{path} 禁止符号链接")
    if path.is_dir():
        path /= "module.json"
    single = path.name != "module.json" or (
        path.parent.parent.name == "cases" and (path.parent.parent.parent / "module.json").is_file())
    if single:
        cases_dir = next((p for p in path.parents if p.name == "cases"), None)
        require(cases_dir is not None, f"{path} 仅支持新版编号 V4 模块、module.json 或 cases 下的单条用例")
        module = cases_dir.parent
    else:
        module = path.parent
    boundary = Path(root).resolve(strict=True) if root else module
    require(path.is_relative_to(boundary) and not boundary.is_symlink(), f"{path} 超出内容根目录 {boundary}")
    content_path(boundary, path.relative_to(boundary).as_posix())
    entry = module / "module.json"
    content_path(boundary, entry.relative_to(boundary).as_posix())
    if not entry.is_file():
        check_entries(module)
        raise ValidationError(f"{module} 缺少新版编号 V4 入口 module.json")
    result = CaseSet.from_entry(json_file(entry), entry, single=path if single else None)
    if single:
        data = json_file(path)
        validate_case(data, path)
        return collect([(path.relative_to(module), data)], module, result)
    check_entries(module)
    result.linked = materials(boundary, path, result.metadata, result.warnings)
    folder = content_path(boundary, (module / "cases").relative_to(boundary).as_posix())
    require(folder.is_dir(), f"{folder} 缺少用例目录")
    collect(((p.relative_to(module), json_file(p)) for p in walk_files(folder)), module, result)
    if result.linked.get("summary"):
        from v4_summary import retired
        ids = retired(result.linked["summary"].read_text(encoding="utf-8"))
        require(not ids.intersection(result.paths), f"{module} 已删除编号被复用")
        for cid in ids:
            if cid.startswith(f"TC-{result.module_code}-"):
                require(serial(cid, result.module_code, path) <= result.last_case_no,
                        f"{path} last_case_no 低于已删除编号 {cid}")
    return result
