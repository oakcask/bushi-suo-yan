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


BIB = """<article lang="ja">
  <h1>参考文献</h1>
  <p>凡例。</p>
  <h2>甲&amp;乙</h2>
  <ul>
    <li>著者<a href="https://example.org/?a=1&amp;b=2">書名</a>、出版社。<time>2026-01-01</time></li>
  </ul>
</article>
"""


class ManuscriptTest(unittest.TestCase):
    def test_source_labels_preserve_preview_and_speaker_offsets(self):
        original = '『臣本布衣』'
        reading = '臣は本より<ruby>布衣<rt>ふい</rt></ruby><span class="footnote">注。</span>にして。'
        row = (f'<span data-source="出師の表" data-form="漢文">{original}</span>と書き、'
               f'<span data-source="出師の表" data-form="書き下し">{reading}</span>と読んだ。')
        markup = ('<article lang="ja">\n  <h1>章</h1>\n  <p>' + row
                  + '<span data-speaker="甲">「はい」</span></p>\n</article>\n')
        bare = markup.replace(row, original + 'と書き、' + reading + 'と読んだ。')
        labels, expected = {}, {}
        self.assertEqual([ms.ET.tostring(b) for b in ms.preview_blocks(ms.parse(markup, labels=labels))],
                         [ms.ET.tostring(b) for b in ms.preview_blocks(ms.parse(bare, labels=expected))])
        self.assertEqual(labels, expected)

    def test_invalid_source_labels(self):
        for attrs in ('data-source="出師の表"', 'data-form="書き下し"',
                      'data-source=" " data-form="漢文"', 'data-source="出師の表" data-form="訳"',
                      'data-source="出師の表" data-form="漢文" data-speaker="孔明"'):
            with self.subTest(attrs=attrs), self.assertRaisesRegex(ValueError, '引用'):
                ms.parse(SAMPLE.replace('「はい」', f'<span {attrs}>『臣本布衣』</span>'))
        with self.assertRaisesRegex(ValueError, '引用'):
            ms.parse(SAMPLE.replace('「はい」', '<span data-source="出師の表" data-form="漢文"></span>'))

    def test_speaker_spans_are_invisible_and_preserve_turns(self):
        speech = '「<ruby>甲<rt>こう</rt></ruby><span class="footnote">注。</span>だ。『乙』も」'
        row = ('前。<span data-speaker="甲" data-addressee="乙">' + speech
               + '</span>と、<span data-speaker="乙">「はい」</span>「誰だ」後。')
        markup = SAMPLE.replace('「はい」', row).replace('<a href="#fn1">注1</a>', '')
        markup = markup.replace('  <aside id="fn1">注1　脚注。</aside>\n', '')
        bare = markup.replace(row, '前。' + speech + 'と、「はい」「誰だ」後。')

        def rendered(text):
            return [ms.ET.tostring(block) for block in ms.preview_blocks(ms.parse(text))]

        self.assertEqual(rendered(markup), rendered(bare))
        with TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / 'chapter.xml'
            path.write_text(markup)
            data = extract_source(path, '孔明', root)
            self.assertEqual(ms.review_text(path, markup), ms.review_text(path, bare))
            lines = [u for u in data['units'] if u['kind'] == 'dialogue']
            self.assertEqual([(u['text'], u['voice'], u['addressee']) for u in lines],
                             [('甲だ。', '甲', '乙'), ('『乙』も', '甲', '乙'),
                              ('はい', '乙', None), ('誰だ', None, None)])
            from voice_review import validate_manifest
            validate_manifest(data, root)
            lines[0]['voice'] = '乙'
            with self.assertRaisesRegex(ValueError, '本文の指定'):
                validate_manifest(data, root)

    def test_unquoted_speech_keeps_rendering_offsets_and_turns(self):
        from voice_review import validate_manifest
        phrase = '<ruby>先<rt>さき</rt></ruby>に<span class="footnote">注。</span><em>届けた</em>。読んだか'
        row = ('彼は、<span class="unquoted" data-speaker="甲" data-addressee="乙">' + phrase
               + '</span>、と訊くと、<span class="unquoted" data-speaker="乙">はい</span>と答えた。'
               '<span data-speaker="甲">「よし」</span>「何だ」')
        plain = '彼は、' + phrase + '、と訊くと、はいと答えた。「よし」「何だ」'
        markup = f'<article lang="ja">\n  <h1>章</h1>\n  <p>{row}</p>\n</article>\n'
        bare = markup.replace(row, plain)
        self.assertEqual([ms.ET.tostring(b) for b in ms.preview_blocks(ms.parse(markup))],
                         [ms.ET.tostring(b) for b in ms.preview_blocks(ms.parse(bare))])
        self.path.write_text(markup, encoding='utf-8')
        text = ms.review_text(self.path, bare)
        self.assertEqual(ms.review_text(self.path, markup), text)
        data = extract_source(self.path, '語り手', self.root)
        validate_manifest(data, self.root)
        units = data['units']
        self.assertEqual([text[u['start']:u['end']] for u in units], [u['text'] for u in units])
        self.assertEqual([(u['text'], u['voice'], u.get('addressee')) for u in units], [
            ('彼は、', '語り手', None), ('先に届けた。', '甲', '乙'), ('読んだか', '甲', '乙'),
            ('、と訊くと、', '語り手', None), ('はい', '乙', None), ('と答えた。', '語り手', None),
            ('よし', '甲', None), ('何だ', None, None)])
        self.assertEqual([u['turn'] for u in units if u['kind'] == 'dialogue'],
                         ['t00001', 't00001', 't00002', 't00003', 't00004'])

    def test_unquoted_adjacent_turns_and_change_of_addressee(self):
        row = ('<span class="unquoted" data-speaker="甲" data-addressee="乙">待て。'
               '<span data-addressee="丙">行け。</span></span>'
               '<span class="unquoted" data-speaker="丙">はい</span>')
        self.path.write_text(SAMPLE.replace('「はい」', row), encoding='utf-8')
        units = extract_source(self.path, '孔明', self.root)['units']
        self.assertEqual([(u['text'], u['addressee'], u['turn']) for u in units if u['kind'] == 'dialogue'],
                         [('待て。', '乙', 't00001'), ('行け。', '丙', 't00001'), ('はい', None, 't00002')])
        with self.assertRaisesRegex(ValueError, '文単位'):
            ms.parse(SAMPLE.replace('「はい」', row.replace('待て。', '待て、')))

    def test_change_of_addressee_preserves_one_turn(self):
        row = ('<span data-speaker="趙雲">「<span data-addressee="軍吏">記せ。</span>'
               '<span data-addressee="潘恭"><ruby>甲<rt>よろい</rt></ruby>だ。待てるか</span>」</span>')
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'chapter.xml'
            path.write_text(SAMPLE.replace('「はい」', '前。' + row))
            units = extract_source(path, '孔明', path.parent)['units']
            dialogue = [u for u in units if u['kind'] == 'dialogue']
            self.assertEqual({u['turn'] for u in dialogue}, {'t00001'})
            self.assertEqual([(u['text'], u['addressee']) for u in dialogue],
                             [('記せ。', '軍吏'), ('甲だ。', '潘恭'), ('待てるか', '潘恭')])
        with self.assertRaisesRegex(ValueError, '文単位'):
            ms.parse(SAMPLE.replace('「はい」', row.replace('記せ。', '記せ、')))

    def test_simultaneous_addressees_match_by_membership(self):
        from voice_review import validate_manifest
        row = ('<span data-speaker="孔明" data-addressee="蔣琬,楊儀">「二人とも。'
               '<span data-addressee="蔣琬">こちらへ。</span>'
               '<span data-addressee="楊儀,蔣琬,楊儀">頼みます</span>」</span>')
        self.path.write_text(SAMPLE.replace('「はい」', row), encoding='utf-8')
        data = extract_source(self.path, '孔明', self.root)
        dialogue = [u for u in data['units'] if u['kind'] == 'dialogue']
        self.assertEqual([u['addressee'] for u in dialogue], ['楊儀,蔣琬', '蔣琬', '楊儀,蔣琬'])
        self.assertEqual(len({u['turn'] for u in dialogue}), 1)
        dialogue[0]['addressee'] = '蔣琬,楊儀'
        validate_manifest(data, self.root)
        self.assertEqual(dialogue[0]['addressee'], '楊儀,蔣琬')
        dialogue[0]['addressee'] = '楊儀'
        with self.assertRaisesRegex(ValueError, '本文の指定'):
            validate_manifest(data, self.root)

    def test_invalid_speaker_spans(self):
        for row in ('<span data-speaker="">「はい」</span>',
                    '<span data-speaker="甲" data-addressee="乙,">「はい」</span>',
                    '<span data-speaker="甲">「<span data-addressee="乙,,丙">はい</span>」</span>',
                    '<span data-speaker="甲">はい</span>',
                    '<span class="unquoted" data-speaker="甲"></span>',
                    '<span class="unquoted" data-speaker="甲">「はい」</span>',
                    '<span class="unquoted" data-speaker="甲">『引用』</span>',
                    '「<span class="unquoted" data-speaker="甲">はい</span>」',
                    '<span class="other" data-speaker="甲">「はい」</span>',
                    '<span data-speaker="甲">「はい」「いいえ」</span>',
                    '<span data-speaker="甲" data-other="乙">「はい」</span>',
                    '「<span data-speaker="甲">「はい」</span>」',
                    '<span data-speaker="甲">「」</span>'):
            with self.subTest(row=row), self.assertRaises(ValueError):
                ms.parse(SAMPLE.replace('「はい」', row))


    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        folder = self.root / "manuscript"
        folder.mkdir()
        self.path = folder / "chapter-01.xml"
        self.path.write_text(SAMPLE, encoding="utf-8")
        (folder / "preview.css").write_bytes(b"body {}")
        (folder / "preview.js").write_bytes(b"'use strict';")
        self.index = folder / "README.md"
        index = "## 第一部　忠臣\n- [第一章　遺命](chapter-01.xml)\n"
        self.index.write_text(index, encoding="utf-8")
        ideas = self.root / "docs/ideas"
        ideas.mkdir(parents=True)
        (ideas / "README.md").write_text(index.replace(".xml", ".md"), encoding="utf-8")

    def test_preview(self):
        out = self.root / ".preview"
        ms.preview(ms.validate(self.root), out)
        for asset in ("preview.css", "preview.js"):
            self.assertEqual((out / asset).read_bytes(), (self.path.parent / asset).read_bytes())
        toc = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="chapter-01.html"', toc)
        self.assertIn('<h1><a href="https://github.com/oakcask/buzhi-suo-yan">不知所言</a></h1>', toc)
        self.assertIn('property="og:type" content="website"', toc)
        self.assertIn('property="og:url" content="https://oakcask.github.io/bushi-suo-yan/"', toc)
        html = (out / "chapter-01.html").read_text(encoding="utf-8")
        self.assertIn('property="og:title" content="第一章　遺命｜不知所言"', html)
        self.assertIn('property="og:type" content="article"', html)
        self.assertIn('property="og:url" content="https://oakcask.github.io/bushi-suo-yan/chapter-01.html"', html)
        for page in (toc, html):
            self.assertNotIn('og:image', page)
        for fragment in ('class="vertical"', 'id="pager"', '次のページ', '前のページ',
                         '横書きにする', 'src="preview.js"',
                         '<p><ruby>孔明<rt>こうめい</rt></ruby>', '<p class="flush">「はい」',
                         '<p class="flush">『甲&amp;乙<br>丙』', '<hr>', '<hr class="space">',
                         'href="#fn1"', '<aside id="fn1">', 'href="preview.css"'):
            self.assertIn(fragment, html)

    def test_bibliography_preview(self):
        folder = self.path.parent
        epilogue = '## 終章\n- [終章](epilogue.xml)\n'
        back = '## 巻末\n- [参考文献](bibliography.xml)\n'
        index = self.index.read_text(encoding='utf-8')
        (self.root / 'docs/ideas/README.md').write_text((index + epilogue).replace('.xml', '.md'), encoding='utf-8')
        (folder / 'epilogue.xml').write_text(SAMPLE.replace('第一章　遺命', '終章'), encoding='utf-8')
        (folder / 'bibliography.xml').write_text(BIB, encoding='utf-8')
        self.index.write_text(index + back + epilogue, encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'README'):
            ms.validate(self.root)
        self.index.write_text(index + epilogue + back, encoding='utf-8')
        out = self.root / '.preview'
        ms.preview(ms.validate(self.root), out)
        toc = (out / 'index.html').read_text(encoding='utf-8')
        self.assertLess(toc.index('epilogue.html'), toc.index('bibliography.html'))
        end = (out / 'epilogue.html').read_text(encoding='utf-8')
        self.assertLess(end.index('href="bibliography.html"'), end.index('<aside'))
        page = (out / 'bibliography.html').read_text(encoding='utf-8')
        self.assertIn('property="og:title" content="参考文献｜不知所言"', page)
        for part in ('href="#group-1"', '<h2 id="group-1">甲&amp;乙</h2>',
                     'href="https://example.org/?a=1&amp;b=2"', '<time>2026-01-01</time>'):
            self.assertIn(part, page)
        self.assertNotIn('preview.js', page)

    def test_afterword_order(self):
        folder = self.path.parent
        index = self.index.read_text(encoding='utf-8') + '## 終章\n- [終章](epilogue.xml)\n'
        (self.root / 'docs/ideas/README.md').write_text(index.replace('.xml', '.md'), encoding='utf-8')
        for stem, title in [('epilogue', '終章'), ('afterword', 'あとがき'),
                            ('ai-use', '生成的人工知能の利用について')]:
            (folder / f'{stem}.xml').write_text(SAMPLE.replace('第一章　遺命', title), encoding='utf-8')
        (folder / 'bibliography.xml').write_text(BIB, encoding='utf-8')
        index += '## 巻末\n'
        afterword = '- [あとがき](afterword.xml)\n'
        bibliography = '- [参考文献](bibliography.xml)\n'
        ai_use = '- [生成的人工知能の利用について](ai-use.xml)\n'
        self.index.write_text(index + afterword + ai_use + bibliography, encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'README'):
            ms.validate(self.root)
        self.index.write_text(index + afterword + bibliography + ai_use, encoding='utf-8')
        out = self.root / '.preview'
        ms.preview(ms.validate(self.root), out)
        toc = (out / 'index.html').read_text(encoding='utf-8')
        for source, target in [('chapter-01', 'epilogue'), ('epilogue', 'afterword'), ('afterword', 'bibliography')]:
            self.assertLess(toc.index(source + '.html'), toc.index(target + '.html'))
            html = (out / f'{source}.html').read_text(encoding='utf-8')
            link = f'href="{target}.html"'
            self.assertEqual(html.count(link), 1)
            self.assertLess(html.rindex('</p>'), html.index(link))
            self.assertLess(html.index(link), html.index('<aside'))

        self.assertLess(toc.index('bibliography.html'), toc.index('ai-use.html'))
        bibliography_page = (out / 'bibliography.html').read_text(encoding='utf-8')
        self.assertNotIn('rel="next"', bibliography_page)
        ai_page = (out / 'ai-use.html').read_text(encoding='utf-8')
        self.assertIn('<h1>生成的人工知能の利用について</h1>', ai_page)

    def test_bibliography_structure(self):
        with self.assertRaises(ValueError):
            ms.parse(BIB)
        item = BIB.splitlines()[5]
        for bad in ('', item * 2, item.replace('https:', 'javascript:'),
                    item.replace('2026-01-01', '2026-02-30'), item.replace('time', 'em'),
                    item.replace('書名', '<em>書名</em>'), item.replace('<li>', '<li id="fn1">')):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ms.parse_bibliography(BIB.replace(item, bad), '参考文献')

    def test_bibliography_cache(self):
        cache = self.root / '.bibliography-cache'
        record = cache / 'references/url/one'
        record.mkdir(parents=True)
        (cache / 'registry.json').write_text('{"records":{"url:one":"references/url/one"}}', encoding='utf-8')
        (record / 'metadata.json').write_text(
            '{"url":"https://example.org/?a=1&b=2","accessed_at":"2026-01-01"}', encoding='utf-8')
        pages = {'bibliography': ms.parse_bibliography(BIB, '参考文献')}
        self.assertEqual(ms.check_bibliography(self.root, pages), 1)
        pages['bibliography'][3][0][1].text = '2026-01-02'
        with self.assertRaisesRegex(ValueError, '確認日'):
            ms.check_bibliography(self.root, pages)
        pages['bibliography'][3][0][0].set('href', 'https://example.net/')
        with self.assertRaisesRegex(ValueError, '未掲載'):
            ms.check_bibliography(self.root, pages)

    def test_inline_notes(self):
        source = '''<article lang="ja">
  <h1>第一章　遺命</h1>
  <p>「<ruby>甲<rt>よろい</rt></ruby><span class="footnote"><ruby>小札<rt>こざね</rt></ruby>を綴る。<br /><em>鉄</em>の札。</span>と弩<span class="footnote">甲&amp;乙</span>です」</p>
  <p>成都<span class="footnote">地名。</span>へ。</p>
</article>
'''
        blocks = ms.parse(source)
        self.assertEqual(ms.review_text(self.path, source).splitlines(),
                         ["", "", "「甲と弩です」", "成都へ。", ""])
        out = self.root / ".preview"
        ms.preview({"one": blocks, "two": blocks}, out)
        for name in ("one", "two"):
            html = (out / f"{name}.html").read_text(encoding="utf-8")
            self.assertNotIn("<span class=\"footnote\"", html)
            self.assertIn('<p class="flush">「<ruby>甲<rt>よろい</rt></ruby><a href="#fn1"', html)
            self.assertIn('>注1</a>と弩', html)
            self.assertIn('>注2</a>です」</p>', html)
            self.assertIn('>注3</a>へ。</p>', html)
            self.assertLess(html.rindex('</p>'), html.index('<aside'))
            if name == "one":
                self.assertLess(html.index('href="two.html"'), html.index('<aside'))
            else:
                self.assertNotIn('<footer>', html)
            self.assertEqual(html.count('<aside'), 3)
            for n, text in enumerate(('<ruby>小札<rt>こざね</rt></ruby>を綴る。<br><em>鉄</em>の札。',
                                      '甲&amp;乙', '地名。'), 1):
                self.assertIn(f'<a href="#fn{n}" id="ref-fn{n}-1">注{n}</a>', html)
                self.assertIn(f'<aside id="fn{n}">注{n}　{text}<a href="#ref-fn{n}-1">本文へ</a></aside>', html)
        self.assertEqual(blocks[1][1].tag, 'span')

    def test_multiple_references(self):
        blocks = ms.parse(SAMPLE.replace('「はい」', '甲<a href="#fn1">注1</a>'))
        output = list(ms.preview_blocks(blocks))
        self.assertEqual([a.get('href') for a in output[-1]], ['#ref-fn1-1', '#ref-fn1-2'])

    def test_invalid_notes(self):
        note = '<span class="footnote">脚注。</span>'
        source = f'<article lang="ja">\n  <h1>章</h1>\n  <p>文{note}</p>\n</article>\n'
        for bad in ('', '　', note, '<a href="#fn1">注1</a>', '<p>文</p>', '<ruby>甲</ruby>'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ms.parse(source.replace('脚注。', bad))
        with self.assertRaisesRegex(ValueError, '併用'):
            ms.parse(SAMPLE.replace('「はい」', f'甲{note}'))
        with self.assertRaises(ValueError):
            ms.parse(source.replace('文', ''))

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
