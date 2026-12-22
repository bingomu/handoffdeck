"""No real accounts or inference: use a disposable local executable and synthetic JSONL."""
import json
from pathlib import Path
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from scripts import codex_runner as runner


def usage(allowed=True, used=42):
    return dict(ordinaryUsageAllowed=allowed, rateLimitsByLimitId={
        "codex": dict(limitId="codex", primary=dict(usedPercent=used, resetsAt=int(time.time()) + 3600),
                      secondary=None, spendControlReached=False, rateLimitReachedType=None)})


def item(kind, **fields):
    return dict(type="item.completed", item=dict(type=kind, **fields))


def checks(command="python3 -B -m unittest", output="Ran 2 tests in 0.02s\n\nOK", code=0):
    return item("command_execution", command="/bin/zsh -lc '" + command + "'", aggregated_output=output,
                exit_code=code, status="completed" if not code else "failed")


def result(verdict="pass"):
    return [item("agent_message", text=json.dumps(dict(verdict=verdict, summary="done", feedback="fix error"))),
            dict(type="turn.completed")]


class CodexRunnerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "source folder"
        self.root.mkdir()
        self.task = json.dumps(dict(title="correct a bug", acceptance="cover empty values", test_only=False))
        self.bin = self.base / "codex"
        for key, value in (("_cli", lambda: str(self.bin)), ("_failure", None), ("_retry_at", 0)):
            patcher = patch.object(runner, key, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake(self, events, allowed=True, used=34, login="chatgpt", after=""):
        self.bin.write_text(f"""#!{sys.executable}
import json,sys,os,pathlib
def send(x): print(json.dumps(x),flush=True)
if sys.argv[1]=='app-server':
    for line in sys.stdin:
        request=json.loads(line)
        if request['method']=='initialized': continue
        val={{'initialize':{{}},'account/read':{{'account':{{'type':{login!r}}}}},
             'account/rateLimits/read':{usage(allowed,used)!r}}}[request['method']]
        send(dict(id=request['id'],result=val))
elif sys.argv[1]=='exec':
    folder=pathlib.Path(__file__).parent
    (folder/'seen').write_text(json.dumps([sys.argv,sys.stdin.read(),'CODEX_API_KEY' in os.environ]))
    for x in {events!r}:send(x)
    {after}
""")
        self.bin.chmod(0o700)

    def test_backend_permission_and_all_windows_are_required(self):
        for value in (False, None, 1):
            data = usage(value)
            with self.subTest(value=value):
                try:
                    self.assertNotEqual(runner._limits(data)["state"], "ready")
                except ValueError:
                    self.assertIsNot(value, False)
        data = usage(used=90)
        bucket = data["rateLimitsByLimitId"]["codex"]
        self.assertEqual(runner._limits(data)["state"], "ready")
        bucket.update(secondary=dict(usedPercent=91, resetsAt=int(time.time())+120))
        data.update(rateLimits=usage()["rateLimitsByLimitId"]["codex"])
        self.assertEqual(runner._limits(data)["reset"], bucket["secondary"]["resetsAt"])
        bucket.update(secondary=None, spendControlReached=True)
        self.assertNotEqual(runner._limits(data)["state"], "ready")
        bucket.update(spendControlReached=False, primary=None)
        with self.assertRaises(ValueError):
            runner._limits(data)

    def test_limit_does_not_spawn_an_exec(self):
        self.fake([], False, 100)
        with self.assertRaises(runner.Unavailable) as failure:
            runner.run(self.root, "develop", self.task)
        self.assertEqual(failure.exception.state, "quota")
        self.assertFalse(failure.exception.started)
        self.assertGreater(failure.exception.reset, time.time())
        self.assertFalse((self.base / "seen").exists())

    def test_no_inference_on_api_account_or_unreadable_report(self):
        self.fake([], login="apiKey")
        self.assertEqual(runner.quota()["state"], "auth")
        self.bin.unlink()
        self.assertEqual(runner.quota()["state"], "auth")  # throttled read
        with patch.object(runner, "_retry_at", 0):
            self.assertEqual(runner.quota()["state"], "error")
        self.assertFalse((self.base / "seen").exists())

    def test_both_roles_require_new_checks_and_isolated_sessions(self):
        self.fake([checks(), *result()])
        with patch.dict(os.environ, CODEX_API_KEY="must-not-forward"):
            for role, access in (("develop", "write"), ("review", "read")):
                delivery = runner.run(self.root, role, self.task, previous="review_context")
                argv, prompt, leaked = json.loads((self.base / "seen").read_text())
                self.assertFalse(leaked)
                self.assertTrue(set(("--strict-config", "--ephemeral", "--ignore-user-config",
                                     "--skip-git-repo-check", "permissions.handoffdeck.network.enabled=false",
                                     'approval_policy="never"', 'shell_environment_policy.inherit="none"')) <= set(argv))
                self.assertIn('"' + str(self.root) + '"="' + access + '"', " ".join(argv))
                self.assertNotIn("review_context", " ".join(argv))
                self.assertIn("review_context", prompt)
                self.assertIn("python3 -B -m unittest", delivery["tests"])
                self.assertEqual(delivery["verdict"], "pass")
            self.fake([], allowed=False, used=100)
            with self.assertRaises(runner.Unavailable) as failure:
                runner.run(self.root, "review", self.task)
            self.assertFalse(failure.exception.started)

    def test_test_only_uses_read_only_profile(self):
        self.fake([checks("node --test", "ℹ pass 7\nℹ fail 0"), *result()])
        task = json.dumps(dict(title="test only", test_only=True))
        delivery = runner.run(self.root, "develop", task)
        argv = json.loads((self.base / "seen").read_text())[0]
        self.assertIn('"' + str(self.root) + '"="read"', " ".join(argv))
        self.assertIn("node --test", delivery["tests"])

    def test_no_pass_on_missing_failed_faked_stale_or_empty_tests(self):
        for events in ([], [checks("echo pytest", "2 passed")],
                       [checks("pytest || true", "2 passed")], [checks("pytest", "1 failed, 2 passed")],
                       [checks("pytest", "2 passed", 1)], [checks("pytest", "0 passed")],
                       [checks(), item("file_change")], [checks("pytest", "failed", 1), checks()]):
            with self.subTest(events=events):
                actual = runner._read_result([*events, *result()], False)
                self.assertEqual(actual["verdict"], "fix")
                self.assertFalse(actual["tests"])
        self.assertEqual(runner._read_result(result("decision"), True)["verdict"], "decision")
        with self.assertRaises(runner.Unavailable):
            runner._read_result([item("file_change"), *result()], True)
        rerun = [checks("pytest", "1 failed", 1), item("file_change"), checks("pytest", "2 passed")]
        self.assertEqual(runner._read_result([*rerun, *result()], False)["verdict"], "pass")

    def test_explicit_quota_and_other_interruptions_are_distinct(self):
        for events, code, after in (([dict(type="turn.failed", error={"message": "usage_limit_exceeded"})],
                                     "quota", ""),
                                    ([], "quota", 'print("usage limit exceeded",file=sys.stderr)'),
                                    ([checks()], "error", ""),
                                    ([checks(), *result()], "error", "sys.exit(1)")):
            with self.subTest(code=code):
                self.fake(events, after=after)
                with self.assertRaises(runner.Unavailable) as failure:
                    runner.run(self.root, "review", self.task)
                self.assertEqual(failure.exception.state, code)
                self.assertTrue(failure.exception.started)

    def test_cancel_before_and_during_exec(self):
        self.fake([], after="import time;time.sleep(8)")
        event = runner.threading.Event()
        event.set()
        with self.assertRaises(runner.Unavailable) as failure:
            runner.run(self.root, "develop", self.task, cancel=event)
        self.assertFalse(failure.exception.started)
        self.assertFalse((self.base / "seen").exists())
        event.is_set = lambda: (self.base / "seen").exists()
        with self.assertRaises(runner.Unavailable) as failure:
            runner.run(self.root, "develop", self.task, cancel=event)
        self.assertEqual(failure.exception.state, "cancelled")
        self.assertTrue(failure.exception.started)


if __name__ == "__main__":
    unittest.main()
