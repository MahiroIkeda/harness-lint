# Changelog

このプロジェクトの主な変更を、このファイルに記録します。

書式は [Keep a Changelog](https://keepachangelog.com/ja/1.1.0/) に基づき、
バージョン番号は [Semantic Versioning](https://semver.org/lang/ja/) に従います。
メジャーバージョンが 0 の間は、コマンドの引数や出力の形式を変えることがあります。

## [Unreleased]

### Fixed

- 教訓の文章に特殊な改行文字（U+0085・U+2028・U+2029）が含まれていると、
  読み込むときに教訓のファイルが壊れた扱いになる不具合を修正した。

## [0.2.0] - 2026-11-29

繰り返した違反の教訓を貯め、次の差し戻しに添える仕組みを足しました。
`harness-lint hook --wisdom` を付けたときだけ動きます。付けなければ、フックの動きは 0.1.0 と同じです。
検査（lint / graph / xref / layers）の判定と、終了コードの意味は変えていません。

### Added

- `wisdom add`：教訓を登録する。保存の前に、形式と、タグ（規則ID・用語・条項ID）が実在するかを検査する。
- `wisdom check`：登録済みの教訓をすべて検査する。規則は `WISDOM-FORMAT`・`WISDOM-TAG`・`WISDOM-NUMBER`。
- `wisdom list`：教訓を一覧する。タグで絞り込める。
- `wisdom candidates`：違反に関係する教訓の候補を、順位と理由つきで出力する（`--format json`）。
- `wisdom pending`・`wisdom dismiss`：教訓の登録待ちの一覧と、人による取り下げ。
- `hook --wisdom`：違反が現れた回数を数え、繰り返した違反が直ったときに教訓の登録を求める。
  違反を差し戻すときは、関係する教訓を指摘のあとに添える。
  - `--wisdom-after N`：N回目の違反が直ったときに求める（既定は 2）。
  - `--wisdom-limit N`：添える教訓の数の上限（既定は 3）。
  - `--wisdom-distance N`：用語のつながりを何歩までたどって教訓を探すか（既定は 2）。
- `hook` は Stop フックとしても呼べる。`--wisdom` を付けていて教訓の登録待ちがあれば、終了を止める。
- `init --wisdom`：フックの設定で、教訓の仕組みを有効にする。
- `--log` の記録に、検査の結末（`outcome`：`fail`・`lesson_required`・`pass`）を残す（`--wisdom` のとき）。
- `--format json` の指摘に、関わる用語・条項の名前（`subjects`）を足した。
- サンプル（`examples/library`）に教訓の例を足した。

## [0.1.0] - 2026-11-29

最初のリリースです。

### Added

- `check`：下の4つの検査をまとめて実行する。
- `lint`：ハーネス（`掟.md`・`constraints.md`・`glossary.md`）のレイアウト規約を検査する。
  掟に数値＋単位が直接書かれている、行数が上限を超えている、などを検出する。
- `graph`：用語集から用語の依存関係を検査し、Mermaid の図を出力する。
  定義の循環は、経路を示して報告する。
- `xref`：ハーネスから仕様への参照表（`xref.yaml`）を検査する。
  存在しない条項への参照を、行番号つきで報告する。
- `layers`：階層化した仕様（`edges.yaml`）の構造を検査する。
  例外と制約の衝突、状態×イベントの被覆の漏れを検出する。
- `impact`：条項や行為を変更したときの波及先を列挙する。
- `hook`：Claude Code の PostToolUse フックとして動き、違反を終了コード 2 でエージェントに差し戻す。
- `init`：新しいドメインのハーネスと仕様の雛形を作る。生成した直後の雛形は検査に合格する。
- 指摘の重さ `ERROR`・`GAP`・`WARN` と、終了コードに反映する重さを選ぶ `--fail-on`。
- 出力形式 `text`・`json`・`github`（GitHub Actions の注釈）を選ぶ `--format`。
- 検査結果を JSON Lines で追記する `--log`。
- 終了コード：合格は 0、指摘ありは 1、検査を実行できなかった場合は 2。
- 図書館の蔵書管理を題材にしたサンプル（`examples/library`）。
- 規則の一覧（`docs/rules.md`）と設計メモ（`docs/design.md`）。

[unreleased]: https://github.com/MahiroIkeda/harness-lint/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/MahiroIkeda/harness-lint/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/MahiroIkeda/harness-lint/releases/tag/v0.1.0
