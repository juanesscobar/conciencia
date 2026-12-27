"""G3 - RFC 8785 canonical JSON + SHA-256 digest (tests 11 & 12 of the G3 list).

These tests do not require PostgreSQL.
"""
from __future__ import annotations

import math

import pytest

from app.services import canonical_json as cj


# ---------------------------------------------------------------------------
# RFC 8785 test vector (numbers + string escaping)
# ---------------------------------------------------------------------------

def test_rfc8785_numbers_and_string_vector():
    value = {
        "numbers": [333333333.33333329, 1E30, 4.50, 2e-3, 0.000000000000000000000000001],
        "string": "\u20ac$\u000f\nA'B\"\\\\\"/",
    }
    expected = (
        '{"numbers":[333333333.3333333,1e+30,4.5,0.002,1e-27],'
        '"string":"\u20ac$\\u000f\\nA\'B\\"\\\\\\\\\\"/"}'
    )
    assert cj.canonicalize(value) == expected


def test_key_sorting_is_utf16_code_unit_order():
    # U+1F600 (UTF-16 surrogate pair 0xD83D 0xDE00) vs U+E000 (0xE000): by
    # UTF-16 code units the surrogate pair sorts BEFORE U+E000 (0xD83D < 0xE000),
    # the opposite of Unicode code-point order. RFC 8785 §3.2.3 requires UTF-16
    # code unit ordering.
    canonical = cj.canonicalize({"\U0001F600": 2, "\ue000": 1})
    assert canonical == '{"\U0001F600":2,"\ue000":1}'


def test_canonical_equivalence_independent_of_key_order():
    a = {"z": 1, "a": {"y": [1, 2, {"b": True, "a": None}]}}
    b = {"a": {"y": [1, 2, {"a": None, "b": True}]}, "z": 1}
    assert cj.canonicalize(a) == cj.canonicalize(b)
    assert cj.canonical_digest(a) == cj.canonical_digest(b)


def test_number_normalization():
    assert cj.canonicalize(4.0) == "4"
    assert cj.canonicalize(-0.0) == "0"
    assert cj.canonicalize(1e21) == "1e+21"
    assert cj.canonicalize(1e-7) == "1e-7"
    assert cj.canonicalize(0.000001) == "0.000001"
    assert cj.canonicalize(1e16) == "10000000000000000"


def test_digest_is_sha256_of_canonical_utf8():
    import hashlib

    value = {"b": [1, 2], "a": "\u00f1"}
    canonical = cj.canonicalize(value)
    assert cj.canonical_digest(value) == hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Invalid / ambiguous inputs are rejected (no silent coercion)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad", [
    float("nan"),
    float("inf"),
    float("-inf"),
])
def test_non_finite_numbers_rejected(bad):
    with pytest.raises(cj.CanonicalizationError):
        cj.canonicalize({"x": bad})


@pytest.mark.parametrize("bad", [b"bytes", {1, 2}, object(), 1 + 2j])
def test_unsupported_types_rejected(bad):
    with pytest.raises(cj.CanonicalizationError):
        cj.canonicalize({"x": bad})


def test_non_string_keys_rejected():
    with pytest.raises(cj.CanonicalizationError):
        cj.canonicalize({1: "a"})


def test_decimal_rejected_as_ambiguous_number():
    from decimal import Decimal

    with pytest.raises(cj.CanonicalizationError):
        cj.canonicalize({"x": Decimal("1.10")})


def test_lone_surrogate_rejected():
    with pytest.raises(cj.CanonicalizationError):
        cj.canonicalize({"x": "\ud800"})


def test_duplicate_keys_rejected_on_parse():
    with pytest.raises(cj.CanonicalizationError):
        cj.loads_strict('{"a":1,"a":2}')


@pytest.mark.parametrize("text", [
    '{"a": NaN}',
    '{"a": Infinity}',
    '{"a": 1,}',
    "{'a': 1}",
    '{"a": 01}',
    "not json",
])
def test_invalid_json_rejected(text):
    with pytest.raises(cj.CanonicalizationError):
        cj.loads_strict(text)


def test_strict_roundtrip_accepts_valid_json():
    parsed = cj.loads_strict('{"b":2,"a":[true,null,"x"]}')
    assert parsed == {"b": 2, "a": [True, None, "x"]}
    assert cj.canonicalize(parsed) == '{"a":[true,null,"x"],"b":2}'


def test_is_not_nan_roundtrip():
    # sanity: math.isfinite contract used by the module
    assert not math.isfinite(float("inf"))
