# Release IPA Startup Trace — Run #13

**Trace commit:** [Expand Valdi tagged-record caller and allocator trace](https://github.com/q621312/ChatGPT-iOS15-Compat/commit/0ec7bca35cb29b1db8f811ef484dc6fff6fba207)  
**Workflow:** [Run #13](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51926252403)  
**Static validation:** [Run #81](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51926252343)  
**Result:** both workflows succeeded. The pinned Release IPA was downloaded to an ephemeral runner, SHA-256 verified, analyzed, and removed. No binary artifact was uploaded.

## 1. Full caller continuation

The expanded trace of `0xd8b44` shows a container traversal and callback-dispatch path:

- It reads the container's begin/end pointers from the object at offsets `0x0` and `0x8`.
- It iterates records in 0x20-byte steps.
- It derives a dispatch-table base using `x24 + 0xe20`.
- It loads a function pointer with `ldr x8, [x24, x8, lsl #3]` and invokes it with `blr x8`.
- It then advances/updates the container state and reaches `0x47b04`.

This independently confirms that the `0xe20)-based table is used by a record traversal/cleanup-style path. The callback function pointer is still selected at runtime; the actual table contents and the meaning of each index remain unknown.

## 2. Tagged nested record

Run #11 established that `0x10bd4c` writes tag `0x32aaaba7` and clears four 16-byte fields. Run #13 confirms its caller continuation `0xd8b44` traverses 0x20-byte records and invokes callbacks through the `0xe20)-based table.

The trace has not yet established that the nested 0x40-byte record initialized by `0x10bd4c` is itself one of those 0x20-byte records. The differing sizes and offsets mean we must not merge these structures based on proximity alone.

## 3. Allocation helper

The `0xa9edfc` entry is reached with a requested size in `w0` from `0xd8f1c` (`0x88) bytes) and size-derived values from other container paths. The current compact summary reports no branch/load/data instructions for this helper, so it does not yet expose the allocator's implementation. No allocator semantics are inferred from its name or call arguments alone.

## 4. Compatibility findings unchanged

No direct call to AppIntents, ActivityKit, Observation, FinanceKit, or MarketplaceKit was identified in the bounded callback/helper snippets captured in this run. The linked-framework inventory remains:

- Core: ActivityKit, AppIntents, FinanceKit, MarketplaceKit, Observation.
- OpenAIXPlat: Observation.

These are linkage observations, not proof of actual launch-time API use or a confirmed iOS 15/16 crash cause.

## 5. Next investigation

1. Trace how the `0xe20)-based dispatch table is populated and map its runtime index values to actual callback addresses.
2. Inspect `0x47b04` and its callees as the next point after `0xd8b44`.
3. Follow the separate `0xe38)-based dispatch table and compare record formats only where field-level data flow supports it.
4. Resolve `0xa9edfc` allocation and the ODC callback at offset `0x470`.
5. Continue mapping strong-linked frameworks against actual process-load requirements.

## 6. Limits

This is bounded static disassembly of the pinned Release IPA. It does not identify the callback implementations or prove an unavailable API invocation. It does not establish iOS 15/16 launchability or claim a working compatibility port. No modified IPA or Apple-platform build was produced.
