# Encore-Lite v1.1 runtime bootstrap audit — 2026-12-30

## Source identity

All findings below are from the existing Encore-Lite patched Release asset, not the original v1.0.0 IPA.

- Release: `v1.1` (`ChatGPT.ipa`)
- Expected SHA-256: `cc09b625c47e0757d34181809b1ead015d14c678b2f1569c499f75c04e7d5c43`
- GitHub Actions run that verified and inventoried every Mach-O image: [#52758259945](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52758259945)
- All-image metadata artifact: `18242679986`
- Focused Encore initializer trace: [#52758598799](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52758598799)
- Initializer call-graph artifact: `18244766258`

The IPA was downloaded into ephemeral GitHub runners, hash-verified, and removed after analysis. Only JSON evidence was uploaded.

## 1. Encore images and initializer coverage

The all-image inventory found 22 thin arm64 Mach-O images in the patched IPA.

| Image | Build minimum OS | Initializer slots | Resolved to executable text | Disassembled |
|---|---:|---:|---:|---:|
| `EncoreApps16.dylib` | iOS 16.0 (SDK 27.0) | 55 | 55/55 | 55/55 |
| `EncoreUIKit16.dylib` | iOS 16.0 (SDK 27.3) | 1 | 1/1 | 1/1 |

For `EncoreApps16.dylib`, the initializer functions contain 4,851 decoded instructions, 715 direct BL calls, 16 indirect BLR calls, and 4 BR instructions.

For `EncoreUIKit16.dylib`, the single initializer resolves to `_activate` at `0x4228`; its function contains 1,017 decoded instructions, 169 direct BL calls, and one indirect BLR call.

These are static call-site results. They prove the initializer entries are structurally resolvable and their code can be disassembled; they do not by themselves prove device-side execution.

## 2. How EncoreUIKit16 is loaded

The patched main executable and `ChatGPT.framework` both contain a load command for:

`@loader_path/Frameworks/e/EncoreApps16.dylib`

The EncoreApps16 initializer table includes `_encoreLoadBeside` at `0x1bf5b4`. Its disassembly shows this sequence:

1. Calls `dladdr` on an address inside EncoreApps16 to obtain the image path.
2. Finds the final slash and formats a sibling path using `%.*s/EncoreUIKit16.dylib`.
3. Requires the constructed path to contain `.app/`.
4. Calls `access(path, 0)` to check that the sibling file exists.
5. Calls `dlopen(path, 1)` (lazy binding).

Both dylibs are present in the v1.1 IPA under `Payload/ChatGPT.app/Frameworks/e/`. This is strong static evidence of the intended sibling-library load mechanism. The return value of this particular `dlopen` call is not checked in the inspected function, so the static trace does not prove the load succeeded on a device.

## 3. EncoreUIKit16 activation gate and keyboard-related shims

The `EncoreUIKit16` initializer is `_activate`. Its disassembly shows an explicit activation gate before the compatibility methods are installed:

- The executable path must begin with `/var/containers/Bundle/Application/`.
- The app bundle must have package type `APPL`.
- The bundle identifier must not begin with `com.apple.`.
- The operating-system major version must be 16.

The v1.1 app declares `MinimumOSVersion = 16.2`, so iOS 16.2 satisfies the version family checked by this gate. TrollStore's actual app-container path and device-side gate result still need runtime confirmation.

The activation code uses Objective-C runtime APIs such as `class_getInstanceMethod` and `class_addMethod` to add missing selectors when absent. The keyboard/input-related additions include:

- `UITextView` and `UITextField`: `writingToolsBehavior`, `setWritingToolsBehavior:`, `isWritingToolsActive`, `allowedWritingToolsResultOptions`, `setAllowedWritingToolsResultOptions:`, `inlinePredictionType`, `setInlinePredictionType:`, `mathExpressionCompletionType`, and `setMathExpressionCompletionType:`.
- `UIKeyboardLayoutGuide`: `usesBottomSafeArea`, `setUsesBottomSafeArea:`, `keyboardDismissPadding`, and `setKeyboardDismissPadding:`.

This confirms that the Encore UIKit compatibility layer contains keyboard-adjacent API shims. It does **not** show a fix for keyboard presentation, main-thread stalls, memory pressure, or long-conversation input latency. The user's intermittent keyboard-not-showing and long-chat lag therefore remain unproven as Encore selector-compatibility failures.

## 4. Why some SVG/UI resources may remain incomplete without jailbreak hooks

The EncoreApps16 initializer table includes `_EncoreInstallSymbolTransforms` at `0x1d4828`. Its disassembly:

1. Opens `/System/Library/PrivateFrameworks/CoreSVG.framework/CoreSVG` with `dlopen`.
2. Resolves `CGSVGDocumentCreateFromData` with `dlsym`.
3. Passes the resolved function to `_encoreHookFunction`.
4. Returns without installing the transform hook if the hook function pointer is null.

The `_encoreHookFunction` implementation contains explicit hook-backend discovery:

- It checks a cached hook-function pointer.
- It has special handling for the process name `encore-patch`.
- It checks for `/private/var/tmp/encore-no-hooks`.
- It tries Encore's hook-library loader, including the `/var/jb` path.
- It resolves `MSHookFunction` dynamically and validates/repairs the hook entry before caching it.

Therefore, when no compatible hook backend is available, `_encoreHookFunction` can return null and the CoreSVG transform hook is skipped. That is a concrete explanation for why the standalone/non-jailbreak export can run ChatGPT but still fail to apply some Encore SVG compatibility transforms. It is a strong candidate explanation for the incomplete icon/UI resources reported during device testing, not yet a device-confirmed diagnosis.

By contrast, several other Encore fixes use direct Objective-C runtime operations (for example `class_addMethod` and `method_setImplementation`) and do not inherently require ElleKit/Substrate-style function hooking. The patched IPA therefore has two distinct compatibility paths: runtime-selector shims that may work without jailbreak hooks, and function-interposition fixes that depend on a hook backend.

## 5. iOS 15 boundary

Both Encore dylibs declare `minos 16.0`, and the ChatGPT 1.2026.342 app itself declares `MinimumOSVersion = 16.2`. The v1.1 package is consequently an iOS 16 target; changing only its plist minimum would not make the current binaries iOS 15 compatible. iOS 15 requires a separate dependency/ABI disposition and a compatible build or a selective removal/replacement of the iOS 16-only components.

## 6. Next implementation targets

1. Build a no-hook SVG path: statically bake the Encore-supported transforms into loose SVG resources and investigate a safe Assets.car round-trip for the catalog-contained vectors. This avoids relying on `CGSVGDocumentCreateFromData` interposition.
2. Audit every call site that requires `EncoreHookFunction` and classify it as essential, optional, or replaceable with direct Objective-C runtime operations.
3. Verify the `_encoreLoadBeside` and `_activate` gates on the actual iPhone 12 mini/iOS 16.2 runtime using dyld logs or equivalent device evidence.
4. Investigate keyboard stalls separately with device-side main-thread and memory-pressure evidence; do not treat the selector shims as a demonstrated keyboard-presentation fix.
5. Treat iOS 15 as a separate porting target, not as a plist-only adjustment.

## Compatibility status

- Static Encore initializer resolution: complete for 56/56 entries.
- Static initializer function disassembly: complete for 56/56 entries.
- EncoreUIKit16 keyboard selector-shim inventory: identified.
- CoreSVG hook dependency and no-hook failure path: identified statically.
- Successful EncoreUIKit16 `dlopen` on a non-jailbroken device: not yet verified.
- Successful `CGSVGDocumentCreateFromData` hook without jailbreak: not demonstrated; current code path requires a hook backend.
- iOS 16.2 device validation of each shim: incomplete.
- iOS 15 compatibility: not achieved by v1.1.
- New IPA patch, build, signing, or release: not performed.
