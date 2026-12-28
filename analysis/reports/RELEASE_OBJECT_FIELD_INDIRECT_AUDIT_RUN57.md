# Release v1 IPA Object-Field Indirect Branch Audit — Run 57

Date: 2026-12-28
Repository: q621312/ChatGPT-iOS15-Compat
Pinned input: ChatGPT 1.2026.342, SHA-256 `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`

## Execution evidence

- Full IPA workflow: [Run 57](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52212092252) — success.
- Static audit tests, LLVM installation, pinned IPA download/hash verification, main executable and ChatGPT.framework extraction/audit, and artifact upload all completed successfully.
- Artifact ID: `18016193320`
- Artifact SHA-256: `c3c76c631e1ad5dff39b3773f04727cdfe4848580f7563f9a7879ddacabf45fe`
- Artifact: `release-v1-symbol-xref-caller-audit`

## Results

### Framework-side iOS 16 missing-framework paths

The four selected second-hop target functions yielded six indirect call sites. All six now classify as `object_field_load` rather than generic unresolved indirect targets:

| Caller function | Indirect call | Register | Pointer load | Object base + offset |
|---|---:|---|---|---|
| `0x78eda2c` | `0x78edb44` | x9 | `ldr x9, [x24, #0x8]` | x24 + 0x8 |
| `0x78eda2c` | `0x78edbcc` | x8 | `ldp x8, x20, [x22, #0x60]` | x22 + 0x60 |
| `0x78eda2c` | `0x78edbdc` | x8 | `ldp x8, x20, [x22, #0x70]` | x22 + 0x70 |
| `0x78edf5c` | `0x78edf98` | x8 | `ldp x8, x20, [x22, #0x148]` | x22 + 0x148 |
| `0x78edf5c` | `0x78edfac` | x8 | `ldp x8, x20, [x22, #0x198]` | x22 + 0x198 |
| `0x78edf5c` | `0x78edfb8` | x8 | `ldp x8, x20, [x22, #0x1a8]` | x22 + 0x1a8 |

This confirms the immediate pointer source is a field in an object/register-relative structure. It does **not** resolve the final function address, establish the object's type/layout, prove the indirect calls are FinanceKit API entry points, or prove runtime reachability.

### Main executable AppIntents-related path

For the 20 third-hop target functions, the scan records 1,337 indirect branch sites overall, but only the selected target function `0x100056c60` contains the 90 sites relevant to this trace:

- 39 `compiler_stack_check` — classified as calls through the `___chkstk_darwin` literal-pool symbol.
- 3 `object_field_load` — object-field pointer sources:
  - `0x100057270`: x24 loaded from [x24 + 0x8].
  - `0x100057600`: x8 loaded from [x8 + 0x68].
  - `0x1000576a0`: x8 loaded from [x8 + 0x8].
- 48 `unresolved_indirect_target` — no source classification established by the bounded preceding-instruction window.

The previous 90-site apparent dynamic-call cluster is now materially reduced: 39 are confirmed compiler stack checks; the remaining 51 comprise three object-field loads and 48 unresolved sites. Proximity to an AppIntents bind xref remains correlation only, not proof of a call into AppIntents.

## Interpretation and next analysis

The scanner now identifies the immediate load form for all six framework-side indirect calls, a useful step beyond the Run 55 generic unresolved classification. The next useful step is a bounded def-use/store analysis: trace the object bases (x22/x24) and locate writes to the corresponding offsets, while accounting for control-flow and register clobbers. Until that identifies the actual targets or a runtime test confirms the path, do not design a compatibility shim from these six sites alone.

No compatibility patch or IPA has been produced by this audit. No iOS 15/16 device installation, launch, login, conversation, voice, or media tests have been performed.
