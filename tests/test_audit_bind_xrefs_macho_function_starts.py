import struct

from scripts.audit_bind_xrefs import parse_function_starts


def test_parse_lc_function_starts_from_synthetic_macho():
    text_vmaddr = 0x100000000
    segment = bytearray(72)
    struct.pack_into("<II", segment, 0, 0x19, 72)  # LC_SEGMENT_64
    segment[8:24] = b"__TEXT".ljust(16, b"\0")
    struct.pack_into("<Q", segment, 24, text_vmaddr)

    payload = bytes([0x80, 0x02, 0x80, 0x02, 0x00])  # 256, 256, terminator
    dataoff = 32 + 72 + 16
    function_cmd = struct.pack("<IIII", 0x26, 16, dataoff, len(payload))
    sizeofcmds = len(segment) + len(function_cmd)
    header = struct.pack(
        "<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 2, sizeofcmds, 0, 0
    )
    macho = header + bytes(segment) + function_cmd + payload

    assert parse_function_starts(macho) == [
        text_vmaddr + 0x100,
        text_vmaddr + 0x200,
    ]
