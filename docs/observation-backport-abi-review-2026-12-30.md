# Observation runtime backport investigation (2026-12-30)

## Scope

The original ChatGPT 1.2026.342 arm64 audit reports nine imported symbols from
`libswiftObservation`, totaling 271 fixup slots on each target (iOS 15 and
iOS 16.2). These imports are not interchangeable: the surface includes a
protocol descriptor, nominal type descriptor, metadata accessor, initializer,
generic registrar operations, and a global tracking function.

## Exact imported symbol inventory

| Mangled symbol | Slots | Demangled role |
|---|---:|---|
| `_$s11Observation04withA8Tracking_8onChangexxyXE_yyYbcyXKtlF` | 1 | `withObservationTracking` generic function |
| `_$s11Observation0A9RegistrarV12withMutation2of7keyPath_q0_x_s03KeyG0Cyxq_Gq0_yKXEtKAA10ObservableRzr1_lF` | 10 | `ObservationRegistrar.withMutation` |
| `_$s11Observation0A9RegistrarV6access_7keyPathyx_s03KeyE0Cyxq_GtAA10ObservableRzr0_lF` | 10 | `ObservationRegistrar.access` |
| `_$s11Observation0A9RegistrarV6didSet_7keyPathyx_s03KeyF0Cyxq_GtAA10ObservableRzr0_lF` | 5 | `ObservationRegistrar.didSet` |
| `_$s11Observation0A9RegistrarV7willSet_7keyPathyx_s03KeyF0Cyxq_GtAA10ObservableRzr0_lF` | 5 | `ObservationRegistrar.willSet` |
| `_$s11Observation0A9RegistrarVACycfC` | 10 | `ObservationRegistrar.init` |
| `_$s11Observation0A9RegistrarVMa` | 10 | Type metadata accessor |
| `_$s11Observation0A9RegistrarVMn` | 10 | Nominal type descriptor |
| `_$s11Observation10ObservableMp` | 210 | `Observable` protocol descriptor |

Total: 9 symbols / 271 fixup slots. Counts are imported fixup references, not
runtime calls or proof that all symbols execute.

## ABI and semantic requirements

A viable compatibility module must be built as a Swift module/library with
module identity and exported mangled names matching the audited import records.
It must provide more than symbol-shaped placeholders:

- `Observable` protocol descriptor and `ObservationRegistrar` type metadata
  must be compiler-compatible. Their layout, resilience and conformance
  metadata cannot be guessed from the demangled names.
- `access`, `willSet`, `didSet`, and `withMutation` must preserve key-path
  identity and mutation ordering. A no-op implementation can silently break
  observation-dependent UI state.
- `withObservationTracking` must register dependencies and invoke the change
  callback according to the expected once-only tracking semantics.
- Generic constraints, throwing conventions, exclusivity, concurrency and
  Swift runtime requirements need verification against the exact compiler
  toolchain and target deployment version.

## Work completed in this increment

The symbol classifier now distinguishes protocol descriptors, nominal type
descriptors, type metadata accessors, initializers, and Observation methods
instead of collapsing all of them into `unclassified_swift_symbol`. Regression
cases were added for each category. This improves review routing; it does not
change any compatibility policy or authorize a redirect.

## Explicitly not approved

- No global no-op Observation shim.
- No redirection of the 210-slot protocol descriptor or 20 metadata slots.
- No compatibility dylib or IPA byte rewrite.
- No claim of iOS 15 or iOS 16.2 runtime compatibility.

## Next validation gate

1. Compile a standalone Swift module named `Observation` for arm64 with the
   minimum deployment target set to iOS 15.
2. Inspect the produced Mach-O exports with `nm` and `swift-demangle`; compare
   exact mangled spellings with all nine imports.
3. Add Swift unit tests for dependency registration, key-path separation,
   will/did ordering, nested tracking, one-shot callbacks and thread safety.
4. Verify metadata/protocol ABI and run the probe on physical devices before
   changing any symbol policy.
