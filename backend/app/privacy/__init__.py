"""Privacy Firewall (arch §5). Import from here, not from the submodules."""

from .types import PIILeakError, RedactedText, RedactionResult, assert_clean, contains_pii, redact

__all__ = [
    "PIILeakError",
    "RedactedText",
    "RedactionResult",
    "assert_clean",
    "contains_pii",
    "redact",
]
