"""
Read f00X.dat index and extract raw file bytes from PCK archives.

f00X.dat format (after XOR decrypt + zlib decompress):
  repeated entries:
    uint16  name_char_count
    bytes   name_char_count * 2  (UTF-16LE)
    uint8   archive number (0-9)
    int32   file size in bytes
    uint32  CRC32 hash
    int64   byte offset into archive

XOR key: base64-decode of DefaultVFSKey from RegistrySettingsHelper.cs
"""
import base64
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

# From RegistrySettingsHelper.cs: DefaultVFSKey constant
_VFS_KEY_B64 = (
    "MCJBqFumakm/UzXlng7suF4VH8FP7Hfot06H5vU8s0PMUzasWne43TB0jEqam7wK"
    "pK27E0uM1IDOZR0IWmpvJfk/7xukchTtlyJKLriWS46Wk/Eosgs8+F2qqYITbsGp"
    "IFeyWxbPnl/UzC71yUwc7uM/KbMGcEM99ZCiQgKYUP1dTpKtrX+rYCy4Q3aPX+an"
    "GeC5tWJr1EdpNA5tpFLjZEplR/U/U16LG/0h97po+d9oqJYPiwGXWIwe77NBRCHa4"
    "PTgLc0L8FxZ1pnnARVnMuASL82i3lLO7O93Drw4ZI2022f/yGYMimDhLgBDqTecEa"
    "q5mO0hNdTD3mVUnRywqQ=="
)
_VFS_KEY: bytes = base64.b64decode(_VFS_KEY_B64)
assert len(_VFS_KEY) == 256, f"XOR key must be 256 bytes, got {len(_VFS_KEY)}"


@dataclass(frozen=True)
class PckEntry:
    name: str       # original case from index
    archive: int    # 0-9, which .pck file
    size: int       # byte count in archive
    crc32: int      # CRC32 of file content
    offset: int     # byte offset in archive file


def _xor_decrypt(data: bytes) -> bytes:
    key = _VFS_KEY
    key_len = len(key)
    return bytes(b ^ key[i % key_len] for i, b in enumerate(data))


def _parse_index(decompressed: bytes) -> dict[str, PckEntry]:
    """Parse decompressed f00X.dat into {lower_name: PckEntry}."""
    entries: dict[str, PckEntry] = {}
    pos = 0
    total = len(decompressed)

    while pos < total:
        # uint16 name length in characters (UTF-16 chars, not bytes)
        if pos + 2 > total:
            break
        name_char_count = struct.unpack_from("<H", decompressed, pos)[0]
        pos += 2

        # UTF-16LE encoded name
        byte_count = name_char_count * 2
        if pos + byte_count > total:
            raise ValueError(f"f00X.dat truncated reading name at pos {pos}")
        name = decompressed[pos : pos + byte_count].decode("utf-16-le")
        pos += byte_count

        # uint8 archive, int32 size, uint32 crc32, int64 offset
        if pos + 13 > total:
            raise ValueError(f"f00X.dat truncated reading entry fields at pos {pos}")
        archive = decompressed[pos]
        pos += 1
        size = struct.unpack_from("<i", decompressed, pos)[0]
        pos += 4
        crc32 = struct.unpack_from("<I", decompressed, pos)[0]
        pos += 4
        offset = struct.unpack_from("<q", decompressed, pos)[0]
        pos += 8

        if name:
            entries[name.lower()] = PckEntry(name, archive, size, crc32, offset)

    return entries


class PckReader:
    """Load PCK index and extract files by path."""

    def __init__(self, game_dir: str | Path) -> None:
        self.game_dir = Path(game_dir)
        self._entries: dict[str, PckEntry] = {}
        self._load_index()

    def _load_index(self) -> None:
        f00x_path = self.game_dir / "f00X.dat"
        if not f00x_path.exists():
            raise FileNotFoundError(f"f00X.dat not found in {self.game_dir}")

        raw = f00x_path.read_bytes()
        decrypted = _xor_decrypt(raw)
        decompressed = zlib.decompress(decrypted)
        self._entries = _parse_index(decompressed)

    def find_prefix(self, prefix: str) -> list[str]:
        """Return all entry names (original case) whose lower path starts with prefix."""
        prefix_lower = prefix.lower().replace("/", "\\")
        return [e.name for k, e in self._entries.items() if k.startswith(prefix_lower)]

    def exists(self, pck_path: str) -> bool:
        key = pck_path.lower().replace("/", "\\")
        return key in self._entries

    def extract(self, pck_path: str) -> bytes:
        """Extract and return raw bytes of a file from its PCK archive.

        pck_path: path as stored in index, e.g.
            'character\\pc\\angela\\avatar01\\motion\\run01.ma'
        Slashes (/ or \\) are normalised automatically.
        """
        key = pck_path.lower().replace("/", "\\")
        entry = self._entries.get(key)
        if entry is None:
            raise KeyError(f"Path not found in PCK index: {pck_path!r}")

        archive_path = self.game_dir / f"{entry.archive:03d}.pck"
        if not archive_path.exists():
            raise FileNotFoundError(f"PCK archive not found: {archive_path}")

        with open(archive_path, "rb") as fh:
            fh.seek(entry.offset)
            data = fh.read(entry.size)

        if len(data) != entry.size:
            raise IOError(
                f"Read {len(data)} bytes but expected {entry.size} "
                f"from {archive_path} at offset {entry.offset}"
            )
        return data

    @property
    def entry_count(self) -> int:
        return len(self._entries)
