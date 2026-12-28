# Run 53 indirect-branch classification and investigation

- Workflow run: [52208916615](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52208916615)
- Source commit: `8cdd7c5f3c0e20da4ed08f08574bed1796235ed6`
- Artifact: `release-v1-symbol-xref-caller-audit` (ID `18016400625`)
- Artifact digest: `sha256:d8911b3b77a60838f8398b6fdb40ccc5c299608513c4248fbfc39e54dc3a39b6`
- Pinned IPA SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`

## Result

The updated literal-pool classifier ran against the actual pinned release IPA and the complete audit job succeeded.

### Main executable: AppIntents third-hop function

Function `0x100056c60` contains one AppIntents bind-slot xref:

`_$s10AppIntents0A19ShortcutPhraseTokenO15applicationNameyA2CmFWC`

The function contains 90 indirect call sites (all BLR):
- 39 classified as `compiler_stack_check`, with the matching literal-pool symbol `___chkstk_darwin`.
- 51 remain `unresolved_indirect_target`; their branch registers are loaded from object/stack state or propagated through registers rather than the matching literal-pool helper pattern.

The single AppIntents xref is at `0x100057238`. The 51 unresolved indirect calls are between `0x100057270` and `0x100059008`. Their nearest same-function bind-xref is that one AppIntents reference, at distances ranging from 56 to 7,632 bytes. This is only address proximity: it does not prove any indirect call invokes AppIntents.

### ChatGPT.framework: FinanceKit caller functions

The framework hop-2 scan found six indirect call sites:
- Function `0x78eda2c`: 3 unresolved BLR sites.
- Function `0x78edf5c`: 3 unresolved BLR sites.

Neither of these two caller functions contains a missing-framework bind xref itself. Their call relationship to FinanceKit xref-bearing functions was established in earlier hop-1 correlation, but the indirect call targets remain unresolved. The current evidence does not identify the function pointer target or prove that these BLR instructions dispatch into FinanceKit.

## Interpretation and next work

The classifier removes a real false-positive class: compiler stack-check helper calls are no longer mixed with unresolved object/function-pointer dispatch. It deliberately leaves the 51 closure/object-loaded sites and six FinanceKit-related sites unresolved.

Next analysis should trace register definitions and object/witness-table provenance for the six FinanceKit-related sites, then determine whether the unresolved AppIntents sites are Swift closure dispatch, protocol witness dispatch, or another indirect-call category. Do not build framework stubs or remove load commands based only on this report.

This is static evidence only. It does not establish runtime reachability, launch success, or iOS 15/16 compatibility.
