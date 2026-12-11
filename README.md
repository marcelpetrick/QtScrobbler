# QtScrobbler

Import your portable player's listening history, review the tracks, and scrobble them from a Qt desktop app or the command line.

[![CI](https://github.com/marcelpetrick/QtScrobbler/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/marcelpetrick/QtScrobbler/actions/workflows/ci.yml)
[![Release pipeline](https://github.com/marcelpetrick/QtScrobbler/actions/workflows/release.yml/badge.svg)](https://github.com/marcelpetrick/QtScrobbler/actions/workflows/release.yml)
[![Latest release](https://img.shields.io/github/v/release/marcelpetrick/QtScrobbler?sort=semver)](https://github.com/marcelpetrick/QtScrobbler/releases)
[![License: GPL v2](https://img.shields.io/github/license/marcelpetrick/QtScrobbler)](LICENSE)
[![Qt 6.12.1](https://img.shields.io/badge/Qt-6.12.1-41cd52.svg)](documents/DEPENDENCIES.md)
[![CMake 4.5.1](https://img.shields.io/badge/CMake-4.5.1-064f8c.svg)](documents/DEPENDENCIES.md)
[![C++23](https://img.shields.io/badge/C%2B%2B-23-00599c.svg)](CMakeLists.txt)
[![Platforms: Linux | Windows](https://img.shields.io/badge/platforms-Linux_%7C_Windows-fcc624.svg)](documents/GITHUB_ACTIONS.md)
[![Line coverage](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fapi.github.com%2Frepos%2Fmarcelpetrick%2FQtScrobbler%2Fcommits%2Fmain%2Fcheck-runs%3Fcheck_name%3DQtScrobbler%2520line%2520coverage%26status%3Dcompleted%26per_page%3D1&query=%24.check_runs%5B0%5D.output.title&label=line%20coverage&color=brightgreen)](https://github.com/marcelpetrick/QtScrobbler/actions/workflows/ci.yml?query=branch%3Amain)
[![Branch coverage](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fapi.github.com%2Frepos%2Fmarcelpetrick%2FQtScrobbler%2Fcommits%2Fmain%2Fcheck-runs%3Fcheck_name%3DQtScrobbler%2520branch%2520coverage%26status%3Dcompleted%26per_page%3D1&query=%24.check_runs%5B0%5D.output.title&label=branch%20coverage&color=brightgreen)](https://github.com/marcelpetrick/QtScrobbler/actions/workflows/ci.yml?query=branch%3Amain)
[![Mutation score](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fapi.github.com%2Frepos%2Fmarcelpetrick%2FQtScrobbler%2Fcommits%2Fmain%2Fcheck-runs%3Fcheck_name%3DQtScrobbler%2520mutation%2520score%26status%3Dcompleted%26per_page%3D1&query=%24.check_runs%5B0%5D.output.title&label=mutation%20score&color=brightgreen)](https://github.com/marcelpetrick/QtScrobbler/actions/workflows/ci.yml?query=branch%3Amain)
[![Tests: Qt Test](https://img.shields.io/badge/tests-Qt_Test-41cd52.svg)](tests/CMakeLists.txt)
[![Code style: clang-format](https://img.shields.io/badge/code%20style-clang--format-4c566a.svg)](.clang-format)

![QtScrobbler displaying three imported example tracks on Qt 6.12](documents/images/qtscrobbler.png)

## Your listening history, ready to review

- Import Audioscrobbler logs, iPod databases, and supported MTP players.
- Review and edit track details, remove entries, and recalculate timestamps before submitting.
- Configure Last.fm, Libre.fm, or a Custom service in desktop settings. The built-in
  Libre.fm handshake uses HTTPS. The CLI uses the same service configuration.
- Use the English, German, or Polish interface.

Linux is the fully qualified platform. Each CI run also builds a Windows x86-64 package
with Qt 6.12.1 (MinGW) and gates it on all eleven Qt Test suites and a smoke test of
the extracted ZIP; MTP support is Linux-only. macOS sources are retained but not built.

The screenshot comes from the running application after importing the
[fictional example log](examples/README.md). Recreate it with
`tools/capture_screenshot.sh /path/to/build`; the capture uses temporary settings and a log copy.

The quality badges show the measured results for the current `main` commit
after its Linux and Windows jobs pass. Each CI run retains the underlying
coverage and mutation reports. [Main CI](https://github.com/marcelpetrick/QtScrobbler/actions/workflows/ci.yml?query=branch%3Amain) · [Historical results](documents/QUALITY.md#measured-results)

[Build and dependencies](documents/DEPENDENCIES.md) ·
[Testing and quality](documents/QUALITY.md) ·
[Acceptance and E2E](documents/ACCEPTANCE.md) ·
[Architecture](documents/ARCHITECTURE.md) ·
[All documentation](documents/README.md) ·
[Report an issue](https://github.com/marcelpetrick/QtScrobbler/issues)

## Download

Published x86-64 builds come with notes listing the changes and checks that
passed. [GitHub releases](https://github.com/marcelpetrick/QtScrobbler/releases)

- `QtScrobbler-<version>-x86_64.AppImage`: self-contained, bundles Qt 6.12.
  Run `chmod +x QtScrobbler-*.AppImage && ./QtScrobbler-*.AppImage`.
- `qtscrobbler-<version>-linux-x86_64.tar.gz`: the stripped `qtscrob` (GUI) and
  `scrobbler` (CLI); needs Qt >= 6.12 and libmtp installed.
- `qtscrobbler-<version>-windows-x86_64.zip` (Windows 10/11): unpack and run
  `qtscrob.exe` (GUI) or `scrobbler.exe` (CLI); bundles Qt 6.12 and the MinGW runtime.

Verify a download alongside its `.sha256` file. On Linux, run
`sha256sum -c <file>.sha256`. On Windows, compare the result of
`Get-FileHash -Algorithm SHA256 <file>` in PowerShell with the hash in the checksum file.

## Requirements

- Qt >= 6.12 (qualified build: Qt 6.12.1)
- CMake >= 3.28
- A C++23 compiler (qualified native toolchain: Clang 20.1.8)
- Exactly zlib 1.4. The default Linux build also requires `pkg-config` and libmtp.

Use private Qt SDK and zlib prefixes; distribution packages may be below these
versions. See the tested setup in the [dependency inventory](documents/DEPENDENCIES.md).

---

## How to build

### Run the local pipeline on Linux

Install the locked Python tools and native analyzers from the
[dependency inventory](documents/DEPENDENCIES.md) and put them on PATH first.

```sh
python3 tools/install_cmake.py --prefix /path/to/cmake
python3 tools/install_aux_tools.py --prefix /path/to/aux-tools
export PATH=/path/to/cmake/bin:/path/to/aux-tools/bin:$PATH
python3 tools/install_mutation_toolchain.py --prefix /path/to/native-tools
python3 tools/install_mull_callfix.py --toolchain-prefix /path/to/native-tools --prefix /path/to/mull-callfix
. /path/to/mull-callfix/env.sh
python3 tools/install_zlib.py --prefix /path/to/zlib
export ZLIB_ROOT=/path/to/zlib
export QTSCROBBLER_QT_PREFIX=/path/to/Qt/6.12.1/gcc_64
mkdir -p "$HOME/.cache"
run_dir=$(mktemp -d "$HOME/.cache/qtscrobbler-gate.XXXXXX")
mkdir "$run_dir/tmp"
export TMPDIR="$run_dir/tmp" QTSCROBBLER_BUILD_DIR="$run_dir/build"
QTSCROBBLER_JOBS=4 ./localPipeline.sh --noRun --noOpen --report-dir "$run_dir/reports"
```

Use a new disk-backed directory for each complete run.
The default pipeline runs builds, translations, offline Qt Test/CTest, formatting,
static analysis, fatal Doxygen/docs checks, isolated ASan/UBSan, LLVM coverage,
native Mull mutation and extracted-package CLI/GUI checks. Missing tools, failed
checks and scores below the configured quality thresholds fail the complete gate.
The qualification requirements are 99% line coverage and 99% branch coverage.
The native mutation policy sets a 65% floor; `MUTATION_MINIMUM` in
`localPipeline.sh` enforces the 80% mutation goal as its ratchet.
Retained reports include actual statuses and tool versions.

`--quick` explicitly runs only the build/test diagnostic subset. `--baseline` runs
all stages while recording incomplete coverage/mutation as measurements; it does
not qualify a release. Current measured progress and open requirements are in
[plan.md](documents/plan.md). See [quality commands](documents/QUALITY.md),
[architecture](documents/ARCHITECTURE.md) and [API contracts](documents/API.md).

A [fictional example log](examples/README.md) is provided for safe imports from a temporary copy.

### Linux build (out-of-tree, all targets)

```sh
cmake -B build -S . -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_PREFIX_PATH=/path/to/Qt/6.12.1/gcc_64 -DZLIB_ROOT=/path/to/zlib
cmake --build build --parallel 4
python3 tools/run_offline.py -- ctest --test-dir build --output-on-failure --no-tests=error
```

Binaries are written to `build/` (GUI: `build/qtscrob`, CLI: `build/scrobbler`).

---

## Acceptance and end-to-end tests

The suite includes a real CLI import/upload process against a loopback service,
GUI import/edit/settings/submit/cancel acceptance workflows, and the actual GUI
process starting and closing on a private Xvfb display. Run these Linux checks
with disposable data in the offline test environment.

```sh
python3 tools/run_offline.py -- ctest --test-dir build --label-regex acceptance --output-on-failure --no-tests=error
python3 tools/run_offline.py -- ctest --test-dir build --label-regex e2e --output-on-failure --no-tests=error
```

See the [scenario and evidence map](documents/ACCEPTANCE.md) for the exact checks,
packaged-app smoke commands, and the distinction between widget integration,
process end-to-end tests, and unperformed physical-device/live-service checks.

## How to run

### GUI

```sh
./build/qtscrob
# Optional flags:
#   -c PATH   path to configuration file
#   -v LEVEL  verbosity (0=error … 3=trace)
```

### CLI

```sh
./build/scrobbler --help
# Select a player directory and configure a service before submitting tracks.
# Use the fictional example only from a disposable copy; see examples/README.md.
```

---

## Project and contributors

QtScrobbler is an independent fork of the original SourceForge project by Tomasz
Mon, Robert Keevil, and other contributors. Marcel Petrick maintains the Linux
port, which moved first to Qt 5 and then to Qt 6.12. It remains licensed under
[GPLv2](LICENSE). See [contributors](documents/AUTHORS),
[changes](documents/CHANGELOG), and the [Qt port history](documents/port_to_qt6.md).

Ideas and bug reports are welcome through [GitHub issues](https://github.com/marcelpetrick/QtScrobbler/issues).
