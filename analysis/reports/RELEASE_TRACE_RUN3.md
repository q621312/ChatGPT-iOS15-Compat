# Release IPA Startup Trace — Run #3

**Workflow:** [Trace startup paths, shared dispatcher pass #3](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51923833445)  
**Result:** success. The workflow re-downloaded and verified the pinned Release asset, completed the expanded disassembly, and removed the temporary IPA.

## 1. Valdi module-factory dispatcher

The 15 module-factory `+load` IMPs converge on `0x8abb34`. Its first-pass disassembly:
- reads an object field at offset `0x690`;
- reads a floating-point field at offset `0x2b0` from the loaded object;
- calls `0x8aba5c`.

This is consistent with a shared registration routine receiving class-associated state/configuration, but the actual meaning of those fields and the callee still needs confirmation. The next pass follows `0x8aba5c`.

## 2. Type-converter registration dispatcher

The two converter-registration `+load` methods converge on `0xda144`. This dispatcher reads a word from the incoming object and uses several conditional branches/bit tests before selecting a continuation. The current branch-only summary does not resolve the descriptor layout or the eventual registration callback. The next pass inspects the branch destinations `0xda174`, `0xda194`, and `0xda1b8`.

## 3. Lottie replacement path

`ValdiLottieAnimatedImageView +load` calls `0xa9f7f8` and then enters `0x264464`. The latter calls `0x2644c4`, `0xa9f750`, and `0xaa3300`, with additional calls to `0xa9f834`. This path is separate from the 15 Valdi module-factory registrations and the two converter registrations. No old-OS-only API has been identified from this control-flow summary.

## 4. Sentry and ODC status

Sentry's launch-profile helper has a guarded indirect call through `x19` in `0x98a67dc`; the helper's branch target `0x176d40` did not expose further branch/load instructions in the bounded summary. ODC's `+load` still invokes the unresolved function pointer loaded from receiver offset `0x470`. Neither path is yet attributable to an unavailable OS framework.

## 5. What this establishes — and does not

The three passes show that the majority of OpenAIXPlat non-lazy `+load` implementations are small tail-branch trampolines converging on a few shared internal registration paths. That narrows the audit substantially: rather than treating 18 classes as 18 independent startup implementations, the next step is to decode the small number of shared dispatcher/callback paths.

This does **not** prove that those registrations are harmless on iOS 15/16, and it does not clear the core framework's strong dyld dependencies on AppIntents, ActivityKit, FinanceKit, MarketplaceKit, or Observation. Those dependencies remain a distinct, potentially earlier loader failure mode.
