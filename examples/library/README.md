# サンプル：図書館の蔵書管理

harness-lint の動きを確かめるための、小さなサンプルです。実在の図書館の規則ではありません。

| 場所 | 内容 |
|---|---|
| `harness/掟.md`・`constraints.md`・`glossary.md` | ハーネス（規範・理由・用語） |
| `harness/xref.yaml` | ハーネスから仕様への参照の表 |
| `harness/wisdom.jsonl` | 教訓の例 |
| `spec/` | 階層化した仕様と `edges.yaml` |

```bash
harness-lint check examples/library
harness-lint wisdom check examples/library
```

## 教訓について

`harness/wisdom.jsonl` の教訓は、このサンプルに合わせて作った例です。実際の作業の記録ではありません。
`harness-lint wisdom add` で登録したもので、タグ（規則ID・用語・条項ID）はこのサンプルの中に実在します。

```bash
harness-lint wisdom list examples/library
harness-lint wisdom candidates examples/library --rule GLOSSARY-UNDEFINED --term 取置き貸出
```
