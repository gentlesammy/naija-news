"""Text input policy and identities; PostgreSQL alone owns accent folding/parsing."""

import hashlib
import unicodedata

from app.errors import AppError, InvalidSearchQuery

NORMALIZATION_VERSION = "search_fold_v1"
MAX_FOLDED_BYTES = 4096


def normalize_query(value: object, *, error: type[AppError] = InvalidSearchQuery) -> str:
    if not isinstance(value, str):
        raise error("Query must be text containing 2 to 200 characters.")
    text = unicodedata.normalize("NFC", value)
    # Validate before stripping so forbidden leading/trailing controls cannot disappear.
    if any(unicodedata.category(char) in {"Cc", "Cs"} and char not in "\t\r\n" for char in text):
        raise error("Query contains invalid control or Unicode characters.")
    text = text.strip()
    if not 2 <= len(text) <= 200:
        raise error("Query must contain 2 to 200 characters.")
    return "".join(" " if char.isspace() else char for char in text)


def query_identity(folded_query: str, *, error: type[AppError] = InvalidSearchQuery) -> str:
    """Hash SQL-folded text, preserving syntax; callers bind endpoint/filters separately.

    Search passes public.search_fold_v1(q); publisher query mode passes its exact
    lowercase/C-collation SQL expression. Do not substitute a Python accent map.
    Service callers must reject unbounded/empty tsqueries before admitting caches.
    """
    try:
        encoded = folded_query.encode("utf-8")
    except UnicodeEncodeError:
        raise error("Query contains invalid Unicode characters.") from None
    if len(encoded) > MAX_FOLDED_BYTES:
        raise error("Folded query exceeds its byte limit.")
    if not folded_query.strip():
        raise error("Query contains no searchable text after folding.")
    return hashlib.sha256(NORMALIZATION_VERSION.encode("ascii") + b"\0" + encoded).hexdigest()
