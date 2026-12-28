"""RFC 8785 (JSON Canonicalization Scheme) canonical JSON + SHA-256 action digest.

G3 - ActionAuthorization binding.

Strict by design: unsupported types, non-finite numbers, duplicate keys,
lone surrogates and invalid JSON are rejected (CanonicalizationError) instead
of being silently coerced.

Canonicalization follows RFC 8785:
- object keys sorted by UTF-16 code units (RFC 8785 §3.2.3)
- strings serialized per ECMAScript JSON.stringify (no escaping of non-ASCII,
  control chars as \\u00xx, only ", \\ and the standard short escapes)
- numbers serialized per ECMAScript Number-to-string (shortest round-trip,
  exponent form outside [1e-6, 1e21), -0 -> "0")
- no whitespace

Digest = SHA-256 over the UTF-8 bytes of the canonical JSON.
"""

from __future__ import annotations

import hashlib
import json
import math
from decimal import Decimal
from typing import Any

SCHEMA_VERSION = "1.0"


class CanonicalizationError(ValueError):
    """Raised when a value cannot be canonicalized under RFC 8785."""


_ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\f": "\\f",
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
}


def _encode_string(value: str) -> str:
    out = ['"']
    for ch in value:
        code = ord(ch)
        if ch in _ESCAPES:
            out.append(_ESCAPES[ch])
        elif code < 0x20:
            out.append("\\u%04x" % code)
        elif 0xD800 <= code <= 0xDFFF:
            raise CanonicalizationError("lone surrogate in string is not representable")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _format_number(value) -> str:
    if isinstance(value, bool):  # bool is a subclass of int: handled by caller
        raise CanonicalizationError("bool is not a number")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CanonicalizationError("non-finite number (NaN/Infinity) is not allowed")
        if value == 0.0:
            return "0"  # RFC 8785: -0 and +0 both serialize to "0"
        abs_value = abs(value)
        if abs_value >= 1e21 or abs_value < 1e-6:
            text = repr(value)
            if "e" not in text and "E" not in text:
                text = format(value, ".17e")
            mantissa, exponent = text.lower().split("e")
            if mantissa.endswith(".0"):
                mantissa = mantissa[:-2]
            exp_int = int(exponent)
            sign = "+" if exp_int >= 0 else "-"
            return f"{mantissa}e{sign}{abs(exp_int)}"
        text = repr(value)
        if "e" in text or "E" in text:
            # Python repr switches to exponent earlier than ECMAScript (e.g. 1e16)
            text = format(Decimal(text), "f")
        if text.endswith(".0"):
            text = text[:-2]
        return text
    raise CanonicalizationError(f"unsupported type for canonical JSON: {type(value).__name__}")


def _utf16_key(key: str) -> bytes:
    try:
        return key.encode("utf-16-be")
    except UnicodeEncodeError as exc:
        raise CanonicalizationError("string key is not valid UTF-16") from exc


def canonicalize(value: Any) -> str:
    """Return the RFC 8785 canonical JSON string for ``value``.

    Raises CanonicalizationError for unsupported types / ambiguous inputs.
    """
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return _encode_string(value)
    if isinstance(value, (int, float)):
        return _format_number(value)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(canonicalize(item) for item in value) + "]"
    if isinstance(value, dict):
        for key in value:
            if not isinstance(key, str):
                raise CanonicalizationError(
                    f"object keys must be strings (got {type(key).__name__})"
                )
        keys = sorted(value.keys(), key=_utf16_key)
        return "{" + ",".join(
            _encode_string(k) + ":" + canonicalize(value[k]) for k in keys
        ) + "}"
    raise CanonicalizationError(f"unsupported type for canonical JSON: {type(value).__name__}")


def _reject_constant(token: str):
    raise CanonicalizationError(f"invalid JSON constant: {token}")


def _pairs_no_duplicates(pairs):
    result = {}
    for key, val in pairs:
        if key in result:
            raise CanonicalizationError(f"duplicate object key: {key!r}")
        result[key] = val
    return result


def loads_strict(text: str) -> Any:
    """Parse JSON rejecting duplicate keys, NaN/Infinity and invalid input."""
    if not isinstance(text, str):
        raise CanonicalizationError("JSON input must be a string")
    try:
        return json.loads(
            text,
            object_pairs_hook=_pairs_no_duplicates,
            parse_constant=_reject_constant,
        )
    except CanonicalizationError:
        raise
    except (ValueError, TypeError) as exc:
        raise CanonicalizationError(f"invalid JSON: {exc}") from exc


def canonical_digest(value: Any) -> str:
    """SHA-256 hex digest of the RFC 8785 canonical JSON representation."""
    canonical = canonicalize(value)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def digest_text(text: str) -> str:
    """SHA-256 hex digest of an already-canonical text (used internally)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
