#!/usr/bin/env python3
"""Summarize dyld bind imports by linked framework without dumping symbols."""
from __future__ import annotations

import argparse
import collections
import subprocess
import sys

DEFAULT_FRAMEWORKS = (
    "AlarmKit",
    "DeclaredAgeRange",
    "FoundationModels",
    "ManagedApp",
    "PaperKit",
    "Speech",
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", help="Mach-O binary or framework executable")
    parser.add_argument(
        "--framework", action="append", dest="frameworks",
        help="Framework basename to count (repeatable); defaults to the six triage targets",
    )
    parser.add_argument(
        "--show-symbols", action="store_true",
        help="Print imported symbol names (may disclose proprietary implementation metadata)",
    )
    parser.add_argument("--all-imports", action="store_true", help="Include strong imports, not only weak imports")
    parser.add_argument("--objdump", default="llvm-objdump", help="Path to llvm-objdump")
    args = parser.parse_args()

    command = [args.objdump, "--macho", "--dyld-info", args.binary]
    try:
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    except OSError as exc:
        print(f"could not start llvm-objdump: {exc}", file=sys.stderr)
        return 2

    wanted = set(args.frameworks or DEFAULT_FRAMEWORKS)
    symbols: dict[str, set[str]] = {name: set() for name in wanted}
    records = collections.Counter()
    assert proc.stdout is not None
    for line in proc.stdout:
        fields = line.split()
        if "bind" not in fields:
            continue
        if not args.all_imports and not ("(weak" in fields and "import)" in fields):
            continue
        bind_index = fields.index("bind")
        tail = fields[bind_index + 1 :]
        if len(tail) < 3:
            continue
        framework = tail[1]
        if framework not in wanted:
            continue
        symbol = tail[2]
        records[framework] += 1
        symbols[framework].add(symbol)

    stderr = proc.stderr.read() if proc.stderr else ""
    code = proc.wait()
    if code:
        print(stderr.strip() or f"llvm-objdump exited with status {code}", file=sys.stderr)
        return code

    print("framework\tbind_records\tunique_symbol_names")
    for framework in sorted(wanted):
        print(f"{framework}\t{records[framework]}\t{len(symbols[framework])}")
        if args.show_symbols:
            for symbol in sorted(symbols[framework]):
                print(f"  {symbol}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
