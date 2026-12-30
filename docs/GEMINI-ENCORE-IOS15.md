# Gemini iOS 15 compatibility: Encore-Lite integration notes

Date: 2026-12-31

## Verified input

- Bundle ID: `com.google.gemini`
- Version/build: `1.2026.1762302 / 1.2026.1762302.0`
- Source IPA: release asset `v2026/Gemini.ipa`
- Source SHA-256: `5f0f034f21adc8d381670fad20a637f17f51e13fe08ddb12aab95982a85d8114`
- The app's main executable is decrypted (`cryptid=0`).
- The app and five of its six Mach-O images declare iOS 16.0; SpotifyiOS.framework declares iOS 12.0.

## Encore-Lite finding

The upstream `px86-dev/Encore-Lite` project explicitly lists Gemini among apps that open to their own screens on an iPhone 6s running iOS 15.8.8. Its iOS 15 notes describe a real compatibility path, not merely a MinimumOSVersion edit:

1. Rewrite Mach-O two-level import ordinals so missing imports resolve from a shared compatibility library.
2. Inject a strong `LC_LOAD_DYLIB` for the compatibility library.
3. Backport selected iOS 16 Swift runtime, Foundation, SwiftUI and UIKit APIs.
4. Weak-link unresolved APIs that are not implemented, with the important limitation that calling such a symbol may still crash.
5. Handle iOS 15 Swift overlay/provider differences and protocol requirement descriptors.
6. Patch metadata and code signatures as part of the app adaptation.

Upstream references:
- https://github.com/px86-dev/Encore-Lite
- https://github.com/px86-dev/Encore-Lite/blob/main/docs/IOS15.md
- https://github.com/px86-dev/Encore-Lite/blob/main/docs/REWRITE-IOS16.md
- https://github.com/px86-dev/Encore-Lite/blob/main/scripts/patch_app_ios15.py

## Important deployment boundary

The upstream iOS 15 documentation says the supported deployment path is the on-device tweak on a jailbroken iOS 15 device (ElleKit, AppSync Unified, ldid and launchctl). It explicitly says exporting a standalone adapted IPA is not available on iOS 15. The offline `patch_app_ios15.py` helper is documented as a minimal test/diagnostic patcher and requires a locally built iOS 15.6 compatibility dylib plus iOS 15.6 provider declarations. It must not be represented as a supported, jailbreak-free TrollStore output.

Therefore:
- **Jailbroken iOS 15:** Encore-Lite is a proven route worth testing against this Gemini build.
- **TrollStore-only / no jailbreak on iOS 15:** upstream does not claim a supported standalone export path. Do not promise that embedding the dylib alone will work.
- **iOS 16:** upstream Encore's main target and export workflow are different; validate separately rather than assuming the iOS 15 path applies unchanged.

## This IPA's audit findings

The GitHub Actions dependency/API audit completed successfully (run 52787891887). It found six Mach-O images:

| Image | Minimum iOS | Linked libraries | Undefined symbol lines |
|---|---:|---:|---:|
| GeminiShareExtension | 16.0 | 8 | 167 |
| GeminiWidgets | 16.0 | 36 | 2,154 |
| NotificationServiceExtension | 16.0 | 29 | 902 |
| GeminiBroadcastUploadExtension | 16.0 | 32 | 508 |
| SpotifyiOS.framework | 12.0 | 10 | 109 |
| Gemini main executable | 16.0 | 109 | 7,923 |

The main executable strongly links several newer framework families, including AppIntents, PDFKit, PhotosUI, Charts, CoreTransferable and QuickLookThumbnailing. WidgetKit and ActivityKit are weak-linked in the main executable, while AppIntents is strong-linked. The widget extension strongly links AppIntents and SwiftUI. A metadata-only minimum-version change is not a compatibility implementation.

## Next engineering steps

1. Keep the original IPA immutable and work on a separate candidate copy.
2. Pin an Encore-Lite upstream commit/release in the compatibility tooling; record its license and exact revision.
3. Compare every Mach-O import against the iOS 15.6 provider set and the actual EncoreApps16 exports. Classify each import as host-provided, backported, weak/unimplemented, or unresolved.
4. Start with the main executable. Treat optional extensions as a separate scope; only disable an extension after confirming the host app does not require its embedded executable at launch.
5. Run Encore's own iOS 15 fixture and package checks before attempting a Gemini rewrite.
6. Produce a candidate only when the compatibility dylib, provider declarations, import rewrite, signing, and post-patch audit are all available. Do not label it iOS 15 compatible until device launch and basic chat are tested.

## Current status

- Baseline IPA inventory: complete.
- Per-image dependency and undefined-symbol audit: complete.
- Encore-Lite source and iOS 15 deployment model: inspected.
- Gemini binary rewrite using Encore: not yet performed.
- Gemini candidate IPA: not yet produced.
- Gemini iOS 15 device test: not yet performed.
