# 規則の一覧

重さは3段階です。

| 重さ | 意味 | 既定の終了コードへの影響 |
|---|---|---|
| `ERROR` | 規約違反。修正が必要 | 1 になる |
| `GAP` | 仕様そのものの空白や衝突。人の判断が必要で、機械的には埋めない | 1 になる（`--fail-on error` で通せる） |
| `WARN` | 確認を促すだけ | 影響しない（`--fail-on warn` で 1 にできる） |

## lint — レイアウト規約

| 規則 | 重さ | 内容 | 直し方 |
|---|---|---|---|
| `LAYOUT-FILE` | ERROR | `掟.md`・`constraints.md`・`glossary.md` のいずれかが無い | ファイルを作る |
| `LAYOUT-NUMBER` | ERROR | ハーネスに数値＋単位（「5冊」「14日間」など）が書かれている | 値を消し、仕様の条項IDで参照する。参照は `xref.yaml` に登録する |
| `LAYOUT-LENGTH` | ERROR | 行数が上限を超えている（掟は150行、ほかは500行） | 分割するか削る |
| `LAYOUT-DEFINITION` | WARN | `constraints.md` に用語の定義らしい文（「〜とは、」）がある | 定義を `glossary.md` に移す |
| `GLOSSARY-FORMAT` | WARN | `glossary.md` に「### 用語名」形式の定義が1つも無い | 書式に合わせる |
| `GLOSSARY-UNDEFINED` | ERROR | 「上位:」に、用語集に無い語が書かれている | その語を定義するか、上位を直す |
| `GLOSSARY-CYCLE` | ERROR | 上位をたどると元の語に戻る | 循環の経路が表示されるので、どこかの上位を切る |

出典・原典の行、URL、年号、規格番号（JIS・ISO）を含む行の数字は、値ではないので対象外です。

## graph — 用語の依存関係

| 規則 | 重さ | 内容 |
|---|---|---|
| `GRAPH-EMPTY` | ERROR | 用語が1つも無く、図を作れない |
| `RELATION-PARENT` | ERROR | 「関係型:」が、上位に書かれていない親を参照している |
| `RELATION-TYPE` | ERROR | 関係型が `is-a`・`has-a`・`制約`・`refine` のいずれでもない |
| `RELATION-MISSING` | WARN | 関係型を付け始めているのに、付いていない上位がある |

`graph` を単独で実行したときは、`GLOSSARY-UNDEFINED` と `GLOSSARY-CYCLE` も合わせて報告します。

## xref — ハーネスから仕様への参照

| 規則 | 重さ | 内容 |
|---|---|---|
| `XREF-ENV` | ERROR | 仕様を構成するファイル、または `xref.yaml` が無い |
| `XREF-EMPTY` | ERROR | 参照が1件も登録されていない |
| `XREF-DIRECTION` | ERROR | `from` がハーネスのファイルではない（仕様からハーネスへの参照は書かない） |
| `XREF-NO-TARGET` | ERROR | `to` が無い |
| `XREF-PATTERN` | ERROR | `to` が条項IDの形（`--id-pattern`）に合わない |
| `XREF-DANGLING` | ERROR | `to` の条項が仕様に存在しない |
| `XREF-NO-IDS` | WARN | 仕様から条項IDが1件も見つからない（`--id-pattern` の指定違いの可能性） |

## layers — 階層化した仕様の構造

| 規則 | 重さ | 内容 |
|---|---|---|
| `R1-DANGLING` | ERROR | 辺の `from`・`to`・`applies_to` が、定義されていない条項や行為を指している |
| `R2-CONFLICT` | GAP | 同じ行為に「禁止」と「例外としての許可」が着地し、例外がその禁止を `overrides` に挙げていない |
| `R3-COVERAGE` | ERROR | 到達できないセルを `claims` が主張している、または `defined_by` に未定義の条項がある |
| `R3-UNCOVERED` | GAP | 到達できる（状態×イベント）の帰結を、どの条項も定めていない |
| `R4-LAYER` | ERROR | `REFINES` が親から子を指している、または `EXCEPTION` が不変条件でないものを外そうとしている |

上位の行為にかかる制約は、`subtype_of` でつながった下位の行為にも及ぶものとして `R2` を判定します。

## wisdom — 教訓

`wisdom add` で登録するときと、`wisdom check` で登録済みの教訓を見直すときに使う規則です。
`check` には含まれません。

| 規則 | 重さ | 内容 |
|---|---|---|
| `WISDOM-FORMAT` | ERROR | 行が JSON でない、項目が足りない・余る、id の形や重複、規則IDが無い、文章が空か長すぎる |
| `WISDOM-TAG` | ERROR | タグの規則ID・用語・条項IDが実在しない（規則の一覧、`glossary.md`、仕様と照合する） |
| `WISDOM-NUMBER` | ERROR | 教訓の文章に数値＋単位が書かれている |

用語を用語集から消したり、条項を仕様から消したりすると、それをタグにしていた教訓が `WISDOM-TAG` になります。
