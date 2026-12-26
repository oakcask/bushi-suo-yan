import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ruby_corpus as rc


def xhtml(body):
    return f"""<html xmlns="http://www.w3.org/1999/xhtml"><body>
        <div class="main_text">{body}</div>
        <div class="bibliographical_information">底本</div></body></html>""".encode("cp932")


def ruby(word, reading):
    return f"<ruby><rb>{word}</rb><rp>（</rp><rt>{reading}</rt><rp>）</rp></ruby>"


def evidence(*labels):
    result = rc.Evidence()
    for label in labels:
        result.add(label)
    return result


class CorpusTest(unittest.TestCase):
    def test_unregistered_uses_whole_runs_and_complete_offline_groups(self):
        body = xhtml("水田。" + ruby("水", "みず") + "。空。")
        docs = [dict(author="甲", work="一", group="甲組", url="files/a"),
                dict(author="乙", work="二", group="乙組", url="files/b")]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / "a").write_bytes(body)
            (path / "sources.json").write_text(json.dumps(docs), encoding="utf-8")
            with patch.object(rc, "CACHE", path), patch.object(rc, "SOURCES", path / "sources.json"), \
                    patch.object(rc, "source_bytes", return_value=body) as fetch:
                self.assertEqual(rc.unregistered_table({"水"}), {})
                fetch.assert_not_called()
                table = rc.unregistered_table({"水", "田", "空"}, "甲組")
                fetch.assert_called_once_with(docs[0], True)
        self.assertEqual(rc.score(table["水"], None)[:7], (100, "表記のみ", 1, 1, "1/1", "1/1", 0))
        self.assertEqual(rc.score(table["田"], None)[1], "比較例なし")
        self.assertEqual(rc.score(table["空"], None)[0], 0)

    def test_parse_and_okurigana(self):
        text, marks = rc.parse_xhtml(xhtml(
            '<h3>見出し</h3>あ<span class="notes">注記</span><em>'
            + ruby("眩", "まぶ") + "しい</em><br/>" + ruby("髻", "もとどり")))
        self.assertEqual(text.strip(), "あ\n眩しい\n髻")
        i = text.index("眩")
        self.assertEqual(rc.observed(text, marks, i, i+3), "まぶしい")
        self.assertEqual(rc.observed(text, marks, i+4, i+5), "もとどり")

    def test_compounds(self):
        text, marks = rc.parse_xhtml(xhtml(ruby("趙雲", "ちょううん") + "と小皺と" + ruby("弓", "ゆみ") + "弩"))
        for start, end in [(0, 1), (4, 5), (6, 8)]:
            self.assertEqual(rc.observed(text, marks, start, end), rc.SKIP)
        self.assertEqual(rc.observed(text, marks, 3, 5), rc.PLAIN)

    def test_volumes_share_first_and_round_trip(self):
        docs = [dict(author="甲", work="物語", url=u) for u in ["第一巻", "第二巻"]]
        words = {"髻", "魏", "魏軍"}
        with patch.object(rc, "source_bytes", side_effect=[
                xhtml(ruby("髻", "もとどり") + "。魏軍"), xhtml("髻")]):
            result = rc.collect(docs, words, True)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "table.tsv"
            rc.write_table(path, words, result)
            table = rc.read_table(path)
        self.assertEqual(table["魏"], {})
        self.assertEqual(rc.score(table["髻"], None)[:6], (75, "表記のみ", 1, 1, "1/1", "1/2"))

    def test_author_balance_and_no_data(self):
        works = {("甲", "一"): evidence("かかと"), ("甲", "二"): evidence("カカト"),
                 ("乙", "三"): evidence(*([rc.PLAIN]*100))}
        self.assertEqual(rc.score(works, None)[0], 50)
        self.assertEqual(rc.score({("乙", "三"): evidence(rc.PLAIN)}, None)[0], 0)
        self.assertEqual(rc.score({}, None)[:2], ("—", "比較例なし"))
        self.assertEqual(rc.score(None, None)[:2], ("—", "未集計"))

    def test_other_readings_do_not_vote(self):
        entry = dict(status="documented", segments=[dict(text="踵", reading="かかと")])
        works = {("甲", "一"): evidence("きびす", "カカト", rc.PLAIN, rc.SKIP),
                 ("乙", "二"): evidence("くびす")}
        result = rc.score(works, entry)
        self.assertEqual(result[:7], (50, "読み照合", 1, 1, "0/0", "1/2", 1))
        self.assertIn("きびす×1", result[7])
        self.assertEqual(rc.score(works, {"status": "pending"})[5], "3/4")

    def test_snapshot(self):
        table = rc.read_table(rc.TABLE)
        sources = json.loads(rc.SOURCES.read_text(encoding="utf-8"))
        self.assertEqual(len({s["url"] for s in sources}), len(sources))
        titles = {(s["author"], s["work"]) for s in sources}
        for word, works in table.items():
            self.assertTrue(word)
            self.assertTrue(works.keys() <= titles)
            for ev in works.values():
                self.assertTrue(ev.first in ev.counts if ev.counts else not ev.first)
                self.assertTrue(all(n > 0 for n in ev.counts.values()))


if __name__ == "__main__":
    unittest.main()
