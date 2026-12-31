#!/usr/bin/env python3
"""Build a TrollStore-oriented iOS 15.6 IPA using Encore-Lite's offline patcher.

The upstream patcher rewrites every thin arm64 Mach-O in the app bundle, but
its current helper signs the main executable and embedded compatibility
library only. This wrapper re-signs each original Mach-O with its original
entitlements plus Encore's compatibility entitlements, seals nested bundles,
and packages the result as an IPA. It fails closed on unprocessed binaries.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import struct
import subprocess
import tempfile
import zipfile

EXPECTED_GEMINI_SHA256 = "5f0f034f21adc8d381670fad20a637f17f51e13fe08ddb12aab95982a85d8114"
EXPECTED_BUNDLE_ID = "com.google.gemini"
MINIMUM_OS = (15, 6)
MH_MAGIC_64 = 0xFEEDFACF
LC_ENCRYPTION_INFO = 0x21
LC_ENCRYPTION_INFO_64 = 0x2C
LC_VERSION_MIN_IPHONEOS = 0x25
LC_BUILD_VERSION = 0x32


def run(args, **kwargs):
    subprocess.run([str(a) for a in args], check=True, **kwargs)


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_extract(ipa, destination):
    with zipfile.ZipFile(ipa) as archive:
        for member in archive.infolist():
            name = Path(member.filename)
            if name.is_absolute() or ".." in name.parts:
                raise ValueError("Unsafe path in IPA: " + member.filename)
            archive.extract(member, destination)


def find_app(payload, bundle_id):
    matches = []
    for app in payload.glob("*.app"):
        info_path = app / "Info.plist"
        if info_path.is_file():
            info = plistlib.loads(info_path.read_bytes())
            if info.get("CFBundleIdentifier") == bundle_id:
                matches.append(app)
    if len(matches) != 1:
        raise ValueError(f"Expected one {bundle_id} app bundle, found {len(matches)}")
    return matches[0]


def is_macho_file(path):
    try:
        with Path(path).open("rb") as stream:
            head = stream.read(4)
    except OSError:
        return False
    if len(head) != 4:
        return False
    magic_le = struct.unpack("<I", head)[0]
    magic_be = struct.unpack(">I", head)[0]
    return magic_le in {0xFEEDFACE, 0xFEEDFACF, 0xCAFEBABE, 0xCAFEBABF} or magic_be in {
        0xFEEDFACE, 0xFEEDFACF, 0xCAFEBABE, 0xCAFEBABF
    }


def thin_arm64_files(root, macho):
    result = []
    unsupported = []
    for base, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not (Path(base) / d).is_symlink()]
        for name in files:
            path = Path(base) / name
            if path.is_symlink() or not is_macho_file(path):
                continue
            if not macho.is_thin_arm64_macho(path):
                unsupported.append(str(path.relative_to(root)))
            else:
                result.append(path)
    if unsupported:
        raise ValueError("Unsupported non-thin/non-arm64 Mach-O files: " + ", ".join(unsupported))
    return sorted(result)


def minimum_os(path):
    data = Path(path).read_bytes()
    if len(data) < 32 or struct.unpack_from("<I", data, 0)[0] != MH_MAGIC_64:
        raise ValueError("Not a thin arm64 Mach-O: " + str(path))
    cputype = struct.unpack_from("<I", data, 4)[0]
    if cputype != 0x0100000C:
        raise ValueError(f"Mach-O is not arm64: {path}")
    ncmds = struct.unpack_from("<I", data, 16)[0]
    offset = 32
    found = []
    encrypted = []
    for _ in range(ncmds):
        command, size = struct.unpack_from("<II", data, offset)
        if size < 8 or offset + size > len(data):
            raise ValueError("Malformed Mach-O load command: " + str(path))
        if command == LC_BUILD_VERSION:
            platform, minos = struct.unpack_from("<II", data, offset + 8)
            if platform != 2:
                raise ValueError(f"Unexpected Mach-O platform {platform}: {path}")
            found.append(minos)
        elif command == LC_VERSION_MIN_IPHONEOS:
            found.append(struct.unpack_from("<I", data, offset + 8)[0])
        elif command in (LC_ENCRYPTION_INFO, LC_ENCRYPTION_INFO_64):
            cryptid = struct.unpack_from("<I", data, offset + 16)[0]
            if cryptid:
                encrypted.append(cryptid)
        offset += size
    if encrypted:
        raise ValueError(f"Mach-O remains encrypted (cryptid={encrypted}): {path}")
    if not found:
        raise ValueError("No iOS deployment target load command: " + str(path))
    return max(found)



DYLIB_LOAD_COMMANDS = {0x0C, 0x80000018, 0x8000001F, 0x80000023, 0x20}
LC_RPATH = 0x8000001C


def system_install_names(tbds):
    names = set()
    for stub in Path(tbds).rglob("*.tbd"):
        text = stub.read_text(errors="replace")
        match = re.search(r"install-name:\s*['\"]([^'\"]+)['\"]", text)
        if match:
            names.add(match.group(1))
    return names


def macho_loads(path):
    data = Path(path).read_bytes()
    if len(data) < 32 or struct.unpack_from("<I", data, 0)[0] != MH_MAGIC_64:
        raise ValueError("Not a thin arm64 Mach-O: " + str(path))
    ncmds = struct.unpack_from("<I", data, 16)[0]
    offset = 32
    loads, rpaths = [], []
    for _ in range(ncmds):
        command, size = struct.unpack_from("<II", data, offset)
        if size < 8 or offset + size > len(data):
            raise ValueError("Malformed Mach-O load command: " + str(path))
        if command in DYLIB_LOAD_COMMANDS or command == LC_RPATH:
            name_offset = struct.unpack_from("<I", data, offset + 8)[0]
            start = offset + name_offset
            end = data.index(b"\0", start, offset + size)
            value = data[start:end].decode("utf-8", "replace")
            if command == LC_RPATH:
                rpaths.append(value)
            else:
                loads.append((command == 0x80000018, value))
        offset += size
    return loads, rpaths


def executable_root_for(binary, app):
    for parent in binary.parents:
        if parent.suffix in {".app", ".appex", ".xpc"} and (parent / "Info.plist").is_file():
            return parent
    return app


def _expand_runpath(value, binary, executable_root):
    if value.startswith("@loader_path/"):
        return binary.parent / value[len("@loader_path/"):]
    if value == "@loader_path":
        return binary.parent
    if value.startswith("@executable_path/"):
        return executable_root / value[len("@executable_path/"):]
    if value == "@executable_path":
        return executable_root
    return Path(value)


def resolve_load_path(value, binary, app, rpaths, providers):
    executable_root = executable_root_for(binary, app)
    candidates = []
    if value.startswith("@loader_path/"):
        candidates.append(binary.parent / value[len("@loader_path/"):])
    elif value == "@loader_path":
        candidates.append(binary.parent)
    elif value.startswith("@executable_path/"):
        candidates.append(executable_root / value[len("@executable_path/"):])
    elif value == "@executable_path":
        candidates.append(executable_root)
    elif value.startswith("@rpath/"):
        suffix = value[len("@rpath/"):]
        for runpath in [*rpaths, "@executable_path/Frameworks", "@loader_path/Frameworks"]:
            candidates.append(_expand_runpath(runpath, binary, executable_root) / suffix)
    elif value.startswith("/"):
        if value in providers:
            return "system"
        candidates.append(app / value.lstrip("/"))
    else:
        candidates.append(binary.parent / value)
    for candidate in candidates:
        normalized = Path(os.path.normpath(str(candidate)))
        if str(normalized) in providers:
            return "system"
        try:
            if normalized.exists() and normalized.resolve().is_relative_to(app.resolve()):
                return "bundle"
        except OSError:
            pass
    return None


def validate_all_strong_loads(app, tbds, macho):
    providers = system_install_names(tbds)
    binaries = thin_arm64_files(app, macho)
    missing, weak_missing, checked = [], [], 0
    for binary in binaries:
        loads, rpaths = macho_loads(binary)
        for weak, value in loads:
            checked += 1
            if resolve_load_path(value, binary, app, rpaths, providers) is None:
                item = {"binary": str(binary.relative_to(app)), "load": value}
                (weak_missing if weak else missing).append(item)
    if missing:
        raise ValueError("Unresolved strong Mach-O loads: " + json.dumps(missing[:80], indent=1))
    return {"mach_o_count": len(binaries), "load_commands_checked": checked,
            "unresolved_weak_loads": weak_missing, "unresolved_strong_loads": missing,
            "ios15_system_provider_count": len(providers)}


def sign_all_binaries(source_app, patched_app, macho):
    originals = thin_arm64_files(source_app, macho)
    for source in originals:
        rel = source.relative_to(source_app)
        target = patched_app / rel
        if not target.is_file():
            raise ValueError("Patched Mach-O is missing: " + str(rel))
        entitlements = macho.read_entitlements(str(source))
        with tempfile.NamedTemporaryFile(suffix=".plist", delete=False) as stream:
            plist_path = Path(stream.name)
            plistlib.dump(entitlements, stream)
        try:
            run(["codesign", "--force", "--sign", "-", "--entitlements", plist_path, target])
        finally:
            plist_path.unlink(missing_ok=True)

    # Seal nested code from the deepest framework/extension outward, then the app.
    bundles = []
    for path in patched_app.rglob("*"):
        if path.is_dir() and path.suffix in {".framework", ".appex", ".app", ".xpc"}:
            bundles.append(path)
    bundles.sort(key=lambda p: len(p.parts), reverse=True)
    bundles.append(patched_app)
    for bundle in bundles:
        run(["codesign", "--force", "--sign", "-",
             "--preserve-metadata=entitlements,requirements,flags", bundle])
    run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", patched_app])
    return len(originals), len(bundles)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ipa", required=True, help="Decrypted Gemini.ipa")
    parser.add_argument("--encore-root", required=True, help="Pinned Encore-Lite source checkout")
    parser.add_argument("--tbds", required=True, help="Generated iOS 15.6 (19G71) provider declarations")
    parser.add_argument("--library", required=True, help="Built iOS 15 EncoreApps16.dylib")
    parser.add_argument("--processor-tool", required=True, help="Host tool built from Encore-Lite processor.cpp for the A9 baseline")
    parser.add_argument("--out", required=True, help="Output patched IPA")
    parser.add_argument("--expected-sha256", default=EXPECTED_GEMINI_SHA256)
    parser.add_argument("--bundle-id", default=EXPECTED_BUNDLE_ID)
    args = parser.parse_args()

    ipa = Path(args.ipa).resolve()
    encore = Path(args.encore_root).resolve()
    tbds = Path(args.tbds).resolve()
    library = Path(args.library).resolve()
    processor_tool = Path(args.processor_tool).resolve()
    out = Path(args.out).resolve()
    if not ipa.is_file() or not tbds.is_dir() or not library.is_file() or not processor_tool.is_file():
        raise SystemExit("Missing IPA, iOS 15.6 declarations, or Encore compatibility library")
    source_hash = sha256(ipa)
    if args.expected_sha256 and source_hash.lower() != args.expected_sha256.lower():
        raise SystemExit(f"Source IPA SHA256 mismatch: {source_hash}")
    patcher = encore / "scripts/patch_app_ios15.py"
    if not patcher.is_file():
        raise SystemExit("Pinned Encore-Lite patch_app_ios15.py is missing")
    import sys
    sys.path.insert(0, str(encore / "scripts"))
    import macho  # imported from the pinned Encore-Lite checkout

    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gemini-encore-ios15-") as temp:
        work = Path(temp)
        extracted = work / "source"
        extracted.mkdir()
        safe_extract(ipa, extracted)
        payload = extracted / "Payload"
        if not payload.is_dir():
            raise ValueError("IPA has no Payload directory")
        source_app = find_app(payload, args.bundle_id)
        source_info = plistlib.loads((source_app / "Info.plist").read_bytes())
        if source_info.get("CFBundleExecutable") is None:
            raise ValueError("App Info.plist has no CFBundleExecutable")

        patched_root = work / "patched"
        patch_report = work / "patch-report.json"
        run([
            sys.executable, patcher, source_app, patched_root,
            "--tbds", tbds, "--library", library, "--embed-compat",
            "--scope-bundle-id", args.bundle_id, "--signer", "codesign",
            "--report", patch_report,
        ], cwd=encore)
        patched_app = patched_root / source_app.name
        report = json.loads(patch_report.read_text())
        patch = report.get("ios15_patch", {}).get("audit", {})
        file_reports = report.get("files", [])
        if not patched_app.is_dir():
            raise ValueError("Encore patcher did not produce the app bundle")
        if any("skipped" in item for item in file_reports):
            raise ValueError("Encore skipped one or more Mach-O files")
        if any(item.get("weak_missing", 0) for item in file_reports):
            raise ValueError("Encore reported weak imports unresolved in one or more binaries")
        if patch.get("mandatory_missing") or patch.get("absent_strong_loads") or patch.get("weak_linked"):
            raise ValueError("Encore main-executable import/load audit did not pass")

        source_machos = thin_arm64_files(source_app, macho)
        if len(source_machos) != len(file_reports):
            raise ValueError(
                f"Mach-O coverage mismatch: source has {len(source_machos)}, "
                f"rewrite report has {len(file_reports)}"
            )
        load_audit = validate_all_strong_loads(patched_app, tbds, macho)
        processor_replacements = 0
        for source in source_machos:
            rel = source.relative_to(source_app)
            target = patched_app / rel
            processor_output = work / ("processor-" + hashlib.sha256(str(rel).encode()).hexdigest() + ".macho")
            result = subprocess.check_output([processor_tool, target, processor_output], text=True).strip().split()
            if len(result) != 2 or int(result[1]) != 0:
                raise ValueError(f"Invalid A9 processor-patch result for {rel}: {result}")
            processor_replacements += int(result[0])
            shutil.move(processor_output, target)
        patched_machos = thin_arm64_files(patched_app, macho)
        for target in patched_machos:
            minos = minimum_os(target)
            if minos > 0x0F0600:
                raise ValueError(f"Deployment target remains above iOS 15.6: {target.relative_to(patched_app)}")

        embedded = patched_app / "Frameworks/EncoreApps16.dylib"
        if not embedded.is_file():
            raise ValueError("Embedded EncoreApps16.dylib is missing")
        binary_count, bundle_count = sign_all_binaries(source_app, patched_app, macho)

        patched_info = plistlib.loads((patched_app / "Info.plist").read_bytes())
        if patched_info.get("MinimumOSVersion") != "15.6":
            raise ValueError("Patched app Info.plist does not declare iOS 15.6")

        stage = work / "stage"
        (stage / "Payload").mkdir(parents=True)
        shutil.copytree(patched_app, stage / "Payload" / patched_app.name, symlinks=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", "Payload", out], cwd=stage)

        final = {
            "result": "patched_ipa_built",
            "source_ipa": str(ipa),
            "source_sha256": source_hash,
            "output_ipa": str(out),
            "output_sha256": sha256(out),
            "bundle_id": args.bundle_id,
            "version": patched_info.get("CFBundleShortVersionString"),
            "minimum_os": patched_info.get("MinimumOSVersion"),
            "source_macho_count": len(source_machos),
            "load_audit": load_audit,
            "rewrite_report_count": len(file_reports),
            "resigned_macho_count": binary_count,
            "a9_unsupported_instructions_replaced": processor_replacements,
            "processor_target": "iPhone 6s A9 baseline (also suitable for A10 iPhone 7)",
            "sealed_bundle_count": bundle_count,
            "embedded_compat_library": "Payload/" + patched_app.name + "/Frameworks/EncoreApps16.dylib",
            "main_executable_audit": patch,
            "limitations": [
                "Static patch and signature verification do not prove non-jailbroken runtime compatibility.",
                "The upstream iOS 15 compatibility path was device-tested under a jailbreak; TrollStore standalone operation remains to be tested.",
                "The main executable receives the upstream mandatory-import audit; all nested Mach-O files are rewritten, counted, A9 instruction-patched, deployment-target checked and re-signed, but need a further provider-exact import audit."
            ],
        }
        report_path = out.with_suffix(out.suffix + ".json")
        report_path.write_text(json.dumps(final, indent=2) + "\n")
        print(json.dumps(final, indent=2))


if __name__ == "__main__":
    main()
