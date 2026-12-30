# Encore-Lite patched ChatGPT IPA audit — 2026-12-30

## Scope and provenance

This report records a read-only audit of the user-supplied Encore-Lite export of ChatGPT 1.2026.342. The IPA is deliberately not stored in this repository.

- Bundle: com.openai.chat
- App version/build: 1.2026.342 / 48893747825
- Archive entries: 2,408
- ZIP integrity: passed
- IPA SHA-256: cc09b625c47e0757d34181809b1ead015d14c678b2f1569c499f75c04e7d5c43
- Mach-O images parsed: 22
- Mach-O parse errors: 0
- Embedded compatibility/runtime dylibs under Frameworks/e: 7

The audit script is scripts/audit_encore_patched_ipa.py. It reads the IPA, parses arm64 Mach-O load commands, records bundle plist minimum versions, deployment targets, dylib edges and RPATHs. It does not modify or re-sign the IPA. Run it locally against a privately held copy:

    python3 scripts/audit_encore_patched_ipa.py /path/to/ChatGPT-encore-export.ipa --json /tmp/encore-v1.1-audit.json

Do not commit the IPA or the full generated inventory JSON. The script's synthetic tests run as part of the repository's existing unittest discover -s tests static-check job.

## Embedded files

The following seven Mach-O libraries were found in Payload/ChatGPT.app/Frameworks/e/:

- EncoreApps16.dylib
- EncoreUIKit16.dylib
- libswiftObservation.dylib
- libswiftSynchronization.dylib
- libswift_errno.dylib
- libswift_signal.dylib
- libswift_stdio.dylib

All seven report an iOS 16.0 Mach-O deployment target in this export.

## Direct load-command findings

### EncoreApps16 is part of the direct load graph

EncoreApps16.dylib is a strong LC_LOAD_DYLIB dependency in 14 of the 22 parsed Mach-O images. This includes the main executable, ChatGPT.framework, OpenAIXPlat.framework and multiple app extensions. The paths are expressed relative to each loading image, for example:

- Main executable: @loader_path/Frameworks/e/EncoreApps16.dylib
- Frameworks/extensions: @loader_path/../../Frameworks/e/EncoreApps16.dylib

This confirms that the exported bundle has explicit pre-launch load edges to EncoreApps16; it is not merely carrying an unused copy of that library.

### Observation is redirected to an embedded weak dependency

The main executable, ChatGPT.framework, OpenAIXPlat.framework and several extensions contain weak load commands pointing to the embedded Frameworks/e/libswiftObservation.dylib. The embedded Observation library itself has a strong dependency on EncoreApps16.dylib.

This is materially different from the original IPA's strong system-path Observation load commands. It establishes the rewritten load-command shape, but it does not by itself prove that every Observation ABI requirement is implemented correctly or that all runtime behavior is preserved.

### Other embedded Swift runtime libraries

- libswiftSynchronization.dylib appears as a weak dependency in two images.
- libswift_errno.dylib appears as a strong dependency in one image.
- libswift_stdio.dylib appears as a strong dependency in two images.
- libswift_signal.dylib appears as a weak dependency in one image.

These are load-graph facts only; symbol-level ABI and behavior still need validation.

### EncoreUIKit16 is present, but no direct load edge was found

EncoreUIKit16.dylib is embedded and has install name @rpath/EncoreUIKit16.dylib. However, none of the 22 parsed images has a direct LC_LOAD_DYLIB, weak-load, re-export, lazy-load or upward-load command naming it.

The string EncoreUIKit16 occurs in EncoreApps16.dylib, and dlopen occurs in ChatGPT.framework and EncoreApps16.dylib. This makes dynamic loading a concrete investigation lead, not a proven loading path: the string and imported function name do not prove that a call is reached or that the library successfully loads. The next pass should resolve the dlopen call sites and their string/data-flow arguments.

## Deployment-target mismatch remains

The app's top-level Info.plist declares MinimumOSVersion = 16.2, but the main executable's LC_BUILD_VERSION still declares iOS 18.0.0. The seven app extensions also declare 16.2 in their bundle plists while their Mach-O images declare 18.0.0.

The ChatGPT.framework and OpenAIXPlat.framework plists and Mach-O images declare iOS 18.0.0. Therefore, changing the outer plist has not lowered the Mach-O deployment targets of the app's main executable, core framework or extensions.

This does not negate the user's device observation that the exported IPA launches and can perform basic conversations on a non-jailbroken iOS 16.2 device. It does mean that the plist value alone is not evidence of a fully normalized iOS 16.2 binary set. The observed launch behavior and the load-command/deployment metadata must be tracked separately.

## Runtime observations supplied by the tester

The tester reports that the exported IPA launches and basic conversation works outside the jailbreak environment. The same tester reports that, as a conversation grows, composer input becomes laggy again and the keyboard sometimes fails to appear; some UI icons/fonts also appear incomplete.

These are device observations, not conclusions derived from the static Mach-O parser. The current audit cannot attribute the input/keyboard symptoms to a specific UIKit hook, SwiftUI invalidation path, memory-pressure event or main-thread stall.

## Next engineering gates

1. Resolve the dlopen call sites and prove whether/when EncoreUIKit16 is requested.
2. Inspect the exported dylibs' symbol exports and initializer sections; map the actual UIKit hooks to the ChatGPT call paths.
3. Compare the original and patched import ordinals for the main executable, ChatGPT.framework, OpenAIXPlat.framework and all extensions. Preserve strong/weak semantics and chained-fixup metadata in the comparison.
4. Review the embedded Observation and Synchronization exports against the exact imports and ABI requirements. Do not treat weak loading as proof of semantic compatibility.
5. For input lag and keyboard failures, collect a repeatable device trace (process memory, main-thread stalls, keyboard presentation errors and crash/syslog excerpts) on a short conversation and a long conversation. Redact account and message contents.
6. Keep iOS 15 and iOS 16.2 device validation as separate gates. The current user's non-jailbroken iOS 16.2 launch/basic-use report is partial runtime evidence, not a complete compatibility pass.

## Status

- [x] User-supplied v1.1 IPA hash verified.
- [x] ZIP integrity and 22 Mach-O images parsed.
- [x] Embedded Encore/runtime dylib inventory recorded.
- [x] Direct EncoreApps16 and embedded Observation load edges mapped.
- [x] EncoreUIKit16 direct-load absence recorded as an open investigation item.
- [ ] EncoreUIKit16 dynamic call-site resolution.
- [ ] Full original-vs-patched import/fixup diff.
- [ ] Runtime trace for long-conversation input/keyboard failures.
- [ ] ABI-complete compatibility review and device validation.

No IPA was rewritten, signed, uploaded or built by this increment.
