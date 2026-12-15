"""Run inside Blender to convert between FBX and the viewer's GLB format."""
import sys
from pathlib import Path

import bpy

source, output = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)

if Path(source).suffix == ".fbx":
    bpy.ops.import_scene.fbx(filepath=source, use_image_search=False,
                            use_anim=False, use_custom_props=False)
    bpy.ops.export_scene.gltf(filepath=output, export_format="GLB",
                             export_animations=False)
else:
    bpy.ops.import_scene.gltf(filepath=source)
    bpy.ops.export_scene.fbx(filepath=output, use_triangles=True, bake_anim=False,
                            add_leaf_bones=False, path_mode="COPY", embed_textures=True)
