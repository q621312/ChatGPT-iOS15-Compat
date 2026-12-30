# Encore-Lite 0.6.5 adoption and rewrite-manifest work — 2026-12-30

## Fresh upstream findings

The currently connected browser tab shows `px86-dev/Encore-Lite` at commit
`a2d14927b7fc2533a0df6acf0b16a5bcf4e7e9c0` (0.6.5). Its current README
describes iOS 15, 16 and selected iOS 17 support, and its iOS 15 guide reports
a ChatGPT launch test on iPhone 6s / iOS 15.8.8.

Important qualification: the README's general description mentions exporting
adapted apps as standalone IPAs, but the detailed `docs/IOS15.md` explicitly
lists IPA export as **not available on iOS 15**. Do not promise an iOS 15
standalone IPA on the strength of the general README. Its iOS 15 deployment
path is a jailbroken device with ElleKit, AppSync Unified, ldid and launchctl.
The iOS 16 rewrite guide documents the export/deploy pipeline in more detail.

## Mechanisms worth adapting

1. **Probe actual host providers.** Encore's diagnostics examine each imported
   symbol against the target OS's actual provider and Swift overlays, rather
   than assuming that a framework's presence means every symbol exists.
2. **Redirect at the Mach-O import record.** Its rewriter adds a compatibility
   `LC_LOAD_DYLIB` and changes the library ordinal for selected chained-fixup
   imports. A global late-loaded tweak alone cannot repair a two-level import
   that dyld has already failed to resolve.
3. **Use the compatibility library's real exports.** Never plan a redirect
   merely because a symbol appears in a source file or an API catalogue.
4. **Keep API classes separate.** Ordinary functions, Swift async entry points,
   enum cases, metadata, protocol descriptors and witness tables need different
   ABI treatment.
5. **Back up, sign, verify and roll back.** A deployment pipeline must preserve
   original entitlements, sign nested bundles in the right order, verify file
   hashes and retain an untouched backup.
6. **iOS 15 is a distinct target.** Encore supplies additional Swift/Foundation
   backports and host-overlay routing for iOS 15. Its inert AppIntents/ActivityKit
   surface is a feature limitation, not a working App Intents implementation.

Encore-Lite is GPL-3.0. This repository implements the relevant workflow
independently and does not copy its source files.

## Work added to this repository

`scripts/build_macho_rewrite_manifest.py` now joins the existing exact
provider/symbol fixup inventory, target-specific policy, and a future
ABI-verified export manifest. For an explicitly approved symbol it emits,
per Mach-O image:

- the required `LC_LOAD_DYLIB` install name;
- the exact chained-import table index;
- the existing provider ordinal and the intended appended compatibility
  library ordinal;
- every affected slot's file offset, VM address, pointer format, addend,
  weak-import flag and PAC metadata.

It refuses to plan a symbol if the provider/name does not match exactly, the
policy has not approved that target, ABI review or implementation evidence is
missing, the compatibility library does not export the exact name, the export
is not ABI-verified, the slot is not an exclusively chained bind, or the
import index/ordinal/slot offsets are incomplete.

This is still a **dry-run manifest**, not a binary rewriter. It does not alter
Mach-O bytes, weak-link unresolved symbols, create stubs, sign an IPA, or deploy
anything. The next layer must implement and test load-command insertion,
chained-import ordinal encoding, code-signature regeneration, bundle signing,
backup, hash verification and rollback. Classic bind streams remain a separate
path and are deliberately blocked by this first manifest generator.

## ChatGPT-specific guardrails

- Do not turn the 379 AppIntents imports into empty symbols merely because
  Encore can generate inert feature modules for some apps. First verify the
  exact SDK interface, all imported Swift declarations, metadata/witness
  requirements and that the app safely gates the unavailable feature.
- Do not use Encore's MarketplaceKit receipt-state shim as a shortcut.
- FinanceKit async authorization and enum layout need exact ABI validation.
- Observation needs real registrar/invalidation behavior; an empty module is
  not an adequate backport.
- The original IPA's FairPlay state must be established before offline rewrite.
  Encore's documented pipeline decrypts App Store installs on a jailbroken
  device before rewriting. Never patch encrypted text or invalidate its
  FairPlay signature.

## Status

The existing Run #135 original-IPA audit completed successfully. The new
slot-exact manifest planner and its regression tests have been added to CI;
their latest workflow result is tracked separately. No IPA was built, signed,
patched, deployed or released as part of this work.
