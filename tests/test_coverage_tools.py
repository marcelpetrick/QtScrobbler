# SPDX-License-Identifier: GPL-2.0-only
"""Coverage thresholds and LLVM diagnostic parsing must fail closed."""
from decimal import Decimal
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))  # the runners import their shared sibling modules
import source_fingerprint  # noqa: E402

SPEC = importlib.util.spec_from_file_location('coverage_runner', Path(__file__).resolve().parents[1] / 'tools/run_coverage.py')
COVERAGE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(COVERAGE)


class CoverageToolsTest(unittest.TestCase):
    def test_coverage_and_mutation_share_one_fingerprint_scope(self):
        # Mutation rejects coverage evidence whose map differs, so both runners must
        # use the same function; a private list once omitted requirements-bootstrap.txt.
        mutation_spec = importlib.util.spec_from_file_location('mutation_runner_scope', TOOLS / 'run_mutation_tests.py')
        mutation = importlib.util.module_from_spec(mutation_spec)
        mutation_spec.loader.exec_module(mutation)
        self.assertIs(COVERAGE.source_hashes, source_fingerprint.source_hashes)
        self.assertIs(mutation.source_hashes, source_fingerprint.source_hashes)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in source_fingerprint.TOP_LEVEL_FILES + ('src/a.cpp', 'tools/b.py', 'README.md',
                                                              'tools/__pycache__/c.pyc', 'tests/d.pyc'):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(name)
            hashes = source_fingerprint.source_hashes(root)
        self.assertEqual(set(hashes), set(source_fingerprint.TOP_LEVEL_FILES) | {'src/a.cpp', 'tools/b.py'})
        self.assertIn('requirements-bootstrap.txt', hashes)

    def test_threshold_uses_counts(self):
        self.assertFalse(COVERAGE.passes(94995, 100000, Decimal('95')))
        self.assertTrue(COVERAGE.passes(95, 100, Decimal('95')))
        self.assertFalse(COVERAGE.passes(0, 0, Decimal('0')))
        self.assertFalse(COVERAGE.passes(99, 100, Decimal('99.0000000000000000000000000001')))

    def test_default_line_and_branch_targets_have_independent_boundaries(self):
        with patch.object(sys, 'argv', ['coverage', '--build-dir', 'build', '--report-dir', 'reports']):
            args = COVERAGE.parse_args()
        self.assertEqual((args.line_minimum, args.branch_minimum), (Decimal('99'), Decimal('99')))
        self.assertTrue(COVERAGE.passes(99000, 100000, args.line_minimum))
        self.assertFalse(COVERAGE.passes(98999, 100000, args.line_minimum))
        self.assertTrue(COVERAGE.passes(99000, 100000, args.branch_minimum))
        self.assertFalse(COVERAGE.passes(98999, 100000, args.branch_minimum))

    def test_legacy_minimum_overrides_both_thresholds(self):
        argv = ['coverage', '--build-dir', 'build', '--report-dir', 'reports', '--minimum', '0']
        with patch.object(sys, 'argv', argv):
            args = COVERAGE.parse_args()
        self.assertEqual((args.line_minimum, args.branch_minimum), (Decimal('0'), Decimal('0')))

    def test_explicit_line_minimum_preserves_default_branch_minimum(self):
        argv = ['coverage', '--build-dir', 'build', '--report-dir', 'reports', '--line-minimum', '98.5']
        with patch.object(sys, 'argv', argv):
            args = COVERAGE.parse_args()
        self.assertEqual((args.line_minimum, args.branch_minimum), (Decimal('98.5'), Decimal('99')))

    def test_llvm_diagnostics_preserved(self):
        output = 'warning: 2 functions have mismatched data\n{"data": []}'
        with tempfile.TemporaryDirectory() as temp, patch.object(COVERAGE.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, output, 'mapping detail')):
            log = Path(temp) / 'coverage.json'
            self.assertEqual(COVERAGE.run(['cov'], {}, log, json_output=True), '{"data": []}')
            self.assertEqual(log.with_suffix('.stdout.log').read_text(), output)
            self.assertEqual(log.with_suffix('.stderr.log').read_text(), 'mapping detail')

    def test_unexpected_output_rejected(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(COVERAGE.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, 'fatal mapping problem\n{}', '')):
            with self.assertRaises(ValueError):
                COVERAGE.run(['cov'], {}, Path(temp) / 'coverage.json', json_output=True)

    def test_only_the_known_aggregate_warning_triggers_an_audit(self):
        self.assertEqual(COVERAGE.mismatch_count({"stdout": "", "stderr": ""}), 0)
        warning = "warning: 2 functions have mismatched data\n"
        self.assertEqual(COVERAGE.mismatch_count({"stdout": "", "stderr": warning}), 2)
        with self.assertRaisesRegex(ValueError, "unexpected LLVM coverage diagnostics"):
            COVERAGE.mismatch_count({"stdout": warning, "stderr": "warning: profile is out of date"})

    def test_qt_translation_symbol_uses_exact_identifier_lengths(self):
        suffix = "2trEPKcS1_i"
        for scope in ("6Widget", "3app6Widget", "9Widget2Qt"):
            with self.subTest(scope=scope):
                self.assertTrue(COVERAGE.is_qt_translation_symbol(f"_ZN{scope}{suffix}"))
        for scope in ("", "06Widget", "5Widget", "7Widget", "3appWidget", "4app-", "6Wïdget"):
            with self.subTest(scope=scope):
                self.assertFalse(COVERAGE.is_qt_translation_symbol(f"_ZN{scope}{suffix}"))
        self.assertFalse(COVERAGE.is_qt_translation_symbol("_ZN6Widget5valueEv"))

    def test_identifies_covered_inline_duplicate_and_qt_macro_placeholder(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(COVERAGE, "ROOT", Path(temp)):
            path = Path(temp) / "src/widget.h"
            path.parent.mkdir()
            path.write_text("class Widget {\n    Q_OBJECT\n};\n")
            names = ["_ZN6Widget5valueEv", "_ZN6Widget2trEPKcS1_i"]
            warning = self.mismatch_dump(names)
            inline = {"name": names[0], "count": 1, "filenames": [str(path)],
                      "regions": [[3, 5, 6, 6, 1, 0, 0, 0], [4, 1, 5, 1, 0, 0, 0, 2]],
                      "branches": [[3, 5, 3, 10, 1, 0, 0, 0, 4]]}
            qt = {"name": names[1], "count": 0, "filenames": [str(path)],
                  "regions": [[2, 5, 2, 5, 0, 0, 0, 0]], "branches": []}
            measured = {"files": [], "functions": [inline]}
            structural_inline = {**inline, "count": 0, "regions": [[3, 5, 6, 6, 0, 0, 0, 0]],
                                 "branches": [[3, 5, 3, 10, 0, 0, 0, 0, 4]]}
            structural = {"files": [], "functions": [structural_inline, qt]}
            classified = COVERAGE.classify_mismatches(2, warning, measured, structural)
            self.assertEqual(set(classified), set(names))
            self.assertEqual(sum(row["instances"] for row in classified.values()), 2)
            with self.assertRaisesRegex(ValueError, "unverified zero-hash LLVM coverage mapping"):
                COVERAGE.classify_mismatches(2, warning, {"files": [], "functions": []}, structural)
            for key, changed in (
                ("regions", [[3, 5, 6, 5, 0, 0, 0, 0]]),
                ("branches", [[3, 5, 3, 11, 0, 0, 0, 0, 4]]),
            ):
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, "unverified zero-hash"):
                    modified = {"files": [], "functions": [{**structural_inline, key: changed}, qt]}
                    COVERAGE.classify_mismatches(2, warning, measured, modified)
            path.write_text("class Widget {\n    int ordinaryMember;\n};\n")
            with self.assertRaisesRegex(ValueError, "unverified zero-hash LLVM coverage mapping"):
                COVERAGE.classify_mismatches(2, warning, measured, structural)

    def test_rejects_nonzero_hash_and_disagreeing_details(self):
        export = {"files": [], "functions": []}
        warning = self.mismatch_dump(["unexpected"])
        with self.assertRaisesRegex(ValueError, "mismatch count disagrees"):
            COVERAGE.classify_mismatches(2, warning, export, export)
        with self.assertRaisesRegex(ValueError, "unverified LLVM coverage mismatch"):
            COVERAGE.classify_mismatches(1, warning.replace("0x0", "0x12"), export, export)

    def test_rejects_changed_first_party_denominators(self):
        file = {"filename": str(COVERAGE.ROOT / "src/example.cpp"),
                "summary": {"lines": {"count": 3}, "branches": {"count": 2}}}
        with self.assertRaisesRegex(ValueError, "changed the per-file line or branch denominator"):
            COVERAGE.classify_mismatches(1, self.mismatch_dump(["unexpected"]), {"files": []}, {"files": [file]})

    @staticmethod
    def mismatch_dump(names):
        return f"warning: {len(names)} functions have mismatched data\n" + "".join(
            f"hash-mismatch: No profile record found for '{name}' with hash = 0x0\n" for name in names)

    def test_failed_tool_cannot_produce_success(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(COVERAGE.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, '{}', 'failure')):
            with self.assertRaises(RuntimeError):
                COVERAGE.run(['cov'], {}, Path(temp) / 'coverage.json', json_output=True)


if __name__ == '__main__':
    unittest.main()
