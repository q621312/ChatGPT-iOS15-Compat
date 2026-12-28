# Release v1 indirect-call investigation — Run 49

## Reproducibility

- Repository: q621312/ChatGPT-iOS15-Compat
- Full IPA audit: [Run 49](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52207295251)
- Static checks: [Run 256](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52207295249)
- Artifact ID: 18015780281
- Artifact digest: sha256:847ad2f9059855ec3805a0e7d8cbe81a39b242b029e5544b7603e3ec0ae7d414
- Pinned Release IPA download and SHA-256 verification: successful.
- Static audit tests and complete IPA audit workflow: successful.

## Key correction: main executable AppIntents candidate

The third-hop inventory previously reported 90 BLR instructions in function `0x100056c60`. Inspecting the saved eight-instruction pre-call windows shows the same pattern repeatedly:

```asm
adrp x16, ...
ldr  x16, [x16, #0x4c8] ; literal pool symbol address: ___chkstk_darwin
blr  x16
```

The branch register is explicitly loaded from a literal-pool entry annotated by llvm-objdump as `___chkstk_darwin`. These are compiler stack-check helper calls, not 90 AppIntents runtime dispatches. The function has one AppIntents bind-slot reference to `AppShortcutPhraseToken.applicationName`, but the 90 BLR sites do not establish calls to that API.

This is an important false-positive reduction. Do not use those 90 sites as evidence for an AppIntents shim or feature reachability.

## iOS 16 unresolved indirect dispatch candidates

Two FinanceKit-related upstream functions remain more interesting:

- `0x78eda2c`: three BLR sites. At `0x78edb2c`, x9 is loaded from `[x24, #0x8]` before `blr x9`; the other two use x8 values loaded from object/stack state.
- `0x78edf5c`: three BLR sites. x8 is loaded from object state via `LDP` before each `blr x8`.

These are consistent with indirect object/function-table dispatch, but the current evidence does not resolve the target address or prove that the dispatch enters FinanceKit. The two functions are caller paths associated with FinanceKit enum/static metadata references; the dispatch target must be traced before drawing conclusions.

## Whole-image indirect-branch context

| Image | BLR | BR | Total |
|---|---:|---:|---:|
| Main executable | 1,084 | 253 | 1,337 |
| ChatGPT.framework | 392,525 | 65,702 | 458,227 |

These are whole-image instruction counts, not counts of calls to any particular missing framework.

## Engineering follow-up

A targeted classifier has now been added to the indirect-branch scanner. It labels a site as `compiler_stack_check` only when the same branch register is visibly loaded by an LDR line containing the literal-pool annotation `___chkstk_darwin`. All other indirect targets remain `unresolved_indirect_target`; the scanner does not infer a destination from register use alone.

A regression test covers both the stack-check classification and an unresolved object-loaded function pointer. The code change is committed, but its subsequent workflow validation is still pending.

Next, decode the FinanceKit functions' object layouts and track x8/x9 definitions beyond the eight-instruction window. Correlate any resolved targets with Swift metadata/witness tables and the exact bind-slot addresses. Do not stub based solely on a nearby BLR.

## Compatibility completion

This is still static binary analysis. No compatibility shim, patched IPA, or iOS 15 / iOS 16.2 device launch validation exists yet. Actual compatibility completion remains **0%**.
