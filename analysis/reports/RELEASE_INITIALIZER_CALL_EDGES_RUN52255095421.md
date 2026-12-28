# Initializer call-edge disassembly — Run 52255095421

Date: 2026-12-28  
Release input: ChatGPT 1.2026.342, pinned IPA SHA-256 `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`

## Completed result

The initializer target resolver found 33/33 entries in executable code and the ARM64 disassembler successfully resolved all 33 to containing functions.

| Image | Initializer functions | Direct BL calls | Indirect BLR/BR |
|---|---:|---:|---:|
| ChatGPT.framework | 7/7 | 14 | 1 |
| OpenAIXPlat.framework | 26/26 | 81 | 26 |
| **Total** | **33/33** | **95** | **27** |

This is the first complete instruction-level call inventory for the static initializer table. The earlier empty call counts were caused by a disassembly-address parser bug and are superseded by this successful run.

## Important interpretation

- The 95 direct calls are branch targets, not yet identified as specific APIs.
- The 27 indirect branches require data-flow/callback analysis before attribution.
- The counts do not establish runtime reachability on iOS 15/16 or prove a crash by themselves.
- A separate follow-up adds Mach-O `LC_SYMTAB`/section mapping for each direct-call target. Its synthetic tests now pass in static validation, and a full IPA run is in progress.

## Evidence

- [Successful initializer call-edge workflow](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52255095421)
- [Initializer target resolution report](RELEASE_INITIALIZER_TARGET_RESOLUTION_RUN52253009633.md)

## Next analysis

Resolve direct-call targets to their containing Mach-O sections and nearest symbols, then trace calls into relevant Objective-C/Swift registration helpers. Separately inspect the 27 indirect branches for callback dispatch and references to missing framework imports. Do not weaken strong dylib dependencies until the initializer and call paths have a defensible ABI-safe compatibility strategy.
