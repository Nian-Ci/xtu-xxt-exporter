import json
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

from xxt_exporter.exporters import write_exports
from xxt_exporter.models import BankDirectory, BankPreview, BankTokens, CourseContext, Question


class ExporterTests(unittest.TestCase):
    def setUp(self):
        self.context = CourseContext(course_id="1001", class_id="2002", cpi="3003", course_title="测试课程")
        self.preview = BankPreview(
            total=4,
            directories=(BankDirectory("导论", "导论", (1,), 4),),
            types=(),
            difficulties=(),
            tokens=BankTokens("o", "e", "1"),
        )
        self.questions = [
            Question("导论", "single", "单选题干", ["甲", "乙", "丙", "丁"], "C", "易"),
            Question("导论", "multiple", "多选题干", ["甲", "乙", "丙", "丁"], "AB", "中"),
            Question("导论", "judgment", "判断题一", ["对", "错"], True, "易"),
            Question("导论", "judgment", "判断题二", ["对", "错"], False, "难"),
        ]

    def test_writes_all_formats_and_matches_counts(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = write_exports(self.questions, self.context, self.preview, temporary, ["qbank", "json", "txt", "xlsx"], exported_at="2026-01-01T00:00:00+08:00")
            self.assertEqual({p.suffix for p in paths}, {".json", ".txt", ".xlsx"})
            self.assertEqual(len(paths), 4)
            stem = Path(temporary) / "测试课程_1001"
            qbank = json.loads((Path(str(stem) + ".qbank.json")).read_text(encoding="utf-8"))
            self.assertEqual(len(qbank["questions"]), 4)
            self.assertEqual(qbank["questions"][2]["answer"], True)
            self.assertNotIn("options", qbank["questions"][2])
            self.assertEqual(qbank["questions"][1]["answer"], "AB")
            payload = json.loads((Path(str(stem) + ".json")).read_text(encoding="utf-8"))
            self.assertEqual(payload["stats"]["total"], 4)
            self.assertEqual(payload["stats"]["types"], {"single": 1, "multiple": 1, "judgment": 2})
            self.assertEqual(payload["questions"][2]["answer_display"], "对")
            self.assertNotIn("id", payload["questions"][0])
            workbook = load_workbook(Path(str(stem) + ".xlsx"), read_only=True, data_only=True)
            self.assertEqual(workbook.sheetnames, ["题库", "统计"])
            rows = list(workbook["题库"].iter_rows(values_only=True))
            self.assertEqual(len(rows), 5)
            self.assertEqual(rows[0], ("序号", "章节", "题型", "难度", "题目", "A", "B", "C", "D", "答案"))
            self.assertEqual(rows[3][-1], "对")
            self.assertEqual(rows[4][-1], "错")
            workbook.close()
            text = Path(str(stem) + ".txt").read_text(encoding="utf-8-sig")
            self.assertIn("导论（4 题）", text)
            self.assertEqual(text.count("答案："), 4)

    def test_unknown_format_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(Exception, "导出格式无效"):
                write_exports(self.questions, self.context, self.preview, temporary, ["pdf"])


if __name__ == "__main__":
    unittest.main()
