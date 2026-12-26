import unittest
from collections import Counter

from xxt_exporter.bank import plan_directory_batches, validate_questions
from xxt_exporter.errors import ExportError
from xxt_exporter.models import (
    BankDirectory,
    BankPreview,
    BankTokens,
    CourseContext,
    DifficultyCount,
    Question,
    TypeCount,
)


TOKENS = BankTokens(openc="o", exam_enc="e", t="1")
CONTEXT = CourseContext(course_id="100", class_id="200", cpi="300", course_title="测试课程")


def preview(total, dirs, types=(), difficulties=()):
    return BankPreview(
        total=total,
        directories=tuple(BankDirectory(chapter=name, name=name, dir_ids=(idx,), count=count) for idx, (name, count) in enumerate(dirs, 1)),
        types=tuple(types),
        difficulties=tuple(difficulties),
        tokens=TOKENS,
    )


class BankPlanningTests(unittest.TestCase):
    def test_real_shape_plans_eight_chapter_batches(self):
        counts = [("导论", 67), ("第一章", 285), ("第二章", 226), ("第三章", 192), ("第四章", 180), ("第五章", 99), ("第六章", 82), ("第七章", 46)]
        p = preview(1177, counts)
        batches = plan_directory_batches(p, max_batch_size=500)
        self.assertEqual([(b.chapter, b.count) for b in batches], counts)
        self.assertEqual(sum(b.count for b in batches), 1177)

    def test_same_chapter_small_directories_can_share_a_batch(self):
        p = preview(5, [("第一章", 2), ("第一章", 3)])
        batches = plan_directory_batches(p, max_batch_size=4)
        self.assertEqual([(b.chapter, b.count) for b in batches], [("第一章", 2), ("第一章", 3)])
        batches = plan_directory_batches(p, max_batch_size=5)
        self.assertEqual([(b.chapter, b.count) for b in batches], [("第一章", 5)])

    def test_unclassified_questions_are_rejected_explicitly(self):
        with self.assertRaisesRegex(ExportError, "未归入任何目录"):
            plan_directory_batches(preview(1190, [("导论", 67)]))

    def test_directory_larger_than_limit_is_rejected(self):
        with self.assertRaisesRegex(ExportError, "超过单批上限"):
            plan_directory_batches(preview(600, [("第一章", 600)]), max_batch_size=500)


class ValidationTests(unittest.TestCase):
    def make_questions(self):
        return [
            Question(category="导论", type="single", question="甲", options=["a", "b", "c", "d"], answer="A", difficulty="易"),
            Question(category="导论", type="judgment", question="乙", options=["对", "错"], answer=True, difficulty="易"),
            Question(category="导论", type="judgment", question="丙", options=["对", "错"], answer=False, difficulty="中"),
        ]

    def make_preview(self):
        return preview(
            3,
            [("导论", 3)],
            [TypeCount("单选题", 0, 1), TypeCount("判断题", 3, 2)],
            [DifficultyCount("易", 0, 2), DifficultyCount("中", 1, 1)],
        )

    def test_matching_statistics_pass(self):
        validate_questions(self.make_questions(), CONTEXT, self.make_preview())

    def test_missing_question_fails(self):
        with self.assertRaisesRegex(ExportError, "导出数量不一致"):
            validate_questions(self.make_questions()[:-1], CONTEXT, self.make_preview())

    def test_wrong_type_count_fails(self):
        questions = self.make_questions()
        questions[1].type = "single"
        questions[1].options = ["a", "b"]
        questions[1].answer = "A"
        with self.assertRaisesRegex(ExportError, "题型统计不一致"):
            validate_questions(questions, CONTEXT, self.make_preview())

    def test_wrong_difficulty_count_fails(self):
        questions = self.make_questions()
        questions[0].difficulty = "难"
        with self.assertRaisesRegex(ExportError, "难度统计不一致"):
            validate_questions(questions, CONTEXT, self.make_preview())


if __name__ == "__main__":
    unittest.main()
