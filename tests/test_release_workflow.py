# SPDX-License-Identifier: GPL-2.0-only
"""Published checksum files must verify with `sha256sum -c` next to the download.

Release v0.13.85 shipped an AppImage checksum naming the absolute runner path.
These tests execute the workflow's own checksum commands with absolute paths
and require verification both before and after publishing.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
import warnings
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/release.yml"
CI_WORKFLOW = ROOT / ".github/workflows/ci.yml"


def step_script(text: str, name: str) -> str:
    """Return the dedented `run: |` block of the step with the given name."""
    match = re.search(rf"^      - name: {re.escape(name)}\n(.*?)(?=^      - name: |\Z)", text, re.M | re.S)
    if match is None:
        raise AssertionError(f"missing workflow step: {name}")
    run = re.search(r"^        run: \|\n((?:^          .*\n|^\s*\n)+)", match[1], re.M)
    if run is None:
        raise AssertionError(f"step without a run block: {name}")
    return "".join(line[10:] if line.strip() else "\n" for line in run[1].splitlines(keepends=True))


def checksum_line(script: str, target: str) -> str:
    lines = [line for line in script.splitlines() if line.rstrip().endswith(f'> "{target}"')]
    if len(lines) != 1:
        raise AssertionError(f"expected one checksum command writing {target}, found {lines}")
    return lines[0]


class ReleaseWorkflowChecksumTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.dist = self.root / "dist"
        self.dist.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def run_bash(self, command: str, cwd: Path, **env: str) -> None:
        subprocess.run(["bash", "-euo", "pipefail", "-c", command], cwd=cwd, check=True,
                       env={**os.environ, **env}, timeout=20)

    def verify_like_a_user(self, asset: Path) -> None:
        download = self.root / "download"
        download.mkdir(exist_ok=True)
        for path in (asset, asset.with_name(asset.name + ".sha256")):
            (download / path.name).write_bytes(path.read_bytes())
        result = subprocess.run(["sha256sum", "-c", "--", asset.name + ".sha256"], cwd=download,
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, f"{asset.name}: OK\n")

    def test_appimage_checksum_names_the_bare_file_for_an_absolute_path(self):
        command = checksum_line(step_script(self.text, "Build the AppImage"), "$APPIMAGE.sha256")
        appimage = self.dist / "QtScrobbler-9.9.9-x86_64.AppImage"
        appimage.write_bytes(b"appimage bytes")
        elsewhere = self.root / "workspace"
        elsewhere.mkdir()
        self.run_bash(command, elsewhere, APPIMAGE=str(appimage))
        expected = f"{hashlib.sha256(b'appimage bytes').hexdigest()}  {appimage.name}\n"
        self.assertEqual(Path(f"{appimage}.sha256").read_text(), expected)
        self.verify_like_a_user(appimage)

    def test_archive_checksum_names_the_bare_file(self):
        script = step_script(self.text, "Strip and package release binaries")
        command = checksum_line(script, "dist/$ARCHIVE.tar.gz.sha256")
        archive = self.dist / "qtscrobbler-9.9.9-linux-x86_64.tar.gz"
        archive.write_bytes(b"archive bytes")
        sha = hashlib.sha256(b"archive bytes").hexdigest()
        self.run_bash(command, self.root, ARCHIVE=archive.name.removesuffix(".tar.gz"), SHA=sha)
        self.assertEqual(Path(f"{archive}.sha256").read_text(), f"{sha}  {archive.name}\n")
        self.verify_like_a_user(archive)

    def test_windows_zip_checksum_names_the_bare_file(self):
        script = (WORKFLOW.parents[2] / "tools/build_windows_package.sh").read_text()
        line = next(line for line in script.splitlines() if '> "$name.zip.sha256"' in line)
        command = line[line.index('sha256sum "$name.zip"'):].rstrip(")")
        package = self.dist / "qtscrobbler-9.9.9-windows-x86_64.zip"
        package.write_bytes(b"zip bytes")
        self.assertTrue(line.startswith('(cd "$out" && '))
        self.run_bash(command, self.dist, name=package.name.removesuffix(".zip"))
        expected = f"{hashlib.sha256(b'zip bytes').hexdigest()}  {package.name}\n"
        self.assertEqual(Path(f"{package}.sha256").read_text(), expected)
        self.verify_like_a_user(package)

    def test_windows_artifact_extracts_only_the_expected_files(self):
        steps = self.text.split("      - name: Download the Windows package\n", 1)[1]
        download = steps.split("      - name:", 1)[0]
        self.assertIn("skip-decompress: true", download)
        self.assertIn("digest-mismatch: error", download)
        extract = step_script(self.text, "Extract the Windows release files")
        artifact_dir = self.root / "artifact"
        artifact_dir.mkdir()
        package = "qtscrobbler-9.9.9-windows-x86_64.zip"
        data = b"windows package"
        checksum = f"{hashlib.sha256(data).hexdigest()}  {package}\n".encode()
        expected = [(package, data), (package + ".sha256", checksum)]
        for entries in (expected[:1], expected + [("unrelated.txt", b"unexpected")], expected + expected[:1], expected):
            with self.subTest(entries=[name for name, _ in entries]):
                # The raw adapter uses the HTTP Content-Disposition filename, if present.
                with warnings.catch_warnings(), ZipFile(artifact_dir / "artifact", "w") as archive:
                    warnings.filterwarnings("ignore", message="Duplicate name:", category=UserWarning)
                    for name, payload in entries:
                        archive.writestr(name, payload)
                env = {"ARTIFACT_DIR": str(artifact_dir), "WINDOWS_ZIP": package}
                if entries != expected:
                    with self.assertRaises(subprocess.CalledProcessError):
                        self.run_bash(extract, self.root, **env)
                    self.assertEqual(list(self.dist.iterdir()), [])
                else:
                    self.run_bash(extract, self.root, **env)
                    self.assertEqual({path.name: path.read_bytes() for path in self.dist.iterdir()}, dict(expected))
                    self.verify_like_a_user(self.dist / package)

    def test_test_summaries_accept_both_ctest_formats(self):
        # v0.15.0's first release run stopped because CTest 4.5 drops ", 0 tests failed".
        log = self.root / "ctest.log"
        for step, source in (("Build, test, package and smoke-test the Windows ZIP", "windows-package.log"),
                             ("Write release notes", "build-reports/ctest.log")):
            script = step_script(self.text, step)
            pattern = re.search(r"grep -oE '([^']+)'", script)[1]
            self.assertIn(source, script[script.index(pattern):][:200])
            for line, expected in (("100% tests passed out of 5", "100% tests passed out of 5"),
                                   ("80% tests passed, 1 tests failed out of 5",
                                    "80% tests passed, 1 tests failed out of 5")):
                with self.subTest(step=step, line=line):
                    log.write_text(f"noise\n{line}\nmore noise\n")
                    result = subprocess.run(["grep", "-oE", pattern, str(log)], capture_output=True,
                                            text=True, timeout=20)
                    self.assertEqual(result.stdout.strip().splitlines()[-1], expected)

    def test_qualifying_ci_run_is_selected_by_conclusion_not_the_status_index(self):
        # GitHub's status= filter lagged and found no run for the CI-green v0.15.0 commit.
        script = step_script(self.text, "Verify tag, source version and passed CI")
        query = next(line for line in script.splitlines() if "actions/workflows/ci.yml/runs?" in line)
        self.assertIn("branch=main&head_sha=$SHA", query)
        self.assertNotIn("status=", query)
        jq = re.search(r"--jq '([^']+)'", script)[1]
        runs = {"workflow_runs": [{"id": 3, "conclusion": "failure"}, {"id": 2, "conclusion": "success"},
                                  {"id": 1, "conclusion": "success"}]}
        for data, expected in ((runs, "2"), ({"workflow_runs": [{"id": 3, "conclusion": "failure"}]}, "")):
            with self.subTest(expected=expected):
                result = subprocess.run(["jq", "-r", jq], input=json.dumps(data), capture_output=True,
                                        text=True, timeout=20, check=True)
                self.assertEqual(result.stdout.strip(), expected)

    def test_checksums_are_verified_before_and_after_publishing(self):
        steps = re.findall(r"^      - name: (.+)$", self.text, re.M)
        publish = steps.index("Create GitHub Release")
        before = step_script(self.text, "Check extracted release entry points")
        self.assertIn("(cd dist && sha256sum -c -- ./*.sha256)", before)
        self.assertLess(steps.index("Check extracted release entry points"), publish)
        after = step_script(self.text, "Verify the published release assets")
        self.assertGreater(steps.index("Verify the published release assets"), publish)
        self.assertIn('gh release download "$TAG"', after)
        self.assertIn("-eq 4", after)
        self.assertIn("qtbase-6.12.1-patched-source.tar.xz", after)
        self.assertIn("-windows-x86_64.zip", after)
        self.assertIn('sha256sum -c -- ./*.sha256', after)


def write_script(path: Path, content: str) -> None:
    path.write_text("#!/usr/bin/env bash\n" + content)
    path.chmod(0o700)


class AppImageSourceTest(unittest.TestCase):
    def test_release_uses_the_workflow_copy_with_the_tagged_source(self):
        text = WORKFLOW.read_text()
        self.assertIn("$(.release-workflow/tools/build_appimage.sh build dist ", step_script(text, "Build the AppImage"))
        step = text.split("      - name: Build the AppImage\n", 1)[1].split("      - name:", 1)[0]
        self.assertIn("          QTSCROBBLER_SOURCE_ROOT: ${{ github.workspace }}\n", step)
        self.assertLess(text.rindex("path: .release-workflow"), text.index("- name: Build the AppImage"))

    def test_source_root_defaults_to_the_script_checkout(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for tree in ("workflow", "tagged"):
                icons = root / tree / "src/qt/resources/icons/256x256"
                icons.mkdir(parents=True)
                (icons / "qtscrob.png").write_bytes(b"icon")
                (root / tree / "src/qt/qtscrob.desktop").write_bytes(
                    f"[Desktop Entry]\r\nName={tree}\r\nIcon=a.png\r\n".encode())
            script = root / "workflow/tools/build_appimage.sh"
            script.parent.mkdir()
            script.write_bytes((ROOT / "tools/build_appimage.sh").read_bytes())
            prefix = root / "qt"
            (prefix / "plugins").mkdir(parents=True)
            (prefix / "qt-patch-provenance.txt").write_text("fixture\n")
            digest = hashlib.sha256(b"fixture\n").hexdigest()
            (prefix / "qt-patched-runtime.sha256").write_text(f"{digest}  qt-patch-provenance.txt\n")
            (prefix / "qtbase_de.qm").write_bytes(b"catalog")
            licenses = root / "qtbase-everywhere-src-6.12.1/LICENSES"
            licenses.mkdir(parents=True)
            (licenses / "GPL-2.0-only.txt").write_text("license")
            subprocess.run(["tar", "-cJf", root / "source.tar.xz", "-C", root, licenses.parent.name],
                           check=True, timeout=20)
            (root / "build").mkdir()
            for name in ("qtscrob", "scrobbler"):
                write_script(root / "build" / name, "exit 0\n")
            write_script(root / "qmake", f'[[ "$2" == QT_INSTALL_PREFIX ]] && echo "{prefix}" || echo "{prefix}/plugins"\n')
            # Keep the prepared desktop file, then stop before a real deployment.
            write_script(root / "linuxdeploy",
                         'while [[ "$1" != --desktop-file ]]; do shift; done\ncat "$2" > "$CAPTURE"\nexit 7\n')
            environment = {**os.environ, "QMAKE": str(root / "qmake"), "LINUXDEPLOY": str(root / "linuxdeploy"),
                           "QTSCROBBLER_QT_SOURCE_ARCHIVE": str(root / "source.tar.xz"),
                           "QTSCROBBLER_QT_TRANSLATIONS": str(prefix), "CAPTURE": str(root / "captured")}
            environment.pop("QTSCROBBLER_SOURCE_ROOT", None)
            for expected, extra in (("workflow", {}), ("tagged", {"QTSCROBBLER_SOURCE_ROOT": str(root / "tagged")})):
                with self.subTest(expected=expected):
                    result = subprocess.run(["bash", script, root / "build", root / "dist", "9.9.9"], cwd=root,
                                            env={**environment, **extra}, capture_output=True, text=True, timeout=20)
                    self.assertEqual(result.returncode, 7, result.stderr)
                    self.assertEqual((root / "captured").read_text(),
                                     f"[Desktop Entry]\nName={expected}\nIcon=qtscrob\n")


class QualityBadgesTest(unittest.TestCase):
    GH = r'''printf '%s\n' "$*" >> "$FIXTURE/calls"
case "$*" in
    *actions/workflows/ci.yml/runs*)
        [[ "$QUERY_EXIT" == 0 ]] || exit "$QUERY_EXIT"
        jq -r "${@: -1}" "$FIXTURE/runs.json" ;;
    *--jq*) echo old-sha ;;
esac
'''

    def publish(self, runs, query_exit=0):
        """Run the real step with a fake gh; return the result and its write requests."""
        script = step_script(CI_WORKFLOW.read_text(), "Publish quality metrics for this commit")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "runs.json").write_text(json.dumps(runs))
            write_script(root / "gh", self.GH)
            environment = {**os.environ, "PATH": f"{root}:{os.environ['PATH']}", "FIXTURE": str(root),
                           "QUERY_EXIT": str(query_exit), "LINE_COVERAGE": "99.01%", "BRANCH_COVERAGE": "99.06%",
                           "MUTATION_SCORE": "80.57%", "GITHUB_REPOSITORY": "owner/repo",
                           "GITHUB_SERVER_URL": "https://github.com", "GITHUB_RUN_ID": "1", "GITHUB_RUN_ATTEMPT": "2",
                           "GITHUB_RUN_NUMBER": "50", "GITHUB_SHA": "0123456789abcdef"}
            result = subprocess.run(["bash", "-e", "-c", script], cwd=root, env=environment,
                                    capture_output=True, text=True, timeout=20)
            calls = (root / "calls").read_text().splitlines()
        self.assertIn("runs?branch=main&event=push", calls[0])
        self.assertNotIn("status=", calls[0])
        return result, [call for call in calls if "--method" in call]

    @staticmethod
    def entry(number, conclusion="success", event="push", branch="main"):
        return {"run_number": number, "conclusion": conclusion, "event": event, "head_branch": branch}

    def test_newer_successful_main_run_keeps_its_badges(self):
        result, writes = self.publish({"workflow_runs": [self.entry(52, "failure"), self.entry(51)]})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "Skipping badges: CI run #51 on main is newer than this run #50.\n")
        self.assertEqual(writes, [])

    def test_other_runs_do_not_block_publishing(self):
        others = [self.entry(56, "failure"), self.entry(55, None), self.entry(54, "cancelled"),
                  self.entry(53, event="workflow_dispatch"), self.entry(52, branch="topic"),
                  self.entry(50), self.entry(49)]
        for runs in (others, []):
            with self.subTest(runs=len(runs)):
                result, writes = self.publish({"workflow_runs": runs})
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(len(writes), 6, writes)

    def test_failed_or_malformed_query_publishes_nothing(self):
        for runs, query_exit in (({"workflow_runs": []}, 1), ({"message": "error"}, 0)):
            with self.subTest(query_exit=query_exit):
                result, writes = self.publish(runs, query_exit)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(writes, [])

    def test_job_permissions_are_minimal(self):
        job = CI_WORKFLOW.read_text().split("\n  quality-badges:\n", 1)[1]
        permissions = re.search(r"^    permissions:\n((?:      .+\n)+)", job, re.M)[1]
        self.assertEqual(permissions, "      actions: read\n      checks: write\n      contents: write\n")


class PatchedQtSourceTest(unittest.TestCase):
    ORIGINAL, FIXED = "first\nvulnerable\nlast\n", "first\nfixed\nlast\n"
    PATCH = "".join(f"diff --git a/{name} b/{name}\n--- a/{name}\n+++ b/{name}\n"
                    "@@ -1,3 +1,3 @@\n first\n-vulnerable\n+fixed\n last\n"
                    for name in ("src/network/http2.cpp", "tests/auto/http2.cpp"))
    CEILING = "    export GIT_CEILING_DIRECTORIES\n"

    def apply(self, script, patch=PATCH, ceiling=True, broken_git=False):
        """Run a script's own patch function on a source tree inside another Git work tree."""
        text = (ROOT / "tools" / script).read_text()
        function = re.search(r"^apply_production_patch\(\) \{\n.*?^\}\n", text, re.M | re.S)[0]
        self.assertRegex(text, r'\n        apply_production_patch "[^"]+"\n    done\n')
        self.assertNotRegex(text.replace(function, ""), r"(?m)^\s*git apply")
        self.assertEqual(function.count(self.CEILING), 1)
        if not ceiling:
            function = function.replace(self.CEILING, "")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            environment = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
            subprocess.run(["git", "init", "-q", root], check=True, env=environment, timeout=20)
            tools = root / "bin"
            tools.mkdir()
            write_script(tools / "cygpath", 'printf "%s\\n" "$2"\n')
            if broken_git:  # Reports success for applying and for the reverse check, but changes nothing.
                git = shutil.which("git")
                write_script(tools / "git", f'case "$*" in *--verbose*|*--reverse*) exit 0 ;; esac\nexec "{git}" "$@"\n')
            environment["PATH"] = f"{tools}:{environment['PATH']}"
            source = root / "work/qtbase"
            files = [source / "src/network/http2.cpp", source / "tests/auto/http2.cpp"]
            for path in files:
                path.parent.mkdir(parents=True)
                path.write_text(self.ORIGINAL)
            (root / "work/fix.diff").write_text(patch)
            result = subprocess.run(["bash", "-euo", "pipefail", "-c", function + "apply_production_patch ../fix.diff"],
                                    cwd=source, env=environment, capture_output=True, text=True, timeout=20)
            return result, [path.read_text() for path in files]

    def test_patches_apply_or_fail_inside_another_work_tree(self):
        tests_only = self.PATCH[self.PATCH.index("diff --git a/tests"):]
        for script in ("install_patched_qt_linux.sh", "install_patched_qt_windows.sh"):
            with self.subTest(script=script):
                result, contents = self.apply(script)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(contents, [self.FIXED, self.ORIGINAL])
                self.assertIn("1\t1\tsrc/network/http2.cpp\n", result.stdout)
            for options, message in (({"ceiling": False}, "Patch selects no production source"),
                                     ({"patch": tests_only}, "Patch selects no production source"),
                                     ({"broken_git": True}, "Patch did not change the source")):
                with self.subTest(script=script, options=list(options)):
                    result, contents = self.apply(script, **options)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(message, result.stderr)
                    self.assertEqual(contents, [self.ORIGINAL, self.ORIGINAL])


if __name__ == "__main__":
    unittest.main()
