import bpy
import math
import os
import shutil
import subprocess
import sys
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_dir = args[0] if args else "output"
os.makedirs(out_dir, exist_ok=True)

def material(name, color, metallic=0.0, roughness=0.35):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*color, 1)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    return m

def cube(name, loc, scale, mat, bevel=0.08):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.name = name
    o.dimensions = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.data.materials.append(mat)
    if bevel:
        mod = o.modifiers.new("Soft machined edges", "BEVEL")
        mod.width = bevel
        mod.segments = 3
        o.modifiers.new("Weighted corner normals", "WEIGHTED_NORMAL")
    return o

def cylinder(name, loc, radius, depth, mat, vertices=48):
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=loc)
    o = bpy.context.object
    o.name = name
    o.data.materials.append(mat)
    bevel = o.modifiers.new("Rounded edges", "BEVEL")
    bevel.width = 0.035
    bevel.segments = 3
    o.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    return o

def sphere(name, loc, scale, mat):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=20, location=loc)
    o = bpy.context.object
    o.name = name
    o.scale = scale
    o.data.materials.append(mat)
    bpy.ops.object.shade_smooth()
    return o

def leaf(loc, rot, mat):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, location=loc)
    o = bpy.context.object
    o.scale = (0.12, 0.38, 0.075)
    o.rotation_euler = rot
    o.data.materials.append(mat)
    bpy.ops.object.shade_smooth()
    return o

def aim(obj, point):
    obj.rotation_euler = (Vector(point) - obj.location).to_track_quat("-Z", "Y").to_euler()

def add_area(name, loc, power, color, size, target=(0, 0, 1)):
    bpy.ops.object.light_add(type="AREA", location=loc)
    light = bpy.context.object
    light.name = name
    light.data.energy = power
    light.data.color = color
    light.data.shape = "DISK"
    light.data.size = size
    aim(light, target)
    return light

def set_engine(scene):
    # Blender 4.2+ uses Eevee Next; older builds expose legacy Eevee.
    try:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    except (TypeError, ValueError):
        # Blender versions before Eevee Next use the legacy engine.
        set_engine(scene)
    eevee_settings = getattr(scene, "eevee", None)
    if eevee_settings is not None and hasattr(eevee_settings, "taa_render_samples"):
        eevee_settings.taa_render_samples = 8

def build_scene(index):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    # Rich, physically based palette.
    navy = material("Deep midnight enamel", (0.018, 0.045, 0.085), 0.42, 0.22)
    teal = material("Anodized teal metal", (0.025, 0.42, 0.37), 0.72, 0.2)
    gold = material("Brushed warm brass", (0.72, 0.39, 0.11), 0.82, 0.24)
    ceramic = material("Matte ivory ceramic", (0.78, 0.83, 0.82), 0.08, 0.28)
    glass = material("Smoky reflective glass", (0.035, 0.12, 0.17), 0.68, 0.12)
    leafmat = material("Living emerald foliage", (0.035, 0.23, 0.105), 0.05, 0.48)
    floor_mat = material("Polished obsidian floor", (0.025, 0.04, 0.06), 0.68, 0.16)
    # Reflective floor and architectural backdrop.
    cube("Reflective stage", (0, 0, -0.18), (9, 9, 0.3), floor_mat, 0.04)
    cube("Backdrop", (0, 3.3, 2.8), (9, 0.25, 6), navy, 0.08)
    # Floating brass frame and vertical architectural fins.
    for x in (-3.0, 3.0):
        cube("Architectural brass upright", (x, 0.7, 2.0), (0.07, 0.12, 4.0), gold, 0.025)
    for x in (-2.5, -1.7, 1.7, 2.5):
        cube("Backdrop light fin", (x, 3.12, 2.1), (0.025, 0.035, 3.7), teal, 0.01)

    # Eight distinct procedural business-story compositions.
    if index in (0, 1):
        # Hero: a premium service counter, product plinths and luminous rings.
        cube("Service counter", (0, 0.0, 0.65), (3.6, 1.0, 0.22), navy, 0.1)
        cube("Counter brass inlay", (0, -0.52, 0.72), (3.1, 0.025, 0.025), gold, 0.01)
        for x, h in [(-1.35, 0.7), (0, 1.0), (1.35, 0.82)]:
            cylinder("Display pedestal", (x, -0.1, 0.82 + h/2), 0.36, h, teal if x else gold)
            sphere("Premium display object", (x, -0.1, 1.0 + h), (0.28, 0.28, 0.28), ceramic)
    elif index in (2, 3):
        # Process/equipment: modular machine, stacked reusable crates and rollers.
        cube("Modular service machine", (0, 0.2, 1.0), (2.4, 1.25, 1.65), navy, 0.14)
        cube("Machine glass panel", (0, -0.45, 1.25), (1.5, 0.04, 0.82), glass, 0.06)
        for x in (-0.48, 0, 0.48):
            sphere("Status indicator", (x, -0.49, 1.48), (0.09, 0.045, 0.09), teal)
        for x in (-1.35, 1.35):
            cylinder("Precision roller", (x, -0.15, 0.48), 0.25, 0.72, gold)
        for z in (0.35, 0.85):
            cube("Reusable logistics crate", (0, 1.0, z), (1.25, 0.7, 0.38), teal, 0.07)
    elif index in (4, 5):
        # Revenue/customer scenes: concentric transaction rings and connected nodes.
        cylinder("Revenue platform", (0, 0.1, 0.12), 1.5, 0.22, navy, 96)
        for radius, mat in ((1.12, gold), (0.78, teal), (0.43, ceramic)):
            bpy.ops.mesh.primitive_torus_add(major_radius=radius, minor_radius=0.035, location=(0, 0.1, 0.28))
            bpy.context.object.data.materials.append(mat)
        for x, y, z in [(-1.35, 0.3, 0.65), (1.3, 0.25, 0.65), (0, -0.85, 0.75), (0, 1.15, 0.7)]:
            sphere("Customer network node", (x, y, z), (0.22, 0.22, 0.22), gold if x == 0 else teal)
        cube("Digital transaction terminal", (0, -0.05, 1.1), (0.85, 0.18, 1.15), glass, 0.1)
    else:
        # Launch/operations: shelves, plant forms, packaging and modular workbench.
        cube("Workshop bench", (0, 0.25, 0.55), (3.4, 1.0, 0.18), gold, 0.06)
        for x in (-1.35, 1.35):
            cube("Workbench leg", (x, 0.35, 0.0), (0.12, 0.12, 1.0), teal, 0.025)
        for x in (-1.0, 0.0, 1.0):
            cube("Organized supply box", (x, 0.0, 0.92), (0.72, 0.55, 0.58), ceramic, 0.06)
            cube("Box label plate", (x, -0.29, 0.95), (0.35, 0.025, 0.13), teal, 0.015)
        cylinder("Planter", (-1.8, -0.25, 0.5), 0.32, 0.9, ceramic)
        for a in range(7):
            angle = a * math.tau / 7
            leaf((-1.8 + math.cos(angle)*0.22, -0.25 + math.sin(angle)*0.22, 1.2 + (a%3)*0.08),
                 (0.35*math.sin(angle), 0.35*math.cos(angle), angle), leafmat)

    # Cinematic lighting: large softboxes, rim lights and a volumetric spotlight.
    add_area("Large cool key softbox", (4, -4, 7), 1150, (0.66, 0.82, 1.0), 5.0)
    add_area("Warm brass rim", (-4, 1, 5), 1450, (1.0, 0.56, 0.25), 3.0)
    add_area("Teal edge light", (1, 4, 5), 1700, (0.18, 0.85, 0.72), 2.5)
    bpy.ops.object.light_add(type="SPOT", location=(-2.8, -1.5, 5.5))
    spot = bpy.context.object
    spot.name = "Visible volumetric beam"
    spot.data.energy = 1800
    spot.data.color = (0.52, 0.78, 1.0)
    spot.data.spot_size = math.radians(42)
    spot.data.spot_blend = 0.35
    aim(spot, (0, 0, 0.4))
    # A subtle world volume gives the spotlight a visible light shaft.
    bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 2.6))
    fog = bpy.context.object
    fog.name = "Atmospheric volume"
    fog.scale = (8, 8, 5)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    vol = bpy.data.materials.new("Subtle cinematic volumetric haze")
    vol.use_nodes = True
    nodes = vol.node_tree.nodes
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    volume = nodes.new("ShaderNodeVolumePrincipled")
    volume.inputs["Color"].default_value = (0.55, 0.68, 0.82, 1)
    volume.inputs["Density"].default_value = 0.012
    volume.inputs["Anisotropy"].default_value = 0.35
    vol.node_tree.links.new(volume.outputs["Volume"], out.inputs["Volume"])
    fog.data.materials.append(vol)

    bpy.ops.object.camera_add(location=(7.7, -11.5, 6.5))
    cam = bpy.context.object
    cam.name = "Cinematic portrait camera"
    aim(cam, (0, 0.25, 1.35))
    cam.data.lens = 48
    cam.data.dof.use_dof = True
    cam.data.dof.focus_distance = (Vector((0, 0, 1.0)) - cam.location).length
    cam.data.dof.aperture_fstop = 5.6
    scene = bpy.context.scene
    scene.camera = cam
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 720
    scene.render.resolution_y = 1280
    scene.render.resolution_percentage = 75
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.world.color = (0.018, 0.025, 0.04)
    scene.view_settings.view_transform = "AgX"
    scene.render.image_settings.color_mode = "RGB"
    # Animated MP4 is rendered in animate_and_render().

def animate_and_render(index):
    build_scene(index)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 540
    scene.render.resolution_y = 960
    scene.render.resolution_percentage = 100
    scene.render.fps = 24
    scene.frame_start = 1
    scene.frame_end = 96
    scene.frame_step = 3  # Render 32 frames per scene to keep CPU cost manageable.
    scene.render.image_settings.file_format = "PNG"
    camera = scene.camera
    start_location = camera.location.copy()
    start_rotation = camera.rotation_euler.copy()
    camera.location = start_location
    camera.rotation_euler = start_rotation
    camera.keyframe_insert(data_path="location", frame=1)
    camera.keyframe_insert(data_path="rotation_euler", frame=1)
    camera.location = (start_location.x * 0.88, start_location.y * 0.9, start_location.z * 0.96)
    aim(camera, (0, 0.25, 1.35 + (index % 3) * 0.12))
    camera.keyframe_insert(data_path="location", frame=96)
    camera.keyframe_insert(data_path="rotation_euler", frame=96)
    # Give the hero objects gentle, coordinated movement rather than a still render.
    for obj in list(scene.objects):
        if obj.type != "MESH" or obj.name in ("Reflective stage", "Backdrop", "Atmospheric volume"):
            continue
        base = obj.location.copy()
        obj.location.z = base.z - 0.08
        obj.keyframe_insert(data_path="location", frame=1)
        obj.location.z = base.z + 0.10 + (index % 2) * 0.04
        obj.keyframe_insert(data_path="location", frame=48)
        obj.location.z = base.z - 0.02
        obj.keyframe_insert(data_path="location", frame=96)
        if obj.name not in ("Architectural brass upright", "Backdrop light fin"):
            obj.rotation_euler.z += 0.08
            obj.keyframe_insert(data_path="rotation_euler", frame=96)
    # Smooth cinematic easing for all animated channels.
    for obj in scene.objects:
        animation = obj.animation_data
        if animation and animation.action:
            for curve in getattr(animation.action, "fcurves", []):
                for key in curve.keyframe_points:
                    key.interpolation = "BEZIER"
    scene.frame_set(1)
    # Render image frames, then encode with FFmpeg for cross-version reliability.
    frame_dir = os.path.join(out_dir, f"frames-{index+1:02}")
    shutil.rmtree(frame_dir, ignore_errors=True)
    os.makedirs(frame_dir, exist_ok=True)
    scene.render.filepath = os.path.join(frame_dir, "f_")
    bpy.ops.render.render(animation=True)
    output_file = os.path.join(out_dir, f"3d-scene-{index+1:02}.mp4")
    subprocess.run(
        ["ffmpeg", "-y", "-framerate", "8", "-pattern_type", "glob",
         "-i", os.path.join(frame_dir, "f_*.png"), "-c:v", "libx264",
         "-pix_fmt", "yuv420p", output_file],
        check=True,
    )
    shutil.rmtree(frame_dir, ignore_errors=True)

for i in range(8):
    animate_and_render(i)
