# AppIntents function-context dataflow review — Release v1

- Basis: Run 66 full-function context artifact, ID `18017654235`.
- Workflow: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52216741629
- Pinned IPA SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`

## Confirmed AppIntents bind reference

The main executable function `0x100056c60` contains the bind-slot load at `0x100057238`:

- slot VM address: `0x1000b7b48`
- imported symbol: `_$s10AppIntents0A19ShortcutPhraseTokenO15applicationNameyA2CmFWC`
- operation: `ldr x8, [x8, #0xb48]`

The following instructions read a 32-bit value through the resolved slot and then access an object field at `x24+0x68`. A few instructions later the code loads a pointer from `x24+0x8` and invokes it through `blr x24` at `0x100057270`. The same register is called again at `0x1000572e0` and `0x10005736c`.

## Three object-field indirect-call patterns

The full body exposes three load origins identified by the previous indirect audit:

1. `0x100057264: ldr x24, [x24, #0x8]`; indirect calls through x24 at `0x100057270`, `0x1000572e0`, and `0x10005736c`.
2. `0x1000575e0: ldr x8, [x8, #0x68]`; the value is saved to a stack slot and called at `0x100057600`.
3. `0x100057688: ldr x8, [x8, #0x8]`; the value is saved to a stack slot and called at `0x1000576a0`.

These are object-field-derived indirect calls, not direct imported symbol calls. The AppIntents enum-case bind xref is in the same function, but the function also constructs and invokes several closures/witness-like objects. Therefore the bind reference does not prove that each of these indirect calls targets AppIntents.

## Why the finding matters

The main function is a 2,450-instruction generated/optimized routine with multiple indirect dispatch paths. It cannot be safely handled by replacing every `blr` or returning a dummy value. A compatibility strategy must preserve:
- the correct Swift calling convention and argument/result registers;
- object and closure context ownership/lifetime;
- enum and protocol witness semantics;
- async continuations and error propagation.

The audit still does not show which indirect call sites are required during app startup versus only when the AppIntents shortcut feature is exercised.

## Next steps

- Run the new callback-pair correlation against the framework context to validate the x22+0x198 and x22+0x1a8 producer/consumer relationship mechanically.
- Extend pointer provenance analysis to the three main executable object-field loads.
- Continue separating hard dyld launch blockers from feature-specific runtime calls before attempting any weak-link or shim patch.

No compatibility patch has been produced by this analysis.
