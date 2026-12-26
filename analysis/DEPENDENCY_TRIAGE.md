# Dependency Triage — ChatGPT iOS 1.2026.342

**Input:** user-supplied, privately analyzed IPA; no binary or proprietary code is stored in this repository.  
**Inspection:** read-only Mach-O load-command and dyld bind-table analysis with LLVM 17.0.0.  
**Scope:** core `ChatGPT.framework/ChatGPT`; this is static evidence, not a runtime trace.

## 1. Weak-linked framework imports confirmed in the core framework

The core framework has weak load commands for all six frameworks below, and its dyld bind table contains actual imports from each. This is stronger evidence than a load-command-only inventory, but it still does not establish when the imports are invoked.

| Framework | Bind records / unique names | Imported capability family | OS compatibility signal | Current triage |
|---|---:|---|---|---|
| FoundationModels | 66 / 65 | Prompt representation, generated content, generation schemas/options, language-model sessions and responses | Apple documents Foundation Models as available starting with iOS 26. [Apple source](https://www.apple.com/newsroom/2025/09/apples-foundation-models-framework-unlocks-new-intelligent-app-experiences/) | Modern optional-feature candidate; must prove all use is guarded and not on launch path |
| AlarmKit | 69 / 69 | Alarm/timer models, schedules, authorization, schedule/pause/resume/cancel operations | New AlarmKit API documented in the WWDC25 generation. [Apple docs](https://developer.apple.com/documentation/AlarmKit) | Modern optional-feature candidate; must prove guarded |
| PaperKit | 56 / 56 | Markup view controllers, markup model/rendering, drawing and selection callbacks | Modern markup framework; exact minimum OS for every imported symbol not established in this pass. [Apple docs](https://developer.apple.com/documentation/paperkit) | Likely separable UI feature, but no call-path proof yet |
| Speech | 38 / 38 | SpeechTranscriber, SpeechAnalyzer, asset installation, transcription results | The imports are the newer analyzer/transcriber API family, not merely the long-standing Speech framework. [Apple docs](https://developer.apple.com/documentation/speech) | Voice/transcription feature candidate; determine whether these APIs are touched by normal voice/chat initialization |
| DeclaredAgeRange | 26 / 26 | Age-range request, lower/upper bounds, declaration source and parental-control state | Apple age-assurance documentation targets iOS 26-era APIs. [Apple docs](https://developer.apple.com/documentation/DeclaredAgeRange) | Potential compliance/onboarding path; cannot assume optional until launch and region gating are traced |
| ManagedApp | 4 / 4 | Managed configuration provider | Apple WWDC25 session says ManagedApp is available in iOS 18.4. [Apple WWDC25](https://developer.apple.com/videos/play/wwdc2025/203/) | Not available on iOS 15/16; likely enterprise-management feature, but must verify guarded use |

The record count is the number of dyld bind entries associated with the framework; unique names are deduplicated symbol names. These counts are not function-call counts.

## 2. What this proves — and what it does not

**Proved by static binary evidence**
- Each of the six weak-linked frameworks has real symbol imports in the core framework.
- The imported symbol families identify concrete feature areas; these are not merely unused framework names in the dependency list.
- Weak linking prevents a missing weak framework from automatically being treated like a missing strong dependency by dyld, but it does not make direct use of unavailable symbols safe.

**Not proved**
- Whether the app has correct `@available` / runtime availability guards around every use.
- Whether any of these imports are reached during app launch, login, chat rendering, or voice-session setup.
- Whether the framework's Swift metadata, protocol conformances, generic witnesses, or static initializers cause earlier resolution requirements.
- Whether iOS 15/16 dyld can load the complete binary after any hypothetical patch.
- Whether replacing a framework or deleting a feature would preserve app behavior.

## 3. Strong-link risk remains a separate blocker

The core framework also has numerous strong links to system frameworks, including AppIntents, ActivityKit, FinanceKit, MarketplaceKit, SwiftUI, UIKit, WebKit, VisionKit and others. The main app executable independently links AppIntents and ActivityKit strongly. A strong link to a framework absent on the target OS is a loader-level risk even before the app reaches the feature that uses it.

The next pass must therefore build two distinct inventories:
1. **Loader-critical:** strong-linked frameworks and Swift runtime libraries absent from iOS 15/16.
2. **Feature-gated:** weak-linked frameworks and imported symbols, with evidence of availability guards and call sites.

Do not merge these into one undifferentiated list of "unsupported APIs".

## 4. Engineering decision

No compatibility patch is justified yet. The correct next experiment is a narrow loader/startup proof of concept against the actual target OS, after identifying the minimum set of strong dependencies that must be removed, back-deployed, or replaced. The app's Info.plist and Mach-O deployment targets cannot be treated as the only compatibility barriers.

## 5. Reproducibility

Commands used for this pass:
- `llvm-objdump --macho --dylibs-used ChatGPT.framework/ChatGPT`
- `llvm-objdump --macho --dyld-info ChatGPT.framework/ChatGPT`

The dyld output was filtered to binding records (not rebase records), then grouped by imported dylib. No IPA, executable, complete symbol dump, or proprietary source is included here.


## 6. Strong-linked frameworks that postdate the target OS

A separate pass over `llvm-objdump --macho --dylibs-used` shows that several newer system frameworks are **strong-linked** by the core ChatGPT framework. This is a different and more immediate risk than the weak-linked feature imports above.

| Strong-linked dependency | Evidence from Apple platform documentation | iOS 15 | iOS 16.2 | Loader-risk assessment |
|---|---|---:|---:|---|
| AppIntents | Introduced as a new framework for iOS 16 in Apple's WWDC22 session. [Apple WWDC22](https://developer.apple.com/videos/wwdc2022/102/) | Absent | Present | Potential strong-link blocker on iOS 15 |
| ActivityKit | Apple says ActivityKit was introduced for iOS 16.1. [Apple Developer News](https://developer.apple.com/news/?id=ttuz9vwq) | Absent | Present | Potential strong-link blocker on iOS 15 |
| FinanceKit | Apple documents a requirement of iOS 17.4 or later for its U.S. availability. [Apple FinanceKit requirements](https://developer.apple.com/financekit/) | Absent | Absent | Potential strong-link blocker on both target versions |
| MarketplaceKit | Apple documents alternative distribution support on iOS 17.4; its installation documentation uses iOS 17.4 as the platform version. [Apple alternative distribution support](https://developer.apple.com/la/support/alternative-app-marketplace-in-the-eu/) | Absent | Absent | Potential strong-link blocker on both target versions |
| Observation Swift runtime | Apple documents SwiftUI Observation support starting with iOS 17. [Apple Developer Documentation](https://developer.apple.com/documentation/SwiftUI/Migrating-from-the-observable-object-protocol-to-the-observable-macro) | Absent | Absent | Potential strong-link blocker on both target versions |

The first four framework names above were confirmed in the core framework's load-command list; AppIntents and ActivityKit are also directly linked by the main app executable. The `libswiftObservation.dylib` strong dependency is a Swift runtime library, distinct from the Objective-C `Observation.framework` naming used in documentation. The platform-version inference is based on Apple's documented introduction/availability of the corresponding technology; exact symbol-by-symbol availability remains to be mapped.

**Implication:** for iOS 16.2, the strong FinanceKit, MarketplaceKit, and Observation runtime links are now the highest-priority loader investigation. For iOS 15, AppIntents and ActivityKit add further missing strong dependencies. If dyld treats these dependencies as required at process launch (as expected for strong load commands), changing the app's minimum-OS metadata alone cannot overcome them.

This remains a static loader-risk assessment, not a device-confirmed launch failure. The next decisive test is to construct a minimal, legally obtained test binary or a controlled compatibility harness that isolates the relevant load commands on an actual iOS 15 and iOS 16.2 runtime. Do not strip these dependencies from the app until their symbols, initialization side effects, and feature use have been mapped.
