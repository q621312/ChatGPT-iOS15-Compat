# Release IPA symbol-import audit — Run 22

Date: 2026-12-27  
Pinned Release: `ChatGPT_1.2026.342.ipa`  
Bundle/version/build: `com.openai.chat` / `1.2026.342` / `48893747825`  
SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`

## Execution evidence

The pinned IPA was downloaded and SHA-256 verified in GitHub Actions. The workflow extracted only the main executable and `ChatGPT.framework/ChatGPT`, parsed their chained-fixup import tables, and removed the IPA afterward. No binary was modified or uploaded.

- Focused workflow: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52127465150
- Static checks and synthetic parser tests: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52127465113
- Parser implementation: [audit_chained_imports.py](../../scripts/audit_chained_imports.py)
- Ordinal decoder correction: `72a65e6971643d8d80a8db667db40c72f60f3013`

## Results

Both target images use chained-fixup import format 1 with uncompressed symbol strings.

| Image | Chained import records |
|---|---:|
| Main executable | 1,969 |
| ChatGPT.framework | 15,329 |

The table below counts import records by owning system library and dyld weak-import bit. These are not call counts and not counts of unique source-level API usages.

| System library | Main strong | Main weak | Core framework strong | Core framework weak |
|---|---:|---:|---:|---:|
| AppIntents | 312 | 45 | 7 | 0 |
| ActivityKit | 3 | 0 | 67 | 1 |
| FinanceKit | 0 | 0 | 14 | 9 |
| MarketplaceKit | 0 | 0 | 8 | 0 |
| libswiftObservation.dylib | 8 | 0 | 9 | 0 |

## Representative imported symbol families

The main executable's AppIntents imports include Swift protocol/type metadata and requirements for `EntityQuery`, `DynamicOptionsProvider`, `Intent`, `AppEntity`, `OpenIntent`, `AppShortcutsProvider`, and `IndexedEntity`. Its ActivityKit imports include `AuthorizationInfo` construction, metadata, and the `areActivitiesEnabled` property. Its Observation imports include `Observable`.

The core framework's ActivityKit imports include `Activity`, `ActivityAttributes`, content/state update streams, push-token updates, authorization information, and request/update/end APIs. FinanceKit imports include `FinanceStore`, authorization status, authorization requests, data types, and background-delivery APIs. MarketplaceKit imports include `AppDistributor` and its `current` value. Observation imports include `Observable` and `ObservationRegistrar` access/mutation operations. The exact mangled symbols are visible in the workflow log.

## What this changes in the compatibility assessment

1. **iOS 15 is not blocked only by a superficial framework load-command entry.** The main executable has 312 strong chained import records from AppIntents, 3 strong from ActivityKit, and 8 strong from the Swift Observation runtime. Those are actual symbol-import records in the main executable's chained-fixup table.
2. **The iOS 16.2 barrier remains concentrated in the main executable and core framework.** AppIntents and ActivityKit are available on iOS 16.2, but the main executable still has 8 strong Observation imports. The core framework has 14 strong FinanceKit imports, 8 strong MarketplaceKit imports, and 9 strong Observation imports.
3. **Weak imports must not be conflated with strong imports.** FinanceKit has 9 weak records alongside 14 strong records in ChatGPT.framework; the weak subset alone does not remove the strong dependency.
4. **The import table does not identify every bind site or prove a symbol is invoked on the foreground startup path.** It proves that the image contains chained import records associated with the named libraries. The load-command graph separately establishes required library dependencies.
5. **No safe patch is justified yet.** Removing or rewriting import records without tracing their fixup locations, Swift metadata references, and feature registration paths risks corrupting the image or causing later crashes. The next step is to map these import ordinals to their chained pointer locations and identify which references belong to startup-critical metadata versus feature-specific code.

## Parser correction discovered during this pass

The first implementation sign-extended every 8-bit/16-bit dylib ordinal. This misclassified valid positive ordinals above 127 as negative special ordinals in the large core framework import table. The decoder now treats only the three reserved encodings (`-1`, `-2`, `-3`) as negative and preserves all other values as unsigned positive indices. Synthetic tests cover high positive and reserved negative ordinals. The corrected run no longer reports spurious `UNKNOWN_ORDINAL` groups.

This remains static analysis only: no iOS 15/16 device launch, IPA patch, re-signing, or runtime compatibility claim has been made.
## Chained bind-site mapping (same pinned IPA)

The follow-up pass walked the chained pointer chains and mapped each bind pointer to its import-table symbol. The focused workflow completed successfully:

- Bind-site workflow: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52127684867
- Synthetic parser and bind-site tests: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52127716232

| Image | Pointer nodes walked | Bind sites | Unsupported pointer formats | Invalid import ordinals |
|---|---:|---:|---:|---:|
| Main executable | 5,829 | 2,163 | 0 | 0 |
| ChatGPT.framework | 1,028,071 | 132,234 | 0 | 0 |

### Bind sites for target dependencies

| Library | Main executable | ChatGPT.framework |
|---|---:|---:|
| AppIntents | 360 | 7 |
| ActivityKit | 3 | 96 |
| FinanceKit | 0 | 23 |
| MarketplaceKit | 0 | 8 |
| libswiftObservation.dylib | 9 | 207 |

The counts above are pointer bind sites, not unique APIs or function call counts. For example, the core framework has 9 Observation import records but 207 chained bind locations that resolve to those imports. The main executable has 8 Observation import records and 9 bind locations.

Representative VM addresses in the core framework's `__DATA_CONST` segment include:

- Observation: `0xcb90d48`, `0xcb990e8`, `0xcb9daa0`, `0xcba1ed8`, `0xcbb35f0`
- FinanceKit: `0xd3bd980`, `0xd3bd988`, `0xd3bd990`, `0xd3bd998`
- MarketplaceKit: `0xd3be570`, `0xd3be578`, `0xd3be580`, `0xd3be588`
- ActivityKit: `0xcce2c58`, `0xcce2c60`, `0xcce2c68`, `0xcce2c70`

This is stronger than an import-table-only inventory: each reported bind site is reached by walking a chained pointer and resolving its import ordinal. It still does not identify every code reference to a slot, establish runtime execution, or prove startup reachability. The next pass must map code references to these slots and then identify the containing functions.
