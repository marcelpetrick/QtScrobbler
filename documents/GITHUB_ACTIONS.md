# GitHub Actions — QtScrobbler

The Linux CI job uses the same [complete pipeline command](QUALITY.md#complete-pipeline-and-diagnostic-modes)
as local development.

`--noRun` suppresses the optional interactive GUI launch. Automated GUI behavior is
still exercised by CTest. `--noOpen` leaves reports closed. `--report-dir` retains
stage logs and `junit.xml`. Mandatory stage failures cause a nonzero pipeline exit.
The pipeline's current and planned gates are recorded in [plan.md](plan.md); the
workflow adds no alternative definition of a passing test suite or coverage score.

## CI

[ci.yml](../.github/workflows/ci.yml) runs on every branch push except version tags,
on pull requests to `main` or `master`, and on manual dispatch.
The Ubuntu 24.04 runner installs the required system libraries, checksum-verified
CMake/CTest 4.5.2, and the Qt 6.12.1 Linux SDK with qtbase, qtdeclarative, qttools, qttranslations
and ICU archives. The Linux jobs in CI and Release install the exact bootstrap
and quality locks into an isolated Python 3.15.3 environment before invoking aqt.
The shared Qt installer checks all five SDK archives against committed SHA-256 hashes.
`tools/install_patched_qt_linux.sh` then rebuilds QtBase 6.12.1 from verified source
with the vendor security fixes. The pipeline uses this patched prefix.
GitHub Actions are referenced by immutable commit SHAs.

A parallel `windows` job on Windows Server 2025 installs CMake 4.5.2, the
checksum-pinned Qt 6.12.1 MinGW kit with MinGW 15.1.0
(`tools/install_qt_sdk_windows.py`), the patched QtBase built with that kit
(`tools/install_patched_qt_windows.sh`, SQLite driver only) and zlib 1.4, then runs
`tools/build_windows_package.sh`. It gates on building both programs, all eleven
Qt Test suites, `windeployqt` packaging and a smoke test of the extracted ZIP with no Qt or
MinGW on `PATH`. The Python contracts check the Linux pipeline tooling and run in the Linux job.

Six suites were first measured without gating (run 45412165069, 2026-11-24) and
then ported. Their failures were test-side assumptions, not product defects:

| Suite | Before porting (passed / failed) | Cause | Port |
| --- | --- | --- | --- |
| `conf` | 15 / 6 | Settings fixtures used the native format; Windows Conf uses INI, legacy settings use the registry | Fixtures use Conf's format; the legacy registry keys are cleared per test |
| `dbcache` | 23 / 1 | Child-process output ends in `\r\n` (text-mode stdout) | Normalize line endings |
| `scrobble` | 48 / 17 | Settings and cache written to `%APPDATA%` leaked between tests | INI locations redirected into the test home |
| `gui` | 30 / 16 | `\r\n` output and the offscreen font warning | Normalize; `QT_QPA_FONTDIR` set to the system fonts |
| `cli` | 9 / 52 | Expected output compared byte-for-byte with `\n` line endings | Normalize line endings |
| `translations` | 5 / 1 | The offscreen platform warns that Qt ships no font directory | `QT_QPA_FONTDIR` set to the system fonts |

`tests/test_environment.h` holds these isolations. Windows does not redirect the
registry, so the `conf` suite skips itself unless `QTSCROBBLER_TEST_WINDOWS_REGISTRY=1`
allows it to clear the legacy `qtscrob` keys; the disposable CI runner sets it. After
porting, validation run 45835640630 passed all six (conf 21, dbcache 24, scrobble 65,
cli 61, gui 46, translations 6). The Linux job remains the complete quality gate
(coverage, sanitizers, mutation).

The installer step's explicit `qt-root-dir` output selects the SDK for the local
pipeline. This prevents a system `qmake6` from selecting an older Qt installation.
CMake and CTest are taken from the same installed prefix.

Ubuntu 24.04 runners restrict unprivileged user namespaces through AppArmor, which
makes `tools/run_offline.py` fail closed (`write failed /proc/self/uid_map`). Both
workflows set `kernel.apparmor_restrict_unprivileged_userns=0` and probe the exact
namespace set before the pipeline. CI provisions Clazy 1.17.1 against the
same pinned LLVM 20.1.8 as the C++23 build. See [quality](QUALITY.md).

The quality step uses `pipefail` while teeing output, so saving its log cannot hide
a failure. The always-run report includes actual pipeline output, including failures,
or states that provisioning prevented the pipeline from running. It does not print
hardcoded successful stage results.

Artifacts are available in the workflow run's **Artifacts** section:

- `quality-reports` contains pipeline logs, JUnit XML, the build report, and
  dependency reports with Qt archive checks, runtime links, runner packages,
  and selected tool versions. Retained for 30 days.
- `binaries-linux-x86_64`: GUI `qtscrob` and CLI `scrobbler`, uploaded only on success;
  retained 7 days.
- `windows-x86_64`: Windows ZIP and its checksum, uploaded only on success and
  retained for 7 days.

The Linux job is bounded to 360 minutes and the Windows job to 180. System/compiler packages are
resolved by Ubuntu apt. They are recorded for each run but not version-locked; see the
[known limitation](DEPENDENCIES.md#known-limitation).

## Quality badges

The `quality-badges` job runs only for pushes to `main`, after the Linux and Windows
jobs pass. The Linux job reads the line, branch and mutation values from the raw gate
reports with [`tools/quality_badge_metrics.py`](../tools/quality_badge_metrics.py),
which refuses reports whose coverage or mutation gate did not pass. The badge job then:

1. Checks that each value is a percentage with two decimals.
2. Stops without publishing if a successful `main` push run with a higher run number
   exists, so rerunning an old run cannot replace newer values.
3. Publishes three check runs on the commit, with a link to the CI run.
4. Writes `line-coverage.json`, `branch-coverage.json` and `mutation-score.json` to the
   `badges` branch. The README badges read these files, so they keep the last passing
   result while a newer run is in progress.

The `badges` branch contains no workflows and does not start CI. Do not edit its files
by hand.

## Repository security

Dependabot alerts and automatic security-update pull requests are enabled in the
repository settings. [Dependabot configuration](../.github/dependabot.yml)
requests weekly version checks for the Python pins and GitHub Actions. Each
ecosystem groups minor and patch version updates to share a CI run. Major
version and security updates get separate pull requests. The two-open-PR limit
per ecosystem applies to version updates.

GitHub generates Action vulnerability alerts for version tags. This project
keeps full commit SHA pins for reproducible and secure Action execution, so
review upstream Action advisories and releases alongside Dependabot updates.
Review native SDKs, distribution packages and checksum-pinned tools through
the [dependency inventory](DEPENDENCIES.md).

[Dependency Review](../.github/workflows/dependency-review.yml) checks dependency
changes in pull requests targeting main. GitHub-managed CodeQL scans C/C++,
Python and Actions separately from the native pipeline. Secret scanning and
push protection are enabled in the repository settings.

## Pinned CMake installer

[`tools/install_cmake.py`](../tools/install_cmake.py) installs the reviewed CMake
4.5.2 archive for Linux or Windows x86-64 into a new directory without changing
OS packages. On Linux:

```sh
python3 tools/install_cmake.py --prefix /path/to/isolated/cmake
export PATH="/path/to/isolated/cmake/bin:$PATH"
cmake --version
ctest --version
```

It requires Python 3.12+, downloads the official archive, checks the committed SHA-256,
extracts with Python's safe data filter, and verifies both tool versions before installation.
Repeated calls reuse only a recognized installation bearing the same archive digest;
unrelated existing directories are rejected. A checksum mismatch installs nothing.
Update the release URL and reviewed digest together during dependency review.

## Releases

[release.yml](../.github/workflows/release.yml) publishes only commits that CI already
qualified. Push a version tag in the form `vMAJOR.MINOR.PATCH`, or run the workflow
manually with an existing valid tag. Ordinary pushes to `main` never publish a release.

The release workflow builds and packages the tagged source:

1. Check out the tag. The Windows job builds and tests the source, deploys Qt and
   MinGW runtime files, and smoke-tests the extracted ZIP. It uploads the ZIP and
   checksum for the Linux publishing job.
2. The Linux job requires the tag to match `CLIENT_VERSION` in `src/lib/common.h`
   and a **successful CI run on that exact commit on main**. CI runs static analysis,
   sanitizers, the 99% line and 99% branch coverage gates, and the native mutation
   ratchet. The release workflow reuses that evidence.
3. Build and run the Linux test suite with `./localPipeline.sh --quick` (GCC, pinned
   Qt, CMake and zlib, and network-isolated CTest).
4. Strip both Linux executables and package them with README, the GPLv2
   `LICENSE`/`COPYING`, documents and the fictional example log as a `.tar.gz`.
5. Build `QtScrobbler-<version>-x86_64.AppImage` with `tools/build_appimage.sh`, using
   the SHA-256-pinned linuxdeploy and linuxdeploy-plugin-qt. It bundles rebuilt
   Qt 6.12.1, the XCB and Wayland desktop plugins, the XDG shell and the OpenSSL
   backend. The script compares the Qt GUI and Network libraries in the extracted
   AppImage to the patched build. The CLI is included as `usr/bin/scrobbler`.
   Each file gets a `.sha256`
   that names the bare file, so `sha256sum -c` works next to the download.
6. Verify every `.sha256` with `sha256sum -c` inside `dist/`. Extract the archive
   and run both `--help` entry points. Run the AppImage's `--help` under Xvfb
   with its bundled xcb plugin and no Qt on the library path.
7. Write the release notes with `tools/release_notes.py`: the CHANGELOG entry, the
   checks that passed in the qualifying CI run (read from its `quality-reports`
   artifact; any non-PASS mandatory stage stops the release), the release build's
   Linux and Windows test results and checksums for all release files. Publish
   the AppImage, Linux tarball, Windows ZIP, corresponding QtBase source archive
   and their checksum files. Download the published assets and verify all four checksums with
   `sha256sum -c`. The `release-logs` artifact includes the build and dependency
   reports.
   `tests/test_release_workflow.py` runs the workflow's own checksum commands
   with absolute paths and requires both verifications (v0.13.85 first shipped
   an AppImage checksum naming the runner path; its asset was replaced).

Run the complete local gate on the exact release commit, push it to `main`,
and verify that CI passed on the same commit. With the owner's release
authorization, run `git tag -a vX.Y.Z <commit> && git push origin vX.Y.Z`.

The Linux tarball contains dynamically linked executables. **Qt >= 6.12**, its runtime plugins
(including SQLite and a suitable platform plugin), and libmtp must be installed on
the target machine. An older distro package such as Ubuntu 24.04's default Qt is
insufficient; use the reviewed SDK or another compatible runtime. Shared libraries
and Qt plugins are not bundled in the tarball. See [README.md](../README.md) and
[the dependency inventory](DEPENDENCIES.md).

Windows qualification covers the x86-64 MinGW package and its tests and smoke
checks. Linux runs the complete native quality gate. The workflows do not build
macOS or publish container images.
