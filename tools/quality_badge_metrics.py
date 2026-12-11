#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Emit badge values from a passed CI gate in GitHub Actions output format."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from release_notes import percent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path)
    reports = parser.parse_args().reports
    coverage = json.loads((reports / "coverage/summary.json").read_text())
    mutation = json.loads((reports / "mutation/summary.json").read_text())
    if (coverage["mode"] != "gate" or coverage["target_passed"] is not True
            or mutation["mode"] != "gate" or mutation["satisfies_target"] is not True):
        raise ValueError("badge values require passing coverage and mutation gates")

    lines, branches = coverage["totals"]["lines"], coverage["totals"]["branches"]
    metrics = {
        "lines": (lines["covered"], lines["count"]),
        "branches": (branches["covered"], branches["count"]),
        "mutation": (mutation["assertion_killed"], mutation["unique_mutants"]),
    }
    outputs = []
    for metric, (covered, count) in metrics.items():
        if type(covered) is not int or type(count) is not int or count < 1 or not 0 <= covered <= count:
            raise ValueError(f"invalid badge counts for {metric}")
        outputs.append(f"{metric}={percent(covered, count)}")
    print("\n".join(outputs))


if __name__ == "__main__":
    main()
