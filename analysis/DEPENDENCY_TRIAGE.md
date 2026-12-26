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
| AppIntents | Introduced as a new framework for iOS 16 in Apple's WWDC22 session. [Apple WWDC22](https://developer.apple.com/videos/play/wwdc2022/102/) | Absent | Present | Potential strong-link blocker on iOS 15 |
| ActivityKit | Apple says ActivityKit was introduced for iOS 16.1. [Apple Developer News](https://developer.apple.com/news/?id=ttuz9vwq) | Absent | Present | Potential strong-link blocker on iOS 15 |
| FinanceKit | Apple documents a requirement of iOS 17.4 or later for its U.S. availability. [Apple FinanceKit requirements](https://developer.apple.com/financekit/) | Absent | Absent | Potential strong-link blocker on both target versions |
| MarketplaceKit | Apple documents alternative distribution support on iOS 17.4; its installation documentation uses iOS 17.4 as the platform version. [Apple alternative distribution support](https://developer.apple.com/la/support/alternative-app-marketplace/) | Absent | Absent | Potential strong-link blocker on both target versions |
| Observation Swift runtime | Apple documents SwiftUI Observation support starting with iOS 17. [Apple Developer Documentation](https://developer.apple.com/documentation/SwiftUI/Migrating-from-the-observable-object-protocol-to-the-observable-macro) | Absent | Absent | Potential strong-link blocker on both target versions |

The first four framework names above were confirmed in the core framework's load-command list; AppIntents and ActivityKit are also directly linked by the main app executable. The `libswiftObservation.dylib` strong dependency is a Swift runtime library, distinct from the Objective-C `Observation.framework` naming used in documentation. The platform-version inference is based on Apple's documented introduction/availability of the corresponding technology; exact symbol-by-symbol availability remains to be mapped.

**Implication:** for iOS 16.2, the strong FinanceKit, MarketplaceKit, and Observation runtime links are now the highest-priority loader investigation. For iOS 15, AppIntents and ActivityKit add further missing strong dependencies. If dyld treats these dependencies as required at process launch (as expected for strong load commands), changing the app's minimum-OS metadata alone cannot overcome them.

This remains a static loader-risk assessment, not a device-confirmed launch failure. The next decisive test is to construct a minimal, legally obtained test binary or a controlled compatibility harness that isolates the relevant load commands on an actual iOS 15 and iOS 16.2 runtime. Do not strip these dependencies from the app until their symbols, initialization side effects, and feature use have been mapped.

## 7. Direct load-command audit of the main executable and core framework

A follow-up audit inspected the actual Mach-O load commands of both:
- `Payload/ChatGPT.app/ChatGPT` (main executable)
- `Payload/ChatGPT.app/Frameworks/ChatGPT.framework/ChatGPT` (core framework)

The counts below come from parsing the load commands, not inferring linkage from the dyld bind table.

| Binary | Strong `LC_LOAD_DYLIB` dependencies | Weak `LC_LOAD_WEAK_DYLIB` dependencies | Relevant strong links |
|---|---:|---:|---|
| Main executable | 34 | 28 | AppIntents, ActivityKit, `libswiftObservation.dylib` |
| ChatGPT.framework | 127 | 24 | AppIntents, ActivityKit, FinanceKit, MarketplaceKit, `libswiftObservation.dylib` |

The same modern dependencies are not all in the same binary:
- **iOS 16.2 risk:** FinanceKit and MarketplaceKit are strong-linked by the core framework; `libswiftObservation.dylib` is strong-linked by both the main executable and core framework.
- **Additional iOS 15 risk:** AppIntents and ActivityKit are strong-linked by both binaries.
- **Weak-linked examples:** AlarmKit is weak-linked by both; FoundationModels, ManagedApp, PaperKit, and Speech are weak-linked by the core framework.

No FinanceKit, MarketplaceKit, or `libswiftObservation.dylib` binary was found packaged inside the inspected IPA. This is consistent with them being expected from the OS, not app-private embedded libraries.

Apple's launch documentation states that dyld loads the executable and its dependent libraries before the app's code runs. Apple's Mach-O header defines `LC_LOAD_WEAK_DYLIB` as a dependency allowed to be missing, whereas `LC_LOAD_DYLIB` is the ordinary required load command. [Apple launch-time dependency guidance](https://developer.apple.com/documentation/xcode/reducing-your-app-s-launch-time) · [Apple/XNU Mach-O load-command definitions](https://github.com/apple/darwin-xnu/blob/main/EXTERNAL_HEADERS/mach-o/loader.h).

**Important limitation:** this audit establishes required load-command dependencies in the inspected files, but does not itself prove what exact diagnostic a particular iOS 15/16 dyld build will emit, or whether a given system image supplies a compatibility stub. Device-side confirmation is still needed.

### Tooling

`scripts/report_linkage.py` now reports load-command counts and focused dependencies for the main executable and core framework from a privately held IPA. It reuses the existing read-only IPA/Mach-O parser and can emit JSON for later comparison. Example:

```sh
python scripts/report_linkage.py /path/to/private.ipa --json linkage.json
```

The IPA itself must remain local and is not required in CI.

## 8. Full 19-binary inventory: dependency risk also appears in bundled extensions

The IPA contains 19 Mach-O binaries. A further read-only scan ran `llvm-objdump --macho --dylibs-used` against every candidate, not only the main executable and ChatGPT.framework. The scan found these additional strong-link occurrences:

| Mach-O binary | Strong-linked newer dependencies observed |
|---|---|
| Widgets.appex | AppIntents, ActivityKit, `_AppIntents_SwiftUI` |
| VoiceScreenSharing.appex | `libswiftObservation.dylib` |
| NotificationServiceExtension.appex | AppIntents |
| MessagesExtension.appex | AppIntents, `libswiftObservation.dylib` |
| ShareExtension.appex | AppIntents, `libswiftObservation.dylib` |
| AskChatGPTActionExtension.appex | AppIntents, `libswiftObservation.dylib` |
| FinanceKitBackgroundDeliveryExtension.appex | AppIntents |
| ChatGPT Watch app | `libswiftObservation.dylib` (watchOS binary; not an iOS target) |
| ChatGPTFinanceExperianImplementation.framework | AppIntents, `libswiftObservation.dylib` |
| ExperianIDVerifySDK.framework | `libswiftObservation.dylib` |
| OpenAIXPlat.framework | `libswiftObservation.dylib` |
| ChatGPT.framework | AppIntents, ActivityKit, FinanceKit, MarketplaceKit, `libswiftObservation.dylib` |
| Main ChatGPT executable | AppIntents, ActivityKit, `libswiftObservation.dylib` |

The remaining Mach-O binaries did not show the listed modern strong-link dependencies in this targeted scan. This does **not** mean they are free of other iOS 15/16 incompatibilities.

### Why this matters

- `OpenAIXPlat.framework` is itself a strong-linked dependency of the app/core load graph and has a strong `libswiftObservation.dylib` load command. The Observation runtime is therefore not confined to one optional finance or extension component.
- Several extensions independently carry AppIntents and/or Observation strong links. Disabling a UI entry point in the main app would not automatically remove these dependencies from the extension executables.
- Extensions may be loaded only when the corresponding system feature is invoked; their presence is not proof that every extension is loaded during normal app launch. The main executable's and its required framework dependency graph remain the first priority.
- The finance-related extension also needs its own analysis. A feature may be isolated in a separate extension, but its load commands still need to be compatible with the OS on which that extension can be installed or invoked.

The report tool now accepts `--all-binaries` to audit all Mach-O entries in the private IPA:

```sh
python scripts/report_linkage.py /path/to/private.ipa --all-binaries --json all-linkage.json
```

This inventory is static. Runtime module enumeration on an actual device is the next complementary step; static load commands do not reveal which lazily invoked or extension-only code paths are exercised in a given session.

## 9. Symbol-level confirmation for the strong-linked modern dependencies

The dyld bind tables were also grouped by imported library for the main executable, ChatGPT.framework, and OpenAIXPlat.framework. Counts below are bind records / distinct imported symbol names. These are symbol references, not counts of source-level call sites.

| Binary | Framework | Bind records / unique names | Representative imported API family |
|---|---|---:|---|
| Main executable | AppIntents | 360 / 357 | AppIntent, shortcut phrases/builders, dependency injection, shortcut provider |
| Main executable | ActivityKit | 3 / 3 | Activity authorization state |
| Main executable | Observation runtime | 9 / 8 | Observable protocol, registrar access/mutation tracking |
| ChatGPT.framework | ActivityKit | 96 / 68 | Live Activity state/content updates, push-token updates, update/end |
| ChatGPT.framework | FinanceKit | 23 / 23 | FinanceStore, authorization, account/transaction background delivery |
| ChatGPT.framework | MarketplaceKit | 8 / 8 | App distributor and current distribution channel |
| ChatGPT.framework | AppIntents | 7 / 7 | Intent dependency manager, indexed entities, live activity intent |
| ChatGPT.framework | Observation runtime | 207 / 9 | Observation registrar and tracking; repeated bind sites |
| OpenAIXPlat.framework | Observation runtime | 8 / 8 | Observation registrar access/mutation tracking |

This narrows the engineering hypotheses:
- AppIntents is not merely a transitive framework name: the main executable contains a substantial set of imported AppIntents symbols.
- ActivityKit usage is concentrated in ChatGPT.framework (96 bind records), while the main executable also imports the authorization-info API.
- FinanceKit imports cover both authorization and background-delivery configuration. This is consistent with a dedicated finance/background-delivery feature, but does not prove that the feature is startup-critical.
- MarketplaceKit imports are comparatively narrow and concern distribution-channel identification. This may be easier to isolate than the Observation runtime, but call-site and initialization analysis is still required.
- Observation appears across the main executable, ChatGPT.framework, and OpenAIXPlat.framework. Its use is therefore distributed across the main dependency graph rather than isolated in one optional extension.

The next analysis step is to map these imported symbols to their referencing sections/functions where possible, then correlate those references with Swift metadata, Objective-C class metadata, and static initializer sections. A symbol bind alone does not reveal whether the associated code executes during launch.

## 10. Static initializer and runtime-metadata inventory

A new read-only parser, `scripts/audit_initializers.py`, inspected the Mach-O section tables of the main executable, ChatGPT.framework, and OpenAIXPlat.framework. It recognizes both legacy `__mod_init_func` pointer sections and the newer `__TEXT,__init_offsets` representation. Apple documents that static initializers can run before `main()`; the `__init_offsets` section stores 32-bit image-relative offsets rather than ordinary rebased function pointers. [Apple launch-time initializer guidance](https://developer.apple.com/documentation/xcode/reducing-your-app-s-launch-time) · [LLVM Mach-O init-offset implementation](https://llvm.googlesource.com/llvm-project/lld/+/517e171d5bd3f493e5ec99a6a39db5663f6511d5/MachO/SyntheticSections.cpp).

### Observed initializer entries

| Binary | Recognized initializer section | Entries |
|---|---|---:|
| Main ChatGPT executable | None found (`__mod_init_func` / `__init_offsets`) | 0 |
| ChatGPT.framework | `__TEXT,__init_offsets` | 7 |
| OpenAIXPlat.framework | `__TEXT,__init_offsets` | 26 |

The seven core-framework image-relative offsets are:
`0x976e554`, `0x9778970`, `0x978fc84`, `0x97a610c`, `0x9ad0aa8`, `0x9ad0b50`, and `0x9ad0b94`.

The 26 OpenAIXPlat offsets are emitted in the script's JSON report. The first 17 entries do not have an exact matching symbol in the available symbol table; nearby-symbol guesses are deliberately not treated as initializer identities. For the remaining entries, the nearest preceding symbol can be far away and is not proof of function identity. The script reports this evidence without pretending to have symbolicated the initializer functions.

### Objective-C and Swift metadata sections

The same section inventory found:
- Main executable: `__objc_classlist` is 88 bytes (11 pointer-sized slots); no `__objc_nlclslist` section was present in this binary.
- ChatGPT.framework: `__objc_classlist` is 47,472 bytes (5,934 pointer-sized slots); `__objc_nlclslist` is 40 bytes (5 slots).
- OpenAIXPlat.framework: `__objc_classlist` is 9,808 bytes (1,226 pointer-sized slots); `__objc_nlclslist` is 144 bytes (18 slots).

These are section-size-derived pointer-slot estimates, not verified counts of unique runtime classes. The core framework also has extensive Swift metadata sections, including `__swift5_typeref` (11,774,832 bytes), `__swift5_fieldmd` (3,361,476 bytes), and `__constg_swiftt` (2,763,664 bytes). OpenAIXPlat has the same categories of Swift metadata at smaller scale. Metadata presence and size are not, by themselves, proof that a particular modern API is executed at startup.

### What this changes in the investigation

1. The main executable itself does not expose a recognized static-initializer section in this pass, but this does not mean its dependency graph has no pre-main work: required dynamic frameworks initialize in dependency order.
2. Both core frameworks have explicit initializer entries. These must be identified and inspected before attempting to remove or rewrite their dependencies.
3. The `__objc_nlclslist` entries make Objective-C non-lazy class registration a specific next target, alongside the Swift metadata and the imported-symbol reference map.
4. The current static parser cannot decode chained-fixup pointers in legacy `__mod_init_func` sections and cannot prove execution order or runtime reachability. No initializer has been executed or patched.

Reproduce locally with the privately held IPA:

```sh
python scripts/audit_initializers.py /path/to/private.ipa --json initializer-report.json
```

The IPA and generated full binary dumps must remain private. The script itself contains no proprietary binary content.


## 11. Startup-plugin metadata connects modern APIs to the launch lifecycle

A targeted string-table and Swift-symbol demangling pass over the main executable found the following registration factories and their declared plugin protocols:

| Demangled factory | Declared return type | Compatibility relevance |
|---|---|---|
| `ChatGPTStartup.ChatGPTStartupObservationPluginRegistration.make(dependencies:)` | `AppLifecycleInterface.ApplicationWillFinishLaunchingPlugin` | Observation-related plugin is explicitly associated with the will-finish-launching lifecycle |
| `ChatGPT.ChatGPTIntentLaunchPluginRegistration.make(dependencies:)` | `AppLifecycleInterface.ApplicationWillFinishLaunchingPlugin` | AppIntents-related launch plugin is explicitly associated with the same lifecycle |
| `ChatGPTWatchPhone.WatchLinkLaunchPluginRegistration.make(dependencies:)` | `AppLifecycleInterface.ApplicationWillFinishLaunchingPlugin` | Watch-link startup integration |
| `ChatGPT.ChatGPTWindowSceneLifecyclePluginRegistration.make(dependencies:)` | `AppLifecycleInterface.ApplicationWillFinishLaunchingPlugin` | Window/scene lifecycle integration |
| `ChatGPTFinanceChatGPTHost.FinanceKitPeriodicSyncStartupPluginRegistration.make(dependencies:)` | `AppLifecycleStartupInterface.MainSceneStartupPlugin` | FinanceKit periodic-sync integration is represented as a startup plugin |

The same main executable also contains the concrete type name `ChatGPTStartupObservationPlugin`, generated registry conformance names for the workspace metadata observation plugin, and the FinanceKit periodic-sync plugin registration. These names were obtained from the private binary's string/symbol metadata and demangled with Swift's demangler; they are not copied into the public repository as a full binary dump.

**Interpretation:** this is stronger evidence than merely finding an imported framework symbol. Observation and AppIntents have named plugin factories whose declared lifecycle protocol is `ApplicationWillFinishLaunchingPlugin`; FinanceKit periodic sync has a named main-scene startup plugin factory. Therefore these dependencies cannot yet be classified as purely isolated, user-invoked features. They are wired into startup-plugin architecture at the metadata/type level.

**Limitations:** a factory's presence and declared return type do not prove that the factory is always invoked, that its plugin body executes on every launch, or that the feature is enabled for every account/region. This is not a runtime call trace. The next decisive static step is to map these factory references and plugin registry construction sites to code ranges, then determine whether their creation/execution is conditional. Until then, the launch-path risk should be treated as elevated, not proven.

The result strengthens the priority order:
1. Map the main executable's Observation and AppIntents launch-plugin registry paths.
2. Map the core framework's Observation-related imports to the startup plugin implementation.
3. Determine whether FinanceKit startup registration is gated before any unavailable FinanceKit symbol is touched.
4. Only then design a narrow compatibility harness; do not strip frameworks or initializer entries based solely on this evidence.
