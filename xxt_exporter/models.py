"""核心数据模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

TYPE_LABELS: dict[str, str] = {
    "single": "单选题",
    "multiple": "多选题",
    "judgment": "判断题",
    "fill": "填空题",
    "big": "简答题",
}

LABEL_TYPES: dict[str, str] = {label: key for key, label in TYPE_LABELS.items()}
LABEL_TYPES.update(
    {
        "单项选择": "single",
        "多项选择": "multiple",
        "是非题": "judgment",
        "填空": "fill",
        "简答": "big",
        "论述": "big",
    }
)


@dataclass(frozen=True)
class Portal:
    """新版题库自测入口。"""

    fid: str
    school: str
    app_name: str
    url: str


@dataclass(frozen=True)
class Course:
    """自测入口中的一门课程。"""

    course_id: str
    class_id: str
    title: str
    creator: str = ""
    created_date: str = ""
    enc: str = field(default="", repr=False)
    portal_url: str = ""


@dataclass(frozen=True)
class CourseContext:
    """进入新版自测后获得的本课程请求参数。"""

    course_id: str
    class_id: str
    cpi: str
    course_title: str = ""


@dataclass(frozen=True)
class BankDirectory:
    """题库目录（一个批次的选择单元）。"""

    chapter: str
    name: str
    dir_ids: tuple[int, ...]
    count: int


@dataclass(frozen=True)
class TypeCount:
    name: str
    type_code: int
    count: int
    type_id: int = 0

    @property
    def normalized_type(self) -> str:
        label = self.name.replace("题", "").strip()
        return LABEL_TYPES.get(self.name) or LABEL_TYPES.get(label) or LABEL_TYPES.get(label + "题") or self.name


@dataclass(frozen=True)
class DifficultyCount:
    name: str
    easy_code: int
    count: int


@dataclass(frozen=True)
class BankTokens:
    """创建临时自测卷和读取试卷所需的一次性页面参数。"""

    openc: str = field(repr=False)
    exam_enc: str = field(repr=False)
    t: str = field(repr=False)


@dataclass(frozen=True)
class BankPreview:
    total: int
    directories: tuple[BankDirectory, ...]
    types: tuple[TypeCount, ...]
    difficulties: tuple[DifficultyCount, ...]
    tokens: BankTokens

    @property
    def directory_total(self) -> int:
        return sum(item.count for item in self.directories)


@dataclass
class Question:
    """解析并规范化后的一道题。"""

    category: str
    type: str
    question: str
    options: list[str] = field(default_factory=list)
    answer: str | bool = ""
    difficulty: str = ""
    analysis: str = ""
    question_images: list[str] = field(default_factory=list)
    option_images: list[list[str]] = field(default_factory=list)
    answer_images: list[str] = field(default_factory=list)
    record_id: str = field(default="", repr=False)

    @property
    def type_label(self) -> str:
        return TYPE_LABELS.get(self.type, self.type)

    @property
    def option_map(self) -> dict[str, str]:
        return {chr(65 + idx): text for idx, text in enumerate(self.options)}

    @property
    def answer_display(self) -> str:
        if self.type == "judgment" and isinstance(self.answer, bool):
            return "对" if self.answer else "错"
        if self.type == "multiple" and isinstance(self.answer, str):
            return "、".join(self.answer)
        return str(self.answer)

    def to_record(self, number: int) -> dict[str, Any]:
        record: dict[str, Any] = {
            "number": number,
            "category": self.category,
            "type": self.type,
            "type_label": self.type_label,
            "difficulty": self.difficulty,
            "question": self.question,
            "options": self.option_map,
            "answer": self.answer,
            "answer_display": self.answer_display,
        }
        if self.analysis:
            record["analysis"] = self.analysis
        if self.question_images:
            record["question_images"] = list(self.question_images)
        if any(self.option_images):
            record["option_images"] = [list(item) for item in self.option_images]
        if self.answer_images:
            record["answer_images"] = list(self.answer_images)
        return record
