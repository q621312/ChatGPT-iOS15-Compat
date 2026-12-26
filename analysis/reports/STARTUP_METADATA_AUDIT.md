# Startup Metadata Audit — ChatGPT iOS 1.2026.342

**Input:** privately held, user-supplied IPA. No binary, full symbol dump, or proprietary source is stored in this repository.  
**Method:** direct parsing of thin arm64 Mach-O section headers and section payloads.  
**Scope:** static initializer and Objective-C/Swift metadata inventory only; no code execution, runtime trace, or dyld chained-fixup resolution.

## 1. Direct section measurements

The uploaded IPA was inspected locally. The three primary images contain:

| Image | `__init_offsets` | `__mod_init_func` | `__objc_nlclslist` pointer slots | `__objc_classlist` pointer slots |
|---|---:|---:|---:|---:|
| Main `ChatGPT` executable | absent | absent | absent | 11 |
| `ChatGPT.framework/ChatGPT` | 7 entries (28 bytes) | absent | 5 | 5,934 |
| `OpenAIXPlat.framework/OpenAIXPlat` | 26 entries (104 bytes) | absent | 18 | 1,226 |

The pointer-slot counts are section size divided by the 64-bit pointer width. They are counts of metadata entries, **not** counts of classes proven to execute application code.

The main executable has Swift metadata sections but no recognized static initializer section in this audit. This does not mean it has no startup work: Objective-C runtime registration, Swift runtime metadata processing, dyld dependency loading, and the app's explicit lifecycle/plugin machinery remain separate mechanisms.

## 2. Initializer entry addresses

The 7 core-framework `__init_offsets` entries are:

```text
0x976e554
0x9778970
0x978fc84
0x97a610c
0x9ad0aa8
0x9ad0b50
0x9ad0b94
```

The 26 OpenAIXPlat entries are:

```text
0x14000  0x49af0  0x4a788  0x4b8d0
0x4faa8  0x51b54  0x523a0  0x56908
0x57450  0x6ae3c  0x6cfb0  0x74460
0x83bd0  0x84860  0x84dfc  0x85fcc
0xca03c  0x1c3474 0x619520 0x649234
0x6e8bd8 0x7632a4 0x777730 0x8e75d4
0x90b528 0x9197c4
```

All listed offsets fall within their respective `__TEXT,__text` address ranges in the inspected images. They are initializer entry locations, not function names. The OpenAIXPlat image's symbol table does not provide a preceding named symbol for its first 17 entries; the remaining entries also cannot be assigned reliable function identities merely by choosing the nearest earlier symbol. Therefore this report deliberately does not label these entries as Observation, AppIntents, FinanceKit, or any other framework's initializer.

## 3. Objective-C non-lazy class metadata

The core framework has 5 pointer slots in `__objc_nlclslist`; OpenAIXPlat has 18. These are useful targets for the next Objective-C metadata pass because non-lazy class registration can be relevant before ordinary application lifecycle callbacks.

However, a slot count alone does not reveal:
- the class names represented by those pointers;
- whether a class implements `+load`;
- whether any `+load` implementation references modern APIs;
- whether a particular initializer or class registration causes a missing-symbol failure on iOS 15/16.

Resolving those questions requires decoding the pointer/fixup representation and following class metadata to `class_ro_t` method lists, then checking implementations and their imports. This is not yet done.

## 4. Updated engineering priority

1. Resolve the 5 core and 18 OpenAIXPlat non-lazy class entries to class names and `+load` methods.
2. Disassemble each of the 33 `__init_offsets` targets and identify direct calls, imported symbols, and registration effects.
3. Correlate initializer targets with the previously identified Observation and AppIntents startup-plugin factories.
4. Determine whether FinanceKit's startup plugin is constructed before availability/region gating.
5. Only after this mapping, build a minimal compatibility harness. Do not remove initializer entries or strip framework load commands based on section counts alone.

## 5. Reproducibility

New read-only tool:

```sh
python scripts/audit_startup_metadata.py /path/to/private.ipa --json startup-metadata.json
```

Add `--all-binaries` to scan every thin 64-bit Mach-O entry. The tool reports initializer section entries and metadata section sizes/slot counts. It intentionally does not execute code or claim to resolve dyld chained fixups.

The private IPA and generated full reports must remain outside the public repository.
