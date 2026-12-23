"""Regenerate only the owned sections of a module's single Markdown summary."""
from collections import Counter, defaultdict
import json
import posixpath
from urllib.parse import quote, unquote
import re
from pathlib import Path

from case_v4 import sorted_rows
from test_case_contract import PRIORITIES, require

BEGIN = "<!-- qa-v4:begin -->"
END = "<!-- qa-v4:end -->"
RETIRED = "保留已删除编号 "


def section(text):
    require(text.count(BEGIN) == text.count(END) <= 1, "总结自动统计标记不完整或重复")
    if BEGIN not in text:
        return ""
    require(text.index(BEGIN) < text.index(END), "总结自动统计标记顺序错误")
    return text[text.index(BEGIN):text.index(END) + len(END)]


def retired(text):
    for line in section(text).splitlines():
        if line.startswith(RETIRED):
            ids = json.loads(line[len(RETIRED):])
            require(isinstance(ids, list) and all(isinstance(i, str) for i in ids), "保留编号损坏")
            return set(ids)
    return set()


def cell(value):
    return str(value).replace("\\", "\\\\").replace("|", "\\|").replace("\n", "<br>")


def render(module, cases, points, previous="", reserved=()):
    rows = sorted_rows(cases)
    priorities = Counter(c["priority"] for c in rows)
    platforms = Counter(p for c in rows for p in c["platforms"])
    groups = defaultdict(list)
    for case in rows:
        if "functional_point_id" in case:
            groups[case["functional_point_id"]].append(case)
    refs = {k: {v for c in rows for v in c.get(k, [])}
            for k in ("requirement_ids", "acceptance_criteria_ids")}
    lines = [BEGIN, "## 模块统计", "",
             f"用例总数 {len(rows)} · 功能点 {len(groups)} · 需求 {len(refs['requirement_ids'])} · 验收标准 {len(refs['acceptance_criteria_ids'])}",
             "", " · ".join(f"{p} {priorities[p]}" for p in PRIORITIES),
             "", "适用端（多端分别计数） " + " · ".join(f"{p} {platforms[p]}" for p in sorted(platforms))]
    if groups:
        lines.extend(["", "## 功能点", "", "| 编号 | 用户目标 | 用例数 |", "| --- | --- | ---: |"])
    for fp, items in groups.items():
        name = points[fp].partition("_")[2] or "待确认"
        lines.append(f"| {cell(fp)} | {cell(name)} | {len(items)} |")
    columns = (["功能点"] if groups else []) + ["用例 ID", "需求编号", "验收标准编号"]
    lines.extend(["", "## 需求追溯", "", "| " + " | ".join(columns) + " |", "|" + " --- |" * len(columns)])
    for row in rows:
        values = ([row.get("functional_point_id", "")] if groups else []) + [row["case_id"]]
        values.extend("、".join(row.get(k, [])) or "—" for k in refs)
        lines.append("| " + " | ".join(map(cell, values)) + " |")
    if reserved:
        lines.extend(["", RETIRED + json.dumps(sorted(reserved), ensure_ascii=False)])
    lines.append(END)
    generated = "\n".join(lines)
    existing = section(previous)
    if existing:
        return previous.replace(existing, generated)
    header = previous or f"# {module}测试用例总结"
    return header.rstrip() + "\n\n" + generated + "\n"


def check_summary(data, path):
    path = Path(path).absolute()
    require(not data.single and data.linked.get("summary") == path,
            f"{path} 请使用整个模块及入口关联的总结")
    old = path.read_bytes().decode("utf-8")
    require(section(old), f"{path} 自定义总结请人工核对")
    reserved = retired(old)
    require(not reserved.intersection(data.paths), f"{path} 已删除编号被复用")
    require(render(data.path.parent.name, data.cases, data.points, old, reserved) == old,
            f"{path} 模块统计或追溯未同步")


# Only rewrite unambiguous references in authored summary text. Historical links
# and their captions, the old-ID column and retired numbers are evidence.
OLD_COLUMN = re.compile(r"(?:旧|原始?|历史|早期|迁移前|换号前)(?:用例)?(?:ID|编号|号码?|标识)|old[_-]?id", re.I)
PERMALINK = re.compile(r"(?:https?://|(?:\.\.?/|/))[^ \t\n]*?(?:/|=)[a-fA-F0-9]{7,64}(?=[/#?&)\]\s]|$)")
LINK = re.compile(r"!?\[[^\]\n]*\](?:\((?P<target>[^)\n]*)\)|\[[^\]\n]*\])|https?://[^\s\])>，。；、]+")
COLUMN = re.compile(r"(?<!\\)\|")
HISTORY = re.compile(OLD_COLUMN.pattern + r"\s*[：:=]\s*`?$", re.I)


def relocate_links(text, summary_dir, moves):
    """Update only known local Markdown case destinations after an explicit move."""
    if not moves:
        return text

    def relocate(match):
        raw = match["target"]
        if not raw or PERMALINK.search(match[0]) or raw.startswith(("/", "http:", "https:")):
            return match[0]
        path = re.split(r"[?#]", raw, 1)[0]
        prior = posixpath.normpath(posixpath.join(summary_dir, unquote(path)))
        if prior not in moves:
            return match[0]
        dest = posixpath.relpath(moves[prior], summary_dir)
        if path.startswith("./") and not dest.startswith("../"):
            dest = "./" + dest
        if path != unquote(path):
            dest = quote(dest)
        start = match.start("target") - match.start()
        return match[0][:start] + dest + match[0][start+len(path):]

    return LINK.sub(relocate, text)


def replace_ids(text, maps, module, unresolved, preserved=None, *, paths=None, summary_dir=""):
    """Resolve complete Markdown targets before interpreting free-form punctuation."""
    if not maps:
        return text
    preserved = [] if preserved is None else preserved
    ids = set().union(*(m.keys() for m in maps.values()))
    others = [re.escape(i) for i in sorted(ids, key=lambda s: (-len(s), s))
              if not re.fullmatch(r"TC-[A-Za-z0-9_-]+", i)]
    pattern = re.compile(r"(?<![A-Za-z0-9_-])(?:" + "|".join(others + [r"TC-[A-Za-z0-9_-]+"])
                         + r")(?![A-Za-z0-9_-])")
    owned = section(text)
    lines, managed, old_columns = [], False, set()
    source_lines = text.splitlines(keepends=True)
    for n, line in enumerate(source_lines, 1):
        if owned and BEGIN in line:
            managed = True
        if not managed:
            cells = COLUMN.split(line)
            if len(cells) == 1:
                old_columns.clear()
            elif n < len(source_lines) and re.fullmatch(r"[\s|:-]*-[\s|:-]*", source_lines[n]):
                old_columns = {i for i, cell in enumerate(cells)
                               if OLD_COLUMN.search(re.sub(r"[\s`*]", "", cell))}
            links = []
            for m in LINK.finditer(line):
                target = m["target"]
                if target is None or PERMALINK.search(m[0]) or re.match(r"\s*<?(?:https?:)?//", target):
                    links.append((m.start(), m.end(), "fixed", None))
                elif paths is not None:
                    relative = unquote(re.split(r"[?#]", target.strip().strip("<>"), 1)[0])
                    if relative.endswith(".json"):
                        path = posixpath.normpath(posixpath.join(summary_dir, relative))
                        links.append((m.start(), m.end(), target, paths.get(path)))

            def replacement(match):
                old = match[0]
                left = line[:match.start()]
                evidence = dict(module=module, line=n, reference=old)
                link = next(((ref, pair) for start, end, ref, pair in links if start <= match.start() < end), None)
                if (len(COLUMN.findall(left)) in old_columns or HISTORY.search(left)
                        or link and link[0] == "fixed"):
                    preserved.append(evidence)
                    return old
                if link:
                    target, pair = link
                    if pair and pair[0] == old:
                        return pair[1]
                    unresolved.append(dict(evidence, qualifier=target))
                    return old
                token = re.split(r"[\s\[\]|(`'\"<>，。；、【】「」『』（）:：,;]", left)[-1]
                owner = module
                if "/" in token:
                    parts = token.removeprefix("./").split("/")
                    if parts[0] == "cases":
                        owner = module
                    elif len(parts) == 2 or len(parts) > 2 and parts[1] == "cases":
                        owner = parts[0]
                    else:
                        owner = None
                if owner not in maps or old not in maps[owner] or "\\" in token:
                    unresolved.append(dict(evidence, qualifier=token if "/" in token else ""))
                    return old
                return maps[owner][old]

            line = pattern.sub(replacement, line)
        lines.append(line)
        if END in line:
            managed = False
    return "".join(lines)
