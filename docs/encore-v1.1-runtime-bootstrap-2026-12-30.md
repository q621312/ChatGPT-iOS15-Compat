# Encore-Lite standalone UIKit bootstrap audit — 2026-12-30

## Input identity

- Input: user-supplied Encore-Lite export of ChatGPT 1.2026.342
- SHA-256: `cc09b625c47e0757d34181809b1ead015d14c678b2f1569c499f75c04e7d5c43`
- Bundle: `com.openai.chat`
- `MinimumOSVersion`: `16.2`
- `EncoreMinimumOSVersion`: `26.0`
- Host version used for the metadata eligibility calculation: iOS 16.2
- No IPA bytes were changed, signed or repackaged.

The reusable parser is `scripts/audit_encore_runtime_bootstrap.py`. It reads Mach-O `__init_offsets`, resolves entries against `LC_SYMTAB`, extracts selector-name sections and compares the app framework's selector names with the embedded UIKit compatibility library. It does not infer runtime success from static metadata.

## Finding 1 — the missing direct dependency is intentional

`EncoreUIKit16.dylib` has no direct `LC_LOAD_DYLIB` edge from the other images, but `EncoreApps16.dylib` has an initializer entry at `0x1bf5b4` resolving to `_encoreLoadBeside` in its `__init_offsets` section.

The function was extracted and disassembled from the supplied arm64 binary. Its call sequence:

1. Calls `dladdr` on its own address to obtain the path of `EncoreApps16.dylib`.
2. Finds the containing directory and formats a sibling path ending in `/EncoreUIKit16.dylib`.
3. Requires the path to contain `.app/`.
4. Calls `access(path, F_OK)` to check that the sibling file exists.
5. Calls `dlopen(path, RTLD_LAZY)`.

This matches the purpose and control flow of Encore-Lite's upstream `shims/mobile/Standalone.c`. Therefore, the earlier report's “no direct load edge” observation was correct but incomplete: the UIKit plug-in is loaded dynamically from an EncoreApps16 constructor, not through a Mach-O dependency edge.

## Finding 2 — the UIKit plug-in has its own activation initializer

The embedded `EncoreUIKit16.dylib` has an `__init_offsets` entry at `0x4228` resolving to `_activate`. Its Mach-O minimum deployment target is iOS 16.0.

Encore-Lite's upstream implementation shows that this initializer:

- obtains the process executable path and checks that it is an app executable;
- reads the bundle identifier and package type;
- reads `EncoreMinimumOSVersion` before falling back to `MinimumOSVersion`;
- requires an iOS 16 host, a non-Apple app bundle and a target version newer than the host;
- installs missing UIKit trait and control methods only when those methods are absent.

The supplied IPA records `EncoreMinimumOSVersion = 26.0`, so the version/bundle metadata gate passes for an iOS 16.2 host. This establishes eligibility, not proof that the runtime `dlopen` succeeded on a particular device. The installed executable path and runtime loader result still require device-side confirmation.

## Finding 3 — ChatGPT.framework uses selector names covered by this plug-in

A section-level comparison of `ChatGPT.framework/ChatGPT`'s `__objc_methname` strings with the embedded plug-in's selector/method-name strings found these ten relevant overlaps:

- `attributedStringWithAttachment:attributes:`
- `caretTransformForPosition:`
- `inlinePredictionType`
- `keyboardDismissPadding`
- `performPrimaryAction`
- `setInlinePredictionType:`
- `setKeyboardDismissPadding:`
- `setUsesBottomSafeArea:`
- `setWritingToolsBehavior:`
- `writingToolsBehavior`

This is stronger than merely finding the plug-in file: the ChatGPT framework contains selector names for methods that EncoreUIKit16 supplies. It is still static selector evidence, not a dynamic call trace.

## What this does and does not explain

The plug-in's input-related compatibility surface supplies stand-ins for newer text-input properties such as inline prediction and writing-tools behavior, and for keyboard-layout-guide properties such as bottom-safe-area use and keyboard-dismiss padding. The methods are deliberately conservative: several setters are no-ops, and unsupported features return neutral/disabled values.

It does **not** install a keyboard presentation hook, replace the text composition engine, repair a main-thread stall, or implement a general keyboard show/dismiss pipeline. Consequently, this static finding does not explain or prove a fix for the user's long-conversation input lag or intermittent keyboard presentation failures. Those symptoms still need a device trace (main-thread stalls, memory pressure, keyboard presentation errors and process logs).

The same distinction applies to incomplete icons/fonts: the selector bootstrap alone does not prove that symbol-name transforms, font resources or app assets are complete.

## Additional observation

The `EncoreApps16` initializer table also contains `_installMissingUIKitSelectors` at `0x1d7488`. Thus the app-linked compatibility library has its own UIKit selector installation path in addition to the standalone `EncoreUIKit16` plug-in.

## Status

- [x] Resolve the indirect `EncoreUIKit16` loading mechanism in the actual patched IPA.
- [x] Resolve the plug-in activation initializer and its iOS 16 metadata eligibility gate.
- [x] Identify ten ChatGPT-framework selector-name overlaps with the plug-in.
- [ ] Confirm successful `dlopen` and initializer completion on iOS 16.2 hardware.
- [ ] Trace the actual keyboard/composer call path and diagnose long-conversation stalls.
- [ ] Audit symbol/font resource coverage and UI rendering differences.
- [ ] Complete separate iOS 15 validation.

## Reproduction

Run against a privately held copy of the IPA:

```sh
python3 scripts/audit_encore_runtime_bootstrap.py /path/to/ChatGPT-encore-export.ipa --host-version 16.2 --json /tmp/encore-runtime-bootstrap.json
python3 -m unittest discover -s tests -v
```

Do not commit the IPA or the generated full inventory JSON.
