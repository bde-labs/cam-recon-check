import json
import sys
from decimal import Decimal
from typing import Callable, List, NamedTuple, Optional, TextIO, Tuple

from .load import load_case
from .model import MAX_FILE_BYTES, Finding, InputError, money
from .rules import check_case

USAGE = "expected [--json] FILE..."
Reader = Callable[[str], bytes]
NL = chr(10)


class Options(NamedTuple):
    as_json: bool
    files: List[str]


def read_file(path: str) -> bytes:
    try:
        with open(path, "rb") as handle:
            return handle.read(MAX_FILE_BYTES + 1)
    except OSError:
        raise InputError("cannot read the file")


def parse_args(argv: List[str]) -> Options:
    as_json = False
    files: List[str] = []
    for arg in argv:
        if arg == "--json" and not as_json:
            as_json = True
        elif arg.startswith("--"):
            raise InputError(USAGE)
        else:
            files.append(arg)
    if not files:
        raise InputError(USAGE)
    return Options(as_json, files)


def decode(raw: bytes) -> str:
    if len(raw) > MAX_FILE_BYTES:
        raise InputError("the file is over %d bytes" % MAX_FILE_BYTES)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("the file is not valid UTF-8")
    text = text[1:] if text.startswith(chr(0xFEFF)) else text
    if text.strip() == "":
        raise InputError("the file is empty")
    return text


def main(argv: List[str], out: Optional[TextIO] = None, err: Optional[TextIO] = None, reader: Reader = read_file) -> int:
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    current = ""
    found: List[Finding] = []
    charges: List[Tuple[str, int, Decimal]] = []
    count = 0
    try:
        options = parse_args(argv)
        for path in options.files:
            current = path
            rows, computed = check_case(load_case(decode(reader(path))))
            count += len(computed)
            found.extend(Finding(path, w, c, s, m) for w, c, s, m in rows)
            charges.extend((path, item.year, item.charge) for item in computed)
    except InputError as problem:
        err.write("error: %s%s%s" % (current + ": " if current else "", problem, NL))
        return 2
    errors = sum(1 for f in found if f.severity == "error")
    line = "files: %d, years: %d, errors: %d" % (len(options.files), count, errors)
    if options.as_json:
        rows_out = [{"file": f.file, "where": f.where, "check": f.check, "severity": f.severity, "message": f.message} for f in found]
        charge_out = [{"file": p, "year": y, "charge": money(c)} for p, y, c in charges]
        out.write(json.dumps({"summary": line, "findings": rows_out, "charges": charge_out}, indent=2) + NL)
    else:
        text = "".join("%s:%s %s %s: %s" % (f.file, f.where, f.check, f.severity, f.message) + NL for f in found)
        text += "".join("%s:%d charge: %s" % (p, y, money(c)) + NL for p, y, c in charges)
        out.write(text + line + NL)
    return 1 if errors else 0


def main_cli() -> int:
    return main(sys.argv[1:])
