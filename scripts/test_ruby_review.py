import csv
import io
import unittest
from unittest.mock import patch

from ruby_corpus import Evidence
from ruby_joyo import outside
from ruby_review import JOYO, load_entries, main, matcher, recommend, review


def chapter(body):
    return f'<article lang="ja">\n  <h1>第一章　仮</h1>\n  <p>{body}</p>\n</article>\n'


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
                         ["初出"] * 4 + ["要文脈"])

    def test_readings_with_okurigana(self):
        rows = self.rows("呉へ。呉れた。呉れと。拭わせて。拭わせながら。担いで。翔り。四つ這い。")
        self.assertEqual([r[5] for r in rows], [
            "", "呉《く》", "呉《く》", "拭《ぬぐ》", "拭《ぬぐ》",
            "担《かつ》", "翔《かけ》", "四《よ》 這《ば》"])
        self.assertEqual(self.entries["呉"]["segments"][0]["reading"], "ご")
        self.assertEqual([r[3] for r in self.rows("何日。布衣。")], ["要文脈"] * 2)

    def test_positions_and_reset(self):
        rows = self.rows("# 子龍", "", "　子龍は子龍。")
        self.assertEqual([r[:4] for r in rows], [
            (3, 2, "子龍", "初出"), (3, 5, "子龍", "再出")])
        self.assertEqual(self.rows("子龍")[0][3], "初出")

    def test_recommend_without_examples(self):
        rows = self.rows("秭帰 秭帰 子龍 成都 劉備 案 掾 掾 掾史 県丞")
        self.assertEqual([recommend(*r[2:5], "—", "比較例なし") for r in rows],
                         ["原則付与", "個別検討", "原則付与", "省略", "原則付与",
                          "保留", "毎回付与", "毎回付与", "毎回付与", "省略"])
        for word, category, expected in [
            ("舫い", "word", "付与を優先検討"), ("歩く", "word", "個別検討"),
            ("建興", "era", "個別検討"), ("丞相", "office", "原則付与"),
        ]:
            self.assertEqual(recommend(word, "初出", category, "—", "比較例なし"), expected)

    def test_recommend_score_boundaries(self):
        self.assertEqual([recommend("秭帰", "初出", "place", p, "読み照合")
                          for p in (0, 59.9, 60, 79.9, 80, 100)],
                         ["原則省略", "原則省略", "個別検討", "個別検討", "原則付与", "原則付与"])
        self.assertEqual(recommend("秭帰", "初出", "place", "—", "未集計"), "個別検討")
        self.assertEqual(recommend("案", "要文脈", "机か", 100, "読み照合"), "保留")

    def test_unregistered_recommendations_without_guessing_readings(self):
        del self.entries["鄭"], self.entries["水"]
        state, rare, common = self.rows("鄭。𠮷。水。")
        self.assertEqual(state[3:6], ("登録検討", "常用漢字表外 鄭", ""))
        for row in state, rare:
            for basis in "未集計", "比較例なし":
                self.assertEqual(recommend(*row[2:5], "—", basis), "付与を優先検討")
        self.assertEqual(recommend(*common[2:5], "—", "未集計"), "個別検討")
        for row in state, rare, common:
            self.assertEqual([recommend(*row[2:5], p, "表記のみ") for p in (0, 60, 80)],
                             ["原則省略", "個別検討", "原則付与"])

    def test_pending_names_and_adopted_readings(self):
        for word in ("張遼", "漢嘉"):
            self.entries[word]["status"] = "pending"
            self.entries[word]["segments"][0]["reading"] = None
        rows = self.rows("張遼。漢嘉。夙夜。創めた。策ち。策。")
        self.assertEqual([r[3:6] for r in rows[:2]], [
            ("読み待ち", "person", ""), ("読み待ち", "place", "")])
        self.assertEqual([r[5] for r in rows[2:]], ["夙夜《しゅくや》", "創《はじ》", "策《むちう》", "策《さく》"])

    def test_default_output_includes_high_scoring_unregistered_words(self):
        ev = Evidence()
        ev.add("あまあし")
        table = {"雨脚": {("甲", "一"): ev}}
        with (patch("sys.argv", ["ruby_review.py", "sample.xml"]),
              patch("pathlib.Path.read_text", return_value=chapter("雨脚。水。雨脚。鄭。")),
              patch("ruby_review.load_entries", return_value={}),
              patch("ruby_review.read_table", return_value={}),
              patch("ruby_review.unregistered_table", return_value=table),
              patch("sys.stdout", new_callable=io.StringIO) as output):
            main()
        rows = csv.DictReader(io.StringIO(output.getvalue()), delimiter="\t")
        self.assertEqual([(r["表記"], r["単語帳の読み"], r["推奨判定"]) for r in rows],
                         [("雨脚", "", "原則付与"), ("鄭", "", "付与を優先検討")])

    def hyogai(self, body, *options):
        with (patch("sys.argv", ["ruby_review.py", "--hyogai", "sample.xml", *options]),
              patch("pathlib.Path.read_text", return_value=chapter(body)),
              patch("ruby_review.load_entries", return_value=self.entries),
              patch("ruby_review.read_table", return_value={}),
              patch("ruby_review.unregistered_table", return_value={}),
              patch("sys.stdout", new_callable=io.StringIO) as output):
            main()
        return list(csv.DictReader(io.StringIO(output.getvalue()), delimiter="\t"))

    def test_joyo_readings_and_appendix(self):
        for base, rt in [("事", "こと"), ("事", "ジ"), ("如", "にょ"), ("今朝", "けさ"),
                         ("明日", "あす"), ("一人", "ひとり"), ("手紙", "てがみ"), ("魚河岸", "うおがし"),
                         ("学校", "がっこう"), ("時々", "ときどき"), ("読", "よ"),
                         ("剥", "は"), ("全", "まっと"), ("鄭", "てい")]:
            self.assertFalse(outside(base, rt), (base, rt))
        for base, rt in [("事", "つか"), ("如", "ごと"), ("報", "しら"), ("明日", "あした"),
                         ("御", "お"), ("為", "な"), ("降", "くだ"), ("口説", "くど")]:
            self.assertTrue(outside(base, rt), (base, rt))

    def test_hyogai_first_per_reading_and_chapter(self):
        body = "事に従い、これに事うること父の如くせよ。事えて、事える。"
        rows = self.hyogai(body, "second.xml")
        self.assertEqual([(r["位置"], r["単語帳の読み"], r["推奨判定"]) for r in rows],
                         [(f"{p}.xml:3:{i}", rt, "原則付与") for p in ("sample", "second")
                          for i, rt in [(9, "事《つか》"), (16, "如《ごと》")]])
        self.assertEqual(recommend("事うる", "初出", "word", 0, "読み照合", hyogai=True), "原則付与")

    def test_hyogai_existing_ruby_and_later_marker(self):
        body = ('<span class="footnote">事うる。</span><em>今</em><br />'
                '<span data-speaker="孔明">「<ruby>事<rt>つか</rt></ruby>えて、事うる」</span>')
        self.assertEqual(self.hyogai(body), [])
        rows = self.hyogai(body, "--all", "--word", "事")
        self.assertEqual([(r["位置"], r["本文ルビ"], r["表外読み"]) for r in rows],
                         [("sample.xml:3:4", "事《つか》", "付与済み"), ("sample.xml:3:8", "", "再出")])
        rows = self.hyogai("為すなかれ。<ruby>為<rt>な</rt></ruby>さずんば。")
        self.assertEqual([r["表記"] for r in rows], ["為す"])

    def test_hyogai_keeps_unresolved_context_and_respects_exclusions(self):
        self.entries["報せ"]["status"] = "pending"
        self.entries["仮名"] = dict(status="documented", category="word", segments=[dict(text="仮名")])
        rows = self.hyogai("雨が降った。敵に降った。孔明。成都。軍司馬。仮名。報せ。預ける。")
        self.assertEqual([(r["表記"], r["表外読み"], r["推奨判定"]) for r in rows],
                         [("降っ", "要文脈", "保留")]*2)

    def test_hyogai_new_reading_and_partial_ruby(self):
        self.entries["父さん"] = dict(status="documented", category="word", segments=[
            dict(text="父", reading="とう"), dict(text="さん")])
        self.assertEqual(self.hyogai("父さん。<ruby>父<rt>とう</rt></ruby>さん。", "--all"), [])
        self.entries["海と空"] = dict(status="documented", category="word", segments=[
            dict(text="海", reading="うみ"), dict(text="と"), dict(text="空", reading="うつろ")])
        rows = self.hyogai("<ruby>海<rt>うみ</rt></ruby>と空。")
        self.assertEqual([(r["表記"], r["表外読み"]) for r in rows], [("海と空", "初出")])

    def test_hyogai_incompatible_with_variants(self):
        with patch("sys.stderr", new_callable=io.StringIO), self.assertRaises(SystemExit):
            self.hyogai("事うる。", "--variants")

    def test_ambiguous(self):
        rows = self.rows("案の上。文の案。甲を。甲未支給。蕭定公。蕭定。")
        self.assertEqual([(r[2], r[3]) for r in rows if r[2] in ("甲", "案", "蕭定")],
                         [("案", "要文脈")]*2 + [("甲", "要文脈")]*2
                         + [("蕭定", "要文脈"), ("蕭定", "初出")])

    def test_readings_in_context(self):
        rows = [r for r in self.rows("戈を、右の戈。干戈。廂房。矢鏃。鏃。剝いて。剝がして。")
                if r[2] != "右"]
        self.assertEqual([r[3] for r in rows[:2]], ["要文脈", "要文脈"])
        self.assertEqual([r[5] for r in rows[2:]], [
            "干戈《かんか》", "廂房《しょうぼう》", "矢鏃《しぞく》", "鏃《やじり》",
            "剝《む》", "剝《は》"])

    def test_shoes_and_state_of_zheng(self):
        rows = self.rows("履き、鄭の人が履を買う。履いて、履いた。履の底。履。")
        self.assertEqual([(r[2], r[3], r[5]) for r in rows if r[2] in ("履", "鄭")], [
            ("履", "不要", ""), ("鄭", "初出", "鄭《てい》"),
            ("履", "初出", "履《くつ》"), ("履", "不要", ""), ("履", "不要", ""),
            ("履", "再出", "履《くつ》"), ("履", "要文脈", "履《くつ》")])

    def test_context_dependent_kun_readings(self):
        rows = self.rows("秋に。危急存亡の秋。")
        self.assertEqual([(r[3], r[5]) for r in rows if r[2] == "秋"],
                         [("要文脈", "秋《とき》")]*2)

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
        del self.entries["舫"], self.entries["水"]
        rows = self.rows("舫い。舫う。水。𠮷。")
        self.assertEqual(rows[0][5], "舫《もや》")
        self.assertEqual([r[3] for r in rows[1:]], ["登録検討", "通常", "登録検討"])


if __name__ == "__main__":
    unittest.main()
