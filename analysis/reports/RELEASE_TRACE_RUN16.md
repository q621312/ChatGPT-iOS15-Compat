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
