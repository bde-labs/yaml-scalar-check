import json
import re
from dataclasses import dataclass, field
from typing import List
from .reader import Scalar
from .resolve import resolve_yaml11, resolve_core12, is_number, has_unknown


@dataclass(frozen=True)
class Finding:
    line: int
    check: str
    severity: str
    message: str


@dataclass(frozen=True)
class Row:
    line: int
    role: str
    text: str
    yaml11: str
    core12: str


@dataclass
class Report:
    findings: List[Finding] = field(default_factory=list)
    rows: List[Row] = field(default_factory=list)

    @property
    def has_error(self):
        return any(f.severity == 'error' for f in self.findings)


def quote(text):
    return json.dumps(text)


def lossy_reasons(text: str) -> List[str]:
    patterns = [(r'[-+]?[0-9_]*\.[0-9_]*0([eE][-+]?[0-9]+)?', 'a trailing zero after the dot'),
                (r'[-+]?0[0-9_]+', 'a leading zero'),
                (r'[-+]?[0-9_]*(\.[0-9_]*)?[eE][-+]?[0-9]+', 'an exponent')]
    return [reason for pattern, reason in patterns if re.fullmatch(pattern, text)]


def check_items(items) -> Report:
    report = Report()
    for item in items:
        if not isinstance(item, Scalar):
            suffix = ' (lines {}-{})'.format(item.line, item.end) if item.end != item.line else ''
            report.findings.append(Finding(item.line, 'not-read', 'warning', 'not read: ' + item.reason + suffix))
            continue
        a, b, j = resolve_yaml11(item.text), resolve_core12(item.text), quote(item.text)
        report.rows.append(Row(item.line, item.role, item.text, a, b))
        if item.role == 'key':
            if a != 'str' or b != 'str':
                report.findings.append(Finding(item.line, 'key-resolves', 'warning', 'key {} is {} under YAML 1.1 and {} under YAML 1.2 core; quote it to keep it text'.format(j, a, b)))
            continue
        if a == b:
            report.findings.append(Finding(item.line, 'same', 'info', '{} is {} under both'.format(j, a)))
        else:
            unknown = has_unknown(a) or has_unknown(b)
            msg = '{} is {} under YAML 1.1 but {} under YAML 1.2 core'.format(j, a, b)
            if unknown: msg += ' (the pattern matches but the text does not spell one value)'
            report.findings.append(Finding(item.line, 'differs', 'warning' if unknown else 'error', msg))
        reasons = lossy_reasons(item.text)
        n1, n2 = is_number(a), is_number(b)
        if reasons and (n1 or n2):
            books = 'both rule books' if n1 and n2 else ('YAML 1.1' if n1 else 'YAML 1.2 core')
            msg = '{} is a number under {} and will not print back as written ({}); quote it if it is text'.format(j, books, ' and '.join(reasons))
            report.findings.append(Finding(item.line, 'lossy', 'warning', msg))
    return report
