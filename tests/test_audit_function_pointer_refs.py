from scripts.audit_function_pointer_refs import find_raw_references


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
