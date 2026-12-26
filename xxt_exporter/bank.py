"""全量题库导出编排与完整性校验。"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from .client import ChaoxingClient
from .errors import ExportError
from .models import BankPreview, CourseContext, Question
from .parser import parse_paper_questions


@dataclass(frozen=True)
class DirectoryBatch:
    chapter: str
    selections: tuple[tuple[tuple[int, ...], int], ...]
    count: int

    def select_dirs_payload(self) -> list[dict[str, Any]]:
        return [{"selectNum": count, "dirs": list(ids)} for ids, count in self.selections]


@dataclass(frozen=True)
class FetchResult:
    questions: list[Question]
    batch_count: int
    temporary_titles: tuple[str, ...]


def plan_directory_batches(preview: BankPreview, max_batch_size: int = 500) -> list[DirectoryBatch]:
    """把题库目录规划为若干张不超过单卷上限的临时自测卷。

    同一章节的相邻目录可以合入同一批；跨章节不合批，确保返回的题目能可靠
    归入各自章节。当前工具只对目录覆盖全部题量的题库做全量抓取，存在
    “未归类散题”时会明确报错而不是静默漏题。
    """

    if max_batch_size <= 0:
        raise ValueError("max_batch_size 必须大于 0")
    if preview.total <= 0:
        return []
    if preview.directory_total > preview.total:
        raise ExportError(
            f"题库目录合计 {preview.directory_total} 超过服务端总量 {preview.total}，拒绝继续以免重复抓取"
        )
    if preview.directory_total < preview.total:
        missing = preview.total - preview.directory_total
        raise ExportError(
            f"题库中有 {missing} 题未归入任何目录，当前版本无法保证这部分题目的完整性"
        )
    for directory in preview.directories:
        if directory.count > max_batch_size:
            raise ExportError(
                f"目录 [{directory.name}] 有 {directory.count} 题，超过单批上限 {max_batch_size}，"
                "请调大 --max-batch-size 后重试"
            )

    batches: list[DirectoryBatch] = []
    current_chapter: str | None = None
    current: list[tuple[tuple[int, ...], int]] = []
    current_count = 0
    for directory in preview.directories:
        if current and (directory.chapter != current_chapter or current_count + directory.count > max_batch_size):
            batches.append(DirectoryBatch(current_chapter or "默认章节", tuple(current), current_count))
            current = []
            current_count = 0
        current_chapter = directory.chapter
        current.append((directory.dir_ids, directory.count))
        current_count += directory.count
    if current:
        batches.append(DirectoryBatch(current_chapter or "默认章节", tuple(current), current_count))
    return batches


def validate_questions(
    questions: list[Question],
    context: CourseContext,
    preview: BankPreview,
) -> None:
    """用服务端提供的独立统计验证导出结果，防止静默漏题或解析错误。"""

    if len(questions) != preview.total:
        raise ExportError(f"导出数量不一致：服务端题库 {preview.total} 题，实际解析 {len(questions)} 题")
    empty_questions = sum(not item.question.strip() for item in questions)
    empty_answers = sum(not item.answer_display.strip() for item in questions)
    if empty_questions or empty_answers:
        raise ExportError(f"导出结果存在空题干 {empty_questions} 条、空答案 {empty_answers} 条")

    expected_by_chapter: Counter[str] = Counter()
    for directory in preview.directories:
        expected_by_chapter[directory.chapter] += directory.count
    actual_by_chapter = Counter(item.category for item in questions)
    if dict(actual_by_chapter) != dict(expected_by_chapter):
        raise ExportError(
            f"分章题量不一致：接口目录 {dict(expected_by_chapter)}，实际解析 {dict(actual_by_chapter)}"
        )

    actual_types = Counter(item.type for item in questions)
    if preview.types and sum(item.count for item in preview.types) == preview.total:
        expected_types = Counter()
        for item in preview.types:
            expected_types[item.normalized_type] += item.count
        if dict(actual_types) != dict(expected_types):
            raise ExportError(
                f"题型统计不一致：服务端 {dict(expected_types)}，实际解析 {dict(actual_types)}"
            )

    if preview.difficulties and sum(item.count for item in preview.difficulties) == preview.total:
        actual_difficulties = Counter(item.difficulty for item in questions)
        expected_difficulties = Counter({item.name: item.count for item in preview.difficulties})
        if dict(actual_difficulties) != dict(expected_difficulties):
            raise ExportError(
                "难度统计不一致："
                f"服务端 {dict(expected_difficulties)}，实际解析 {dict(actual_difficulties)}"
            )


def fetch_all_questions(
    client: ChaoxingClient,
    context: CourseContext,
    preview: BankPreview,
    *,
    max_batch_size: int = 500,
    poll_interval: float = 1.2,
    max_polls: int = 45,
    max_retries: int = 2,
    progress: Callable[[int, int, str], None] | None = None,
) -> FetchResult:
    """按目录分批取得整库题目，并在结束后核对临时试卷清理情况。"""

    batches = plan_directory_batches(preview, max_batch_size=max_batch_size)
    run_tag = datetime.now().strftime("%m%d%H%M%S")
    all_questions: list[Question] = []
    titles: list[str] = []
    for index, batch in enumerate(batches, 1):
        title = f"xxt_export_{run_tag}_{index:02d}"
        titles.append(title)
        if progress:
            progress(index - 1, len(batches), f"抓取 {batch.chapter}（{batch.count} 题）")
        questions = client.fetch_question_batch(
            context,
            preview.tokens,
            title=title,
            select_dirs=batch.select_dirs_payload(),
            expected_count=batch.count,
            chapter=batch.chapter,
            parser=parse_paper_questions,
            poll_interval=poll_interval,
            max_polls=max_polls,
            max_retries=max_retries,
        )
        all_questions.extend(questions)
        if progress:
            progress(index, len(batches), f"{batch.chapter} 完成，累计 {len(all_questions)} 题")

    validate_questions(all_questions, context, preview)

    # 最后再读取一次自测列表，确认本次创建的临时卷均已清理。
    list_html = client.selftest_list_html(context)
    leftovers = [title for title in titles if title in list_html]
    if leftovers:
        raise ExportError(
            "临时自测卷清理不完整，请到学习通“自测”中手动删除以下试卷："
            + "、".join(leftovers)
        )
    return FetchResult(questions=all_questions, batch_count=len(batches), temporary_titles=tuple(titles))
