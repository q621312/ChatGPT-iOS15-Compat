#!/usr/bin/env python3
"""Build a standalone TrollStore candidate using Encore-Lite's full iOS 15 path.

This wrapper reuses Encore-Lite's Python Mach-O rewriter, iOS 15 data tables,
library set, C++ install-name relocation routine, and A9 processor engine.
It fails closed when an app binary is encrypted, skipped, has unresolved weak
imports, has an unresolved strong dylib load, or targets a system newer than
iOS 15.6. A successful static build is not a substitute for device testing.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

EXPECTED_GEMINI_SHA256 = "5f0f034f21adc8d381670fad20a637f17f51e13fe08ddb12aab95982a85d8114"
EXPECTED_BUNDLE_ID = "com.google.gemini"
MINIMUM_HEX = 0x000F0600
MH_MAGIC_64 = 0xFEEDFACF
LC_ENCRYPTION_INFO = 0x21
LC_ENCRYPTION_INFO_64 = 0x2C
LC_VERSION_MIN_IPHONEOS = 0x25
LC_BUILD_VERSION = 0x32
DYLIB_LOAD_COMMANDS = {0x0C, 0x80000018, 0x8000001F, 0x80000023, 0x20}
LC_RPATH = 0x8000001C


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
    found, encrypted = [], []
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


def system_install_names(tbds):
    names = set()
    for stub in Path(tbds).rglob("*.tbd"):
        text = stub.read_text(errors="replace")
        match = re.search(r"install-name:\s*['\"]([^'\"]+)['\"]", text)
        if match:
            names.add(match.group(1))
    return names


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


def metal_version_supported(air, language):
    # iOS 15 tops out at AIR 2.4 / Metal Shading Language 2.4.
    return tuple(air) <= (2, 4) and tuple(language) <= (2, 4)


def audit_ios15_metallibs(app, encore):
    modern = encore / "scripts/modern"
    sys.path.insert(0, str(modern))
    import retarget_metallib
    files = sorted(app.rglob("*.metallib"))
    functions = 0
    unsupported = []
    maximum_air = (0, 0)
    maximum_language = (0, 0)
    for path in files:
        if path.is_symlink() or not path.is_file():
            continue
        data = path.read_bytes()
        if data[:4] != b"MTLB":
            continue
        library = retarget_metallib.read_metallib(data)
        for function in library.funcs:
            functions += 1
            version = function.tags.get(b"VERS")
            if version is None or len(version) < 8:
                unsupported.append({"file": str(path.relative_to(app)), "function": function.name,
                                    "reason": "missing or malformed VERS tag"})
                continue
            air_major, air_minor, lang_major, lang_minor = struct.unpack("<HHHH", version[:8])
            air, language = (air_major, air_minor), (lang_major, lang_minor)
            maximum_air = max(maximum_air, air)
            maximum_language = max(maximum_language, language)
            if not metal_version_supported(air, language):
                unsupported.append({"file": str(path.relative_to(app)), "function": function.name,
                                    "air": f"{air_major}.{air_minor}",
                                    "metal_shading_language": f"{lang_major}.{lang_minor}"})
    if unsupported:
        raise ValueError(
            "Gemini contains Metal functions newer than iOS 15's AIR/MSL 2.4; "
            "Encore-Lite's retargeter targets iOS 16 MSL 3.0 and is not safe here: "
            + json.dumps(unsupported[:50], indent=1)
        )
    return {"metallib_files": len(files), "functions_checked": functions,
            "maximum_air": ".".join(map(str, maximum_air)),
            "maximum_metal_shading_language": ".".join(map(str, maximum_language)),
            "target": "iOS 15 AIR 2.4 / MSL 2.4", "unsupported": []}

def write_older_texts(app):
    created = []
    for table in app.rglob("*.loctable"):
        try:
            languages = plistlib.loads(table.read_bytes())
        except Exception as exc:
            raise ValueError(f"Cannot parse localization table {table}: {exc}")
        if not isinstance(languages, dict):
            continue
        for language, texts in languages.items():
            if language == "LocProvenance" or "/" in language or not isinstance(texts, dict):
                continue
            plain = {key: value for key, value in texts.items() if isinstance(value, str)}
            counted = {key: value for key, value in texts.items() if isinstance(value, dict)}
            base = table.parent / (language + ".lproj") / table.stem
            for suffix, values in ((".strings", plain), (".stringsdict", counted)):
                target = Path(str(base) + suffix)
                if values and not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(plistlib.dumps(values, fmt=plistlib.FMT_BINARY))
                    created.append(str(target.relative_to(app)))
    return created


def remove_old_signatures(app):
    for path in sorted(app.rglob("_CodeSignature"), key=lambda p: len(p.parts), reverse=True):
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
    for path in sorted(app.rglob("SC_Info"), key=lambda p: len(p.parts), reverse=True):
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)


def bundle_executable(bundle):
    info_paths = [
        bundle / "Info.plist",
        bundle / "Resources/Info.plist",
        bundle / "Versions/Current/Resources/Info.plist",
        bundle / "Versions/A/Resources/Info.plist",
    ]
    for info_path in info_paths:
        if not info_path.is_file():
            continue
        try:
            info = plistlib.loads(info_path.read_bytes())
        except Exception:
            continue
        name = info.get("CFBundleExecutable")
        if not name:
            continue
        for candidate in (
            bundle / name,
            bundle / "Versions/Current" / name,
            bundle / "Versions/A" / name,
        ):
            if candidate.is_file():
                return candidate
    return None


def sign_all_binaries(source_app, patched_app, macho):
    source_map = {p.relative_to(source_app): p for p in thin_arm64_files(source_app, macho)}
    binaries = thin_arm64_files(patched_app, macho)
    for target in binaries:
        rel = target.relative_to(patched_app)
        source = source_map.get(rel)
        entitlements = macho.read_entitlements(str(source)) if source is not None else {}
        with tempfile.NamedTemporaryFile(suffix=".plist", delete=False) as stream:
            plist_path = Path(stream.name)
            plistlib.dump(entitlements, stream)
        try:
            run(["codesign", "--force", "--sign", "-", "--entitlements", plist_path, target])
        finally:
            plist_path.unlink(missing_ok=True)

    bundles = []
    for path in patched_app.rglob("*"):
        if path.is_dir() and path.suffix in {".framework", ".appex", ".app", ".xpc"}:
            bundles.append(path)
    bundles.sort(key=lambda p: len(p.parts), reverse=True)
    bundles.append(patched_app)
    for bundle in bundles:
        executable = bundle_executable(bundle)
        if executable is None:
            run(["codesign", "--force", "--sign", "-", bundle])
            continue
        rel_exec = executable.relative_to(patched_app)
        source_exec = source_app / rel_exec
        entitlements = macho.read_entitlements(str(source_exec)) if source_exec.is_file() else {}
        with tempfile.NamedTemporaryFile(suffix=".plist", delete=False) as stream:
            plist_path = Path(stream.name)
            plistlib.dump(entitlements, stream)
        try:
            run(["codesign", "--force", "--sign", "-", "--entitlements", plist_path, bundle])
        finally:
            plist_path.unlink(missing_ok=True)
    run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", patched_app])
    return len(binaries), len(bundles)

def relocate_with_tool(tool, mode, relative, target, work):
    temp_out = work / ("relocate-" + hashlib.sha256((mode + str(relative)).encode()).hexdigest())
    output = subprocess.check_output([tool, mode, str(relative), target, temp_out], text=True)
    shutil.move(temp_out, target)
    return [line for line in output.splitlines() if line.startswith("/")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ipa", required=True, help="Decrypted Gemini.ipa")
    parser.add_argument("--encore-root", required=True, help="Pinned Encore-Lite source checkout")
    parser.add_argument("--tbds", required=True, help="Generated iOS 15.6 (19G71) provider declarations")
    parser.add_argument("--ios16-tbds", required=True, help="Generated iOS 16.7 declarations for overlay analysis")
    parser.add_argument("--library", required=True, help="Built iOS 15 EncoreApps16.dylib")
    parser.add_argument("--processor-tool", required=True, help="Host A9 instruction patcher")
    parser.add_argument("--embed-tool", required=True, help="Host tool using encore_move_libraries")
    parser.add_argument("--out", required=True, help="Output patched IPA")
    parser.add_argument("--expected-sha256", default=EXPECTED_GEMINI_SHA256)
    parser.add_argument("--bundle-id", default=EXPECTED_BUNDLE_ID)
    args = parser.parse_args()

    ipa = Path(args.ipa).resolve()
    encore = Path(args.encore_root).resolve()
    tbds = Path(args.tbds).resolve()
    ios16_tbds = Path(args.ios16_tbds).resolve()
    library = Path(args.library).resolve()
    processor_tool = Path(args.processor_tool).resolve()
    embed_tool = Path(args.embed_tool).resolve()
    out = Path(args.out).resolve()
    for required in (ipa, library, processor_tool, embed_tool):
        if not required.is_file():
            raise SystemExit("Missing required input: " + str(required))
    if not tbds.is_dir() or not ios16_tbds.is_dir():
        raise SystemExit("Missing iOS 15.6 or iOS 16.7 provider declarations")
    source_hash = sha256(ipa)
    if args.expected_sha256 and source_hash.lower() != args.expected_sha256.lower():
        raise SystemExit(f"Source IPA SHA256 mismatch: {source_hash}")

    scripts = encore / "scripts"
    rewrite_script = scripts / "rewrite_app.py"
    patcher_script = scripts / "patch_app_ios15.py"
    if not rewrite_script.is_file() or not patcher_script.is_file():
        raise SystemExit("Pinned Encore-Lite offline rewrite scripts are missing")

    # The upstream Python rewriter normally retargets Metal to iOS 16 MSL 3.0.
    # That is not valid on iOS 15, so preserve the original metallibs and audit
    # them against the iOS 15 AIR/MSL 2.4 ceiling below.
    rewrite_source = rewrite_script.read_text()
    retarget_call = "    retarget_metallibs(dest)\n"
    if retarget_call not in rewrite_source:
        raise SystemExit("Could not safely disable the iOS 16-only Metal retargeter")
    rewrite_script.write_text(rewrite_source.replace(
        retarget_call,
        '    if os.environ.get("ENCORE_TARGET_IOS15") != "1":\n        retarget_metallibs(dest)\n',
        1,
    ))

    sys.path.insert(0, str(scripts))
    import macho
    patch_spec = importlib.util.spec_from_file_location("encore_patch_app_ios15", patcher_script)
    patch_module = importlib.util.module_from_spec(patch_spec)
    patch_spec.loader.exec_module(patch_module)

    sys.path.insert(0, str(encore / "tweak" / "ios15"))
    import parts
    parts.texts()
    data_dir = encore / "build/ios15/19G71/data"
    catalog = data_dir / "catalog.tsv"
    forced = data_dir / "forced.txt"
    if not catalog.is_file() or not forced.is_file():
        raise SystemExit("Encore iOS 15 catalog/forced tables were not generated")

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
        executable = source_info.get("CFBundleExecutable")
        if not executable:
            raise ValueError("App Info.plist has no CFBundleExecutable")
        metal_audit = audit_ios15_metallibs(source_app, encore)
        source_machos = thin_arm64_files(source_app, macho)
        if not source_machos:
            raise ValueError("No thin arm64 Mach-O files found in Gemini.app")
        for source in source_machos:
            minimum_os(source)

        patched_root = work / "rewritten"
        rewrite_report = work / "rewrite-report.json"
        empty_missing = work / "missing.json"
        empty_missing.write_text("{}")
        env = os.environ.copy()
        env["ENCORE_IOS16_TBDS"] = str(ios16_tbds)
        env["ENCORE_PREFER_HOST_PROVIDERS"] = "1"
        env["ENCORE_TARGET_IOS15"] = "1"
        run([
            sys.executable, rewrite_script, source_app, patched_root,
            "--compat", "/usr/lib/EncoreApps16.dylib",
            "--compat-lib", library,
            "--catalog", catalog,
            "--missing", empty_missing,
            "--forced", forced,
            "--no-sign",
            "--report", rewrite_report,
        ], cwd=encore, env=env)

        patched_app = patched_root / source_app.name
        report = json.loads(rewrite_report.read_text())
        file_reports = report.get("files", [])
        skipped = [item for item in file_reports if "skipped" in item]
        weak_missing = [item for item in file_reports if item.get("weak_missing", 0)]
        if skipped:
            raise ValueError("Encore skipped Mach-O files: " + json.dumps(skipped[:40], indent=1))
        if weak_missing:
            raise ValueError("Encore reports unresolved weak imports: " + json.dumps(weak_missing[:40], indent=1))
        if len(file_reports) != len(source_machos):
            raise ValueError(
                f"Mach-O coverage mismatch: source has {len(source_machos)}, "
                f"rewrite report has {len(file_reports)}"
            )

        # Match makeStandalone(): embed the complete iOS 15 provider set in Frameworks/e.
        embedded_dir = patched_app / "Frameworks/e"
        embedded_dir.mkdir(parents=True, exist_ok=True)
        embedded_names = []
        for name, source in parts.LIBRARIES.items():
            source = Path(source)
            if not source.is_file():
                raise ValueError("Missing Encore iOS 15 companion: " + str(source))
            destination = embedded_dir / name
            shutil.copy2(source, destination)
            embedded_names.append(name)

        # Lower app and extension deployment targets and plist declarations.
        for source in source_machos:
            patch_module.lower_minimum(patched_app / source.relative_to(source_app))
        for name in embedded_names:
            patch_module.lower_minimum(embedded_dir / name)
        patch_module.lower_info_plists(patched_app)

        # Reuse Encore's per-binary relocation logic for every app Mach-O.
        relocated = []
        for source in source_machos:
            rel = source.relative_to(source_app)
            target = patched_app / rel
            relocated.extend(relocate_with_tool(embed_tool, "app", rel.as_posix(), target, work))

        # Each companion library finds the other provided libraries beside itself.
        for name in embedded_names:
            target = embedded_dir / name
            relocated.extend(relocate_with_tool(embed_tool, "beside", name, target, work))

        # Offline equivalent of fitProcessor() in rewriteApp(): target A9 so A10 also works.
        processor_replacements = 0
        for source in source_machos:
            rel = source.relative_to(source_app)
            target = patched_app / rel
            processor_output = work / ("processor-" + hashlib.sha256(str(rel).encode()).hexdigest())
            result = subprocess.check_output([processor_tool, target, processor_output], text=True).strip().split()
            if len(result) != 2 or int(result[1]) != 0:
                raise ValueError(f"Invalid A9 processor-patch result for {rel}: {result}")
            processor_replacements += int(result[0])
            shutil.move(processor_output, target)

        older_texts = write_older_texts(patched_app)
        remove_old_signatures(patched_app)

        patched_machos = thin_arm64_files(patched_app, macho)
        for target in patched_machos:
            minos = minimum_os(target)
            if minos > MINIMUM_HEX:
                raise ValueError(f"Deployment target remains above iOS 15.6: {target.relative_to(patched_app)}")

        load_audit = validate_all_strong_loads(patched_app, tbds, macho)
        binary_count, bundle_count = sign_all_binaries(source_app, patched_app, macho)

        patched_info = plistlib.loads((patched_app / "Info.plist").read_bytes())
        if patched_info.get("MinimumOSVersion") != "15.6":
            raise ValueError("Patched app Info.plist does not declare iOS 15.6")

        stage = work / "stage"
        (stage / "Payload").mkdir(parents=True)
        shutil.copytree(patched_app, stage / "Payload" / patched_app.name, symlinks=True)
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
            "rewrite_report_count": len(file_reports),
            "patched_macho_count": len(patched_machos),
            "resigned_macho_count": binary_count,
            "sealed_bundle_count": bundle_count,
            "embedded_compat_libraries": embedded_names,
            "relocated_install_names": sorted(set(relocated)),
            "a9_unsupported_instructions_replaced": processor_replacements,
            "processor_target": "iPhone 6s A9 baseline (also suitable for A10 iPhone 7)",
            "older_localization_files_created": older_texts,
            "load_audit": load_audit,
            "metal_audit": metal_audit,
            "rewrite_report": {
                "redirected": sum(item.get("redirected", 0) for item in file_reports),
                "weak_missing": sum(item.get("weak_missing", 0) for item in file_reports),
                "stand_ins": sum(item.get("stand_ins", 0) for item in file_reports),
            },
            "limitations": [
                "This is a static compatibility candidate; non-jailbroken TrollStore runtime and sign-in still require real-device testing.",
                "The provider audit checks all strong dylib loads against iOS 15.6 stubs and app-embedded files; dynamic runtime behavior and every Objective-C/Swift selector are not proven.",
            ],
        }
        report_path = out.with_suffix(out.suffix + ".json")
        report_path.write_text(json.dumps(final, indent=2) + "\n")
        print(json.dumps(final, indent=2))


if __name__ == "__main__":
    main()
