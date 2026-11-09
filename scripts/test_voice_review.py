"""Behavioral checks for source alignment, leakage and review statistics."""

from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest

import voice_review as vr


class VoiceReviewTests(unittest.TestCase):
    def test_inline_nested_and_multiline_quotes_keep_exact_spans(self):
        text = '# 章\n彼は「『書』を読む。\nよいか」と言った。\n\n  ＊\n『引用。』\n'
        units = vr.split_units(text)
        self.assertEqual([u['kind'] for u in units],
                         ['narration', 'dialogue', 'dialogue', 'narration', 'quotation'])
        for unit in units:
            self.assertEqual(text[unit['start']:unit['end']], unit['text'])
        self.assertEqual(units[1]['text'], '『書』を読む。')
        self.assertEqual(units[-1]['scene'], 'scene-2')
        self.assertEqual(units[2]['line'], 3)

    def test_unclosed_or_mismatched_quote_is_rejected(self):
        for text in ['「未完', '「不一致』', '閉じる」']:
            with self.assertRaises(ValueError):
                vr.split_units(text)

    def test_stale_source_and_tampered_span_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'chapter.md'
            source.write_text('# 章\n雨が降る。\n「寒い」\n', encoding='utf-8')
            data = vr.extract_source(source, '孔明', root)
            manifest = root / 'labels.json'
            manifest.write_text(json.dumps(data), encoding='utf-8')
            self.assertEqual(vr.load_manifest(manifest, root)['units'][0]['voice'], '孔明')
            self.assertIsNone(data['units'][1]['voice'])
            data['units'][0]['line'] = 99
            manifest.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '位置'):
                vr.load_manifest(manifest, root)
            source.write_text('改稿した。', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '本文が変わって'):
                vr.load_manifest(manifest, root)

    def test_style_ignores_content_identity_and_lexical_keeps_it(self):
        from janome.tokenizer import Tokenizer
        tokenizer = Tokenizer()
        a, _ = vr.features(vr.tokenize('雨を見ます。', tokenizer, []), '雨を見ます。')
        b, _ = vr.features(vr.tokenize('海を見ます。', tokenizer, []), '海を見ます。')
        self.assertEqual(a['style'], b['style'])
        self.assertNotEqual(a['lexical'], b['lexical'])
        tokens = vr.tokenize('孔明は私に言った。', tokenizer, ['孔明', '私'])
        f, _ = vr.features(tokens, '孔明は私に言った。')
        self.assertFalse(any('孔明' in k or 'word|私' == k for k in f['lexical']))
        self.assertEqual(set(f['lexical']), {'word|言う'})

    def test_separation_and_singleton(self):
        vectors = [{'x': 1}, {'x': 1}, {'y': 1}, {'y': 1}]
        matrix = [[vr.distance(a, b) for b in vectors] for a in vectors]
        self.assertEqual(vr.silhouette(matrix, ['a', 'a', 'b', 'b']), [1, 1, 1, 1])
        self.assertEqual(vr.silhouette(matrix, ['a', 'b', 'a', 'b']), [-0.5] * 4)
        self.assertEqual(vr.silhouette([[0, 1], [1, 0]], ['a', 'b']), [None, None])
        self.assertEqual(vr.silhouette([[0, 0], [0, 0]], ['a', 'a']), [None, None])

    def test_clustering_uses_distance_not_voice(self):
        matrix = [[0, 0.1, 1, 1], [0.1, 0, 1, 1],
                  [1, 1, 0, 0.2], [1, 1, 0.2, 0]]
        cut, merges = vr.clustering(matrix, 2)
        self.assertEqual({frozenset(c) for c in cut}, {frozenset([0, 1]), frozenset([2, 3])})
        self.assertEqual(len(merges), 3)
        self.assertAlmostEqual(merges[-1]['distance'], 1)

    def test_windows_do_not_cross_source_scene_or_voice(self):
        units = []
        for i, (source, scene, voice) in enumerate([
                ('a.md', 'one', 'a'), ('a.md', 'one', 'b'), ('a.md', 'one', 'a'),
                ('a.md', 'two', 'a'), ('b.md', 'one', 'a')]):
            units.append(dict(source=source, scene=scene, voice=voice, kind='dialogue',
                              id=str(i), line=i + 1, end_line=i + 1, tokens=4,
                              features={'style': Counter(x=1), 'lexical': Counter(y=1)}))
        samples, discarded = vr.make_samples(units, 10)
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0]['members'], ['0', '2'])
        self.assertEqual(discarded, 12)

    def test_partial_review_reports_coverage_and_no_invented_scores(self):
        manifest = {'source': 'sample.md', 'sha256': 'example', 'units': []}
        for i, (kind, voice, include, text) in enumerate([
                ('narration', '孔明', True, '雨が庭を濡らしていた。'),
                ('dialogue', None, True, '明日のことは分かりません。'),
                ('dialogue', '孔明', False, '臣は申し上げます。'),
                ('quotation', '史料', True, '先帝創業未半。')]):
            manifest['units'].append(dict(source='sample.md', line=i + 1, end_line=i + 1,
                                          id=str(i), scene='one', kind=kind, voice=voice,
                                          include=include, text=text))
        report = vr.review([manifest], window_tokens=10, min_tokens=1)
        self.assertEqual(report['coverage']['excluded'], 2)
        self.assertEqual(report['coverage']['unlabelled'], 1)
        self.assertIsNone(report['analyses']['sentences']['all']['style']['macro_silhouette'])
        self.assertIn('部分評価', vr.markdown(report))
        with self.assertRaisesRegex(ValueError, '二重'):
            vr.review([manifest, manifest])

    def test_outputs_cannot_overwrite_manuscript_or_input(self):
        with self.assertRaises(ValueError):
            vr.write_output(vr.ROOT / 'manuscript' / 'chapter-01.md', 'bad')
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'labels.json'
            with self.assertRaises(ValueError):
                vr.write_output(source, 'bad', [source])


if __name__ == '__main__':
    unittest.main()
