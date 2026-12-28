# Release IPA audit Run 55 — bind xref and indirect branch correlation

- Workflow: [Run 55](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52210215813)
- Source commit: `2683ecfeffde7d1d469e755088ee15ce0a994e3c`
- Artifact ID: `18016830757`
- Artifact SHA-256: `6f19ce1b5f341e1cecafbbbed1685b668a0f7d6e4081207e238ecef85e2f6a3f`
- Pinned release IPA SHA-256 verified: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`

## Correlation results

The full IPA audit and artifact upload completed successfully.

### Main executable

- 20 AppIntents third-hop target functions examined.
- 1 function has an AppIntents bind-slot xref and indirect sites.
- Function `0x100056c60`: 1 bind xref, 90 indirect sites.
- Classifications: 39 `compiler_stack_check`, 51 `unresolved_indirect_target`.

The remaining 51 sites must not be attributed to AppIntents solely because they share a function with an AppIntents bind-slot reference. The correlation script records this as function-level proximity only.

### ChatGPT.framework

- 4 FinanceKit/MarketplaceKit second-hop target functions examined.
- 2 functions contain indirect sites, 6 total.
- Both functions contain zero bind xrefs themselves; the relationship to missing-framework xref-bearing functions is through the prior direct-caller graph.
- Function `0x78eda2c`: 3 unresolved indirect calls.
- Function `0x78edf5c`: 3 unresolved indirect calls.

The captured instructions show the branch registers are loaded from object memory:
- `0x78eda2c`: x9 from `[x24, #0x8]`; x8 from object fields `[x22, #0x60]` and `[x22, #0x70]`.
- `0x78edf5c`: x8 from `[x22, #0x148]`, `[x22, #0x198]`, and `[x22, #0x1a8]`.

These are concrete object-field loads feeding indirect calls, but the final runtime targets and object layouts are not resolved. They are not proof that the calls enter FinanceKit.

## Next analysis

The next scanner revision classifies direct LDR/LDP object-field producers, captures base register and field offset, and stops backward attribution at an intervening write to the branch register. This should turn the six FinanceKit-path sites into evidence-backed object-field-load records without pretending to resolve their final targets.

No compatibility shim or load-command removal should be attempted until runtime/API dependency is established. This audit does not establish launch success or iOS 15/16 compatibility.
