"""新版自测答案解析页（reVersionPaperMarkContentNew）解析器。"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from lxml.etree import HTML

from .errors import ParseError
from .models import LABEL_TYPES, Question

CJK = "\u3400-\u9fff"
CJK_PUNCT = "“”‘’《》（），。、；：？！【】"
OPTION_PREFIX_RE = re.compile(r"^\s*([A-H])\s*[.、．:：]\s*(.*)$", re.S)
QUESTION_NUMBER_RE = re.compile(r"^\s*\d+\s*[.、．)）]\s*(?:[（(][^）)]{1,12}[）)])?\s*")


def normalize_text(value: str) -> str:
    """清理网页排版空白，同时保留有意义的英文词间空格。"""

    text = (value or "").replace("\xa0", " ").replace("\u3000", " ").replace("\u200b", "").replace("\ufeff", "")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"（\s*）", "（）", text)
    text = re.sub(rf"(?<=[{CJK}]) (?=[{CJK}{CJK_PUNCT}])", "", text)
    text = re.sub(rf"(?<=[{CJK_PUNCT}]) (?=[{CJK}])", "", text)
    return text.strip()


def _node_text(element) -> str:
    if element is None:
        return ""
    return normalize_text("".join(element.xpath(".//text()")))


def _image_urls(element, base_url: str = "https://mooc1.chaoxing.com/") -> list[str]:
    if element is None:
        return []
    result: list[str] = []
    seen: set[str] = set()
    for raw in element.xpath(".//img/@src | .//img/@data-src"):
        src = (raw or "").strip()
        if not src or src.lower().startswith(("data:", "javascript:", "about:")):
            continue
        if src.startswith("//"):
            src = "https:" + src
        elif not re.match(r"^https?://", src, re.I):
            src = urljoin(base_url, src)
        if src not in seen:
            seen.add(src)
            result.append(src)
    return result


def _strip_option_prefix(text: str, index: int) -> str:
    match = OPTION_PREFIX_RE.match(text)
    if not match:
        return text.strip()
    label, body = match.group(1), match.group(2).strip()
    # 若题目的选项标签与位置不一致，保留原始文本，避免误删正文。
    if label != chr(65 + index):
        return text.strip()
    return body


def _normalize_answer(raw: str, qtype: str, option_count: int) -> str | bool:
    answer = normalize_text(raw)
    if qtype == "single":
        match = re.search(r"[A-H]", answer.upper())
        if not match:
            raise ParseError(f"单选题答案无法识别：{answer!r}")
        letter = match.group(0)
        if ord(letter) - 65 >= option_count:
            raise ParseError(f"单选题答案 {letter} 超出选项数量 {option_count}")
        return letter
    if qtype == "multiple":
        letters = re.findall(r"[A-H]", answer.upper())
        normalized = "".join(sorted(set(letters)))
        if len(normalized) < 2:
            raise ParseError(f"多选题答案无法识别：{answer!r}")
        if any(ord(letter) - 65 >= option_count for letter in normalized):
            raise ParseError(f"多选题答案 {normalized} 超出选项数量 {option_count}")
        return normalized
    if qtype == "judgment":
        lowered = answer.strip().lower()
        if lowered in {"对", "正确", "是", "√", "true", "1", "yes"}:
            return True
        if lowered in {"错", "错误", "否", "×", "false", "0", "no"}:
            return False
        raise ParseError(f"判断题答案无法识别：{answer!r}")
    if not answer:
        raise ParseError("题目缺少答案")
    return answer


def parse_paper_questions(html_text: str, chapter: str = "") -> list[Question]:
    """解析答案页中的全部题目。

    任何缺题干、缺选项、缺答案或答案格式异常都会抛出 ParseError，
    不静默丢弃题目，从而避免导出数量少于服务端统计。
    """

    document = HTML(html_text)
    result: list[Question] = []
    for node in document.xpath('//div[contains(concat(" ", normalize-space(@class), " "), " questionLi ") and @data]'):
        record_id = str(node.attrib.get("data") or "")
        type_nodes = node.xpath('.//h3[contains(@class,"mark_name")]//span[contains(@class,"colorShallow")]')
        raw_type = normalize_text("".join(type_nodes[0].itertext())) if type_nodes else ""
        raw_type = raw_type.strip("()（） ")
        qtype = LABEL_TYPES.get(raw_type) or LABEL_TYPES.get(raw_type.rstrip("题"))
        if not qtype:
            raise ParseError(f"暂不支持的题型：{raw_type!r}（记录 {record_id}）")

        stem_nodes = node.xpath('.//h3[contains(@class,"mark_name")]//span[contains(@class,"qtContent")]')
        if stem_nodes:
            stem_node = stem_nodes[0]
            stem = _node_text(stem_node)
            question_images = _image_urls(stem_node)
        else:
            heading = node.xpath('.//h3[contains(@class,"mark_name")]')
            if not heading:
                raise ParseError(f"题目缺少题干节点（记录 {record_id}）")
            stem = QUESTION_NUMBER_RE.sub("", _node_text(heading[0]), count=1)
            question_images = _image_urls(heading[0])
        if not stem:
            raise ParseError(f"题干为空（记录 {record_id}）")

        raw_options: list[str] = []
        option_images: list[list[str]] = []
        for option_node in node.xpath('.//ul[contains(@class,"qtDetail")]/li'):
            text = _node_text(option_node)
            images = _image_urls(option_node)
            if not text and not images:
                continue
            raw_options.append(text)
            option_images.append(images)

        options = [_strip_option_prefix(text, idx) for idx, text in enumerate(raw_options)]
        if qtype in {"single", "multiple"}:
            if len(options) < 2:
                raise ParseError(f"选择题选项少于 2 个（记录 {record_id}）")
            if any(not option for option in options):
                raise ParseError(f"存在空选项（记录 {record_id}）")

        answer_parts: list[str] = []
        answer_images: list[str] = []
        seen_images: set[str] = set()
        for ans_node in node.xpath('.//*[contains(@class,"rightAnswerContent")]'):
            answer_parts.append(_node_text(ans_node))
            for url in _image_urls(ans_node):
                if url not in seen_images:
                    seen_images.add(url)
                    answer_images.append(url)
        raw_answer = "\n".join(part for part in answer_parts if part).strip()
        if not raw_answer and not answer_images:
            raise ParseError(f"题目缺少答案节点（记录 {record_id}）")
        if not raw_answer:
            raise ParseError(f"题目答案为空（记录 {record_id}）")
        answer = _normalize_answer(raw_answer, qtype, len(options))

        meta_text = " ".join(
            _node_text(meta)
            for meta in node.xpath('.//div[contains(@class,"analysis")]')
        )
        match = re.search(r"[（(](易|中|难)[）)]", meta_text)
        if not match:
            match = re.search(r"难度[：:]\s*(易|中|难)", meta_text)
        difficulty = match.group(1) if match else ""

        analysis_parts: list[str] = []
        for analysis_node in node.xpath('.//*[contains(@class,"qtAnalysis")]'):
            text = _node_text(analysis_node)
            # 有些页面会把“难易度”元信息也放入 qtAnalysis；它不是解析正文。
            if text and not re.fullmatch(r"(?:难易度[：:]\s*)?\d\.\d-\d\.\d\s*[（(][易中难][）)]", text):
                analysis_parts.append(text)
        analysis = "\n".join(dict.fromkeys(analysis_parts))

        result.append(
            Question(
                category=normalize_text(chapter),
                type=qtype,
                question=stem,
                options=options,
                answer=answer,
                difficulty=difficulty,
                analysis=analysis,
                question_images=question_images,
                option_images=option_images,
                answer_images=answer_images,
                record_id=record_id,
            )
        )
    return result
