"""新しいドメインのハーネスの雛形を作る。

生成した直後の雛形は lint と graph に合格する。そこから glossary → 掟 → constraints の順に
書き進め、編集のたびに検査で確かめる、という進め方を想定している。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

OKITE_TEMPLATE = """# 掟 — {domain}ハーネス（規範層）

> 書き方:
> - 規範（〜せよ／〜してはならない）だけを書く。
> - 背景・理由は constraints.md へ、用語の定義は glossary.md へ。
> - 数値・固有の値は書かない。「値は仕様（条項ID）が定める」と委ね、xref.yaml に参照を登録する。
> - 各条に原典への参照を付ける。原典は人が選ぶ。

## 一、（最初の掟をここに書く）

（原典: 人が選んだ原典の名前と条文を書く）
"""

CONSTRAINTS_TEMPLATE = """# constraints — {domain}ハーネス（背景・理由層）

> 書き方:
> - 掟の背景・設計理由・境界事例の判定記録を書く。規範そのものは 掟.md へ。
> - 用語を定義する文を書かない。定義は glossary.md へ。
> - 数値・固有の値は書かない（仕様に委ねる）。

## 背景

（掟の各条がなぜ必要か、原典のどの考え方に基づくかを書く）

## 境界事例の判定記録

（層分けや関係型で迷った語の判定と根拠を残す）
"""

GLOSSARY_TEMPLATE = """# 用語集 — {domain}（語彙層）

> 書き方:
> - 1語 = 「見出し／上位／関係型／定義／出典」。ルート語は「上位: なし」（関係型の行は不要）。
> - 関係型は is-a / has-a / 制約 / refine の4種。上位の親と1対1で「親=型」と書く。
> - 定義は「上位概念＋区別する特徴」の形で書く。
> - 後で使う語ほど先（上）に定義する。

### {domain}
上位: なし
定義: （このドメインの最上位の概念を、上位概念＋区別する特徴の形で書く）
出典: （人が選んだ原典の名前と条文を書く）
"""

XREF_TEMPLATE = """# xref — ハーネス → 仕様の参照表（{domain}）
# 向き: from は必ずハーネス側（掟.md / constraints.md / glossary.md）、to は仕様の条項ID。
# ハーネスに「値は仕様が定める」と書いた箇所を、1件ずつ登録する。
# 形式:
# - from: 掟.md#アンカー
#   to: 条項ID
#   note: 何を委ねているか
entries:
"""

HOOK_SETTINGS = {
    "hooks": {
        "PostToolUse": [
            {
                "matcher": "Edit|Write",
                "hooks": [{"type": "command", "command": "harness-lint hook", "timeout": 60}],
            }
        ]
    }
}


WISDOM_HOOK_COMMAND = "harness-lint hook --wisdom"


def hook_settings(*, with_wisdom: bool = False) -> Mapping[str, object]:
    """.claude/settings.json の内容。

    with_wisdom を付けると、教訓の仕組みを有効にし、登録待ちを残したまま終わらないよう
    Stop フックにも登録する。
    """
    if not with_wisdom:
        return HOOK_SETTINGS
    command = {"type": "command", "command": WISDOM_HOOK_COMMAND, "timeout": 60}
    return {
        "hooks": {
            "PostToolUse": [{"matcher": "Edit|Write", "hooks": [command]}],
            "Stop": [{"hooks": [command]}],
        }
    }


def scaffold(
    target: Path,
    domain: str,
    *,
    force: bool = False,
    with_hook: bool = True,
    with_wisdom: bool = False,
) -> list[str]:
    """target にハーネスの雛形を作り、何をしたかを1行ずつのメッセージで返す。

    既にあるファイルは force を付けない限り上書きしない。
    """
    files = {
        target / "harness" / "掟.md": OKITE_TEMPLATE.format(domain=domain),
        target / "harness" / "constraints.md": CONSTRAINTS_TEMPLATE.format(domain=domain),
        target / "harness" / "glossary.md": GLOSSARY_TEMPLATE.format(domain=domain),
        target / "harness" / "xref.yaml": XREF_TEMPLATE.format(domain=domain),
    }
    if with_hook:
        settings = hook_settings(with_wisdom=with_wisdom)
        settings_text = json.dumps(settings, ensure_ascii=False, indent=2) + "\n"
        files[target / ".claude" / "settings.json"] = settings_text

    messages: list[str] = []
    for path, content in files.items():
        if path.exists() and not force:
            messages.append(f"skip（既にある。--force で上書き）: {path.as_posix()}")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        messages.append(f"生成: {path.as_posix()}")
    return messages
