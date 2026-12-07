import sys
import json
from dataclasses import asdict
from .checks import check_items, quote
from .reader import MAX_BYTES, InputError, decode, read_text
from .vectors import SETUPS, VECTORS

USAGE = 'usage: python3 -B -m yaml_scalar_check [--json] FILE.yaml...\n       python3 -B -m yaml_scalar_check [--json] --table'
FOOTER = 'not read by design: quoted scalars (always text), anchors, aliases, tags, block scalars, multi-line scalars, nested or multi-line flow collections, directives and further documents; results follow the YAML 1.1 type pages and the YAML 1.2.2 core schema, not any one tool'
TABLE_NOTE = 'measured on 2026-12-04 (Python 3.13.12, Node v24.13.1), each setup run on the text k: <scalar>; error means the parser raised an error'


def read_file(path):
    with open(path, 'rb') as f: return f.read(MAX_BYTES + 1)


def check_bytes(data):
    return check_items(read_text(decode(data)))


def render(name, report):
    lines = ['{}:{} {} {}: {}'.format(name, f.line, f.check, f.severity, f.message) for f in report.findings]
    lines.extend([name + ' table', 'line\trole\ttext\tyaml11\tcore12'])
    lines.extend('{}\t{}\t{}\t{}\t{}'.format(r.line, r.role, quote(r.text), r.yaml11, r.core12) for r in report.rows)
    return '\n'.join(lines) + '\n'


def to_json(name, report):
    return {'file': name, 'findings': [asdict(f) for f in report.findings], 'rows': [asdict(r) for r in report.rows]}


def deviations():
    result = []
    for text, y11, y12, measured in VECTORS:
        for (name, book, _), value in zip(SETUPS, measured):
            spec = y11 if book == '1.1' else y12
            if value != spec: result.append({'setup': name, 'text': text, 'measured': value, 'spec': spec})
    return result


def render_table():
    lines = [TABLE_NOTE]
    lines.extend('setup {} ({}): {}'.format(name, 'YAML 1.1' if book == '1.1' else 'YAML 1.2', desc) for name, book, desc in SETUPS)
    lines.append('text\tyaml11\tcore12\t' + '\t'.join(s[0] for s in SETUPS))
    lines.extend('\t'.join((quote(text), y11, y12) + measured) for text, y11, y12, measured in VECTORS)
    books = {name: ('YAML 1.1' if book == '1.1' else 'YAML 1.2 core') for name, book, _ in SETUPS}
    lines.extend('deviation info: {} on {}: measured {}, {} gives {}'.format(d['setup'], quote(d['text']), d['measured'], books[d['setup']], d['spec']) for d in deviations())
    return '\n'.join(lines) + '\n'


def table_json():
    return {'note': TABLE_NOTE, 'setups': [{'name': n, 'book': b, 'description': d} for n, b, d in SETUPS], 'vectors': [{'text': t, 'yaml11': a, 'core12': b, 'measured': dict(zip((s[0] for s in SETUPS), m))} for t, a, b, m in VECTORS], 'deviations': deviations()}


def main(argv, stdout, stderr, reader=read_file):
    json_mode = table = False
    files = []
    for arg in argv:
        if arg == '--json' and not json_mode: json_mode = True
        elif arg == '--table' and not table: table = True
        elif arg.startswith('-'):
            stderr.write(USAGE + '\n'); return 2
        else: files.append(arg)
    if (table and files) or (not table and not files):
        stderr.write(USAGE + '\n'); return 2
    if table:
        stdout.write(json.dumps(table_json(), indent=2, sort_keys=True) + '\n' if json_mode else render_table())
        return 0
    reports = []
    status = 0
    for name in files:
        try:
            report = check_bytes(reader(name))
        except (OSError, InputError) as exc:
            message = exc.message if isinstance(exc, InputError) else 'cannot read file'
            stderr.write('{}: input error: {}\n'.format(name, message))
            status = 2
            continue
        reports.append(to_json(name, report))
        if not json_mode: stdout.write(render(name, report))
        if report.has_error and status == 0: status = 1
    if json_mode: stdout.write(json.dumps({'files': reports, 'note': FOOTER}, indent=2, sort_keys=True) + '\n')
    else: stdout.write(FOOTER + '\n')
    return status


def main_cli() -> int:
    """Console-script entry point: run main() on the process arguments."""
    return main(sys.argv[1:], sys.stdout, sys.stderr)
