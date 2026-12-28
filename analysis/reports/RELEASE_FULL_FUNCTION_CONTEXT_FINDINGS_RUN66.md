# Run 66 full-function context findings and artifact correction

- Workflow: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52216741629
- Head: `e74141140aecfc9dcc72085b5fe1ad23d309f32d`
- Result: success; static tests, pinned IPA hash verification, full Mach-O audit, and artifact upload all succeeded.
- Artifact ID: `18017654235`
- Artifact SHA-256: `904fe914b4264e102e2677a64ccc6744b537f65c7039e4314bfb19e97131876c`
- Pinned IPA SHA-256 verified: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`

## New structural evidence in ChatGPT.framework

The new full-function extraction captured all 4 framework hop-2 functions and all 20 main executable hop-3 functions. The selected FinanceKit-related function bodies contain the following exact data flow.

### Function 0x78eda2c

- At entry, x22 is saved to the stack but is not assigned a new value inside this function before its first object access.
- It reads the object fields at x22+0x60 and x22+0x70 as register pairs:
  - `ldp x8, x20, [x22, #0x60]`
  - `ldp x8, x20, [x22, #0x70]`
- Each pair is copied to another pair of fields and the first register is called:
  - `stp x8, x20, [x22, #0x198]`; then `blr x8`
  - `stp x8, x20, [x22, #0x1a8]`; then `blr x8`

### Function 0x78edf5c

- x22 is likewise used as an incoming base register; no in-function assignment to x22 appears before these accesses.
- It loads the exact pairs previously written at matching offsets:
  - `ldp x8, x20, [x22, #0x198]`; then `blr x8`
  - `ldp x8, x20, [x22, #0x1a8]`; then `blr x8`
- It also loads and calls a third pair at x22+0x148.

## Interpretation

The matching pair semantics are stronger than a coincidence of numeric offsets: both functions treat each 16-byte field as a pair `(callable pointer, associated context)`, then invoke the first word. The producer function copies two pairs into offsets `0x198` and `0x1a8`; the consumer function loads those same pairs and invokes the first word.

This is consistent with callback/closure slots preserved in a shared async context or state-machine object. x22 is a live-in base in both functions, which is also consistent with a compiler-provided context register. However:
- The direct-BL caller audit found no ordinary direct callers for either selected function, so static direct-call edges do not establish that they are called with the same object instance.
- This does not resolve the actual function pointer destinations.
- It does not prove that either callback directly enters FinanceKit; the relationship to FinanceKit is through the earlier bind-xref caller graph.
- No compatibility shim should be implemented from this evidence alone.

## AppIntents context

The full main-executable function `0x100056c60` contains 2,450 instructions. The extraction now preserves the entire body, enabling targeted analysis around the AppIntents bind xref and the remaining object-field indirect calls. This run does not resolve the 45 remaining indirect targets.

## Artifact format issue and correction

Run 66 successfully uploaded the function-context JSON files, but a newline-escaping defect appended the two literal characters `\\n` after each JSON document. The JSON payload itself was complete and recoverable after stripping that suffix. The extractor has been corrected to emit a real newline and normalize disassembly line endings. The workflow now runs `python -m json.tool` against both context files before artifact upload, so malformed JSON fails the job instead of silently shipping.

Fix commits:
- `4c709657cf58bd335711ed2c968ef7b8f64a3127` — correct JSON newline and line normalization.
- `d9e80939d6e220ca7976ec75d2b46de5b5b3073e` — validate both JSON artifacts in CI.

## Next analysis

Trace the two callback/context pairs through the surrounding Swift async state-machine transitions and determine where the callable pointers originate. Keep the pair's context word (x20) intact when reconstructing indirect call ABI. Also inspect the AppIntents object-field loads separately; do not infer their target from proximity to the AppIntents bind slot.
