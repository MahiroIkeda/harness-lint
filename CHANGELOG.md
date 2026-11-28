# Changelog

このプロジェクトの主な変更を、このファイルに記録します。

書式は [Keep a Changelog](https://keepachangelog.com/ja/1.1.0/) に基づき、
バージョン番号は [Semantic Versioning](https://semver.org/lang/ja/) に従います。
メジャーバージョンが 0 の間は、コマンドの引数や出力の形式を変えることがあります。

## [Unreleased]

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

[unreleased]: https://github.com/MahiroIkeda/harness-lint/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/MahiroIkeda/harness-lint/releases/tag/v0.1.0
