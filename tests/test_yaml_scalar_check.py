import io
import json
import unittest

from yaml_scalar_check.checks import check_items, lossy_reasons
from yaml_scalar_check.cli import FOOTER, USAGE, deviations, main
from yaml_scalar_check.reader import InputError, Scalar, Skipped, decode, read_text
from yaml_scalar_check.resolve import resolve_core12, resolve_yaml11
from yaml_scalar_check.vectors import SETUPS, VECTORS


def both(text):
    return (resolve_yaml11(text), resolve_core12(text))


def items(text):
    out = []
    for item in read_text(text):
        if isinstance(item, Scalar):
            out.append((item.line, item.role, item.text))
        else:
            out.append((item.line, item.end, item.reason))
    return out


def findings(text):
    report = check_items(read_text(text))
    return [(f.line, f.check, f.severity) for f in report.findings]


def run(argv, files):
    def reader(name):
        if name not in files:
            raise OSError(name)
        return files[name]

    out = io.StringIO()
    err = io.StringIO()
    code = main(argv, out, err, reader)
    return code, out.getvalue(), err.getvalue()


class ResolveTests(unittest.TestCase):
    def test_words_bool_in_yaml11_only(self):
        for text in ["yes", "Yes", "YES", "on", "On", "ON", "y", "Y"]:
            self.assertEqual(both(text), ("bool true", "str"), text)
        for text in ["no", "No", "NO", "off", "Off", "OFF", "n", "N"]:
            self.assertEqual(both(text), ("bool false", "str"), text)

    def test_true_false_null_same(self):
        for text in ["true", "True", "TRUE"]:
            self.assertEqual(both(text), ("bool true", "bool true"), text)
        for text in ["false", "False", "FALSE"]:
            self.assertEqual(both(text), ("bool false", "bool false"), text)
        for text in ["~", "null", "Null", "NULL", ""]:
            self.assertEqual(both(text), ("null", "null"), text)
        for text in ["tRUE", "nULL", "YeS"]:
            self.assertEqual(both(text), ("str", "str"), text)

    def test_leading_zero_octal(self):
        self.assertEqual(both("010"), ("int 8", "int 10"))
        self.assertEqual(both("0644"), ("int 420", "int 644"))
        self.assertEqual(both("00"), ("int 0", "int 0"))
        self.assertEqual(both("-010"), ("int -8", "int -10"))
        self.assertEqual(both("0_7"), ("int 7", "str"))

    def test_0o_and_08(self):
        self.assertEqual(both("0o10"), ("str", "int 8"))
        self.assertEqual(both("08"), ("str", "int 8"))
        self.assertEqual(both("0o8"), ("str", "str"))
        self.assertEqual(both("-0o10"), ("str", "str"))

    def test_binary_underscore_hex(self):
        self.assertEqual(both("0b101"), ("int 5", "str"))
        self.assertEqual(both("1_000"), ("int 1000", "str"))
        self.assertEqual(both("0x1F_FF"), ("int 8191", "str"))
        self.assertEqual(both("0x1F"), ("int 31", "int 31"))
        self.assertEqual(both("-0x1F"), ("int -31", "str"))
        self.assertEqual(both("0X1F"), ("str", "str"))

    def test_base60(self):
        self.assertEqual(both("12:30"), ("int 750", "str"))
        self.assertEqual(both("190:20:30"), ("int 685230", "str"))
        self.assertEqual(both("-1:30"), ("int -90", "str"))
        self.assertEqual(both("190:20:30.15"), ("float 685230.15", "str"))
        self.assertEqual(both("0:30.5"), ("float 30.5", "str"))
        self.assertEqual(both("1:60"), ("str", "str"))
        self.assertEqual(both("01:30"), ("str", "str"))

    def test_exponent_floats(self):
        for text in ["1e3", "1E3", "1e+3", "1.0e3"]:
            self.assertEqual(both(text), ("str", "float 1000.0"), text)
        self.assertEqual(both("1234e5"), ("str", "float 123400000.0"))
        self.assertEqual(both("1234e56"), ("str", "float 1.234e+59"))
        self.assertEqual(both("1.0e+3"), ("float 1000.0", "float 1000.0"))
        self.assertEqual(both("1.0e-3"), ("float 0.001", "float 0.001"))
        self.assertEqual(both("12e"), ("str", "str"))

    def test_dot_forms(self):
        self.assertEqual(both("-.5"), ("float -0.5", "float -0.5"))
        self.assertEqual(both(".5"), ("float 0.5", "float 0.5"))
        self.assertEqual(both("0."), ("float 0.0", "float 0.0"))
        self.assertEqual(both("-0.0"), ("float -0.0", "float -0.0"))
        self.assertEqual(both("3.10"), ("float 3.1", "float 3.1"))
        self.assertEqual(both("1_000.5"), ("float 1000.5", "str"))
        self.assertEqual(both("."), ("float ?", "str"))
        self.assertEqual(both("0.1.0"), ("float ?", "str"))
        self.assertEqual(both("1.2.3"), ("float ?", "str"))
        self.assertEqual(both(".e+3"), ("float ?", "str"))

    def test_inf_nan(self):
        self.assertEqual(both(".inf"), ("float inf", "float inf"))
        self.assertEqual(both("-.Inf"), ("float -inf", "float -inf"))
        self.assertEqual(both("+.INF"), ("float inf", "float inf"))
        self.assertEqual(both(".NaN"), ("float nan", "float nan"))
        self.assertEqual(both(".NAN"), ("float nan", "float nan"))
        self.assertEqual(both("-.nan"), ("str", "str"))
        self.assertEqual(both(".iNF"), ("str", "str"))

    def test_unknown_int_values(self):
        self.assertEqual(both("0b_"), ("int ?", "str"))
        self.assertEqual(both("0x_"), ("int ?", "str"))
        self.assertEqual(both("0b"), ("str", "str"))

    def test_timestamps(self):
        self.assertEqual(both("2001-12-14"), ("timestamp", "str"))
        self.assertEqual(both("2001-12-14 21:59:43.10 -5"), ("str", "str"))
        self.assertEqual(both("2001-12-14 21:59:43.10Z"), ("timestamp", "str"))
        self.assertEqual(both("2001-12-14 21:59:43.10 Z"), ("timestamp", "str"))
        self.assertEqual(both("2001-12-14t21:59:43.10-05:00"), ("timestamp", "str"))
        self.assertEqual(both("2001-12-14T21:59:43Z"), ("timestamp", "str"))
        self.assertEqual(both("2001-1-4 1:59:43"), ("timestamp", "str"))
        self.assertEqual(both("2001-13-45"), ("timestamp", "str"))
        self.assertEqual(both("2001-1-4"), ("str", "str"))

    def test_merge_value_and_strings(self):
        self.assertEqual(both("<<"), ("merge", "str"))
        self.assertEqual(both("="), ("value", "str"))
        for text in ["1,000", "0xG", "hello", "+", "-", "1.0.0-rc1", "\u0661"]:
            self.assertEqual(both(text), ("str", "str"), text)
        self.assertEqual(both("+1"), ("int 1", "int 1"))
        self.assertEqual(both("-0"), ("int 0", "int 0"))

    def test_pinned_vectors_match_resolvers(self):
        self.assertEqual(len(VECTORS), 65)
        self.assertEqual(
            [s[0] for s in SETUPS], ["pyyaml", "ruamel", "ruamel-1.1", "js-yaml", "yaml", "yaml-1.1"]
        )
        for text, yaml11, core12, measured in VECTORS:
            self.assertEqual((resolve_yaml11(text), resolve_core12(text)), (yaml11, core12), text)
            self.assertEqual(len(measured), 6, text)


class ReaderTests(unittest.TestCase):
    def test_mapping_and_sequence_lines(self):
        text = "a: 1\nb:\n  c: x y\n  d:\nlist:\n  - one\n  -   two\n  - k: v\n    k2: w\n  -\n  - - inner\n"
        self.assertEqual(
            items(text),
            [
                (1, "key", "a"),
                (1, "value", "1"),
                (2, "key", "b"),
                (3, "key", "c"),
                (3, "value", "x y"),
                (4, "key", "d"),
                (5, "key", "list"),
                (6, "value", "one"),
                (7, "value", "two"),
                (8, "key", "k"),
                (8, "value", "v"),
                (9, "key", "k2"),
                (9, "value", "w"),
                (11, "value", "inner"),
            ],
        )

    def test_comments_and_blank_lines(self):
        text = "# top\n\n   \na: 1 # note\nb: x#y\nc: # empty\n- # empty item\nurl: http://x:80/p\n"
        self.assertEqual(
            items(text),
            [
                (4, "key", "a"),
                (4, "value", "1"),
                (5, "key", "b"),
                (5, "value", "x#y"),
                (6, "key", "c"),
                (8, "key", "url"),
                (8, "value", "http://x:80/p"),
            ],
        )

    def test_flow_list_and_map(self):
        text = "a: [GB, NO , 1e3]\nb: {x: 1, y : on}\nc: []\nd: {}\n- [p, q]\ne: [a:b]\n"
        self.assertEqual(
            items(text),
            [
                (1, "key", "a"),
                (1, "value", "GB"),
                (1, "value", "NO"),
                (1, "value", "1e3"),
                (2, "key", "b"),
                (2, "key", "x"),
                (2, "value", "1"),
                (2, "key", "y"),
                (2, "value", "on"),
                (3, "key", "c"),
                (4, "key", "d"),
                (5, "value", "p"),
                (5, "value", "q"),
                (6, "key", "e"),
                (6, "value", "a:b"),
            ],
        )

    def test_bad_flow_items(self):
        reasons = {
            "a: [x, [y]]\n": "a flow collection with nested, quoted or commented items",
            "a: [x, 'y']\n": "a flow collection with nested, quoted or commented items",
            "a: [x #c]\n": "a flow collection with nested, quoted or commented items",
            "a: [x, , y]\n": "a flow item that is not a plain scalar",
            "a: [x, y,]\n": "a flow item that is not a plain scalar",
            "a: [x: 1]\n": "a flow item that is not a plain scalar",
            "a: [&x y]\n": "a flow item that is not a plain scalar",
            "a: {x}\n": "a flow map item that is not key: value",
            "a: {x:1}\n": "a flow map item that is not key: value",
            "a: {x: }\n": "a flow map item that is not key: value",
            "a: {x: 1: 2}\n": "a flow map item that is not key: value",
            "a: [x] y\n": "text after a flow collection",
        }
        for text, reason in reasons.items():
            self.assertEqual(items(text), [(1, "key", "a"), (1, 1, reason)], text)

    def test_quoted_scalars(self):
        text = "a: \"x # y\"\nb: 'it''s'\n- \"q\"\n\"on\": [push]\n'no': 1\nc: \"esc \\\" q\" # c\n"
        self.assertEqual(
            items(text),
            [
                (1, "key", "a"),
                (2, "key", "b"),
                (4, "value", "push"),
                (5, "value", "1"),
                (6, "key", "c"),
            ],
        )
        self.assertEqual(items('"alone"\n'), [(1, 1, "a line that is not a key: value or - item line")])
        self.assertEqual(items('a: "x" y\n'), [(1, "key", "a"), (1, 1, "text after a quoted scalar")])
        self.assertEqual(items('"k" x\n'), [(1, 1, "text after a quoted scalar")])

    def test_anchor_alias_tag(self):
        text = "a: &x\n  b: 1\nc: *x\nd: !!str 010\ne: &y 5\n&k f: 1\n"
        self.assertEqual(
            items(text),
            [
                (1, "key", "a"),
                (1, 1, "an anchor"),
                (2, "key", "b"),
                (2, "value", "1"),
                (3, "key", "c"),
                (3, 3, "an alias"),
                (4, "key", "d"),
                (4, 4, "a tag"),
                (5, "key", "e"),
                (5, 5, "an anchor"),
                (6, 6, "an anchor"),
            ],
        )

    def test_block_scalar_consumes_body(self):
        text = "a: |\n  010\n\n  b: no\nc: >-\n  x\nd: 1\n- |\n  y\n"
        self.assertEqual(
            items(text),
            [
                (1, "key", "a"),
                (1, 4, "a block scalar"),
                (5, "key", "c"),
                (5, 6, "a block scalar"),
                (7, "key", "d"),
                (7, "value", "1"),
                (8, 9, "a block scalar"),
            ],
        )

    def test_multi_line_scalars(self):
        text = "a: one\n  two\nb: 1\n- x\n  y\n- k: v\n  k2: w\nc: \"open\n  close\"\nd: [p,\n  q]\ne: 2\n"
        self.assertEqual(
            items(text),
            [
                (1, "key", "a"),
                (1, 2, "a plain scalar that continues on the next line"),
                (3, "key", "b"),
                (3, "value", "1"),
                (4, 5, "a plain scalar that continues on the next line"),
                (6, "key", "k"),
                (6, "value", "v"),
                (7, "key", "k2"),
                (7, "value", "w"),
                (8, "key", "c"),
                (8, 9, "a quoted scalar that continues on the next line"),
                (10, "key", "d"),
                (10, 11, "a flow collection that continues on the next line"),
                (12, "key", "e"),
                (12, "value", "2"),
            ],
        )
        self.assertEqual(items("a: x\n  # c\n  y\n")[1:], [(1, "value", "x"), (3, 3, "a line that is not a key: value or - item line")])

    def test_document_markers_and_directives(self):
        self.assertEqual(items("---\na: 1\n"), [(2, "key", "a"), (2, "value", "1")])
        self.assertEqual(items("--- # c\na: 1\n"), [(2, "key", "a"), (2, "value", "1")])
        rest = "a document marker; the rest of the file is not read"
        self.assertEqual(items("a: 1\n---\nb: 2\n"), [(1, "key", "a"), (1, "value", "1"), (2, 3, rest)])
        self.assertEqual(items("a: 1\n...\n"), [(1, "key", "a"), (1, "value", "1"), (2, 2, rest)])
        self.assertEqual(items("--- x\n"), [(1, 1, rest)])
        self.assertEqual(items("%YAML 1.1\n---\na: on\n")[0], (1, 1, "a directive"))
        self.assertEqual(items("%YAML 1.1\n---\na: on\n")[1:], [(3, "key", "a"), (3, "value", "on")])

    def test_tab_and_control_characters(self):
        self.assertEqual(items("a:\t1\nb: 2\n")[0], (1, 1, "a tab character"))
        self.assertEqual(items("a: x\x00y\n"), [(1, 1, "a control character")])
        self.assertEqual(items("a: x\ry\n"), [(1, 1, "a control character")])
        self.assertEqual(items("a: x\x7f\n"), [(1, 1, "a control character")])
        self.assertEqual(items("a: x\u2028\n"), [(1, 1, "a control character")])
        self.assertEqual(items("a: caf\u00e9\n"), [(1, "key", "a"), (1, "value", "caf\u00e9")])

    def test_not_entry_and_indicator_lines(self):
        not_entry = "a line that is not a key: value or - item line"
        self.assertEqual(items("plain\n"), [(1, 1, not_entry)])
        self.assertEqual(items("key:value\n"), [(1, 1, not_entry)])
        self.assertEqual(items("[a]: b\n"), [(1, 1, not_entry)])
        self.assertEqual(items("? a\n"), [(1, 1, not_entry)])
        self.assertEqual(items("? a: b\n"), [(1, 1, "a scalar that starts with an indicator")])
        self.assertEqual(items("@x: 1\n"), [(1, 1, "a reserved indicator")])
        self.assertEqual(items("a: - b\n"), [(1, "key", "a"), (1, 1, "a nested collection on the same line")])
        self.assertEqual(items("a: b: c\n"), [(1, "key", "a"), (1, 1, "a colon and space inside a plain value")])
        self.assertEqual(items("a: `x`\n"), [(1, "key", "a"), (1, 1, "a reserved indicator")])
        self.assertEqual(items("a: %x\n"), [(1, "key", "a"), (1, 1, "a reserved indicator")])
        self.assertEqual(items("- -1\n"), [(1, "value", "-1")])
        self.assertEqual(items("a: x\n- y\n"), [(1, "key", "a"), (1, "value", "x"), (2, "value", "y")])

    def test_long_scalar(self):
        self.assertEqual(items("a: " + "7" * 1000 + "\n")[1], (1, "value", "7" * 1000))
        self.assertEqual(
            items("a: " + "7" * 1001 + "\n")[1], (1, 1, "a plain scalar longer than 1000 characters")
        )

    def test_crlf_bom_and_decode(self):
        self.assertEqual(items(decode(b"\xef\xbb\xbfa: on\r\nb: 1\r\n")), [(1, "key", "a"), (1, "value", "on"), (2, "key", "b"), (2, "value", "1")])
        self.assertEqual(items(decode(b"a: 1")), [(1, "key", "a"), (1, "value", "1")])
        self.assertEqual(decode(b"x" * 1_000_000), "x" * 1_000_000)
        for data, message in [(b"x" * 1_000_001, "larger than 1000000 bytes"), (b"a: \xff\n", "not UTF-8")]:
            with self.assertRaises(InputError) as caught:
                decode(data)
            self.assertEqual(caught.exception.message, message)
        self.assertIsInstance(read_text("a: |\n")[1], Skipped)


class ChecksTests(unittest.TestCase):
    def test_resolve_findings(self):
        report = check_items(read_text("a: no\nb: 3\nc: 1.2.3\n"))
        self.assertEqual(
            [(f.line, f.check, f.severity, f.message) for f in report.findings],
            [
                (1, "differs", "error", '"no" is bool false under YAML 1.1 but str under YAML 1.2 core'),
                (2, "same", "info", '"3" is int 3 under both'),
                (
                    3,
                    "differs",
                    "warning",
                    '"1.2.3" is float ? under YAML 1.1 but str under YAML 1.2 core '
                    "(the pattern matches but the text does not spell one value)",
                ),
            ],
        )
        self.assertTrue(report.has_error)
        self.assertEqual(
            [(r.line, r.role, r.text, r.yaml11, r.core12) for r in report.rows],
            [
                (1, "key", "a", "str", "str"),
                (1, "value", "no", "bool false", "str"),
                (2, "key", "b", "str", "str"),
                (2, "value", "3", "int 3", "int 3"),
                (3, "key", "c", "str", "str"),
                (3, "value", "1.2.3", "float ?", "str"),
            ],
        )

    def test_key_resolves(self):
        text = "on: [push]\nno: 1\ny: 2\nnull: 3\n010: x\n<<: 4\ntrue: 5\n\"off\": 6\nname: 7\n"
        report = check_items(read_text(text))
        keys = [(f.line, f.message) for f in report.findings if f.check == "key-resolves"]
        self.assertEqual(
            keys,
            [
                (1, 'key "on" is bool true under YAML 1.1 and str under YAML 1.2 core; quote it to keep it text'),
                (2, 'key "no" is bool false under YAML 1.1 and str under YAML 1.2 core; quote it to keep it text'),
                (3, 'key "y" is bool true under YAML 1.1 and str under YAML 1.2 core; quote it to keep it text'),
                (4, 'key "null" is null under YAML 1.1 and null under YAML 1.2 core; quote it to keep it text'),
                (5, 'key "010" is int 8 under YAML 1.1 and int 10 under YAML 1.2 core; quote it to keep it text'),
                (6, 'key "<<" is merge under YAML 1.1 and str under YAML 1.2 core; quote it to keep it text'),
                (7, 'key "true" is bool true under YAML 1.1 and bool true under YAML 1.2 core; quote it to keep it text'),
            ],
        )
        self.assertTrue(all(f.severity == "warning" for f in report.findings if f.check == "key-resolves"))
        self.assertFalse(check_items(read_text("on: x\n")).has_error)

    def test_flow_items_use_resolve(self):
        self.assertEqual(
            findings("c: [NO, SE, FI]\n"),
            [(1, "differs", "error"), (1, "same", "info"), (1, "same", "info")],
        )
        self.assertEqual(
            findings("m: {on: off}\n"),
            [(1, "key-resolves", "warning"), (1, "differs", "error")],
        )

    def test_lossy(self):
        self.assertEqual(lossy_reasons("3.10"), ["a trailing zero after the dot"])
        self.assertEqual(lossy_reasons("1.0e3"), ["a trailing zero after the dot", "an exponent"])
        self.assertEqual(lossy_reasons("0123"), ["a leading zero"])
        self.assertEqual(lossy_reasons("1234e56"), ["an exponent"])
        self.assertEqual(lossy_reasons("0.5"), [])
        self.assertEqual(lossy_reasons("0"), [])
        self.assertEqual(lossy_reasons("1_2e3"), ["an exponent"])
        self.assertEqual(findings("k: 1_2e3\n"), [(1, "same", "info")])
        report = check_items(read_text("a: 3.10\nb: 0123\nc: 1234e56\nd: 1.0\ne: 1.2.0\nf: 08\ng: 0.5\n"))
        self.assertEqual(
            [(f.line, f.message) for f in report.findings if f.check == "lossy"],
            [
                (1, '"3.10" is a number under both rule books and will not print back as written (a trailing zero after the dot); quote it if it is text'),
                (2, '"0123" is a number under both rule books and will not print back as written (a leading zero); quote it if it is text'),
                (3, '"1234e56" is a number under YAML 1.2 core and will not print back as written (an exponent); quote it if it is text'),
                (4, '"1.0" is a number under both rule books and will not print back as written (a trailing zero after the dot); quote it if it is text'),
                (6, '"08" is a number under YAML 1.2 core and will not print back as written (a leading zero); quote it if it is text'),
            ],
        )
        self.assertEqual(findings("k: [3.10]\n"), [(1, "same", "info"), (1, "lossy", "warning")])
        self.assertEqual(findings("3.10: x\n"), [(1, "key-resolves", "warning"), (1, "same", "info")])

    def test_not_read_findings(self):
        report = check_items(read_text("a: |\n  x\n  y\nb: &z 1\n"))
        self.assertEqual(
            [(f.line, f.check, f.severity, f.message) for f in report.findings],
            [
                (1, "not-read", "warning", "not read: a block scalar (lines 1-3)"),
                (4, "not-read", "warning", "not read: an anchor"),
            ],
        )
        self.assertFalse(report.has_error)


class CliTests(unittest.TestCase):
    def test_exit_codes(self):
        self.assertEqual(run(["ok.yaml"], {"ok.yaml": b"a: x\n"})[0], 0)
        self.assertEqual(run(["w.yaml"], {"w.yaml": b"on: x\nv: 3.10\n"})[0], 0)
        self.assertEqual(run(["e.yaml"], {"e.yaml": b"a: no\n"})[0], 1)
        self.assertEqual(run(["ok.yaml", "e.yaml"], {"ok.yaml": b"a: x\n", "e.yaml": b"a: no\n"})[0], 1)
        self.assertEqual(run(["e.yaml", "bad.yaml"], {"e.yaml": b"a: no\n", "bad.yaml": b"\xff"})[0], 2)

    def test_input_errors(self):
        code, out, err = run(
            ["missing.yaml", "bad.yaml", "big.yaml", "ok.yaml"],
            {"bad.yaml": b"a: \xc3\n", "big.yaml": b"a" * 1_000_001, "ok.yaml": b"a: x\n"},
        )
        self.assertEqual(code, 2)
        self.assertEqual(
            err,
            "missing.yaml: input error: cannot read file\n"
            "bad.yaml: input error: not UTF-8\n"
            "big.yaml: input error: larger than 1000000 bytes\n",
        )
        self.assertTrue(out.startswith("ok.yaml:1 same info"))
        self.assertTrue(out.endswith(FOOTER + "\n"))

    def test_usage_errors(self):
        for argv in [[], ["--json"], ["-x", "a.yaml"], ["--json", "--json", "a.yaml"], ["--table", "a.yaml"], ["--table", "--table"], ["-"]]:
            code, out, err = run(argv, {"a.yaml": b"a: x\n"})
            self.assertEqual((code, out, err), (2, "", USAGE + "\n"), argv)

    def test_text_output(self):
        code, out, err = run(["f.yaml"], {"f.yaml": b"on: [no]\nb: |\n  x\n"})
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        self.assertEqual(
            out,
            "f.yaml:1 key-resolves warning: key \"on\" is bool true under YAML 1.1 and str under YAML 1.2 core; quote it to keep it text\n"
            "f.yaml:1 differs error: \"no\" is bool false under YAML 1.1 but str under YAML 1.2 core\n"
            "f.yaml:2 not-read warning: not read: a block scalar (lines 2-3)\n"
            "f.yaml table\n"
            "line\trole\ttext\tyaml11\tcore12\n"
            "1\tkey\t\"on\"\tbool true\tstr\n"
            "1\tvalue\t\"no\"\tbool false\tstr\n"
            "2\tkey\t\"b\"\tstr\tstr\n" + FOOTER + "\n",
        )

    def test_json_output(self):
        code, out, err = run(["--json", "f.yaml"], {"f.yaml": b"a: 010\n"})
        self.assertEqual(code, 1)
        self.assertEqual(
            json.loads(out),
            {
                "files": [
                    {
                        "file": "f.yaml",
                        "findings": [
                            {
                                "line": 1,
                                "check": "differs",
                                "severity": "error",
                                "message": '"010" is int 8 under YAML 1.1 but int 10 under YAML 1.2 core',
                            },
                            {
                                "line": 1,
                                "check": "lossy",
                                "severity": "warning",
                                "message": '"010" is a number under both rule books and will not print back as written (a leading zero); quote it if it is text',
                            },
                        ],
                        "rows": [
                            {"line": 1, "role": "key", "text": "a", "yaml11": "str", "core12": "str"},
                            {"line": 1, "role": "value", "text": "010", "yaml11": "int 8", "core12": "int 10"},
                        ],
                    }
                ],
                "note": FOOTER,
            },
        )

    def test_table(self):
        code, out, err = run(["--table"], {})
        self.assertEqual((code, err), (0, ""))
        lines = out.splitlines()
        self.assertEqual(lines[7], "text\tyaml11\tcore12\tpyyaml\truamel\truamel-1.1\tjs-yaml\tyaml\tyaml-1.1")
        self.assertEqual(lines[8], '"yes"\tbool true\tstr\tbool true\tstr\tbool true\tstr\tstr\tbool true')
        self.assertEqual(len([line for line in lines if line.startswith("deviation info: ")]), len(deviations()))
        code, out, err = run(["--table", "--json"], {})
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(len(data["vectors"]), 65)
        self.assertEqual(data["vectors"][0]["measured"]["pyyaml"], "bool true")

    def test_deviations(self):
        self.assertEqual(
            [(d["setup"], d["text"], d["measured"], d["spec"]) for d in deviations()],
            [
                ("pyyaml", "y", "str", "bool true"),
                ("pyyaml", "n", "str", "bool false"),
                ("pyyaml", "Y", "str", "bool true"),
                ("pyyaml", "N", "str", "bool false"),
                ("yaml-1.1", "08", "int 8", "str"),
                ("ruamel", "0b101", "int 5", "str"),
                ("ruamel", "1_000", "int 1000", "str"),
                ("ruamel", "0x1F_FF", "int 8191", "str"),
                ("ruamel-1.1", "1e3", "float 1000.0", "str"),
                ("yaml-1.1", "1e3", "float 1000.0", "str"),
                ("ruamel-1.1", "1E3", "float 1000.0", "str"),
                ("yaml-1.1", "1E3", "float 1000.0", "str"),
                ("ruamel-1.1", "1e+3", "float 1000.0", "str"),
                ("yaml-1.1", "1e+3", "float 1000.0", "str"),
                ("ruamel-1.1", "1.0e3", "float 1000.0", "str"),
                ("yaml-1.1", "1.0e3", "float 1000.0", "str"),
                ("ruamel-1.1", "1234e5", "float 123400000.0", "str"),
                ("yaml-1.1", "1234e5", "float 123400000.0", "str"),
                ("pyyaml", "-.5", "str", "float -0.5"),
                ("ruamel-1.1", "-.5", "str", "float -0.5"),
                ("pyyaml", ".", "str", "float ?"),
                ("ruamel-1.1", ".", "str", "float ?"),
                ("yaml-1.1", ".", "float nan", "float ?"),
                ("ruamel-1.1", "1234e56", "float 1.234e+59", "str"),
                ("yaml-1.1", "1234e56", "float 1.234e+59", "str"),
                ("ruamel", "1_000.5", "float 1000.5", "str"),
                ("pyyaml", "0.1.0", "str", "float ?"),
                ("ruamel-1.1", "0.1.0", "str", "float ?"),
                ("yaml-1.1", "0.1.0", "str", "float ?"),
                ("pyyaml", "1.2.3", "str", "float ?"),
                ("ruamel-1.1", "1.2.3", "str", "float ?"),
                ("yaml-1.1", "1.2.3", "str", "float ?"),
                ("ruamel", "2001-12-14", "timestamp", "str"),
                ("pyyaml", "2001-12-14 21:59:43.10 -5", "timestamp", "str"),
                ("ruamel", "2001-12-14 21:59:43.10 -5", "timestamp", "str"),
                ("ruamel-1.1", "2001-12-14 21:59:43.10 -5", "timestamp", "str"),
                ("yaml-1.1", "2001-12-14 21:59:43.10 -5", "timestamp", "str"),
                ("ruamel", "2001-12-14t21:59:43.10-05:00", "timestamp", "str"),
                ("pyyaml", "2001-13-45", "error", "timestamp"),
                ("ruamel", "2001-13-45", "error", "str"),
                ("ruamel-1.1", "2001-13-45", "error", "timestamp"),
                ("pyyaml", "<<", "error", "merge"),
                ("ruamel", "<<", "error", "str"),
                ("ruamel-1.1", "<<", "error", "merge"),
                ("yaml-1.1", "<<", "str", "merge"),
                ("pyyaml", "=", "error", "value"),
                ("ruamel", "=", "error", "str"),
                ("ruamel-1.1", "=", "error", "value"),
                ("yaml-1.1", "=", "str", "value"),
            ],
        )

if __name__ == "__main__":
    unittest.main()
