# Project Plan

## Objective
Investigate whether the native ChatGPT iOS application can be made compatible with iOS 15 and iOS 16 while preserving its native architecture and core behavior. A browser wrapper is outside the success criteria.

## Phases
1. Reproducible inventory: record IPA metadata privately; inventory Mach-O executables and frameworks; capture architectures, minimum OS versions, SDK versions, install names, rpaths, and linked frameworks.
2. API/runtime compatibility: classify strong and weak links; identify APIs unavailable on iOS 15/16; distinguish load-time blockers from optional paths; inspect Swift runtime assumptions.
3. Minimal native proof of concept: select one isolated, legally permissible experiment and validate it independently.
4. Feature validation: test launch, authentication, conversations, text input, streaming, attachments, voice, notifications, memory, performance, and stability.

## Build policy
- Static validation may run on pushes and pull requests.
- Expensive Apple-platform builds must be manually triggered.
- Do not clear caches without evidence of invalidation.
- Do not start builds merely because files changed.

## Evidence policy
Every finding must identify the affected binary/framework, observed load command or symbol, tool and command, target OS, confidence, and next experiment. A changed deployment target is not proof of API or runtime compatibility.

## Live status (2026-12-26)

- Phase 1: **initial inventory complete** for baseline 1.2026.342; reproducible parser committed; sanitized report committed.
- Phase 2: **in progress — static startup path tracing**. The core framework's dyld bindings and strong/weak load commands have been inventoried. The Objective-C audit resolves 5 non-lazy `+load` classes in `ChatGPT.framework` and 18 in `OpenAIXPlat`; the main executable itself has no `__objc_nlclslist` in this baseline. Seven core-framework `__init_offsets` entries and 26 OpenAIXPlat entries have been inventoried. The pinned Release IPA was downloaded to an ephemeral GitHub runner and SHA-256 verified; Run #1 successfully disassembled the seven core initializer entries, resolved the 5 core and 18 OpenAIXPlat non-lazy `+load` names/IMPs, and captured first-pass call edges for Sentry, ODC, and Valdi registration stubs. Findings: [RELEASE_TRACE_RUN1.md](../analysis/reports/RELEASE_TRACE_RUN1.md), [OBJC_LOAD_AUDIT.md](../analysis/reports/OBJC_LOAD_AUDIT.md), and [STARTUP_METADATA_AUDIT.md](../analysis/reports/STARTUP_METADATA_AUDIT.md).
- Phase 2 remaining: resolve Sentry helper callees and object fields; trace ODC's indirect function pointer to its initializer/registration source; resolve shared OpenAIXPlat Valdi helpers and descriptors; correlate AppIntents/Observation/FinanceKit startup-plugin factories with actual construction and invocation; then classify each unavailable strong dependency by whether it is truly required at process load. The second pass confirms 15 Valdi module-factory `+load` methods share one dispatch trampoline, two converter-registration hooks share another, and the Lottie hook has a distinct path. Sentry's launch helper and ODC's indirect callback remain unresolved at the data-flow level. See [RELEASE_TRACE_RUN2.md](../analysis/reports/RELEASE_TRACE_RUN2.md). The third pass confirms 15 module-factory hooks converge on `0x8abb34`, two converter hooks converge on `0xda144`, and the Lottie replacement hook follows a separate path. See [RELEASE_TRACE_RUN3.md](../analysis/reports/RELEASE_TRACE_RUN3.md). A fourth pass resolved the next layer of the Valdi module-factory dispatcher and Lottie setup path: the module dispatcher performs guarded indirect callback calls; the converter branch destinations remain unresolved; the Lottie path checks replacement state and conditionally initializes it. See [RELEASE_TRACE_RUN4.md](../analysis/reports/RELEASE_TRACE_RUN4.md). Run #5 traced the next Valdi callback layer: `0xd8df0` contains a guarded indirect call and reaches `0xd99cc`; converter helpers `0x10d4a8` and `0x10d314` contain additional conditional/object-management paths. Run #6 confirmed a register-indexed callback table load. Run #8 expanded the data-flow trace and confirmed multiple runtime object-backed dispatch tables: `0xd9864` indexes a function-pointer table from `x23 + 0xe20`; `0xd963c` indexes another from `x27 + 0xe38`; `0xd9774` and `0xd99cc` contain further guarded indexed dispatches. The table contents, semantic object layout, and population sites remain unresolved. No unsupported API was identified in these bounded callback paths. See [RELEASE_TRACE_RUN5.md](../analysis/reports/RELEASE_TRACE_RUN5.md), [RELEASE_TRACE_RUN6.md](../analysis/reports/RELEASE_TRACE_RUN6.md), and [RELEASE_TRACE_RUN8.md](../analysis/reports/RELEASE_TRACE_RUN8.md). Next, trace the object/table population sites and map strong dependencies across the main-process load graph; ODC's indirect callback initialization source remains a separate open item.
- Phase 3: **not started**. No compatibility shim or modified app binary is justified until the loader-critical dependencies and startup paths are mapped.
- Phase 4: **not started**. No iOS 15/16 device test or successful native port is claimed.

## Repository validation

The static workflow now compiles both `scripts/` and `tests/`, runs synthetic unit tests for the Mach-O parser (thin little-endian, thin big-endian, fat-container, deployment-version decoding, dylib load-command parsing, and non-Mach-O handling), then checks required repository files and prohibited private artifacts. These tests use generated fixture bytes and do not require or expose the private IPA. They validate parser behavior on controlled fixtures; they do not replace a fresh audit of the user's actual IPA.

Run [#70](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51924655326) passed with the synthetic Mach-O parser tests enabled. Trace workflow [#8](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51924655409) also passed. No Apple-platform build has been started.
