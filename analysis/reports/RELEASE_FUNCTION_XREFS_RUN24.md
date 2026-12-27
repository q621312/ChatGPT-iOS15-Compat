# Function-Level Bind Xref Audit — Run 24

Date: 2026-12-27
Pinned input: ChatGPT_1.2026.342.ipa
SHA-256: cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286
Workflow: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52132149881
Fix commit: c24c95cb184ce81043d997e3271e8c09e8efa1f3
Result: success.

## Outcome

The previous function attribution failure was a parser bug, not a missing Mach-O command. The `__TEXT` segment name was split on the two-character text sequence `\\0` instead of a NUL byte. Correcting that field parser enabled LC_FUNCTION_STARTS decoding.

| Binary | LC_FUNCTION_STARTS entries | Disassembly instructions | Bind xrefs | Assigned to function | Unresolved |
|---|---:|---:|---:|---:|---:|
| Main executable | 7,690 | 94,775 | 99 | 99 | 0 |
| ChatGPT.framework | 1,481,196 | 40,811,847 | 76 | 76 | 0 |

The scan now maps all 175 observed xrefs to stripped function start addresses. These are anonymous function boundaries (sub_<address>), not recovered source-level names.

## Main executable: AppIntents

- 99 code references touch 49 unique bind slots.
- All 99 references are assigned to LC_FUNCTION_STARTS function ranges.
- Representative imported symbols identify AppIntents intent metadata and behavior: IntentParameter, IntentModes, IntentAuthenticationPolicy, InputConnectionBehavior, IntentPerson, EntityQuery, ForegroundContinuableIntent, IntentFile, and CSSearchableIndex entity indexing.
- The presence of these references in the main executable means AppIntents is not confined to an optional dynamically loaded feature bundle. It still does not prove every containing function is invoked during launch.

The AppIntents reference surface is broad and includes type metadata, protocol/conformance descriptors, and async operation entry points. A compatibility strategy that merely disables a visible Siri/Shortcuts screen is not sufficient evidence that the loader dependency can be removed.

## ChatGPT.framework: function clusters

The 76 references resolve to 33 unique bind slots:

| Library | References | Function-level clusters | Slots |
|---|---:|---:|---:|
| ActivityKit | 55 | 31 | 16 |
| FinanceKit | 13 | 7 | 10 |
| MarketplaceKit | 6 | 2 | 6 |
| libswiftObservation | 2 | 2 | 1 |

Key clusters from the scan:

- ActivityKit: state cases and Activity.update/end methods occur in several function regions, including 0x36d7658, 0x36d8cc8, 0x36d9694, 0x36da818, 0x3d8ef20–0x3d967d0, 0x3fc6ed0, and 0x5204fe4–0x5205290. Push-token and state/content update iterator metadata also appears.
- FinanceKit: seven function clusters around 0x78ee090–0x78eedb0 and 0x78ff0ec reference FinanceStore data types, background data types, update frequency, and authorization APIs.
- MarketplaceKit: two clusters at 0x8ef06fc and 0x8ef1488 reference AppDistributor.current and distributor cases.
- Observation: two function starts at 0x4a99578 and 0xf13038 reference ObservationRegistrar metadata.

These are containing functions, not yet call-graph roots. Function names are stripped and must not be inferred from addresses alone.

## Engineering interpretation

1. The function-boundary blocker is resolved. Function attribution coverage is now 100% for the narrow ADRP-to-LDR/STR xref pattern in both scanned binaries.
2. AppIntents appears across many main-executable functions, including metadata/conformance paths. This raises the risk of broad static coupling on iOS 15.
3. FinanceKit and MarketplaceKit remain iOS 16.2 blockers because their framework availability is newer than the target OS. The observed references are concentrated into a relatively small number of function ranges, making them stronger candidates for isolated compatibility work than AppIntents.
4. ActivityKit references are present in multiple framework regions and include both state metadata and operations. Removing only one UI surface is unlikely to be sufficient.
5. Observation has only two narrow direct code xrefs in this scan, but this is not proof that its other imports or metadata references are unused.

## Limits

- The scanner finds short ADRP-to-LDR/STR references to selected chained bind slots. It does not find every possible instruction sequence, metadata relocation, indirect call, or runtime lookup.
- Function starts are stripped boundaries, not semantic names.
- No caller graph, runtime reachability, launch-time execution, or availability-guard analysis is established by this report.
- No binary patch was made. No compatible IPA was built, signed, or launched on iOS 15/16 hardware.

## Next step

Build a direct-branch caller index over the two binaries and trace callers of the identified function ranges. Correlate those callers with Objective-C class/method metadata, Swift conformance metadata, startup plugin registrations, and app lifecycle entry points. Do not patch the minimum OS or remove load commands until the dependency's startup and metadata reachability is understood.
