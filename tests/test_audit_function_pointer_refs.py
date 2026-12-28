from scripts.audit_function_pointer_refs import find_raw_references, parse_macho_file_ranges, map_file_offset, classify_raw_candidate


def test_finds_aligned_64_and_32_bit_raw_references():
    target = 0x12345678
    blob = bytearray(b"\0" * 48)
    blob[8:16] = target.to_bytes(8, "little")
    blob[24:28] = target.to_bytes(4, "little")
    blob[28:32] = b"\xaa" * 4  # Prevent a second, zero-extended 64-bit match.
    result = find_raw_references(bytes(blob), [target, target])
    assert result["target_count"] == 1
    assert result["scan_semantics"] == "aligned_raw_little_endian_absolute_values"
    assert "does_not_decode_chained_fixups" in result["limitations"]
    assert "a_hit_is_only_a_raw_byte_candidate_not_a_proven_reference" in result["limitations"]
    assert {(r["pointer_width"], r["file_offset"]) for r in result["references"]} == {
        (8, "0x8"), (4, "0x18")
    }


def test_ignores_unaligned_raw_matches():
    target = 0x10203040
    blob = b"x" + target.to_bytes(4, "little") + b"\0" * 8
    result = find_raw_references(blob, [target])
    assert result["raw_reference_count"] == 0


def test_skips_64_bit_values_that_do_not_fit_32_bits():
    target = 0x100000000
    blob = target.to_bytes(8, "little")
    result = find_raw_references(blob, [target])
    assert [(r["pointer_width"], r["file_offset"]) for r in result["references"]] == [(8, "0x0")]



def test_maps_raw_reference_offset_to_macho_segment_and_section():
    import struct

    header = bytearray(32)
    header[:4] = b"\xcf\xfa\xed\xfe"
    struct.pack_into("<I", header, 16, 1)
    segment = bytearray(72 + 80)
    struct.pack_into("<II", segment, 0, 0x19, len(segment))
    segment[8:24] = b"__DATA_CONST\0".ljust(16, b"\0")
    struct.pack_into("<QQQQ", segment, 24, 0x100000000, 0x1000, 0x200, 0x1000)
    struct.pack_into("<I", segment, 64, 1)
    section = 72
    segment[section:section + 16] = b"__const\0".ljust(16, b"\0")
    segment[section + 16:section + 32] = b"__DATA_CONST\0".ljust(16, b"\0")
    struct.pack_into("<QQ", segment, section + 32, 0x100000400, 0x100)
    struct.pack_into("<I", segment, section + 48, 0x600)
    blob = bytes(header + segment)
    parsed = parse_macho_file_ranges(blob)
    assert parsed["supported"] is True
    mappings = map_file_offset(0x620, parsed["ranges"])
    assert {m["kind"] for m in mappings} == {"segment", "section"}
    section_mapping = next(m for m in mappings if m["kind"] == "section")
    assert section_mapping["name"] == "__DATA_CONST,__const"
    assert section_mapping["vm_address"] == "0x100000420"


def test_non_macho_input_reports_mapping_unsupported():
    parsed = parse_macho_file_ranges(b"not a macho")
    assert parsed["supported"] is False
    assert parsed["reason"] == "not_thin_little_endian_macho64"


def test_classifies_unwind_info_as_metadata_not_pointer_evidence():
    mappings = [{"kind": "section", "name": "__TEXT,__unwind_info"}]
    assert classify_raw_candidate(mappings) == "unwind_metadata_candidate_not_function_pointer_evidence"


def test_classifies_text_raw_match_as_needing_instruction_validation():
    mappings = [{"kind": "section", "name": "__TEXT,__text"}]
    assert classify_raw_candidate(mappings) == "executable_section_raw_match_requires_instruction_validation"


def test_classifies_data_section_as_unproven_pointer():
    mappings = [{"kind": "section", "name": "__DATA_CONST,__const"}]
    assert classify_raw_candidate(mappings) == "non_executable_section_raw_match_unproven_pointer"
