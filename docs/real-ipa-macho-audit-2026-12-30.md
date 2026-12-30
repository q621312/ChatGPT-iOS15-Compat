# Original ChatGPT 1.2026.342 IPA: real Mach-O fixup audit

Date: 2026-12-30

## Input identity

- Release asset: `ChatGPT_1.2026.342.ipa`
- Source: https://github.com/q621312/ChatGPT-iOS15-Compat/releases/tag/v1.0.0
- SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`
- The CI job downloaded the release asset and verified this digest before scanning.
- The IPA was read-only; no executable or package content was modified.

## Inventory result

| Measure | Result |
|---|---:|
| ARM64 Mach-O images/slices parsed | 19 |
| Unsupported Mach-O images | 0 |
| Mach-O parse failures | 0 |
| Main ChatGPT executable parsed | Yes |
| Classic bind slots successfully decoded | 2,504 |
| Chained bind slots | 167,299 |
| Chained rebase slots | 1,041,387 |
| Total fixup-slot entries | 1,211,190 |
| Unique physical fixup slots | 1,211,188 |
| Overlapping physical slot entries | 2 |
| Unique library/symbol pairs represented by fixup slots | 19,744 |
| Classic bind offset-overflow recovery events | 101 |

The scan selected ARM64 slices from FAT/FAT64 containers and walked thin ARM64 images. The two Watch app binaries that were initially classified as unsupported FAT containers were subsequently covered by ARM64 slice selection.

## Classic-bind offset recovery status

The tolerant-decoder pass shows that the original oversized offsets are not just two isolated malformed records. The regular bind streams contain repeated offset-accumulation overflows:

- LiveKitWebRTC.framework/LiveKitWebRTC: 8 overflow events in the regular bind stream; 12 valid bind slots retained from that stream and 1,009 bind operations skipped while the segment offset was invalid. Its lazy-bind stream decoded 381 slots.
- Lottie.framework/Lottie: 93 overflow events in the regular bind stream; 1,519 valid bind slots retained and 1,725 bind operations skipped while the segment offset was invalid. Its lazy-bind stream decoded 581 slots and its weak-bind stream decoded 2 slots.

These are offset recovery events, not Mach-O parser failures. All 19 ARM64 images still parse, with zero unsupported images and zero parser-level errors. The decoder fails closed during each invalid-offset interval, does not fabricate addresses, and resumes only after a later valid segment-and-offset opcode.

The audit also identifies two overlapping physical slot addresses in Lottie (0x1a4b80 and 0x1a4b88), each represented in both the regular bind and weak-bind streams. They are retained as two stream records per physical address; the unique physical-slot total excludes those two extra entries.

The 2,504 classic bind slots are successfully decoded records, not a claim that every bind operation in the two affected regular streams was recovered. The 101 overflow events and 2,734 skipped bind operations remain an explicit inventory gap. The latest decoder additionally records the segment offset before overflow, the overflowing delta, the operand bytes, and the last segment-reset opcode offset to support opcode-level diagnosis.

## Validation

- Latest compatibility/policy workflow run #79: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52712116777
- Latest audit artifact: `chatgpt-v1-original-ipa-macho-fixup-audit` (run #79)
- Latest policy-linked slot artifact: `chatgpt-v1-policy-linked-fixup-slots` (run #79)

The policy, decoder, fixup-slot join, FAT/FAT64 ARM64 slice-selection, and Python syntax-check stages passed in run #79. The original IPA digest was verified again before the read-only scan.

## What this does not establish

- No compatibility dylib has been linked into ChatGPT.
- No Mach-O bind slot has been rewritten.
- No PAC signing, runtime ASLR relocation, or code signing has been performed.
- The audit does not establish that a particular unavailable API is reached during launch, or that a proposed shim has correct Swift ABI and runtime semantics.
- No modified IPA has been installed or tested on iOS 15 or iOS 16.2 hardware.

Next engineering target: use the newly recorded offset-before/delta/operand/segment-reset trace to explain why the two regular bind streams accumulate offsets beyond the 64-bit range; recover additional slots only where the opcode stream proves a valid reset; then extend ABI review across the 543 imported symbols that still lack exact symbol-level policy.
