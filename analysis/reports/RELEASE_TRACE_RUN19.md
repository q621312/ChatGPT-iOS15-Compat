# Release Startup Trace — Run #19: selector-reference cross-reference scan

## Run result

- IPA trace: [workflow #52118327361](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52118327361) — passed.
- Static regression checks: [workflow #52118342995](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52118342995) — passed.
- Scanner implementation and regression tests: [commit 396003a](https://github.com/q621312/ChatGPT-iOS15-Compat/commit/396003a669796ee07630fcd16b6d29f996147e59).
- The workflow verified the pinned IPA digest, analyzed it, and removed the temporary IPA. No IPA or disassembly artifact was uploaded.

## Selector-reference scan

The scan processed 40,811,847 disassembly instruction lines in ChatGPT.framework. The exact ADRP-page plus immediate load/store scanner reported:

| Selector slot | Decoded selector | Matching reads | Writes |
|---|---|---:|---:|
| 0xd6074c8 | date | 40 | 0 |
| 0xd6074d0 | dateByAddingTimeInterval: | 0 | 0 |
| 0xd6074d8 | dateFromString: | 2 | 0 |

The zero count for `dateByAddingTimeInterval:` means only that this narrow scanner did not find an ADRP-derived base register followed by an immediate load/store at offset `0x4d0`. It does not prove the selector is unused: address formation may use a different instruction sequence, register, or indirect metadata path.

For `date`, the first reported reads include `0x97c2e3c`, `0x97c3820`, and `0x97f43c0`. For `dateFromString:`, the two reported reads are `0x987ea28` and `0x98cbdb8`.

The scanner also emitted bounded containing-function control-flow summaries for representative sites. Those summaries contain branches and indirect calls, but they do not preserve enough surrounding register dataflow to prove that the loaded selector value reaches a particular `objc_msgSend` call. Therefore, the current result is a set of candidate callers, not a confirmed call graph.

## Next trace improvement

A follow-up scanner revision will retain complete instruction streams for two representative callers per selector slot (where candidates exist), rather than only filtered branch/load summaries. This should allow manual register-flow correlation from the selector-reference load to the Objective-C message-send stub. The ODC global receiver at `0xd3bc000 + 0xeb8` remains a separate unresolved provenance question.

## Compatibility interpretation

- The scan does not identify an iOS 15/16-only or iOS 17/18-only API.
- No direct caller was established for `dateByAddingTimeInterval:` yet.
- No inference is made from adjacent stub placement.
- This static trace does not override the app/core Mach-O minimum OS 18.0 metadata or the strong-linked framework dependencies documented elsewhere.
- No IPA modification, deployment-target patch, native build, or device test was performed.
