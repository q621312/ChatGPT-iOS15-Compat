# Release IPA Startup Trace — Run #6

**Commit:** [Trace next-layer Valdi callback targets](https://github.com/q621312/ChatGPT-iOS15-Compat/commit/5f999284ca7aea3d4c0e3cfed522d44852bb5893)  
**Workflow:** [Run #6](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51924383167)  
**Result:** succeeded. The workflow re-downloaded the pinned Release IPA, verified its SHA-256, ran the expanded read-only trace, and removed the temporary IPA. No binary artifact was uploaded.

## 1. Valdi module-factory dispatcher

The shared dispatcher path continues through `0xd8df0` into `0xd99cc`. The latter contains conditional branches, two guarded indirect calls through `blr x8`, and calls into shared helpers (`0xd963c`, `0xd9810`, `0xd9774`). This confirms that the registration path is callback-driven and data-dependent; the callback target is not statically resolved by the bounded trace.

The upstream dispatch path at `0xd9864` loads a function pointer from a table indexed by a register (`ldr x8, [x23, x8, lsl #3]`) and invokes it via `blr x8`. This is a concrete indirect dispatch table, but the table contents and registration provenance remain unknown. The trace does not identify an unavailable Apple API in this path.

## 2. Converter helper expansion

The converter-side helpers `0x10d4a8` and `0x10d314` share a repeated sequence of bounds/condition checks and object-management calls. Their downstream helper `0x47c3c` reaches `0xa9ee20`, `0xa9e8b0`, and `0xa9eea4`; `0x49954` also reaches helper routines. These leaf addresses produced no branch/load instructions in the bounded summary, so their semantics cannot be assigned from this evidence.

The helper chain still does not establish a call to AppIntents, ActivityKit, Observation, FinanceKit, or MarketplaceKit. It also does not prove those frameworks are safe to remove.

## 3. Lottie and shared registration setup

The previously observed Lottie conditional path is unchanged: it checks the object field at offset `0xf0`, and when absent obtains an object via offset `0xc00` before calling shared setup helpers. The bounded helper summaries do not expose an OS-specific API.

## 4. Dependency status

The workflow again reports the compatibility-sensitive strong-linked frameworks:
- Main app/core dependency graph: AppIntents and ActivityKit are present in the main executable and core framework.
- Core framework: FinanceKit, MarketplaceKit, and `libswiftObservation.dylib` remain strong-linked.
- OpenAIXPlat: `libswiftObservation.dylib` remains strong-linked.

The trace's framework-presence summary is not a symbol-by-symbol availability audit and does not alter the loader-risk assessment in [DEPENDENCY_TRIAGE.md](../DEPENDENCY_TRIAGE.md).

## 5. Next investigation

The next useful static step is to inspect the indirect dispatch table and the registration data that populates it, rather than adding more nearby leaf addresses indiscriminately. In parallel, map the strong load commands to the exact dependency graph and distinguish main-process launch dependencies from extension-only dependencies. ODC's indirect callback initialization source also remains open.

## 6. Limits

This is bounded static disassembly of the privately held Release IPA. No exact callback implementation, unsupported API invocation, iOS 15/16 launch result, modified IPA, or compatibility success is claimed. The IPA and extracted Mach-O files were deleted from the ephemeral runner.
