# Release IPA Startup Trace — Run #11

**Trace commit:** [Trace Valdi constructor helper body exposed by run 10](https://github.com/q621312/ChatGPT-iOS15-Compat/commit/f42bd0900602c54663d56c1a7411199041cae4fc)  
**Workflow:** [Run #11](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51925575262)  
**Static validation:** [Run #77](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51925575247)  
**Result:** both workflows succeeded. The pinned Release IPA was downloaded to an ephemeral runner, SHA-256 verified, analyzed, and removed. No binary artifact was uploaded.

## 1. Constructor helper body resolved

Run #11 finally captured the body of `OpenAIXPlat` function `0x10bd4c` (40 bytes):

- It forms the 32-bit constant `0x32aaaba7` in `w8` using `mov` + `movk`.
- It stores that value as an eight-byte word at `[x0]`.
- It writes four zeroed 128-bit vectors at offsets `0x8`, `0x18`, `0x28`, and `0x38` relative to `x0`.

There are no calls, conditional branches, or indirect dispatches in this helper. The evidence therefore narrows its role: it is a small record/header initializer, not itself the callback-table dispatcher. The constant may be a type/tag/magic field, but its meaning is not established by this instruction sequence alone.

## 2. Relationship to the caller

The previously observed `0xd8f1c` caller passes `x0 + 0x38` to this helper. Consequently, the helper writes a 0x40-byte record beginning at that interior address. This is consistent with initialization of a nested record inside the caller's 0x88-byte allocation. It does not by itself prove that the record contains a callback table.

The two adjacent entries `0xa9ebd4` and `0xa9ebe0` were also requested, but the current summarizer captured no branch/load/data instructions for them. Their exact behavior remains unresolved; absence of captured instructions is not proof that they are empty.

## 3. Compatibility findings unchanged

No direct call to AppIntents, ActivityKit, Observation, FinanceKit, or MarketplaceKit was identified in the bounded callback/helper snippets captured in this run. The selected linked-framework inventory remains:

- Core: ActivityKit, AppIntents, FinanceKit, MarketplaceKit, Observation.
- OpenAIXPlat: Observation.

These are linkage observations, not proof of actual launch-time API use or a confirmed iOS 15/16 crash cause.

## 4. Next investigation

1. Expand the caller trace around `0xd8f1c` and its continuation `0xd8b44`, retaining more of the function body than the current compact summary.
2. Trace the allocation/helper path around `0xa9edfc` and determine how the nested record is subsequently consumed.
3. Search for other callsites or references to the tag constant `0x32aaaba7` to test whether it is a shared record discriminator.
4. Continue following the indirect callback target and the separate ODC offset `0x470` initializer.
5. Keep loader-critical framework analysis separate; no shim or deployment-target edit is justified yet.

## 5. Limits

This is bounded static disassembly of the pinned Release IPA. It does not identify the semantic meaning of the tag constant, callback implementations, or an unavailable API invocation. It does not establish iOS 15/16 launchability or claim a working compatibility port. No modified IPA or Apple-platform build was produced.
