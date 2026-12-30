# Gemini iOS 15 compatibility with Encore-Lite

Updated: 2026-12-31

## Verified upstream status

The previous assessment that iOS 15 support was still in development is obsolete.

Pinned upstream source: `px86-dev/Encore-Lite` commit `5d5828a056efdaa74dcfa4b9a4fe28c8e27bea8a` (the iOS 15 documentation identifies the 0.6.6 test set).

The current upstream `docs/IOS15.md` states:

- iOS 15.0–15.8 is supported on rootful, rootless and RootHide jailbreaks.
- On an iPhone 6s (A9), iOS 15.8.8, palera1n rootless, Gemini is among the apps downloaded, decrypted, patched and opened to its own screen.
- The listed test apps were not signed in, so this is evidence of launch/UI entry, not proof that Gemini authentication, chat generation, voice, camera, or every feature works.
- The iOS 15 implementation includes a dedicated compatibility library, companion Swift libraries, Swift/Foundation/SwiftUI/UIKit backports, iOS 15 provider routing, Objective-C runtime fixes, metadata/cache rewriting and Mach-O import rewriting.
- iOS 15.0–15.5 were not tested on a physical device; the documented iPhone 6s result is on iOS 15.8.8.

Source: https://github.com/px86-dev/Encore-Lite/blob/5d5828a056efdaa74dcfa4b9a4fe28c8e27bea8a/docs/IOS15.md

## Offline app-rewrite scope (important distinction)

The pinned upstream tree also contains `scripts/patch_app_ios15.py`, an offline bundle rewriter. It requires the built iOS 15.6 provider declarations and `EncoreApps16.dylib`, runs the import rewriter, lowers every thin arm64 Mach-O and Info.plist in the app bundle to iOS 15.6, can embed the compatibility dylib at an `@loader_path` location, re-signs the rewritten main executable, and audits mandatory imports and strong loads.

This gives us a technically concrete route to produce and inspect a rewritten **.app bundle for iOS 15.6+ testing**, but it does not override the upstream deployment limitation: an offline rewritten bundle is not an officially supported standalone iOS 15 IPA export. The package builder remains a jailbreak RootHide test package. The patcher's declared minimum is 15.6, so do not claim that this particular offline route covers iOS 15.0–15.5.

The patcher's audit is centered on the selected app executable and provider map. Our Gemini-specific post-audit must additionally inspect every embedded Mach-O/extension, each extension's dylib load paths and entitlements, nested code signatures, and launch-time behavior before treating the whole app as testable.

## Important packaging limitation

The same upstream document explicitly says **exporting a standalone IPA is not available on iOS 15**. Its tested deployment is the on-device Encore jailbreak package and requires ElleKit 1.2+, AppSync Unified, ldid and launchctl.

Therefore:
- On a jailbroken iOS 15 device with the supported Encore package, there is direct upstream evidence that Gemini can open.
- On TrollStore-only / non-jailbroken iOS 15, this upstream evidence does not establish that a standalone patched IPA can be exported or launched.
- Do not create a fake “compatible IPA” by only lowering Info.plist or Mach-O minimum OS values.

## Our Gemini source binary

- Bundle: `com.google.gemini`
- Version/build: `1.2026.1762302 / 1.2026.1762302.0`
- Source asset: `v2026/Gemini.ipa`
- SHA-256: `5f0f034f21adc8d381670fad20a637f17f51e13fe08ddb12aab95982a85d8114`
- Main executable is decrypted (`cryptid=0`).
- Six Mach-O images were inventoried; five declare iOS 16.0 and SpotifyiOS.framework declares iOS 12.0.

The main executable strongly links newer framework families including AppIntents, PDFKit, PhotosUI, Charts, CoreTransferable and QuickLookThumbnailing. The Encore iOS 15 implementation documents inert framework stubs for some features (for example App Intents and charts) so that an app can start, but these features do not become functional merely because their imports resolve.

## Work performed in this repository

1. Pinned and documented the upstream Encore iOS 15 implementation and Gemini test evidence.
2. Added `.github/workflows/gemini-encore-ios15-preflight.yml`, which checks out the exact upstream commit and runs its iOS 15 regression tests:
   - `tests/ios15_baseline.py`
   - `tests/ios15_cache.py`
   - `tests/ios15_selectors.py`
   - `tests/ios15_foundation.py`
   - `scripts/build_mobile.py --check-inputs`
3. The preflight is intentionally a source/build-input validation. It does not claim to patch Gemini or produce an IPA.

## Next implementation stages

1. Pinned Encore source regression preflight has passed.
2. Validate an Apple Silicon/Xcode host before any multi-gigabyte IPSW or SDK work; the lightweight host probe is now queued as GitHub Actions run `52792026785`.
3. Build or obtain the iOS 15.6 (19G71) compatibility library and provider declarations required by the upstream rewriter, preserving caches for repeat runs.
4. Run the upstream import-rewrite logic against a disposable copy of the pinned Gemini IPA, retaining the original unchanged.
5. Audit all six Mach-O images after rewriting: mandatory unresolved imports, strong loads, Swift runtime imports, extension handling, minimum OS commands, entitlements and code signatures.
6. Prefer the main app's launch-critical binaries first; treat widgets, share, notification and broadcast extensions separately.
7. For the supported jailbreak route, install/test through Encore on an iOS 15.8.8 device. Verify launch, sign-in, a new chat, response streaming, keyboard interaction and memory stability.
8. Do not label the result compatible until these device tests pass. A separate TrollStore-only route remains unproven.

## Current status

- Original Gemini IPA and Mach-O inventory: complete.
- Gemini dependency/API inventory: complete.
- Upstream Encore iOS 15 Gemini evidence: confirmed.
- Pinned Encore regression preflight: **passed** on 2026-12-31. GitHub Actions run `52791361586` used `macos-26-intel`; checkout, Python setup, NumPy installation, upstream evidence checks, all four iOS 15 regression scripts and `build_mobile.py --check-inputs` completed successfully. Artifact: `Gemini-Encore-iOS15-preflight` (manifest only).
- Gemini binary rewrite: not yet performed.
- Gemini iOS 15 runtime test in our project: not yet performed.

## Build feasibility findings after preflight

The upstream full iOS 15 build is materially larger than the passing preflight. Its documented sequence requires:
- iOS 15.6 (19G71) provider declarations extracted from an Apple restore image;
- iOS 15.0 (19A346) dyld-cache-derived provider declarations;
- iOS 16.7 (20H19) declarations used to link the compatibility library;
- Xcode/Clang, `ldid`, `ipsw`, Homebrew Opus and the seven companion libraries;
- the final iOS 15-only RootHide test package, not an exported standalone IPA.

The upstream build guide specifically describes an Apple-silicon Mac for this stage. The Intel runner successfully validated source-level tests but is not yet proven suitable for the full binary build. Do not start a long multi-IPSW build on it until architecture/toolchain requirements are checked.

The next safe milestone is the no-download Apple Silicon host probe (run `52792026785`). It records architecture, Xcode/iPhoneOS SDK, Clang, tool availability, disk space, CPU and RAM, and stops if the host is not Apple Silicon or lacks Xcode. It deliberately downloads no IPSW. If it passes, the following stage is a cached, staged acquisition of the three exact OS inputs and a package build; if it fails or queues indefinitely, do not start expensive downloads on Intel. The pinned original IPA remains immutable.
