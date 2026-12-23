"""Module-wide case number grammar shared by local files, Git snapshots and migrations."""
from __future__ import annotations

import hashlib
import re

from test_case_contract import require

CODE = re.compile(r"[A-Z]{3,8}")
NUMBERED = re.compile(r"TC-([A-Z]{3,8})-([0-9]{4,})")
KEYS = {"module_code", "last_case_no"}


def valid_code(code, label):
    require(isinstance(code, str) and CODE.fullmatch(code),
            f"{label} module_code 须为 3 至 8 位大写英文字母，收到 {code!r}")
    return code


def numbering(doc, path):
    require(not KEYS.intersection(doc.get("metadata", {})), f"{path} 编码和流水号只能在入口顶层声明")
    if not KEYS.intersection(doc):
        return None, None
    require(KEYS <= doc.keys(), f"{path} module_code 与 last_case_no 必须同时声明")
    code = valid_code(doc["module_code"], path)
    high = doc["last_case_no"]
    require(type(high) is int and high >= 0, f"{path} last_case_no 必须为非负整数")
    return code, high


def case_id(code, number):
    return f"TC-{code}-{number:04d}"


def serial(cid, code, label):
    match = NUMBERED.fullmatch(cid) if isinstance(cid, str) else None
    require(match and match[1] == code, f"{label} 编号 {cid!r} 与模块前缀 TC-{code}- 或格式不符")
    number = int(match[2])
    require(number > 0 and cid == case_id(code, number), f"{label} 非规范流水号 {cid}")
    return number


def suggest(name, taken):
    """Prefer legible initials. A deterministic fallback never guesses a translation."""
    words = re.findall("[A-Z]+", name.upper())
    for value in ("".join(w[0] for w in words), "".join(words)[:8]):
        if CODE.fullmatch(value) and value not in taken:
            return value
    prefix = "".join(words)[:4] or "MOD"
    for i in range(len(taken) + 1):
        value = int.from_bytes(hashlib.sha256(name.encode()).digest()[:4], "big") + i
        suffix = "".join(chr(65 + value // 26**j % 26) for j in range(4))
        if prefix + suffix not in taken:
            return prefix + suffix
    raise ValueError("无法推荐空闲编码，请明确指定")
