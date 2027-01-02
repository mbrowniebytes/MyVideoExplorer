from __future__ import annotations

import re

# Shared validation pattern for tags, filters, and media folder labels.
# Allows ASCII letters/digits, spaces, and selected ASCII punctuation; excludes
# slashes, backslashes, quotes, and control characters for JSON safety.
VALID_NAME_PATTERN = re.compile(r"^[A-Za-z0-9 _|!@#$%^&{}\[\](),.:+~*=\-]+$")


def validate_name(name: str) -> tuple[bool, str]:
    """Validate a shared tag, filter, or media-folder name."""
    cleaned = name.strip()
    if not cleaned:
        return False, "Name cannot be empty."
    if not VALID_NAME_PATTERN.fullmatch(cleaned):
        return (
            False,
            (
                "Name may only contain ASCII letters, numbers, spaces,\nand the symbols: "
                "- _ | ! @ # $ % ^ & { } [ ] ( ) , . : + ~ * ="
            ),
        )
    return True, ""
