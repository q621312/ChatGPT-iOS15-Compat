# Baseline Binary Inventory — ChatGPT iOS 1.2026.342

**Analysis input:** privately held `ChatGPT_1.2026.342_ios_decrypted.ipa`  
**Bundle:** `com.openai.chat`  
**App version/build:** `1.2026.342` / `48893747825`  
**Info.plist MinimumOSVersion:** `18.0`  
**Archive check:** ZIP integrity passed; 2,802 entries; no corrupt member reported.  
**Method:** read-only Python parser for 64-bit Mach-O and FAT load commands; no app binary is included in this repository.

## 1. Mach-O inventory

The archive contains 19 detected 64-bit Mach-O executables/framework binaries. Their declared deployment targets group as follows:

| Platform / minimum OS | Binary count | Interpretation |
|---|---:|---|
| iOS 18.0 | 12 | Main app, core framework, OpenAIXPlat, finance implementation, and multiple app extensions |
| iOS 17.0 | 1 | ExperianIDVerifySDK |
| iOS 14.0 | 1 | LinkKit |
| iOS 13.0 | 2 | LiveKitWebRTC and Lottie |
| iOS 12.2 | 1 | libswiftCompatibilitySpan.dylib |
| watchOS 26.0 | 2 | Watch app and watch complications extension |

The 19 count is a count of Mach-O files, not a count of every embedded resource or framework directory. The parser reads the binary load commands; it does not disassemble code or prove runtime API availability.

### iOS 18.0 binaries observed

- `Payload/ChatGPT.app/ChatGPT`
- `Payload/ChatGPT.app/Frameworks/ChatGPT.framework/ChatGPT`
- `Payload/ChatGPT.app/Frameworks/OpenAIXPlat.framework/OpenAIXPlat`
- `Payload/ChatGPT.app/Frameworks/ChatGPTFinanceExperianImplementation.framework/ChatGPTFinanceExperianImplementation`
- `Payload/ChatGPT.app/PlugIns/ChatGPTSearchSafariExtension.appex/ChatGPTSearchSafariExtension`
- `Payload/ChatGPT.app/PlugIns/Widgets.appex/Widgets`
- `Payload/ChatGPT.app/PlugIns/VoiceScreenSharing.appex/VoiceScreenSharing`
- `Payload/ChatGPT.app/PlugIns/NotificationServiceExtension.appex/NotificationServiceExtension`
- `Payload/ChatGPT.app/PlugIns/MessagesExtension.appex/MessagesExtension`
- `Payload/ChatGPT.app/PlugIns/ShareExtension.appex/ShareExtension`
- `Payload/ChatGPT.app/PlugIns/AskChatGPTActionExtension.appex/AskChatGPTActionExtension`
- `Payload/ChatGPT.app/Extensions/FinanceKitBackgroundDeliveryExtension.appex/FinanceKitBackgroundDeliveryExtension`

## 2. Immediate conclusion

The minimum-OS barrier is not confined to the app's `Info.plist`: the main executable and the core `ChatGPT.framework` both declare iOS 18.0. `OpenAIXPlat` and several extensions also declare iOS 18.0. Consequently, a plist-only change cannot make this build an iOS 15/16-compatible native app.

The lower deployment targets on LinkKit, LiveKitWebRTC, Lottie, and the Swift compatibility library are useful, but they do not remove the iOS 18 requirement imposed by the main executable and core framework.

## 3. Core framework link-command findings

The core `ChatGPT.framework/ChatGPT` has 150 dylib load commands in this inspection. It contains a large set of strong framework links and a smaller weak-linked set.

Examples of strong-linked system frameworks include AppIntents, ActivityKit, FinanceKit, MarketplaceKit, VisionKit, WidgetKit, SwiftUI, UIKit, Foundation, WebKit, AVFoundation, and many others. Examples of weak-linked frameworks include AlarmKit, DeclaredAgeRange, FoundationModels, ManagedApp, PaperKit, and Speech.

**Important distinction:** a strong load command is a loader-level dependency, but its presence alone does not prove that every symbol is used on the app's startup path or that the framework is unavailable on iOS 15/16. Conversely, weak linking avoids a hard loader dependency only when code checks availability and safely avoids unavailable symbols. Symbol-level inspection and runtime tests are still required.

## 4. Recommended next investigation

1. Inspect the main executable and core framework for undefined symbols and symbol availability annotations.
2. Resolve the deployment-introduction versions for the strong-linked frameworks and symbols, prioritizing APIs introduced after iOS 16.
3. Identify which linked frameworks are actually required on the initial app launch path versus optional feature modules.
4. Inspect Swift runtime and concurrency dependencies, including the compatibility-span library and newer Swift runtime libraries.
5. Only after this dependency map exists, design a narrow loader/startup proof of concept. Do not patch every minimum-OS field blindly.

## 5. Confidence and limitations

- **High confidence:** Info.plist says iOS 18.0; the listed Mach-O load commands report the deployment targets above; ZIP integrity check passed.
- **Not yet established:** whether changing selected load commands would permit installation; whether the dynamic loader would resolve all dependencies on iOS 15/16; whether the app can launch; whether authentication, chat, voice, or other features work.
- **Not performed:** symbol-by-symbol disassembly, private API analysis, device execution, or a compatibility patch.

This report contains only sanitized metadata and original analysis. The IPA and proprietary executable contents are not included.

## 6. Second-pass dyld binding inspection

A second read-only inspection was performed on the core framework using LLVM 17.0.0 `llvm-objdump --macho --dyld-info`. The core binary has 150 direct dylib load commands: 126 strong and 24 weak. The dyld binding table contains actual symbol references into several weak-linked modern frameworks, not just their names in a load-command list.

Observed bound-symbol references include:

| Weak-linked framework | Binding records | Unique symbol names |
|---|---:|---:|
| AlarmKit | 69 | 69 |
| FoundationModels | 66 | 65 |
| PaperKit | 56 | 56 |
| Speech | 38 | 38 |
| DeclaredAgeRange | 26 | 26 |
| ManagedApp | 4 | 4 |

Examples of imported APIs include AlarmKit alarm/timer management, FoundationModels language-model sessions and generation APIs, PaperKit markup controllers, Speech transcription/analyzer APIs, and DeclaredAgeRange service APIs. These are concrete symbol references in the core framework's binding information.

This materially changes the interpretation: these frameworks are weak-linked at the load-command level, but their APIs are nevertheless referenced by the binary. They may be feature-gated at runtime, but this must be verified by examining availability checks and call paths. Weak linking alone does not make those features work on iOS 15/16.

The same binding inspection also found substantial references to AppIntents, ActivityKit, SwiftUI, UIKit, Foundation, and OpenAIXPlat. This supports prioritizing the core framework's Swift/Objective-C symbol and call-path analysis rather than focusing only on the app executable's relatively small entry point.

**Tooling detail:** LLVM 17.0.0; `llvm-objdump --macho --dylibs-used`, `--syms`, and `--dyld-info`. The dyld-info text output is over one million lines because it includes rebases as well as bindings; the counts above were calculated from binding records only.

## 7. Revised engineering priority

1. Establish whether the app's primary launch path touches any iOS 17/18+ strong-linked APIs.
2. Locate availability checks guarding the six weak-linked modern frameworks above.
3. Trace any unguarded references to modern-only APIs back to their owning modules and feature surfaces.
4. Assess whether optional extensions can be removed or separately downgraded without affecting the core app.
5. Do not attempt a global deployment-target rewrite until the loader and symbol dependency graph is understood.


## 8. Third-pass weak-framework symbol triage

A third read-only pass extracted and grouped the actual dyld bind entries for the six weak-linked frameworks. The resulting feature families, Apple platform-availability evidence, and limits of static inference are documented in [Dependency Triage](../DEPENDENCY_TRIAGE.md). The key distinction is now explicit: these are real imported symbols, but there is not yet proof that their call paths are executed during launch or that every use is availability-guarded.
