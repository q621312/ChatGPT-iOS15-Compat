# Release v1 Second-Hop Caller Audit — Run 34

- Date: 2026-12-28
- Workflow run: [52200884637](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52200884637)
- Audited artifact: `release-v1-symbol-xref-caller-audit`
- Source IPA: Release v1.0.0, SHA-256 `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`
- Audit code revision: `3f3d6151233de9a0a49506a5642582abbedcaf78`

## Results

| Analysis scope | Second-hop targets | Targets with direct BL callers | Direct caller edges | Unique upstream caller functions |
|---|---:|---:|---:|---:|
| iOS 15 AppIntents path (main executable) | 118 | 24 | 28 | 20 |
| iOS 16 missing-framework path (ChatGPT.framework) | 4 | 0 | 0 | 0 |

### iOS 15 AppIntents

The 118 second-hop targets are the unique first-hop caller functions identified from the AppIntents xref-to-caller join. The second-hop disassembly scan found 28 direct `BL` caller edges into 24 of those 118 functions, originating from 20 unique upstream functions.

This establishes additional static call-graph connections, but it does not establish that these paths execute during application launch or that the AppIntents features are mandatory.

### iOS 16 missing frameworks

The four second-hop targets came from first-hop caller edges associated with FinanceKit and MarketplaceKit. None had a direct AArch64 `BL` caller in the scanned ChatGPT.framework image.

This is not proof that the code is unreachable. Calls may be indirect (for example through Swift witness tables, function pointers, Objective-C dispatch, or registration callbacks), or the path may originate outside this image. Follow-up work should inspect bind-site neighborhoods, indirect branch sites, metadata/registration references, and the relevant framework initialization paths before classifying these imports as optional.

The two Observation xref-bearing functions had no first-hop direct caller edges in the prior join, so they did not contribute second-hop targets.

## Interpretation and limitations

- The scanner analyzed the exact pinned release IPA after SHA-256 verification.
- Function boundaries were recovered from `LC_FUNCTION_STARTS`; symbols are stripped, so function identities are addresses, not source-level names.
- A direct `BL` edge is static evidence only. It is not runtime reachability, execution frequency, or launch criticality.
- Weak/lazy imports are not automatically treated as hard blockers.
- No binary compatibility patch, rebuilt IPA, iOS 15/16 installation, or device launch test is represented by this report.

## Next engineering steps

1. Add indirect-call and registration-reference analysis for the four iOS 16 targets.
2. Run third-hop caller tracing for the 118 iOS 15 AppIntents-path functions.
3. Correlate call paths with initializer/constructor sections and dyld load behavior.
4. Only then design narrowly scoped compatibility shims or feature guards and validate them on real iOS 15 and iOS 16 devices.
