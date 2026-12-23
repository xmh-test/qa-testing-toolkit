#!/usr/bin/env python3
"""
Convert test-case JSON files to Excel .xlsx files.

Usage:
  python3 scripts/json_test_cases_to_excel.py test_cases/示例项目/记录/module.json
  python3 scripts/json_test_cases_to_excel.py input.json -o output.xlsx

The script uses only Python standard-library modules and writes a real .xlsx
workbook directly, so no pandas/openpyxl dependency is required.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "test-case-generator" / "scripts"))
from test_case_contract import read_input


BASE_COLUMNS = [
    ("序号", "__index__"),
    ("用例名称", "title"),
    ("所属目录", "directory"),
    ("标签", "tags"),
    ("优先级", "priority"),
    ("用例类型", "case_type"),
    ("前置条件", "precondition"),
    ("步骤", "steps"),
    ("预期结果", "expected"),
    ("功能模块", "functional_module"),
]

TRACE_COLUMNS = [
    ("用例ID", "case_id"),
    ("需求编号", "requirement_ids"),
    ("验收标准编号", "acceptance_criteria_ids"),
    ("功能点编号", "functional_point_id"),
]
BASE_COLUMN_WIDTHS = [8, 44, 24, 22, 10, 18, 42, 48, 54, 18]
TRACE_COLUMN_WIDTHS = [20, 20, 20, 16]
PIPE_LIST_FIELDS = {"tags", "requirement_ids", "acceptance_criteria_ids"}
PRIORITY_STYLES = {"P0": 2, "P1": 3, "P2": 4, "P3": 5}
INVALID_XML_RE = re.compile(
    r"[^\x09\x0A\x0D\x20-\uD7FF\uE000-\uFFFD\U00010000-\U0010FFFF]",
)


V4_COLUMNS = [
    ("序号", "__index__"), ("项目", "project"), ("模块", "module"),
    ("功能点编号", "functional_point_id"), ("功能点名称", "point"),
    ("用例ID", "case_id"), ("用例名称", "title"), ("优先级", "priority"),
    ("用例类型", "case_type"), ("适用端", "platforms"), ("破坏性", "destructive"),
    ("后端测试", "backend_required"), ("业务标签", "tags"), ("前置条件", "precondition"),
    ("操作步骤", "steps"), ("预期结果", "expected"), ("清理操作", "cleanup"),
    ("需求编号", "requirement_ids"), ("验收标准编号", "acceptance_criteria_ids"),
]
V4_WIDTHS = [8, 18, 18, 16, 24, 22, 40, 10, 18, 22, 12, 14, 20, 35, 48, 48, 30, 22, 22]


def numbered(items):
    return "\n".join(f"{i}. {text}" for i, text in enumerate(items, 1))


def project_rows(data):
    from case_v4 import sorted_rows
    module = data.path.parent
    for row in sorted_rows(data.cases):
        fp = row.get("functional_point_id", "")
        steps = row["steps"]
        yield {
            **row, "project": module.parent.name, "module": module.name,
            "functional_point_id": fp, "point": data.points.get(fp, "").partition("_")[2],
            "precondition": numbered(row["precondition"]),
            "steps": numbered(s["action"] for s in steps),
            "expected": numbered(s["expected"] for s in steps),
            "cleanup": numbered(row.get("cleanup", [])),
            "platforms": "|".join(row["platforms"]),
            "destructive": "是" if row["destructive"] else "否",
            "backend_required": {True: "是", False: "否", None: "未设置"}[row.get("backend_required")],
        }


def read_export(path, root=None, compat=False):
    from case_v4 import CaseSet
    if compat:
        from legacy_v3 import preview
        result = preview(path)
        if result["errors"]:
            raise ValueError(json.dumps(result["errors"], ensure_ascii=False))
        return CaseSet("3.0", path, result["cases"], warnings=result["warnings"])
    data = read_input(path, root)
    if data.version == "4.0" and data.single:
        data = read_input(next(p.parent for p in data.path.parents if p.name == "cases"), root)
    return data


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="将测试用例 JSON 转换为 Excel .xlsx 文件。",
    )
    parser.add_argument("json_file", help="V4 模块、入口、单条或旧版 JSON 路径")
    parser.add_argument(
        "-o",
        "--output",
        help="输出 .xlsx 文件路径；默认用 V4 模块名或旧 JSON 文件主名",
    )
    parser.add_argument(
        "--sheet-name",
        default="测试用例",
        help="工作表名称，默认：测试用例",
    )
    parser.add_argument("--json", action="store_true", help="只检查聚合结果，不创建表格")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--compat", action="store_true", help="兼容 V3 数组和既有标题，按拆分列导出")
    return parser.parse_args()


def column_name(index: int) -> str:
    name = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def cell_ref(row: int, column: int) -> str:
    return f"{column_name(column)}{row}"


def clean_text(value: Any) -> str:
    if value is None:
        text = ""
    elif isinstance(value, list):
        text = "、".join(str(item) for item in value)
    elif isinstance(value, dict):
        text = json.dumps(value, ensure_ascii=False)
    else:
        text = str(value)
    if INVALID_XML_RE.search(text):
        raise ValueError("单元格包含 XML 不支持的字符，不能静默删除")
    if len(text.encode("utf-16-le")) // 2 > 32767:
        raise ValueError("单元格超出 Excel 32767 字符限制")
    return text


def normalize_cell_value(key: str, value: Any) -> Any:
    if key in PIPE_LIST_FIELDS and isinstance(value, list):
        return "|".join(str(item) for item in value)
    return value


def xml_text(value: Any) -> str:
    return escape(clean_text(value), quote=False).replace("\r", "&#13;")


def safe_sheet_name(name: str) -> str:
    cleaned = re.sub(r"[\[\]\:\*\?\/\\]", "_", name).strip() or "Sheet1"
    return cleaned[:31]


def row_height(values: list[Any], is_header: bool = False) -> int:
    if is_header:
        return 28
    max_lines = 1
    for value in values:
        max_lines = max(max_lines, clean_text(value).count("\n") + 1)
    return min(max(22, max_lines * 16), 140)


def cell_xml(row: int, column: int, value: Any, style: int = 0) -> str:
    ref = cell_ref(row, column)
    return (
        f'<c r="{ref}" s="{style}" t="inlineStr">'
        f'<is><t xml:space="preserve">{xml_text(value)}</t></is>'
        "</c>"
    )


def worksheet_xml(
    cases: list[dict[str, Any]],
    columns: list[tuple[str, str]] | None = None,
    column_widths: list[int] | None = None,
) -> str:
    columns = columns or BASE_COLUMNS
    column_widths = column_widths or BASE_COLUMN_WIDTHS
    row_count = len(cases) + 1
    col_count = len(columns)
    last_ref = cell_ref(max(row_count, 1), col_count)

    lines = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">',
        f'<dimension ref="A1:{last_ref}"/>',
        "<sheetViews><sheetView workbookViewId=\"0\">"
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        "</sheetView></sheetViews>",
        '<sheetFormatPr defaultRowHeight="18"/>',
        "<cols>",
    ]

    for index, width in enumerate(column_widths, start=1):
        lines.append(
            f'<col min="{index}" max="{index}" width="{width}" customWidth="1"/>',
        )
    lines.append("</cols>")
    lines.append("<sheetData>")

    headers = [header for header, _ in columns]
    lines.append(f'<row r="1" ht="{row_height(headers, True)}" customHeight="1">')
    for column, header in enumerate(headers, start=1):
        lines.append(cell_xml(1, column, header, style=1))
    lines.append("</row>")

    for row_index, case in enumerate(cases, start=2):
        values: list[Any] = []
        for _, key in columns:
            if key == "__index__":
                values.append(row_index - 1)
            else:
                values.append(normalize_cell_value(key, case.get(key, "")))

        lines.append(
            f'<row r="{row_index}" ht="{row_height(values)}" customHeight="1">',
        )
        for column, ((_, key), value) in enumerate(zip(columns, values), start=1):
            style = PRIORITY_STYLES.get(clean_text(value), 0) if key == "priority" else 0
            lines.append(cell_xml(row_index, column, value, style=style))
        lines.append("</row>")

    lines.extend(
        [
            "</sheetData>",
            f'<autoFilter ref="A1:{last_ref}"/>',
            "</worksheet>",
        ],
    )
    return "\n".join(lines)


def workbook_xml(sheet_name: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        "<sheets>"
        f'<sheet name="{escape(sheet_name, quote=True)}" sheetId="1" r:id="rId1"/>'
        "</sheets>"
        "</workbook>"
    )


def workbook_rels_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
        "</Relationships>"
    )


def root_rels_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        '<Relationship Id="rId2" '
        'Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" '
        'Target="docProps/core.xml"/>'
        '<Relationship Id="rId3" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" '
        'Target="docProps/app.xml"/>'
        "</Relationships>"
    )


def content_types_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '<Override PartName="/docProps/core.xml" '
        'ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        '<Override PartName="/docProps/app.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
        "</Types>"
    )


def styles_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <fonts count="2">
    <font><sz val="11"/><name val="Arial"/></font>
    <font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Arial"/></font>
  </fonts>
  <fills count="7">
    <fill><patternFill patternType="none"/></fill>
    <fill><patternFill patternType="gray125"/></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FF2F5597"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFFFC7CE"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFFFE699"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFD9EAD3"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFE7E6E6"/></patternFill></fill>
  </fills>
  <borders count="2">
    <border><left/><right/><top/><bottom/><diagonal/></border>
    <border>
      <left style="thin"><color rgb="FFD9D9D9"/></left>
      <right style="thin"><color rgb="FFD9D9D9"/></right>
      <top style="thin"><color rgb="FFD9D9D9"/></top>
      <bottom style="thin"><color rgb="FFD9D9D9"/></bottom>
      <diagonal/>
    </border>
  </borders>
  <cellStyleXfs count="1">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>
  </cellStyleXfs>
  <cellXfs count="6">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" applyBorder="1" applyAlignment="1">
      <alignment vertical="top" wrapText="1"/>
    </xf>
    <xf numFmtId="0" fontId="1" fillId="2" borderId="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="center" vertical="center" wrapText="1"/>
    </xf>
    <xf numFmtId="0" fontId="0" fillId="3" borderId="1" applyFill="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="center" vertical="center" wrapText="1"/>
    </xf>
    <xf numFmtId="0" fontId="0" fillId="4" borderId="1" applyFill="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="center" vertical="center" wrapText="1"/>
    </xf>
    <xf numFmtId="0" fontId="0" fillId="5" borderId="1" applyFill="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="center" vertical="center" wrapText="1"/>
    </xf>
    <xf numFmtId="0" fontId="0" fillId="6" borderId="1" applyFill="1" applyBorder="1" applyAlignment="1">
      <alignment horizontal="center" vertical="center" wrapText="1"/>
    </xf>
  </cellXfs>
  <cellStyles count="1">
    <cellStyle name="Normal" xfId="0" builtinId="0"/>
  </cellStyles>
</styleSheet>
"""


def app_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
        'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
        "<Application>Python</Application>"
        "</Properties>"
    )


def core_xml() -> str:
    created = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:dcmitype="http://purl.org/dc/dcmitype/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        "<dc:creator>json_test_cases_to_excel.py</dc:creator>"
        "<cp:lastModifiedBy>json_test_cases_to_excel.py</cp:lastModifiedBy>"
        f'<dcterms:created xsi:type="dcterms:W3CDTF">{created}</dcterms:created>'
        f'<dcterms:modified xsi:type="dcterms:W3CDTF">{created}</dcterms:modified>'
        "</cp:coreProperties>"
    )


def write_xlsx(
    cases: list[dict[str, Any]],
    output_path: Path,
    sheet_name: str,
    *,
    with_trace: bool = False,
    v4: bool = False,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet_name = safe_sheet_name(sheet_name)
    columns = BASE_COLUMNS + TRACE_COLUMNS if with_trace else BASE_COLUMNS
    column_widths = BASE_COLUMN_WIDTHS + TRACE_COLUMN_WIDTHS if with_trace else BASE_COLUMN_WIDTHS

    if v4:
        columns, column_widths = V4_COLUMNS, V4_WIDTHS
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types_xml())
        archive.writestr("_rels/.rels", root_rels_xml())
        archive.writestr("docProps/app.xml", app_xml())
        archive.writestr("docProps/core.xml", core_xml())
        archive.writestr("xl/workbook.xml", workbook_xml(sheet_name))
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_rels_xml())
        archive.writestr("xl/styles.xml", styles_xml())
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            worksheet_xml(cases, columns, column_widths),
        )


def verify_xlsx(path: Path, cases: list[dict[str, Any]], with_trace: bool, *, v4=False) -> None:
    columns = V4_COLUMNS if v4 else BASE_COLUMNS + TRACE_COLUMNS if with_trace else BASE_COLUMNS
    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise ValueError("Excel ZIP 校验失败")
        for name in archive.namelist():
            if name.endswith((".xml", ".rels")):
                ET.fromstring(archive.read(name))
        root = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
    rows = root.findall("s:sheetData/s:row", ns)
    if len(rows) != len(cases) + 1:
        raise ValueError("Excel 行数与输入不一致")
    for index, row in enumerate(rows):
        cells = row.findall("s:c", ns)
        if len(cells) != len(columns):
            raise ValueError("Excel 列数与协议不一致")
        values = ["".join(cell.itertext()) for cell in cells]
        if index == 0:
            expected = [header for header, _ in columns]
        else:
            case = cases[index - 1]
            expected = [
                clean_text(index if key == "__index__" else normalize_cell_value(key, case.get(key, "")))
                for _, key in columns
            ]
        if values != expected:
            raise ValueError(f"Excel 第 {index + 1} 行与输入内容不一致")


def main() -> int:
    args = parse_args()
    json_path = Path(args.json_file).expanduser().absolute()
    default = json_path / (json_path.name + ".xlsx") if json_path.is_dir() else json_path.with_suffix(".xlsx")
    output_path = Path(args.output).expanduser().absolute() if args.output else default
    temp_path: Path | None = None
    try:
        if output_path == json_path or output_path.suffix.lower() != ".xlsx":
            raise ValueError("输出必须是独立的 .xlsx 文件，不能覆盖 JSON")
        if args.json and not args.compat:
            print(json.dumps(read_input(json_path, args.root).report(), ensure_ascii=False, indent=2))
            return 0
        data = read_export(json_path, args.root, args.compat)
        if args.json:
            print(json.dumps(data.report(), ensure_ascii=False, indent=2))
            return 0
        version, warnings = data.version, data.warnings
        v4 = version == "4.0" or args.compat
        if version == "4.0" and not args.output:
            output_path = data.path.parent / (data.path.parent.name + ".xlsx")
        cases = list(project_rows(data)) if v4 else data.cases
        for warning in warnings:
            print(f"警告：{warning}")
        with_trace = version != "1.0"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            prefix=f".{output_path.name}.", suffix=".tmp",
            dir=output_path.parent, delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)
        write_xlsx(cases, temp_path, args.sheet_name, with_trace=with_trace, v4=v4)
        verify_xlsx(temp_path, cases, with_trace, v4=v4)
        os.replace(temp_path, output_path)
        temp_path = None
    except Exception as exc:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        print(f"转换失败：{exc}", file=sys.stderr)
        return 1
    print(f"转换完成：输入 {len(cases)} 条，导出 {len(cases)} 条；结构和单元格内容检查通过。")
    print(f"输出文件：{output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
