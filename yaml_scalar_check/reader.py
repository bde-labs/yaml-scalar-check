from dataclasses import dataclass
from typing import List, Union

MAX_BYTES = 1000000
MAX_SCALAR = 1000
NOT_ENTRY = 'a line that is not a key: value or - item line'


class InputError(Exception):
    def __init__(self, message):
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class Scalar:
    line: int
    role: str
    text: str


@dataclass(frozen=True)
class Skipped:
    line: int
    end: int
    reason: str


def decode(data: bytes) -> str:
    if len(data) > MAX_BYTES: raise InputError('larger than 1000000 bytes')
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        raise InputError('not UTF-8')
    return text[1:] if text.startswith('\ufeff') else text


def indent(line):
    return len(line) - len(line.lstrip(' '))


def comment_at(s):
    return next ( (i for i, c in enumerate(s) if c == '#' and (i == 0 or s[i-1] == ' ')), len(s))


def rest_is_empty(s):
    stripped = s.lstrip(' ')
    return not stripped or (stripped.startswith('#') and stripped != s)


def colon_at(s):
    return next((i for i, c in enumerate(s) if c == ':' and (i + 1 == len(s) or s[i+1] == ' ')), -1)


def starts_indicator(s):
    return bool(s) and s[0] in '-?:' and (len(s) == 1 or s[1] == ' ')


def quote_end(s):
    i = 1
    while i < len(s):
        if s[0] == '"' and s[i] == '\\':
            i += 2
        elif s[i] == s[0]:
            if s[0] == "'" and i + 1 < len(s) and s[i+1] == "'": i += 2
            else: return i + 1
        else: i += 1
    return None


def plain_problem(s):
    if not s: return 'an empty scalar'
    if len(s) > MAX_SCALAR: return 'a plain scalar longer than 1000 characters'
    if s[0] in ',[]{}#&*!|>\'"%@`':
        return {'&': 'an anchor', '*': 'an alias', '!': 'a tag', '|': 'a block scalar', '>': 'a block scalar', '%': 'a reserved indicator', '@': 'a reserved indicator', '`': 'a reserved indicator'}.get(s[0], 'a scalar that starts with an indicator')
    if starts_indicator(s): return 'a scalar that starts with an indicator'
    return None


def read_text(text: str) -> List[Union[Scalar, Skipped]]:
    lines = text.split('\n')
    if lines[-1] == '': lines.pop()
    lines = [line[:-1] if line.endswith('\r') else line for line in lines]
    result = []
    i = 0
    content = False

    def skip(reason, base=None):
        nonlocal i
        start = i
        end = i
        if base is not None:
            while i + 1 < len(lines) and (not lines[i+1].strip(' ') or indent(lines[i+1]) > base):
                i += 1
                if lines[i].strip(' '): end = i
        result.append(Skipped(start + 1, end + 1, reason))

    def continues(base):
        j = i + 1
        while j < len(lines) and not lines[j].strip(' '): j += 1
        return j < len(lines) and indent(lines[j]) > base and not lines[j].lstrip(' ').startswith('#')

    def flow(t, base):
        end = t.find(']' if t[0] == '[' else '}')
        if end < 0:
            skip('a flow collection that continues on the next line', base); return
        inner = t[1:end]
        if any(c in inner for c in '[]{}\'"#'):
            skip('a flow collection with nested, quoted or commented items'); return
        if not rest_is_empty(t[end+1:]):
            skip('text after a flow collection'); return
        if not inner.strip(' '): return
        rows = []
        for part in inner.split(','):
            part = part.strip(' ')
            if t[0] == '[':
                if plain_problem(part) or colon_at(part) >= 0:
                    skip('a flow item that is not a plain scalar'); return
                rows.append(Scalar(i+1, 'value', part))
            else:
                c = part.find(': ')
                if c < 0:
                    skip('a flow map item that is not key: value'); return
                key, val = part[:c].rstrip(' '), part[c+2:].lstrip(' ')
                if plain_problem(key) or plain_problem(val) or colon_at(key) >= 0 or colon_at(val) >= 0:
                    skip('a flow map item that is not key: value'); return
                rows.extend([Scalar(i+1, 'key', key), Scalar(i+1, 'value', val)])
        result.extend(rows)

    def value(raw, base):
        t = raw.lstrip(' ')
        if not t or t.startswith('#'): return
        if t[0] in "'\"":
            end = quote_end(t)
            if end is None: skip('a quoted scalar that continues on the next line', base)
            elif not rest_is_empty(t[end:]): skip('text after a quoted scalar')
        elif t[0] in '[{': flow(t, base)
        elif t[0] in '|>': skip('a block scalar', base)
        elif t[0] in '&!*':
            reason = {'&': 'an anchor', '!': 'a tag', '*': 'an alias'}[t[0]]
            props = t[:comment_at(t)].split()
            skip(reason, None if t[0] != '*' and all(p.startswith(('&', '!')) for p in props) else base)
        elif starts_indicator(t): skip('a nested collection on the same line', base)
        else:
            plain = t[:comment_at(t)].rstrip(' ')
            problem = plain_problem(plain)
            if not problem and colon_at(plain) >= 0: problem = 'a colon and space inside a plain value'
            if not problem and continues(base): problem = 'a plain scalar that continues on the next line'
            if problem: skip(problem, base)
            else: result.append(Scalar(i+1, 'value', plain))

    while i < len(lines):
        line = lines[i]
        stripped = line.lstrip(' ')
        if any((ord(c) < 32 or 127 <= ord(c) <= 159 or c in '\ufeff\u2028\u2029') for c in line if c != '\t'):
            skip('a control character')
        elif '\t' in line: skip('a tab character')
        elif not stripped or stripped.startswith('#'): pass
        elif stripped in ('---', '...') or stripped.startswith(('--- ', '... ')):
            if not (stripped.startswith('---') and not content and rest_is_empty(stripped[3:])):
                result.append(Skipped(i+1, len(lines), 'a document marker; the rest of the file is not read')); break
        elif stripped.startswith('%'): skip('a directive')
        else:
            content = True
            pos, dash = indent(line), -1
            while line[pos:] == '-' or line[pos:pos+2] == '- ':
                dash = pos
                pos += 1
                while pos < len(line) and line[pos] == ' ': pos += 1
            rest = line[pos:]
            if not rest or rest.startswith('#'): pass
            elif rest[0] in "'\"":
                end = quote_end(rest)
                if end is None: skip('a quoted scalar that continues on the next line', pos if dash < 0 else dash)
                else:
                    after = rest[end:]
                    s = after.lstrip(' ')
                    if s.startswith(':') and (len(s) == 1 or s[1] == ' '): value(s[1:], pos)
                    elif rest_is_empty(after):
                        if dash < 0: skip(NOT_ENTRY)
                    else: skip('text after a quoted scalar')
            elif rest[0] in '[{':
                if dash < 0: skip(NOT_ENTRY)
                else: value(rest, dash)
            else:
                body = rest[:comment_at(rest)].rstrip(' ')
                c = colon_at(body)
                if c < 0:
                    if dash < 0: skip(NOT_ENTRY)
                    else: value(rest, dash)
                else:
                    key = body[:c].rstrip(' ')
                    problem = plain_problem(key)
                    if problem: skip(problem, pos)
                    else:
                        result.append(Scalar(i+1, 'key', key))
                        value(rest[c+1:], pos)
        i += 1
    return result
