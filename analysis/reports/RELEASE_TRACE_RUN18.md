# Release Startup Trace — Run #18: ODC Objective-C selector resolution

## Run result

- IPA trace workflow: [#48](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52117332477) — passed.
- Static validation for selector rebase decoding: [#139](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52117332448) — passed.
- Static validation for chained-rebase regression fixtures: [follow-up](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52117347225) — passed.
- Analysis commits: [33802124](https://github.com/q621312/ChatGPT-iOS15-Compat/commit/33802124048332a06243659b39c416cc7825637d) and [187effd3](https://github.com/q621312/ChatGPT-iOS15-Compat/commit/187effd36b917720f4e9feb0fbc7caa87571b874).
- The trace downloaded the pinned IPA, verified its digest, completed analysis, and removed the temporary IPA. No IPA or disassembly artifact was uploaded.

## Selector-reference decoding

Three entries in `ChatGPT.framework` section `__DATA,__objc_selrefs` were followed through `DYLD_CHAINED_PTR_64_OFFSET` rebases to their NUL-terminated selector strings:

| Selector-reference slot | Decoded selector | Target VM address |
|---|---|---|
| `0xd6074c8` | `date` | `0x0b6186fc` |
| `0xd6074d0` | `dateByAddingTimeInterval:` | `0x0b618701` |
| `0xd6074d8` | `dateFromString:` | `0x0b59f6f2` |

All three references were mapped to the expected `__objc_selrefs` section, their chained fixups were found as non-bind rebases, and their target strings were read as bounded, NUL-terminated C strings. The decoded addresses are image-relative VM addresses for this Mach-O image; they are not process runtime addresses.

## ODC +load call-flow correlation

The bounded disassembly of `ODCConversionService +load` at `0x9aeb640` shows:

1. It loads the prior value from global slot `0xd3bc000 + 0xeb8`.
2. It calls `0x9bfe1a0`.
3. The stub at `0x9bfe1a0` loads selector reference `0xd6074c8` (decoded as `date`), loads GOT slot `0xd3ba428`, then branches through that slot.
4. The chained fixup for `0xd3ba428` resolves to `_objc_msgSend` from `/usr/lib/libobjc.A.dylib`.
5. It next calls `0x9bf33fc`; that stub loads GOT slot `0xd3ba528`, whose chained fixup resolves to `_objc_retainAutoreleasedReturnValue` from `/usr/lib/libobjc.A.dylib`.
6. It stores the resulting object in global `0xe779350`, loads the previous object from that global, and calls the previously resolved `_objc_release` slot `0xd3ba470`.

This instruction-level sequence is consistent with obtaining a date object by sending `date` to the previously loaded receiver, retaining the autoreleased result, replacing the global value, and releasing the old value. The receiver's concrete class and the global's higher-level semantic role are not established by this trace.

The other two decoded selector references, `dateByAddingTimeInterval:` and `dateFromString:`, are present in adjacent Objective-C message-send stubs at `0x9bfe1c0` and `0x9bfe1e0`. The current trace has not yet identified their callers or proven that ODC `+load` invokes them. Do not infer that from adjacency alone.

## Compatibility interpretation

- This specific ODC startup path uses Foundation-style date selectors and Objective-C runtime entry points. The observed message-send and retain/release bindings are not evidence of an iOS 17/18-only API.
- The selector names alone do not establish the receiver class, object lifetime beyond the visible ownership sequence, or whether other code paths use newer APIs.
- This result does not establish iOS 15/16 compatibility. The pinned app and core Mach-O minimum OS metadata remain 18.0, and the previously inventoried strong-linked newer frameworks/runtime dependencies remain independent loader risks.
- No deployment-target change, compatibility shim, IPA modification, native build, or device test was performed.

## Next investigation

1. Find and map code references to selector slots `0xd6074d0` and `0xd6074d8`; identify callers without treating adjacent stubs as proof of invocation.
2. Trace the ODC global receiver slot `0xd3bc000 + 0xeb8` to its initialization/population sites and determine the receiver class if static metadata permits.
3. Continue classifying the main executable's loader-critical strong dependencies separately from optional startup/plugin paths.

