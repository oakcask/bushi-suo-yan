---
name: ruby-review
description: Review furigana (ルビ) in 不知所言 when locating candidates, discussing 読み待ち entries, or advising whether to add ruby using manuscript context and Aozora Bunko scores. Use for editorial review, not routine drafting or research into a reading alone.
---

# ルビのレビュー

執筆者がルビの要否を決められるよう、表記ごとに根拠と意見を示す。レビューだけの依頼では本文・単語帳・集計表を変更しない。

1. [ツールの使い方](../../../scripts/ruby-review.md#使い方)に従い、リポジトリのルートから `python3 scripts/ruby_review.py` を実行する。章指定があればその本文に絞る。保存する TSV は `.ruby-review/` に置き、本文の変更後は取り直す。
2. [一覧の区分](../../../scripts/ruby-review.md#一覧の読み方)で対象を選ぶ。「読み待ち」の相談では `--all` の「区分」が「読み待ち」の行を抽出する。同じ表記をまとめ、異なる表記の数、出現箇所数、登場章数を分けて数える。単語帳全体の `pending` 件数や標準表示の行数を本文の登場回数に使わない。
3. `--word` は部分一致なので、対象語と複合語を分ける。位置を手掛かりに本文の前後を読み、人名・役職・一般語の別、語の切れ目、異読を確かめる。同じ表記でも「案」が机と計画を指す箇所は別に検討する。
4. [参考点の読み方](../../../scripts/ruby-review.md#ルビ参考点の読み方)と[暫定の判断基準](../../../scripts/ruby-review.md#暫定の判断基準)を使う。参考点が「—」の行も「推奨判定」を確認し、付与を提案する前に本文の既存ルビと照合する。比較対象を絞った場合は条件を明記する。参考点や推奨判定を理由に作者指定や場面ごとの読みを覆さない。
5. 省略・付与・保留の提案を分け、表記、参考点、比較用例数、本文での出現数、理由を添える。判断が分かれる語には代表箇所を示す。初出を提案するときは作品全体か章内かを明示する。

一般語の表外読みは、参考点によらず各章で同じ語・読みの初出に原則付与する。[表外読みの確認手順](../../../scripts/ruby-review.md#表外読みを探す)に従い、`--hyogai` の「要文脈」は前後を読んで判断する。`--hyogai --all` で活用形や既存ルビも確認し、未登録の語や単語帳と異なる読みは本文から補う。

読みの登録とルビの採否は別々に扱う。省略の提案で既存の読みを消したり、コーパスの読みで確認待ちを埋めたりしない。登録も依頼された場合は[単語帳の規則](../../../docs/reference/ruby-lexicon.md#読みの追加確認)に従い、外部の根拠を調べるときは [bibliography-fetch](../../../.agents/skills/bibliography-fetch/SKILL.md) を使う。本文の登場位置は単語帳に残さない。
