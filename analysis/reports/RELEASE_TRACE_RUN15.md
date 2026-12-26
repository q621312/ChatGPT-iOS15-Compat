# Release Startup Trace — Run #15

## Scope and reproducibility
- Baseline: pinned public Release IPA `ChatGPT_1.2026.342.ipa` (SHA-256 checked by the workflow).
- Target: `OpenAIXPlat.framework/OpenAIXPlat`.
- Method: bounded ARM64 disassembly summaries from `scripts/trace_release_startup.py`; only branch/load/data summaries were emitted.
- Workflow: [Trace Run #15](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51926727555).
- Static validation: [Run #85](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51926727621).
- Both workflows completed successfully. The temporary IPA and extracted Mach-O images were removed; no binary artifact was uploaded.

## Findings

### Post-container-dispatch continuation
- The previously observed caller `0xd8b44` traverses 0x20-byte records, dispatches through the indexed table rooted at `x24 + 0xe20`, and reaches `0x47b04`.
- `0x47b04` contains calls to `0xa9ee44` and `0xa9edcc`. Neither target produced branch/load instructions in the bounded summaries.
- `0x49954` calls `0x499a4`; `0x499a4` calls `0xa9e7b4`. The `0xa9e7b4` target likewise produced no branch/load instructions in the bounded summary.
- The targets `0xa9e694` and `0xa9ede4` were also inspected because they are reached from the same object/container-management paths. Their bounded summaries contained no branch/load instructions.

### Interpretation and limits
- This pass extends the cleanup/registration call graph but does not identify a new iOS API dependency or a concrete iOS 15/16 incompatibility.
- “No branch/load instructions captured” is a limitation of the bounded summary, not proof that a helper is harmless or semantically understood.
- The 0xe20 callback table's contents, index meanings, and population site remain unresolved. Do not conflate the 0x40-byte nested record initialized by `0x10bd4c` with the 0x20-byte records traversed by `0xd8b44`.
- The dyld-sensitive linked-framework inventory is unchanged: core links include ActivityKit, AppIntents, FinanceKit, MarketplaceKit, and Observation; OpenAIXPlat links Observation. This trace does not establish which of these dependencies is the first launch blocker on iOS 15/16.

## Next investigation
1. Resolve the helper bodies and their symbol/stub mappings using exact function boundaries and nearby call sites, rather than inferring semantics from names or proximity.
2. Trace the 0xe20 table's writes/population sites and correlate them with the record traversal.
3. Continue the separate ODC indirect callback investigation at object offset 0x470.
4. Map the main executable's strong dependency graph and distinguish dyld load-time blockers from optional framework paths.

No Apple-platform build, binary patch, or device compatibility test was performed in this run.
