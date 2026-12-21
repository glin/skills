"""Check compatibility commands preserve Arc's cost contract."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).parent
SESSION = "12345678-1234-1234-1234-123456789abc"

# Model, direct and global price, Bedrock regional price.
CLAUDE_PRICES = (("claude-fable-5-2", 0.014, 0.0154), ("claude-opus-5-6", 0.008, 0.0088),
                 ("claude-sonnet-5-6", 0.004, 0.0044))
CLAUDE_CASES = tuple(case for model, list_price, regional in CLAUDE_PRICES for case in (
    (f"{model} direct", model, "parent", None, list_price),
    (f"{model} bedrock regional", model, "msg_bdrk_case", None, regional),
    (f"{model} bedrock global", model, "msg_bdrk_case", f"global.anthropic.{model}", list_price)))

def claude_lines(model, message_id, profile):
    usage = {"input_tokens": 1000, "output_tokens": 100, "cache_read_input_tokens": 10000}
    lines = []
    if profile:
        lines.append({"type": "attachment", "uuid": "attach", "timestamp": "2026-11-10T00:00:00Z", "sessionId": "session",
                      "attachment": {"type": "model", "identity": {"modelId": profile}}})
    lines.append({"type": "assistant", "timestamp": "2026-11-10T00:00:01Z", "sessionId": "session",
                  "message": {"id": message_id, "model": model, "content": [], "usage": usage}})
    return chr(10).join(json.dumps(line) for line in lines) + chr(10)


# Each request reads 100K cache tokens, writes 20K, and produces 10K output tokens.
CODEX_62_CASES = (
    ("direct Sol at threshold", "gpt-6.2-sol", "openai", "default", 272_000, 0.464),
    ("direct Astra above threshold", "gpt-6.2-astra", "openai", "priority", 272_001, 7.024),
    ("direct Astra 6.3 at threshold", "gpt-6.3-astra", "openai", "default", 272_000, 1.856),
    ("regional Bedrock Astra 6.3", "us.openai.gpt-6.3-astra", "amazon-bedrock", "default", 272_001, 3.8632),
    ("unpriced direct Astra 6.3 Ultrafast", "gpt-6.3-astra", "openai", "ultrafast", 272_000, None),
    ("regional Bedrock Sol", "openai.gpt-6.2-sol", "amazon-bedrock", "default", 272_001, 0.9658),
    ("global Bedrock Astra", "global.openai.gpt-6.2-astra", "amazon-bedrock", "default", 272_000, 1.856),
    ("unpriced Bedrock Sol Ultrafast", "openai.gpt-6.2-sol", "amazon-bedrock", "ultrafast", 272_000, None),
)
CODEX_62_UNTIL = "2026-11-19T08:00:05Z"


def write_codex_62_rollout(directory, model, provider, tier, input_tokens):
    file = Path(directory, "rollout-2026-11-19T08-00-00-" + SESSION + ".jsonl")
    usage = {
        "input_tokens": input_tokens,
        "cached_input_tokens": 100_000,
        "cache_write_input_tokens": 20_000,
        "output_tokens": 10_000,
        "reasoning_output_tokens": 0,
        "total_tokens": input_tokens + 10_000,
    }
    cumulative = {key: count * 2 for key, count in usage.items()}
    bill = {"thread_id": SESSION, "turn_id": "first", "usage": usage}
    records = (
        ("session_meta", {"id": SESSION, "source": "cli", "model_provider": provider}),
        ("thread_settings_applied", {"thread_settings": {"model_provider_id": provider, "service_tier": tier}}),
        ("event_msg", {"type": "task_started", "turn_id": "first"}),
        ("turn_context", {"turn_id": "first", "model": model}),
        ("token_usage_record", {**bill, "response_id": "included",
                                "thread_token_usage": usage, "turn_token_usage": usage}),
        ("event_msg", {"type": "token_count", "info": {"last_token_usage": usage, "total_token_usage": usage}}),
        ("token_usage_record", {**bill, "response_id": "excluded",
                                "thread_token_usage": cumulative, "turn_token_usage": cumulative}),
        ("event_msg", {"type": "token_count", "info": {"last_token_usage": usage, "total_token_usage": cumulative}}),
        ("event_msg", {"type": "task_complete", "turn_id": "first", "last_agent_message": "done"}),
    )
    with file.open("w", encoding="utf-8") as stream:
        for second, (kind, payload) in enumerate(records):
            timestamp = f"2026-11-19T08:00:{second:02d}Z"
            stream.write(json.dumps({"type": kind, "timestamp": timestamp, "payload": payload}) + "\n")
    return file


class AdapterContractTest(unittest.TestCase):
    def test_commands_preserve_nulls_coverage_windows_and_prefix(self):
        with tempfile.TemporaryDirectory() as directory:
            stub = Path(directory) / "arc fixture.py"
            report = {"schemaVersion": 2, "parent": {"costUsd": None, "pricedCostUsd": 1.25,
                "coverage": "recorded-gaps", "requestCountExact": False}, "children": [], "combined": {"costUsd": None}}
            stub.write_text("import json, sys" + chr(10) + "assert sys.argv[1:] == " + repr([
                "cost", SESSION, "--since", "2026-10-02T00:00:00Z", "--until", "2026-10-03T00:00:00Z",
                "--by-tool-kind", "--until-text", "finding", "--window-agent", "child", "--json"]) + chr(10)
                + "print(" + repr(json.dumps(report)) + ")", encoding="utf-8")
            env = {**os.environ, "ARC_STATUS": '"' + sys.executable + '" "' + str(stub) + '"'}
            for name in ["summarize_usage.py", "transcript_usage.py"]:
                for prefix in ["claude", "claude-code", "codex"]:
                    result = subprocess.run([sys.executable, str(SCRIPTS / name), prefix + ":" + SESSION,
                        "--since", "2026-10-02T00:00:00Z", "--until", "2026-10-03T00:00:00Z",
                        "--by-tool-kind", "--until-text", "finding", "--window-agent", "child"],
                        capture_output=True, text=True, encoding="utf-8", env=env)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout), report)

    def test_unrecognized_prefix_and_windows_path_are_unchanged(self):
        from arc_cost import normalize_target
        for value in ["other:" + SESSION, "codex:not-a-uuid", "C:/sessions/session.jsonl"]:
            self.assertEqual(normalize_target(value), value)

    def test_absent_arc_never_falls_back_to_local_prices(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in ["summarize_usage.py", "transcript_usage.py"]:
                result = subprocess.run([sys.executable, str(SCRIPTS / name), SESSION], capture_output=True,
                    text=True, env={**os.environ, "ARC_STATUS": "", "ARC_REPO": directory})
                self.assertEqual(result.returncode, 2)
                self.assertIn("Arc cost command is unavailable", result.stderr)

    @unittest.skipUnless(os.environ.get("ARC_REPO"), "Arc integration requires a configured checkout")
    def test_claude_direct_and_bedrock_costs_reach_both_commands(self):
        for label, model, message_id, profile, expected in CLAUDE_CASES:
            with tempfile.TemporaryDirectory() as directory:
                projects = Path(directory) / "projects"
                file = projects / "sample" / "session.jsonl"
                file.parent.mkdir(parents=True)
                file.write_text(claude_lines(model, message_id, profile), encoding="utf-8")
                for name in ["summarize_usage.py", "transcript_usage.py"]:
                    with self.subTest(case=label, script=name):
                        result = subprocess.run([sys.executable, str(SCRIPTS / name), str(file), "--projects", str(projects)],
                            capture_output=True, text=True, encoding="utf-8", env={**os.environ, "ARC_STATUS": ""})
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertAlmostEqual(json.loads(result.stdout)["parent"]["costUsd"], expected, places=6)

    @unittest.skipUnless(os.environ.get("ARC_REPO"), "Arc integration requires a configured checkout")
    def test_codex_6_2_direct_and_bedrock_costs_reach_both_commands(self):
        for label, model, provider, tier, input_tokens, expected in CODEX_62_CASES:
            with tempfile.TemporaryDirectory() as directory:
                projects = Path(directory, "projects")
                codex = Path(directory, "codex")
                projects.mkdir()
                codex.mkdir()
                file = write_codex_62_rollout(codex, model, provider, tier, input_tokens)
                for name in ["summarize_usage.py", "transcript_usage.py"]:
                    with self.subTest(case=label, script=name):
                        result = subprocess.run(
                            [sys.executable, str(SCRIPTS / name), str(file), "--projects", str(projects),
                             "--codex-sessions", str(codex), "--until", CODEX_62_UNTIL],
                            capture_output=True, text=True, encoding="utf-8", env={**os.environ, "ARC_STATUS": ""},
                        )
                        self.assertEqual(result.returncode, 0, result.stderr)
                        report = json.loads(result.stdout)
                        self.assertEqual(Path(report["source"]["file"]), file)
                        self.assertEqual(report["parent"]["models"], [model])
                        self.assertEqual(report["parent"]["requests"], 1)
                        self.assertEqual(report["parent"]["costUsd"], expected)

if __name__ == "__main__":
    unittest.main()
