# Direct Caller Audit — Run 26

Date: 2026-12-27
Pinned input: ChatGPT_1.2026.342.ipa
SHA-256: cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286
Workflow: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52137489594
Result: success.

## Outcome

The clean LLVM disassembly pass now identifies direct AArch64 `BL` instructions and maps their destinations to functions previously identified as containing selected missing-framework bind-slot xrefs.

| Binary | Disassembled instructions | Direct BL instructions | Xref-bearing target functions | Targets with >=1 direct caller | Caller edges |
|---|---:|---:|---:|---:|---:|
| Main executable | 94,775 | 19,578 | 92 | 34 | 141 |
| ChatGPT.framework | 40,811,847 | 10,661,293 | 45 | 18 | 36 |
| Total | 40,906,622 | 10,680,871 | 137 | 52 | 177 |

All 175 previously observed bind-slot xrefs remain assigned to function labels (99/99 main executable; 76/76 ChatGPT.framework). The caller index operates on 137 distinct xref-bearing function starts extracted from those references.

## Interpretation

- The scan provides a first reverse direct-call layer around functions that contain selected references to AppIntents, ActivityKit, FinanceKit, MarketplaceKit, and libswiftObservation.
- 34 main-executable target functions and 18 ChatGPT.framework target functions have at least one direct BL caller in the same Mach-O image.
- A target with no direct BL caller is not proven unreachable. It may be reached through Objective-C dispatch, Swift witness tables, function pointers, async continuation machinery, registration metadata, or cross-image calls.
- The 177 edges are static direct branch relationships, not runtime call counts and not evidence that the functions execute during launch.

## Tooling note

The first raw-instruction parser produced zero direct BL matches because it did not account for the actual disassembly formatting. The corrected run uses LLVM disassembly with raw instruction bytes suppressed. The diagnostic mnemonic counter introduced alongside that correction had its own over-escaped regex; this does not affect the direct BL results because the actual branch extraction uses the separately tested BL_RE expression. That diagnostic counter was corrected in follow-up commit c866c6a.

## Limitations

- The scan covers direct AArch64 `BL` branches only.
- It does not resolve `BLR`, tail-call `B`, Objective-C `objc_msgSend`, Swift witness dispatch, closures/function pointers, or cross-image call edges.
- It does not determine whether a caller is reachable from app startup or whether an availability guard dominates the call.
- Function labels are stripped addresses, not recovered source-level names.
- No binary patch, compatible IPA, signing, installation, or iOS 15/16 device launch has been completed.

## Next work

1. Add indirect-call and tail-branch indexing for the target function set.
2. Correlate callers with Objective-C class/method metadata, Swift conformance descriptors, and registration tables.
3. Trace candidate caller chains back to known lifecycle entry points while preserving uncertainty around stripped code.
4. Use the resulting reachability evidence to rank API shims and feature-isolation candidates before making any binary changes.
