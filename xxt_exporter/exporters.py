"""将抓取结果导出为 Qbank、结构化 JSON、Excel 和 TXT。"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from .errors import ExportError
from .models import TYPE_LABELS, BankPreview, CourseContext, Question

QBANK_SCHEMA_URL = (
    "https://raw.githubusercontent.com/Junpgle/HFUT-QuestionBank/main/"
    "docs/schemas/question-bank.schema.json"
)
SUPPORTED_FORMATS = ("qbank", "json", "txt", "xlsx")

FONT_BODY = "Microsoft YaHei"
FONT_HEADING = "Microsoft YaHei"
NAVY = "1F4E78"


def _safe_filename(value: str, fallback: str = "question_bank") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .")
    return cleaned[:80] or fallback


def _semantic_duplicate_groups(questions: list[Question]) -> list[list[dict[str, Any]]]:
    groups: dict[tuple[Any, ...], list[tuple[int, Question]]] = defaultdict(list)
    for number, question in enumerate(questions, 1):
        chosen: tuple[Any, ...]
        if question.type in {"single", "multiple"} and isinstance(question.answer, str):
            chosen = tuple(sorted(question.options[ord(letter) - 65] for letter in question.answer))
        else:
            chosen = (question.answer,)
        key = (
            question.type,
            re.sub(r"\s+", "", question.question),
            tuple(sorted(question.options)),
            chosen,
        )
        groups[key].append((number, question))
    duplicates: list[list[dict[str, Any]]] = []
    for items in groups.values():
        if len(items) > 1:
            duplicates.append(
                [
                    {
                        "number": number,
                        "category": question.category,
                        "difficulty": question.difficulty,
                        "answer": question.answer_display,
                    }
                    for number, question in items
                ]
            )
    return duplicates


def build_structured_payload(
    questions: list[Question],
    context: CourseContext,
    preview: BankPreview,
    *,
    school: str = "湘潭大学",
    platform: str = "学习通·考试系统题库自测",
    exported_at: str | None = None,
) -> dict[str, Any]:
    if not questions:
        raise ExportError("没有可导出的题目")
    exported_at = exported_at or datetime.now().astimezone().isoformat(timespec="seconds")
    records = [question.to_record(number) for number, question in enumerate(questions, 1)]
    categories: list[str] = []
    for item in questions:
        if item.category not in categories:
            categories.append(item.category)
    types = Counter(item.type for item in questions)
    difficulties = Counter(item.difficulty for item in questions if item.difficulty)
    category_by_type = {
        category: {qtype: sum(1 for q in questions if q.category == category and q.type == qtype) for qtype in types}
        for category in categories
    }
    duplicates = _semantic_duplicate_groups(questions)
    return {
        "source": {
            "school": school,
            "platform": platform,
            "course": context.course_title or context.course_id,
            "course_id": context.course_id,
            "class_id": context.class_id,
            "exported_at": exported_at,
            "export_note": "临时组卷返回的记录 ID 每次会变化，因此成品以导出序号定位题目，不保留临时记录 ID。",
        },
        "stats": {
            "server_total": preview.total,
            "total": len(questions),
            "with_answer": sum(bool(item.answer_display.strip()) for item in questions),
            "missing_answer": sum(not item.answer_display.strip() for item in questions),
            "semantic_duplicate_groups": len(duplicates),
            "types": {qtype: types[qtype] for qtype in TYPE_LABELS if types.get(qtype)},
            "type_labels": {qtype: TYPE_LABELS[qtype] for qtype in TYPE_LABELS if types.get(qtype)},
            "difficulties": dict(difficulties),
            "categories": {category: sum(1 for q in questions if q.category == category) for category in categories},
            "category_by_type": category_by_type,
        },
        "duplicate_groups": duplicates,
        "questions": records,
    }


def build_qbank_payload(questions: list[Question]) -> dict[str, Any]:
    output: list[dict[str, Any]] = []
    for question in questions:
        item: dict[str, Any] = {"type": question.type, "question": question.question}
        if question.type in {"single", "multiple"}:
            item["options"] = list(question.options)
        elif question.type in {"judgment", "fill", "big"}:
            # Qbank 的判断题/填空/简答节点不允许携带选项；判断题答案必须是布尔值或约定枚举。
            if question.type == "judgment":
                item["answer"] = bool(question.answer)
            else:
                item["answer"] = str(question.answer)
            if question.category:
                item["category"] = question.category
            if question.analysis:
                item["explanation"] = question.analysis
            output.append(item)
            continue
        else:
            raise ExportError(f"Qbank 导出不支持题型：{question.type}")
        item["answer"] = question.answer
        if question.category:
            item["category"] = question.category
        if question.analysis:
            item["explanation"] = question.analysis
        output.append(item)
    return {"$schema": QBANK_SCHEMA_URL, "questions": output}


def _render_txt(questions: list[Question]) -> str:
    categories: list[str] = []
    for question in questions:
        if question.category not in categories:
            categories.append(question.category)
    lines: list[str] = []
    for category in categories:
        subset = [(idx, q) for idx, q in enumerate(questions, 1) if q.category == category]
        lines.extend([f"==================== {category}（{len(subset)} 题） ====================", ""])
        for number, question in subset:
            tag = question.type_label + (f"·{question.difficulty}" if question.difficulty else "")
            lines.append(f"[{tag}] {number}. {question.question}")
            for key, value in question.option_map.items():
                lines.append(f"    {key}. {value}")
            lines.append(f"    答案：{question.answer_display}")
            if question.analysis:
                lines.append(f"    解析：{question.analysis.replace(chr(10), ' ')}")
            lines.append("")
    return "\ufeff" + "\n".join(lines).rstrip() + "\n"


def _safe_excel(value: Any) -> Any:
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _border() -> Border:
    thin = Side(style="thin", color="C9D6E3")
    return Border(left=thin, right=thin, top=thin, bottom=thin)


def _write_xlsx(payload: dict[str, Any], destination: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "题库"
    headers = ["序号", "章节", "题型", "难度", "题目", "A", "B", "C", "D", "答案"]
    sheet.append(headers)
    for record in payload["questions"]:
        options = record["options"]
        sheet.append(
            [
                record["number"],
                _safe_excel(record["category"]),
                record["type_label"],
                record["difficulty"],
                _safe_excel(record["question"]),
                *[_safe_excel(options.get(key, "")) for key in "ABCD"],
                _safe_excel(record["answer_display"]),
            ]
        )

    header_fill = PatternFill("solid", fgColor=NAVY)
    header_font = Font(name=FONT_HEADING, size=11, bold=True, color="FFFFFF")
    body_font = Font(name=FONT_BODY, size=10, color="222222")
    alt_fill = PatternFill("solid", fgColor="F2F6FA")
    white_fill = PatternFill("solid", fgColor="FFFFFF")
    border = _border()
    for cell in sheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.border = border
        cell.alignment = Alignment(horizontal="center", vertical="center")
    sheet.row_dimensions[1].height = 28
    for column, width in {"A": 7, "B": 10, "C": 10, "D": 8, "E": 72, "F": 26, "G": 26, "H": 26, "I": 26, "J": 14}.items():
        sheet.column_dimensions[column].width = width

    for row_index in range(2, len(payload["questions"]) + 2):
        record = payload["questions"][row_index - 2]
        fill = alt_fill if row_index % 2 == 0 else white_fill
        for column_index in range(1, len(headers) + 1):
            cell = sheet.cell(row_index, column_index)
            cell.font = body_font
            cell.fill = fill
            cell.border = border
            if column_index in (1, 2, 3, 4, 10):
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        question_lines = math.ceil(len(record["question"]) / 34)
        option_lines = max([math.ceil(len(value) / 12) for value in record["options"].values()] or [1])
        sheet.row_dimensions[row_index].height = min(170, max(28, max(question_lines, option_lines) * 16 + 8))
    sheet.freeze_panes = "E2"
    sheet.auto_filter.ref = f"A1:J{len(payload['questions']) + 1}"
    sheet.sheet_view.showGridLines = False
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True

    summary = workbook.create_sheet("统计")
    summary.sheet_view.showGridLines = False
    summary.merge_cells("A1:F1")
    summary["A1"] = "题库自测导出报告"
    summary["A1"].font = Font(name=FONT_HEADING, size=16, bold=True, color="FFFFFF")
    summary["A1"].fill = header_fill
    summary["A1"].alignment = Alignment(horizontal="center", vertical="center")
    summary.row_dimensions[1].height = 36
    source = payload["source"]
    stats = payload["stats"]
    metadata = [
        ("学校", source["school"]),
        ("课程", source["course"]),
        ("来源", source["platform"]),
        ("课程 ID", source["course_id"]),
        ("导出时间", source["exported_at"]),
        ("服务端题库总量", stats["server_total"]),
        ("实际导出题数", stats["total"]),
        ("缺失答案", stats["missing_answer"]),
        ("源题库语义重复组", f"{stats['semantic_duplicate_groups']} 组（原样保留）"),
    ]
    for row_index, (key, value) in enumerate(metadata, 3):
        a = summary.cell(row_index, 1, key)
        b = summary.cell(row_index, 2, value)
        a.font = Font(name=FONT_HEADING, bold=True, color=NAVY)
        b.font = body_font
        a.fill = PatternFill("solid", fgColor="DDEBF7")
        a.alignment = Alignment(horizontal="left", vertical="center")
        b.alignment = Alignment(horizontal="left", vertical="center")
        a.border = border
        b.border = border

    def table_header(row: int, columns: list[str]) -> None:
        for col_index, title in enumerate(columns, 1):
            cell = summary.cell(row, col_index, title)
            cell.fill = header_fill
            cell.font = header_font
            cell.border = border
            cell.alignment = Alignment(horizontal="center", vertical="center")

    row = len(metadata) + 5
    summary.cell(row, 1, "题型统计").font = Font(name=FONT_HEADING, bold=True, color=NAVY)
    table_header(row + 1, ["题型", "题量", "占比"])
    for offset, (qtype, count) in enumerate(stats["types"].items(), 2):
        r = row + offset
        for col, value in enumerate([stats["type_labels"][qtype], count, count / stats["total"]], 1):
            c = summary.cell(r, col, value)
            c.font = body_font
            c.border = border
            c.alignment = Alignment(horizontal="center")
            c.number_format = "0.0%" if col == 3 else "General"
    row = row + 2 + len(stats["types"]) + 2
    if stats["difficulties"]:
        summary.cell(row, 1, "难度统计").font = Font(name=FONT_HEADING, bold=True, color=NAVY)
        table_header(row + 1, ["难度", "题量", "占比"])
        for offset, (difficulty, count) in enumerate(stats["difficulties"].items(), 2):
            r = row + offset
            for col, value in enumerate([difficulty, count, count / stats["total"]], 1):
                c = summary.cell(r, col, value)
                c.font = body_font
                c.border = border
                c.alignment = Alignment(horizontal="center")
                c.number_format = "0.0%" if col == 3 else "General"
        row = row + 2 + len(stats["difficulties"]) + 2

    summary.cell(row, 1, "章节 × 题型分布").font = Font(name=FONT_HEADING, bold=True, color=NAVY)
    actual_types = list(stats["types"])
    table_header(row + 1, ["章节", *[stats["type_labels"][t] for t in actual_types], "合计"])
    for offset, (category, total) in enumerate(stats["categories"].items(), 2):
        r = row + offset
        values = [category, *[stats["category_by_type"][category][t] for t in actual_types], total]
        for col, value in enumerate(values, 1):
            c = summary.cell(r, col, value)
            c.font = body_font
            c.border = border
            c.alignment = Alignment(horizontal="center")
    total_row = row + 2 + len(stats["categories"])
    totals = ["合计", *[stats["types"][t] for t in actual_types], stats["total"]]
    for col, value in enumerate(totals, 1):
        c = summary.cell(total_row, col, value)
        c.font = Font(name=FONT_HEADING, bold=True, color=NAVY)
        c.border = border
        c.fill = PatternFill("solid", fgColor="DDEBF7")
        c.alignment = Alignment(horizontal="center")
    summary.column_dimensions["A"].width = 26
    for column in "BCDEFGH":
        summary.column_dimensions[column].width = 14
    workbook.properties.title = f"{source['course']} 题库自测"
    workbook.properties.subject = "学习通新版题库自测导出"
    workbook.properties.creator = "xtu-xxt-exporter"
    workbook.properties.description = f"共{stats['total']}题，缺失答案{stats['missing_answer']}题。"
    workbook.save(destination)


def write_exports(
    questions: list[Question],
    context: CourseContext,
    preview: BankPreview,
    output_dir: str | Path,
    formats: Iterable[str],
    *,
    school: str = "湘潭大学",
    platform: str = "学习通·考试系统题库自测",
    exported_at: str | None = None,
) -> list[Path]:
    wanted = [item.lower() for item in formats]
    invalid = sorted(set(wanted) - set(SUPPORTED_FORMATS))
    if invalid or not wanted:
        raise ExportError(f"导出格式无效：{invalid or wanted}；可选：{', '.join(SUPPORTED_FORMATS)}")
    payload = build_structured_payload(
        questions, context, preview, school=school, platform=platform, exported_at=exported_at
    )
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    stem = f"{_safe_filename(context.course_title or 'question_bank')}_{context.course_id}"
    written: list[Path] = []
    for fmt in dict.fromkeys(wanted):
        if fmt == "json":
            path = directory / f"{stem}.json"
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        elif fmt == "qbank":
            path = directory / f"{stem}.qbank.json"
            path.write_text(json.dumps(build_qbank_payload(questions), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        elif fmt == "txt":
            path = directory / f"{stem}.txt"
            path.write_text(_render_txt(questions), encoding="utf-8")
        else:
            path = directory / f"{stem}.xlsx"
            _write_xlsx(payload, path)
        written.append(path)
    return written
