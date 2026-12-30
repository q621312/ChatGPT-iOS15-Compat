# Standalone export capability audit — Encore-Lite / ChatGPT 1.2026.342

Date: 2026-12-30

## Executive finding

The user's exported IPA can launch and perform basic conversations on non-jailbroken iOS 16.2, but it does not carry the system-wide function-hook runtime used by Encore's tweak mode. This is an upstream design limitation, not evidence that the IPA export is corrupted.

Encore-Lite's own `docs/TWEAK.md` explicitly says: without a jailbreak no function can be hooked. Its export is ad-hoc signed without jailbreak entitlements and embeds `EncoreApps16`, its dependencies and `EncoreUIKit16`; TrollStore re-signing does not itself supply ElleKit/Substrate or grant the process a system-wide function-hook backend.

The distinction matters because several compatibility repairs are implemented through ordinary Objective-C runtime method installation, while other repairs depend on `MSHookFunction` and therefore cannot be assumed to work in standalone mode.

## Capability matrix grounded in upstream implementation

| Compatibility path | Implementation mechanism | Standalone non-jailbreak expectation |
|---|---|---|
| Encore SwiftUI/runtime redirections | Embedded `EncoreApps16`, rewritten imports and runtime override entry points | Can work where imports are rewritten and the embedded runtime is loaded |
| Missing UIKit selectors and traits | `class_addMethod` guarded by `class_getInstanceMethod` in `EncoreUIKit16` | Can work if the embedded UIKit library loads and its activation gate passes |
| SF Symbol name fallback | `method_setImplementation` on `CUICatalog` methods | Can work without ElleKit if the constructor executes and the target methods exist |
| Custom SVG path transform | `MSHookFunction` hook of `CGSVGDocumentCreateFromData` | Not expected to work without a function-hook backend |
| Hidden-field/reflection repairs | Upstream identifies some as hook-dependent | Do not assume available in standalone mode |
| Jailbreak hiding and cellular/widget extras | Upstream identifies these as unavailable in export | Not provided by a normal exported IPA |

### Source-level evidence

1. `docs/TWEAK.md` says the export is signed without jailbreak entitlements, and explicitly states that without a jailbreak no function can be hooked. It names some SVG symbols and omitted reflection field names as repairs that still need hooks.
2. `shims/mobile/SymbolTransforms.m` calls `encoreHookFunction()`; only if it obtains an `EncoreHookFunction` does it install a hook on `CGSVGDocumentCreateFromData`.
3. `shims/common/ElleKit.h` searches for ElleKit/Substrate and `MSHookFunction`. It returns no hook function if those are unavailable.
4. By contrast, `shims/mobile/SymbolNames.m` uses Objective-C runtime `method_setImplementation` for CoreUI catalog methods. This is not the same as a process-wide ElleKit function hook.
5. `shims/uikit/Traits.h` and `Controls.h` install absent selectors using `class_addMethod`; they do not replace existing methods.

## Implications for the user's symptoms

### Missing or incomplete icons

There are at least two distinct cases and they should not be conflated:

- **New system SF Symbol names:** the `EncoreInstallSymbolNames` constructor can provide older-name fallbacks by replacing CoreUI Objective-C method implementations. This path does not inherently require ElleKit. If icons remain missing, investigate whether the constructor ran, whether the relevant CoreUI selector existed, whether the app uses an unsupported lookup path, or whether the requested glyph has no fallback.
- **Custom SVG symbols whose paths are under a transformed group:** Encore's correction hooks `CGSVGDocumentCreateFromData` using `MSHookFunction`. In standalone non-jailbreak mode this hook is not available, so this repair should be treated as unavailable. It is a concrete explanation for a subset of blank/clipped custom symbols.

This is the first specific root cause established for a portion of the reported icon defects. It is not a claim that every missing icon has the same cause.

### Incomplete fonts

The above code paths concern SF Symbols and SVG assets, not font installation or font registration. Do not label the font issue fixed or explained by this audit. The next pass must inventory the app's font files, `UIAppFonts`, CoreText registration, and any newer-font API imports separately.

### Input lag and keyboard presentation

The standalone capability limitation explains why some compatibility hooks are absent, but it does not prove that ElleKit is responsible for the user's growing-conversation input lag or intermittent keyboard presentation failures. The UIKit shims mostly add missing selectors with conservative fallback behavior; they do not implement the keyboard presentation pipeline or fix main-thread stalls. Those symptoms need a device-side trace.

## Engineering decision

Do not try to restore ElleKit by embedding a jailbreak hook library into a normal TrollStore IPA or by granting private entitlements. That is not a safe or supported standalone compatibility path.

Instead, keep two explicitly separate targets:

1. **Standalone TrollStore target:** maximize compatibility using import redirection, embedded Swift runtime shims, Objective-C method additions, and asset/resource fallbacks that do not require system function hooking.
2. **Jailbreak-injected target:** optionally retain ElleKit-backed hooks for SVG transform and other hook-dependent repairs.

For the standalone target, the next concrete implementation task is an app-local SVG fallback path: identify the affected SVG assets or CoreUI catalog inputs and transform/bake the supported `<g id="s" transform="matrix(...)">` paths before they reach CoreUI, without relying on `MSHookFunction`. This should be implemented as a narrow, testable asset-processing stage rather than an attempt to emulate ElleKit.

## Validation gates

- [x] Confirm upstream's explicit no-function-hook limitation for exported apps.
- [x] Distinguish Objective-C runtime method additions/replacements from ElleKit function hooks.
- [x] Identify custom SVG transform repair as unavailable in a standalone non-jailbreak export.
- [ ] Identify exact missing icons in the user's screenshot and map them to system symbol, custom SVG, or app asset.
- [ ] Implement and unit-test a standalone SVG transform/fallback processor.
- [ ] Inventory bundled fonts and registration paths.
- [ ] Capture device-side input/keyboard traces on short and long conversations.
- [ ] Validate iOS 16.2 and iOS 15 separately.

No IPA was modified, re-signed, rebuilt or uploaded in this increment.
