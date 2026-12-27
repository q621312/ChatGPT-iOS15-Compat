# Release Startup Trace — Run #17: ODC GOT bind resolution

## Run result

- Trace workflow: [#41](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52098414474) — passed.
- Static validation on the follow-up fixture commit: [#129](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52098493692) — passed (19 synthetic tests).
- The workflow downloaded the pinned Release IPA, verified its SHA-256, completed the sanitized startup trace, and removed the temporary IPA. No binary or disassembly artifact was uploaded.
- Trace code commit: [3aa1a537](https://github.com/q621312/ChatGPT-iOS15-Compat/commit/3aa1a537da1d964cc9841d2c10fcc975ed3d8ca7). Follow-up synthetic fixture corrections: [c693b8f](https://github.com/q621312/ChatGPT-iOS15-Compat/commit/c693b8f455415f08754319fa33dc109399928312), [cc796c8](https://github.com/q621312/ChatGPT-iOS15-Compat/commit/cc796c88acda03ce516540a3af6e566adc88b55a).

## Exact ODC slot resolution

The ODCConversionService `+load` implementation at `0x9aeb640` contains this sequence:

1. Load a prior global value from `0xd3bc000 + 0xeb8`.
2. Call helpers at `0x9bfe1a0` and `0x9bf33fc`; the second helper's exact semantics are not established by this trace.
3. Preserve the returned value in `x8`.
4. Load the old value from global `0xe779350`, then store the new value there.
5. Load a function pointer from the global GOT slot `0xd3ba470` and invoke it indirectly.

The slot is in `__DATA_CONST,__got`, has chained fixups, and its raw encoded 64-bit value is `0x8010000000001870`. Decoding the actual chained fixup (rather than interpreting the raw bits as a normal address) resolves it as:

| Field | Decoded value |
|---|---|
| Bind / rebase | Bind |
| Pointer format | `DYLD_CHAINED_PTR_64_OFFSET` |
| Symbol | `_objc_release` |
| Provider | `/usr/lib/libobjc.A.dylib` |
| Library ordinal | 22 |
| Import-table index | 6256 of 15329 |
| Import addend / pointer addend | 0 / 0 |
| Weak import | false |

The disassembly shows `ldr x0, [x9, #0x350]` immediately before replacing the global, followed by the indirect call through the decoded slot. This is consistent with releasing the old object after replacing the stored global value. It resolves the former unknown callback at this call site to Objective-C runtime release behavior.

## Compatibility interpretation

- This specific ODC `+load` indirect call is **not evidence of a newly introduced iOS 17/18 framework API**. It binds to the Objective-C runtime library.
- Do not overstate this as proof that the app is iOS 15/16 compatible. The imported spelling `_objc_release` is a runtime-level symbol, and this static trace does not independently establish its public API status, exact availability on every target OS, or runtime behavior under the target OS.
- The trace does not prove the full ODC registration lifecycle, helper semantics, or all 380 candidate static references to the same GOT page/slot. Those references are not runtime call counts.
- Existing hard barriers remain: app/core Mach-O minimum OS 18.0 and strong-linked dependencies that postdate iOS 15/16, including FinanceKit, MarketplaceKit, and the Observation Swift runtime. This ODC result does not remove those loader risks.

## Next investigation

1. Inspect all exact-slot references to `0xd3ba470` in their containing functions, separating address formation, loads, and actual indirect calls; do not treat the broad `0x470` textual scan as a slot-reference count.
2. Trace the two ODC helper callees and the lifetime/ownership semantics of the value stored at `0xe779350`.
3. Continue the loader-critical dependency inventory independently of this ODC path. A future native compatibility experiment must be based on a target-OS load test, not on changing deployment metadata.

No IPA patch, compatibility shim, deployment-target change, or IPA build was performed.


## Cross-reference scan of the same GOT slot

The same trace scanned the full `ChatGPT.framework` disassembly (40,811,847 recognized instruction lines) for ADRP-based accesses to the exact page/offset pair `0xd3ba000 + 0x470`, while invalidating base-register candidates on writes and calls. It found 380 candidate reads, zero writes, and zero other access types.

The first 24 read sites were mapped to their containing functions for a bounded call-flow summary. Several show indirect `blr x8` instructions in the same functions, consistent with repeated use of a shared runtime function slot. However, the current compact summary does not prove that every `blr x8` is data-dependent on the particular GOT load. Therefore:
- 380 is a static load-site count under the scanner's bounded ADRP/register model, not a runtime call count.
- Zero writes means the scanner found no matching code-side store through that exact ADRP pattern; dyld's chained fixup supplies the initial bind.
- Per-site load-to-call data-flow remains a follow-up, especially for call sites beyond the first 24 disassembled containing functions.
