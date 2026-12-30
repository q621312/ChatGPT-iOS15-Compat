# Addendum — Exact SVG-fixed IPA inspection

**Artifact inspected:** GitHub Actions artifact `18247564703`, downloaded from run `52766990276`  
**Nested IPA:** `ChatGPT-1.2026.342-encore-v1.1-svgfix.ipa`  
**SHA-256:** recorded in the artifact's `SHA256SUMS.txt`

## Verified bundle structure

The exact artifact is not an asset-only original. It contains the Encore export compatibility directory:

- `Payload/ChatGPT.app/Frameworks/e/EncoreApps16.dylib`
- `Payload/ChatGPT.app/Frameworks/e/EncoreUIKit16.dylib`
- `libswiftObservation.dylib`
- `libswift_signal.dylib`
- `libswift_errno.dylib`
- `libswiftSynchronization.dylib`
- `libswift_stdio.dylib`

The main executable and `ChatGPT.framework/ChatGPT` both contain load references to `@loader_path/.../EncoreApps16.dylib`. The bundle metadata reports `MinimumOSVersion=16.2`; the main executable and core framework still report Mach-O minimum iOS 18.0, as expected for a rewritten Encore bundle.

This confirms that the installed candidate is an Encore-exported app with the compatibility libraries bundled, not merely a plist-edited IPA. It also confirms that the SVG workflow preserved the Encore framework directory.

## Consequences for P0

The compatibility library is already loaded by both the app executable and core framework. A custom Done module could potentially be bundled beside the Encore libraries and loaded by an additional Mach-O load command, rather than depending on an external jailbreak tweak.

That is a new implementation route, not a completed patch. Before modifying the IPA, inspect exact `LC_RPATH` values, available Mach-O load-command padding, the current code-signing layout, and the responder implementation. The exported IPA documentation still warns that the no-jailbreak export lacks ElleKit-based hooks; therefore the shim must not assume Encore's tweak hooks exist. Any in-process Objective-C runtime adaptation must be separately prototyped and validated.

## Consequences for P1

The main executable and core framework both load EncoreApps16. The history crash therefore occurs after the Encore compatibility library is present and loaded. The crash must not be treated as a simple missing-`EncoreApps16` loader dependency. It may still involve an unimplemented compatibility path, an app-side collection update invariant, or an iOS 16 UIKit/SwiftUI behavior difference. A full exception reason and exact crashing binary/offset remain necessary.

## Validation status

- Outer artifact ZIP and nested IPA were readable.
- The nested IPA contains 2,409 entries.
- Bundle ID: `com.openai.chat`.
- Version/build: `1.2026.342 / 48893747825`.
- `MinimumOSVersion`: `16.2`.
- Encore compatibility dylibs are present and load-referenced by the main executable and core framework.
- No new IPA was built and no runtime fix is claimed.
