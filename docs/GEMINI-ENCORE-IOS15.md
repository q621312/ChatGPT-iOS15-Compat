# Gemini iOS 15 compatibility: standalone TrollStore target

Updated: 2026-12-31

## Required delivery target

The required result is a **standalone IPA installable with TrollStore and usable on iOS 15 while the device is not jailbroken**. A RootHide/ElleKit tweak, a jailbreak-only package, or an IPA that merely has its MinimumOSVersion lowered is not an acceptable result.

## Source binary

- Bundle: `com.google.gemini`
- Version/build: `1.2026.1762302 / 1.2026.1762302.0`
- Source asset: `v2026/Gemini.ipa`
- SHA-256: `5f0f034f21adc8d381670fad20a637f17f51e13fe08ddb12aab95982a85d8114`
- Main executable is decrypted (`cryptid=0`).
- Six Mach-O images were inventoried; five declare iOS 16.0 and SpotifyiOS.framework declares iOS 12.0.
- The main executable strongly links newer framework families including AppIntents, PDFKit, PhotosUI, Charts, CoreTransferable and QuickLookThumbnailing.

## Why the Encore-Lite build was stopped

Pinned upstream: `px86-dev/Encore-Lite` commit `5d5828a056efdaa74dcfa4b9a4fe28c8e27bea8a`.

Encore-Lite's iOS 15 support is a jailbreak tweak deployment. Its upstream iOS 15 documentation says standalone IPA export is not available. Its Gemini evidence is limited to opening to its own screen on an iPhone 6s (A9), iOS 15.8.8, palera1n rootless; the app was not signed in. That does not demonstrate non-jailbroken TrollStore operation or successful authentication/chat use.

Our Intel-runner attempt (Actions run `52793404180`) successfully installed dependencies, restored/generated iOS system declarations and mapped 315 compatibility symbols, but failed while compiling Swift Runtime's `VariadicGenerics.cpp`. The RootHide package step was skipped. The uploaded 432-byte artifact is only a manifest, not a library or IPA. Fixing that compile error would still leave us on the wrong deployment model.

**Decision:** do not rerun the Encore RootHide build as the main compatibility path. It is archived as a diagnostic, not the target deliverable.

## Standalone compatibility engineering plan

The work now has to be performed on a disposable copy of the decrypted Gemini IPA, without jailbreak-only injection:

1. Inventory every Mach-O in the IPA, including the app executable, frameworks and all extensions. Record architecture, platform/minimum OS, strong/weak/reexport dylib loads and relevant load commands.
2. Resolve each iOS 16-only strong framework dependency against iOS 15. Separate launch-critical dependencies from optional extension/feature dependencies.
3. Inspect undefined symbols and Objective-C/Swift runtime/API availability against iOS 15. Do not treat a framework-name stub as proof that its classes, selectors or behavior exist.
4. Design only standalone-compatible remedies: remove/disable optional extension targets where safe; weak-link or conditionally load optional frameworks; backport narrowly scoped APIs; or embed self-contained compatibility frameworks/dylibs with valid app-bundle load paths and nested signatures.
5. Preserve app identity, entitlements, URL schemes, keychain access groups and required Google authentication flows. Do not strip security or platform checks blindly.
6. Repackage and verify every nested code signature and load path. Install with TrollStore on a non-jailbroken iOS 15 device.
7. Device acceptance requires cold launch, Google sign-in, new chat, streamed response, keyboard input, image/camera paths if retained, relaunch and memory stability. A launch screen alone is not compatibility.

A compatibility shim can run in an ordinary app process only if it is embedded/linked and loaded by the app itself; do not rely on ElleKit, substrate injection, RootHide or jailbreak daemons.

## Standalone audit result (2026-12-31)

The standalone audit itself completed; the run was marked failed only because GitHub Actions artifact creation timed out after five retries. The audit commands and report generation succeeded.

- Actions run: `52878530772`.
- Source IPA SHA-256 verification passed.
- Bundle: `com.google.gemini`; Info.plist minimum OS: `16.0`.
- Six Mach-O images found: Gemini main executable, four app extensions (GeminiShareExtension, GeminiWidgets, NotificationServiceExtension, GeminiBroadcastUploadExtension), and SpotifyiOS.framework.
- Five images declare iOS 16.0; SpotifyiOS.framework declares iOS 12.0.
- All six were processed by `otool -L`, `otool -l` and `nm -u`; the log confirms six dependency/symbol records. The main executable has strong loads of newer framework families including AppIntents, PDFKit, PhotosUI, Charts, CoreTransferable and QuickLookThumbnailing, so lowering metadata alone cannot make it iOS 15 compatible.
- Artifact upload failed with repeated GitHub ArtifactService CreateArtifact request timeouts. This is an artifact transport failure, not a failure of the static audit itself.

The workflow has been changed to persist generated JSON reports in the repository and make the Actions artifact upload best-effort, so an artifact-service outage will not erase a successful audit.

## Current evidence and honest status

- Original IPA and initial Mach-O inventory: complete.
- Initial six-image dependency audit: complete, but it must be expanded to all nested binaries and load-command details for the standalone target.
- Encore upstream launch evidence on jailbroken iOS 15.8.8: confirmed, but **not applicable as proof of this delivery target**.
- Encore preflight: passed; source checks only.
- Encore Intel binary build: failed; no compatibility dylib or installable test package produced.
- Standalone TrollStore rewrite: not yet implemented.
- Non-jailbroken iOS 15 device test: not yet performed.
- No claim of iOS 15 compatibility is justified yet.

The next gate is a reproducible, read-only full-bundle audit on the verified `macos-26-intel` runner. Only after its report identifies a feasible set of standalone remedies should a patcher be written. The original IPA must remain unchanged.

## Follow-up dependency classification work (2026-12-31)

The audit pipeline now includes a separate static risk classifier. It distinguishes strong/weak/reexport loads and explicitly flags known post-iOS-15 framework families rather than treating every modern framework as equally fatal.

- `AppIntents`, `Charts`, `CoreTransferable` are iOS 16 framework families. If the app executable strongly loads them, they are launch blockers on iOS 15 until the load is removed/replaced or safely made optional.
- `DeclaredAgeRange` is newer still; a weak load may be survivable only if all runtime use is availability-guarded.
- `PhotosUI`, `PDFKit`, `QuickLookThumbnailing` need symbol/API-level review; their framework names alone do not prove the whole framework is unavailable on iOS 15.
- Extensions are classified independently. Disabling an extension is not assumed safe until host-app references and user-facing features are checked.

The classifier has regression tests for strong-vs-weak load parsing and framework extraction. The audit workflow runs those tests before downloading and inspecting the pinned IPA. Reports are uploaded as a best-effort artifact; the workflow no longer pushes generated reports back into `main`, avoiding non-fast-forward races.

**Important limitation:** the current report still inventories undefined symbols; it does not yet compare every symbol against iOS 15.8 SDK exports. The next technical gate is that symbol/API availability comparison, followed by a targeted patch plan. No IPA patch or device compatibility claim has been made.


A further tool, `scripts/compare_ios15_sdk.py`, has been added for the next gate. It indexes `.tbd` exports from an explicitly supplied iOS 15 SDK and compares them with the undefined symbols in the Mach-O audit. It intentionally labels misses as review candidates rather than definitive failures, because Objective-C selectors, Swift metadata and runtime behavior need separate analysis. The script has passed a Python syntax compilation check; it has not yet been run against an iOS 15.8 SDK or the Gemini report.
