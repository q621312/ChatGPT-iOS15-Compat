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
- Phase 2: **in progress — static startup path tracing**. The core framework's dyld bindings and strong/weak load commands have been inventoried. The Objective-C audit resolves 5 non-lazy `+load` classes in `ChatGPT.framework` and 18 in `OpenAIXPlat`; the main executable itself has no `__objc_nlclslist` in this baseline. Seven core-framework `__init_offsets` entries and 26 OpenAIXPlat entries have been inventoried; the seven core entries were individually disassembled. The five core-framework `+load` methods and the 18 OpenAIXPlat registration hooks have been statically traced at the stub/call-target level. These findings are documented in [OBJC_LOAD_AUDIT.md](../analysis/reports/OBJC_LOAD_AUDIT.md) and [STARTUP_METADATA_AUDIT.md](../analysis/reports/STARTUP_METADATA_AUDIT.md).
- Phase 2 remaining: trace the Sentry launch-profiling helper and ODC indirect callback; identify the OpenAIXPlat initializer targets and static descriptors; correlate the AppIntents/Observation/FinanceKit startup-plugin factories with actual construction and invocation; then classify each unavailable strong dependency by whether it is truly required at process load.
- Phase 3: **not started**. No compatibility shim or modified app binary is justified until the loader-critical dependencies and startup paths are mapped.
- Phase 4: **not started**. No iOS 15/16 device test or successful native port is claimed.

## Repository validation

The static workflow now compiles both `scripts/` and `tests/`, runs synthetic unit tests for the Mach-O parser (thin little-endian, thin big-endian, fat-container, deployment-version decoding, dylib load-command parsing, and non-Mach-O handling), then checks required repository files and prohibited private artifacts. These tests use generated fixture bytes and do not require or expose the private IPA. They validate parser behavior on controlled fixtures; they do not replace a fresh audit of the user's actual IPA.

Run [#43](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51921186733) passed before the synthetic parser tests were added. The updated workflow's result is pending. No Apple-platform build has been started.
