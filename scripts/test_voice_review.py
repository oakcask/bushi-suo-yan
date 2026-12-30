"""Behavioral checks for source alignment, leakage and review statistics."""

from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest

import voice_review as vr


def make_unit(i, kind, voice, text, source='a.md', scene='one', turn=None, include=True, **extra):
    unit = dict(id=f's{i:05}', source=source, line=i + 1, end_line=i + 1, scene=scene, kind=kind,
                voice=voice, include=include, text=text, **extra)
    if kind == 'dialogue':
        unit['turn'] = turn or f't{i:05}'
    return unit


def tokenizer():
    from janome.tokenizer import Tokenizer
    return Tokenizer()


def featured(text, tk, **fields):
    tokens = vr.tokenize(text, tk, [])
    unit = dict(fields, text=text)
    unit['features'], unit['tokens'] = vr.features(tokens, text)
    unit['ending_class'] = vr.ending_class(tokens)
    return unit


class VoiceReviewTests(unittest.TestCase):
    def test_manuscript_tokenizer_recovers_honorifics_and_colloquial_endings(self):
        tk = vr.make_tokenizer()
        examples = {
            '足をお運び下すったのである。': ('運ぶ', '下さる'),
            'お話し下すって結構です。': ('下さる', 'て'),
            'どうぞ下さりませ。': ('下さる', 'ます'),
            '返事をなされたのか。': ('なさる', 'た'),
            '第一になすって下さいまし。': ('なさる', '下さる'),
            '御覧なせえ。': ('なさる',),
            'どいておくんなさいよ。': ('くださる',),
            '立っておいででした。': ('おいで', 'です'),
            'おられまする。': ('おる', 'ます'),
            '消してもようございますね。': ('よい', 'ござる'),
            'それが、いたしませなんだ。': ('いたす', 'ます', 'ぬ'),
            'ずらして貰うわけにゃいかねえかね。': ('貰う', 'にゃ', 'いく', 'ない', 'か', 'ね'),
        }
        for text, expected in examples.items():
            with self.subTest(text=text):
                tokens = vr.tokenize(text, tk, ())
                self.assertEqual(''.join(t['surface'] for t in tokens), text)
                self.assertTrue(set(expected) <= {t['base'] for t in tokens})
        role = vr.role_features(vr.tokenize('足をお運び下すったのである。', tk, ()))
        self.assertEqual(role['honorific|下さる'], 1)
        role = vr.role_features(vr.tokenize('お別れは、いたしませなんだ。', tk, ()))
        self.assertEqual(role['register|polite'], 1)
        self.assertNotIn('ending|だ', role)
        role = vr.role_features(vr.tokenize('おいでになりました。', tk, ()))
        self.assertEqual(role['honorific|おいでになる'], 1)

    def test_manuscript_tokenizer_preserves_other_uses_of_matching_spellings(self):
        tk = vr.make_tokenizer()
        for text, expected in (
            ('においで中身は知れている。', 'におい'),
            ('ねえ、君。', 'ねえ'),
            ('返してやる穀が、あるのにねえ', 'ねえ'),
            ('そうか。なんだ。', 'だ'),
            ('到着がおくれた。', 'おくれる'),
            ('獄へ下されました。', '下す'),
            ('よろしゅうございますか。', 'よろしい'),
            ('お召し物を。', 'お召し物'),
        ):
            with self.subTest(text=text):
                self.assertIn(expected, {t['base'] for t in vr.tokenize(text, tk, ())})

    def test_variants_distinguish_honorifics_without_losing_their_lemma(self):
        tk = vr.make_tokenizer()
        text = 'その自分を訪ねて、先帝が、三度まで、草廬に足をお運び下すったのである。'
        a, b = [featured(s, tk)['features'] for s in (text, text.replace('下すっ', '下さっ'))]
        for family in ('style', 'lexical'):
            self.assertEqual(a[family], b[family])
        self.assertEqual(a['role']['honorific|下さる'], 1)
        self.assertEqual(a['role'] - b['role'], Counter({'variant|くだすっ': 1}))
        self.assertFalse(b['role'] - a['role'])
        x, y = vr.vectorize([a['role'], b['role']])
        self.assertGreater(vr.distance(x, y), 0)
        masked = vr.tokenize(text, tk, ('下すっ',))
        self.assertNotIn('variant|くだすっ', vr.role_features(masked))

    def test_variants_use_grammatical_context(self):
        tk = vr.make_tokenizer()
        for text, expected in [
            ('よう、来てくだすった。', ['くだすっ']),
            ('お話し下すって結構です。', ['くだすっ']),
            ('御覧なせえ。', ['なせえ']), ('どいておくんなさいよ。', ['おくんなさい']),
            ('第一になすって下さいまし。', ['なすっ']),
            ('わけにゃいかねえかね。', ['にゃ', 'ねえ（否定）']),
            ('お二人が、顔を合わせりゃあ、足りやしませんや。', ['仮定の縮約', 'やし（否定）']),
            ('よろしゅうございますか。', ['しゅう']), ('いたしませなんだ。', ['ませなんだ']),
            ('おっしゃらなんだろうか。', ['なんだろう（否定）']),
            ('小っちゃいのと、三つ。', ['ちっちゃい']),
            ('逃がしちゃ、だめだよ。', ['ちゃ']), ('出しちまって。', ['ちまう']),
            ('ねえ、君。', []), ('あるのにねえ', []), ('そうだねえ。', []),
            ('ぐにゃぐにゃとしたもの。', []), ('猫がにゃあと鳴いた。', []),
            ('がしゃん、と、音がした。', []),
            ('なんだ。', []), ('やしの木。', []), ('御覧なさい。', []), ('獄へ下されました。', []),
        ]:
            with self.subTest(text=text):
                role = featured(text, tk)['features']['role']
                self.assertEqual([k.split('|')[1] for k in role if k.startswith('variant|')], expected)
                self.assertTrue(set(expected) <= vr.VARIANT_NAMES)
        self.assertEqual(featured('あっしが。', tk)['features']['role']['self|あっし'], 1)

    def test_variant_passages_and_addressee_rules(self):
        units = [make_unit(0, 'narration', '甲', '足をお運び下すったのである。'),
                 make_unit(1, 'dialogue', '甲', '来て下すった。', addressee='乙'),
                 make_unit(2, 'dialogue', '甲', '来て下さった。', addressee='乙'),
                 make_unit(3, 'dialogue', '甲', '来てくだすった。', addressee='丙'),
                 make_unit(4, 'dialogue', None, 'なせえ。'),
                 make_unit(5, 'dialogue', '甲', '御覧なせえ。', include=False),
                 make_unit(6, 'quotation', None, 'なせえ。')]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'voice.md').touch()
            path = root / 'expect.json'
            rule = {'source': 'voice.md', 'avoid_variants': ['くだすっ'],
                    'by_addressee': {'丙': {'avoid_variants': []}}}
            expect = {'schema': vr.EXPECT_SCHEMA, 'voices': {'甲': rule}}
            path.write_text(json.dumps(expect), encoding='utf-8')
            loaded = vr.load_expectations(path, root)
            rule['avoid_variants'] = ['未登録']
            path.write_text(json.dumps(expect), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '未対応の語形'):
                vr.load_expectations(path, root)
        report = vr.review([{'source': 'a.md', 'sha256': 'x', 'units': units}], expect=loaded)
        self.assertEqual(report['pooled_voices'], ['甲'])
        self.assertEqual([(r['kind'], r['voice'], r['addressee'], r['sentences'], r['examples'][0]['line'])
                          for r in report['variants']],
                         [('narration', '甲', None, 1, 1), ('dialogue', '甲', '丙', 1, 4),
                          ('dialogue', '甲', '乙', 2, 2), ('dialogue', None, None, 1, 5)])
        self.assertEqual([(r['line'], r['value']) for r in report['expectations']], [(2, 'くだすっ')])
        self.assertEqual(report['markers'][0]['variant'], [('くだすっ', 1)])
        md = vr.markdown(report)
        self.assertIn('くだすっ（地の文1文・会話2文）', md)
        self.assertIn('地の文・甲', md)
        self.assertIn('会話・甲→乙', md)
        self.assertIn('a.md:5 なせえ。', md)
        json.dumps(report, ensure_ascii=False)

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
        self.assertEqual(units[1]['turn'], units[2]['turn'])
        self.assertNotIn('turn', units[0])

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
            self.assertIsNone(data['units'][1]['addressee'])
            data['units'][1]['addressee'] = ''
            manifest.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'addressee'):
                vr.load_manifest(manifest, root)
            data['units'][1]['addressee'] = None
            data['units'][0]['line'] = 99
            manifest.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '位置'):
                vr.load_manifest(manifest, root)
            source.write_text('改稿した。', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '本文が変わって'):
                vr.load_manifest(manifest, root)

    def test_older_labels_without_new_fields_still_load(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'chapter.md'
            source.write_text('「行こう」\n', encoding='utf-8')
            data = vr.extract_source(source, '孔明', root)
            for unit in data['units']:
                unit.pop('turn', None)
                unit.pop('addressee', None)
            manifest = root / 'labels.json'
            manifest.write_text(json.dumps(data), encoding='utf-8')
            self.assertEqual(vr.load_manifest(manifest, root)['units'][0]['turn'], 't00001')

    def test_extract_hints_scene_breaks_and_speaker_guesses(self):
        text = ('孔明は筆を置いた。\n「臣不勝受恩感激」\n「先帝の霊に告げたまえ、すなわち臣の罪なり」\n'
                '「お手紙です」\nと書いてある。\n'
                '李厳が言った。\n「荷は明日着きます」\n孔明は首をかしげた。\n「舟はどうします」\n'
                '「それも明日です」\n「では待とう」\nと、孔明が答えた。\n趙雲の手に紙があった。\n「これを」\n'
                '「承知した」\n趙雲が言った。\n「では行こう」\n')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'chapter.md'
            source.write_text(text, encoding='utf-8')
            data = vr.extract_source(source, '孔明', root, scene_at=[6],
                                     speakers={'孔明': ['孔明', '丞相'], '李厳': ['李厳'], '趙雲': ['趙雲']})
        by_line = {u['line']: u for u in data['units']}
        self.assertEqual(by_line[2]['hint'], '漢文')
        self.assertFalse(by_line[2]['include'])
        self.assertEqual(by_line[3]['hint'], '訓読調')
        self.assertTrue(by_line[3]['include'])
        self.assertEqual(by_line[4]['hint'], '書かれた言葉')
        self.assertEqual([by_line[n]['scene'] for n in (1, 5, 6, 14)],
                         ['scene-1', 'scene-1', 'scene-2', 'scene-2'])
        self.assertEqual(by_line[7]['guess'], {'voice': '李厳', 'reason': '前置きの帰属', 'confidence': 'low'})
        self.assertEqual(by_line[9]['guess'], {'voice': '孔明', 'reason': '直前の地の文', 'confidence': 'low'})
        self.assertEqual(by_line[10]['guess'], {'voice': '李厳', 'reason': '交互', 'confidence': 'low'})
        self.assertEqual(by_line[11]['guess'], {'voice': '孔明', 'reason': '後続の帰属', 'confidence': 'high'})
        self.assertEqual(by_line[14]['guess']['reason'], '直前の地の文')
        # "「…」 Xが言った。 「…」" names the line before; the line after gets no proposal.
        self.assertEqual(by_line[15]['guess'], {'voice': '趙雲', 'reason': '後続の地の文', 'confidence': 'low'})
        self.assertNotIn('guess', by_line[17])
        # Proposals never become labels without an explicit label --accept-guesses.
        self.assertTrue(all(u['voice'] is None for u in data['units'] if u['kind'] == 'dialogue'))
        self.assertEqual(vr.apply_label(data, None, 'dialogue', accept='high'), 1)
        self.assertEqual(by_line[11]['voice'], '孔明')
        self.assertNotIn('guess', by_line[4])

    def test_label_command_edits_only_label_fields(self):
        data = {'units': [make_unit(0, 'narration', '孔明', '雨。'),
                          make_unit(1, 'dialogue', None, '寒い。'),
                          make_unit(2, 'dialogue', None, '行く。', guess={'voice': '趙雲', 'confidence': 'low'}),
                          make_unit(3, 'dialogue', None, '来る。')]}
        self.assertEqual(vr.parse_lines('1, 3-4'), {1, 3, 4})
        for bad in ('0', '4-2', 'x'):
            with self.assertRaises(ValueError):
                vr.parse_lines(bad)
        self.assertEqual(vr.apply_label(data, {1, 2}, 'dialogue', voice='劉備', addressee='孔明'), 1)
        self.assertEqual(data['units'][0]['voice'], '孔明')
        self.assertEqual((data['units'][1]['voice'], data['units'][1]['addressee']), ('劉備', '孔明'))
        self.assertEqual(vr.apply_label(data, None, 'dialogue', accept='high'), 0)
        self.assertEqual(vr.apply_label(data, None, 'dialogue', accept='low'), 1)
        self.assertEqual(data['units'][2]['voice'], '趙雲')
        self.assertEqual(vr.apply_label(data, {4}, 'all', include=False, scene='two'), 1)
        self.assertEqual((data['units'][3]['include'], data['units'][3]['scene']), (False, 'two'))
        self.assertEqual(data['units'][3]['text'], '来る。')

    def test_style_ignores_content_identity_and_lexical_keeps_it(self):
        tk = tokenizer()
        a, _ = vr.features(vr.tokenize('雨を見ます。', tk, []), '雨を見ます。')
        b, _ = vr.features(vr.tokenize('海を見ます。', tk, []), '海を見ます。')
        self.assertEqual(a['style'], b['style'])
        self.assertEqual(a['role'], b['role'])
        self.assertNotEqual(a['lexical'], b['lexical'])
        tokens = vr.tokenize('孔明は私に言った。', tk, ['孔明', '私'])
        f, _ = vr.features(tokens, '孔明は私に言った。')
        self.assertFalse(any('孔明' in k or 'word|私' == k for k in f['lexical']))
        self.assertEqual(set(f['lexical']), {'word|言う'})
        self.assertNotIn('self|私', f['role'])

    def test_role_features_record_person_register_and_ending(self):
        tk = tokenizer()
        polite, _ = vr.features(vr.tokenize('はい、私が将軍にお伝えしますよ。', tk, []), '')
        plain, _ = vr.features(vr.tokenize('おれは君に言うのさ。', tk, []), '')
        self.assertEqual(polite['role']['self|私'], 1)
        self.assertEqual(polite['role']['address|将軍'], 1)
        self.assertEqual(polite['role']['register|polite'], 1)
        self.assertEqual(polite['role']['ending|ます/よ'], 1)
        self.assertEqual(polite['role']['interjection|はい'], 1)
        self.assertEqual(plain['role']['self|おれ'], 1)
        self.assertEqual(plain['role']['address|君'], 1)
        self.assertEqual(plain['role']['register|plain'], 1)
        opening, _ = vr.features(vr.tokenize('これは、いや、困った。', tk, []), '')
        self.assertNotIn('interjection|これ', opening['role'])
        classes = [vr.ending_class(vr.tokenize(t, tk, [])) for t in
                   ('雨が降った。', '口をつぐんだ。', '雨が降る。', '静かな夜。', '雨は降らぬ。', '雨である。')]
        self.assertEqual(classes, ['た', 'た', '動詞終止', '体言止め', '否定', 'だ・である'])

    def test_silhouette_from_group_sums(self):
        vectors = [{'x': 1}, {'x': 1}, {'y': 1}, {'y': 1}]
        self.assertEqual(vr.silhouette(vectors, ['a', 'a', 'b', 'b'])[0], [1, 1, 1, 1])
        scores, nearest = vr.silhouette(vectors, ['a', 'b', 'a', 'b'])
        self.assertEqual(scores, [-0.5] * 4)
        self.assertEqual(nearest, ['b', 'a', 'b', 'a'])
        self.assertEqual(vr.silhouette([{'x': 1}, {'y': 1}], ['a', 'b'])[0], [None, None])
        self.assertEqual(vr.silhouette([{'x': 1}, {'x': 1}], ['a', 'a'])[0], [None, None])
        # A group below min_group neither gets scores nor attracts others as nearest.
        scores, nearest = vr.silhouette(vectors + [{'x': 1}], ['a', 'a', 'b', 'b', 'c'], min_group=2)
        self.assertEqual(scores[4], None)
        self.assertEqual(nearest[:4], ['b', 'b', 'a', 'a'])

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

    def test_utterances_join_one_quoted_turn_and_keep_short_turns(self):
        units = [dict(make_unit(i, 'dialogue', 'a', t, turn=turn), tokens=2,
                      features={'style': Counter(x=1)})
                 for i, (t, turn) in enumerate([('はい。', 't1'), ('参ります。', 't1'), ('よし。', 't2')])]
        result = vr.utterances(units, 4)
        self.assertEqual(len(result), 1)
        self.assertEqual((result[0]['text'], result[0]['tokens']), ('はい。参ります。', 4))

    def test_identifiability_recognises_stable_voices_and_reports_chance(self):
        windows = []
        for source in ('a.md', 'b.md', 'c.md'):
            for voice, marker in (('甲', 'x'), ('乙', 'y'), ('丙', 'z')):
                for k in range(2):
                    windows.append(dict(kind='dialogue', voice=voice, source=source,
                                        features={'role': Counter({f'ending|{marker}': 3, f'other|{k}': 1})}))
        result = vr.identifiability(windows, 'role', permutations=10, seed=1)
        self.assertEqual(result['balanced_accuracy'], 1)
        self.assertLess(result['null']['mean'], 0.8)
        # A voice that changes in one source is missed only there.
        for w in windows:
            if w['voice'] == '甲' and w['source'] == 'c.md':
                w['features']['role'] = Counter({'ending|y': 3})
        result = vr.identifiability(windows, 'role', permutations=0)
        self.assertEqual(result['voices']['甲']['by_source']['c.md'], [0, 2])
        self.assertEqual(result['voices']['甲']['by_source']['a.md'], [2, 2])
        single = vr.identifiability([dict(kind='dialogue', voice='丁', source='a.md',
                                          features={'role': Counter(x=1)})] + windows, 'role', 0)
        self.assertIn('丁', single['unevaluable'])

    def test_matched_distances_use_equal_draws_and_within_reference(self):
        tk = tokenizer()
        units = []
        lines = {'dialogue:甲': '私はそう思います。', 'dialogue:乙': 'おれはそう思うのさ。',
                 'narration:孔明': '雨が降っていた。'}
        for source in ('a.md', 'b.md'):
            for label, text in lines.items():
                kind, voice = label.split(':')
                for _ in range(8):
                    units.append(featured(text, tk, kind=kind, voice=voice, source=source))
        result = vr.matched_distances(units, 'dialogue:甲', size=10, repeats=3, seed=0)
        rows = {(r['source'], r['profile']): r for r in result['channels']['role']['rows']}
        other = rows[('a.md', 'dialogue:乙')]
        self.assertGreater(other['focus'], 0.5)
        self.assertAlmostEqual(other['within'], 0)
        self.assertIsNone(rows[('a.md', 'dialogue:甲')]['focus'])
        self.assertAlmostEqual(rows[('a.md', 'dialogue:甲')]['other_sources'], 0)

    def test_markers_expectations_and_pooled_minor_voices(self):
        tk = tokenizer()
        units = [featured(t, tk, kind='dialogue', voice=v, source='a.md', line=i + 1, id=str(i),
                          turn=str(i), addressee=a)
                 for i, (v, t, a) in enumerate([
                     ('趙雲', '私が参ります。', '劉備'), ('趙雲', 'おれが行くぞ。', '兵'),
                     ('趙雲', 'ぼくが行こう。', '劉備'), ('吏', 'さようでございます。', None)])]
        table = {(r['voice'], r['addressee']): r for r in vr.markers(units)}
        self.assertEqual(table[('趙雲', '劉備')]['self'], [('私', 1), ('ぼく', 1)])
        self.assertEqual(table[('趙雲', '兵')]['polite_rate'], 0)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'docs').mkdir()
            (root / 'docs' / 'voice.md').write_text('趙雲は端正な敬語', encoding='utf-8')
            path = root / 'expect.json'
            expect = {'schema': vr.EXPECT_SCHEMA,
                      'voices': {'趙雲': {'source': 'docs/voice.md#趙雲', 'self': ['私'],
                                          'by_addressee': {'兵': {'self': ['私', 'おれ']}}}},
                      'avoid_all': ['ぼく'], 'avoid_all_source': 'docs/voice.md'}
            path.write_text(json.dumps(expect), encoding='utf-8')
            loaded = vr.load_expectations(path, root)
            path.write_text(json.dumps(dict(expect, voices={'趙雲': {'self': ['私']}})), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'source'):
                vr.load_expectations(path, root)
        found = vr.check_expectations(units, units, loaded)
        self.assertEqual(sorted((f['line'], f['check'], f['value']) for f in found),
                         [(3, '全体で避ける語', 'ぼく'), (3, '自称', 'ぼく')])
        register = vr.minor_register(units, {'吏'})
        self.assertEqual(register['members'], {'吏': units[3]['tokens']})
        self.assertEqual(register['minor']['polite_rate'], 1)

    def test_addressee_sets_in_markers_and_expectations(self):
        units = [make_unit(i, 'dialogue', '孔明', '頼む。', turn=str(i // 2), tokens=2,
                           addressee=a, features={'role': {'register|plain': 1}})
                 for i, a in enumerate(['蔣琬,楊儀', '楊儀,蔣琬'] * 2 + ['楊儀,蔣琬,楊儀', '蔣琬'])]
        table = {r['addressee']: (r['utterances'], r['sentences']) for r in vr.markers(units)}
        self.assertEqual(table, {'楊儀,蔣琬': (3, 5), '蔣琬': (1, 1)})
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'voice.md').touch()
            path = root / 'expect.json'
            rules = {'蔣琬,楊儀': {'polite_min': 1}}
            expect = {'schema': vr.EXPECT_SCHEMA,
                      'voices': {'孔明': {'source': 'voice.md', 'by_addressee': rules}}}
            path.write_text(json.dumps(expect), encoding='utf-8')
            found = vr.check_expectations(units, units, vr.load_expectations(path, root))
            self.assertEqual([(f['addressee'], f['value']) for f in found], [('楊儀,蔣琬', '0%（5文）')])
            rules['楊儀,蔣琬'] = {'polite_min': 0}
            path.write_text(json.dumps(expect), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '重複'):
                vr.load_expectations(path, root)

    def test_comma_blocks_keep_tail_in_density_and_separate_voices(self):
        units = [make_unit(0, 'narration', '孔明', '雨、雪。'),
                 make_unit(1, 'dialogue', '孔明', 'あ、'),
                 make_unit(2, 'dialogue', None, '雨です。'),
                 make_unit(3, 'dialogue', '孔明', 'い う、'),
                 make_unit(4, 'dialogue', '孔明', '、、', include=False),
                 make_unit(5, 'quotation', None, '、、')]
        rows = vr.chapter_commas({'source': 'a.md', 'units': units}, 4)['rows']
        total, narration, dialogue, speaker, unknown = rows
        self.assertEqual((total['chars'], total['commas']), (13, 3))
        self.assertEqual(narration['per_100'], 25)
        self.assertEqual(dialogue['histogram'], {0: 1, 1: 1})
        self.assertEqual(speaker['histogram'], {1: 1})
        self.assertEqual(speaker['tail_chars'], 1)
        self.assertEqual(speaker['minus_narration'], 15)
        self.assertIsNone(unknown['voice'])
        self.assertEqual(unknown['per_100'], 0)
        self.assertIsNone(vr.comma_distribution([], 4)['per_100'])

    def test_shapes_repeats_and_ambiguous_attribution(self):
        shaped = []
        for i in range(5):
            for k in range(20):
                ending = 'た' if k < [12, 13, 11, 12, 4][i] else '動詞終止'
                shaped.append(dict(make_unit(k, 'narration', '孔明', 'あ' * 10, source=f'{i}.md'),
                                   ending_class=ending))
        flags = {r['source']: r['flags'] for r in vr.source_shapes(shaped, [f'{i}.md' for i in range(5)])}
        self.assertEqual([f['metric'] for f in flags['4.md']], ['past', 'verb_present'])
        self.assertEqual(flags['0.md'], [])
        repeated = vr.repeated_lines([
            make_unit(1, 'dialogue', '甲', '船腹にあてる板ですが、', source='a.md'),
            make_unit(2, 'dialogue', '甲', '船腹にあてる板ですが。', source='b.md'),
            make_unit(3, 'dialogue', '乙', 'はい。', source='b.md')])
        self.assertEqual([len(r['occurrences']) for r in repeated], [2])
        units = [make_unit(0, 'narration', '孔明', '李厳が来た。'),
                 make_unit(1, 'dialogue', '李厳', '一'), make_unit(2, 'dialogue', '楊儀', '二'),
                 make_unit(3, 'narration', '孔明', '風が吹いた。'),
                 make_unit(4, 'dialogue', '孔明', '三'), make_unit(5, 'dialogue', '李厳', '四'),
                 make_unit(6, 'narration', '孔明', '丞相は黙った。'),
                 make_unit(7, 'dialogue', '楊儀', '五'), make_unit(8, 'dialogue', '李厳', '六')]
        found = vr.ambiguous_runs({'a.md': units})
        self.assertEqual([(f['line'], f['turns']) for f in found], [(2, 6)])
        named = vr.ambiguous_runs({'a.md': units}, {'孔明': ['孔明', '丞相']})
        self.assertEqual([(f['line'], f['turns']) for f in named], [(2, 4)])

    def test_partial_review_reports_coverage_and_no_invented_scores(self):
        manifest = {'source': 'sample.md', 'sha256': 'example', 'units': []}
        for i, (kind, voice, include, text) in enumerate([
                ('narration', '孔明', True, '雨が庭を濡らしていた。'),
                ('dialogue', None, True, '明日のことは分かりません。'),
                ('dialogue', '孔明', False, '臣は申し上げます。'),
                ('quotation', '史料', True, '先帝創業未半。')]):
            manifest['units'].append(make_unit(i, kind, voice, text, source='sample.md',
                                               include=include))
        report = vr.review([manifest], window_tokens=10, min_tokens=1, permutations=2, repeats=2)
        self.assertEqual(report['coverage']['excluded'], 2)
        self.assertEqual(report['coverage']['unlabelled'], 1)
        self.assertIsNone(report['analyses']['utterances']['dialogue']['style']['macro_silhouette'])
        self.assertIsNone(report['identifiability']['role']['balanced_accuracy'])
        self.assertIn('部分評価', vr.markdown(report))
        self.assertIn('会話・未ラベル', vr.markdown(report))
        json.dumps(report, ensure_ascii=False)
        with self.assertRaisesRegex(ValueError, '二重'):
            vr.review([manifest, manifest])

    def test_review_pools_minor_voices_and_excludes_them_from_candidates(self):
        tk = tokenizer()
        manifest = {'source': 'a.md', 'sha256': 'x', 'units': []}
        texts = [('甲', '私はそう思いますよ。'), ('乙', 'おれはそう思うのさ。'), ('吏', 'さようでございます。')]
        i = 0
        for _ in range(30):
            for voice, text in texts[:2]:
                manifest['units'].append(make_unit(i, 'dialogue', voice, text))
                i += 1
        manifest['units'].append(make_unit(i, 'dialogue', '吏', texts[2][1]))
        report = vr.review([manifest], permutations=0, repeats=2, match_tokens=20, min_voice_tokens=30)
        self.assertEqual(report['pooled_voices'], ['吏'])
        self.assertTrue(report['inventory']['dialogue:吏']['pooled'])
        for cohort in report['analyses']['utterances'].values():
            for result in cohort.values():
                self.assertFalse(any(c['voice'] == '吏' for c in result['candidates']))
        self.assertIn(vr.POOL, vr.markdown(report))
        del tk

    def test_outputs_cannot_overwrite_manuscript_or_input(self):
        with self.assertRaises(ValueError):
            vr.write_output(vr.ROOT / 'manuscript' / 'chapter-01.md', 'bad')
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'labels.json'
            with self.assertRaises(ValueError):
                vr.write_output(source, 'bad', [source])

    def test_clean_keeps_only_current_labels_expectations_and_venv(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'manuscript').mkdir()
            work = root / vr.WORKDIR
            (work / 'old' / 'nested').mkdir(parents=True)
            (work / 'venv' / 'bin').mkdir(parents=True)
            (work / 'venv' / 'bin' / 'python').write_text('', encoding='utf-8')
            source = root / 'manuscript' / 'chapter-01.md'
            source.write_text('「行く」と言った。\n', encoding='utf-8')
            labels = json.dumps(vr.extract_source(source, '孔明', root=root), ensure_ascii=False)
            (work / 'current.labels.json').write_text(labels, encoding='utf-8')
            (work / 'old' / 'trial.labels.json').write_text(labels, encoding='utf-8')
            trial = work / 'trial.md'
            trial.write_text('「試す」と言った。\n', encoding='utf-8')
            (work / 'outside.labels.json').write_text(
                json.dumps(vr.extract_source(trial, '孔明', root=root), ensure_ascii=False), encoding='utf-8')
            (work / 'expect.json').write_text(json.dumps({'schema': vr.EXPECT_SCHEMA, 'voices': {}}),
                                              encoding='utf-8')
            for name in ('report.md', 'report.json', 'label.py', 'old/nested/notes.txt', 'broken.json'):
                (work / name).write_text('「試す」{', encoding='utf-8')
            source.write_text('「戻る」と言った。\n', encoding='utf-8')
            (work / 'current.labels.json').write_text(
                json.dumps(vr.extract_source(source, '孔明', root=root), ensure_ascii=False), encoding='utf-8')

            keep, remove = vr.clean_workdir(root)
            self.assertTrue((work / 'old' / 'trial.labels.json').exists())
            self.assertEqual({p.relative_to(work).as_posix() for p in keep},
                             {'current.labels.json', 'expect.json', 'venv'})
            self.assertEqual({p.relative_to(work).as_posix() for p in remove},
                             {'old/trial.labels.json', 'outside.labels.json', 'trial.md', 'report.md',
                              'report.json', 'label.py', 'old/nested/notes.txt', 'broken.json'})

            vr.clean_workdir(root, apply=True)
            self.assertEqual(sorted(p.relative_to(work).as_posix() for p in work.iterdir()),
                             ['current.labels.json', 'expect.json', 'venv'])
            self.assertEqual(source.read_text(encoding='utf-8'), '「戻る」と言った。\n')
            vr.clean_workdir(root, apply=True, venv=True)
            self.assertFalse((work / 'venv').exists())


if __name__ == '__main__':
    unittest.main()
