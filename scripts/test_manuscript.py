from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import manuscript as ms
from voice_review import extract_source


SAMPLE = """<article lang="ja">
  <h1>第一章　遺命</h1>
  <p><ruby>孔明<rt>こうめい</rt></ruby>は<em>筆</em>を置いた。<a href="#fn1">注1</a></p>
  <hr />
  <p>「はい」</p>
  <hr class="space" />
  <p>『甲&amp;乙<br />丙』</p>
  <aside id="fn1">注1　脚注。</aside>
</article>
"""


class ManuscriptTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        folder = self.root / "manuscript"
        folder.mkdir()
        self.path = folder / "chapter-01.xml"
        self.path.write_text(SAMPLE, encoding="utf-8")
        (folder / "preview.css").touch()
        (folder / "preview.js").touch()
        self.index = folder / "README.md"
        index = "## 第一部　忠臣\n- [第一章　遺命](chapter-01.xml)\n"
        self.index.write_text(index, encoding="utf-8")
        ideas = self.root / "docs/ideas"
        ideas.mkdir(parents=True)
        (ideas / "README.md").write_text(index.replace(".xml", ".md"), encoding="utf-8")

    def test_preview(self):
        out = self.root / ".preview"
        ms.preview(ms.validate(self.root), out)
        self.assertIn('href="chapter-01.html"', (out / "index.html").read_text(encoding="utf-8"))
        html = (out / "chapter-01.html").read_text(encoding="utf-8")
        for fragment in ('class="vertical"', 'id="pager"', '次のページ', '前のページ',
                         '横書きにする', '../manuscript/preview.js',
                         '<p><ruby>孔明<rt>こうめい</rt></ruby>', '<p class="flush">「はい」',
                         '<p class="flush">『甲&amp;乙<br>丙』', '<hr>', '<hr class="space">',
                         'href="#fn1"', '<aside id="fn1">', '../manuscript/preview.css'):
            self.assertIn(fragment, html)

    def test_review(self):
        rows = ms.review_text(self.path, SAMPLE).splitlines()
        self.assertEqual(rows, ["", "", "孔明は筆を置いた。", "＊", "「はい」", "＊", "『甲&乙 丙』", "", ""])
        data = extract_source(self.path, "孔明", root=self.root)
        self.assertEqual([(u["line"], u["scene"]) for u in data["units"]],
                         [(3, "scene-1"), (5, "scene-2"), (7, "scene-3")])

    def test_invalid_blocks(self):
        for block in ('<p data-speaker="x">文</p>', '<h2>節</h2>', '<p>　文</p>', '本文',
                      '<p>文\n続き</p>', '<p>甲</p><p>乙</p>', '<p>＊</p>', '<p>文', '<p />',
                      '<p><ruby>甲<rt /></ruby></p>', '<p><ruby>乙</ruby></p>',
                      '<p><span>甲</span></p>', '<p><!--メモ-->文</p>', '<hr />',
                      '<p>文<a href="#fn2">注2</a></p>', '<p><rt>甲</rt></p>'):
            with self.subTest(block=block), self.assertRaises(ValueError):
                ms.parse(SAMPLE.replace('<p>「はい」</p>', block))

    def test_structure(self):
        for old, new in (('id="fn1"', 'id="fn2"'), ('</article>', '  <aside id="fn1">重複</aside>\n</article>'),
                         ('</article>', '  <p>注の後</p>\n</article>'), ('遺命', '義士'),
                         ('<article lang="ja">', '<article>'), ('<hr />', '<hr class="other" />')):
            with self.subTest(new=new), self.assertRaises(ValueError):
                ms.parse(SAMPLE.replace(old, new), "第一章　遺命")

    def test_index_and_filename(self):
        self.index.write_text("", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "README"):
            ms.validate(self.root)
        self.path.rename(self.path.with_suffix(".md"))
        with self.assertRaisesRegex(ValueError, "ファイル名"):
            ms.validate(self.root)
