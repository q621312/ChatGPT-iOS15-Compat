# Runtime Repair Progress — Diagnostic module and Mach-O loader validation

**Date:** 2026-12-30  
**Artifact inspected:** Actions run `52766990276`, artifact `18247564703`  
**Target:** ChatGPT 1.2026.342 / iOS 16.2 / iPhone 12 mini

## Exact main-executable load layout

Direct inspection of the downloaded IPA's `Payload/ChatGPT.app/ChatGPT` executable confirms:

- arm64, little-endian Mach-O 64-bit.
- 83 existing load commands.
- `sizeofcmds = 8,248` bytes; command table ends at file offset 8,280.
- First file-backed `__TEXT` section begins at file offset 81,920.
- Available header padding is therefore **73,640 bytes**, not merely an estimated 8 KB.
- Existing RPATHs include `@executable_path/Frameworks` and `/usr/lib/swift`.
- Existing EncoreApps16 load path is `@loader_path/Frameworks/e/EncoreApps16.dylib`.

A standalone load-command insertion was exercised against this exact main executable in dry-run mode. Adding a 96-byte `LC_LOAD_DYLIB` command for `@loader_path/Frameworks/e/ChatGPTInputDiagnostics.dylib` is structurally possible: command count becomes 84, remaining header padding becomes 73,560 bytes, and section offsets and total file length remain unchanged. This is a parser-level check only; the modified executable was not written into an IPA or installed.

## New diagnostic-only module

Added `runtime/ChatGPTInputDiagnostics.m`. It observes the keyboard-will-show notification and logs:

- First-responder view class and superclass chain.
- Existing `inputAccessoryView` presence and class.
- Ancestor view class chain.

It deliberately does **not** read typed text, draft contents, credentials, or conversation data, and it does not change the UI. Its purpose is to identify the actual composer responder before implementing a narrowly scoped Done control.

This is a diagnostic probe, not the Done fix. It still needs an iOS SDK compile and device test.

## New Mach-O tooling and tests

Added:

- `scripts/patch_load_dylib.py`: validates arm64 Mach-O header/load-command structure, checks the RPATH, verifies available header padding, inserts one explicit `@loader_path` load command, and re-parses the result to ensure section offsets and file size are unchanged.
- `tests/test_patch_load_dylib.py`: synthetic Mach-O tests for insertion, duplicate rejection, and invalid install-name rejection.
- `.github/workflows/validate-runtime-tools.yml`: Python syntax and unit-test validation only. It does not compile the Objective-C module or build an IPA.

The equivalent local parser test passed against the exact app executable; the three synthetic unit-test cases passed in a local harness. GitHub Actions is configured to run the committed tests on the next push.

## P0 Done plan

The binary contains Swift metadata strings for `MessageInputUITextViewRepresentable`, `ComposerKeyboardDismissalController`, and `MessageInputComposerTopAccessory`. This indicates existing composer accessory/dismissal code and supports investigating whether the Done control is hidden by a state/availability path before introducing a new UI implementation.

Next:
1. Compile and install the diagnostic-only probe after explicit build approval.
2. Read the actual focused responder class and accessory state from device logs.
3. Prefer restoring the app's own composer accessory path if it exists but is not presented.
4. Only if necessary, implement a narrowly scoped accessory for the confirmed responder class.

## P1 history-load crash

The core framework's dyld bind table references the Swift diffable-data-source method `UICollectionViewDiffableDataSource.applySnapshotUsingReloadData` through `EncoreApps16`. This confirms that the compatibility library participates in this API's symbol resolution. It does not prove the compatibility implementation is the cause of the crash, nor that the app's snapshot/queue usage is correct.

The existing crash evidence still lacks the exception reason and Application Specific Information. No snapshot rewriting, queue swizzling, or UIKit global hook has been added. The next P1 requirement remains a full crash report and a controlled empty-chat versus historical-chat reproduction.

## Current status

- Exact Mach-O headroom measured and load-command insertion dry-run verified.
- Diagnostic Objective-C source committed; not compiled.
- Patcher and synthetic tests committed.
- No new IPA built.
- No Done behavior or crash fix claimed.


## CI correction and result

The first GitHub validation run exposed an escaping error in the synthetic Mach-O fixture: the Python source contained the two literal characters `\\0` rather than a NUL byte escape. The parser's NUL-delimited string handling and fixture padding were corrected in commits `cdf2d2e` and `154cc5e`.

After correction:
- Existing repository static validation passed in run `52773577645` (including all repository unit tests and structure validation).
- The dedicated runtime-tool validation passed in run `52773577778`.
- Python syntax compilation passed in both workflows.
- The Mach-O insertion test now verifies load-command count, exact library path, unchanged section offset, unchanged file length, duplicate rejection, and invalid path rejection.

The first failed run is retained in Actions history; it was a test-fixture escaping defect and was corrected rather than suppressed.
