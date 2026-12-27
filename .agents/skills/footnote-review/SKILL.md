---
name: footnote-review
description: 『不知所言』の脚注（章末注）の候補を抽出し、全編での初出・重複を調べ、依頼に応じて原稿XMLに注を追加・整理・検証する。官職・武具・地名などの語義を補うときに使う。読みだけの相談は ruby-review を使う。
---

# 脚注を付ける・見直す

**一つの意味・対象につき、全編の初出に一注。** 部が変わっても、回想で時代が遡っても、終章でも数え直さない。プレビューの注番号だけは章ごとに振り直す。

## 1. 範囲と候補を確かめる

- 候補抽出・重複調査だけなら原稿を変えない。章指定があっても既存注は全章で照合し、指定外の章で移動・削除が必要なら場所を報告する。
- [本文の入口](../../../manuscript/README.md)の順に、現行XMLの `p` の親文字を調べる。章題、ルビの読み、脚注・参照は本文の出現に数えない。`scripts/manuscript.py` の `validate` と `plain` が使える。採用済みの脚注の正本は原稿XMLとする。
- 候補一覧や調査結果は `docs/` に置かない。保存するときはルートに `.footnote-review/`（Git管理外）を作り、章別の候補は `candidates.md`、重複調査の結果は `duplicates.md` に書く。作業データがなければ現行原稿から抽出する。改稿後は行番号・表記・初出を原稿で確かめ、必要に応じて取り直す。
- 読みだけでは役割・形・位置がつかめない語を選ぶ。対象語、章・行、補う要点、既出注の有無を記す。本文の描写で分かることは重ねない。読みを補うだけなら [ruby-review](../ruby-review/SKILL.md) に分ける。

## 2. 既存注と突き合わせる

次の例をルートで実行すると、章順に注の位置・見出し・説明が出る。末尾の「既出」は `・` で分けた見出しの完全一致。手動注は `aside` の行が出るので、本文中の `a` の位置も確認する。

```bash
PYTHONPATH=scripts python3 - <<'PY'
import re
import manuscript as ms
seen = {}
for stem, blocks in ms.validate(ms.ROOT).items():
    for line, block in enumerate(blocks, 2):
        for note in ([block] if block.tag == 'aside' else block.findall('span')):
            text = ms.plain(note)
            if note.tag == 'aside':
                text = re.sub(r'^注[0-9]+\s*', '', text)
            head, sep, _ = text.partition('　')
            loc = f'{stem}.xml:{line}'
            print(loc, text)
            if not sep:
                print('  見出しを目視確認')
                continue
            for term in head.split('・'):
                if term in seen:
                    print('  既出', term, seen[term])
                else:
                    seen[term] = loc
PY
```

- 注の初出と本文の初出は別に確認する。既存注を整理するときは最初の適切な注を残す。改稿で初出が移ったら、後の注を複製せず移す。原文引用と読み下しが続く場合は片方だけに置く。
- 表記だけで自動削除しない。「犍為郡／犍為」「洛陽／洛」「大江／長江」は同じ対象ならまとめる。「広漢」は広漢郡と広漢県を区別する。官職は就任者が替わるだけなら再注しない。「甲兵」「兵甲」は各句の解釈を補う必要があるかで決める。
- 全語が既出なら注を外す。初出語が混じる場合はその語だけを見出しにし、説明と参照位置も直す。例えば「尚書令・護軍将軍」で前者が既出なら、後者の直後に「護軍将軍」の注を置く。前後の関係に必要な既出語は説明文に使ってよい。

## 3. 注を書いて原稿に入れる

[本文配置の規則](../../../manuscript/AGENTS.md)に従い、対象章の本文・構想・場面設計と共通の執筆指示を確認する。官職は[官位・職掌レビュー](../../../docs/scenes/office-review.md)でその時点の役職と作中の分担を区別する。史料の確認には [bibliography-fetch](../bibliography-fetch/SKILL.md) を使う。

- 官職なら何を担うか、武具なら形や使い方、地名なら場面に関わる道筋や川の上下を短く補う。後の展開や心情を先取りせず、創作上の手順を史実と断定しない。
- [XML記法](../../../manuscript/AGENTS.md#脚注)に従い、対象語の直後、ルビ・傍点の外に置く。注は `見出し　説明`（全角空白）、複合見出しは `・` 区切り。例：`<ruby>弩<rt>いしゆみ</rt></ruby><span class="footnote">弩　台に弓を横に据え、引き金で矢を放つ武器。</span>`。自動注に番号を書かない。手動注と混ぜない。
- 注だけの作業では本文・ルビ・改行を変えない。編集前の作業中の原稿を基準に、注と参照だけを除いたXMLが編集後も一致することを確かめる。未コミットの変更を `HEAD` で置き換えない。

## 4. 章ごとに検証する

ルートで `python3 scripts/manuscript.py --preview` と `python3 scripts/check-doc-links.py` を実行し、エラーを直してから次の章へ進む。`.preview/index.html` から対象章を開き、出現順の番号、章末への集約、注番号と「本文へ」の往復を縦書き・横書きで確認する。生成物は編集しない。

最後に全章の見出しを再照合する。注の件数と語数は分け、変更前後の件数、残した同名別義や判断待ちの箇所、検証結果を伝える。
