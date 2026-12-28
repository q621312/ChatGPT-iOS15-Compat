# Indirect branch global-slot fixup audit — Run 52258178886

Date: 2026-12-28  
Pinned IPA SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`

## Result

The global-slot resolver was tightened to follow the last definition of the BLR register. It now rejects stale ADRP values if an intervening load overwrites the register. The regression tests cover both a valid ADRP+LDR chain and a false-positive sequence with a stack reload.

Static checks passed, and the full IPA initializer audit completed successfully.

Only one indirect branch in the examined initializer/local-callee set resolves as a direct global-slot chain:

| Image/function | BLR site | Register | Global slot | Resolved import |
|---|---|---|---|---|
| ChatGPT.framework / `0x9ad0aa8` | `0x9ad0ac0` | x16 | `0xd3ba6d8` | `___chkstk_darwin` from `/usr/lib/libSystem.B.dylib` |

The chained fixup is a bind using `DYLD_CHAINED_PTR_64_OFFSET`, import ordinal 6333, `weak_import=false`.

The previously observed platform `0x6c084` sequence is no longer incorrectly attributed to a global slot: its BLR register is reloaded from a stack-passed object after the earlier ADRP, so the conservative resolver rejects it.

## Interpretation

This confirms the core framework's lone initializer BLR is a Darwin stack-probing call, not a missing-framework API. Other initializer BLRs remain classified by instruction shape as C++ virtual dispatch/callbacks, not as resolved global imports. Their dynamic targets are not yet fully identified.

## Evidence

- [Full IPA audit with conservative indirect-slot resolver](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52258178886)
- Static regression suite: [Run 52258178864](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52258178864)
- Artifact ID: `18032909526`
