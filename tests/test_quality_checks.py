# SPDX-License-Identifier: GPL-2.0-only
"""Negative native quality gate contracts; failures must retain truthful evidence."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location(
    "quality_checks", Path(__file__).resolve().parents[1] / "tools/run_quality_checks.py")
QUALITY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(QUALITY)

# Speaks the submission protocol like the real CLI. Tests replace single parts of it.
FAKE_CLI = r'''
import configparser, hashlib, os, sys, time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
options = dict(argument[2:].split("=", 1) for argument in sys.argv[2:])
settings = configparser.ConfigParser()
settings.read(options["config"])
site, log = settings["Custom"], Path(options["location"], ".scrobbler.log")
tracks = [line.split("\t") for line in log.read_text().splitlines() if line[0] != "#"]
token = hashlib.md5((site["password_hash"] + "7").encode()).hexdigest()
query = dict(hs="true", p="1.2", c="qts", v="9.9.9", u=site["username"], t="7", a=token)
reply = urlopen("http://" + site["handshake_host"] + "/?" + urlencode(query)).read().decode().split()
data, when = [("s", reply[1])], int(options["recalc"]) - sum(int(track[4]) for track in tracks)
for index, (artist, album, title, number, length, _, _, mbid) in enumerate(tracks):
    for key, value in zip("atbmlionr", (artist, title, album, mbid, length, when, "P", number, "")):
        data.append((f"{key}[{index}]", value))
    when += int(length)
body = urlencode(data + [("portable", 1)]).encode()
urlopen(reply[3], body).read()
log.unlink()
assert os.environ["LC_ALL"] == "de_DE.UTF-8"
sys.stdout.reconfigure(encoding="utf-8")
print("INFO : 3 Protokolleinträge erfolgreich eingelesen")
print("Übermittlung abgeschlossen")
'''


class QualityChecksTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.checks = QUALITY.Checks(self.root, 2)

    def test_nonzero_exit_is_fatal_with_actual_exit_and_output(self):
        with self.assertRaisesRegex(ValueError, "exited 17"):
            self.checks.command("failing-tool", [sys.executable, "-c", "print('observed failure'); exit(17)"])
        record = self.checks.commands[0]
        self.assertEqual(record["status"], "FAIL")
        self.assertEqual(record["exit_code"], 17)
        self.assertIn("observed failure", (self.root / record["log"]).read_text())

    def test_timeout_is_fatal_and_preserves_partial_output(self):
        self.checks.timeout = 0.1
        with self.assertRaisesRegex(ValueError, "exceeded"):
            self.checks.command("timeout", [sys.executable, "-u", "-c",
                                            "import time; print('started'); time.sleep(5)"])
        record = self.checks.commands[0]
        self.assertTrue(record["timed_out"])
        self.assertEqual(record["status"], "FAIL")
        self.assertIn("started", (self.root / record["log"]).read_text())

    def test_missing_required_analyzer_is_fatal(self):
        with mock.patch.object(QUALITY.shutil, "which", return_value=None):
            with self.assertRaisesRegex(ValueError, "mandatory native tool is missing"):
                self.checks.tool("clang-tidy")
        self.assertEqual(self.checks.versions, {})

    def test_clazy_extra_arguments_are_split_and_wrapped_without_a_shell(self):
        self.assertEqual(QUALITY.clazy_extra_arguments({}), [])
        self.assertEqual(QUALITY.clazy_extra_arguments({"QTSCROBBLER_CLAZY_EXTRA_ARGS": ""}), [])
        value = "-nostdinc++ -isystem '/usr/include/c++/13' -isystem /a\\ b"
        self.assertEqual(QUALITY.clazy_extra_arguments({"QTSCROBBLER_CLAZY_EXTRA_ARGS": value}),
                         ["--extra-arg=-nostdinc++", "--extra-arg=-isystem", "--extra-arg=/usr/include/c++/13",
                          "--extra-arg=-isystem", "--extra-arg=/a b"])

    def test_badges_require_both_passing_raw_reports(self):
        coverage_dir = self.root / "coverage"
        mutation_dir = self.root / "mutation"
        coverage_dir.mkdir()
        mutation_dir.mkdir()
        coverage = {"mode": "gate", "target_passed": True, "totals": {
            "lines": {"covered": 2727, "count": 2754}, "branches": {"covered": 1055, "count": 1065}}}
        mutation = {"mode": "gate", "satisfies_target": True, "assertion_killed": 1398, "unique_mutants": 1735}
        script = QUALITY.ROOT / "tools/quality_badge_metrics.py"

        def badge_output():
            (coverage_dir / "summary.json").write_text(json.dumps(coverage))
            (mutation_dir / "summary.json").write_text(json.dumps(mutation))
            return subprocess.run([sys.executable, script, self.root], capture_output=True, text=True, timeout=5)

        passed = badge_output()
        self.assertEqual(passed.returncode, 0, passed.stderr)
        self.assertEqual(passed.stdout, "lines=99.01%\nbranches=99.06%\nmutation=80.57%\n")
        mutation["satisfies_target"] = False
        failed = badge_output()
        self.assertNotEqual(failed.returncode, 0)
        self.assertEqual(failed.stdout, "")

    def test_static_passes_clazy_extra_arguments_only_to_clazy(self):
        build = self.root / "build"
        build.mkdir()
        calls = []
        with mock.patch.object(QUALITY, "production_commands", return_value=[{"file": "/s/a.cpp"}]), \
                mock.patch.object(self.checks, "tool", side_effect=lambda name: "/bin/" + name), \
                mock.patch.object(self.checks, "command", side_effect=lambda name, args: calls.append((name, args))), \
                mock.patch.dict(QUALITY.os.environ, {"QTSCROBBLER_CLAZY_EXTRA_ARGS": "-nostdinc++"}):
            self.checks.static(build)
        arguments = dict(calls)
        self.assertEqual(arguments["clazy-standalone"][-2:], ["--extra-arg=-Werror", "--extra-arg=-nostdinc++"])
        self.assertNotIn("--extra-arg=-nostdinc++", arguments["clang-tidy"])
        self.assertNotIn("--extra-arg=-nostdinc++", arguments["cppcheck"])

    def test_complete_production_scope_includes_unexecuted_mtp(self):
        source, build = self.root / "source", self.root / "build"
        build.mkdir()
        files = ["src/lib/core.cpp", "src/lib/parse-mtp-libmtp.cpp", "src/cli/main.cpp", "src/qt/src/ui.cpp"]
        rows = []
        for name in files:
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("int unexecuted() { return 0; }")
            rows.append({"file": str(path), "directory": str(build), "command": "c++ -c " + str(path)})
        inventory = build / "compile_commands.json"
        inventory.write_text(json.dumps(rows[:-1]))
        with self.assertRaisesRegex(ValueError, "omits maintained production"):
            QUALITY.production_commands(build, source)
        inventory.write_text(json.dumps(rows + [{"file": "/generated/moc_core.cpp", "command": "c++"}]))
        selected = QUALITY.production_commands(build, source)
        self.assertEqual(len(selected), 4)
        self.assertTrue(any("parse-mtp-libmtp.cpp" in row["file"] for row in selected))

    def test_broken_local_document_link_fails(self):
        (self.root / "README.md").write_text("# Readme\n\n[Missing](missing.md)\n")
        with mock.patch.object(QUALITY, "REQUIRED_DOCS", ("README.md",)):
            with self.assertRaisesRegex(ValueError, "broken local document link"):
                QUALITY.validate_docs(self.root)

    def test_unclosed_fence_fails(self):
        (self.root / "README.md").write_text("# Readme\n\n```sh\nunclosed\n")
        with mock.patch.object(QUALITY, "REQUIRED_DOCS", ("README.md",)):
            with self.assertRaisesRegex(ValueError, "unclosed Markdown"):
                QUALITY.validate_docs(self.root)

    def test_runtime_version_must_match_exactly_for_both_entry_points(self):
        for program in ("scrobbler", "QTScrob"):
            QUALITY.require_runtime_version(f"{program} (v0.13.36): help", "0.13.36", program)
            for output in (f"{program} (v0.13.360): help", "unrelated text 0.13.36"):
                with self.subTest(program=program, output=output), self.assertRaises(ValueError):
                    QUALITY.require_runtime_version(output, "0.13.36", program)

    def test_missing_package_binary_fails_before_execution(self):
        with self.assertRaisesRegex(ValueError, "package binaries"):
            self.checks.package(self.root / "empty-build")
        self.assertEqual(self.checks.commands, [])

    def packaged_import(self, *change):
        script = f"#!{sys.executable}" + FAKE_CLI
        if change:
            self.assertEqual(script.count(change[0]), 1)
            script = script.replace(*change)
        with tempfile.TemporaryDirectory(dir=self.root) as temporary:
            package = Path(temporary)
            (package / "examples").mkdir()
            shutil.copy(QUALITY.ROOT / "examples/scrobble.log", package / "examples")
            (package / "scrobbler").write_text(script, encoding="utf-8")
            (package / "scrobbler").chmod(0o700)
            self.checks.packaged_import(package, {**os.environ, "http_proxy": "http://127.0.0.1:1"}, "9.9.9")

    def test_packaged_import_accepts_the_exact_german_workflow(self):
        self.checks.timeout = 10
        self.packaged_import()
        record = self.checks.commands[0]
        self.assertEqual(record["status"], "PASS")
        self.assertEqual([request["method"] for request in record["requests"]], ["GET", "POST"])

    def test_packaged_import_rejects_every_deviation(self):
        self.checks.timeout = 10
        done = 'print("Übermittlung abgeschlossen")'
        for change, message in (
                ((done, 'print("Submission complete")'), "in German"),
                ((done, done + '\nprint("warning", file=sys.stderr)'), "in German"),
                (("INFO : 3 Proto", "INFO : 2 Proto"), "in German"),
                (("urlopen(reply[3], body).read()", ""), "one handshake and one submission"),
                (('v="9.9.9"', 'v="9.9.8"'), "unexpected handshake"),
                (("when += int(length)", "when += 1"), "exact packaged example tracks"),
                (("log.unlink()", ""), "clear the imported copy"),
                (("log.unlink()", "sys.exit(1)"), "exited 1")):
            with self.subTest(change=change):
                with self.assertRaisesRegex(ValueError, message):
                    self.packaged_import(*change)
                self.assertEqual(self.checks.commands[-1]["status"], "FAIL")

    def test_hanging_packaged_import_is_bounded(self):
        self.checks.timeout = 0.5
        with self.assertRaisesRegex(ValueError, "exceeded"):
            self.packaged_import("log.unlink()", "time.sleep(20)")
        self.assertTrue(self.checks.commands[0]["timed_out"])


if __name__ == "__main__":
    unittest.main()
