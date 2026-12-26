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


## Run #26 — containing-function trace and ODC global-slot correction

- Trace [#26](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51930843215) passed; static validation [#97](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51930843275) passed. The pinned IPA checksum passed and the temporary IPA and extracted Mach-O files were removed.
- The ODCConversionService +load implementation at 0x9aeb640 loads a global value from 0xd3bc000 + 0xeb8; calls 0x9bfe1a0 and 0x9bf33fc; replaces the global at 0xe779350; then loads a function pointer from global slot 0xd3ba000 + 0x470 (absolute slot 0xd3ba470) and invokes it through blr x8.
- Correction: 0x470 in this ODC path is not shown to be an object-member offset. It is an address formed from an ADRP page plus a global-data-page offset. The 15,301 broad textual 0x470 hits remain non-specific and cannot be used as a count of ODC field references.
- OpenAIXPlat containing-function resolution identifies 0x1e1bc4 and 0x1e1c14 inside function 0x1e1b94; 0x1e2528 and 0x1e25e4 inside function 0x1e24dc; and 0x1e26bc / 0x1e26f4 / 0x1e2714 / 0x1e2728 inside function 0x1e26a8. The shown code reads globals at 0xed8000 + 0xe38 behind atomic-byte flag checks; function 0x1e26a8 also reads 0xe18 and passes size 8 to allocator helper 0xa9edfc. This is evidence of guarded global-state access, not proof of callback-table initialization or an unsupported API.
- Run #26 output truncated the full Valdi functions. The next trace revision raises the output limit and adds a targeted ADRP + same-register load/store scanner for the exact ODC slot 0xd3ba470.
- The exact-slot scanner has four synthetic fixtures (positive, wrong register, wrong page/stack offset, and out-of-window access). The four fixtures were executed locally and passed; they still need confirmation in GitHub Actions.
- Commits: [0c606535](https://github.com/q621312/ChatGPT-iOS15-Compat/commit/0c6065354629b7c4d428a2da2c62ea96a697a85d) adds the exact-slot scan and wider Valdi captures; [df40b447](https://github.com/q621312/ChatGPT-iOS15-Compat/commit/df40b44798c2ba5f9d04cb268234094a45c12fe8) extracts the parser; [355f066b](https://github.com/q621312/ChatGPT-iOS15-Compat/commit/355f066b621a5fe6552e4d6767ede0ed7d95539b) adds its regression tests.
- The latest scanner/test commits do not yet have an associated Actions run visible through the available run lookup. Do not treat them as CI-verified.