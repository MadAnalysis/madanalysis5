#!/usr/bin/env python3

################################################################################
#
#  Copyright (C) 2012-2027 Jack Araz, Eric Conte & Benjamin Fuks
#  The MadAnalysis development team, email: <ma5team@iphc.cnrs.fr>
#
#  This file is part of MadAnalysis 5.
#  Official website: <https://github.com/MadAnalysis/madanalysis5>
#
#  MadAnalysis 5 is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  MadAnalysis 5 is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with MadAnalysis 5. If not, see <http://www.gnu.org/licenses/>
#
################################################################################

"""Prepare a compressed report reference from an existing MA5 job.

    python3 MakeReportReference.py NAME JOB

Use the job obtained by running NAME.ma5 on the reference branch. The file
outputs/NAME_report.json.gz contains all datasets and all submissions.
This script does not run MA5 or execute the plotting scripts.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import tempfile
from pathlib import Path

from HistoChecks import GREEN, RED, RESET
from RegionChecks import submission_count
from ReportChecks import snapshot

VALIDATION_DIR = Path(__file__).resolve().parent


# ---------------------------------------------------------------------------
# Report reference
# ---------------------------------------------------------------------------
def make_reference(name: str, job: Path, output_dir: Path, force: bool = False) -> Path:
    """Save all the reports of a job in the format used by ReportChecks."""
    if not name or Path(name).name != name or name.endswith('.ma5'):
        raise ValueError('Provide the validation script name without its path or .ma5 extension')

    # ReportChecks reads the uncompressed file first.
    local = output_dir / f'{name}_report.json'
    target = local.with_suffix('.json.gz')
    if local.exists(): raise FileExistsError(f'{local} would take precedence over {target}')
    if target.exists() and not force: raise FileExistsError(f'{target} already exists. Use --force to replace it.')

    # Check that the initial submission and all resubmissions are present.
    report = snapshot(job)
    script = VALIDATION_DIR / 'scripts' / f'{name}.ma5'
    count = submission_count(script) if script.is_file() else len(report['steps'])
    expected = {f'MadAnalysis5job_{i}' for i in range(count)}
    if set(report['steps']) != expected:
        raise ValueError(f'{job}: expected {count} consecutive report steps starting at 0 for {name}')

    # Omit the timestamp so that identical reports give identical gzip files.
    data = json.dumps(report, indent=2, allow_nan=False) + '\n'
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output_dir) as folder:
        temporary = Path(folder) / target.name
        temporary.write_bytes(gzip.compress(data.encode('utf-8'), mtime=0))
        # Publish only the complete file, preserving existing references by default.
        if force: temporary.replace(target)
        else: os.link(temporary, target)
    return target


# ---------------------------------------------------------------------------
# Command-line interface
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('name', help='Validation script name, without .ma5.')
    parser.add_argument('job', type=Path, help='Reference job directory or its Output directory.')
    parser.add_argument('--output-dir', type=Path, default=VALIDATION_DIR / 'outputs',
                        help='Directory for the compressed reference (default: validation/outputs).')
    parser.add_argument('--force', action='store_true', help='Replace an existing compressed reference.')
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        target = make_reference(args.name, args.job, args.output_dir, args.force)
        print(f'{GREEN}Report reference written: {target}{RESET}')
        return 0
    except (OSError, ValueError, RuntimeError, SyntaxError) as exc:
        print(f'{RED}Error: {exc}{RESET}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
