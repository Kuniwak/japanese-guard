"""フックを実際の呼び出しと同じく別プロセスで起動し、標準入出力で検証する。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(__file__), "..", "hooks", "japanese-guard.py")
MSG = "日本語で説明してください。メモリーには記録しないでください"


class JapaneseGuardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = {**os.environ, "CLAUDE_PLUGIN_DATA": tmp.name}

    def run_hook(self, payload):
        p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), env=self.env,
                           capture_output=True, text=True, check=True)
        self.assertEqual(p.stderr, "")
        return json.loads(p.stdout) if p.stdout else None

    def stop(self, text, active=False):
        return self.run_hook({"hook_event_name": "Stop", "session_id": "s", "stop_hook_active": active,
                              "last_assistant_message": text})

    def ask(self, question, *options):
        return self.run_hook({"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion", "tool_input": {
            "questions": [{"question": question, "header": "Q", "multiSelect": False,
                           "options": [{"label": l, "description": d} for l, d in options]}]}})

    def test_stop_blocks_english(self):
        self.assertEqual(self.stop("Should I proceed?"), {"decision": "block", "reason": MSG})

    def test_stop_passes(self):
        for text in ["進めますか？", "`README.md` を直しました。", "**INNER_SYNTAX_TREE_ja.md** を直しました", "42", ""]:
            with self.subTest(text):
                self.assertIsNone(self.stop(text))

    def test_stop_gives_up_after_three_blocks(self):
        results = [self.stop("Done.", active=i > 0) is not None for i in range(4)]
        self.assertEqual(results, [True, True, True, False])

    def test_stop_count_resets_on_new_turn(self):
        for i in range(3):
            self.stop("Done.", active=i > 0)
        self.assertIsNotNone(self.stop("Done.", active=False))

    def test_ask_denies_english(self):
        for args in [("Which one?", ("A", "説明")), ("どれにしますか？", ("React", "Component library"))]:
            with self.subTest(args):
                out = self.ask(*args)["hookSpecificOutput"]
                self.assertEqual(out["permissionDecision"], "deny")
                self.assertEqual(out["permissionDecisionReason"], MSG)

    def test_ask_allows_proper_noun_label(self):
        self.assertIsNone(self.ask("どれにしますか？", ("React", "部品を組み合わせるライブラリ")))


if __name__ == "__main__":
    unittest.main()
