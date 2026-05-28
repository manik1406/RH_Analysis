"""
Parse MA (motion animation) files from RustyHearts.

MA binary format (magic "DoBal"):
  5 bytes   "DoBal" magic
  int32     version
  int32     object_count
  int32[N]  offsets
  int32[N]  sizes
  int32[N]  type IDs

Object types:
  0  ClipLength (float32 duration in seconds)
  3  AnimTrack  (per-bone keyframes: position, rotation, scale)
  7  BoundingVolume (skipped)

AnimTrack (type 3) contains per-bone keyframe channels.
Version 8+ stores keys quantised as int16 / 32767.

Key quantisation (v8+):
  Position (non-root bone): int16[3] / 32767.0  → normalised [-1, 1]
    NOTE: these values are scale-normalised relative to bone rest pose.
    The Toolkit uses them as-is (WIP). We do the same.
  Position (root bone):     float32[3]  (world-space movement)
  Rotation:                 int16[4] / 32767.0  → unit quaternion XYZW
  Scale:                    int16[3] / 32767.0  → normalised scale
  Times (v8+):              uint16 ticks, converted to seconds via
                            tick * (clip_length / 65535.0)
  Times (v<8):              float32 seconds

Ported from:
  Models/Model3D/Animation/MAReader.cs
"""
import struct
from dataclasses import dataclass, field

_HEADER = b"DoBal"
_BONE_TYPE_BONE = 2  # MgmBoneType.Bone (matches bone reader)


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class AnimKey:
    """A single keyframe: time in seconds + value."""
    time: float
    value: tuple  # (x,y,z) for pos/scale, (x,y,z,w) for rotation


@dataclass
class AnimTrack:
    """Animation data for one bone."""
    name: str
    parent_name: str
    bone_type: int       # matches MgmBone.bone_type
    is_root_bone: bool   # True if parentHash == 0

    position_keys: list[AnimKey] = field(default_factory=list)
    rotation_keys: list[AnimKey] = field(default_factory=list)
    scale_keys: list[AnimKey] = field(default_factory=list)

    @property
    def has_keys(self) -> bool:
        return bool(self.position_keys or self.rotation_keys or self.scale_keys)


@dataclass
class MaAnimation:
    version: int
    clip_length: float       # seconds
    tracks: list[AnimTrack] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Readers
# ---------------------------------------------------------------------------

def _read_utf16(buf: bytes, pos: int, char_count: int) -> tuple[str, int]:
    byte_count = char_count * 2
    s = buf[pos : pos + byte_count].decode("utf-16-le")
    return s, pos + byte_count


def _read_unicode_fixed(buf: bytes, pos: int, size: int = 512) -> tuple[str, int]:
    data = buf[pos : pos + size]
    end = 0
    while end + 1 < len(data):
        if data[end] == 0 and data[end + 1] == 0:
            break
        end += 2
    return data[:end].decode("utf-16-le"), pos + size


def _read_times_uint16(buf: bytes, pos: int, count: int,
                       clip_length: float) -> tuple[list[float], int]:
    """Read 'count' uint16 tick values, convert to seconds."""
    ticks = struct.unpack_from(f"<{count}H", buf, pos)
    scale = clip_length / 65535.0
    return [t * scale for t in ticks], pos + count * 2


def _read_times_float(buf: bytes, pos: int, count: int) -> tuple[list[float], int]:
    """Read 'count' float32 time values (v < 8)."""
    times = list(struct.unpack_from(f"<{count}f", buf, pos))
    return times, pos + count * 4


def _read_track(buf: bytes, start: int, size: int,
                version: int, clip_length: float) -> AnimTrack:
    """Parse one type-3 AnimTrack. Ported from MAReader.ReadType3_Track."""
    pos = start

    if version >= 6:
        n_len = struct.unpack_from("<i", buf, pos)[0]; pos += 4
        p_len = struct.unpack_from("<i", buf, pos)[0]; pos += 4
        a_len = struct.unpack_from("<i", buf, pos)[0]; pos += 4
        # name hash, parent hash, alias hash
        name_hash  = struct.unpack_from("<I", buf, pos)[0]; pos += 4
        parent_hash = struct.unpack_from("<I", buf, pos)[0]; pos += 4
        pos += 4  # alias hash (unused)
        name,   pos = _read_utf16(buf, pos, n_len)
        parent, pos = _read_utf16(buf, pos, p_len)
        _alias, pos = _read_utf16(buf, pos, a_len)
    else:
        name_hash  = struct.unpack_from("<I", buf, pos)[0]; pos += 4
        parent_hash = struct.unpack_from("<I", buf, pos)[0]; pos += 4
        pos += 4  # alias hash
        name,   pos = _read_unicode_fixed(buf, pos)
        parent, pos = _read_unicode_fixed(buf, pos)
        _alias, pos = _read_unicode_fixed(buf, pos)

    bone_type = struct.unpack_from("<i", buf, pos)[0]; pos += 4
    _unknown1 = struct.unpack_from("<i", buf, pos)[0]; pos += 4  # usually 1

    pos_count = struct.unpack_from("<i", buf, pos)[0]; pos += 4
    rot_count = struct.unpack_from("<i", buf, pos)[0]; pos += 4
    scl_count = struct.unpack_from("<i", buf, pos)[0]; pos += 4
    aux_count = struct.unpack_from("<i", buf, pos)[0]; pos += 4

    has_move_weight = buf[pos] != 0; pos += 1
    has_bv_anim = False
    if version >= 7:
        has_bv_anim = buf[pos] != 0; pos += 1

    # Track transform data: 3 x Mat4 + Vec3 + Quat + Vec3 = 192 + 12 + 16 + 12 = 232 bytes
    pos += 232  # LocalTransform, InverseTransform, BindPoseLocalTransform,
                # LocalTranslation, LocalRotation, LocalScale

    is_root = parent_hash == 0
    track = AnimTrack(
        name=name,
        parent_name=parent,
        bone_type=bone_type,
        is_root_bone=is_root,
    )

    # ---------- Position ----------
    if pos_count > 0:
        if version >= 8:
            is_root_flag = buf[pos]; pos += 1
            times, pos = _read_times_uint16(buf, pos, pos_count, clip_length)
            if is_root_flag == 1:
                # Root bone: float32 world-space XYZ
                for t in times:
                    x, y, z = struct.unpack_from("<3f", buf, pos); pos += 12
                    track.position_keys.append(AnimKey(t, (x, y, z)))
            else:
                # Non-root: int16 normalised [-1, 1]
                for t in times:
                    px = struct.unpack_from("<h", buf, pos)[0]; pos += 2
                    py = struct.unpack_from("<h", buf, pos)[0]; pos += 2
                    pz = struct.unpack_from("<h", buf, pos)[0]; pos += 2
                    track.position_keys.append(
                        AnimKey(t, (px / 32767.0, py / 32767.0, pz / 32767.0))
                    )
        else:
            times, pos = _read_times_float(buf, pos, pos_count)
            for t in times:
                x, y, z = struct.unpack_from("<3f", buf, pos); pos += 12
                track.position_keys.append(AnimKey(t, (x, y, z)))

    # ---------- Rotation ----------
    if rot_count > 0:
        if version >= 8:
            times, pos = _read_times_uint16(buf, pos, rot_count, clip_length)
            for t in times:
                qx = struct.unpack_from("<h", buf, pos)[0]; pos += 2
                qy = struct.unpack_from("<h", buf, pos)[0]; pos += 2
                qz = struct.unpack_from("<h", buf, pos)[0]; pos += 2
                qw = struct.unpack_from("<h", buf, pos)[0]; pos += 2
                # Normalise the quantised quaternion
                x = qx / 32767.0
                y = qy / 32767.0
                z = qz / 32767.0
                w = qw / 32767.0
                mag = (x*x + y*y + z*z + w*w) ** 0.5
                if mag > 1e-8:
                    x /= mag; y /= mag; z /= mag; w /= mag
                track.rotation_keys.append(AnimKey(t, (x, y, z, w)))
        else:
            times, pos = _read_times_float(buf, pos, rot_count)
            for t in times:
                x, y, z, w = struct.unpack_from("<4f", buf, pos); pos += 16
                track.rotation_keys.append(AnimKey(t, (x, y, z, w)))

    # ---------- Scale ----------
    if scl_count > 0:
        if version >= 8:
            times, pos = _read_times_uint16(buf, pos, scl_count, clip_length)
            for t in times:
                sx = struct.unpack_from("<h", buf, pos)[0]; pos += 2
                sy = struct.unpack_from("<h", buf, pos)[0]; pos += 2
                sz = struct.unpack_from("<h", buf, pos)[0]; pos += 2
                track.scale_keys.append(
                    AnimKey(t, (sx / 32767.0, sy / 32767.0, sz / 32767.0))
                )
        else:
            times, pos = _read_times_float(buf, pos, scl_count)
            for t in times:
                x, y, z = struct.unpack_from("<3f", buf, pos); pos += 12
                track.scale_keys.append(AnimKey(t, (x, y, z)))

    # ---------- Aux windows ----------
    if aux_count > 0:
        if version >= 8:
            pos += aux_count * 2  # starts (uint16)
            pos += aux_count * 2  # ends   (uint16)
        else:
            pos += aux_count * 8  # (float startSec, float endSec)

    # ---------- MoveWeight (root bone only) ----------
    if is_root and has_move_weight:
        mw_count = struct.unpack_from("<i", buf, pos)[0]; pos += 4
        _header_val = struct.unpack_from("<f", buf, pos)[0]; pos += 4
        if version >= 8:
            for j in range(mw_count):
                tag_or_start = struct.unpack_from("<f", buf, pos)[0]; pos += 4
                if j > 0 and tag_or_start == -1.0:
                    # delta record: float time + Vec3 pos = 16 bytes total
                    pos += 16
                else:
                    # full record: endTime + startPos + endPos = 28 bytes
                    pos += 28
        else:
            # straight array of 32-byte structs
            pos += mw_count * 32

        if has_bv_anim:
            bv_count = struct.unpack_from("<i", buf, pos)[0]; pos += 4
            pos += bv_count * 16  # Vec4 per entry

    consumed = pos - start
    # C# MAReader only raises on UNDER-reads (remain = Max(0, size-consumed) != 0).
    # Over-reads are silent: the next object uses its own absolute seek offset.
    if consumed < size:
        raise ValueError(
            f"AnimTrack '{name}': under-read — expected {size} bytes, consumed {consumed}"
        )

    return track


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def read_ma(data: bytes) -> MaAnimation:
    """Parse an MA animation file from raw bytes."""
    if data[:5] != _HEADER:
        raise ValueError(f"Not an MA file (bad magic: {data[:5]!r})")

    version = struct.unpack_from("<i", data, 5)[0]
    obj_count = struct.unpack_from("<i", data, 9)[0]

    base = 13
    offsets = [struct.unpack_from("<i", data, base + i * 4)[0] for i in range(obj_count)]
    sizes   = [struct.unpack_from("<i", data, base + obj_count * 4 + i * 4)[0] for i in range(obj_count)]
    types   = [struct.unpack_from("<i", data, base + obj_count * 8 + i * 4)[0] for i in range(obj_count)]

    clip_length = 0.0
    # First pass: find clip length (type 0 must come before type 3)
    for i in range(obj_count):
        if types[i] == 0:
            clip_length = struct.unpack_from("<f", data, offsets[i])[0]
            break

    anim = MaAnimation(version=version, clip_length=clip_length)

    for i in range(obj_count):
        if types[i] == 3:
            track = _read_track(data, offsets[i], sizes[i], version, clip_length)
            if track.has_keys:
                anim.tracks.append(track)
        # Type 0 (clip length): already read above
        # Type 7 (bounding volume): skip

    return anim
