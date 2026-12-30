# Read-only iOS runtime export probe

This source is intended to be embedded in a tiny diagnostic iOS app. Call
`CompatRuntimeExportProbe.makeReport(symbols:)` with a curated list of exact
`dlsym` lookup names, then serialize the returned dictionary with
`JSONSerialization` and export the JSON for review.

Run the same probe separately on:
- iOS 15 (iPhone 6s / iPhone 7)
- iOS 16.2 (iPhone 12 mini)

Record the device model and exact OS build alongside the JSON report. Do not
compare results from a simulator with physical-device results.

## What it measures

For each supplied name, it checks whether `dlsym(RTLD_DEFAULT, name)` resolves
in the current process's already-loaded global symbol scope. If it resolves,
`dladdr` is used to report the owning image when available. The report also
records the OS version, architecture, and app bundle identifier.

## Important interpretation limits

A positive result does not prove the ChatGPT app calls that symbol; it is evidence that the current process can resolve that
symbol through `RTLD_DEFAULT`; it is not proof that the ChatGPT app actually
calls it or that its ABI is safe to redirect.

A negative result does not prove the OS lacks the symbol. The owning library
may not be loaded, the symbol may not be globally visible, or the name supplied
to `dlsym` may not match the runtime lookup spelling. In particular, do not
silently strip or add the leading underscore from a Mach-O symbol. Test exact
candidate spellings as separate entries and preserve them in the report.

This probe deliberately does not call `dlopen`, alter memory protections,
rewrite import pointers, or install fallback implementations. It is read-only
and cannot establish feature-gate dominance, Swift async ABI compatibility,
metadata/witness compatibility, or runtime reachability.

## Next evidence required

1. Embed this source in a diagnostic app and run it on the physical iOS 15 and
   iOS 16.2 devices.
2. Probe a small reviewed set of candidate exports first, including the exact
   AppIntents names and their carefully documented `dlsym` spellings.
3. Return the JSON reports with device model and OS build.
4. Correlate positive/negative results with the Mach-O import slots and
   callsite report before authorizing any redirect or stub.

No IPA is built, signed, patched, or released by this source-only change.
