#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build and measure complete native LLVM source line and branch coverage.

Usage: source the installed native LLVM toolchain's env.sh, set
QTSCROBBLER_QT_PREFIX to the Qt 6.12 SDK, then run:
  python3 tools/run_coverage.py --build-dir BUILD --report-dir NEW_REPORT_DIR

The default gate requires 99 percent line and 99 percent branch coverage from integer counts. Use
--baseline to record incomplete coverage explicitly without claiming that gate passed.
LLVM branch regions measure explicit source conditions; implicit C++ exception edges
are not branch regions. No production-file or logging exclusions are applied. Generated
Qt code, tests and SDK/system headers are outside the first-party source denominator.
Windows-only parse-mtp-win32.cpp and vendored xgetopt are listed as unmeasured separately.
"""

from __future__ import annotations

import argparse
from collections import Counter
from decimal import Decimal
import json
import hashlib
import re
import os
from pathlib import Path
import shutil
import subprocess
import sys
from source_fingerprint import source_hashes


ROOT = Path(__file__).resolve().parents[1]
MISMATCH_WARNING = re.compile(r"warning: ([0-9]+) functions have mismatched data")
MISMATCH_DETAIL = re.compile(r"hash-mismatch: No profile record found for '(.*?)' with hash = 0x([0-9a-fA-F]+)")


def run(command: list[str], environment: dict[str, str], log: Path, *, json_output: bool = False) -> str:
    """Retain combined output and fail if any configure/build/test/report stage fails."""
    print("Running:", " ".join(command), flush=True)
    result = subprocess.run(command, cwd=ROOT, env=environment, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    log.write_text(result.stdout if json_output else result.stdout + result.stderr)
    if json_output and result.stderr:
        log.with_suffix(".stderr.log").write_text(result.stderr)
    if result.returncode:
        raise RuntimeError(f"command failed ({result.returncode}); inspect {log}")
    if json_output:
        # LLVM 20 prints mapping diagnostics on stdout before its JSON payload.
        # Preserve every byte and accept only the documented warning prefix.
        start = result.stdout.find("{")
        prefix = result.stdout[:start] if start >= 0 else result.stdout
        if any(not MISMATCH_WARNING.fullmatch(line) for line in prefix.splitlines()):
            raise ValueError(f"unexpected non-JSON tool output; inspect {log}")
        payload = result.stdout[start:] if start >= 0 else ""
        json.loads(payload)
        log.with_suffix(".stdout.log").write_text(result.stdout)
        log.write_text(payload)
        return payload
    return result.stdout


def mismatch_count(diagnostics: dict[str, str]) -> int:
    lines = [line for text in diagnostics.values() for line in text.splitlines()]
    if not lines:
        return 0
    match = MISMATCH_WARNING.fullmatch(lines[0])
    if len(lines) != 1 or not match or int(match[1]) == 0:
        raise ValueError("unexpected LLVM coverage diagnostics")
    return int(match[1])


def mapping_denominators(export: dict) -> dict:
    denominators = {}
    for file in export["files"]:
        filename = Path(file["filename"]).resolve()
        counts = tuple(file["summary"][metric]["count"] for metric in ("lines", "branches"))
        if filename.is_relative_to(ROOT / "src") and any(counts):
            denominators[filename] = counts
    return denominators


def is_qt_translation_symbol(name: str) -> bool:
    prefix = "_ZN"
    suffix = "2trEPKcS1_i"
    if not name.startswith(prefix) or not name.endswith(suffix):
        return False
    scope = name[len(prefix):-len(suffix)]
    if not scope:
        return False

    # Itanium C++ symbols encode each class or namespace as length + identifier.
    max_length_digits = len(str(len(scope)))
    position = 0
    while position < len(scope):
        length_start = position
        while position < len(scope) and "0" <= scope[position] <= "9":
            position += 1
        length = scope[length_start:position]
        if not length or length.startswith("0") or len(length) > max_length_digits:
            return False
        end = position + int(length)
        identifier = scope[position:end]
        if end > len(scope) or not identifier.isascii() or not identifier.isidentifier():
            return False
        position = end
    return True


def is_qt_translation_placeholder(function: dict) -> bool:
    if (not is_qt_translation_symbol(function["name"])
            or len(function["regions"]) != 1 or len(function["filenames"]) != 1 or function["branches"]):
        return False
    filename = Path(function["filenames"][0]).resolve()
    line, column, end_line, end_column, count, file_id, expanded_file_id, kind = function["regions"][0]
    if (not filename.is_relative_to(ROOT / "src") or filename.suffix != ".h"
            or (line, column) != (end_line, end_column) or any((count, file_id, expanded_file_id, kind))):
        return False
    contents = filename.read_text().splitlines()
    return 0 < line <= len(contents) and contents[line - 1].strip() == "Q_OBJECT"


def function_geometry(function: dict) -> tuple:
    # LLVM kind 2 is skipped preprocessor text. The structural export can omit
    # it while preserving every executable region and branch of the definition.
    regions = [region[:4] + region[5:] for region in function["regions"] if region[7] != 2]
    branches = [branch[:4] + branch[6:] for branch in function["branches"]]
    return function["filenames"], regions, branches


def classify_mismatches(count: int, dump: str, measured: dict, structural: dict) -> dict:
    details = [line for line in dump.splitlines() if line.startswith("hash-mismatch:")]
    warnings = [line for line in dump.splitlines() if line.startswith("warning:")]
    if warnings != [f"warning: {count} functions have mismatched data"] or len(details) != count:
        raise ValueError("LLVM coverage mismatch count disagrees with detailed diagnostics")
    symbols = Counter()
    for line in details:
        match = MISMATCH_DETAIL.fullmatch(line)
        if not match or int(match[2], 16) != 0:
            raise ValueError(f"unverified LLVM coverage mismatch: {line}")
        symbols[match[1]] += 1
    if mapping_denominators(measured) != mapping_denominators(structural):
        raise ValueError("LLVM coverage mismatches changed the per-file line or branch denominator")

    measured_functions = {function["name"]: function for function in measured["functions"]}
    structural_functions = {function["name"]: function for function in structural["functions"]}
    classifications = {}
    for symbol, instances in sorted(symbols.items()):
        reference = structural_functions.get(symbol)
        loaded = measured_functions.get(symbol)
        if reference and loaded and loaded["count"] > 0 and function_geometry(loaded) == function_geometry(reference):
            reason = "executable definition preserved in both exports"
        elif reference and is_qt_translation_placeholder(reference):
            reason = "zero-length Qt Q_OBJECT translation mapping in the structural export"
        else:
            raise ValueError(f"unverified zero-hash LLVM coverage mapping: {symbol}")
        classifications[symbol] = {"instances": instances, "reason": reason}
    return classifications


def audit_mismatches(count: int, reports: Path, cov: str, profdata: str, objects: list[str],
                     sources: list[str], env: dict[str, str], measured: dict) -> dict:
    dump = reports / "coverage-mismatches.log"
    run([cov, "show", *objects, f"-instr-profile={reports / 'coverage.profdata'}",
         "-dump", "--color=false", *sources], env, dump)
    # An unrelated record gives every real function zero counts without causing hash
    # collisions. This export audits mappings only and is never used for scoring.
    input_profile = reports / "coverage-structure.proftext"
    input_profile.write_text("qtscrobbler_coverage_structure_sentinel\n# Func Hash:\n1\n"
                             "# Num Counters:\n1\n# Counter Values:\n1\n")
    profile = reports / "coverage-structure.profdata"
    run([profdata, "merge", str(input_profile), "-o", str(profile)], env, reports / "coverage-structure-merge.log")
    export = reports / "coverage-structure.json"
    data = run([cov, "export", *objects, f"-instr-profile={profile}", *sources], env, export, json_output=True)
    raw_stdout = export.with_suffix(".stdout.log").read_text()
    if export.with_suffix(".stderr.log").exists() or raw_stdout[:raw_stdout.index("{")]:
        raise ValueError("unexpected diagnostic in structural coverage export")
    return classify_mismatches(count, dump.read_text(), measured, json.loads(data)["data"][0])


def passes(covered: int, total: int, minimum: Decimal) -> bool:
    """Compare raw counts, never display-rounded percentages; zero denominators fail."""
    numerator, denominator = minimum.as_integer_ratio()
    return total > 0 and covered * 100 * denominator >= numerator * total


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, required=True)
    parser.add_argument("--minimum", type=Decimal, help="override both defaults for a diagnostic run")
    parser.add_argument("--line-minimum", type=Decimal, help="minimum line coverage (default: 99)")
    parser.add_argument("--branch-minimum", type=Decimal, help="minimum branch coverage (default: 99)")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    if args.minimum is not None and (args.line_minimum is not None or args.branch_minimum is not None):
        parser.error("--minimum cannot be combined with metric-specific thresholds")
    if args.minimum is not None:
        args.line_minimum = args.branch_minimum = args.minimum
    if args.line_minimum is None:
        args.line_minimum = Decimal("99")
    if args.branch_minimum is None:
        args.branch_minimum = Decimal("99")
    return args


def main() -> int:
    args = parse_args()
    targets = {"lines": args.line_minimum, "branches": args.branch_minimum}
    try:
        if any(not minimum.is_finite() or not 0 <= minimum <= 100 for minimum in targets.values()):
            raise ValueError("coverage minimums must be 0..100")
        if args.jobs < 1:
            raise ValueError("jobs must be positive")
        initial_sources = source_hashes(ROOT)
        build, reports = args.build_dir.resolve(), args.report_dir.resolve()
        if reports.exists() and any(reports.iterdir()):
            raise ValueError("report directory must be new or empty to prevent stale profiles")
        if build == ROOT or ROOT.is_relative_to(build):
            raise ValueError("build directory cannot contain the source tree")
        reports.mkdir(parents=True, exist_ok=True)
        profiles = reports / "raw"
        profiles.mkdir()
        env = os.environ.copy()
        env.update(QT_QPA_PLATFORM="offscreen", TZ="UTC", LLVM_PROFILE_FILE=str(profiles / "%m-%p.profraw"))
        tools = {name: shutil.which(name) for name in ("cmake", "ctest", "llvm-cov-20", "llvm-profdata-20")}
        if not all(tools.values()):
            raise ValueError("qualified CMake/CTest and native llvm-cov-20/llvm-profdata-20 required")
        if not env.get("QTSCROBBLER_QT_PREFIX"):
            raise ValueError("set QTSCROBBLER_QT_PREFIX explicitly")
        run([tools["cmake"], "-S", str(ROOT), "-B", str(build), "-DCMAKE_BUILD_TYPE=Debug",
             f"-DCMAKE_PREFIX_PATH={env['QTSCROBBLER_QT_PREFIX']}", "-DBUILD_TESTING=ON",
             "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON", "-DQTSCROBBLER_COVERAGE=ON", "-DQTSCROBBLER_MTP=ON",
             "-DQTSCROBBLER_MULL_PLUGIN:FILEPATH=", "-DQTSCROBBLER_SANITIZERS=OFF"],
            env, reports / "configure.log")
        run([tools["cmake"], "--build", str(build), "--parallel", str(args.jobs)], env, reports / "build.log")
        run([sys.executable, str(ROOT / "tools/run_offline.py"), "--",
             tools["ctest"], "--test-dir", str(build), "--output-on-failure", "--no-tests=error",
             "--output-junit", str(reports / "junit.xml"), "-j", str(args.jobs)], env, reports / "tests.log")
        raw = sorted(profiles.glob("*.profraw"))
        if not raw:
            raise ValueError("tests generated zero coverage profiles")
        merged = reports / "coverage.profdata"
        run([tools["llvm-profdata-20"], "merge", "-sparse", *map(str, raw), "-o", str(merged)],
            env, reports / "merge.log")
        ctest_json = run([tools["ctest"], "--test-dir", str(build), "--show-only=json-v1"],
                         env, reports / "ctest.json", json_output=True)
        binaries = {build / "qtscrob", build / "scrobbler"}
        for test in json.loads(ctest_json)["tests"]:
            path = Path(test["command"][0])
            if path.is_relative_to(build):
                with path.open("rb") as stream:
                    if stream.read(4) == b"\x7fELF":
                        binaries.add(path)
        ordered = sorted(binaries)
        objects = [str(ordered[0]), *(f"-object={path}" for path in ordered[1:])]
        # Restrict export to maintained source directories; report missing mappings explicitly below.
        source_paths = [str(ROOT / "src/lib"), str(ROOT / "src/cli"), str(ROOT / "src/qt/src")]
        data = run([tools["llvm-cov-20"], "export", *objects,
                    f"-instr-profile={merged}", *source_paths], env, reports / "coverage.json", json_output=True)
        measured = json.loads(data)["data"][0]
        files = measured["files"]
        totals = {"lines": {"count": 0, "covered": 0}, "branches": {"count": 0, "covered": 0}}
        inventory = []
        for file in files:
            filename = Path(file["filename"]).resolve()
            if not filename.is_relative_to(ROOT / "src"):
                continue
            inventory.append(str(filename.relative_to(ROOT)))
            for metric in totals:
                for key in totals[metric]:
                    totals[metric][key] += file["summary"][metric][key]
        expected = {str(path.relative_to(ROOT)) for directory in source_paths
                    for path in Path(directory).glob("*.cpp") if path.name != "parse-mtp-win32.cpp"}
        missing = sorted(expected - set(inventory))
        diagnostics = {}
        for name in ("coverage.stdout.log", "coverage.stderr.log"):
            path = reports / name
            if path.exists():
                content = path.read_text()
                diagnostics[name] = content[:content.find("{")] if name.endswith("stdout.log") else content
        classified = {}
        count = mismatch_count(diagnostics)
        if count:
            classified = audit_mismatches(count, reports, tools["llvm-cov-20"], tools["llvm-profdata-20"],
                                          objects, source_paths, env, measured)
        if source_hashes(ROOT) != initial_sources:
            raise ValueError("source/test/build definitions changed during coverage run")
        summary = {"source_sha256": initial_sources, "mapping_diagnostics": diagnostics,
                   "zero_hash_mapping_audit": classified,
                   "exports_sha256": {name: hashlib.sha256((reports / name).read_bytes()).hexdigest()
                                      for name in ("coverage.json", "coverage.profdata")},
                   "binaries_sha256": {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in ordered},
                   "mode": "baseline" if args.baseline else "gate",
                   "target_percent": {metric: str(minimum) for metric, minimum in targets.items()},
                   "branch_semantics": "LLVM explicit source branch regions; implicit exception edges absent",
                   "totals": totals, "production_file_inventory": sorted(inventory),
                   "missing_production_files": missing,
                   "unmeasured_platform_or_vendored": ["src/lib/parse-mtp-win32.cpp", "src/common/xgetopt.c"],
                   "separately_qualified_native_tooling": {
                       "sources": ["tools/native/void_call_fix.cpp", "tools/native/callfix_cfg_test.cpp"],
                       "reason": "build-only compiler correction, not linked into GUI/CLI/library/MTP targets",
                       "qualification": "native CFG verifier and strict Qt signal-removal semantic preflight"}}
        summary["target_passed"] = not missing and all(
            passes(values["covered"], values["count"], targets[metric]) for metric, values in totals.items())
        run([tools["llvm-cov-20"], "show", *objects,
             f"-instr-profile={merged}", "-format=html", f"-output-dir={reports / 'html'}",
             "-show-branches=count", *source_paths], env, reports / "html.log")
        if not (reports / "html/index.html").is_file():
            raise ValueError("LLVM coverage did not generate its required HTML index")
        (reports / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(json.dumps(summary, indent=2))
        if missing:
            raise ValueError("coverage omitted maintained production files")
        return 0 if args.baseline or summary["target_passed"] else 1
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Coverage failed: {error}", file=sys.stderr)
        return 2
    except (KeyError, IndexError, TypeError) as error:
        print(f"Coverage failed: malformed LLVM or CTest report: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
