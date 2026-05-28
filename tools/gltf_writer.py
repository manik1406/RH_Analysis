"""
Write a GLB (binary glTF 2.0) file from parsed MGM model and MA animations.

glTF 2.0 coordinate system: right-handed, Y-up.
MGM coordinate system: right-handed, Y-up (Toolkit uses MakeLeftHanded for FBX export,
meaning raw data is right-handed — compatible with glTF directly).

Matrix convention:
  MGM stores matrices row-major. glTF uses column-major.
  We transpose MGM matrices before writing to glTF.

Quaternion convention:
  Both MGM and glTF use XYZW order.
"""
import json
import struct
from dataclasses import dataclass, field

from mgm_reader import MgmModel, MgmBone, MgmMesh
from ma_reader import MaAnimation, AnimTrack, AnimKey


# ---------------------------------------------------------------------------
# Binary buffer helpers
# ---------------------------------------------------------------------------

class BinaryBuffer:
    """Accumulate binary data and track accessors/bufferViews."""

    def __init__(self):
        self._data = bytearray()
        self.buffer_views: list[dict] = []
        self.accessors: list[dict] = []

    @property
    def byte_length(self) -> int:
        return len(self._data)

    def _align4(self) -> None:
        rem = len(self._data) % 4
        if rem:
            self._data.extend(b"\x00" * (4 - rem))

    def add_accessor(
        self,
        data: bytes,
        component_type: int,
        count: int,
        accessor_type: str,
        *,
        min_vals: list | None = None,
        max_vals: list | None = None,
    ) -> int:
        """Append data to buffer, create bufferView + accessor. Return accessor index."""
        self._align4()
        byte_offset = len(self._data)
        self._data.extend(data)

        bv_index = len(self.buffer_views)
        self.buffer_views.append({
            "buffer": 0,
            "byteOffset": byte_offset,
            "byteLength": len(data),
        })

        acc: dict = {
            "bufferView": bv_index,
            "byteOffset": 0,
            "componentType": component_type,
            "count": count,
            "type": accessor_type,
        }
        if min_vals is not None:
            acc["min"] = min_vals
        if max_vals is not None:
            acc["max"] = max_vals

        idx = len(self.accessors)
        self.accessors.append(acc)
        return idx

    def add_float_vec3_accessor(
        self, values: list[tuple[float, float, float]]
    ) -> int:
        data = struct.pack(f"<{len(values)*3}f", *[c for v in values for c in v])
        xs = [v[0] for v in values]; ys = [v[1] for v in values]; zs = [v[2] for v in values]
        return self.add_accessor(
            data, 5126, len(values), "VEC3",
            min_vals=[min(xs), min(ys), min(zs)],
            max_vals=[max(xs), max(ys), max(zs)],
        )

    def add_float_vec4_accessor(self, values: list[tuple]) -> int:
        data = struct.pack(f"<{len(values)*4}f", *[c for v in values for c in v])
        return self.add_accessor(data, 5126, len(values), "VEC4")

    def add_float_vec2_accessor(self, values: list[tuple[float, float]]) -> int:
        data = struct.pack(f"<{len(values)*2}f", *[c for v in values for c in v])
        return self.add_accessor(data, 5126, len(values), "VEC2")

    def add_uint16_scalar_accessor(self, values: list[int]) -> int:
        data = struct.pack(f"<{len(values)}H", *values)
        return self.add_accessor(data, 5123, len(values), "SCALAR")

    def add_uint16_vec4_accessor(self, values: list[tuple[int, int, int, int]]) -> int:
        data = struct.pack(f"<{len(values)*4}H", *[c for v in values for c in v])
        return self.add_accessor(data, 5123, len(values), "VEC4")

    def add_float_scalar_accessor(self, values: list[float]) -> int:
        data = struct.pack(f"<{len(values)}f", *values)
        mn, mx = min(values), max(values)
        return self.add_accessor(
            data, 5126, len(values), "SCALAR",
            min_vals=[mn], max_vals=[mx],
        )

    def add_mat4_accessor(self, matrices_col_major: list[list[float]]) -> int:
        """Each matrix is 16 floats in column-major order."""
        data = struct.pack(
            f"<{len(matrices_col_major)*16}f",
            *[f for m in matrices_col_major for f in m],
        )
        return self.add_accessor(data, 5126, len(matrices_col_major), "MAT4")


# ---------------------------------------------------------------------------
# glTF construction
# ---------------------------------------------------------------------------

_COMPONENT_FLOAT = 5126
_COMPONENT_USHORT = 5123


def _mat4_col_major(m_row_major: tuple) -> list[float]:
    """Transpose a row-major 16-float tuple to column-major list for glTF."""
    m = m_row_major
    return [
        m[0], m[4], m[8],  m[12],
        m[1], m[5], m[9],  m[13],
        m[2], m[6], m[10], m[14],
        m[3], m[7], m[11], m[15],
    ]


def build_glb(
    skeleton_mgm: MgmModel,
    mesh_mgms: list[MgmModel],
    animations: list[MaAnimation],
    animation_names: list[str],
) -> bytes:
    """
    Build a complete GLB binary.

    skeleton_mgm:  MGM providing the authoritative bone list (e.g. base_class01_game.mgm)
    mesh_mgms:     list of MGMs that provide mesh geometry (skinned to skeleton_mgm bones)
    animations:    parsed MA animations
    animation_names: display names matching animations list
    """
    buf = BinaryBuffer()
    gltf_nodes: list[dict] = []
    gltf_meshes: list[dict] = []
    gltf_skins: list[dict] = []
    gltf_animations: list[dict] = []

    # ------------------------------------------------------------------
    # 1. Build bone index maps
    # ------------------------------------------------------------------
    bones = skeleton_mgm.bones  # authoritative list from skeleton MGM
    bone_name_to_idx: dict[str, int] = {b.name: i for i, b in enumerate(bones)}
    bone_count = len(bones)

    # glTF node index for bone i = i  (bones occupy nodes 0..bone_count-1)

    # ------------------------------------------------------------------
    # 2. Create bone nodes
    # ------------------------------------------------------------------
    for bone in bones:
        t = bone.local_translation
        r = bone.local_rotation
        s = bone.local_scale
        node: dict = {
            "name": bone.name,
            "translation": [t.x, t.y, t.z],
            "rotation":    [r.x, r.y, r.z, r.w],
            "scale":       [s.x, s.y, s.z],
        }
        gltf_nodes.append(node)

    # Wire up bone children
    for i, bone in enumerate(bones):
        parent_name = bone.parent_name
        if parent_name and parent_name in bone_name_to_idx:
            parent_idx = bone_name_to_idx[parent_name]
            parent_node = gltf_nodes[parent_idx]
            parent_node.setdefault("children", []).append(i)

    # Find root bones (no parent in bone list)
    root_bone_indices = [
        i for i, b in enumerate(bones)
        if not b.parent_name or b.parent_name not in bone_name_to_idx
    ]

    # ------------------------------------------------------------------
    # 3. Build skin
    # ------------------------------------------------------------------
    inv_bind_matrices = [
        _mat4_col_major(b.inv_global_rest_matrix.m) for b in bones
    ]
    ibm_accessor = buf.add_mat4_accessor(inv_bind_matrices)

    skin_idx = len(gltf_skins)
    gltf_skins.append({
        "name": "Armature",
        "joints": list(range(bone_count)),
        "inverseBindMatrices": ibm_accessor,
        "skeleton": root_bone_indices[0] if root_bone_indices else 0,
    })

    # ------------------------------------------------------------------
    # 4. Add mesh geometry
    # ------------------------------------------------------------------
    first_mesh_node = bone_count  # mesh nodes start after bone nodes

    for mgm_idx, mesh_mgm in enumerate(mesh_mgms):
        # Map this MGM's bone indices → skeleton MGM bone indices (by name)
        local_bones = mesh_mgm.bones
        local_to_skel: list[int] = []
        for lb in local_bones:
            skel_idx = bone_name_to_idx.get(lb.name, 0)
            local_to_skel.append(skel_idx)

        for mesh in mesh_mgm.meshes:
            if not mesh.vertices:
                continue

            verts = mesh.vertices
            positions  = [(v.position.x, v.position.y, v.position.z) for v in verts]
            normals    = [(v.normal.x,   v.normal.y,   v.normal.z)   for v in verts]
            uvs        = [v.uv0 for v in verts]

            pos_acc  = buf.add_float_vec3_accessor(positions)
            nor_acc  = buf.add_float_vec3_accessor(normals)
            uv_acc   = buf.add_float_vec2_accessor(uvs)
            idx_acc  = buf.add_uint16_scalar_accessor(mesh.indices)

            prim: dict = {
                "attributes": {
                    "POSITION": pos_acc,
                    "NORMAL":   nor_acc,
                    "TEXCOORD_0": uv_acc,
                },
                "indices": idx_acc,
                "mode": 4,  # TRIANGLES
            }

            if mesh.is_skinned:
                # Remap bone indices from local MGM space to skeleton space
                remapped_joints = []
                for v in verts:
                    if v.bone_indices is not None:
                        bi = v.bone_indices
                        remapped_joints.append((
                            local_to_skel[bi[0]] if bi[0] < len(local_to_skel) else 0,
                            local_to_skel[bi[1]] if bi[1] < len(local_to_skel) else 0,
                            local_to_skel[bi[2]] if bi[2] < len(local_to_skel) else 0,
                            local_to_skel[bi[3]] if bi[3] < len(local_to_skel) else 0,
                        ))
                    else:
                        remapped_joints.append((0, 0, 0, 0))

                weights_data = [
                    v.weights if v.weights is not None else (1.0, 0.0, 0.0, 0.0)
                    for v in verts
                ]

                joint_acc  = buf.add_uint16_vec4_accessor(remapped_joints)
                weight_acc = buf.add_float_vec4_accessor(weights_data)
                prim["attributes"]["JOINTS_0"]  = joint_acc
                prim["attributes"]["WEIGHTS_0"] = weight_acc
                prim["skin"] = skin_idx  # type: ignore (non-standard placement; fixed below)

            mesh_node_idx = len(gltf_nodes)
            mesh_gltf_idx = len(gltf_meshes)

            gltf_meshes.append({"name": mesh.name, "primitives": [prim]})
            mesh_node: dict = {
                "name": mesh.name,
                "mesh": mesh_gltf_idx,
            }
            if mesh.is_skinned:
                mesh_node["skin"] = skin_idx
                # Remove skin from primitive (skin belongs on node, not primitive)
                prim.pop("skin", None)

            gltf_nodes.append(mesh_node)

    # ------------------------------------------------------------------
    # 5. Scene: armature root node containing root bones + mesh nodes
    # ------------------------------------------------------------------
    armature_node_idx = len(gltf_nodes)
    armature_children = root_bone_indices + list(range(first_mesh_node, len(gltf_nodes)))
    gltf_nodes.append({
        "name": "Armature",
        "children": armature_children,
    })

    # ------------------------------------------------------------------
    # 6. Animations
    # ------------------------------------------------------------------
    for anim, anim_name in zip(animations, animation_names):
        gltf_anim: dict = {"name": anim_name, "samplers": [], "channels": []}
        sampler_idx = 0

        for track in anim.tracks:
            bone_idx = bone_name_to_idx.get(track.name)
            if bone_idx is None:
                continue  # bone not in skeleton, skip

            def _add_channel(keys: list[AnimKey], path: str, is_vec4: bool) -> None:
                nonlocal sampler_idx
                if not keys:
                    return
                times  = [k.time for k in keys]
                values = [k.value for k in keys]

                time_acc = buf.add_float_scalar_accessor(times)
                if is_vec4:
                    val_acc = buf.add_float_vec4_accessor(values)
                else:
                    val_acc = buf.add_float_vec3_accessor(values)

                gltf_anim["samplers"].append({
                    "input":  time_acc,
                    "output": val_acc,
                    "interpolation": "LINEAR",
                })
                gltf_anim["channels"].append({
                    "sampler": sampler_idx,
                    "target": {"node": bone_idx, "path": path},
                })
                sampler_idx += 1

            _add_channel(track.position_keys, "translation", False)
            _add_channel(track.rotation_keys, "rotation",    True)
            _add_channel(track.scale_keys,    "scale",       False)

        if gltf_anim["samplers"]:
            gltf_animations.append(gltf_anim)

    # ------------------------------------------------------------------
    # 7. Assemble glTF JSON
    # ------------------------------------------------------------------
    gltf_json: dict = {
        "asset": {"version": "2.0", "generator": "RH Extractor"},
        "scene": 0,
        "scenes": [{"name": "Scene", "nodes": [armature_node_idx]}],
        "nodes": gltf_nodes,
        "skins": gltf_skins,
        "buffers": [{"byteLength": buf.byte_length}],
        "bufferViews": buf.buffer_views,
        "accessors": buf.accessors,
    }

    if gltf_meshes:
        gltf_json["meshes"] = gltf_meshes
    if gltf_animations:
        gltf_json["animations"] = gltf_animations

    # ------------------------------------------------------------------
    # 8. Write GLB
    # ------------------------------------------------------------------
    return _write_glb(gltf_json, bytes(buf._data))


def _write_glb(gltf_json: dict, binary_data: bytes) -> bytes:
    """Pack JSON + binary into GLB container format."""
    json_bytes = json.dumps(gltf_json, separators=(",", ":")).encode("utf-8")

    # JSON chunk must be padded to 4-byte boundary with spaces (0x20)
    json_pad = (4 - len(json_bytes) % 4) % 4
    json_bytes += b" " * json_pad

    # Binary chunk must be padded to 4-byte boundary with zeros
    bin_pad = (4 - len(binary_data) % 4) % 4
    binary_data = binary_data + b"\x00" * bin_pad

    # Chunk headers
    json_chunk = struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes  # "JSON"
    bin_chunk  = struct.pack("<II", len(binary_data), 0x004E4942) + binary_data  # "BIN\0"

    total_length = 12 + len(json_chunk) + len(bin_chunk)
    header = struct.pack("<III", 0x46546C67, 2, total_length)  # "glTF" magic, v2

    return header + json_chunk + bin_chunk
