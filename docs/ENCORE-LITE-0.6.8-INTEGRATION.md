# Encore-Lite 0.6.8 iOS 15 integration

## Pinned upstream

- Repository: https://github.com/px86-dev/Encore-Lite
- Version: 0.6.8
- Pinned source commit: `6669eab6950fb94d7de6272e084ceacd8917868f`
- Package metadata in `tweak/package/control` reports version 0.6.8.
- The upstream iOS 15 guide is `docs/IOS15.md`.

Do not track a moving branch in compatibility builds. Update the pinned SHA only after reviewing the upstream diff and rerunning the checks.

## What 0.6.8 adds for iOS 15

The upstream project now has a separate iOS 15.0–15.8 compatibility target, with host-specific system selection, a dedicated iOS 15 build of `EncoreApps16.dylib`, seven companion libraries, older Swift/Foundation/SwiftUI/UIKit shims, iOS 15 Swift metadata repairs, Metal 2.4 shader conversion, localization fallback, and iOS 15-specific linker/provider tables.

The iOS 15 path also includes an offline app-bundle patcher:
`scripts/patch_app_ios15.py`. It accepts a decrypted thin arm64 app bundle, rewrites imports against iOS 15.6 provider declarations, can embed `EncoreApps16.dylib`, lowers Mach-O and plist minimums to 15.6, signs the main executable/library, and performs an import/load audit.

## Upstream's reported device evidence

The upstream `docs/IOS15.md` reports testing on:
- iPhone 6s (A9), iOS 15.8.8, palera1n rootless.
- Gemini, ChatGPT, Claude, GitHub, Grok and other apps reaching their own screens.
- The report explicitly says nobody was signed in during the app launch tests.
- iOS 15.0–15.5 were not tested on a phone; iOS 15.6 was tested on an iPhone X with RootHide.

This is meaningful evidence that the iOS 15 compatibility layer can get Gemini past launch on an iPhone 6s, but it is **not** evidence of standalone/non-jailbroken operation or successful Gemini sign-in.

## Important limits for our target

- The full Encore-Lite on-device package requires a jailbreak, ElleKit and AppSync Unified.
- Upstream explicitly says IPA export is not available on iOS 15.
- The offline `patch_app_ios15.py` path is separate from the official export feature. It can embed a compatibility dylib, but is not yet a turnkey standalone IPA exporter.
- The standalone packaging path now also reuses Encore-Lite's own C++ `encore_move_libraries` routine to relocate the iOS 15 provider set into `Frameworks/e`, including the compatibility library and its companion overlays. The app-binary and companion-library paths are resolved separately, matching the upstream standalone layout.

The upstream patcher defaults to an iOS 15.6 baseline. It rejects encrypted input and expects a thin arm64 main executable. Its minimal offline helper does not itself run the device-side A9 instruction-rewriting pass or package every iOS 15 companion library; our wrapper adds an A9 pass, while companion-library closure and provider-exact import validation remain active engineering work.
- Its audit is centered on the main executable. For Gemini we must extend verification to every embedded framework, extension and nested Mach-O, and verify all strong loads/imports.
- The upstream documentation's successful Gemini launch test used a jailbroken phone. A TrollStore-installed IPA on a non-jailbroken iOS 15 phone remains unverified.

## Integration plan in this repository

1. Pin and continuously validate the upstream iOS 15 source and its independent tests.
2. Build the iOS 15.6 compatibility library and companion dependencies from the pinned source, with reproducible hashes and full provenance.
3. Run the offline patcher against the decrypted Gemini IPA in an isolated work directory.
4. Apply Encore-Lite's processor.cpp compatibility engine offline to every app Mach-O, targeting the A9 baseline so both iPhone 6s and iPhone 7 are covered. Fail if unsupported instructions remain.
5. Extend the patch/audit path to all Mach-O files in the app bundle, not just the main executable. Preserve required extensions and entitlements; remove nothing unless dependency analysis proves it safe.
6. Package a standalone IPA with the compatibility library embedded under `@loader_path`, and validate every Mach-O load command, import, deployment target, signature and bundle structure.
7. Install and test on a non-jailbroken iOS 15 device using TrollStore. Verify cold launch, login, chat, attachments, keyboard, settings, history and extension behavior.

## Acceptance criteria

A build is not called compatible merely because the IPA installs, the app reaches a splash screen, the minimum OS field was lowered, or a jailbreak test passed. The target is a non-jailbroken iOS 15 device running the patched app from TrollStore, including successful sign-in and core chat use.


## iOS 15 capability boundary

The iOS 15 system profile itself declares no runtime hooks, no packs and no UIKit hook layer. Therefore this standalone route can reuse the static import/overlay compatibility, companion libraries, instruction rewriting, localization conversion and signing mechanisms, but cannot provide features that intrinsically require Encore's injected runtime hooks or jailbreak-only services.

Encore-Lite's runtime notes also explicitly avoid inventing feature frameworks such as AppIntents and WidgetKit: applications are expected to guard those optional capabilities. Gemini's AppIntents/Charts/CoreTransferable usage therefore needs to be judged from the actual rewritten import/load report; a successful IPA build would not imply those feature surfaces are fully emulated.

Upstream's public project description still advertises iOS 16/17 compatibility, not iOS 15. This repository's iOS 15 standalone path is an experimental port of reusable mechanisms, and must pass its own build and device tests before being called supported.

The upstream metallib retargeter is an iOS 16 path (AIR 2.5 / MSL 3.0). The iOS 15 wrapper now disables that retargeter and audits every bundled metallib against AIR/MSL 2.4 instead; it stops rather than emitting an IPA that merely contains iOS 16 shaders relabeled as compatible.
