"""A checksum-pinned, offline DB-IP Country Lite reader. Never contacts a service."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from io import BytesIO
from ipaddress import IPv6Address, ip_address
from pathlib import Path

from maxminddb import MODE_FD, open_database
from maxminddb.errors import InvalidDatabaseError

CountryLookup = Callable[[str], str | None]
MAX_DATASET_BYTES = 64 * 1024 * 1024


def country_code(value: object) -> str | None:
    if isinstance(value, str) and value != "ZZ" and re.fullmatch(r"[A-Z]{2}", value):
        return value
    return None


def resolve_country(address: str | None, lookup: CountryLookup | None) -> str | None:
    if address is None or lookup is None:
        return None
    try:
        ip = ip_address(address)
    except ValueError:
        return None
    if isinstance(ip, IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if not ip.is_global or ip.is_multicast or getattr(ip, "scope_id", None) is not None:
        return None
    return country_code(lookup(str(ip)))


def load_country_lookup(path: Path, digest: str) -> CountryLookup:
    # Verify an immutable copy. A deployment replacing the file cannot swap
    # the bytes between the digest check and the reader opening them.
    with path.open("rb") as dataset:
        data = dataset.read(MAX_DATASET_BYTES + 1)
    if not 1 <= len(data) <= MAX_DATASET_BYTES:
        raise ValueError("Country database size is outside its allowed bound")
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Country database checksum mismatch")
    reader = open_database(BytesIO(data), mode=MODE_FD)
    if reader.metadata().database_type != "DBIP-Country-Lite":
        reader.close()
        raise ValueError("Unexpected country database type")

    def lookup(address: str) -> str | None:
        try:
            record = reader.get(address)
        except (ValueError, InvalidDatabaseError):
            return None
        country = record.get("country") if isinstance(record, dict) else None
        return country_code(country.get("iso_code")) if isinstance(country, dict) else None

    return lookup
