# yaml-scalar-check

See every unquoted YAML value that changes meaning between YAML 1.1 and YAML 1.2 (`NO`, `010`, `12:30`) before a parser surprises you.

[![Checks](https://github.com/bde-labs/yaml-scalar-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/yaml-scalar-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

An offline checker that reads a **made-up** YAML settings file and shows, for every unquoted key and value, what it becomes under two rule books: the YAML 1.1 type pages (https://yaml.org/type/, 2005 working drafts) and the YAML 1.2 core schema (YAML 1.2.2, section 10.3.2, https://yaml.org/spec/1.2.2/). It flags every place where the two disagree, such as `no` (false or text), `010` (8 or 10), `12:30` (750 or text) and `2001-12-14` (a timestamp or text).

**Engineering demo on made-up files.** It reads a small subset of YAML (below). It resolves text by the rules of each rule book; it does not say what any one tool or service does. The measured parser table is from one day and six parser setups.

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing
uvx --from git+https://github.com/bde-labs/yaml-scalar-check yaml-scalar-check FILE.yaml

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/yaml-scalar-check
yaml-scalar-check FILE.yaml

# Or clone the repository and run the module on the bundled synthetic samples
git clone https://github.com/bde-labs/yaml-scalar-check.git && cd yaml-scalar-check
python3 -B -m yaml_scalar_check samples/clean.yaml samples/ci-settings.yaml
bash check
```

Output of `python3 -B -m yaml_scalar_check samples/countries.yaml` (exit code 1):

```text
samples/countries.yaml:2 same info: "GB" is str under both
samples/countries.yaml:2 differs error: "NO" is bool false under YAML 1.1 but str under YAML 1.2 core
samples/countries.yaml:2 same info: "SE" is str under both
samples/countries.yaml:2 same info: "FI" is str under both
samples/countries.yaml table
line	role	text	yaml11	core12
2	key	"ship_to"	str	str
2	value	"GB"	str	str
2	value	"NO"	bool false	str
2	value	"SE"	str	str
2	value	"FI"	str	str
3	key	"default"	str	str
not read by design: quoted scalars (always text), anchors, aliases, tags, block scalars, multi-line scalars, nested or multi-line flow collections, directives and further documents; results follow the YAML 1.1 type pages and the YAML 1.2.2 core schema, not any one tool
```

## Run

    python3 -B -m yaml_scalar_check [--json] FILE.yaml...
    python3 -B -m yaml_scalar_check [--json] --table

Standard library only. No network, no file writes, no YAML library.

Exit 0 when no finding is an `error`, 1 when any finding is an `error`, 2 for an unreadable file, a file that is not UTF-8 or is larger than 1,000,000 bytes, or a usage error.

## Output

One line per finding, `<file>:<line> <check> <severity>: <message>`, then a table with one row per plain key and value: `line`, `role` (`key` or `value`), `text` (JSON-quoted), `yaml11`, `core12`. A result is one of `null`, `bool true`, `bool false`, `int <n>`, `float <n>`, `timestamp`, `merge`, `value` or `str`. `int ?` and `float ?` mean the rule book's pattern matches but the text does not spell one value (for example `1.2.3`, which the YAML 1.1 float pattern matches).

| check | severity | when |
|---|---|---|
| `differs` | error | a value resolves differently under the two rule books (type, or value as for `010`) |
| `differs` | warning | the same, but one side is `int ?` or `float ?` |
| `same` | info | a value resolves the same under both |
| `key-resolves` | warning | a plain key is not text under one or both rule books (`on`, `no`, `y`, `null`, `010`, `<<`) |
| `lossy` | warning | a value that is a number under a rule book and has a trailing zero after the dot (`3.10`), a leading zero (`0123`) or an exponent (`1234e56`); quote it if it is text |
| `not-read` | warning | a part of the file outside the subset, with its lines |

`--table` prints the pinned table of 65 one-line documents `k: <scalar>`: the result under each rule book and the result measured on 2026-12-04 in six parser setups (PyYAML 6.0.4 `safe_load`; ruamel.yaml 0.19.1 `YAML(typ='safe')` with and without `version (1, 1)`; js-yaml 5.5.0 `load`; yaml 2.9.1 `parseDocument` with and without `version: '1.1'`), then one `deviation info` line for each place a setup differs from its own rule book. The table is data; the tool does not run any parser.

## What it reads

- `key: value` lines (any indent), `- value` and `- key: value` lines, and `key:` with an empty value.
- One-line flow lists `[a, b]` and flow maps `{a: b}` whose items are plain scalars.
- `#` comments, blank lines, one `---` before any content, and CRLF line ends.
- Quoted scalars are always text: they are skipped and never flagged.

Everything else is listed as `not-read` with its line numbers and never guessed at: anchors, aliases, tags, block scalars (`|`, `>`), multi-line plain, quoted and flow scalars, nested or quoted flow items, directives, tabs, control characters, a second document, and any other line that is not `key: value` or `- item`. The tool does not check that the file is valid YAML.

## Choices this tool makes

- The patterns are copied from the two specifications, not from any parser. Where a specification's own example does not match its pattern, the pattern wins: the YAML 1.1 timestamp pattern allows a space only before `Z`, so `2001-12-14 21:59:43.10 -5` is text under the pattern although the page shows it as an example.
- The YAML 1.1 float pattern `[-+]?([0-9][0-9_]*)?\.[0-9.]*([eE][-+][0-9]+)?` matches `.`, `1.2.3` and `0.1.0`; these give `float ?` and a `differs` warning, not an error. The measured setups give text for all three, except yaml 2.9.1 in 1.1 mode, which gives NaN for `.`.
- Keys get only the `key-resolves` check. Values get `differs` or `same`, then `lossy`.
- The `lossy` rule is this tool's own convention, not a rule of either specification.
- A plain scalar longer than 1000 characters is not read.

## Not checked

Which rule book a given program or service uses, other parsers (Go, Ruby, Rust, libyaml), duplicate keys, indentation, style, and whether the file is valid YAML.

## Contributing

Bug reports, false positives and new synthetic sample files are welcome. Open an issue at
https://github.com/bde-labs/yaml-scalar-check/issues or start a thread at
https://github.com/bde-labs/yaml-scalar-check/discussions. Run `bash check` before you send a pull request.
