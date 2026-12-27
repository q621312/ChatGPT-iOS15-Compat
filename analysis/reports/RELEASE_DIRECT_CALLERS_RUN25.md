# Direct Caller Index — Run 25

Date: 2026-12-28
Pinned input: ChatGPT_1.2026.342.ipa
SHA-256: cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286
Workflow: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52137489594
Static validation: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52138599011
Result: both workflows succeeded.

## Actual scan results

| Binary | Instructions | Direct BL branches | Xref-bearing functions | Functions with direct callers | Caller edges |
|---|---:|---:|---:|---:|---:|
| Main executable | 94,775 | 19,578 | 92 | 34 | 141 |
| ChatGPT.framework | 40,811,847 | 10,661,293 | 45 | 18 | 36 |

The preceding xref scan attributed all 99 main-executable references and all 76 framework references to LC_FUNCTION_STARTS ranges (175/175; zero unresolved). The direct-caller scan now identifies callers for 34/92 main-executable xref-bearing functions and 18/45 framework xref-bearing functions.

## What this establishes

- The previous zero-call result was an instrumentation/parser failure. The corrected scan now recognizes millions of direct BL instructions and non-zero caller edges to selected xref-bearing functions.
- The caller index is a useful next layer for prioritizing code regions around AppIntents, ActivityKit, FinanceKit, MarketplaceKit, and Observation.
- A function with no direct BL caller in this index is not necessarily dead or unreachable. It may be an entry point, referenced indirectly, invoked through Objective-C dispatch, Swift witness tables, function pointers, async continuations, or runtime metadata.
- Direct callers are identified by stripped function-start addresses, not recovered source names.

## Diagnostic caveat

The emitted JSON reports a non-zero direct_bl_count while its auxiliary bl_mnemonic_count field is zero. Since the branch count is produced by the target-matching BL parser, this auxiliary counter is internally inconsistent and must not be used as a second independent count. It is logged here explicitly rather than silently treated as validated. Next scanner revision should reconcile the counters and add an invariant test.

## Compatibility implications

This is static reachability evidence only. It does not prove launch-time execution, OS availability-guard behavior, or runtime reachability. The scan does not cover indirect branches (BLR/BR), Objective-C message dispatch, Swift witness dispatch, dyld/runtime lookup, or every possible call target.

No system framework has yet been removed or shimmed. No iOS 15/16-compatible IPA has been built or installed, and no device launch or feature tests have been performed.

## Next engineering steps

1. Fix and test the inconsistent BL diagnostic counter; require the diagnostic counter to equal the parsed direct branch count for the supported disassembly grammar.
2. Export compact caller-to-target edges for the 175 xref sites and map them to the existing library/symbol import inventory.
3. Add indirect-call and metadata-based evidence where practical, then prioritize startup/lifecycle-related references.
4. Only after identifying safe isolation boundaries, implement availability-gated replacements or feature stubs and validate the resulting binary on actual iOS 15 and iOS 16 devices.
