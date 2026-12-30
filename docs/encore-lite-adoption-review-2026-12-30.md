# Encore-Lite capability review and adoption plan

Date: 2026-12-30

## Executive finding

Encore-Lite is not merely a symbol scanner. Its documented iOS 16 pipeline performs an end-to-end, on-device transformation: decrypts an installed App Store app, probes the target OS for actual missing exports, rewrites each Mach-O's import ordinals and load commands, signs nested bundles, verifies the result, and can deploy with a backup/rollback path. Its runtime libraries then provide selected Swift/runtime and framework behavior.

Our ChatGPT compatibility branch has implemented important prerequisites (read-only Mach-O/fixup parsing, exact provider+symbol inventory, ABI-family classification, and fail-closed policy validation), but it has **not** yet implemented the equivalent binary rewrite/deploy pipeline or a compiled compatibility dylib. It would be inaccurate to say that we already have Encore-Lite's full capability.

## Verified Encore-Lite design points worth adopting

Reviewed the repository README, `docs/REWRITE-IOS16.md`, and `docs/RUNTIME.md` on 2026-12-30. The repository currently identifies itself as version 0.6.5 in its latest commit.

1. **Rewrite imports before dyld resolution.** A tweak loaded after dyld cannot repair a required two-level import in time. The target Mach-O must load the compatibility dylib and the relevant import ordinal must point to that dylib before process launch.
2. **Probe the real host OS.** Encore probes exports available on the device, rather than treating framework names or a static SDK list as sufficient evidence.
3. **Redirect only real exports.** It checks the compatibility dylib's actual exported symbols and accounts for re-exported Swift overlays.
4. **Keep missing-symbol handling distinct from implementation.** Weak-linking can allow dyld to continue, but a later call through NULL can still crash. Encore's runtime notes explicitly distinguish narrow call-only stand-ins from feature-framework APIs.
5. **Treat Swift ABI families differently.** Async entry points, metadata, protocol requirement descriptors, witness tables, enum values, and ordinary functions cannot share one generic stub strategy.
6. **Rewrite the whole bundle coherently.** The main executable, frameworks, dylibs and extensions need consistent load commands and symbol treatment; nested bundles are signed bottom-up and verified.
7. **Make deployment reversible.** Preserve the original app bundle and verify deployed file hashes.

## What our branch already has

- Original IPA SHA-256 verified; 19 ARM64 Mach-O images parsed with no unsupported images or parser errors.
- Classic bind, weak-bind, lazy-bind and chained-fixup slot inventories, including file offsets, VM addresses, ordinals, weak flags, addends and ARM64e authentication metadata.
- The Run #22 dyld cursor-wrap correction recovered 2,734 previously skipped classic-bind operations; the audit now reports 5,238 classic bind slots and zero classic-bind stream errors.
- Run #102 policy-linked inventory: 553 unique symbols / 1,084 slots across AppIntents, ActivityKit, FinanceKit, MarketplaceKit and libswiftObservation; 160 weak-import slots.
- Policy remains fail-closed: zero redirects authorized and zero stubs authorized.

## Critical gaps before we can claim Encore-style compatibility

| Capability | Current branch | Required next work |
|---|---|---|
| Host-OS export probe | Not implemented | Add an on-device diagnostic that records provider exports and OS build for the actual target device. |
| Compatibility dylib | No built ChatGPT-specific dylib | Implement only reviewed exports, then verify the final exported symbol table and ABI. |
| Import rewrite | Read-only decoder and inventory only | Implement a separate transactional rewriter for load commands and exact bind ordinals; preserve weak flags, addends, pointer format and PAC fields. |
| Bundle signing | Not implemented for a rewritten IPA | Re-sign nested frameworks/extensions bottom-up, refresh CodeResources and verify the full bundle. |
| Rollback/deployment | Not implemented | Keep immutable original backup, hash every changed file and provide explicit restore. |
| Runtime semantics | Not implemented for the target app's missing frameworks | Prove each feature gate and user-visible fallback; implement real runtime behavior where required. |
| Device validation | Not performed | Install and test separately on iOS 15.8.8 and iOS 16.2 hardware. |

## Target-specific prioritization

### AppIntents — first priority

The current policy inventory contains 379 AppIntents symbols. This is the largest missing-provider surface on iOS 15. Do not redirect all 379 to a fake framework. First group the symbols by owning image, ABI family and exact caller/call-site; identify registration and extension entry points; then determine whether the AppIntents surface is optional and feature-gated on the normal chat path. Only a proven isolated feature surface may receive a deliberately unavailable implementation.

On iOS 16.2, keep the native framework where present and audit each imported symbol's individual availability. Framework presence alone is insufficient.


### AppIntents image-level split (Run #102, measured from the real IPA)

The 379 unique AppIntents symbols occupy **589 fixup slots**. They are not concentrated in one optional extension:

| Mach-O image | Unique symbols | Slots | Strong slots | Weak slots |
|---|---:|---:|---:|---:|
| `Payload/ChatGPT.app/ChatGPT` | 357 | 360 | 315 | 45 |
| `Payload/ChatGPT.app/PlugIns/Widgets.appex/Widgets` | 221 | 222 | 196 | 26 |
| `Payload/ChatGPT.app/Frameworks/ChatGPT.framework/ChatGPT` | 7 | 7 | 7 | 0 |
| **Total** | **379** | **589** | **518** | **71** |

This changes the isolation strategy: disabling or replacing only the Widgets extension cannot resolve the main executable's AppIntents dependency. The main executable itself carries 360 slots across 357 symbols. The next analysis must therefore map the main executable's AppIntents references to concrete functions, startup/registration paths and feature checks before any compatibility dylib or import rewrite is considered. These counts are fixup-slot ownership, not proof that each symbol is called at runtime.

### ActivityKit — second priority

There are 68 symbols. Determine whether Live Activity and widget entry points are isolated and gated. On iOS 15, do not claim Live Activities work. On iOS 16.2, preserve native ActivityKit and check symbol-level availability.

### FinanceKit and MarketplaceKit — blocked pending semantics

FinanceKit has 89 symbols and includes async authorization methods and enum cases. MarketplaceKit has 8 symbols. Their data, authorization, receipt and distribution semantics must not be fabricated with zero-return stubs. Keep these paths blocked until exact callers, ABI and fallback behavior are demonstrated.

### Observation — runtime implementation required

There are 9 symbols from libswiftObservation, while the app's use of observable state may involve much more than those import slots. A compatibility layer must preserve registrar tracking, invalidation and view refresh behavior. Empty symbols are not a valid backport.

## Acceleration plan

1. Extend the existing inventory into a **per-symbol review matrix**: provider, mangled and demangled name, ABI family, image, every fixup slot, weak/strong status, candidate caller functions, init/registration evidence, OS availability evidence, and an explicit review disposition.
2. Build caller evidence for AppIntents first. Keep direct xref correlation explicitly separate from proven runtime reachability; require disassembly/CFG evidence before marking a feature gate as dominant.
3. Add a host-OS export probe and compare its output with the static inventory. Do not infer availability from framework presence.
4. Implement the Mach-O rewriter only after the matrix contains individually approved symbols. Add byte-for-byte preservation tests for untouched imports and ARM64e metadata.
5. Build a minimal dylib only for approved symbols; compare `nm` exports against the approved list and fail CI on extra exports.
6. Add signing, bundle verification and rollback as separate gates. No modified IPA should be emitted if any gate fails.

## Safety and scope

- This project is GPL-3.0-independent research. Encore-Lite is GPL-3.0; this review adopts documented engineering concepts and does not copy its source files.
- Do not weaken all imports from a provider as a shortcut.
- Do not use generic zero-return stubs for Swift metadata, witnesses, enum values or async functions.
- Do not change MinimumOSVersion as a substitute for compatibility.
- Do not start a full IPA build, sign or deploy automatically. The current user workflow requires explicit authorization before those operations.
- Static analysis and CI success are not device compatibility. iOS 15 and iOS 16.2 real-device validation remain **not performed**.
