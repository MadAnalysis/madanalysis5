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

"""Compare dataset information and plotted histograms in MA5 reports.

    python3 ReportChecks.py run NAME [--reference PATH]
    python3 ReportChecks.py compare REFERENCE PRODUCED

Run executes scripts/NAME.ma5 once and compares all submissions with
outputs/NAME_report.json[.gz]. Use --reference to specify an existing job.
Compare reads two existing jobs or two individual reports without running MA5.

The checker reads the HTML dataset section and the generated ROOT and
Matplotlib scripts. It does not execute the plotting scripts or check HTML
cutflow and histogram statistics tables, images or PDF layout.

Exit codes: 0 = agreement, 1 = input or execution error, 2 = differences
(argparse also uses 2 for invalid arguments).
"""
from __future__ import annotations

import argparse
import ast
import gzip
import json
import math
import re
import subprocess
import sys
import tempfile
import urllib.request
import zlib
from html.parser import HTMLParser
from pathlib import Path

from CutflowChecks import positive_integer
from HistoChecks import ABS_TOL, REL_TOL, GREEN, RED, RESET, REFERENCE_BASE_URL, find_new_analysis_dir

VERSION = 1


# ---------------------------------------------------------------------------
# Dataset information and plot identities from HTML, without layout/timestamps
# ---------------------------------------------------------------------------
class ReportHTML(HTMLParser):
    """Read only dataset bullets/tables and the identities of plotted selections."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.section = ''
        self.dataset = None
        self.datasets = []
        self.plots = {}
        self.heading = ''
        self.caption = ''
        self.regions = ''
        self.read_regions = False
        self.captures = []
        self.rows = []
        self.row = []

    def handle_starttag(self, tag, attrs):
        if tag in ('br', 'table', 'h3'): self.read_regions = False
        if tag in ('h2', 'h3', 'li', 'b', 'td', 'th'):
            self.captures.append((tag, []))
        if tag == 'table': self.rows = []
        if tag == 'tr': self.row = []
        if tag == 'img':
            source = dict(attrs).get('src') or ''
            match = re.fullmatch(r'(selection_\d+)\.png', source)
            if match:
                key = match.group(1)
                if key in self.plots: raise ValueError(f'Duplicate report plot: {key}')
                if not self.heading or not self.caption: raise ValueError(f'Missing caption for {key}')
                regions = [name.strip() for name in self.regions.split(',') if name.strip()]
                self.plots[key] = dict(heading=self.heading, selection=self.caption, regions=regions)

    def handle_data(self, text):
        if self.read_regions: self.regions += text
        for _, parts in self.captures: parts.append(text)

    def handle_endtag(self, tag):
        if self.captures and self.captures[-1][0] == tag:
            _, parts = self.captures.pop()
            text = ' '.join(' '.join(parts).split())
            if tag == 'h2':
                self.section = text
                self.dataset = None
            elif tag == 'h3':
                self.heading, self.caption, self.regions = text, '', ''
                if self.section == 'Datasets':
                    self.dataset = {'name': text, 'information': {}, 'files': []}
                    self.datasets.append(self.dataset)
            # The region names follow the closing bold tag, on a separate line.
            elif tag == 'b' and text.startswith('* Plot:'): self.caption = text
            elif tag == 'b' and text == '* Regions:': self.read_regions = True
            elif tag == 'li' and self.section == 'Datasets' and self.dataset is not None:
                key, separator, value = text.partition(':')
                # Absolute installation paths are not physics information.
                if separator and key != 'Samples stored in the directory':
                    if key in self.dataset['information']: raise ValueError(f'Duplicate dataset field: {key}')
                    # The report has already rounded these quantities for display.
                    value = value.strip()
                    if key == 'Generated events':
                        match = re.fullmatch(r'(\d+) events\.', value)
                        if not match: raise ValueError(f'Malformed event count: {text}')
                        value = int(match.group(1))
                    self.dataset['information'][key] = value
            elif tag in ('td', 'th'): self.row.append(text)
        if tag == 'tr' and self.row: self.rows.append(self.row)
        if tag == 'table' and self.section == 'Datasets' and self.dataset is not None:
            if not self.rows or len(self.rows[0]) != 4:
                raise ValueError('Expected a four-column dataset table')
            self.dataset['columns'] = self.rows[0]
            for row in self.rows[1:]:
                if len(row) != 4 or not all(row): raise ValueError(f'Malformed dataset row: {row}')
                # Retain the sample-relative identity, but not checkout paths.
                name = row[0]
                if '/samples/' in name: name = 'samples/' + name.split('/samples/', 1)[1]
                elif name.startswith('/'): name = Path(name).name
                self.dataset['files'].append(dict(sample=name, events=int(row[1]),
                    cross_section=row[2], negative_weights=row[3]))


def read_html(path: Path) -> ReportHTML:
    """Require dataset information and plot identities; never accept an empty report."""
    reader = ReportHTML()
    reader.feed(path.read_text())
    reader.close()
    required = {'Sample consisting of', 'Generated events',
                'Normalization to the luminosity', 'Ratio (event weight)'}
    if not reader.datasets or not reader.plots: raise ValueError(f'{path}: missing datasets or plots')
    names = [dataset['name'] for dataset in reader.datasets]
    if len(names) != len(set(names)): raise ValueError(f'{path}: duplicate datasets')
    for dataset in reader.datasets:
        if not dataset['name'] or not required.issubset(dataset['information']) or not dataset['files']:
            raise ValueError(f'{path}: incomplete dataset {dataset["name"]}')
    return reader


# ---------------------------------------------------------------------------
# Generated plotting scripts: read numerical literals, never run C++ or Python
# ---------------------------------------------------------------------------
def finite(value) -> float:
    if type(value) not in (int, float, str): raise ValueError(f'Invalid plot content: {value}')
    number = float(value)
    if not math.isfinite(number): raise ValueError(f'Nonfinite plot content: {value}')
    return number


def read_root(path: Path) -> dict:
    """Extract scaled ROOT bins (including flows), bin edges, labels and stack order."""
    # Keep only active statements in the generated macro.
    text = re.sub(r'/\*.*?\*/', '', path.read_text(), flags=re.DOTALL)
    text = '\n'.join(line.strip() for line in text.splitlines())
    histograms = {}
    # Uniform and explicit log-X edges are emitted in two distinct constructors.
    explicit = re.search(r'^Double_t xBinning\[\d+\] = \{([^}]+)\}', text, re.MULTILINE)
    pattern = r'^TH1F\* (\w+) = new TH1F\("[^"]*","[^"]*",(\d+),([^;]+)\);'
    for match in re.finditer(pattern, text, re.MULTILINE):
        name, count, bounds = match.groups()
        if name in histograms: raise ValueError(f'{path}: duplicate histogram {name}')
        count = int(count)
        bins = re.findall('^' + re.escape(name) + r'->SetBinContent\((\d+),([^)]+)\);', text, re.MULTILINE)
        if len(bins) != count + 2 or any(int(i) != j for j, (i, _) in enumerate(bins)):
            raise ValueError(f'{path}: incomplete bin contents for {name}')
        if bounds.strip() == 'xBinning':
            if explicit is None: raise ValueError(f'{path}: missing log-X edges')
            edges = [finite(x) for x in explicit.group(1).split(',')]
        else:
            low, high = map(finite, bounds.split(','))
            # An empty frequency histogram can have zero bins.
            edges = [finite(low + (high - low) * i / count) for i in range(count + 1)] if count else [low]
        if len(edges) != count + 1: raise ValueError(f'{path}: inconsistent bin edges for {name}')
        histograms[name] = dict(edges=edges, bins=[finite(x) for _, x in bins])
    order = re.findall(r'^stack->Add\((\w+)\)', text, re.MULTILINE)
    draw = re.search(r'^stack->Draw\("([^"]*)"\)', text, re.MULTILINE)
    if not histograms or len(order) != len(histograms) or set(order) != set(histograms) or draw is None:
        raise ValueError(f'{path}: incomplete ROOT plotting script')
    labels = re.findall(r'^stack->GetXaxis\(\)->SetBinLabel\((\d+),"([^"]*)"\)', text, re.MULTILINE)
    legend = re.findall(r'^legend->AddEntry\((\w+),"([^"]*)"\)', text, re.MULTILINE)
    return dict(histograms=histograms, order=order, draw=draw.group(1), labels=labels, legend=legend)


def plot_array(node, size: int) -> list:
    """Read explicit arrays and the uniform bin edges generated by MA5."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        module = node.func.value
        if not isinstance(module, ast.Name) or module.id != 'numpy':
            raise ValueError('Unexpected function in histogram data')
        if node.func.attr == 'array' and len(node.args) == 1 and not node.keywords:
            node = node.args[0]
        elif node.func.attr == 'linspace' and len(node.args) == 3:
            low, high, count = [ast.literal_eval(arg) for arg in node.args]
            low, high = finite(low), finite(high)
            # Each bin must also have an explicit entry in the script.
            if type(count) is not int or count < 1 or count > size:
                raise ValueError('Invalid number of histogram edges')
            endpoint = True
            if node.keywords:
                if len(node.keywords) != 1 or node.keywords[0].arg != 'endpoint':
                    raise ValueError('Unexpected argument to numpy.linspace')
                endpoint = ast.literal_eval(node.keywords[0].value)
                if type(endpoint) is not bool: raise ValueError('Invalid numpy.linspace endpoint')
            intervals = count - int(endpoint)
            if not intervals: return [low]
            return [finite(low + (high - low) * i / intervals) for i in range(count)]
    values = ast.literal_eval(node)
    if not isinstance(values, list): raise ValueError('Expected an array of histogram data')
    return values


def weight_names(node) -> list:
    """Keep the dataset order even when two weight arrays are identical."""
    if isinstance(node, ast.Name) and node.id.endswith('_weights'): return [node.id]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return weight_names(node.left) + weight_names(node.right)
    raise ValueError('Unexpected expression for histogram weights')


def read_matplotlib(path: Path) -> dict:
    """Extract per-dataset arrays and the weights supplied to pad.hist()."""
    text = path.read_text()
    tree = ast.parse(text, filename=str(path))
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
    if len(functions) != 1: raise ValueError('Expected one plotting function')
    variables, plots = {}, []
    for node in functions[0].body:
        # Bin edges, centres, labels and individual contributions
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in ('xBinning', 'xData', 'xLabels') or name.endswith('_weights'):
                if name in variables: raise ValueError(f'Duplicate array {name}')
                values = plot_array(node.value, len(text))
                if name == 'xLabels':
                    if not all(isinstance(x, str) for x in values): raise ValueError('Invalid bin labels')
                    variables[name] = values
                else: variables[name] = [finite(x) for x in values]

        # Check the actual call, including the dataset combinations in stacked plots.
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call): continue
        call = node.value
        if not isinstance(call.func, ast.Attribute) or call.func.attr != 'hist': continue
        if not isinstance(call.func.value, ast.Name) or call.func.value.id != 'pad': continue
        kwargs = {kw.arg: kw.value for kw in call.keywords}
        if 'normed' in kwargs:
            # Older versions of Matplotlib use normed instead of density.
            if 'density' in kwargs: raise ValueError('Both normed and density specified')
            kwargs['density'] = kwargs.pop('normed')
        required = {'x', 'bins', 'weights', 'label', 'density', 'cumulative', 'bottom'}
        if call.args or None in kwargs or len(kwargs) != len(call.keywords):
            raise ValueError('Invalid arguments to pad.hist')
        if not required.issubset(kwargs):
            raise ValueError(f'Missing arguments to pad.hist: {sorted(required - kwargs.keys())}')
        plot = {key: ast.literal_eval(kwargs[key]) for key in ('label', 'density', 'cumulative', 'bottom')}
        if not isinstance(plot['label'], str) or not all(type(plot[k]) is bool for k in ('density', 'cumulative')):
            raise ValueError('Invalid histogram label or normalisation options')
        if plot['bottom'] is not None: plot['bottom'] = finite(plot['bottom'])
        for key in ('x', 'bins'):
            arg = kwargs[key]
            if not isinstance(arg, ast.Name) or arg.id not in variables:
                raise ValueError(f'Unknown array for {key}')
            plot[key] = variables[arg.id]
        plot['sources'] = weight_names(kwargs['weights'])
        count = len(plot['x'])
        if len(plot['bins']) != count + 1: raise ValueError('Inconsistent bin edges')
        weights = [0.] * count
        for name in plot['sources']:
            if name not in variables or len(variables[name]) != count:
                raise ValueError(f'Missing or inconsistent array {name}')
            weights = [finite(a + b) for a, b in zip(weights, variables[name])]
        plot['weights'] = weights
        plots.append(plot)

    arrays = {name: values for name, values in variables.items() if name.endswith('_weights')}
    if not arrays or len(plots) != len(arrays): raise ValueError('Missing plotted datasets')
    return dict(arrays=arrays, plots=plots, labels=variables.get('xLabels', []))


# ---------------------------------------------------------------------------
# Snapshot discovery and references: one JSON file holds every retained step
# ---------------------------------------------------------------------------
def output_directory(path: Path) -> Path:
    """Accept a job, its Output directory or a path in its SAF tree."""
    path = path.resolve(strict=True)
    if (path / 'Output' / 'HTML').is_dir(): return path / 'Output'
    if path.name == 'Output' and (path / 'HTML').is_dir(): return path
    if path.name == 'HTML' and path.parent.name == 'Output': return path.parent
    for candidate in (path, *path.parents):
        if candidate.name == 'SAF' and (candidate.parent / 'HTML').is_dir():
            return candidate.parent
    raise FileNotFoundError(f'No report Output directory for {path}')


def read_step(html: Path) -> dict:
    """Read one HTML report and the corresponding plotting scripts."""
    reader = read_html(html / 'index.html')
    plots = html.parent.parent / 'Histos' / html.name
    expected = set(reader.plots)
    for suffix in ('.C', '.py'):
        scripts = {p.stem for p in plots.glob('selection_*' + suffix)}
        for kind, missing in ((suffix + ' scripts', expected - scripts), ('HTML plots', scripts - expected)):
            if not missing: continue
            first = min(missing, key=lambda key: int(key.split('_')[-1]))
            raise ValueError(f'{plots}: missing {kind} ({len(missing)}), starting at {first}')
    for selection, record in reader.plots.items():
        record['root'] = read_root(plots / (selection + '.C'))
        script = plots / (selection + '.py')
        try: record['matplotlib'] = read_matplotlib(script)
        except (SyntaxError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'{script}: {exc}') from exc
    return dict(datasets=reader.datasets, histograms=reader.plots)


def snapshot(path: Path) -> dict:
    """Read all submissions of a job, keeping their original numbering."""
    output = output_directory(path)
    html = output / 'HTML'
    histos = output / 'Histos'
    names = {p.name for p in html.glob('MadAnalysis5job_*') if p.is_dir()}
    if not names or names != {p.name for p in histos.glob('MadAnalysis5job_*') if p.is_dir()}:
        raise ValueError(f'{output}: missing or inconsistent report steps')
    steps = {name: read_step(html / name) for name in sorted(names)}
    return dict(format_version=VERSION, steps=steps)


def decode_reference(data: bytes, source: str) -> dict:
    """Check local and downloaded references before use."""
    try:
        if source.endswith('.gz'): data = gzip.decompress(data)
        result = json.loads(data, parse_float=finite, parse_constant=finite)
    except (ValueError, EOFError, OSError, zlib.error) as exc:
        raise ValueError(f'{source}: invalid report reference ({exc})') from exc
    version = result.get('format_version') if isinstance(result, dict) else None
    if type(version) is not int or version != VERSION:
        raise ValueError(f'{source}: invalid report reference version')
    if not isinstance(result.get('steps'), dict) or not result['steps']:
        raise ValueError(f'{source}: missing report steps')
    for name, step in result['steps'].items():
        if not isinstance(step, dict): raise ValueError(f'{source}: invalid report step {name}')
        for field, kind in (('datasets', list), ('histograms', dict)):
            if not isinstance(step.get(field), kind) or not step[field]:
                raise ValueError(f'{source}: missing {field} in report step {name}')
    return result


def read_report(path: Path) -> dict:
    """Accept an existing job, an individual HTML report or a saved reference."""
    path = path.resolve(strict=True)
    if path.is_file() and path.name.endswith(('.json', '.json.gz')):
        return decode_reference(path.read_bytes(), str(path))
    if path.name == 'index.html': path = path.parent
    if path.parent.name == 'HTML' and re.fullmatch(r'MadAnalysis5job_\d+', path.name):
        # Treat an explicitly selected report as a single submission.
        return dict(format_version=VERSION, steps={'MadAnalysis5job_0': read_step(path)})
    return snapshot(path)


def ensure_report_reference(name: str, ma5dir: Path, output_dir: Path | None = None) -> Path:
    """Download missing NAME_report.json.gz before MA5 runs; preserve local references."""
    local_dir = output_dir if output_dir is not None else ma5dir / 'validation' / 'outputs'
    local = local_dir / f'{name}_report.json'
    compressed = local.with_suffix('.json.gz')
    for path in (local, compressed):
        if path.is_file():
            read_report(path)
            return path

    url = f'{REFERENCE_BASE_URL}/{compressed.name}'
    print(f'Downloading report reference: {url}')
    try:
        with urllib.request.urlopen(url, timeout=30) as response: data = response.read()
    except OSError as exc:
        raise RuntimeError(f'{url}: {exc}. Supply {local} or {compressed} locally.') from exc
    decode_reference(data, url)
    # Keep the compressed reference. An interrupted write must not leave a partial file.
    local.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=local.parent) as folder:
        temporary = Path(folder) / compressed.name
        temporary.write_bytes(data)
        temporary.replace(compressed)
    return compressed


# ---------------------------------------------------------------------------
# Run one validation script
# ---------------------------------------------------------------------------
def run_ma5_script(name: str, ma5dir: Path, reference: Path | None = None) -> tuple:
    """Check the reference before running MA5 and keep the new job on disk."""
    if not name or Path(name).name != name: raise ValueError('Expected a validation script name')
    script = ma5dir / 'validation' / 'scripts' / f'{name}.ma5'
    if not script.is_file(): raise FileNotFoundError(f'Missing MA5 script: {script}')

    # A report comparison is independent of the SAF references.
    if reference is None: reference = ensure_report_reference(name, ma5dir)
    else: read_report(reference)

    # A submit followed by resubmissions produces a single analysis directory.
    before = [p.name for p in ma5dir.glob('ANALYSIS_*') if p.is_dir()]
    command = ['./bin/ma5', '-s', str(script.relative_to(ma5dir))]
    result = subprocess.run(command, cwd=ma5dir)
    if result.returncode: raise RuntimeError(f'MA5 execution failed with exit code {result.returncode}')
    return reference, find_new_analysis_dir(ma5dir, before)


# ---------------------------------------------------------------------------
# Comparison: preserve identities/counts and tolerate only numeric roundoff
# ---------------------------------------------------------------------------
def differences(reference, produced, location='report') -> list:
    """Recursively compare structured content; exact integer counts and identities.

    Lists preserve dataset/bin/drawing order. Missing fields, datasets or steps
    fail independently of numerical agreement. Display limits are applied later.
    """
    if isinstance(reference, dict) and isinstance(produced, dict):
        result = [f'{location}: missing {key}' for key in sorted(reference.keys() - produced.keys())]
        result += [f'{location}: unexpected {key}' for key in sorted(produced.keys() - reference.keys())]
        for key in sorted(reference.keys() & produced.keys()):
            result.extend(differences(reference[key], produced[key], f'{location}/{key}'))
        return result
    if isinstance(reference, (list, tuple)) and isinstance(produced, (list, tuple)):
        result = [] if len(reference) == len(produced) else [f'{location}: length {len(reference)} vs {len(produced)}']
        for i, (a, b) in enumerate(zip(reference, produced)):
            result.extend(differences(a, b, f'{location}[{i}]'))
        return result
    if type(reference) is float and type(produced) in (int, float):
        equal = math.isfinite(reference) and math.isfinite(produced) and math.isclose(reference, produced, rel_tol=REL_TOL, abs_tol=ABS_TOL)
    else: equal = type(reference) is type(produced) and reference == produced
    return [] if equal else [f'{location}: reference={reference!r}, produced={produced!r}']


def compare_outputs(reference: Path, produced: Path, max_differences: int = 12) -> bool:
    """Print dataset and processed-histogram discrepancies; no MA5 execution."""
    print(f'Report reference: {reference}\nProduced reports: {produced}')
    errors = differences(read_report(reference), read_report(produced))
    for error in errors[:max_differences]: print(f'{RED}  {error}{RESET}')
    if len(errors) > max_differences: print(f'  ... {len(errors) - max_differences} more differences')
    print(f'{RED if errors else GREEN}Dataset information and plotted histograms: {"FAIL" if errors else "PASS"}{RESET}')
    return not errors


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    """Declare the two validation modes and their common display limit."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    modes = parser.add_subparsers(dest='mode', required=True)
    run = modes.add_parser('run', help='Run one MA5 script and compare its reports.')
    run.add_argument('name', help='Validation script name, without .ma5.')
    run.add_argument('--reference', type=Path, help='Reference job or JSON file. Default: outputs/NAME_report.json[.gz].')
    compare = modes.add_parser('compare', help='Compare two existing reports without running MA5.')
    compare.add_argument('reference', type=Path)
    compare.add_argument('produced', type=Path)
    for mode in (run, compare):
        mode.add_argument('--max-differences', type=positive_integer, default=12, help='Maximum displayed differences (default: 12).')
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.mode == 'run':
            ma5dir = Path(__file__).resolve().parent.parent
            reference, produced = run_ma5_script(args.name, ma5dir, args.reference)
        else: reference, produced = args.reference, args.produced
        return 0 if compare_outputs(reference, produced, args.max_differences) else 2
    except (OSError, ValueError, RuntimeError, SyntaxError) as exc:
        print(f'{RED}Error: {exc}{RESET}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
