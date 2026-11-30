# harness-lint

[![CI](https://github.com/MahiroIkeda/harness-lint/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/MahiroIkeda/harness-lint/actions/workflows/ci.yml)
[![最新のリリース](https://img.shields.io/github/v/release/MahiroIkeda/harness-lint?label=release)](https://github.com/MahiroIkeda/harness-lint/releases/latest)
[![対応する Python](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2FMahiroIkeda%2Fharness-lint%2Fmain%2Fpyproject.toml)](pyproject.toml)
[![ライセンス](https://img.shields.io/github/license/MahiroIkeda/harness-lint)](LICENSE)

AIエージェントに守らせる規範（ハーネス）と、その元になる仕様を、決定的に検査するコマンドラインツールです。
規範が守られていない箇所をプログラムで検出し、AIエージェントに差し戻します。

A deterministic linter for AI-agent harnesses (norms, rationale, glossary) and layered specifications, written in Python.

- **検査する**：ハーネスの書き方、用語の依存関係、仕様への参照、仕様の構造を、4つの検査で確かめます。
  検査に AI は使わず、同じ入力には同じ結果を返します。
- **差し戻す**：Claude Code のフックとして動き、エージェントがファイルを編集するたびに検査して、違反を返します。
- **教訓を渡す**：同じ違反を繰り返したら教訓を書かせて貯め、次に関係する違反が起きたときに指摘と一緒に渡します。

上の3つは実装済みで、[リリース](https://github.com/MahiroIkeda/harness-lint/releases)として公開しています。
テストは CI で、Linux の Python 3.11〜3.14 と、Windows の Python 3.13 で実行しています。
版が 0.x の間は、コマンドの引数や出力の形式を変えることがあります。
PyPI には公開していないので、[使い方](#使い方)のとおり、このリポジトリから入れます。

![サンプルを検査して合格する様子と、掟に値を1行足して違反が検出される様子](docs/images/demo.svg)

上は合格するサンプルの検査、下は掟に値を直接書いた1行を足したときの検査です。
画像は [scripts/make_demo.py](scripts/make_demo.py) が実際にコマンドを実行し、その出力から作っています。
繰り返した違反の教訓を貯めて渡す場面は、[下の節](#繰り返した違反から教訓を貯める)に画像があります。

## なぜ作ったか

AIエージェントに長い指示文を渡しても、仕様から外れた出力は起こります。指示文を増やすほど、
同じ内容が複数の場所に書かれ、片方だけが直されて食い違うようにもなります。

そこで、書く場所と書き方を決め、決めたとおりになっているかを機械で確かめることにしました。
確かめる処理に AI は使いません。同じ入力には必ず同じ結果を返します。

| 対象 | 置き場所 | 役割 |
|---|---|---|
| ハーネス | `harness/掟.md` | 規範（〜せよ／〜してはならない）だけを書く |
| | `harness/constraints.md` | 掟の背景・理由・判断に迷った点の記録 |
| | `harness/glossary.md` | 用語の定義と、用語どうしの関係 |
| | `harness/xref.yaml` | 「この値は仕様のこの条項が定める」という参照の表 |
| 仕様 | `spec/L0_*.md`、`L1_*.md`、`L2_*.md` | 不変条件／機能規定／例外規定に分けた仕様 |
| | `spec/edges.yaml` | 条項どうしの関係と、状態×イベントの被覆の宣言 |

## 何を検査するか

| コマンド | 検査する内容 | 見つかる違反の例 |
|---|---|---|
| `lint` | ハーネスのレイアウト規約 | 掟に「5冊まで」と値を直接書いている |
| `graph` | 用語の依存関係 | 用語の定義が循環している、未定義の語を上位に置いている |
| `xref` | ハーネスから仕様への参照 | 存在しない条項を参照している |
| `layers` | 階層化した仕様の構造 | 例外と制約が同じ行為に着地し、どちらが勝つか決まっていない |

`check` は上の4つをまとめて実行します。`impact` は、条項を変えたときの波及先を列挙します。
`wisdom` は、教訓の登録・検査・一覧を行います。
規則の一覧は [docs/rules.md](docs/rules.md) にあります。

## 使い方

Python 3.11 以上で動きます。

```bash
git clone https://github.com/MahiroIkeda/harness-lint.git
cd harness-lint
pip install -e .

harness-lint check examples/library
```

```text
[PASS] lint
[PASS] graph  用語 10語 / 参照 11辺 / ルート 3語（is-a 4・has-a 5・制約 2・refine 0）
[PASS] xref  参照 5件 / 参照先の条項 4種
[PASS] layers
結果: ERROR 0件 / GAP 0件 / WARN 0件
```

`examples/library` は、図書館の蔵書管理を題材にした小さなサンプルです。

### 違反を入れてみる

サンプルの掟に値を直接書き、参照先を存在しない条項に変えると、次のように報告されます。

```text
[FAIL] lint
  harness/掟.md:33  ERROR  LAYOUT-NUMBER  数値＋単位が書かれている。値は仕様だけが定義し、ハーネスからは条項IDで参照する: 同時に借りられるのは5冊までとする。
[PASS] graph  用語 10語 / 参照 11辺 / ルート 3語（is-a 4・has-a 5・制約 2・refine 0）
[FAIL] xref  参照 5件 / 参照先の条項 4種
  harness/xref.yaml:16  ERROR  XREF-DANGLING  to『L2-9』が仕様に見つからない（存在しない条項への参照）
[PASS] layers
結果: ERROR 2件 / GAP 0件 / WARN 0件
```

終了コードは、合格が 0、指摘ありが 1、検査を実行できなかった場合が 2 です。

### 条項を足したときの衝突を見つける

サンプルの仕様には「取置きの資料は、貸出の上限に数えない」という例外があります。
ここに「延滞中の利用者には貸し出さない」という制約を1つ足すと、取置きの資料を延滞中の利用者に
貸してよいのかが決まっていない状態になります。`layers` はこれを見つけます。

```bash
harness-lint layers --edges examples/seeded/edges_延滞を追加.yaml
```

```text
[FAIL] layers
  examples/seeded/edges_延滞を追加.yaml  GAP  R2-CONFLICT  行為「取置き貸出」に、許可（L2-1、overrides=['L0-1']）と禁止（L0-3: 利用者が延滞中である）が同時に着地する。L0-3 は例外の対象に含まれておらず、どちらが勝つか未定義
結果: ERROR 0件 / GAP 1件 / WARN 0件
```

これは仕様の空白にあたるので、重さは `ERROR` と分けて `GAP` にしています。
どちらを優先するかは人が決めることで、ツールは埋めません。

### 変更の前に波及先を見る

```bash
harness-lint impact L0-1 examples/library
```

```text
「L0-1」を変更したときの波及先（3件）
  L2-1  ← E7: EXCEPTION → L0-1
  取置き貸出  ← E7: EXCEPTION の適用先
  貸出  ← E5: CONSTRAINT L0-1 → 貸出
定義が影響を受けうる（状態 × イベント）
  （予約済み × 貸出）  defined_by=['L1-1', 'L2-1']
```

### 用語の依存関係を図にする

`harness-lint graph examples/library` は、用語集から次の図（Mermaid）を出力します。
矢印は下位の語から上位の語へ向かい、ラベルは関係の型です。

```mermaid
graph BT
  T0["資料"]
  T1["利用者"]
  T2["資料の状態"]
  T3["在架"]
  T4["貸出中"]
  T5["予約済み"]
  T6["貸出"]
  T7["取置き貸出"]
  T8["貸出の上限"]
  T9["予約"]
  T3 -->|is-a| T2
  T4 -->|is-a| T2
  T5 -->|is-a| T2
  T6 -->|has-a| T0
  T6 -->|has-a| T1
  T7 -->|is-a| T6
  T7 -->|制約| T5
  T8 -->|制約| T6
  T8 -->|has-a| T1
  T9 -->|has-a| T0
  T9 -->|has-a| T1
```

## AIエージェントの編集のたびに検査する

Claude Code の PostToolUse フックに登録すると、エージェントがハーネスや仕様を編集するたびに
検査が走ります。違反があると終了コード 2 で終わり、指摘の内容がそのままエージェントに渡ります。
エージェントは指摘を読んで直し、また検査されます。

```mermaid
flowchart LR
  A[エージェントが<br>ファイルを編集] --> B[フックが<br>harness-lint を実行]
  B --> C{違反はあるか}
  C -->|ない| D[そのまま続行]
  C -->|ある| E[指摘をエージェントに<br>差し戻す]
  E --> A
```

`.claude/settings.json` に次を書きます。`harness-lint init` で雛形を作ると、この設定も一緒に作られます。

```json
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Edit|Write",
        "hooks": [{ "type": "command", "command": "harness-lint hook", "timeout": 60 }]
      }
    ]
  }
}
```

ハーネスと仕様以外のファイルを編集したときは、何もせずに通します。
`--log` を付けると検査のたびに結果を1行ずつ記録するので、何回目の編集で合格したかを後から数えられます。

## 繰り返した違反から教訓を貯める

フックに `--wisdom` を付けると、エージェントが同じ違反を繰り返したときに教訓を書かせて貯め、
次に関係する違反が起きたときに、その教訓を指摘と一緒に渡します。

![同じ違反を2回直した直後にフックが教訓の登録を求め、エージェントが wisdom add で教訓を登録し、次に同じ違反が起きたときに指摘のあとへその教訓が付く様子](docs/images/demo-wisdom.svg)

画像は、サンプルから教訓を外した写しで、フックと `wisdom add` を実際に実行した出力です
（[scripts/make_demo.py](scripts/make_demo.py) で作り直せます）。流れは次の3つです。

1. 同じ違反が2回目に直ったとき、検査に合格していても教訓の登録を求める。
2. 教訓の文章はエージェントが書く。保存の前に、タグ（規則ID・用語・条項ID）が実在するかを検査する。
3. 次に関係する違反が起きると、指摘の後に教訓が付く。

タグが実在しない教訓は、保存されません。

```text
[FAIL] wisdom
  ERROR  WISDOM-TAG  W-0002: 用語『延滞』が実在しない
```

教訓が付いた差し戻しは、次のようになります（一部）。

```text
[FAIL] lint
  harness/glossary.md:20  ERROR  GLOSSARY-UNDEFINED  「在架」の上位『所在』が用語集に定義されていない
【関連する教訓】以前、同じような違反のあとで登録された教訓です（1件）。
  W-0001 [GLOSSARY-UNDEFINED / 在架]  上位に置く語は、先に用語集で定義する。
```

どの教訓を渡すかは、タグと用語のつながりだけで決めます。同じ入力には同じ順番を返します。
文章の意味の近さは見ません。数え方と並べる順番は [docs/design.md](docs/design.md) に書いています。

`harness-lint init my-domain --domain 学習塾の申込 --wisdom` で、この設定を含む雛形を作れます。

## 新しいドメインで始める

```bash
harness-lint init my-domain --domain 学習塾の申込
harness-lint check my-domain
```

生成した直後の雛形は検査に合格します。そこから用語集、掟、constraints の順に書き進めます。

## CI で使う

`--format github` を付けると、GitHub Actions のプルリクエスト画面で、違反のある行に注釈が付きます。
`--format json` は、他のプログラムに結果を渡すための形式です。

```yaml
- run: pip install git+https://github.com/MahiroIkeda/harness-lint.git
- run: harness-lint check . --format github
```

`GAP`（仕様の空白）を残したまま通したい場合は `--fail-on error` を付けます。

## 設計

- **検査器は、入力を受け取って指摘のリストを返すだけの関数にしています。** ファイルの読み書き、表示、
  終了コードの決定は外側で行います。このため、ファイルを用意しなくても検査器をテストできます。
- **指摘は1つの型（規則のID・重さ・ファイル・行）で表します。** 出力形式を足すときに検査器を触らずに済みます。
- **用語の循環は、深さ優先探索で見つけて経路を示します。** 用語が長く連なっても止まらないよう、再帰を使っていません。
- **実行時の依存は PyYAML だけです。**

判断の理由と、既知の制限は [docs/design.md](docs/design.md) に書いています。

## テスト

```bash
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
mypy
```

テストの中心は、合格するサンプルに違反を1つだけ仕込み、狙った規則だけが検出することを確かめるものです
（[tests/test_seeded.py](tests/test_seeded.py)）。違反を見逃さないことと、関係のない規則が巻き込まれないことの
両方を確かめています。CI は Linux の Python 3.11〜3.14 と、Windows で実行します。

## 今後の予定

- [教訓の候補を、意味の近さで並べ替える層を別リポジトリで作る](https://github.com/MahiroIkeda/harness-lint/issues/5)
- [実在の公開仕様書への適用例を examples に追加する](https://github.com/MahiroIkeda/harness-lint/issues/1)
- [ブラウザで試せるデモを GitHub Pages に置く](https://github.com/MahiroIkeda/harness-lint/issues/2)
- [PyPI に公開する](https://github.com/MahiroIkeda/harness-lint/issues/3)

変更の履歴は [CHANGELOG.md](CHANGELOG.md) にあります。

## 背景

信州大学大学院での修士研究（仕様駆動開発と、AIエージェント向けのハーネスエンジニアリング）で使っている
検査スクリプトを、1つのパッケージとして作り直したものです。

## ライセンス

[MIT](LICENSE)
