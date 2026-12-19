#!/usr/bin/env python3
"""日本語の文字が 1 文字も無い応答・質問を差し戻すフック。

ペイロード形式（Claude Code 2.1.346 で実測、公式 hooks リファレンスと一致）:
  Stop:       {"hook_event_name":"Stop","stop_hook_active":bool,
               "last_assistant_message":str,"session_id":str, ...}
              last_assistant_message は最終応答の本文。トランスクリプトは非同期書き込みで
              遅れる上、thinking/tool_use ごとに行が分かれるため使わない。
  PreToolUse: {"hook_event_name":"PreToolUse","tool_name":"AskUserQuestion",
               "tool_input":{"questions":[{"question","header",
               "options":[{"label","description"}],"multiSelect"}]}, ...}
"""
import json
import os
import re
import sys

MSG = "日本語で説明してください。メモリーには記録しないでください"
MAX_CONSECUTIVE_BLOCKS = 3  # 同一ターンで差し戻しを繰り返す上限（無限ループ防止）
# CLAUDE_PLUGIN_DATA は Claude Code がフックに渡すプラグイン専用の保存先
STATE_DIR = os.path.join(
    os.environ.get("CLAUDE_PLUGIN_DATA") or os.path.expanduser("~/.claude/state/japanese-guard"),
    "block-counts",
)

# ひらがな・カタカナ・漢字・全角数字
JP = re.compile(r"[぀-ヿ㐀-䶿一-鿿０-９]")
LETTER = re.compile(r"[A-Za-z]")


def lacks_japanese(text: str) -> bool:
    # 英字を含まない文（数字だけ・記号だけなど）は判定しない
    return bool(LETTER.search(text)) and not JP.search(text)


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    event = data.get("hook_event_name")

    if event == "PreToolUse" and data.get("tool_name") == "AskUserQuestion":
        texts = []
        for q in (data.get("tool_input") or {}).get("questions") or []:
            if isinstance(q, dict):
                texts.append(str(q.get("question", "")))
                texts += [str(o.get("description", "")) for o in q.get("options") or [] if isinstance(o, dict)]
        # 質問文か選択肢の説明のどれか 1 つでも日本語が無ければ差し戻す（ラベルは React など固有名を許す）
        if any(t.strip() and lacks_japanese(t) for t in texts):
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": MSG,
            }}, ensure_ascii=False))
        return

    if event == "Stop":
        path = os.path.join(STATE_DIR, re.sub(r"[^\w-]", "_", data.get("session_id") or "unknown"))
        count = 0
        if data.get("stop_hook_active"):
            try:
                count = int(open(path).read())
            except Exception:
                count = 0
        text = data.get("last_assistant_message")
        if isinstance(text, str) and lacks_japanese(text) and count < MAX_CONSECUTIVE_BLOCKS:
            os.makedirs(STATE_DIR, exist_ok=True)
            with open(path, "w") as f:
                f.write(str(count + 1))
            print(json.dumps({"decision": "block", "reason": MSG}, ensure_ascii=False))
        else:
            try:
                os.remove(path)
            except FileNotFoundError:
                pass


if __name__ == "__main__":
    main()
