"""Read the MS-NRBF header of a Data Center save; never deserializes objects."""
from __future__ import annotations
from hashlib import sha256
from pathlib import Path
import struct

class SaveHeaderError(ValueError):
    pass

def inspect_header(path: str | Path) -> dict:
    path = Path(path)
    data = path.read_bytes()
    if len(data) < 17 or len(data) > 250_000_000:
        raise SaveHeaderError("Unexpected NRBF file length")
    if data[0] != 0:
        raise SaveHeaderError("File does not start with the expected NRBF header record")
    root_id, header_id, major, minor = struct.unpack_from("<iiii", data, 1)
    if major != 1 or minor != 0:
        raise SaveHeaderError(f"Unexpected NRBF version {major}.{minor}")
    return {
        "bytes": len(data),
        "sha256": sha256(data).hexdigest(),
        "root_id": root_id,
        "header_id": header_id,
        "nrbf_major": major,
        "nrbf_minor": minor,
        "read_only": True,
    }
