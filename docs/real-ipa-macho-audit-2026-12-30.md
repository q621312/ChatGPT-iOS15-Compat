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
| Classic bind slots successfully decoded | 973 |
| Chained bind slots | 167,299 |
| Chained rebase slots | 1,041,387 |
| Total inventoried fixup slots | 1,209,659 |
| Duplicate slot entries | 0 |
| Unique library/symbol pairs represented by fixup slots | 19,721 |
| Classic bind stream errors | 2 |

The scan selected ARM64 slices from FAT/FAT64 containers and walked thin ARM64 images. The two Watch app binaries that were initially classified as unsupported FAT containers were subsequently covered by ARM64 slice selection.

## Remaining classic-bind exceptions

Two third-party framework bind streams did not pass the strict segment-boundary check:

1. `LiveKitWebRTC.framework/LiveKitWebRTC` — segment `__DATA_CONST`, segment index 1, decoded offset `0x10000000000000030`, segment vmsize `0x38000`.
2. `Lottie.framework/Lottie` — segment `__DATA`, segment index 2, decoded offset `0x1000000000000d710`, segment vmsize `0x38000`.

These values are outside the corresponding segment. The decoder records the stream-level exception and preserves the image's other independently decoded fixups; it does not guess or synthesize the missing bind addresses. The affected classic bind streams are therefore not fully inventoried. The reported 973 classic bind slots are the successfully decoded slots, not a claim that every classic bind in those two streams was recovered.

## Validation

- Compatibility/policy workflow run #56: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52709203502
- Real IPA audit workflow run #8: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52709203480
- Audit artifact: `chatgpt-v1-original-ipa-macho-fixup-audit`

The policy, symbol inventory, FinanceKit contract, Swift demangling, dry-run rewrite planner, dyld decoder, and FAT/FAT64 ARM64 slice-selection test stages passed in run #56. The audit job verified the original IPA digest and generated the machine-readable report.

## What this does not establish

- No compatibility dylib has been linked into ChatGPT.
- No Mach-O bind slot has been rewritten.
- No PAC signing, runtime ASLR relocation, or code signing has been performed.
- The audit does not establish that a particular unavailable API is reached during launch, or that a proposed shim has correct Swift ABI and runtime semantics.
- No modified IPA has been installed or tested on iOS 15 or iOS 16.2 hardware.

Next engineering target: explain the two oversized classic-bind offsets at opcode level, recover the valid slots preceding/around those stream errors without guessing, then join the complete per-image slot inventory to the evidence-gated symbol policy for a byte-accurate dry-run rewrite plan.
