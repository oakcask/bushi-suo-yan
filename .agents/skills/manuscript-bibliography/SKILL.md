---
name: manuscript-bibliography
description: 『不知所言』の文献キャッシュから巻末の参考文献一覧を作成・更新・分類し、原稿XMLとプレビューを検証する。登録簿との照合や掲載漏れの確認にも使う。文献の検索だけなら bibliography-fetch、キャッシュの管理だけなら bibliography-cache を使う。
---

# 巻末の参考文献を作る・見直す

**本文で引用したものに限らず、書誌として登録された資料をすべて、URL ごとに一件ずつ掲載する。** 人物設定、場面の構想、言葉遣い、ルビや文体の検討に用いた資料も含む。原稿は [bibliography.xml](../../../manuscript/bibliography.xml)。照合だけの依頼では書き換えない。

## 1. 登録簿と原稿の差を調べる

- [巻末の規則](../../../manuscript/AGENTS.md#巻末の参考文献)を読み、既存原稿があればルートで `python3 scripts/manuscript.py --check-bibliography` を実行する。未掲載、登録簿にない URL、確認日の違いを区別する。登録簿にない項目は URL 変更や登録漏れを確認し、機械的に削除しない。
- [bibliography-cache](../bibliography-cache/SKILL.md) に従い、[登録簿](../../../.bibliography-cache/registry.json)の `records` が指す各ディレクトリの `metadata.json` を読む。`citation.md` は書誌の補足、`notes.md` や `collections/` は利用目的の確認に使う。検索結果やコレクション自体を別の文献として数えない。
- 下の例は初回は全件、更新時は未掲載または確認日が異なる書誌を表示する。原稿を自動生成・上書きしない。

```bash
python3 - <<'PY'
import json
from pathlib import Path
import xml.etree.ElementTree as ET

cache = Path('.bibliography-cache')
records = json.loads((cache / 'registry.json').read_text(encoding='utf-8'))['records']
xml = Path('manuscript/bibliography.xml')
listed = {}
if xml.exists():
    listed = {li.find('a').get('href'): li.findtext('time') for li in ET.parse(xml).findall('ul/li')}
for path in sorted(set(records.values())):
    data = json.loads((cache / path / 'metadata.json').read_text(encoding='utf-8'))
    if listed.get(data['url']) != data['accessed_at']:
        print(path, data['title'], data['url'], data['accessed_at'], sep='\t')
PY
```

## 2. 使い道で分類し、読者向けの書誌に整える

- 既存の `h2` と並び順を尊重する。初回は「三國志」「史書・地誌」「経書・詩文・字書」「研究書・論文」「地図・街道・城郭」「簡牘・出土品・展示」を先に置き、創作・受容、辞書・事典、語句の用例、ルビ、表記・語彙・文体の分析資料を続ける。史書は書名・巻次順、近代小説は著者別にまとめる。
- **三国志を題材とした作品と関連資料**には吉川英治『三国志』や関連展示などを置く。吉川作品はルビの比較にも使うが、二重掲載しない。
- **ルビの基準を定めるために用いた作品（青空文庫）**には森鴎外、夏目漱石、岡本綺堂、菊池寛、芥川竜之介、中島敦、太宰治の比較用作品を置く。[コーパスの出典](../../../scripts/ruby-sources.json)の `author`・`work`・`card`・`url` と照合する。青空文庫という掲載先だけで一括分類しない。
- 同じ題名でも巻、版、対象人物、掲載先、図書カードと本文などの違いを示す。たとえば吉川英治『三国志』赤壁の巻の図書カードと本文は別 URL なので両方を残す。複数の登録キーが同じ URL を指す場合は一件にまとめ、書誌の食い違いは確認する。
- 著者・注者、書名・論題、巻次・掲載誌・頁、刊年、掲載先、DOI などを確認できる範囲で記す。電子化の年を作品の初出年としない。正式題名未確認などの留保を残し、不明な項目は補作しない。追加調査が必要なら [bibliography-fetch](../bibliography-fetch/SKILL.md) を使う。

## 3. XML に反映する

[本文の入口](../../../manuscript/README.md)の終章の後に `## 巻末` を設け、「参考文献」から `bibliography.xml` にリンクする。章数に含めず、終章の本文や脚注に書き込まない。初回は次の形を使い、更新時は手で整えた既存の表記を保って差分を反映する。

```xml
<article lang="ja">
  <h1>参考文献</h1>
  <p>本文に引いた史料のほか、人物や場面の構想、言葉遣いや読みの検討に用いた資料を掲げた。書誌や検索結果に示された用例のみを参照したものも含む。各項末の日付は電子資料の確認日である。</p>
  <h2>三國志</h2>
  <ul>
    <li>陳壽撰・裴松之注<a href="https://zh.wikisource.org/wiki/三國志/卷01">『三國志』巻一　魏書一　武帝紀</a>、維基文庫。<time>2026-11-07</time></li>
  </ul>
</article>
```

分類ごとに `h2` と空でない `ul` を対にする。各 `li` は一行で、`a` の `href` に `url`、末尾の `time` に `accessed_at` をそのまま使う。作業日や `valid_until` に置き換えない。URL 中の `&` も `&amp;` にする。検索メモや内部の管理番号は原稿に入れない。

## 4. 掲載漏れと表示を確認する

```bash
python3 scripts/manuscript.py --preview --check-bibliography
python3 scripts/check-doc-links.py
```

- [検証スクリプト](../../../scripts/manuscript.py)は XML の形式・順序と登録簿の URL・確認日を照合する。書誌の内容、分類、リンク先の実在までは判定しない。エラー時は原因を確認して修正し、再実行する。
- `.preview/index.html` の目次と終章末から巻末に進めること、分類リンクと各項の表示を確認する。生成 HTML は編集しない。分類だけを変更した場合は移動前後で書誌と件数が変わっていないことも確かめる。
- 収録件数、追加・移動・保留した項目、照合とプレビューの確認結果を伝える。件数を過去の作業時点の値に固定しない。
