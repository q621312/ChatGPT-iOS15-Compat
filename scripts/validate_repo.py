#!/usr/bin/env python3
"""Lightweight checks for the public compatibility research repository."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = [
    "README.md", "docs/PROJECT_PLAN.md", "docs/IOS_API_COMPATIBILITY.md",
    "docs/TEST_MATRIX.md", "scripts/inspect_macho.py",
    "scripts/inspect_dyld_imports.py", "scripts/report_linkage.py",
    "scripts/audit_initializers.py", "scripts/audit_startup_metadata.py",
    "scripts/audit_objc_load_methods.py", "scripts/disassemble_macho_functions.py",
    "tests/test_inspect_macho.py",
    "analysis/reports/STARTUP_METADATA_AUDIT.md",
    "analysis/reports/OBJC_LOAD_AUDIT.md",
]
FORBIDDEN_SUFFIXES = {".ipa", ".tipa", ".mobileprovision", ".p12", ".p8"}
FORBIDDEN_NAMES = {"AuthKey", "private_key", "credentials.json"}


def main() -> int:
    missing = [name for name in REQUIRED if not (ROOT / name).is_file()]
    if missing:
        print("Missing required files:\\n" + "\\n".join(missing))
        return 1
    violations = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or ".git" in path.parts:
            continue
        if path.suffix.lower() in FORBIDDEN_SUFFIXES or path.name in FORBIDDEN_NAMES:
            violations.append(str(path.relative_to(ROOT)))
    if violations:
        print("Potentially sensitive files found:\\n" + "\\n".join(violations))
        return 1
    print("Repository structure and artifact checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
