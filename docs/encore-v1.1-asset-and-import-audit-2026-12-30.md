# Encore-Lite v1.1 asset and import audit — 2026-12-30

## Source and evidence

The source is the existing v1.1 Release asset `ChatGPT.ipa`, pinned by SHA-256:

`cc09b625c47e0757d34181809b1ead015d14c678b2f1569c499f75c04e7d5c43`

Evidence:
- Assets.car extraction and SVG preprocessing: Actions artifact `18242110771`, workflow run `52752017013`.
- Startup/loader and legacy import-strength audit: [run 52758121368](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52758121368), artifact `18243919510`.
- EncoreApps16/EncoreUIKit16 initializer disassembly: [run 52758598799](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52758598799), artifact `18244766258`.
- CoreUI 1011 scar round-trip smoke test: [run 52759489957](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52759489957). The pinned scar build and source-IPA verification have passed; catalog round-trip is still running.

No catalog or IPA has been rewritten, signed, installed, or published.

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
- No baked SVG has yet been inserted back into a catalog or IPA.

## 2. ChatGPT-specific symbol targets

The catalog metadata audit found five target symbol families in the app-level catalog and the same five in the ChatGPT framework's Assets_Assets catalog:

- `OpenAI/Symbols/codex`
- `OpenAI/Symbols/dot-blossie`
- `OpenAI/Symbols/microphone`
- `OpenAI/Symbols/square-and-pencil`
- `OpenAI/Symbols/voice`

Each symbol has 15 rendition records: six internal-reference/raster-layout records and nine vector-layout records (layout ID 1017, pixel format ` GVS`). This yields 45 vector renditions in the app-level catalog and another 45 in the ChatGPT framework catalog.

These are concrete candidates for a no-hook asset fallback. They are not yet confirmed as the exact assets visible in every screenshot or broken UI state.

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

1. Complete the pinned scar no-edit round-trip on the app-level CoreUI 1011 catalog and the ChatGPT framework CoreUI 1011 catalog.
2. Require carfile-go to parse both rebuilt catalogs and require exact metadata/rendition census equality.
3. Require decoded SVG payloads to compare byte-for-byte after the no-edit round-trip.
4. Only if those gates pass, modify one disposable target SVG rendition and recompile one disposable catalog.
5. Verify that only the intended rendition changes, all sibling variants and unrelated renditions remain unchanged, and both scar and carfile-go can parse the result.
6. Do not repack or sign a new IPA until the CoreUI 1011 round-trip and single-rendition edit gates pass.
7. Keep keyboard presentation and long-chat latency as a separate device-trace investigation; the UIKit selector inventory does not establish a keyboard-pipeline fix.

## Status

- v1.1 asset identity/hash: verified.
- 40 Assets.car extraction: complete.
- 5,171 SVG rendition extraction and classification: complete.
- 4,860 exact-pattern SVG offline transforms: complete as a scratch output.
- Encore dylib initializer resolution/disassembly: complete for 56/56 entries.
- iOS 15 strong-framework dependency blocker: identified.
- CoreUI 1011 unchanged scar round-trip: in progress.
- Assets.car modification/repack: not yet authorized by the validation gates.
- New IPA build/sign/release: not performed.
