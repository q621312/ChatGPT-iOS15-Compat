# Release IPA loader-risk graph — Run 21

Date: 2026-12-27  
Release under test: `ChatGPT_1.2026.342.ipa`  
Bundle/version/build: `com.openai.chat` / `1.2026.342` / `48893747825`  
IPA SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`  
Info.plist `MinimumOSVersion`: `18.0`

## Execution evidence

The actual pinned Release IPA was downloaded and hash-verified in GitHub Actions. Both the sanitized startup trace and `scripts/compat_loader_graph.py` completed successfully. The IPA and extracted Mach-O files were removed in the workflow; no binary artifact was uploaded.

- Workflow: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52125718745
- Commit: `c205004f855dd69e0c81830641d287c6e57f75a7`

## Target-specific missing strong dependencies

The tool evaluates load-command install names against the curated OS-availability baseline for each target. It reports direct linked dependencies; it does not emulate dyld or prove runtime symbol use.

### iOS 15.0 — 12 affected iOS binaries

| Binary | Strong-linked dependencies unavailable on target |
|---|---|
| `ChatGPT.app/ChatGPT` | AppIntents, ActivityKit, libswiftObservation.dylib |
| `PlugIns/Widgets.appex/Widgets` | AppIntents, ActivityKit |
| `PlugIns/VoiceScreenSharing.appex/VoiceScreenSharing` | libswiftObservation.dylib |
| `PlugIns/NotificationServiceExtension.appex/NotificationServiceExtension` | AppIntents |
| `PlugIns/MessagesExtension.appex/MessagesExtension` | AppIntents, libswiftObservation.dylib |
| `PlugIns/ShareExtension.appex/ShareExtension` | AppIntents, libswiftObservation.dylib |
| `PlugIns/AskChatGPTActionExtension.appex/AskChatGPTActionExtension` | AppIntents, libswiftObservation.dylib |
| `Extensions/FinanceKitBackgroundDeliveryExtension.appex/FinanceKitBackgroundDeliveryExtension` | AppIntents |
| `Frameworks/ChatGPTFinanceExperianImplementation.framework/ChatGPTFinanceExperianImplementation` | AppIntents, libswiftObservation.dylib |
| `Frameworks/ExperianIDVerifySDK.framework/ExperianIDVerifySDK` | libswiftObservation.dylib |
| `Frameworks/OpenAIXPlat.framework/OpenAIXPlat` | libswiftObservation.dylib |
| `Frameworks/ChatGPT.framework/ChatGPT` | AppIntents, ActivityKit, FinanceKit, MarketplaceKit, libswiftObservation.dylib |

### iOS 16.2 — 9 affected iOS binaries

| Binary | Strong-linked dependencies unavailable on target |
|---|---|
| `ChatGPT.app/ChatGPT` | libswiftObservation.dylib |
| `PlugIns/VoiceScreenSharing.appex/VoiceScreenSharing` | libswiftObservation.dylib |
| `PlugIns/MessagesExtension.appex/MessagesExtension` | libswiftObservation.dylib |
| `PlugIns/ShareExtension.appex/ShareExtension` | libswiftObservation.dylib |
| `PlugIns/AskChatGPTActionExtension.appex/AskChatGPTActionExtension` | libswiftObservation.dylib |
| `Frameworks/ChatGPTFinanceExperianImplementation.framework/ChatGPTFinanceExperianImplementation` | AppIntents, libswiftObservation.dylib |
| `Frameworks/ExperianIDVerifySDK.framework/ExperianIDVerifySDK` | libswiftObservation.dylib |
| `Frameworks/OpenAIXPlat.framework/OpenAIXPlat` | libswiftObservation.dylib |
| `Frameworks/ChatGPT.framework/ChatGPT` | FinanceKit, MarketplaceKit, libswiftObservation.dylib |

## Whole iOS Mach-O inventory

The graph includes 17 iOS Mach-O images (watchOS slices are excluded). Direct load-command counts and embedded-framework edge counts:

| Image | Minimum OS | Direct dependencies | Embedded edges |
|---|---:|---:|---:|
| Main app executable | 18.0 | 62 | 5 |
| ChatGPTSearchSafariExtension | 18.0 | 21 | 0 |
| Widgets | 18.0 | 58 | 5 |
| VoiceScreenSharing | 18.0 | 38 | 1 |
| NotificationServiceExtension | 18.0 | 54 | 5 |
| MessagesExtension | 18.0 | 52 | 5 |
| ShareExtension | 18.0 | 58 | 5 |
| AskChatGPTActionExtension | 18.0 | 58 | 5 |
| FinanceKitBackgroundDeliveryExtension | 18.0 | 49 | 5 |
| LinkKit | 14.0 | 41 | 0 |
| ChatGPTFinanceExperianImplementation | 18.0 | 47 | 6 |
| ExperianIDVerifySDK | 17.0 | 24 | 0 |
| OpenAIXPlat | 18.0 | 62 | 1 |
| libswiftCompatibilitySpan | 12.2 | 3 | 0 |
| LiveKitWebRTC | 13.0 | 17 | 0 |
| Lottie | 13.0 | 33 | 0 |
| ChatGPT.framework | 18.0 | 150 | 4 |

## Compatibility implications

1. **The main executable has a target-specific hard loader risk on both targets.** iOS 15.0 has three unavailable strong dependencies; iOS 16.2 still has the Observation runtime dependency.
2. **The core ChatGPT.framework has a larger dependency barrier.** On iOS 15.0 it has five unavailable strong dependencies. On iOS 16.2 it still has FinanceKit, MarketplaceKit, and Observation.
3. **The app bundle minimum is not a single plist-only problem.** Twelve iOS images declare minimum OS 18.0, including the main executable and core framework. Rewriting the plist cannot lower Mach-O build targets or supply unavailable system libraries.
4. **Extension-only dependencies must be separated from the normal foreground launch path.** The inventory identifies extension risks but does not imply all extensions load during ordinary app launch.
5. **Strong load commands establish a dyld dependency risk, not proof that every imported symbol is called.** The current analysis does not claim that weak links are safe, that runtime availability guards exist, or that the app can launch after patching.

## Next engineering priority

Before any binary modification, establish the exact load graph for the main executable and `ChatGPT.framework`, identify which missing dependencies are direct vs embedded/transitive, and map imports/symbol references to their owning images. Then inspect whether each dependency can be conditionally isolated without changing public app behavior. Any proposed compatibility patch must be validated against the untouched pinned binary first and later tested on real iOS 15 and 16.2 devices. This report is static analysis only; no IPA was modified, re-signed, or device-tested.
