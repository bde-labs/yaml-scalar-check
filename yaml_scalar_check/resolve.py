import re
from decimal import Decimal


def match(pattern, text):
    return re.fullmatch(pattern, text) is not None


def signed(text):
    return (-1 if text.startswith('-') else 1, text[1:] if text[:1] in ('-', '+') else text)


def base60(text):
    total = 0
    for part in text.replace('_', '').split(':'):
        total = total * 60 + int(part)
    return total


def resolve_yaml11(text: str) -> str:
    if match(r'~|null|Null|NULL|', text):
        return 'null'
    if match(r'y|Y|yes|Yes|YES|true|True|TRUE|on|On|ON', text):
        return 'bool true'
    if match(r'n|N|no|No|NO|false|False|FALSE|off|Off|OFF', text):
        return 'bool false'
    patterns = [(r'[-+]?0b[0-1_]+', 2), (r'[-+]?0[0-7_]+', 8),
                (r'[-+]?(0|[1-9][0-9_]*)', 10), (r'[-+]?0x[0-9a-fA-F_]+', 16),
                (r'[-+]?[1-9][0-9_]*(:[0-5]?[0-9])+', 60)]
    for pattern, base in patterns:
        if match(pattern, text):
            sign, digits = signed(text)
            digits = digits.replace('_', '')
            if base in (2, 16):
                digits = digits[2:]
            try:
                value = base60(digits) if base == 60 else int(digits, base)
                return 'int ' + str(sign * value)
            except ValueError:
                return 'int ?'
    if match(r'[-+]?([0-9][0-9_]*)?\.[0-9.]*([eE][-+][0-9]+)?', text):
        try:
            return 'float ' + repr(float(text.replace('_', '')))
        except ValueError:
            return 'float ?'
    if match(r'[-+]?[0-9][0-9_]*(:[0-5]?[0-9])+\.[0-9_]*', text):
        sign, digits = signed(text)
        whole, fraction = digits.split('.')
        return 'float ' + repr(float(sign * (Decimal(base60(whole)) + Decimal('0.' + (fraction.replace('_', '') or '0')))))
    if match(r'[-+]?\.(inf|Inf|INF)', text):
        return 'float -inf' if text.startswith('-') else 'float inf'
    if match(r'\.(nan|NaN|NAN)', text):
        return 'float nan'
    if match(r'[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]', text) or match(r'[0-9][0-9][0-9][0-9]-[0-9][0-9]?-[0-9][0-9]?([Tt]|[ \t]+)[0-9][0-9]?:[0-9][0-9]:[0-9][0-9](\.[0-9]*)?(([ \t]*)Z|[-+][0-9][0-9]?(:[0-9][0-9])?)?', text):
        return 'timestamp'
    return {'<<': 'merge', '=': 'value'}.get(text, 'str')


def resolve_core12(text: str) -> str:
    if match(r'null|Null|NULL|~|', text): return 'null'
    if match(r'true|True|TRUE', text): return 'bool true'
    if match(r'false|False|FALSE', text): return 'bool false'
    if match(r'[-+]?[0-9]+', text): return 'int ' + str(int(text))
    if match(r'0o[0-7]+', text): return 'int ' + str(int(text[2:], 8))
    if match(r'0x[0-9a-fA-F]+', text): return 'int ' + str(int(text[2:], 16))
    if match(r'[-+]?(\.[0-9]+|[0-9]+(\.[0-9]*)?)([eE][-+]?[0-9]+)?', text): return 'float ' + repr(float(text))
    if match(r'[-+]?(\.inf|\.Inf|\.INF)', text): return 'float -inf' if text.startswith('-') else 'float inf'
    if match(r'\.nan|\.NaN|\.NAN', text): return 'float nan'
    return 'str'


def is_number(result: str) -> bool:
    return (result.startswith('int ') or result.startswith('float ')) and not has_unknown(result)


def has_unknown(result: str) -> bool:
    return result.endswith(' ?')
