これは正史三国志を題材にした歴史小説「不知所言」の執筆プロジェクトです。

* 小説本文の章区切りは、部と章のみです。それ以下のレベルは設定しません。
* 執筆した小説本文は `manuscript/` に一章につき一つのXMLファイルとして置き、[本文配置の規則](manuscript/AGENTS.md)に従ってください。追加・改稿後は `python3 scripts/manuscript.py --preview` で検証してください。構想・場面設計などの入力資料と混在させないでください。
* 現在の日付を構想、人物設定、世界設定、場面設計資料にログとして残さないようにしてください。
* 本文執筆の入力資料は `docs/` に置き、[資料の入口](docs/README.md)から必要な章・主題を選んで参照してください。
* 本文の執筆・改稿前に、[全章共通の執筆指示](docs/scenes/narration.md)と[孔明の視点と迷いの描写](docs/scenes/kongming-viewpoint.md)を必ず読んでください。終章では呼称の規則を引き継ぎ、視点は[終章の語りの位置](docs/ideas/epilogue.md#語りの位置)に従ってください。
* 資料の追加・分割・移動・統合では、[資料整理の方針](docs/reference/documentation-authoring.md)に従って索引と参照先を更新してください。
* 執筆・改稿中に地の文とセリフのかき分けを定量的に確認するときは、[声のレビューツール](scripts/voice-review.md)のエージェント向け手順を参照してください。

作業に応じて次のスキルを使用してください。

* [footnote-review](.agents/skills/footnote-review/SKILL.md): 本文の脚注候補を抽出し、全編での重複を調べたり、脚注を追加・整理したりするとき。
* [ruby-review](.agents/skills/ruby-review/SKILL.md): 本文のルビ候補を抽出したり、参考点と用例からルビの要否を検討したりするとき。
* [manuscript-bibliography](.agents/skills/manuscript-bibliography/SKILL.md): 文献キャッシュから巻末の参考文献一覧を作成・更新・分類したり、掲載漏れを確認したりするとき。
* [bibliography-fetch](.agents/skills/bibliography-fetch/SKILL.md): 文献・史料・出典・引用情報を検索・確認するとき。
* [bibliography-cache](.agents/skills/bibliography-cache/SKILL.md): 書誌キャッシュを作成・更新・確認・正規化・検証するとき。
* [docs-progressive-disclosure](.agents/skills/docs-progressive-disclosure/SKILL.md): `docs/` の資料を追加・移動・分割・統合したり、参照経路を変更したりするとき。通常の文章修正は対象外です。
* [repo-guardrails](.agents/skills/repo-guardrails/SKILL.md): `AGENTS.md`、プロジェクト内スキル、検証スクリプトを追加・改訂・レビューするとき。
