"""
The File extension's fields an export gives each file it writes and links:
its size in bytes as `file:size` and its SHA-256 as a multihash in hex as
`file:checksum`, `1220` and the digest (`0x12` names SHA-256 and `0x20` its
32 bytes). The copies of a layer's data, the thumbnails, the style files and
the README.md and AGENTS.md beside each document all take them from here, as
does the upload's record of what it sent.

This module has no QGIS module, so its tests run anywhere.
"""

from __future__ import annotations

import hashlib
from typing import Any

from .quac_server.model.stac_size_and_count import FILE_EXTENSION, FILE_SIZE_FIELD

# The File extension's checksum of a file, as a multihash in hex.
FILE_CHECKSUM_FIELD = 'file:checksum'

# The multihash prefix of a SHA-256 digest: the function's code, 0x12, and the digest's length in bytes, 0x20.
_SHA2_256_PREFIX = '1220'


def checksum(data: bytes) -> str:
    """The SHA-256 of `data` as a multihash in hex, as `file:checksum` holds it."""
    return _SHA2_256_PREFIX + hashlib.sha256(data).hexdigest()


def file_checksum(file_path: str) -> str:
    """The SHA-256 of the file at `file_path` as a multihash in hex, as `file:checksum` holds it, read a block at a time."""
    digest = hashlib.sha256()
    with open(file_path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return _SHA2_256_PREFIX + digest.hexdigest()


def file_fields(data: bytes) -> dict[str, Any]:
    """The `file:size` and `file:checksum` of a file holding `data`, for its asset or link."""
    return {FILE_SIZE_FIELD: len(data), FILE_CHECKSUM_FIELD: checksum(data)}


def declare_file_extension(document: dict[str, Any]) -> None:
    """Lists the File extension in the document's `stac_extensions`, where it is not listed already."""
    extensions = document.setdefault('stac_extensions', [])
    if FILE_EXTENSION not in extensions:
        extensions.append(FILE_EXTENSION)
