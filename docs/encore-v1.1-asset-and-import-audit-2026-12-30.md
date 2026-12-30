# Encore-Lite v1.1 asset and import audit — 2026-12-30

## Source and evidence

The source is the existing v1.1 Release asset `ChatGPT.ipa`, pinned by SHA-256:

`cc09b625c47e0757d34181809b1ead015d14c678b2f1569c499f75c04e7d5c43`

Evidence:
- Assets.car extraction and SVG preprocessing: Actions artifact `18242110771`, workflow run `52752017013`.
- Startup/loader and legacy import-strength audit: [run 52758121368](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52758121368), artifact `18243919510`.
- EncoreApps16/EncoreUIKit16 initializer disassembly: [run 52758598799](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52758598799), artifact `18244766258`.
- CoreUI 1011 scar round-trip smoke test: [run 52759489957](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52759489957). The pinned scar build and source-IPA verification have passed. The final no-edit round-trip passed for both target catalogs in [run 52761350626](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52761350626).

No IPA has been rewritten, signed, installed, or published. The catalog changes below were performed only in disposable runner copies; the resulting CAR files were not published.

## 1. Assets.car inventory and offline SVG transform results

The v1.1 IPA contains 40 Assets.car files. The existing carfile-go v0.8.0 pipeline decoded catalog metadata and extracted raw SVG renditions.

Catalog metadata:
- 38 catalogs report CoreUI 1011.
- One catalog reports CoreUI 1010.
- One catalog reports CoreUI 916.
- 39 catalogs report deployment platform version 18.0; one reports 14.0.

The decoded SVG corpus contains 5,171 SVG renditions. The read-only matcher audit classified them as:

| Classification | Count |
|---|---:|
| Exact Encore transform-hook input shape | 4,860 |
| Encore group shape, but unsupported matrix/group structure | 9 |
| Transformed group not matched by Encore's current matcher | 3 |
| No relevant group transform | 299 |

The offline baker then produced transformed copies for all 4,860 exact candidates. Its post-bake audit reports 4,860 symbol groups without a remaining transform; the other 311 files were copied unchanged. This demonstrates that the offline path can process the same SVG transform subset as the Encore hook on the extracted rendition files.

Important limits:
- This is an extracted-file preprocessing result, not a rebuilt Assets.car.
- The baker's success status is a structural transformation result, not a visual-rendering test.
- Unsupported and noncandidate files were copied unchanged.
- The main App catalog's 45 target symbol renditions have now been inserted into a disposable CoreUI 1011 rebuild and passed independent validation (details below). No baked SVG has been inserted into the IPA itself.

## 2. ChatGPT-specific symbol targets

The catalog metadata audit found five target symbol families in the app-level catalog and the same five in the ChatGPT framework's Assets_Assets catalog:

- `OpenAI/Symbols/codex`
- `OpenAI/Symbols/dot-blossie`
- `OpenAI/Symbols/microphone`
- `OpenAI/Symbols/square-and-pencil`
- `OpenAI/Symbols/voice`

Each symbol has 15 rendition records: six internal-reference/raster-layout records and nine vector-layout records (layout ID 1017, pixel format ` GVS`). This yields 45 vector renditions in the app-level catalog and another 45 in the ChatGPT framework catalog.

These are concrete candidates for a no-hook asset fallback. They are not yet confirmed as the exact assets visible in every screenshot or broken UI state.

## 2A. No-edit CoreUI 1011 round-trip gate

The pinned scar commit `5b77611275909a2a05a6b57511d843485f4311e7` successfully decompiled and recompiled both target catalogs without edits.

| Catalog | CoreUI | Renditions | Facets | Semantic metadata | Decoded SVG payloads |
|---|---:|---:|---:|---|---|
| App-level `Assets.car` | 1011 | 99 | 18 | Identical | Byte-identical |
| ChatGPT.framework `Assets.car` | 1011 | 9,554 | 1,079 | Identical after normalizing storage-only ordering | Byte-identical |

The framework catalog initially showed 114 Internal Link TLVs whose typed `linked_key` pairs were serialized in a different order. The parsed type/value pairs, linked rectangle, and linked layout were unchanged. The semantic comparator now treats that typed key as an unordered set and excludes the redundant raw `hex` serialization field for this TLV type. All 9,554 rendition records then compare equal. This is a semantic comparison; it is not a byte-for-byte CAR comparison.

## 2B. App-level five-symbol patch experiment

The isolated patch workflow [run 52761121182](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52761121182) baked all 45 target vector renditions in the app-level catalog:

- Five symbol families × nine SVG renditions each = 45.
- The rebuilt catalog remains CoreUI 1011 with 99/99 rendition records and 18 facets.
- Semantic metadata comparison reports no changed rendition metadata.
- The catalog contains 46 SVG payloads before and after; exactly the 45 expected target files changed, and the remaining logo payload stayed byte-identical.
- The output was parsed by scar and carfile-go after recompilation.

This is a validated disposable `Assets.car` edit, not a device rendering test and not an IPA build. The equivalent 45-rendition patch for the ChatGPT.framework catalog also passed in [run 52761729264](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52761729264): 9,554/9,554 rendition records remain, semantic metadata is equal, and exactly the 45 expected target SVG files change among 4,892 SVG payloads.


## 2C. Apple assetutil validation

Apple's `assetutil` successfully parsed both original CoreUI 1011 catalogs on a macOS GitHub runner ([run 52761997473](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52761997473)). It returned 100 records for the app-level catalog and 9,555 for ChatGPT.framework, with `CoreUIVersion = 1011` and `PlatformVersion = 18.0`. All five target symbol names were present. The patched-catalog check also passed in [run 52762206842](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52762206842): Apple assetutil parsed the modified app and framework catalogs with 100 and 9,555 records respectively, CoreUI 1011/platform 18.0, and retained 45 and 4,743 Vector Glyph records. The two smaller catalogs are being added to a final all-catalog Apple-parser run.

## 2D. Full Encore SVG candidate distribution

The exact-pattern transform candidates are concentrated in four catalogs:

| Catalog | Encore transform candidates | Total SVG payloads |
|---|---:|---:|
| App-level `Assets.car` | 45 | 46 |
| ChatGPT.framework `Assets_Assets.bundle/Assets.car` | 4,743 | 4,892 |
| MessagesExtension `Assets.car` | 54 | 54 |
| ChatGPTConversation `Assets.car` | 18 | 18 |
| **Total** | **4,860** | **5,010** |

The two smaller catalogs passed no-edit scar round-trip, semantic metadata comparison, and decoded-SVG byte comparison before their 54 and 18 candidate edits. Their individual patch validations also passed. The remaining 161 SVG payloads in the other 36 catalogs have no matching Encore transform candidate and are left untouched. The full four-catalog combined build plus Linux verification passed in [run 52763521103](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52763521103): all 4,860 candidates baked, all four semantic metadata checks passed, and all four SVG delta checks matched their exact expected file lists. Its macOS Apple assetutil job is queued.

## 3. iOS 15 versus iOS 16.2 import-strength boundary

The legacy chained-import audit succeeded for the main executable, ChatGPT.framework, and OpenAIXPlat.framework:
- chained import format 1 supported in all three audited images;
- zero invalid import ordinals;
- 2,163 bind sites in the main executable, 132,234 in ChatGPT.framework, and 14,202 in OpenAIXPlat.framework.

The main executable has strong load commands for AppIntents and ActivityKit. The ChatGPT.framework also has strong load commands for both. The audit classifies both frameworks as unavailable on iOS 15 but available on iOS 16.2. The main executable has 246 strong AppIntents import records and three strong ActivityKit import records; ChatGPT.framework has three strong AppIntents import records and 67 strong ActivityKit import records.

ChatGPT.framework's FinanceKit and MarketplaceKit dependencies are weak-linked in the audited load commands. Their iOS 16.2 absence is therefore not a strong-load blocker in this audit.

This confirms that the v1.1 package is not an iOS 15 target. It is not enough to lower `MinimumOSVersion`; the main executable and framework contain strong dependencies on iOS 16-era frameworks. iOS 15 requires a separate compatibility build or selective feature removal/rewriting.

The import-strength audit did not include EncoreApps16/EncoreUIKit16 as image targets; their own build minimums and dependencies are documented separately in `encore-v1.1-runtime-bootstrap-findings-2026-12-30.md`.

## 4. No-hook standalone consequence

The initializer disassembly established that the CoreSVG transform hook is installed through `EncoreHookFunction`. If no compatible function-hook backend is found, that function can return null and the SVG transform installer exits without installing the hook.

The offline SVG preprocessing output is therefore the most direct route to reproduce this specific repair in a standalone TrollStore package without attempting to embed a jailbreak hook runtime.

## 5. Next gates

1. Complete Apple's `assetutil` parse of both patched CoreUI 1011 catalogs. The original catalogs already pass; the patched-catalog run is in progress.
2. Preserve the current 90-rendition offline patch as a disposable intermediate until Apple's parser check passes.
3. If the Apple parser check passes, prepare visual SVG render previews for the five target symbol families and inspect baseline alignment/appearance.
4. Only after those checks, request explicit approval before assembling a new IPA. No IPA build, signing, or release is authorized by this research run.
5. Device validation on the iPhone 12 mini/iOS 16.2 is still required to confirm that the icons actually render in the affected ChatGPT screens.
6. Keep keyboard presentation and long-chat latency as a separate device-trace investigation; the UIKit selector inventory does not establish a keyboard-pipeline fix.

## Status

- v1.1 asset identity/hash: verified.
- 40 Assets.car extraction: complete.
- 5,171 SVG rendition extraction and classification: complete.
- 4,860 exact-pattern SVG offline transforms: complete as a scratch output.
- Encore dylib initializer resolution/disassembly: complete for 56/56 entries.
- iOS 15 strong-framework dependency blocker: identified.
- CoreUI 1011 unchanged scar round-trip: passed for both app and ChatGPT.framework catalogs.
- Single-rendition isolated SVG edit: passed; exactly one file changed.
- App-level target-symbol modification: passed; all 45 expected SVG renditions changed and no other SVG changed.
- ChatGPT.framework target-symbol modification: passed; all 45 expected SVG renditions changed and no other SVG changed.
- Original app/framework catalogs accepted by Apple assetutil: passed.
- Patched app/framework catalogs accepted by Apple assetutil: passed; 45 and 4,743 Vector Glyph records preserved.
- Patched MessagesExtension/ChatGPTConversation Apple assetutil validation: queued in the combined all-4,860 run.
- New IPA build/sign/release: not performed.
