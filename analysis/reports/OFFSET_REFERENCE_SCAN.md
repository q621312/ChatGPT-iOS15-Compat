# Offset Reference Scan — Investigation Note

This note records the next reproducible analysis pass against the pinned Release IPA.

The trace script now scans the disassembly internally for references to:
- OpenAIXPlat object offsets `0xe20` and `0xe38`, associated with indexed Valdi callback dispatch.
- ChatGPT.framework object offset `0x470`, used by the unresolved ODCConversionService indirect callback path.

Only matching instruction addresses and the matching instruction text are emitted; raw full-image disassembly and the IPA are not uploaded. The next trace run will determine whether these offsets are initialized, read, or written at additional sites. A reference alone does not establish field semantics or callback identity.
