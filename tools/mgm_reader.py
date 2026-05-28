"""
Parse MGM (character model) files from RustyHearts.

MGM binary format (magic "DoBal", big-endian strings UTF-16LE):
  5 bytes  "DoBal" magic
  int32    version
  int32    object_count
  int32[object_count]  object offsets
  int32[object_count]  object sizes (bytes)
  int32[object_count]  object type IDs

Object types used here:
  1  Materials
  2  BonePose  (T-pose auxiliary data, NOT used for skeleton)
  3  Bone      (skeleton bone with rest-pose matrices + TRS)
  4  Dummy     (attachment socket, no deform)
  5  StaticMesh
  6  SkinnedMesh
  7  BoundingVolume
  17 Collider
  18 EdgeDef
  24 Hitbox

Ported from:
  Models/Model3D/MGM/MGMReader.cs
  Models/BinaryReaderExtensions.cs
"""
import struct
from dataclasses import dataclass, field
from io import BytesIO

_HEADER = b"DoBal"

# BoneType values (MgmBoneType enum)
BONE_TYPE_BONE = 2        # participates in vertex skinning
BONE_TYPE_DUMMY = 4
BONE_TYPE_WEAPON = 5
BONE_TYPE_COLLIDER = 17


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class Vec3:
    x: float; y: float; z: float

    def as_tuple(self) -> tuple[float, float, float]:
        return (self.x, self.y, self.z)


@dataclass
class Vec4:
    x: float; y: float; z: float; w: float

    def as_tuple(self) -> tuple[float, float, float, float]:
        return (self.x, self.y, self.z, self.w)


@dataclass
class Mat4:
    """16 floats stored row-major (as on disk).

    Use .col_major() to get column-major order for glTF.
    """
    m: tuple  # 16 floats: row0, row1, row2, row3

    def col_major(self) -> list[float]:
        """Transpose: return 16 floats in column-major order for glTF."""
        m = self.m
        return [
            m[0], m[4], m[8],  m[12],
            m[1], m[5], m[9],  m[13],
            m[2], m[6], m[10], m[14],
            m[3], m[7], m[11], m[15],
        ]


@dataclass
class MgmBone:
    name: str
    parent_name: str          # empty string = root bone
    alias: str

    bone_type: int            # 2=Bone, 4=Dummy, 17=Collider, etc.
    bone_flag: int

    # 3 x 4x4 matrices, stored row-major on disk
    global_rest_matrix: Mat4
    inv_global_rest_matrix: Mat4  # use this for glTF inverseBindMatrices
    local_rest_matrix: Mat4

    # Decomposed local rest pose (used directly for glTF node TRS)
    local_translation: Vec3
    local_rotation: Vec4      # XYZW quaternion
    local_scale: Vec3

    @property
    def is_deforming(self) -> bool:
        return self.bone_type == BONE_TYPE_BONE


@dataclass
class MgmVertex:
    position: Vec3
    normal: Vec3
    uv0: tuple[float, float]
    uv1: tuple[float, float] | None       = None
    tangent: Vec4 | None                  = None
    weights: tuple[float, float, float, float] | None = None
    bone_indices: tuple[int, int, int, int] | None    = None


@dataclass
class MgmMesh:
    name: str
    material_index: int
    vertices: list[MgmVertex] = field(default_factory=list)
    indices: list[int] = field(default_factory=list)  # triangle list
    is_skinned: bool = False


@dataclass
class MgmMaterial:
    material_index: int
    material_name: str
    shader_name: str
    textures: list[dict] = field(default_factory=list)  # {slot, path}


@dataclass
class MgmModel:
    version: int
    bones: list[MgmBone] = field(default_factory=list)
    meshes: list[MgmMesh] = field(default_factory=list)
    materials: list[MgmMaterial] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Low-level readers
# ---------------------------------------------------------------------------

def _read_utf16(buf: bytes, pos: int, char_count: int) -> tuple[str, int]:
    """Read char_count UTF-16LE characters. Return (string, new_pos)."""
    byte_count = char_count * 2
    s = buf[pos : pos + byte_count].decode("utf-16-le")
    return s, pos + byte_count


def _read_unicode_fixed(buf: bytes, pos: int, size: int = 512) -> tuple[str, int]:
    """Read a null-terminated UTF-16LE string from a fixed-size field."""
    data = buf[pos : pos + size]
    # Find first null-null pair
    end = 0
    while end + 1 < len(data):
        if data[end] == 0 and data[end + 1] == 0:
            break
        end += 2
    s = data[:end].decode("utf-16-le")
    return s, pos + size


def _read_ascii_z(buf: bytes, pos: int, size: int = 16) -> tuple[str, int]:
    """Read a null-terminated ASCII string from a fixed-size field."""
    chunk = buf[pos : pos + size]
    null_pos = chunk.find(b"\x00")
    s = chunk[:null_pos].decode("ascii") if null_pos >= 0 else chunk.decode("ascii")
    return s, pos + size


def _read_float(buf: bytes, pos: int) -> tuple[float, int]:
    return struct.unpack_from("<f", buf, pos)[0], pos + 4


def _read_int32(buf: bytes, pos: int) -> tuple[int, int]:
    return struct.unpack_from("<i", buf, pos)[0], pos + 4


def _read_uint32(buf: bytes, pos: int) -> tuple[int, int]:
    return struct.unpack_from("<I", buf, pos)[0], pos + 4


def _read_uint16(buf: bytes, pos: int) -> tuple[int, int]:
    return struct.unpack_from("<H", buf, pos)[0], pos + 2


def _read_int16(buf: bytes, pos: int) -> tuple[int, int]:
    return struct.unpack_from("<h", buf, pos)[0], pos + 2


def _read_vec3(buf: bytes, pos: int) -> tuple[Vec3, int]:
    x, y, z = struct.unpack_from("<3f", buf, pos)
    return Vec3(x, y, z), pos + 12


def _read_vec4(buf: bytes, pos: int) -> tuple[Vec4, int]:
    x, y, z, w = struct.unpack_from("<4f", buf, pos)
    return Vec4(x, y, z, w), pos + 16


def _read_mat4(buf: bytes, pos: int) -> tuple[Mat4, int]:
    floats = struct.unpack_from("<16f", buf, pos)
    return Mat4(floats), pos + 64


def _read_rh_string(buf: bytes, pos: int) -> tuple[str, int]:
    """Read uint16 char_count + UTF-16LE string."""
    char_count = struct.unpack_from("<H", buf, pos)[0]
    pos += 2
    if char_count == 0:
        return "", pos
    s, pos = _read_utf16(buf, pos, char_count)
    return s.rstrip("\x00"), pos


# ---------------------------------------------------------------------------
# Object-type readers
# ---------------------------------------------------------------------------

def _read_string_header_v6(buf: bytes, pos: int, count: int) -> tuple[list[str], int]:
    """Version >= 6: read 'count' strings as (int32 len, uint32 hash)* then UTF16 data."""
    lengths = []
    for _ in range(count):
        length, pos = _read_int32(buf, pos)
        lengths.append(length)
    for _ in range(count):  # skip hashes
        pos += 4
    strings = []
    for length in lengths:
        s, pos = _read_utf16(buf, pos, length)
        strings.append(s)
    return strings, pos


def _read_bone(buf: bytes, start: int, size: int, version: int) -> MgmBone:
    """Parse a type-3 Bone object. Ported from MGMReader.ReadType3_Bones."""
    pos = start

    if version >= 6:
        n_len, pos = _read_int32(buf, pos)
        p_len, pos = _read_int32(buf, pos)
        a_len, pos = _read_int32(buf, pos)
        pos += 12  # 3 x uint32 hashes
        name, pos = _read_utf16(buf, pos, n_len)
        parent, pos = _read_utf16(buf, pos, p_len)
        alias, pos = _read_utf16(buf, pos, a_len)
    else:
        pos += 12  # 3 x uint32 hashes
        name, pos = _read_unicode_fixed(buf, pos)
        parent, pos = _read_unicode_fixed(buf, pos)
        alias, pos = _read_unicode_fixed(buf, pos)

    bone_type, pos = _read_int32(buf, pos)
    bone_flag, pos = _read_int32(buf, pos)
    pos += 16  # 4 reserved int32s

    # byte flags
    if version >= 7:
        pos += 2  # flag1, flag2
    else:
        pos += 1  # flag1 only

    global_rest, pos = _read_mat4(buf, pos)
    inv_global_rest, pos = _read_mat4(buf, pos)
    local_rest, pos = _read_mat4(buf, pos)
    local_t, pos = _read_vec3(buf, pos)
    local_r, pos = _read_vec4(buf, pos)  # quaternion XYZW
    local_s, pos = _read_vec3(buf, pos)

    consumed = pos - start
    if consumed != size:
        raise ValueError(
            f"Bone '{name}': expected {size} bytes, consumed {consumed}"
        )

    return MgmBone(
        name=name,
        parent_name=parent,
        alias=alias,
        bone_type=bone_type,
        bone_flag=bone_flag,
        global_rest_matrix=global_rest,
        inv_global_rest_matrix=inv_global_rest,
        local_rest_matrix=local_rest,
        local_translation=local_t,
        local_rotation=local_r,
        local_scale=local_s,
    )


def _compute_stride(mesh_type: int, uv_set_count: int) -> int:
    """Ported from MGMReader.ComputeStrideForMGM."""
    if mesh_type == 0:
        return 40 if uv_set_count > 1 else 32
    else:
        return 44  # skinned/other: includes tangent


def _read_static_mesh(buf: bytes, start: int, size: int, model: MgmModel) -> list[MgmMesh]:
    """Parse a type-5 StaticMesh object block. May contain multiple sub-meshes."""
    version = model.version
    pos = start
    meshes: list[MgmMesh] = []

    if version >= 6:
        n_len, pos = _read_int32(buf, pos)
        d_len, pos = _read_int32(buf, pos)
        pos += 8  # 2 x uint32 hashes
        _name, pos = _read_utf16(buf, pos, n_len)
        _dummy, pos = _read_utf16(buf, pos, d_len)
    else:
        pos += 8  # 2 x uint32 hashes
        _name, pos = _read_unicode_fixed(buf, pos)
        _dummy, pos = _read_unicode_fixed(buf, pos)

    sub_count, pos = _read_int32(buf, pos)

    for _ in range(sub_count):
        if version >= 6:
            sn_len, pos = _read_int32(buf, pos)
            sub_name, pos = _read_utf16(buf, pos, sn_len)
        else:
            sub_name, pos = _read_unicode_fixed(buf, pos)

        vert_count, pos = _read_int32(buf, pos)
        tri_count, pos = _read_int32(buf, pos)
        layout_tag, pos = _read_int32(buf, pos)

        pos += 3  # isEmissive, isAlphaBlend, isEnabled (bytes)

        uv_set_count, pos = _read_int32(buf, pos)
        mat_index, pos = _read_int32(buf, pos)

        stride = _compute_stride(layout_tag, uv_set_count)

        # Bounding volume: center(3f) + radius(f) + min(3f) + max(3f) = 32 bytes
        pos += 32

        vtx_bytes = buf[pos : pos + vert_count * stride]
        pos += vert_count * stride
        idx_bytes = buf[pos : pos + tri_count * 3 * 2]
        pos += tri_count * 3 * 2

        vertices: list[MgmVertex] = []
        for v in range(vert_count):
            o = v * stride
            px, py, pz = struct.unpack_from("<3f", vtx_bytes, o)
            nx, ny, nz = struct.unpack_from("<3f", vtx_bytes, o + 12)
            uv0 = (0.0, 0.0)
            uv1 = None
            if stride >= 32:
                uv0 = struct.unpack_from("<2f", vtx_bytes, o + 24)
            if stride >= 40:
                uv1 = struct.unpack_from("<2f", vtx_bytes, o + 32)
            vertices.append(MgmVertex(
                position=Vec3(px, py, pz),
                normal=Vec3(nx, ny, nz),
                uv0=uv0,
                uv1=uv1,
            ))

        indices = list(struct.unpack_from(f"<{tri_count*3}H", idx_bytes))
        mesh = MgmMesh(
            name=sub_name,
            material_index=mat_index,
            vertices=vertices,
            indices=indices,
            is_skinned=False,
        )
        meshes.append(mesh)

    return meshes


def _read_skinned_mesh(buf: bytes, start: int, size: int, model: MgmModel) -> list[MgmMesh]:
    """Parse a type-6 SkinnedMesh object block. Ported from MGMReader.ReadType6_Meshes."""
    version = model.version
    pos = start
    meshes: list[MgmMesh] = []

    # Build deform-index → full-bone-index map (only BoneType==2 bones deform)
    deform_to_full: list[int] = [
        i for i, b in enumerate(model.bones) if b.bone_type == BONE_TYPE_BONE
    ]

    if version >= 6:
        n_len, pos = _read_int32(buf, pos)
        d_len, pos = _read_int32(buf, pos)
        pos += 8  # 2 x uint32 hashes
        _name, pos = _read_utf16(buf, pos, n_len)
        _dummy, pos = _read_utf16(buf, pos, d_len)
    else:
        pos += 8  # 2 x uint32 hashes
        _name, pos = _read_unicode_fixed(buf, pos)
        _dummy, pos = _read_unicode_fixed(buf, pos)

    mesh_count, pos = _read_int32(buf, pos)

    for _ in range(mesh_count):
        if version >= 6:
            sn_len, pos = _read_int32(buf, pos)
            sub_name, pos = _read_utf16(buf, pos, sn_len)
        else:
            sub_name, pos = _read_unicode_fixed(buf, pos)

        vert_count, pos = _read_int32(buf, pos)
        tri_count, pos = _read_int32(buf, pos)
        mesh_type, pos = _read_int32(buf, pos)  # 0=regular, 2=billboard

        pos += 3  # isEmissive, isAlphaBlend, isEnabled (bytes)

        uv_set_count, pos = _read_int32(buf, pos)
        mat_index, pos = _read_int32(buf, pos)
        influence_count, pos = _read_int32(buf, pos)

        stride = _compute_stride(mesh_type, uv_set_count)

        vtx_bytes = buf[pos : pos + vert_count * stride]
        pos += vert_count * stride
        idx_bytes = buf[pos : pos + tri_count * 3 * 2]
        pos += tri_count * 3 * 2

        total_influences = vert_count * influence_count
        # uint16 bone indices, then float32 weights
        bone_idx_bytes = buf[pos : pos + 2 * total_influences]
        pos += 2 * total_influences
        weight_bytes = buf[pos : pos + 4 * total_influences]
        pos += 4 * total_influences

        # Parse per-vertex influences, keep top-4 by weight
        raw_influences: list[list[tuple[float, int]]] = []
        for v in range(vert_count):
            influences: list[tuple[float, int]] = []
            for k in range(influence_count):
                linear = v * influence_count + k
                raw_idx = struct.unpack_from("<H", bone_idx_bytes, linear * 2)[0]
                weight = struct.unpack_from("<f", weight_bytes, linear * 4)[0]
                # Map deform-space index to full bone index
                if raw_idx < len(deform_to_full):
                    full_idx = deform_to_full[raw_idx]
                else:
                    full_idx = 0
                influences.append((weight, full_idx))
            # Sort by weight descending, keep top 4
            influences.sort(key=lambda x: -x[0])
            raw_influences.append(influences)

        vertices: list[MgmVertex] = []
        for v in range(vert_count):
            o = v * stride
            px, py, pz = struct.unpack_from("<3f", vtx_bytes, o)
            nx, ny, nz = struct.unpack_from("<3f", vtx_bytes, o + 12)

            uv0 = (0.0, 0.0)
            uv1 = None
            tangent = None
            if stride >= 32:
                uv0 = struct.unpack_from("<2f", vtx_bytes, o + 24)
            if stride == 40:
                uv1 = struct.unpack_from("<2f", vtx_bytes, o + 32)
            if stride == 44:
                tx, ty, tz = struct.unpack_from("<3f", vtx_bytes, o + 32)
                tangent = Vec4(tx, ty, tz, 1.0)

            infl = raw_influences[v]
            # Pad to 4 influences
            while len(infl) < 4:
                infl.append((0.0, 0))
            w0, i0 = infl[0]
            w1, i1 = infl[1]
            w2, i2 = infl[2]
            w3, i3 = infl[3]
            # Normalize weights
            total_w = w0 + w1 + w2 + w3
            if total_w > 1e-8:
                w0 /= total_w; w1 /= total_w; w2 /= total_w; w3 /= total_w

            vertices.append(MgmVertex(
                position=Vec3(px, py, pz),
                normal=Vec3(nx, ny, nz),
                uv0=uv0,
                uv1=uv1,
                tangent=tangent,
                weights=(w0, w1, w2, w3),
                bone_indices=(i0, i1, i2, i3),
            ))

        indices = list(struct.unpack_from(f"<{tri_count*3}H", idx_bytes))
        meshes.append(MgmMesh(
            name=sub_name,
            material_index=mat_index,
            vertices=vertices,
            indices=indices,
            is_skinned=True,
        ))

    return meshes


def _read_materials(buf: bytes, start: int, size: int, version: int) -> list[MgmMaterial]:
    """Parse type-1 material block. Ported from ModelSharedTypeReader.ReadMaterialData.

    We only extract what's needed for glTF export: index, name, shader name, textures.
    The full material parsing is complex; we skip unused fields.
    """
    pos = start
    lib_count, pos = _read_int32(buf, pos)
    mat_count, pos = _read_int32(buf, pos)

    # Skip material libraries (complex, not needed for basic export)
    for _ in range(lib_count):
        if version >= 6:
            n_len, pos = _read_int32(buf, pos)
            pos += 4  # hash
            _, pos = _read_utf16(buf, pos, n_len)
        else:
            _, pos = _read_unicode_fixed(buf, pos)
        # 3 x (float3 + uint32) = 3*16 = 48 bytes
        pos += 48
        pos += 4  # ScalarRawI32
        pos += 4  # Unk2
        pos += 1  # Unk3
        tail_mode, pos = _read_int32(buf, pos)
        tail_count, pos = _read_int32(buf, pos)
        if tail_mode <= 0:
            pos += tail_count * 8  # pairs of int32
        else:
            pos += 4  # TailHeadI32
            tail_blob_size, pos = _read_int32(buf, pos)
            if 0 < tail_blob_size <= 0x800:
                pos += tail_blob_size
            elif tail_blob_size > 0:
                pos += min(tail_blob_size, 0x800)

    materials: list[MgmMaterial] = []
    for _ in range(mat_count):
        mat_index, pos = _read_int32(buf, pos)

        if version >= 6:
            name_len, pos = _read_int32(buf, pos)
            sh_len, pos = _read_int32(buf, pos)
            mat_name, pos = _read_utf16(buf, pos, name_len)
            sh_name, pos = _read_utf16(buf, pos, sh_len)
        else:
            mat_name, pos = _read_unicode_fixed(buf, pos, 64)
            sh_name, pos = _read_unicode_fixed(buf, pos)

        pos += 4  # MaterialFlags
        pos += 1  # MaterialVariant

        shader_count, pos = _read_int32(buf, pos)
        texture_count, pos = _read_int32(buf, pos)
        light_count, pos = _read_int32(buf, pos)

        # Skip shader params: 16-byte slot + 9 floats = 52 bytes each
        pos += shader_count * (16 + 36)

        # Texture bindings: 16 slot + 3*uint32 + 2*uint16 + 512-char(256*2) path + payload
        # total per texture = 16 + 12 + 4 + 512 + remaining = 544 bytes fixed
        textures: list[dict] = []
        for _ in range(texture_count):
            t_start = pos
            slot, pos = _read_ascii_z(buf, pos, 16)
            pos += 12  # key0, key1, key2 (3 x uint32)
            pos += 4   # key3lo (uint16) + key3hi (uint16)
            tex_path, pos = _read_unicode_fixed(buf, pos, 256)
            # Remaining bytes up to 544
            consumed = pos - t_start
            remaining = 544 - consumed
            if remaining > 0:
                pos += remaining
            if slot and tex_path:
                textures.append({"slot": slot, "path": tex_path})

        # Skip light bindings: 16 slot + 12 keys + 4 key3 + 18 floats = 104 bytes each
        pos += light_count * (16 + 12 + 4 + 72)

        materials.append(MgmMaterial(
            material_index=mat_index,
            material_name=mat_name,
            shader_name=sh_name,
            textures=textures,
        ))

    consumed = pos - start
    if consumed != size:
        raise ValueError(
            f"Material block: expected {size} bytes, consumed {consumed}"
        )

    return materials


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def read_mgm(data: bytes) -> MgmModel:
    """Parse an MGM file from raw bytes. Returns an MgmModel."""
    if data[:5] != _HEADER:
        raise ValueError(f"Not an MGM file (bad magic: {data[:5]!r})")

    version = struct.unpack_from("<i", data, 5)[0]
    obj_count = struct.unpack_from("<i", data, 9)[0]

    base = 13
    offsets = [struct.unpack_from("<i", data, base + i * 4)[0] for i in range(obj_count)]
    sizes   = [struct.unpack_from("<i", data, base + obj_count * 4 + i * 4)[0] for i in range(obj_count)]
    types   = [struct.unpack_from("<i", data, base + obj_count * 8 + i * 4)[0] for i in range(obj_count)]

    model = MgmModel(version=version)

    for i in range(obj_count):
        t = types[i]
        off = offsets[i]
        sz = sizes[i]

        if t == 1:
            model.materials = _read_materials(data, off, sz, version)
        elif t == 3:
            bone = _read_bone(data, off, sz, version)
            model.bones.append(bone)
        elif t == 5:
            model.meshes.extend(_read_static_mesh(data, off, sz, model))
        elif t == 6:
            model.meshes.extend(_read_skinned_mesh(data, off, sz, model))
        # Types 2, 4, 7, 17, 18, 24: skipped (not needed for animation export)

    return model
