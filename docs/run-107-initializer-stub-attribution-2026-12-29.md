# Run 107 initializer-to-stub symbol attribution — 2026-12-29

## Reproducibility

- Workflow: [Trace startup paths from pinned Release IPA, run 107](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52485565312)
- Commit: `11c332361412bacb2dcbdb5aec24268d39a0d99e`
- Pinned IPA: `ChatGPT_1.2026.342.ipa`
- SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`
- Result: all workflow steps passed; IPA download was removed after analysis.
- Static validation: [Run 541](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52485565188) passed.
- Related import/caller audit: [Run 169](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52485565348) passed; artifact `release-v1-symbol-xref-caller-audit` (ID `18130012041`).

## Initializer coverage

All 33 initializer functions were resolved and disassembled:

| Image | Initializers | Disassembled | Direct BL | Indirect BLR |
|---|---:|---:|---:|---:|
| Main executable | 0 | 0 | 0 | 0 |
| ChatGPT.framework | 7 | 7 | 14 | 1 |
| OpenAIXPlat.framework | 26 | 26 | 89 | 26 |
| **Total** | **33** | **33** | **103** | **27** |

There were no unresolved initializer entries in this run.

## New Mach-O stub attribution

The analyzer now parses `LC_SEGMENT_64` section metadata, identifies `S_SYMBOL_STUBS` entries in `__TEXT,__stubs`, reads `LC_DYSYMTAB` indirect-symbol indexes, and resolves those entries through `LC_SYMTAB` nlist/string-table names.

Observed in the pinned IPA's initializer traces:

- **72/103** direct `BL` call sites target a recognized symbol stub and have a resolved stub symbol.
- Those 72 call sites map to **15 distinct symbols**.
- The most frequent resolved targets are `___cxa_atexit` (21), `__Unwind_Resume` (12), `___stack_chk_fail` (11), and `_objc_autoreleasePoolPush` (7).
- Other resolved targets include `_objc_autoreleasePoolPop`, `_objc_retainAutoreleasedReturnValue`, `_memcpy`, `_pthread_key_create`, `_backtrace`, `_asin`, and C++ runtime symbols.

This is a meaningful reduction in ambiguity: the direct-call inventory is no longer just a list of raw branch addresses. It now distinguishes linker-stub calls and identifies their imported symbol names.

## What this does and does not establish

- The 72 resolved stub calls in initializer bodies currently identify Objective-C runtime, C/C++ runtime, and standard-library targets; this pass did **not** establish a direct initializer `BL` call to AppIntents, FinanceKit, MarketplaceKit, or Observation APIs.
- This does **not** prove those unavailable frameworks are harmless. Strong imports remain loader-level risks, Objective-C selector dispatch and Swift metadata/conformance references are not equivalent to direct `BL` calls, and 27 `BLR` sites remain indirect.
- Function-level xref correlations are leads, not proof of the actual runtime target or launch-time reachability.
- The import/caller audit from Run 169 is a separate evidence stream; its correlations must not be upgraded into a proven call graph.

## Compatibility status

| Milestone | Status |
|---|---|
| Pinned IPA hash verification | Complete |
| 33/33 initializer resolution and disassembly | Complete |
| 103 direct BL / 27 indirect BLR inventory | Complete |
| 72 direct BL calls attributed to 15 stub symbols | Complete |
| Full BLR target resolution and Objective-C/Swift dynamic dispatch reachability | Incomplete |
| Image-by-image ABI-safe dependency disposition | Incomplete |
| ABI-safe compatibility patch | Not started |
| Modified IPA build/signing | Not started |
| iOS 15 device install, cold launch, feature validation | Not performed |
| iOS 16.2 device install, cold launch, feature validation | Not performed |

**Device-verified compatibility remains 0% for iOS 15 and 0% for iOS 16.2.** This is static binary-analysis progress, not a compatible IPA release.
