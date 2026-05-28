"""
Extract a RustyHearts character with animations to a GLB file.

Usage:
    python extract_character.py <character> [output.glb]

    character: angela | tude | natasha | frantz | deborah
    output:    path to write GLB (default: <character>.glb)

What is extracted:
    Skeleton:   character\\pc\\<char>\\avatar01\\parts\\base_class01_game.mgm
    Face mesh:  character\\pc\\<char>\\avatar01\\parts\\face\\face_class01.mgm
    Body mesh:  character\\pc\\<char>\\avatar01\\parts\\arm\\arm_class01_t01.mgm
    Animations: character\\pc\\<char>\\avatar01\\motion\\*.ma  (all clips)

The GLB can be opened directly in Blender (File > Import > glTF 2.0).
In Blender's import dialog, set Forward Axis and Up Axis to match the
game's coordinate system if the character appears rotated.

Requirements:
    Python 3.10+  (no external libraries needed)
"""
import sys
import os

# Allow imports from the same tools/ directory
sys.path.insert(0, os.path.dirname(__file__))

from pathlib import Path
from pck_reader import PckReader
from mgm_reader import read_mgm
from ma_reader import read_ma
from gltf_writer import build_glb


# PCK paths use backslash separators (Windows game paths)
_CHAR_PREFIX = "character\\pc\\{char}\\avatar01"
_SKEL_PATH   = _CHAR_PREFIX + "\\parts\\base_class01_game.mgm"
_FACE_PATH   = _CHAR_PREFIX + "\\parts\\face\\face_class01.mgm"
_ARM_PATH    = _CHAR_PREFIX + "\\parts\\arm\\arm_class01_t01.mgm"
_MOTION_PFX  = _CHAR_PREFIX + "\\motion\\"

_KNOWN_CHARS = {"angela", "tude", "natasha", "frantz", "deborah"}


def _find_gamedir() -> Path:
    """Locate the gameclient directory relative to this script."""
    script_dir = Path(__file__).resolve().parent
    # tools/ is inside the project root; gameclient is at:
    # <project_root>/RH Client (RustyHeartenstein) 04292025/gameclient
    project_root = script_dir.parent
    gameclient = (
        project_root
        / "RH Client (RustyHeartenstein) 04292025"
        / "gameclient"
    )
    if not gameclient.exists():
        raise FileNotFoundError(
            f"gameclient directory not found at:\n  {gameclient}\n"
            "Ensure the RH Client folder is in the project root."
        )
    return gameclient


def extract(character: str, output_path: Path, gamedir: Path | None = None) -> None:
    char = character.lower()
    if char not in _KNOWN_CHARS:
        raise ValueError(
            f"Unknown character {character!r}. Known: {sorted(_KNOWN_CHARS)}"
        )

    if gamedir is None:
        gamedir = _find_gamedir()

    print(f"Loading PCK index from {gamedir} ...")
    pck = PckReader(gamedir)
    print(f"  {pck.entry_count:,} entries indexed")

    # ------------------------------------------------------------------
    # Load skeleton MGM
    # ------------------------------------------------------------------
    skel_path = _SKEL_PATH.format(char=char)
    print(f"\nLoading skeleton: {skel_path}")
    skel_bytes = pck.extract(skel_path)
    skeleton_mgm = read_mgm(skel_bytes)
    print(f"  version={skeleton_mgm.version}, bones={len(skeleton_mgm.bones)}")

    if not skeleton_mgm.bones:
        raise RuntimeError("Skeleton MGM has no bones — wrong file?")

    # Verify root bone
    root_bones = [b for b in skeleton_mgm.bones if not b.parent_name or
                  b.parent_name not in {b2.name for b2 in skeleton_mgm.bones}]
    print(f"  root bone: {root_bones[0].name if root_bones else '(none found)'}")

    # ------------------------------------------------------------------
    # Load mesh MGMs (face + arm/body)
    # ------------------------------------------------------------------
    mesh_mgms = []
    for label, pck_path_template in [("face", _FACE_PATH), ("arm", _ARM_PATH)]:
        pck_path = pck_path_template.format(char=char)
        print(f"\nLoading {label} mesh: {pck_path}")
        if not pck.exists(pck_path):
            print(f"  WARNING: not found, skipping")
            continue
        mesh_bytes = pck.extract(pck_path)
        mesh_mgm = read_mgm(mesh_bytes)
        mesh_count = len(mesh_mgm.meshes)
        vert_count = sum(len(m.vertices) for m in mesh_mgm.meshes)
        print(f"  meshes={mesh_count}, vertices={vert_count}")
        mesh_mgms.append(mesh_mgm)

    # ------------------------------------------------------------------
    # Load animations
    # ------------------------------------------------------------------
    motion_prefix = _MOTION_PFX.format(char=char)
    ma_paths = sorted(
        p for p in pck.find_prefix(motion_prefix) if p.lower().endswith(".ma")
    )
    print(f"\nFound {len(ma_paths)} animation clips")

    animations = []
    animation_names = []
    failed = []

    for pck_path in ma_paths:
        # PCK paths use backslash; Path.stem is wrong on Linux — split manually
        anim_name = pck_path.replace("\\", "/").split("/")[-1]
        if anim_name.lower().endswith(".ma"):
            anim_name = anim_name[:-3]
        try:
            ma_bytes = pck.extract(pck_path)
            anim = read_ma(ma_bytes)
            if anim.tracks:
                animations.append(anim)
                animation_names.append(anim_name)
        except Exception as exc:
            failed.append((anim_name, str(exc)))

    print(f"  Loaded: {len(animations)}")
    if failed:
        print(f"  Failed: {len(failed)}")
        for name, err in failed[:5]:
            print(f"    {name}: {err}")
        if len(failed) > 5:
            print(f"    ... and {len(failed)-5} more")

    # ------------------------------------------------------------------
    # Build GLB
    # ------------------------------------------------------------------
    print(f"\nBuilding GLB ...")
    glb_bytes = build_glb(skeleton_mgm, mesh_mgms, animations, animation_names)
    print(f"  GLB size: {len(glb_bytes):,} bytes")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(glb_bytes)
    print(f"\nSaved: {output_path}")
    print(f"\nOpen in Blender: File > Import > glTF 2.0 (.glb)")
    print(f"  The character should appear with {len(animations)} animation clips.")


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    character = sys.argv[1]
    output_path = Path(sys.argv[2]) if len(sys.argv) >= 3 else Path(f"{character.lower()}.glb")

    try:
        extract(character, output_path)
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
