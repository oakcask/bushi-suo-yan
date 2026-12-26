import unittest

from ruby_review import JOYO, load_entries, matcher, review


class RubyReviewTest(unittest.TestCase):
    def setUp(self):
        self.entries = load_entries()

    def rows(self, *lines):
        return list(review(lines, self.entries, matcher(self.entries)))

    def test_joyo_names_and_offices(self):
        self.assertEqual(len(JOYO), 2136)
        words = "孔明 玄徳 孫権 成都 司馬 軍司馬"
        rows = self.rows(words)
        self.assertEqual([(r[2], r[3], r[5]) for r in rows],
                         [(word, "不要", "") for word in words.split()])
        self.assertEqual(self.rows("玄徳公")[0][3], "不要")
        self.assertEqual([r[3] for r in self.rows("劉備 荊州 丞相 建興 案")],
                         ["読み待ち"] * 4 + ["要文脈"])

    def test_positions_and_reset(self):
        rows = self.rows("# 子龍", "", "　子龍は子龍。")
        self.assertEqual([r[:4] for r in rows], [
            (3, 2, "子龍", "初出"), (3, 5, "子龍", "再出")])
        self.assertEqual(self.rows("子龍")[0][3], "初出")

    def test_ambiguous(self):
        rows = self.rows("案の上。文の案。甲を。甲未支給。蕭定公。蕭定。")
        self.assertEqual([(r[2], r[3]) for r in rows if r[2] in ("甲", "案", "蕭定")],
                         [("案", "要文脈")]*2 + [("甲", "要文脈")]*2
                         + [("蕭定", "要文脈"), ("蕭定", "初出")])

    def test_readings_in_context(self):
        rows = [r for r in self.rows("戈を、右の戈。干戈。廂房。矢鏃。鏃。剝いて。剝がして。")
                if r[3] != "通常"]
        self.assertEqual([r[3] for r in rows[:2]], ["要文脈", "要文脈"])
        self.assertEqual([r[5] for r in rows[2:]], [
            "干戈《かんか》", "廂房《しょうぼう》", "矢鏃《しぞく》", "鏃《やじり》",
            "剝《む》", "剝《は》"])

    def test_exclusions(self):
        words = "手の甲 札甲 足の甲 爪の甲 甲斐 兵甲 甲兵 案内 案外 実施案 案じ"
        self.assertEqual([(r[2], r[3]) for r in self.rows(words)],
                         [(word, "不要") for word in words.split()])

    def test_pending_longest_and_crossing(self):
        self.entries["子龍公"] = dict(status="pending", category="person")
        self.assertEqual(self.rows("子龍公")[0][2:6], ("子龍公", "読み待ち", "person", ""))
        self.entries["龍君"] = dict(status="pending", category="word")
        self.assertEqual(self.rows("子龍君")[0][2:4], ("子龍君", "要文脈"))

    def test_segments(self):
        self.entries["舫い"] = dict(status="documented", category="word",
                                  segments=[dict(text="舫", reading="もや"), dict(text="い")])
        rows = self.rows("舫い。舫う。水。𠮷。")
        self.assertEqual(rows[0][5], "舫《もや》")
        self.assertEqual([r[3] for r in rows[1:]], ["登録検討", "通常", "登録検討"])


if __name__ == "__main__":
    unittest.main()
