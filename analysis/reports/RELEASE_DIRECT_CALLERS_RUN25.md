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

## Highest fan-in target functions

The saved job JSON was re-parsed from the completed Run 25 logs to preserve the actual address-level caller sets. These are stripped function addresses, not semantic names.

### Main executable

| Target function | Direct caller count |
|---|---:|
| 0x100067de0 | 15 |
| 0x1000689fc | 13 |
| 0x100067bd0 | 10 |
| 0x100067e1c | 10 |
| 0x100069270 | 10 |
| 0x1000692f0 | 9 |
| 0x100067cbc | 8 |
| 0x10005dc38 | 5 |

The high fan-in targets are useful prioritization points: isolating a function with many callers may require a stable compatibility shim rather than removing individual call sites. This is not proof that the functions are launch-critical; their import/symbol associations must be correlated with the xref JSON before choosing a patch.

### ChatGPT.framework

| Target function | Direct caller count |
|---|---:|
| 0x36e5ca4 | 3 |
| 0x36e5d34 | 3 |
| 0x36e640c | 3 |
| 0x3fcb080 | 3 |
| 0x36d7658 | 2 |
| 0x36db460 | 2 |
| 0x36e5edc | 2 |
| 0x36e5f04 | 2 |

These framework clusters overlap previously observed ActivityKit-containing function regions. Address-only correlation is not sufficient to assign source semantics, so no API-specific behavior is inferred from the addresses alone.

## Prioritization update

1. Preserve the caller sets for the 92 main-executable and 45 framework target functions.
2. Join target function addresses to the exact `references_by_function` records, retaining library and imported symbol names.
3. Prioritize targets with high fan-in and broad AppIntents metadata dependencies for further static inspection; do not equate fan-in with launch reachability.
4. Build a separate runtime test plan for each isolated API surface before attempting load-command edits or binary stubs.
