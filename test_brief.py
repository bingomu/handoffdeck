"""Project draft tests. Only synthetic inputs and mocked, offline completion processes."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from board import check_profile, empty_profile
from scripts import assist
from scripts.brief import suggest


TEXT = dict(summary="A private travel journal.", mission="Write offline.", vision="Keep every trip.",
            action="Users save a journal entry", objective="Test offline writing.",
            test="Testers reopen an entry after a restart", channels="App Store")


def response(fields):
    return subprocess.CompletedProcess([], 0, stdout=(json.dumps(fields) + " [end of text]").encode())


class BriefTest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.snapshot = dict(project="Field Notes", profile=empty_profile(), items=[], notes=[dict(body="private-note")])
        settings = patch.object(assist, "_settings", return_value=("fake-llama", "fixture.gguf"))
        self.settings = settings.start()
        self.addCleanup(settings.stop)
        process = patch("scripts.brief.subprocess.run", return_value=response(TEXT))
        self.run = process.start()
        self.addCleanup(process.stop)

    def draft(self, lang="zh", context="", engine="qwen"):
        original = deepcopy(self.snapshot)
        result = suggest(self.snapshot, self.home, lang, context)
        self.assertEqual(self.snapshot, original)
        self.assertEqual(result["engine"], engine)
        profile = result["profile"]
        self.assertTrue(profile["draft"])
        check_profile(profile)
        self.assertEqual(list(self.home.iterdir()), [])
        return profile

    def test_manual_fields_and_whole_sections_survive_a_draft(self):
        base = self.snapshot["profile"]
        base.update(version=7, summary="My own summary.", vision="My vision.")
        base["metric"].update(name="Trips", current="0")
        base["okrs"] = [dict(objective="Test export", results=[])]
        base["business"].update(aliases="Diary", channels="Direct", pricing="Per trip", currency="USD",
                                current="0", target="750.00", cost="150", period="First year",
                                milestones=[dict(when="May", goal="Ship")])
        profile = self.draft("en")
        self.assertEqual(profile, dict(base, mission=TEXT["mission"], draft=True))
        profile["business"]["milestones"].clear()
        self.assertEqual(len(base["business"]["milestones"]), 1)

    def test_limits_prompt_and_uses_only_text_outputs(self):
        self.snapshot["items"] = [dict(title=f"task-{i}", stage="build", note="private-task") for i in range(6)]
        self.snapshot["items"].append(dict(title="Offline notes", stage="verify", status="active"))
        self.snapshot["stage"] = "development"
        prompts = []

        def completion(args, **options):
            self.assertIn("--offline", args)
            self.assertNotIn("for hikers", str(args))
            self.assertNotIn("for hikers", str(options["env"]))
            path = Path(args[args.index("-f") + 1])
            prompts.append(path.read_text(encoding="utf-8"))
            return response(TEXT)

        self.run.side_effect = completion
        draft = self.draft("en", "An offline journal for hikers.")
        for expected in ("Field Notes", "for hikers", "development", "Offline notes", "verify"):
            self.assertIn(expected, prompts[0])
        for blocked in ("private-note", "private-task", "task-4", "task-5"):
            self.assertNotIn(blocked, prompts[0])
        self.assertFalse(Path(self.run.call_args.kwargs["cwd"]).exists())
        self.assertEqual(draft["metric"]["name"], "Weekly users who save a journal entry")
        result = draft["okrs"][0]["results"][0]
        self.assertEqual(result["title"], "Testers who reopen an entry after a restart")
        for field in (draft["metric"], result, draft["business"]):
            self.assertEqual((field["current"], field["target"]), ("", ""))
        self.assertEqual(draft["business"]["channels"], "App Store")
        self.assertFalse(draft["business"]["price"] or draft["business"]["cost"])

    def test_name_alone_yields_interviews_instead_of_a_guessed_product(self):
        self.run.return_value = response(dict(question="最近一次遇到什么问题？", followup="当时怎么处理？", channels="知乎"))
        profile = self.draft()
        self.assertIn("待确认", profile["summary"])
        self.assertEqual(profile["business"]["milestones"][0]["goal"], "最近一次遇到什么问题？")
        self.assertEqual(profile["business"]["channels"], "知乎")

    def test_unavailable_busy_timeout_and_injected_numbers_all_fall_back(self):
        with assist._running:
            self.draft(engine="local")
        self.settings.return_value = None
        self.draft(engine="local")
        self.run.assert_not_called()
        self.settings.return_value = ("fake-llama", "fixture.gguf")
        self.run.side_effect = subprocess.TimeoutExpired("fake-llama", 18)
        profile = self.draft("en", "Trip albums", engine="local")
        self.assertEqual(profile["summary"], "Trip albums")
        self.assertFalse(assist._running.locked())
        self.run.side_effect = None
        for unsafe in (dict(TEXT, current="100"), dict(TEXT, action="Earn $10"), dict(TEXT, channels="<script>")):
            self.run.return_value = response(unsafe)
            profile = self.draft("en", "Trip albums", engine="local")
            self.assertFalse(profile["business"]["current"])
