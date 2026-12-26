import unittest

from xxt_exporter.errors import ParseError
from xxt_exporter.parser import normalize_text, parse_paper_questions


PAPER_HTML = """
<html><body>
  <div class="questionLi" data="record-1">
    <h3 class="mark_name colorDeep">1. <span class="colorShallow">(单选题)</span>
      <span class="qtContent">在资本主义发展的初期，所有权与控 制权统一于资本家自身。这表明（ ）。</span>
    </h3>
    <ul class="qtDetail">
      <li>A. 法人资本所有制</li><li>B. 私人股份资本所有制</li>
      <li>C. 资本主义生产资料私有制</li><li>D. 私人资本所有制</li>
    </ul>
    <div class="rightAnswerContent">D</div>
    <div class="analysis">难易度：\n0.8-1.0 (易)</div>
  </div>
  <div class="questionLi" data="record-2">
    <h3 class="mark_name colorDeep">2. <span class="colorShallow">(多选题)</span>
      <span class="qtContent">科学社会主义自产生之后逐步发展。下列说法正确的有（ ）。</span>
    </h3>
    <ul class="qtDetail">
      <li>A. 第一项</li><li>B. 第二项</li><li>C. 第三项</li><li>D. 第四项</li>
    </ul>
    <div class="rightAnswerContent">C、B</div>
    <div class="analysis">难易度：0.3-0.7 (中)</div>
  </div>
  <div class="questionLi" data="record-3">
    <h3 class="mark_name colorDeep">3. <span class="colorShallow">(判断题)</span>
      <span class="qtContent">观察世界需要马克思主义的的长远眼光和战略定力。</span>
    </h3>
    <ul class="qtDetail"><li>A. 对</li><li>B. 错</li></ul>
    <div class="rightAnswerContent">对</div>
    <div class="analysis">难易度：\n0.1-0.2 (难)</div>
  </div>
  <div class="questionLi" data="record-4">
    <h3 class="mark_name colorDeep">4. <span class="colorShallow">(判断题)</span>
      <span class="qtContent">这是一个错误的说法。</span>
    </h3>
    <ul class="qtDetail"><li>A. 对</li><li>B. 错</li></ul>
    <div class="rightAnswerContent">错</div>
    <div class="analysis">难易度：0.8-1.0 (易)</div>
  </div>
</body></html>
"""


class ParserTests(unittest.TestCase):
    def test_normalizes_layout_spaces_without_rewriting_source_wording(self):
        self.assertEqual(normalize_text("所有权与控 制权（ ）"), "所有权与控制权（）")
        self.assertEqual(normalize_text("没有 “无果之因” 也没有 “无因之果”"), "没有“无果之因”也没有“无因之果”")
        self.assertEqual(normalize_text("有目的的 实践活动"), "有目的的实践活动")
        self.assertIn("的的", normalize_text("马克思主义的的长远眼光"))

    def test_parses_all_types_answers_and_difficulties(self):
        result = parse_paper_questions(PAPER_HTML, "导论")
        self.assertEqual(len(result), 4)
        self.assertEqual([q.type for q in result], ["single", "multiple", "judgment", "judgment"])
        self.assertEqual([q.answer for q in result], ["D", "BC", True, False])
        self.assertEqual([q.difficulty for q in result], ["易", "中", "难", "易"])
        self.assertEqual(result[0].options, ["法人资本所有制", "私人股份资本所有制", "资本主义生产资料私有制", "私人资本所有制"])
        self.assertEqual(result[0].answer_display, "D")
        self.assertEqual(result[1].answer_display, "B、C")
        self.assertEqual(result[2].answer_display, "对")
        self.assertEqual(result[3].answer_display, "错")
        self.assertEqual(result[0].question, "在资本主义发展的初期，所有权与控制权统一于资本家自身。这表明（）。")
        self.assertIn("的的", result[2].question)
        self.assertEqual(result[0].category, "导论")
        self.assertEqual(result[0].analysis, "")
        self.assertEqual(result[2].record_id, "record-3")

    def test_missing_answer_is_an_error_not_a_silent_drop(self):
        broken = PAPER_HTML.replace('<div class="rightAnswerContent">D</div>', "")
        with self.assertRaisesRegex(ParseError, "缺少答案"):
            parse_paper_questions(broken, "导论")

    def test_invalid_choice_answer_is_an_error(self):
        broken = PAPER_HTML.replace('<div class="rightAnswerContent">D</div>', '<div class="rightAnswerContent">Z</div>', 1)
        with self.assertRaisesRegex(ParseError, "答案无法识别"):
            parse_paper_questions(broken, "导论")


if __name__ == "__main__":
    unittest.main()
