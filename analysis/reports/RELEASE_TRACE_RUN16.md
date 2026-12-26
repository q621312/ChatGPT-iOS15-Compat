# Release Startup Trace — Run #16

## Attempt 1 — failed in the scanner

- Trace workflow: [#18](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51927046958)
- Static validation: [#91](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51927046920) — passed.
- The pinned Release IPA download and SHA-256 verification passed; the temporary IPA was removed by the cleanup step.
- The OpenAIXPlat offset scan completed and reported zero textual matches for `0xe20` and `0xe38`.
- The ChatGPT.framework scan did not complete. Python raised `UnicodeDecodeError` while decoding the full `llvm-objdump` output (invalid UTF-8 byte at output position 1,648,462,907). Therefore no conclusion can be drawn about offset `0x470` from this attempt.

## Scanner correction

The offset scanner now consumes `llvm-objdump` output incrementally as raw byte lines and decodes each line with replacement for invalid UTF-8. This avoids retaining the multi-gigabyte disassembly in memory and prevents embedded non-text bytes from aborting the scan.

The trace workflow is retriggered by this report update. Its next run will determine whether the corrected scan completes and what references are actually present. No IPA or extracted binary is committed or uploaded.


## Attempt 2 — corrected offset scanner, valid broad scan

- Trace workflow: [#20](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51928760381) — passed.
- Static validation: [#93](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51928760434) — passed.
- The first address-regex correction still yielded zero matches; this was a false negative and is not treated as evidence.
- The subsequent scanner accepts the LLVM instruction-line format that includes address, raw instruction bytes, and disassembly text. Run #22 then recognized 2,760,368 OpenAIXPlat instruction lines and 40,811,847 ChatGPT.framework instruction lines.
- OpenAIXPlat: 231 textual matches for 0xe20 / 0xe38. Confirmed examples include 0xd8b80, 0xd8c34, 0xd8ce8, 0xd959c, 0xd968c, 0xd96dc, 0xd97a4, 0xd9944, and 0xd9aac. These corroborate the previously observed Valdi table-base adjustments. Additional 0xe38 memory accesses include loads at 0x1e1bc4 and 0x1e2528, and stores at 0x1e1c14 and 0x1e25e4. Their containing functions and field semantics were not yet resolved in this run.
- ChatGPT.framework: 15,301 textual matches for 0x470. The broad count includes unrelated stack-frame offsets and Swift runtime/literal-pool references; it must not be interpreted as 15,301 references to the ODC callback field. The earlier targeted ODCConversionService +load path still shows ldr x8, [x8, #0x470] followed by blr x8, but the source/population of that object field remains unresolved.
- The IPA and extracted Mach-O files were removed from the ephemeral runner; no binary artifact was uploaded.

## Next targeted pass

Run #24 adds containing-function resolution for the new 0xe38 load/store instruction addresses and expands data-flow capture for the ODC 0x470 access in 0x9aeb640. This should identify the enclosing functions and nearby register assignments without confusing instruction addresses with function starts. The new pass is still static analysis only; it does not prove runtime reachability or iOS 15/16 compatibility.
