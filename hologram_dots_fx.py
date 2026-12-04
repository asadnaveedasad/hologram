# SPDX-License-Identifier: GPL-3.0-or-later
"""
Hologram Dots FX  -  Blender add-on
====================================

Turns any 3D model (GLB / GLTF / OBJ / FBX / STL / PLY, or objects already in
the scene) or any image (PNG / JPG / ...) into a glowing, dotted / pixelated
hologram, and morphs the dots from one shape into the next.

Where:  3D Viewport > Sidebar (N key) > "Hologram" tab

Quick start
-----------
1. Sidebar > Hologram > "Create Hologram"  (a floating cloud of dots appears
   at the 3D cursor).
2. Click the folder button next to the shape list and pick one or more GLB /
   OBJ / FBX / image files.  Every file becomes one shape ("tab") in the list.
   You can also select objects in the scene, make the hologram the active
   object and press "+".
3. Press  "Next >"  /  "< Prev"  or the small play button on any row - the dots
   scatter and rebuild into that shape, live in the viewport.
4. For rendering: open "Timeline / Render" and press "Bake Sequence".  It
   keyframes the whole show (cloud > shape 1 > shape 2 > ...).
5. Press "Setup Glow" once to add the bloom/glare in the compositor.

Requires Blender 4.2 or newer (tested API paths for 4.2 - 5.x).
"""

bl_info = {
    "name": "Hologram Dots FX",
    "author": "Claude",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar (N) > Hologram",
    "description": "Turn GLB/OBJ/FBX models and images into a glowing dotted hologram "
                   "and morph between them",
    "category": "Object",
}

import math
import os
import time

import bpy
import numpy as np
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty,
                       FloatProperty, IntProperty, PointerProperty,
                       StringProperty)
from bpy.types import Operator, Panel, PropertyGroup, UIList
from bpy_extras.io_utils import ImportHelper
from mathutils import Vector
from mathutils.bvhtree import BVHTree

# --------------------------------------------------------------------------
#  Constants
# --------------------------------------------------------------------------

GN_NAME = "HG_Hologram_Nodes"
GN_VERSION = 2
MOD_NAME = "Hologram"
SOURCES_ROOT = "HG Sources"

MODEL_EXT = {".glb", ".gltf", ".obj", ".fbx", ".stl", ".ply"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tga", ".tif", ".tiff",
             ".exr", ".hdr"}

LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float64)
_L = np.array([-0.55, -0.75, 0.45])
LIGHT_DIR = _L / np.linalg.norm(_L)          # key light: front-left-top

# Geometry-nodes inputs: (name, socket type, default, min, max, description, hidden)
GN_INPUTS = [
    ("Point Count", 'NodeSocketInt', 40000, 1, 50_000_000,
     "Number of dots (set automatically by the add-on)", True),
    ("From", 'NodeSocketInt', 0, 0, 100000, "Shape the dots come from (0 = cloud)", False),
    ("To", 'NodeSocketInt', 0, 0, 100000, "Shape the dots go to (0 = cloud)", False),
    ("Progress", 'NodeSocketFloat', 1.0, 0.0, 1.0, "Morph progress From -> To", False),
    ("Stagger", 'NodeSocketFloat', 0.8, 0.0, 5.0,
     "How spread out in time the dots arrive (0 = all together)", False),
    ("Sweep", 'NodeSocketFloat', 0.5, 0.0, 1.0,
     "0 = dots arrive in random order, 1 = shape builds from bottom to top", False),
    ("Scatter", 'NodeSocketFloat', 0.25, 0.0, 5.0,
     "How far dots fly apart in the middle of a morph (relative to size)", False),
    ("Size", 'NodeSocketFloat', 2.0, 0.0001, 100000.0,
     "Size of the hologram (largest side, in meters)", False),
    ("Height", 'NodeSocketFloat', 0.8, -100000.0, 100000.0,
     "How high the hologram floats above the object origin (meters)", False),
    ("Float Amount", 'NodeSocketFloat', 0.03, 0.0, 1000.0, "Up/down hover distance (meters)", False),
    ("Float Speed", 'NodeSocketFloat', 0.25, 0.0, 100.0, "Hover cycles per second", False),
    ("Spin Speed", 'NodeSocketFloat', 0.0, -100.0, 100.0, "Rotation around Z (radians/second)", False),
    ("Turbulence", 'NodeSocketFloat', 0.0012, 0.0, 1.0, "Constant jitter of the dots (relative)", False),
    ("Turbulence Speed", 'NodeSocketFloat', 0.6, 0.0, 100.0, "Speed of the jitter", False),
    ("Glitch Amount", 'NodeSocketFloat', 0.03, 0.0, 1.0, "Sideways offset of glitch slices (relative)", False),
    ("Glitch Chance", 'NodeSocketFloat', 0.04, 0.0, 1.0, "How many slices glitch at a time", False),
    ("Glitch Rate", 'NodeSocketFloat', 10.0, 0.0, 120.0, "Glitch changes per second", False),
    ("Dot Size", 'NodeSocketFloat', 0.0022, 0.0, 0.5, "Dot size (relative to Size)", False),
    ("Pixel Cubes", 'NodeSocketBool', True, None, None,
     "On = square pixel dots, Off = round dots", False),
    ("Material", 'NodeSocketMaterial', None, None, None, "Hologram material", True),
]


# --------------------------------------------------------------------------
#  Small helpers
# --------------------------------------------------------------------------

def is_holo(obj):
    return obj is not None and obj.type == 'MESH' and obj.hg.is_hologram


def get_mod(obj):
    if obj is None:
        return None
    mod = obj.modifiers.get(MOD_NAME)
    if mod and mod.type == 'NODES':
        return mod
    for m in obj.modifiers:
        if m.type == 'NODES' and m.node_group and m.node_group.name.startswith(GN_NAME):
            return m
    return None


def input_id(ng, name):
    if ng is None:
        return None
    for it in ng.interface.items_tree:
        if getattr(it, "item_type", 'SOCKET') == 'SOCKET' and \
                getattr(it, "in_out", 'INPUT') == 'INPUT' and it.name == name:
            return it.identifier
    return None


def _new_api(mod):
    """Blender 5.2+ stores modifier inputs as RNA: mod.properties.inputs.<id>.value"""
    return hasattr(mod, "properties")


def _input_item(mod, ident, allow_update=False):
    """Return the RNA input item (Blender 5.2+) or None (older Blender)."""
    if not _new_api(mod):
        return None
    for attempt in range(2 if allow_update else 1):
        props = getattr(mod, "properties", None)
        ins = getattr(props, "inputs", None) if props is not None else None
        if ins is not None:
            item = getattr(ins, ident, None)
            if item is not None:
                return item
        if attempt == 0:                     # not created yet: let Blender update
            try:
                bpy.context.view_layer.update()
            except Exception:
                pass
    return None


def _cast(cur, value):
    if isinstance(cur, bool):
        return bool(value)
    if isinstance(cur, int):
        return int(round(value))
    if isinstance(cur, float):
        return float(value)
    return value


def get_input(obj, name, default=None):
    mod = get_mod(obj)
    ident = input_id(mod.node_group, name) if mod else None
    if not ident:
        return default
    if _new_api(mod):
        item = _input_item(mod, ident)
        return item.value if item is not None else default
    try:
        return mod[ident]
    except (KeyError, TypeError):
        return default


def set_input(obj, name, value):
    mod = get_mod(obj)
    if mod is None:
        return
    ident = input_id(mod.node_group, name)
    if not ident:
        return
    if _new_api(mod):
        item = _input_item(mod, ident, allow_update=True)
        if item is None:
            print(f"[Hologram Dots FX] modifier input '{name}' not found")
            return
        item.value = _cast(item.value, value)
        return
    try:
        cur = mod[ident]
    except KeyError:
        cur = None
    mod[ident] = _cast(cur, value)


def input_path(obj, name):
    mod = get_mod(obj)
    ident = input_id(mod.node_group, name) if mod else None
    if not ident:
        return None
    if _new_api(mod):
        item = _input_item(mod, ident)
        if item is not None:
            try:
                return item.path_from_id("value")
            except Exception:
                pass
        return f'modifiers["{mod.name}"].properties.inputs.{ident}.value'
    return f'modifiers["{mod.name}"]["{ident}"]'


def tag_redraw(context=None):
    wm = bpy.context.window_manager
    for win in wm.windows:
        for area in win.screen.areas:
            area.tag_redraw()


def refresh(obj):
    try:
        obj.update_tag(refresh={'DATA'})
    except Exception:
        try:
            obj.update_tag()
        except Exception:
            pass
    tag_redraw()


def new_seed():
    return int(np.random.default_rng().integers(1, 2 ** 31 - 2))


def ensure_object_mode(context):
    obj = context.object
    if obj is not None and obj.mode != 'OBJECT':
        try:
            bpy.ops.object.mode_set(mode='OBJECT')
        except Exception:
            pass


def make_active(context, obj):
    for o in context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj


def _enabled(s):
    return getattr(s, "enabled", True)


def sock(coll, key, stype=None):
    """Find a node socket by index, identifier or name (and optionally type)."""
    if isinstance(key, int):
        return coll[key]
    for attr in ("identifier", "name"):
        for s in coll:
            if getattr(s, attr) == key and _enabled(s) and (stype is None or s.type == stype):
                return s
    for s in coll:          # last resort: ignore the 'enabled' flag
        if s.name == key and (stype is None or s.type == stype):
            return s
    raise KeyError(f"socket '{key}' not found")


# --------------------------------------------------------------------------
#  Node building
# --------------------------------------------------------------------------

_MENU_NAMES = {'FLOAT_VECTOR': "Vector", 'SMOOTHSTEP': "Smooth Step", 'RGBA': "Color",
               'Z_AXIS': "Z Axis", 'FLOAT': "Float", 'GEOMETRY': "Geometry",
               'POINT': "Point", 'ALL': "All", 'BANDS': "Bands"}


def set_option(node, prop, value):
    """Set a node option. Newer Blender versions turn some options into
    menu/boolean input sockets, so fall back to those."""
    try:
        setattr(node, prop, value)
        return
    except (AttributeError, TypeError, ValueError):
        pass
    words = prop.split("_")
    names = [" ".join(w.capitalize() for w in words[i:]) for i in range(len(words))]
    names += ["Type", "Mode"]
    vals = [value]
    if isinstance(value, str):
        vals += [_MENU_NAMES.get(value, value), value.replace("_", " ").title(), value.title()]
    for nm in names:
        s = node.inputs.get(nm)
        if s is None or not hasattr(s, "default_value"):
            continue
        for v in vals:
            try:
                s.default_value = v
                return
            except Exception:
                pass
    print(f"[Hologram Dots FX] could not set {node.bl_idname}.{prop} = {value!r}")

class NodeBuilder:
    def __init__(self, tree):
        self.tree = tree
        self.nodes = tree.nodes
        self.links = tree.links
        self._col_y = {}

    def node(self, typ, x=0, **props):
        nd = self.nodes.new(typ)
        y = self._col_y.get(x, 0)
        nd.location = (x, y)
        self._col_y[x] = y - 180
        for k, v in props.items():
            set_option(nd, k, v)
        return nd

    def feed(self, socket, value):
        if value is None:
            return
        if isinstance(value, bpy.types.NodeSocket):
            self.links.new(value, socket)
        else:
            socket.default_value = value

    def math(self, op, a, b=None, c=None, x=0, clamp=False):
        nd = self.node('ShaderNodeMath', x, operation=op)
        nd.use_clamp = clamp
        for i, v in enumerate((a, b, c)):
            self.feed(nd.inputs[i], v)
        return nd.outputs[0]

    def vmath(self, op, a, b=None, c=None, scale=None, x=0):
        nd = self.node('ShaderNodeVectorMath', x, operation=op)
        self.feed(nd.inputs[0], a)
        self.feed(nd.inputs[1], b)
        self.feed(nd.inputs[2], c)
        if scale is not None:
            self.feed(sock(nd.inputs, "Scale"), scale)
        return nd.outputs[0]

    def sep(self, vec, x=0):
        nd = self.node('ShaderNodeSeparateXYZ', x)
        self.feed(nd.inputs[0], vec)
        return nd.outputs[0], nd.outputs[1], nd.outputs[2]

    def comb(self, vx, vy, vz, x=0):
        nd = self.node('ShaderNodeCombineXYZ', x)
        for i, v in enumerate((vx, vy, vz)):
            self.feed(nd.inputs[i], v)
        return nd.outputs[0]


def build_node_group():
    ng = bpy.data.node_groups.get(GN_NAME)
    if ng is not None and ng.get("hg_version") == GN_VERSION:
        return ng
    if ng is not None:
        ng.name = GN_NAME + "_old"
    ng = bpy.data.node_groups.new(GN_NAME, 'GeometryNodeTree')
    ng["hg_version"] = GN_VERSION
    try:
        ng.is_modifier = True
    except Exception:
        pass

    itf = ng.interface
    itf.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    for name, stype, default, mn, mx, desc, hidden in GN_INPUTS:
        s = itf.new_socket(name, in_out='INPUT', socket_type=stype)
        if default is not None:
            s.default_value = default
        if mn is not None:
            s.min_value = mn
        if mx is not None:
            s.max_value = mx
        try:
            s.description = desc
        except Exception:
            pass
        if hidden:
            try:
                s.hide_in_modifier = True
            except Exception:
                pass
    itf.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')

    nb = NodeBuilder(ng)
    gi = nb.node('NodeGroupInput', -1800)
    go = nb.node('NodeGroupOutput', 2600)

    def I(name):
        return sock(gi.outputs, input_id(ng, name) if name != "Geometry" else "Geometry")

    geo_in = sock(gi.outputs, "Geometry", 'GEOMETRY')

    # --- basic fields ---------------------------------------------------
    idx = nb.node('GeometryNodeInputIndex', -1600).outputs[0]
    pos = nb.node('GeometryNodeInputPosition', -1600).outputs[0]
    st = nb.node('GeometryNodeInputSceneTime', -1600)
    sec = sock(st.outputs, "Seconds")

    N = I("Point Count")
    block_len = nb.math('MULTIPLY', N, 3.0, x=-1400)          # pos + data + colour
    from_base = nb.math('MULTIPLY', I("From"), block_len, x=-1200)
    to_base = nb.math('MULTIPLY', I("To"), block_len, x=-1200)
    i_from_pos = nb.math('ADD', from_base, idx, x=-1000)
    i_to_pos = nb.math('ADD', to_base, idx, x=-1000)
    i_from_dat = nb.math('ADD', i_from_pos, N, x=-800)
    i_to_dat = nb.math('ADD', i_to_pos, N, x=-800)
    i_from_col = nb.math('ADD', i_from_dat, N, x=-600)
    i_to_col = nb.math('ADD', i_to_dat, N, x=-600)

    # --- carrier: the first N vertices -----------------------------------
    thr = nb.math('SUBTRACT', N, 0.5, x=-1000)
    sel = nb.math('GREATER_THAN', idx, thr, x=-800)
    dele = nb.node('GeometryNodeDeleteGeometry', -600, domain='POINT', mode='ALL')
    nb.feed(sock(dele.inputs, "Geometry"), geo_in)
    nb.feed(sock(dele.inputs, "Selection"), sel)
    carrier = sock(dele.outputs, "Geometry")

    def sample(index_socket):
        nd = nb.node('GeometryNodeSampleIndex', -600, data_type='FLOAT_VECTOR', domain='POINT')
        nb.feed(sock(nd.inputs, "Geometry"), geo_in)
        nb.feed(sock(nd.inputs, "Value", 'VECTOR'), pos)
        nb.feed(sock(nd.inputs, "Index"), index_socket)
        return sock(nd.outputs, "Value", 'VECTOR')

    pos_a = sample(i_from_pos)
    pos_b = sample(i_to_pos)
    dat_a = sample(i_from_dat)
    dat_b = sample(i_to_dat)
    col_a = sample(i_from_col)
    col_b = sample(i_to_col)

    # --- per-dot progress (stagger + sweep) ------------------------------
    rnd = nb.node('FunctionNodeRandomValue', -400, data_type='FLOAT')
    sock(rnd.inputs, "Seed").default_value = 17
    rand = sock(rnd.outputs, "Value", 'VALUE')

    _, _, hb = nb.sep(pos_b, x=-400)
    hb = nb.math('ADD', hb, 0.0, x=-200, clamp=True)
    diff = nb.math('SUBTRACT', hb, rand, x=-200)
    delay0 = nb.math('MULTIPLY_ADD', diff, I("Sweep"), rand, x=0)
    delay = nb.math('MULTIPLY', delay0, I("Stagger"), x=0)
    span = nb.math('ADD', I("Stagger"), 1.0, x=0)
    pv = nb.math('MULTIPLY', I("Progress"), span, x=200)
    delay_end = nb.math('ADD', delay, 1.0, x=200)
    mr = nb.node('ShaderNodeMapRange', 400, data_type='FLOAT', interpolation_type='SMOOTHSTEP',
                 clamp=True)
    nb.feed(mr.inputs[0], pv)
    nb.feed(mr.inputs[1], delay)
    nb.feed(mr.inputs[2], delay_end)
    mr.inputs[3].default_value = 0.0
    mr.inputs[4].default_value = 1.0
    p = mr.outputs[0]

    morph = nb.vmath('MULTIPLY_ADD', nb.vmath('SUBTRACT', pos_b, pos_a, x=200), p, pos_a, x=600)
    data = nb.vmath('MULTIPLY_ADD', nb.vmath('SUBTRACT', dat_b, dat_a, x=200), p, dat_a, x=600)
    colour = nb.vmath('MULTIPLY_ADD', nb.vmath('SUBTRACT', col_b, col_a, x=200), p, col_a, x=600)

    # --- scatter in the middle of the morph -------------------------------
    bump = nb.math('SINE', nb.math('MULTIPLY', p, math.pi, x=600), x=800)
    nz_s = nb.node('ShaderNodeTexNoise', 800, noise_dimensions='4D')
    nb.feed(sock(nz_s.inputs, "Vector"), nb.vmath('SCALE', morph, scale=3.0, x=600))
    nb.feed(sock(nz_s.inputs, "W"), nb.math('MULTIPLY', sec, 0.35, x=600))
    sock(nz_s.inputs, "Scale").default_value = 1.5
    sock(nz_s.inputs, "Detail").default_value = 1.0
    off_s = nb.vmath('SUBTRACT', sock(nz_s.outputs, "Color"), (0.5, 0.5, 0.5), x=1000)
    amt_s = nb.math('MULTIPLY', nb.math('MULTIPLY', bump, I("Scatter"), x=1000), 2.0, x=1000)
    off_s = nb.vmath('SCALE', off_s, scale=amt_s, x=1200)

    # --- turbulence ---------------------------------------------------------
    nz_t = nb.node('ShaderNodeTexNoise', 800, noise_dimensions='4D')
    nb.feed(sock(nz_t.inputs, "Vector"), nb.vmath('SCALE', morph, scale=6.0, x=600))
    nb.feed(sock(nz_t.inputs, "W"), nb.math('MULTIPLY', sec, I("Turbulence Speed"), x=600))
    sock(nz_t.inputs, "Scale").default_value = 2.0
    sock(nz_t.inputs, "Detail").default_value = 1.0
    off_t = nb.vmath('SUBTRACT', sock(nz_t.outputs, "Color"), (0.5, 0.5, 0.5), x=1000)
    off_t = nb.vmath('SCALE', off_t, scale=nb.math('MULTIPLY', I("Turbulence"), 2.0, x=1000), x=1200)

    # --- glitch slices -------------------------------------------------------
    _, _, mz = nb.sep(morph, x=800)
    band = nb.math('FLOOR', nb.math('MULTIPLY', mz, 30.0, x=1000), x=1200)
    step = nb.math('FLOOR', nb.math('MULTIPLY', sec, I("Glitch Rate"), x=1000), x=1200)
    wn = nb.node('ShaderNodeTexWhiteNoise', 1400, noise_dimensions='3D')
    nb.feed(sock(wn.inputs, "Vector"), nb.comb(band, step, 0.0, x=1200))
    gate = nb.math('GREATER_THAN', sock(wn.outputs, "Value"),
                   nb.math('SUBTRACT', 1.0, I("Glitch Chance"), x=1200), x=1600)
    gx, _, _ = nb.sep(sock(wn.outputs, "Color"), x=1600)
    gx = nb.math('SUBTRACT', gx, 0.5, x=1800)
    gx = nb.math('MULTIPLY', gx, nb.math('MULTIPLY', I("Glitch Amount"), 2.0, x=1600), x=1800)
    gx = nb.math('MULTIPLY', gx, gate, x=1800)
    off_g = nb.comb(gx, 0.0, 0.0, x=2000)

    local = nb.vmath('ADD', morph, off_s, x=1400)
    local = nb.vmath('ADD', local, off_t, x=1600)
    local = nb.vmath('ADD', local, off_g, x=2000)
    world = nb.vmath('SCALE', local, scale=I("Size"), x=2000)

    rot = nb.node('ShaderNodeVectorRotate', 2200, rotation_type='Z_AXIS')
    nb.feed(sock(rot.inputs, "Vector"), world)
    nb.feed(sock(rot.inputs, "Angle"), nb.math('MULTIPLY', sec, I("Spin Speed"), x=2000))
    rotated = sock(rot.outputs, "Vector")

    wave = nb.math('SINE', nb.math('MULTIPLY', nb.math('MULTIPLY', sec, I("Float Speed"), x=2000),
                                   2.0 * math.pi, x=2200), x=2200)
    zoff = nb.math('MULTIPLY_ADD', wave, I("Float Amount"), I("Height"), x=2400)
    final = nb.vmath('ADD', rotated, nb.comb(0.0, 0.0, zoff, x=2400), x=2400)

    # --- attributes for the material ----------------------------------------
    def store(geo, name, dtype, value, x):
        nd = nb.node('GeometryNodeStoreNamedAttribute', x, data_type=dtype, domain='POINT')
        nb.feed(sock(nd.inputs, "Geometry"), geo)
        sock(nd.inputs, "Name").default_value = name
        vtype = {'FLOAT_VECTOR': 'VECTOR', 'FLOAT_COLOR': 'RGBA'}.get(dtype, 'VALUE')
        nb.feed(sock(nd.inputs, "Value", vtype), value)
        return sock(nd.outputs, "Geometry")

    h_norm = nb.math('ADD', mz, 0.0, x=1000, clamp=True)
    g = store(carrier, "hg_data", 'FLOAT_VECTOR', data, 1400)
    g = store(g, "hg_color", 'FLOAT_COLOR', colour, 1500)
    g = store(g, "hg_h", 'FLOAT', h_norm, 1600)
    g = store(g, "hg_rand", 'FLOAT', rand, 1800)

    setp = nb.node('GeometryNodeSetPosition', 2600)
    nb.feed(sock(setp.inputs, "Geometry"), g)
    nb.feed(sock(setp.inputs, "Position"), final)

    # --- dots ------------------------------------------------------------------
    cube = nb.node('GeometryNodeMeshCube', 2600)
    sock(cube.inputs, "Size").default_value = (1.0, 1.0, 1.0)
    ico = nb.node('GeometryNodeMeshIcoSphere', 2600)
    sock(ico.inputs, "Radius").default_value = 0.5
    sock(ico.inputs, "Subdivisions").default_value = 1
    sw = nb.node('GeometryNodeSwitch', 2800, input_type='GEOMETRY')
    nb.feed(sock(sw.inputs, "Switch", 'BOOLEAN'), I("Pixel Cubes"))
    nb.feed(sock(sw.inputs, "False", 'GEOMETRY'), sock(ico.outputs, "Mesh"))
    nb.feed(sock(sw.inputs, "True", 'GEOMETRY'), sock(cube.outputs, "Mesh"))

    _, _, dsize = nb.sep(data, x=2600)
    scale = nb.math('MULTIPLY', nb.math('MULTIPLY', I("Dot Size"), I("Size"), x=2600), dsize, x=2800)

    iop = nb.node('GeometryNodeInstanceOnPoints', 3000)
    nb.feed(sock(iop.inputs, "Points"), sock(setp.outputs, "Geometry"))
    nb.feed(sock(iop.inputs, "Instance"), sock(sw.outputs, "Output", 'GEOMETRY'))
    nb.feed(sock(iop.inputs, "Scale"), scale)

    real = nb.node('GeometryNodeRealizeInstances', 3200)
    nb.feed(sock(real.inputs, "Geometry"), sock(iop.outputs, "Instances"))

    smat = nb.node('GeometryNodeSetMaterial', 3400)
    nb.feed(sock(smat.inputs, "Geometry"), sock(real.outputs, "Geometry"))
    nb.feed(sock(smat.inputs, "Material"), I("Material"))

    go.location = (3600, 0)
    nb.feed(sock(go.inputs, "Geometry", 'GEOMETRY'), sock(smat.outputs, "Geometry"))
    return ng


def build_material(name):
    mat = bpy.data.materials.new(name)
    try:
        mat.use_nodes = True
    except Exception:
        pass
    mat.diffuse_color = (0.2, 0.9, 1.0, 1.0)
    try:
        mat.use_backface_culling = False
    except Exception:
        pass
    nt = mat.node_tree
    nt.nodes.clear()
    nb = NodeBuilder(nt)

    def val(nm, v, label, x=-1400):
        nd = nb.node('ShaderNodeValue', x)
        nd.name = nd.label = nm
        nd.label = label
        nd.outputs[0].default_value = v
        return nd.outputs[0]

    def rgb(nm, c, label, x=-1400):
        nd = nb.node('ShaderNodeRGB', x)
        nd.name = nm
        nd.label = label
        nd.outputs[0].default_value = (c[0], c[1], c[2], 1.0)
        return nd.outputs[0]

    t_node = nb.node('ShaderNodeValue', -1600)
    t_node.name = "HG_Time"
    t_node.label = "Time (driver)"
    try:
        fc = t_node.outputs[0].driver_add("default_value")
        fc.driver.type = 'SCRIPTED'
        fc.driver.expression = "frame / 24"
    except Exception:
        pass
    t = t_node.outputs[0]

    glow = val("HG_Glow", 6.0, "Glow Strength")
    opac = val("HG_Opacity", 1.0, "Opacity")
    shade_amt = val("HG_Shading", 0.85, "Light Shading")
    det_amt = val("HG_Detail", 0.9, "Texture Detail")
    orig_amt = val("HG_Original", 0.45, "Original Colors")
    contrast = val("HG_Contrast", 1.6, "Detail Contrast")
    flick = val("HG_Flicker", 0.35, "Flicker")
    flick_spd = val("HG_FlickerSpeed", 4.0, "Flicker Speed")
    scan = val("HG_Scan", 0.25, "Scanlines")
    scan_den = val("HG_ScanDensity", 120.0, "Scanline Density")
    scan_spd = val("HG_ScanSpeed", 2.0, "Scanline Speed")
    white = val("HG_WhiteHot", 0.6, "White Highlights")
    col_a = rgb("HG_ColorBottom", (0.02, 0.45, 1.0), "Color Bottom")
    col_b = rgb("HG_ColorTop", (0.30, 1.0, 1.0), "Color Top")

    a_dat = nb.node('ShaderNodeAttribute', -1200, attribute_type='GEOMETRY', attribute_name="hg_data")
    a_h = nb.node('ShaderNodeAttribute', -1200, attribute_type='GEOMETRY', attribute_name="hg_h")
    a_r = nb.node('ShaderNodeAttribute', -1200, attribute_type='GEOMETRY', attribute_name="hg_rand")
    a_c = nb.node('ShaderNodeAttribute', -1200, attribute_type='GEOMETRY', attribute_name="hg_color")
    shade, luma, _ = nb.sep(sock(a_dat.outputs, "Vector"), x=-1000)
    h = sock(a_h.outputs, "Fac")
    rnd = sock(a_r.outputs, "Fac")
    src_col = sock(a_c.outputs, "Color")

    shade_t = nb.math('ADD', nb.math('MULTIPLY', nb.math('SUBTRACT', shade, 1.0, x=-800),
                                     shade_amt, x=-600), 1.0, x=-400)
    luma_c = nb.math('POWER', luma, contrast, x=-900)
    det_t = nb.math('ADD', nb.math('MULTIPLY', nb.math('SUBTRACT', luma_c, 1.0, x=-800),
                                   det_amt, x=-600), 1.0, x=-400)

    w = nb.math('MULTIPLY_ADD', t, flick_spd, nb.math('MULTIPLY', rnd, 100.0, x=-800), x=-600)
    nz = nb.node('ShaderNodeTexNoise', -400, noise_dimensions='1D')
    nb.feed(sock(nz.inputs, "W"), w)
    sock(nz.inputs, "Scale").default_value = 1.0
    sock(nz.inputs, "Detail").default_value = 0.0
    fl = nb.math('SUBTRACT', sock(nz.outputs, "Fac"), 0.5, x=-200)
    fl = nb.math('MULTIPLY', fl, 4.0, x=-200)
    fl = nb.math('MULTIPLY_ADD', fl, flick, 1.0, x=0)
    fl = nb.math('MAXIMUM', fl, 0.0, x=0)

    tc = nb.node('ShaderNodeTexCoord', -600)
    wv = nb.node('ShaderNodeTexWave', -400, wave_type='BANDS', bands_direction='Z')
    nb.feed(sock(wv.inputs, "Vector"), sock(tc.outputs, "Object"))
    nb.feed(sock(wv.inputs, "Scale"), scan_den)
    nb.feed(sock(wv.inputs, "Phase Offset"), nb.math('MULTIPLY', t, scan_spd, x=-600))
    sc = nb.math('MULTIPLY_ADD', nb.math('SUBTRACT', sock(wv.outputs, "Fac"), 1.0, x=-200),
                 scan, 1.0, x=0)

    strength = nb.math('MULTIPLY', glow, shade_t, x=200)
    strength = nb.math('MULTIPLY', strength, det_t, x=200)
    strength = nb.math('MULTIPLY', strength, fl, x=400)
    strength = nb.math('MULTIPLY', strength, sc, x=400)

    def mix_rgb(fac, a, b, x):
        nd = nb.node('ShaderNodeMix', x, data_type='RGBA')
        nb.feed(sock(nd.inputs, "Factor_Float"), fac)
        nb.feed(sock(nd.inputs, "A_Color"), a)
        nb.feed(sock(nd.inputs, "B_Color"), b)
        return sock(nd.outputs, "Result_Color")

    col = mix_rgb(h, col_a, col_b, 200)
    col = mix_rgb(orig_amt, col, src_col, 300)            # real texture colours
    hot = nb.math('SUBTRACT', nb.math('MULTIPLY', shade, luma_c, x=0), 0.55, x=200)
    hot = nb.math('MULTIPLY', nb.math('MULTIPLY', hot, 2.2, x=400), white, x=400, clamp=True)
    col = mix_rgb(hot, col, (1.0, 1.0, 1.0, 1.0), 600)

    em = nb.node('ShaderNodeEmission', 800)
    nb.feed(sock(em.inputs, "Color"), col)
    nb.feed(sock(em.inputs, "Strength"), strength)
    tr = nb.node('ShaderNodeBsdfTransparent', 800)
    ms = nb.node('ShaderNodeMixShader', 1000)
    nb.feed(ms.inputs[0], opac)
    nb.feed(ms.inputs[1], tr.outputs[0])
    nb.feed(ms.inputs[2], em.outputs[0])
    out = nb.node('ShaderNodeOutputMaterial', 1200)
    nb.feed(sock(out.inputs, "Surface"), ms.outputs[0])
    return mat


# --------------------------------------------------------------------------
#  Sampling: models & images  ->  normalized dot positions
# --------------------------------------------------------------------------

def _image_array(img, max_dim=1024):
    """Return image pixels as a (h, w, 4) float32 array, downscaled if large."""
    w, h = img.size[:]
    if w == 0 or h == 0:
        try:
            img.reload()
        except Exception:
            pass
        w, h = img.size[:]
    if w == 0 or h == 0:
        raise RuntimeError(f"Image '{img.name}' has no pixels (file missing?)")
    src, tmp = img, None
    if max(w, h) > max_dim:
        try:
            tmp = img.copy()
            f = max_dim / float(max(w, h))
            tmp.scale(max(1, int(w * f)), max(1, int(h * f)))
            src = tmp
        except Exception:
            src, tmp = img, None
    sw, sh = src.size[:]
    px = np.empty(sw * sh * 4, dtype=np.float32)
    src.pixels.foreach_get(px)
    if tmp is not None:
        bpy.data.images.remove(tmp)
    return px.reshape(sh, sw, 4)


def srgb_to_linear(c):
    c = np.clip(c, 0.0, None)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _material_source(mat, images):
    """(texture id or -1, constant linear RGB) for a material's base colour."""
    white = np.ones(3)
    if mat is None:
        return -1, white
    const = np.array(mat.diffuse_color[:3], dtype=np.float64)
    nt = mat.node_tree if getattr(mat, "use_nodes", True) else None
    if nt is None:
        return -1, const
    starts = []
    for n in nt.nodes:
        if n.type == 'BSDF_PRINCIPLED':
            s = n.inputs.get("Base Color")
            if s is not None:
                starts.append(s)
    img = None
    seen = set()
    queue = list(starts)
    while queue and img is None:
        s = queue.pop(0)
        for lk in s.links:
            fn = lk.from_node
            if fn.name in seen:
                continue
            seen.add(fn.name)
            if fn.type == 'TEX_IMAGE' and fn.image is not None:
                img = fn.image
                break
            queue.extend(fn.inputs)
    if img is None:
        for n in nt.nodes:
            if n.type == 'TEX_IMAGE' and n.image is not None:
                img = n.image
                break
    if img is not None:
        try:
            arr = _image_array(img, 512)[..., :3].astype(np.float64)
            if not getattr(img, "is_float", False):
                arr = srgb_to_linear(arr)
            images.append(arr)
            return len(images) - 1, white
        except Exception:
            pass
    if starts and not starts[0].is_linked:
        const = np.array(starts[0].default_value[:3], dtype=np.float64)
    return -1, const


def _gather_triangles(objs, depsgraph):
    tris_l, uv_l, tex_l, const_l = [], [], [], []
    images, mat_cache = [], {}
    for ob in objs:
        if ob.type not in {'MESH', 'CURVE', 'SURFACE', 'META', 'FONT'}:
            continue
        try:
            ob_eval = ob.evaluated_get(depsgraph)
        except Exception:
            ob_eval = ob
        try:
            me = ob_eval.to_mesh()
        except Exception:
            continue
        if me is None:
            continue
        try:
            me.calc_loop_triangles()
            nt, nv = len(me.loop_triangles), len(me.vertices)
            if nt == 0:
                continue
            co = np.empty(nv * 3, dtype=np.float32)
            me.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3).astype(np.float64)
            m = np.array(ob_eval.matrix_world, dtype=np.float64)
            co = co @ m[:3, :3].T + m[:3, 3]
            tv = np.empty(nt * 3, dtype=np.int32)
            me.loop_triangles.foreach_get("vertices", tv)
            tl = np.empty(nt * 3, dtype=np.int32)
            me.loop_triangles.foreach_get("loops", tl)
            mi = np.empty(nt, dtype=np.int32)
            me.loop_triangles.foreach_get("material_index", mi)
            tris = co[tv].reshape(nt, 3, 3)

            uvl = me.uv_layers.active
            if uvl is not None and len(me.loops):
                uvd = np.empty(len(me.loops) * 2, dtype=np.float32)
                uvl.data.foreach_get("uv", uvd)
                tuv = uvd.reshape(-1, 2)[tl].reshape(nt, 3, 2)
            else:
                tuv = np.zeros((nt, 3, 2), dtype=np.float32)

            tex = np.full(nt, -1, dtype=np.int32)
            const = np.ones((nt, 3), dtype=np.float64)
            mats = [slot.material for slot in ob_eval.material_slots]
            for k, mat in enumerate(mats):
                key = mat.name if mat else None
                if key not in mat_cache:
                    mat_cache[key] = _material_source(mat, images)
                tid, cl = mat_cache[key]
                sel = mi == k
                tex[sel] = tid if uvl is not None else -1
                const[sel] = cl
            tris_l.append(tris)
            uv_l.append(tuv)
            tex_l.append(tex)
            const_l.append(const)
        finally:
            ob_eval.to_mesh_clear()
    if not tris_l:
        return None
    return (np.concatenate(tris_l), np.concatenate(uv_l), np.concatenate(tex_l),
            np.concatenate(const_l), images)


def _normalize_tris(tris):
    v = tris.reshape(-1, 3)
    mn, mx = v.min(0), v.max(0)
    dims = mx - mn
    s = 1.0 / max(float(dims.max()), 1e-9)
    offset = np.array([(mn[0] + mx[0]) * 0.5, (mn[1] + mx[1]) * 0.5, mn[2]])
    return (tris - offset) * s


def _barycentric(p, tri):
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    v0, v1, v2 = b - a, c - a, p - a
    d00 = (v0 * v0).sum(1)
    d01 = (v0 * v1).sum(1)
    d11 = (v1 * v1).sum(1)
    d20 = (v2 * v0).sum(1)
    d21 = (v2 * v1).sum(1)
    den = d00 * d11 - d01 * d01
    den = np.where(np.abs(den) < 1e-20, 1e-20, den)
    v = (d11 * d20 - d01 * d21) / den
    w = (d00 * d21 - d01 * d20) / den
    return np.clip(np.stack([1.0 - v - w, v, w], 1), 0.0, 1.0)


def _sample_surface(tris, n, rng):
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    cr = np.cross(b - a, c - a)
    ar = np.linalg.norm(cr, axis=1)
    total = ar.sum()
    if total <= 0:
        raise RuntimeError("Model has no surface area")
    tid = rng.choice(len(tris), size=n, p=ar / total)
    r1 = np.sqrt(rng.random(n))
    r2 = rng.random(n)
    bary = np.stack([1.0 - r1, r1 * (1.0 - r2), r1 * r2], 1)
    pts = np.einsum('ij,ijk->ik', bary, tris[tid])
    nrm = cr[tid] / np.maximum(ar[tid], 1e-12)[:, None]
    return pts, nrm, tid, bary


def _sample_grid(tris, n, both_sides):
    """Shoot a regular grid of rays from the front (and back): the 'projected
    grid' look of the reference video."""
    t = len(tris)
    flat = tris.reshape(-1, 3)
    bvh = BVHTree.FromPolygons(flat.tolist(), np.arange(t * 3).reshape(t, 3).tolist(),
                               all_triangles=True)
    mn, mx = flat.min(0), flat.max(0)
    span_x = max(float(mx[0] - mn[0]), 1e-6)
    span_z = max(float(mx[2] - mn[2]), 1e-6)
    dist = float(mx[1] - mn[1]) + 4.0
    sides = [(1.0, float(mn[1]) - 1.0)]
    if both_sides:
        sides.append((-1.0, float(mx[1]) + 1.0))
    per_side = n / len(sides)

    pts, nrms, tids = [], [], []
    for dy, y0 in sides:
        d = Vector((0.0, dy, 0.0))
        k, hits = 40, 0
        for i in range(k):
            x = float(mn[0]) + (i + 0.5) / k * span_x
            for j in range(k):
                z = float(mn[2]) + (j + 0.5) / k * span_z
                if bvh.ray_cast(Vector((x, y0, z)), d, dist)[0] is not None:
                    hits += 1
        cov = max(hits / float(k * k), 0.01)
        spacing = math.sqrt(span_x * span_z * cov / per_side)
        gx = max(2, int(math.ceil(span_x / spacing)))
        gz = max(2, int(math.ceil(span_z / spacing)))
        while gx * gz > 3_000_000:
            gx, gz = int(gx * 0.8), int(gz * 0.8)
        xs = (float(mn[0]) + (np.arange(gx) + 0.5) * (span_x / gx)).tolist()
        zs = (float(mn[2]) + (np.arange(gz) + 0.5) * (span_z / gz)).tolist()
        for z in zs:
            for x in xs:
                loc, nor, ti, _ = bvh.ray_cast(Vector((x, y0, z)), d, dist)
                if loc is None:
                    continue
                if nor.y * dy > 0.0:
                    nor = -nor
                pts.append(loc[:])
                nrms.append(nor[:])
                tids.append(ti)
    if not pts:
        raise RuntimeError("No dots hit the model (is it empty?)")
    pts = np.array(pts, dtype=np.float64)
    nrms = np.array(nrms, dtype=np.float64)
    tids = np.array(tids, dtype=np.int64)
    bary = _barycentric(pts, tris[tids])
    return pts, nrms, tids, bary


def _color_at(tids, bary, tex, const, tuv, images):
    """Linear RGB of the surface (texture or base colour) at every dot."""
    out = const[tids].astype(np.float64)
    ids = tex[tids]
    for t in np.unique(ids):
        if t < 0:
            continue
        m = ids == t
        uv = np.einsum('ij,ijk->ik', bary[m], tuv[tids[m]])
        arr = images[t]
        h, w = arr.shape[:2]
        x = ((uv[:, 0] % 1.0) * (w - 1)).astype(np.int64)
        y = ((uv[:, 1] % 1.0) * (h - 1)).astype(np.int64)
        out[m] = arr[y, x, :3]
    return out


def sample_objects(objs, depsgraph, n, mode, rng):
    got = _gather_triangles(objs, depsgraph)
    if got is None:
        raise RuntimeError("No mesh geometry found in the selected / imported objects")
    tris, tuv, tex, const, images = got
    tris = _normalize_tris(tris)
    if mode == 'SURFACE':
        pts, nrm, tids, bary = _sample_surface(tris, n, rng)
    else:
        pts, nrm, tids, bary = _sample_grid(tris, n, mode == 'GRID_BOTH')
    sh = np.clip(0.5 + 0.5 * (nrm @ LIGHT_DIR), 0.0, 1.0) ** 2
    shade = 0.06 + 0.94 * sh
    rgb = _color_at(tids, bary, tex, const, tuv, images)
    return pts, shade, rgb


def sample_image(img, n, threshold, invert, relief):
    arr = _image_array(img, 1024)
    h, w = arr.shape[:2]
    rgb_all = np.clip(arr[..., :3].astype(np.float64), 0.0, None)
    if not getattr(img, "is_float", False):
        rgb_all = srgb_to_linear(rgb_all)
    lum = np.clip(arr[..., :3].astype(np.float64) @ LUMA, 0.0, None)
    if lum.max() > 1.0:
        lum = lum / lum.max()
    alpha = arr[..., 3]
    if invert:
        lum = 1.0 - lum
    has_alpha = float(alpha.min()) < 0.98
    mask = lum > threshold
    if has_alpha:
        mask &= alpha > 0.5
    cov = float(mask.mean())
    if cov <= 0.0:
        raise RuntimeError("Image has no visible pixels (try a lower threshold or Invert)")
    aspect = w / float(h)
    gy = max(2, int(round(math.sqrt(n / (cov * aspect)))))
    gx = max(2, int(round(gy * aspect)))
    xs = (np.arange(gx) + 0.5) / gx
    ys = (np.arange(gy) + 0.5) / gy
    px = np.clip((xs * w).astype(np.int64), 0, w - 1)
    py = np.clip((ys * h).astype(np.int64), 0, h - 1)
    sub_m = mask[np.ix_(py, px)]
    sub_l = lum[np.ix_(py, px)]
    sub_c = rgb_all[np.ix_(py, px)]
    jj, ii = np.nonzero(sub_m)
    if len(jj) == 0:
        raise RuntimeError("Image has no visible pixels")
    big_w, big_h = (1.0, 1.0 / aspect) if aspect >= 1.0 else (aspect, 1.0)
    l = sub_l[jj, ii]
    rgb = sub_c[jj, ii]
    if invert:
        rgb = np.clip(1.0 - rgb, 0.0, 1.0)
    pts = np.stack([(xs[ii] - 0.5) * big_w, -relief * l, ys[jj] * big_h], 1)
    # crop to the visible content: centred, standing on z = 0, largest side = 1
    mn, mx = pts.min(0), pts.max(0)
    pts[:, 0] -= (mn[0] + mx[0]) * 0.5
    pts[:, 2] -= mn[2]
    ext = max(float(mx[0] - mn[0]), float(mx[2] - mn[2]), 1e-6)
    pts[:, 0] /= ext
    pts[:, 2] /= ext
    shade = np.ones(len(l))
    return pts, shade, rgb


def finalize(pts, shade, rgb, n, order, scale, rng):
    """Pick exactly n dots and build their data:
       D = (light shade, texture brightness, dot size)
       C = texture hue (brightest channel = 1; brightness lives in D)."""
    m = len(pts)
    if m == 0:
        raise RuntimeError("No dots")
    rgb = np.clip(np.asarray(rgb, dtype=np.float64).reshape(m, 3), 0.0, None)
    lum_lin = rgb @ LUMA
    lum = np.power(lum_lin, 1.0 / 2.2)                    # perceptual brightness
    ref = np.percentile(lum, 98) if m > 10 else lum.max()
    lum = 0.10 + 0.90 * np.clip(lum / max(ref, 1e-4), 0.0, 1.0)
    hue = rgb / np.maximum(rgb.max(1, keepdims=True), 1e-6)
    wgt = np.clip(lum_lin / 0.02, 0.0, 1.0)[:, None]      # near-black pixels -> neutral
    hue = hue * wgt + (1.0 - wgt)
    if m >= n:
        idx = np.sort(rng.choice(m, n, replace=False))
    else:
        idx = np.concatenate([np.arange(m), rng.choice(m, n - m, replace=True)])
    p = pts[idx] * scale
    d = np.stack([np.asarray(shade)[idx], lum[idx], np.ones(n)], 1)
    c = hue[idx]
    if order == 'HEIGHT':
        o = np.lexsort((p[:, 0], p[:, 2]))
    else:
        o = rng.permutation(n)
    return p[o].astype(np.float32), d[o].astype(np.float32), c[o].astype(np.float32)


def cloud_block(n, rng):
    r = 0.6 * np.sqrt(rng.random(n))
    th = rng.random(n) * 2.0 * math.pi
    z = rng.uniform(-0.1, 1.15, n)
    p = np.stack([r * np.cos(th), r * np.sin(th), z], 1)
    d = np.tile(np.array([0.5, 0.6, 0.55]), (n, 1))
    c = np.tile(np.array([0.35, 0.85, 1.0]), (n, 1))
    return np.stack([p, d, c]).astype(np.float32)        # (3, n, 3)


# --------------------------------------------------------------------------
#  Hologram mesh = blocks of points
#  layout:  block b -> [ N positions ][ N data (shade, brightness, size) ][ N colours ]
#  block 0 = floating cloud, block i = shape i
# --------------------------------------------------------------------------

LAYERS = 3


def read_blocks(obj, n, count):
    me = obj.data
    nv = len(me.vertices)
    if n <= 0 or nv != count * LAYERS * n:
        return None
    co = np.empty(nv * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    return co.reshape(count, LAYERS, n, 3)


def write_blocks(obj, blocks, n):
    me = obj.data
    flat = np.ascontiguousarray(blocks.reshape(-1, 3), dtype=np.float32)
    me.clear_geometry()
    me.vertices.add(len(flat))
    me.vertices.foreach_set("co", flat.ravel())
    # a colour attribute with the same name as the one geometry nodes writes,
    # so Solid view > Color: Attribute shows the texture colours too
    try:
        if me.color_attributes.get("hg_color") is None:
            me.color_attributes.new("hg_color", 'FLOAT_COLOR', 'POINT')
        me.color_attributes.active_color = me.color_attributes["hg_color"]
    except Exception:
        pass
    me.update()
    set_input(obj, "Point Count", n)
    refresh(obj)


def sources_root(scene):
    root = bpy.data.collections.get(SOURCES_ROOT)
    if root is None:
        root = bpy.data.collections.new(SOURCES_ROOT)
    if root.name not in scene.collection.children:
        try:
            scene.collection.children.link(root)
        except Exception:
            pass
    root.hide_viewport = True
    root.hide_render = True
    return root


def move_to_source_collection(scene, holo, objs, label):
    root = sources_root(scene)
    col = bpy.data.collections.new(f"HG {holo.name} - {label}")
    root.children.link(col)
    for o in objs:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col.objects.link(o)
    return col


def sample_item(item, depsgraph, s):
    rng = np.random.default_rng(item.seed)
    n = s.point_count
    if item.kind == 'IMAGE':
        if item.image is None:
            raise RuntimeError(f"'{item.name}': image is missing")
        pts, sh, lu = sample_image(item.image, n, item.threshold, item.invert, item.relief)
    else:
        if item.collection is None:
            raise RuntimeError(f"'{item.name}': source objects are missing")
        pts, sh, lu = sample_objects(list(item.collection.all_objects), depsgraph, n,
                                     s.sampling, rng)
    p, d, c = finalize(pts, sh, lu, n, s.point_order, item.scale, rng)
    return np.stack([p, d, c])


def is_outdated(obj):
    mod = get_mod(obj)
    if mod is None or mod.node_group is None:
        return True
    if mod.node_group.get("hg_version") != GN_VERSION:
        return True
    mat = obj.hg.material
    return mat is None or mat.node_tree is None or mat.node_tree.nodes.get("HG_Original") is None


def upgrade_hologram(obj):
    """Move a hologram made by an older version of the add-on to the current
    node setup and material (keeps the user's slider values)."""
    if not is_outdated(obj):
        return False
    mod = get_mod(obj)
    if mod is None:
        mod = obj.modifiers.new(MOD_NAME, 'NODES')
    keep = {}
    if mod.node_group is not None:
        for name, *_ in GN_INPUTS:
            if name not in ("Material", "Point Count", "Turbulence"):
                v = get_input(obj, name)
                if v is not None:
                    keep[name] = v
    mod.node_group = build_node_group()
    for name, v in keep.items():
        try:
            set_input(obj, name, v)
        except Exception:
            pass
    old = obj.hg.material
    if old is None or old.node_tree is None or old.node_tree.nodes.get("HG_Original") is None:
        new = build_material(f"HG {obj.name}")
        if old is not None and old.node_tree is not None:
            for nd in old.node_tree.nodes:
                if nd.name in ("HG_Time", "HG_Detail") or not nd.name.startswith("HG_"):
                    continue
                tgt = new.node_tree.nodes.get(nd.name)
                if tgt is not None and nd.type in {'VALUE', 'RGB'}:
                    try:
                        tgt.outputs[0].default_value = nd.outputs[0].default_value
                    except Exception:
                        pass
        obj.hg.material = new
    set_input(obj, "Material", obj.hg.material)
    return True


def rebuild_all(context, holo, report=None):
    upgrade_hologram(holo)
    s = holo.hg
    n = s.point_count
    root = bpy.data.collections.get(SOURCES_ROOT)
    was_hidden = None
    if root is not None:
        was_hidden = root.hide_viewport
        root.hide_viewport = False
    blocks = [cloud_block(n, np.random.default_rng(s.seed))]
    try:
        context.view_layer.update()
        dg = context.evaluated_depsgraph_get()
        for item in s.shapes:
            try:
                blocks.append(sample_item(item, dg, s))
            except Exception as ex:      # keep going, use a cloud for this slot
                if report:
                    report({'WARNING'}, f"{item.name}: {ex}")
                blocks.append(cloud_block(n, np.random.default_rng(item.seed)))
    finally:
        if root is not None:
            root.hide_viewport = was_hidden
    write_blocks(holo, np.stack(blocks), n)
    s.dirty = False
    s.built_count = n


def append_shape(context, holo, item_kind, name, objs=None, image=None, imported=False):
    """Sample a new shape, store it as a new block and add it to the list."""
    s = holo.hg
    n = s.point_count
    k_before = len(s.shapes)
    old_blocks = read_blocks(holo, n, k_before + 1)

    item = s.shapes.add()
    item.name = name
    item.kind = item_kind
    item.seed = new_seed()
    item.hold = s.default_hold
    item.imported = imported
    if item_kind == 'IMAGE':
        item.image = image
    try:
        if item_kind == 'MESH':
            context.view_layer.update()
            dg = context.evaluated_depsgraph_get()
            rng = np.random.default_rng(item.seed)
            pts, sh, lu = sample_objects(objs, dg, n, s.sampling, rng)
            p, d, c = finalize(pts, sh, lu, n, s.point_order, item.scale, rng)
            block = np.stack([p, d, c])
            item.collection = move_to_source_collection(context.scene, holo, objs, name)
        else:
            block = sample_item(item, None, s)
    except Exception:
        s.shapes.remove(len(s.shapes) - 1)
        raise

    if old_blocks is None or s.dirty or s.built_count != n:
        rebuild_all(context, holo)
    else:
        write_blocks(holo, np.concatenate([old_blocks, block[None]], 0), n)
    s.active_index = len(s.shapes) - 1
    return item


def set_state(obj, block):
    set_input(obj, "From", block)
    set_input(obj, "To", block)
    set_input(obj, "Progress", 1.0)
    obj.hg.current = block
    refresh(obj)


def import_model(path):
    ext = os.path.splitext(path)[1].lower()
    before = set(bpy.data.objects)
    if ext in {".glb", ".gltf"}:
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".obj":
        if hasattr(bpy.ops.wm, "obj_import"):
            bpy.ops.wm.obj_import(filepath=path)
        else:
            bpy.ops.import_scene.obj(filepath=path)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext == ".stl":
        if hasattr(bpy.ops.wm, "stl_import"):
            bpy.ops.wm.stl_import(filepath=path)
        else:
            bpy.ops.import_mesh.stl(filepath=path)
    elif ext == ".ply":
        if hasattr(bpy.ops.wm, "ply_import"):
            bpy.ops.wm.ply_import(filepath=path)
        else:
            bpy.ops.import_mesh.ply(filepath=path)
    else:
        raise RuntimeError(f"Unsupported file type: {ext}")
    return [o for o in bpy.data.objects if o not in before]


# --------------------------------------------------------------------------
#  Animation helpers
# --------------------------------------------------------------------------

def key_input(obj, name, value, frame, interp):
    path = input_path(obj, name)
    if path is None:
        return
    set_input(obj, name, value)
    prefs = bpy.context.preferences.edit
    old = prefs.keyframe_new_interpolation_type
    try:
        prefs.keyframe_new_interpolation_type = interp
        try:
            obj.keyframe_insert(data_path=path, frame=frame)
        except Exception:
            mod = get_mod(obj)
            item = _input_item(mod, input_id(mod.node_group, name)) if mod else None
            if item is None:
                raise
            item.keyframe_insert("value", frame=frame)
    finally:
        prefs.keyframe_new_interpolation_type = old


def _fcurve_collections(obj):
    ad = obj.animation_data
    if ad is None or ad.action is None:
        return []
    act = ad.action
    colls = []
    try:
        colls.append(act.fcurves)           # Blender < 5.0
    except Exception:
        pass
    for layer in getattr(act, "layers", []):  # layered actions (4.4+ / 5.x)
        for strip in layer.strips:
            for cb in getattr(strip, "channelbags", []):
                colls.append(cb.fcurves)
    return colls


def morph_paths(obj):
    return {p for p in (input_path(obj, "From"), input_path(obj, "To"),
                        input_path(obj, "Progress")) if p}


def has_morph_animation(obj):
    paths = morph_paths(obj)
    for coll in _fcurve_collections(obj):
        for fc in coll:
            if fc.data_path in paths:
                return True
    return False


def clear_morph_animation(obj):
    paths = morph_paths(obj)
    removed = 0
    for coll in _fcurve_collections(obj):
        for fc in [f for f in coll if f.data_path in paths]:
            try:
                coll.remove(fc)
                removed += 1
            except Exception:
                pass
    return removed


def key_transition(obj, frm, to, f0, frames):
    key_input(obj, "From", frm, f0, 'CONSTANT')
    key_input(obj, "To", to, f0, 'CONSTANT')
    key_input(obj, "Progress", 0.0, f0, 'LINEAR')
    key_input(obj, "Progress", 1.0, f0 + frames, 'CONSTANT')


# --------------------------------------------------------------------------
#  Properties
# --------------------------------------------------------------------------

def _mark_dirty(self, context):
    obj = self.id_data
    if isinstance(obj, bpy.types.Object):
        obj.hg.dirty = True


class HG_ShapeItem(PropertyGroup):
    name: StringProperty(name="Name", default="Shape")
    kind: EnumProperty(name="Type", items=[('MESH', "Model", ""), ('IMAGE', "Image", "")])
    collection: PointerProperty(name="Source", type=bpy.types.Collection)
    image: PointerProperty(name="Image", type=bpy.types.Image)
    imported: BoolProperty(default=False)
    seed: IntProperty(default=1)
    hold: IntProperty(name="Hold (frames)", default=72, min=1,
                      description="How long this shape stays on screen in the baked sequence")
    scale: FloatProperty(name="Scale", default=1.0, min=0.01, max=100.0, update=_mark_dirty,
                         description="Size of this shape relative to the hologram size")
    threshold: FloatProperty(name="Threshold", default=0.05, min=0.0, max=1.0, update=_mark_dirty,
                             description="Pixels darker than this get no dot")
    invert: BoolProperty(name="Invert", default=False, update=_mark_dirty,
                         description="Use dark pixels instead of bright ones")
    relief: FloatProperty(name="Relief Depth", default=0.04, min=0.0, max=1.0, update=_mark_dirty,
                          description="Push bright pixels towards the viewer for a 3D relief")


class HG_Settings(PropertyGroup):
    is_hologram: BoolProperty(default=False)
    shapes: CollectionProperty(type=HG_ShapeItem)
    active_index: IntProperty(default=0)
    current: IntProperty(default=0)
    material: PointerProperty(type=bpy.types.Material)
    seed: IntProperty(default=1)
    dirty: BoolProperty(default=False)
    built_count: IntProperty(default=0)

    point_count: IntProperty(name="Dots", default=40000, min=500, max=2_000_000, update=_mark_dirty,
                             description="Number of dots in every shape")
    sampling: EnumProperty(
        name="Dot Layout", update=_mark_dirty,
        items=[('GRID_FRONT', "Front Grid (video look)",
                "Dots in a regular grid projected from the front, like the reference video"),
               ('GRID_BOTH', "Front + Back Grid", "Grid projected from the front and the back"),
               ('SURFACE', "Full Surface 360",
                "Dots spread over the whole surface - best when the hologram spins")],
        default='GRID_FRONT')
    point_order: EnumProperty(
        name="Morph Style", update=_mark_dirty,
        items=[('RANDOM', "Swirl", "Every dot flies to a random place in the next shape"),
               ('HEIGHT', "Layered", "Bottom dots go to the bottom, top to the top")],
        default='RANDOM')

    live_duration: FloatProperty(name="Live Morph (sec)", default=2.0, min=0.1, max=30.0)
    record: BoolProperty(name="Record Keys", default=False,
                         description="Next/Prev insert keyframes at the current frame "
                                     "instead of a live preview")
    transition_frames: IntProperty(name="Morph (frames)", default=60, min=1)
    default_hold: IntProperty(name="Default Hold (frames)", default=72, min=1)
    intro: BoolProperty(name="Start from Cloud", default=True)
    loop: BoolProperty(name="Loop to First", default=False)
    outro: BoolProperty(name="End in Cloud", default=False)
    from_current_frame: BoolProperty(name="Start at Current Frame", default=False)


# --------------------------------------------------------------------------
#  Operators
# --------------------------------------------------------------------------

def _holo_from_context(context):
    obj = context.active_object
    return obj if is_holo(obj) else None


class HG_OT_create(Operator):
    bl_idname = "hg.create_hologram"
    bl_label = "Create Hologram"
    bl_description = ("Create a hologram at the 3D cursor. Selected objects (if any) "
                      "become its first shape")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        ensure_object_mode(context)
        sel = [o for o in context.selected_objects
               if not o.hg.is_hologram and o.type in {'MESH', 'CURVE', 'SURFACE', 'META', 'FONT', 'EMPTY'}]

        me = bpy.data.meshes.new("Hologram")
        obj = bpy.data.objects.new("Hologram", me)
        (context.collection or context.scene.collection).objects.link(obj)
        obj.location = context.scene.cursor.location
        try:
            obj.visible_shadow = False
        except Exception:
            pass
        s = obj.hg
        mat = None
        try:
            s.is_hologram = True
            s.seed = new_seed()
            mat = build_material(f"HG {obj.name}")
            s.material = mat
            mod = obj.modifiers.new(MOD_NAME, 'NODES')
            mod.node_group = build_node_group()
            set_input(obj, "Material", mat)
            n = s.point_count
            write_blocks(obj, cloud_block(n, np.random.default_rng(s.seed))[None], n)
            s.built_count = n
            set_state(obj, 0)
        except Exception as ex:
            import traceback
            traceback.print_exc()
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.meshes.remove(me)
            if mat is not None:
                bpy.data.materials.remove(mat)
            self.report({'ERROR'}, f"Hologram Dots FX (Blender {bpy.app.version_string}): {ex}")
            return {'CANCELLED'}
        make_active(context, obj)

        if sel:
            objs = list(dict.fromkeys(sel + [c for o in sel for c in o.children_recursive]))
            try:
                append_shape(context, obj, 'MESH', sel[0].name, objs=objs)
                make_active(context, obj)
                bpy.ops.hg.morph('INVOKE_DEFAULT', mode='INDEX', index=0)
            except Exception as ex:
                self.report({'WARNING'}, f"Could not use the selection: {ex}")
        return {'FINISHED'}


class HG_OT_add_selected(Operator):
    bl_idname = "hg.add_selected"
    bl_label = "Add Selected Objects"
    bl_description = ("Turn the selected objects into a new shape. Select the model(s), "
                      "then Ctrl+click the hologram so it is the active object")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _holo_from_context(context) is not None

    def execute(self, context):
        ensure_object_mode(context)
        holo = _holo_from_context(context)
        sel = [o for o in context.selected_objects if o != holo and not o.hg.is_hologram]
        if not sel:
            self.report({'ERROR'}, "Select a model first, then Ctrl+click the hologram (active)")
            return {'CANCELLED'}
        objs = list(dict.fromkeys(sel + [c for o in sel for c in o.children_recursive]))
        try:
            append_shape(context, holo, 'MESH', sel[0].name, objs=objs)
        except Exception as ex:
            self.report({'ERROR'}, str(ex))
            return {'CANCELLED'}
        make_active(context, holo)
        return {'FINISHED'}


class HG_OT_import(Operator, ImportHelper):
    bl_idname = "hg.import_files"
    bl_label = "Add Models / Images"
    bl_description = "Import GLB/GLTF/OBJ/FBX/STL/PLY models or images - each file becomes a shape"
    bl_options = {'REGISTER', 'UNDO'}

    filter_glob: StringProperty(
        default="*.glb;*.gltf;*.obj;*.fbx;*.stl;*.ply;*.png;*.jpg;*.jpeg;*.webp;*.bmp;"
                "*.tga;*.tif;*.tiff;*.exr;*.hdr",
        options={'HIDDEN'})
    files: CollectionProperty(type=bpy.types.OperatorFileListElement,
                              options={'HIDDEN', 'SKIP_SAVE'})
    directory: StringProperty(subtype='DIR_PATH', options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return _holo_from_context(context) is not None

    def execute(self, context):
        ensure_object_mode(context)
        holo = _holo_from_context(context)
        holo_name = holo.name
        paths = [os.path.join(self.directory, f.name) for f in self.files if f.name]
        if not paths:
            paths = [self.filepath]
        added = 0
        for path in paths:
            holo = bpy.data.objects[holo_name]
            ext = os.path.splitext(path)[1].lower()
            label = os.path.splitext(os.path.basename(path))[0]
            try:
                if ext in IMAGE_EXT:
                    img = bpy.data.images.load(path, check_existing=True)
                    append_shape(context, holo, 'IMAGE', label, image=img)
                elif ext in MODEL_EXT:
                    new_objs = import_model(path)
                    if not new_objs:
                        raise RuntimeError("nothing was imported")
                    try:
                        append_shape(context, holo, 'MESH', label, objs=new_objs, imported=True)
                    except Exception:
                        for o in new_objs:
                            bpy.data.objects.remove(o, do_unlink=True)
                        raise
                else:
                    raise RuntimeError(f"unsupported file type {ext}")
                added += 1
            except Exception as ex:
                self.report({'WARNING'}, f"{os.path.basename(path)}: {ex}")
        holo = bpy.data.objects[holo_name]
        make_active(context, holo)
        if added == 0:
            return {'CANCELLED'}
        self.report({'INFO'}, f"Added {added} shape(s)")
        return {'FINISHED'}


class HG_OT_remove(Operator):
    bl_idname = "hg.remove_shape"
    bl_label = "Remove Shape"
    bl_description = "Remove the selected shape (imported models are deleted, scene objects are put back)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        h = _holo_from_context(context)
        return h is not None and len(h.hg.shapes) > 0

    def execute(self, context):
        holo = _holo_from_context(context)
        s = holo.hg
        i = s.active_index
        if not (0 <= i < len(s.shapes)):
            return {'CANCELLED'}
        n = s.point_count
        blocks = read_blocks(holo, n, len(s.shapes) + 1)
        item = s.shapes[i]
        col = item.collection
        if col is not None:
            objs = list(col.objects)
            if item.imported:
                for o in objs:
                    bpy.data.objects.remove(o, do_unlink=True)
            else:
                for o in objs:
                    col.objects.unlink(o)
                    context.scene.collection.objects.link(o)
            bpy.data.collections.remove(col)
        s.shapes.remove(i)
        s.active_index = max(0, min(i, len(s.shapes) - 1))
        if blocks is not None and not s.dirty:
            write_blocks(holo, np.delete(blocks, i + 1, axis=0), n)
        else:
            rebuild_all(context, holo, self.report)
        cur = s.current
        if cur == i + 1:
            cur = 0
        elif cur > i + 1:
            cur -= 1
        set_state(holo, cur)
        return {'FINISHED'}


class HG_OT_move(Operator):
    bl_idname = "hg.move_shape"
    bl_label = "Move Shape"
    bl_options = {'REGISTER', 'UNDO'}
    direction: EnumProperty(items=[('UP', "Up", ""), ('DOWN', "Down", "")])

    @classmethod
    def poll(cls, context):
        h = _holo_from_context(context)
        return h is not None and len(h.hg.shapes) > 1

    def execute(self, context):
        holo = _holo_from_context(context)
        s = holo.hg
        i = s.active_index
        j = i - 1 if self.direction == 'UP' else i + 1
        if not (0 <= j < len(s.shapes)):
            return {'CANCELLED'}
        n = s.point_count
        blocks = read_blocks(holo, n, len(s.shapes) + 1)
        s.shapes.move(i, j)
        s.active_index = j
        if blocks is not None and not s.dirty:
            blocks[[i + 1, j + 1]] = blocks[[j + 1, i + 1]]
            write_blocks(holo, blocks, n)
        else:
            rebuild_all(context, holo, self.report)
        cur = s.current
        if cur == i + 1:
            cur = j + 1
        elif cur == j + 1:
            cur = i + 1
        set_state(holo, cur)
        return {'FINISHED'}


class HG_OT_rebuild(Operator):
    bl_idname = "hg.rebuild"
    bl_label = "Rebuild All Shapes"
    bl_description = "Re-create the dots of every shape (needed after changing dot count, layout or shape options)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _holo_from_context(context) is not None

    def execute(self, context):
        holo = _holo_from_context(context)
        rebuild_all(context, holo, self.report)
        set_state(holo, min(holo.hg.current, len(holo.hg.shapes)))
        return {'FINISHED'}


class _LiveState:
    def __init__(self, obj_name, target):
        self.obj_name = obj_name
        self.target = target
        self.cancelled = False


_LIVE = {}


class HG_OT_morph(Operator):
    bl_idname = "hg.morph"
    bl_label = "Morph Hologram"
    bl_description = "Morph the dots into another shape"
    bl_options = {'REGISTER'}

    mode: EnumProperty(items=[('NEXT', "Next", "Morph to the next shape"),
                              ('PREV', "Previous", "Morph to the previous shape"),
                              ('INDEX', "Shape", "Morph to this shape"),
                              ('ACTIVE', "Selected", "Morph to the shape selected in the list"),
                              ('CLOUD', "Cloud", "Dissolve into a floating cloud")])
    index: IntProperty(default=0)

    @classmethod
    def poll(cls, context):
        return _holo_from_context(context) is not None

    @classmethod
    def description(cls, context, props):
        return {'NEXT': "Morph to the next shape",
                'PREV': "Morph to the previous shape",
                'INDEX': "Morph to this shape",
                'ACTIVE': "Morph to the shape selected in the list",
                'CLOUD': "Dissolve the shape into a floating cloud of dots"}.get(props.mode, "")

    def _target(self, s):
        k = len(s.shapes)
        cur = s.current
        if self.mode == 'CLOUD':
            return 0
        if k == 0:
            return None
        if self.mode == 'NEXT':
            return cur + 1 if cur < k else 1
        if self.mode == 'PREV':
            return cur - 1 if cur > 1 else k
        if self.mode == 'ACTIVE':
            return s.active_index + 1
        return max(1, min(self.index + 1, k))

    def _prepare(self, context):
        holo = _holo_from_context(context)
        s = holo.hg
        tgt = self._target(s)
        if tgt is None:
            self.report({'WARNING'}, "Add a model or image first")
            return None
        if tgt > 0:
            s.active_index = tgt - 1
        prev = _LIVE.pop(holo.name, None)
        if prev is not None:                 # a live morph is still running: snap it
            prev.cancelled = True
            set_state(holo, prev.target)
        cur = s.current
        if tgt == cur and get_input(holo, "Progress", 1.0) >= 1.0:
            return None
        if s.record:
            key_transition(holo, cur, tgt, context.scene.frame_current, s.transition_frames)
            s.current = tgt
            refresh(holo)
            return 'DONE'
        return holo, s, cur, tgt

    def execute(self, context):
        r = self._prepare(context)
        if r is None:
            return {'CANCELLED'}
        if r != 'DONE':
            holo, s, cur, tgt = r
            set_state(holo, tgt)             # no animation when run from a script
        return {'FINISHED'}

    def invoke(self, context, event):
        r = self._prepare(context)
        if r is None:
            return {'CANCELLED'}
        if r == 'DONE':
            return {'FINISHED'}
        holo, s, cur, tgt = r
        set_input(holo, "From", cur)
        set_input(holo, "To", tgt)
        set_input(holo, "Progress", 0.0)
        refresh(holo)
        self._state = _LiveState(holo.name, tgt)
        _LIVE[holo.name] = self._state
        self._t0 = time.perf_counter()
        self._dur = max(0.05, s.live_duration)
        wm = context.window_manager
        self._timer = wm.event_timer_add(1.0 / 60.0, window=context.window)
        wm.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _finish(self, context):
        try:
            context.window_manager.event_timer_remove(self._timer)
        except Exception:
            pass
        if _LIVE.get(self._state.obj_name) is self._state:
            _LIVE.pop(self._state.obj_name, None)

    def modal(self, context, event):
        st = self._state
        obj = bpy.data.objects.get(st.obj_name)
        if st.cancelled or obj is None or not is_holo(obj):
            self._finish(context)
            return {'CANCELLED'}
        if event.type == 'TIMER':
            t = (time.perf_counter() - self._t0) / self._dur
            if t >= 1.0:
                set_state(obj, st.target)
                self._finish(context)
                return {'FINISHED'}
            set_input(obj, "Progress", t)
            refresh(obj)
        return {'PASS_THROUGH'}


class HG_OT_bake(Operator):
    bl_idname = "hg.bake_sequence"
    bl_label = "Bake Sequence"
    bl_description = ("Keyframe the whole show on the timeline: (cloud) > shape 1 > shape 2 > ... "
                      "Use this for rendering")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        h = _holo_from_context(context)
        return h is not None and len(h.hg.shapes) > 0

    def execute(self, context):
        holo = _holo_from_context(context)
        s = holo.hg
        scene = context.scene
        clear_morph_animation(holo)
        k = len(s.shapes)
        trans = s.transition_frames
        f = scene.frame_current if s.from_current_frame else scene.frame_start

        def hold(b):
            return max(1, s.shapes[b - 1].hold) if b > 0 else 24

        seq = list(range(1, k + 1))
        if s.loop and k > 1:
            seq.append(1)
        if s.outro:
            seq.append(0)

        if s.intro:
            prev = 0
            key_input(holo, "From", 0, f, 'CONSTANT')
            key_input(holo, "To", 0, f, 'CONSTANT')
            key_input(holo, "Progress", 1.0, f, 'CONSTANT')
            f += 12
        else:
            prev = seq.pop(0)
            key_input(holo, "From", prev, f, 'CONSTANT')
            key_input(holo, "To", prev, f, 'CONSTANT')
            key_input(holo, "Progress", 1.0, f, 'CONSTANT')
            f += hold(prev)

        for tgt in seq:
            key_transition(holo, prev, tgt, f, trans)
            f += trans + hold(tgt)
            prev = tgt

        scene.frame_end = int(f)
        s.current = prev
        scene.frame_set(scene.frame_start if not s.from_current_frame else scene.frame_current)
        refresh(holo)
        self.report({'INFO'}, f"Baked {len(seq)} morph(s), timeline ends at frame {int(f)}")
        return {'FINISHED'}


class HG_OT_clear(Operator):
    bl_idname = "hg.clear_animation"
    bl_label = "Clear Morph Keys"
    bl_description = "Remove the morph keyframes (live Next/Prev clicks work again)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _holo_from_context(context) is not None

    def execute(self, context):
        holo = _holo_from_context(context)
        n = clear_morph_animation(holo)
        set_state(holo, min(holo.hg.current, len(holo.hg.shapes)))
        self.report({'INFO'}, f"Removed {n} animation curve(s)")
        return {'FINISHED'}


def _try_set(obj, attr, value):
    try:
        setattr(obj, attr, value)
        return True
    except Exception:
        return False


def _set_node_input(node, names, value):
    for nm in names:
        s = node.inputs.get(nm)
        if s is not None and hasattr(s, "default_value"):
            try:
                s.default_value = value
                return True
            except Exception:
                pass
    return False


class HG_OT_setup_glow(Operator):
    bl_idname = "hg.setup_glow"
    bl_label = "Setup Glow"
    bl_description = ("Add a Glare (bloom) node in the compositor and show it in the viewport, "
                      "so the dots glow like the video")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        try:
            if hasattr(scene, "compositing_node_group"):          # Blender 5.x
                tree = scene.compositing_node_group
                if tree is None:
                    tree = bpy.data.node_groups.new("Compositing", "CompositorNodeTree")
                    try:
                        tree.interface.new_socket("Image", in_out='OUTPUT',
                                                  socket_type='NodeSocketColor')
                    except Exception:
                        pass
                    rl = tree.nodes.new("CompositorNodeRLayers")
                    rl.location = (-300, 0)
                    out = tree.nodes.new("NodeGroupOutput")
                    out.location = (300, 0)
                    tree.links.new(rl.outputs[0], out.inputs[0])
                    scene.compositing_node_group = tree
            else:                                                  # Blender 4.x
                scene.use_nodes = True
                tree = scene.node_tree
            nodes = tree.nodes
            if nodes.get("HG_Glare") is None:
                out = next((n for n in nodes if n.bl_idname == "CompositorNodeComposite"), None)
                if out is None:
                    out = next((n for n in nodes if n.bl_idname == "NodeGroupOutput"), None)
                rl = next((n for n in nodes if n.bl_idname == "CompositorNodeRLayers"), None)
                if rl is None:
                    rl = nodes.new("CompositorNodeRLayers")
                if out is None:
                    out = nodes.new("CompositorNodeComposite")
                src = (out.inputs[0].links[0].from_socket if out.inputs[0].is_linked
                       else rl.outputs[0])
                g = nodes.new("CompositorNodeGlare")
                g.name = "HG_Glare"
                g.label = "Hologram Glow"
                g.location = (out.location.x - 250, out.location.y)
                if not (_try_set(g, "glare_type", 'BLOOM') or _try_set(g, "glare_type", 'FOG_GLOW')):
                    for v in ('Bloom', 'BLOOM', 'Fog Glow', 'FOG_GLOW'):
                        if _set_node_input(g, ["Type"], v):
                            break
                _try_set(g, "quality", 'HIGH') or _set_node_input(g, ["Quality"], 'High')
                _try_set(g, "threshold", 1.0) or _set_node_input(g, ["Threshold"], 1.0)
                _try_set(g, "size", 8) or _set_node_input(g, ["Size"], 0.75)
                _set_node_input(g, ["Strength"], 1.0)
                img_in = g.inputs[0]
                tree.links.new(src, img_in)
                tree.links.new(g.outputs[0], out.inputs[0])
        except Exception as ex:
            self.report({'WARNING'}, f"Could not set up the compositor automatically: {ex}. "
                                     "Add a Glare node (Bloom) after Render Layers manually.")
            return {'CANCELLED'}

        for win in context.window_manager.windows:
            for area in win.screen.areas:
                if area.type != 'VIEW_3D':
                    continue
                for sp in area.spaces:
                    if sp.type == 'VIEW_3D':
                        try:
                            sp.shading.use_compositor = 'ALWAYS'
                        except Exception:
                            pass
        self.report({'INFO'}, "Glow added (Compositor > Glare). Use Material Preview or Rendered view.")
        return {'FINISHED'}


# --------------------------------------------------------------------------
#  UI
# --------------------------------------------------------------------------

def draw_input(layout, obj, name, text=None, slider=False):
    mod = get_mod(obj)
    ident = input_id(mod.node_group, name) if mod else None
    if ident is None:
        return
    label = text if text is not None else name
    try:
        if _new_api(mod):
            props = getattr(mod, "properties", None)
            ins = getattr(props, "inputs", None) if props is not None else None
            item = getattr(ins, ident, None) if ins is not None else None
            if item is not None:
                layout.prop(item, "value", text=label, slider=slider)
        else:
            layout.prop(mod, f'["{ident}"]', text=label, slider=slider)
    except Exception:
        pass


def draw_mat(layout, obj, node_name, text):
    mat = obj.hg.material
    if mat is None or mat.node_tree is None:
        return
    nd = mat.node_tree.nodes.get(node_name)
    if nd is not None:
        layout.prop(nd.outputs[0], "default_value", text=text)


class HG_UL_shapes(UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        is_cur = data.current == index + 1
        row = layout.row(align=True)
        row.label(text=f"{index + 1}", icon='RADIOBUT_ON' if is_cur else 'RADIOBUT_OFF')
        row.prop(item, "name", text="", emboss=False,
                 icon='IMAGE_DATA' if item.kind == 'IMAGE' else 'OUTLINER_OB_MESH')
        op = row.operator("hg.morph", text="", icon='PLAY')
        op.mode = 'INDEX'
        op.index = index


class HG_PT_main(Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Hologram"
    bl_label = "Hologram Dots FX"

    def draw(self, context):
        layout = self.layout
        holo = _holo_from_context(context)
        if holo is None:
            col = layout.column()
            col.scale_y = 1.5
            col.operator("hg.create_hologram", icon='ADD')
            layout.label(text="Or select an existing hologram object.")
            if context.selected_objects:
                layout.label(text="Selected objects become shape 1.", icon='INFO')
            return
        s = holo.hg
        layout.label(text=holo.name, icon='SHADING_RENDERED')

        row = layout.row()
        row.template_list("HG_UL_shapes", "", s, "shapes", s, "active_index", rows=5)
        col = row.column(align=True)
        col.operator("hg.import_files", text="", icon='FILEBROWSER')
        col.operator("hg.add_selected", text="", icon='ADD')
        col.operator("hg.remove_shape", text="", icon='REMOVE')
        col.separator()
        col.operator("hg.move_shape", text="", icon='TRIA_UP').direction = 'UP'
        col.operator("hg.move_shape", text="", icon='TRIA_DOWN').direction = 'DOWN'

        row = layout.row(align=True)
        row.scale_y = 1.8
        row.operator("hg.morph", text="Prev", icon='TRIA_LEFT').mode = 'PREV'
        row.operator("hg.morph", text="Next", icon='TRIA_RIGHT').mode = 'NEXT'
        row = layout.row(align=True)
        row.operator("hg.morph", text="Go to Selected", icon='PLAY').mode = 'ACTIVE'
        row.operator("hg.morph", text="Dissolve", icon='PARTICLES').mode = 'CLOUD'
        row = layout.row(align=True)
        row.prop(s, "live_duration")
        row.prop(s, "record", toggle=True, icon='REC')

        if has_morph_animation(holo) and not s.record:
            box = layout.box()
            box.label(text="Timeline keys control the morph now.", icon='INFO')
            box.operator("hg.clear_animation", icon='X')

        if is_outdated(holo):
            box = layout.box()
            box.alert = True
            box.label(text="Made with an older version - update it", icon='ERROR')
            box.operator("hg.rebuild", text="Update Hologram", icon='FILE_REFRESH')
        elif s.dirty:
            box = layout.box()
            box.alert = True
            box.label(text="Settings changed - rebuild the dots", icon='ERROR')
            box.operator("hg.rebuild", icon='FILE_REFRESH')

        if 0 <= s.active_index < len(s.shapes):
            item = s.shapes[s.active_index]
            box = layout.box()
            box.label(text=f"Shape {s.active_index + 1}: {item.name}")
            box.prop(item, "scale")
            box.prop(item, "hold")
            if item.kind == 'IMAGE':
                box.prop(item, "threshold")
                r = box.row()
                r.prop(item, "invert")
                r.prop(item, "relief")


class _SubPanel:
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Hologram"
    bl_parent_id = "HG_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return _holo_from_context(context) is not None


class HG_PT_dots(_SubPanel, Panel):
    bl_label = "Dots & Size"
    bl_options = set()

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        holo = _holo_from_context(context)
        s = holo.hg
        draw_input(layout, holo, "Size")
        draw_input(layout, holo, "Height")
        draw_input(layout, holo, "Dot Size")
        draw_input(layout, holo, "Pixel Cubes", text="Square Pixels")
        layout.separator()
        layout.prop(s, "point_count")
        layout.prop(s, "sampling")
        layout.prop(s, "point_order")
        layout.operator("hg.rebuild", icon='FILE_REFRESH')


class HG_PT_morph(_SubPanel, Panel):
    bl_label = "Morph Feel"

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        holo = _holo_from_context(context)
        draw_input(layout, holo, "Stagger")
        draw_input(layout, holo, "Sweep", slider=True)
        draw_input(layout, holo, "Scatter")
        col = layout.column(heading="Manual")
        draw_input(col, holo, "From")
        draw_input(col, holo, "To")
        draw_input(col, holo, "Progress", slider=True)


class HG_PT_motion(_SubPanel, Panel):
    bl_label = "Motion & Glitch"

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        holo = _holo_from_context(context)
        for name in ("Float Amount", "Float Speed", "Spin Speed", "Turbulence",
                     "Turbulence Speed", "Glitch Amount", "Glitch Chance", "Glitch Rate"):
            draw_input(layout, holo, name)


class HG_PT_look(_SubPanel, Panel):
    bl_label = "Glow & Color"

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        holo = _holo_from_context(context)
        draw_mat(layout, holo, "HG_Original", "Original Colors")
        draw_mat(layout, holo, "HG_Detail", "Texture Detail")
        draw_mat(layout, holo, "HG_Contrast", "Detail Contrast")
        draw_mat(layout, holo, "HG_ColorBottom", "Color Bottom")
        draw_mat(layout, holo, "HG_ColorTop", "Color Top")
        draw_mat(layout, holo, "HG_Glow", "Glow Strength")
        draw_mat(layout, holo, "HG_WhiteHot", "White Highlights")
        draw_mat(layout, holo, "HG_Opacity", "Opacity")
        draw_mat(layout, holo, "HG_Shading", "Light Shading")
        draw_mat(layout, holo, "HG_Flicker", "Flicker")
        draw_mat(layout, holo, "HG_FlickerSpeed", "Flicker Speed")
        draw_mat(layout, holo, "HG_Scan", "Scanlines")
        draw_mat(layout, holo, "HG_ScanDensity", "Scanline Density")
        draw_mat(layout, holo, "HG_ScanSpeed", "Scanline Speed")
        layout.operator("hg.setup_glow", icon='NODE_COMPOSITING')


class HG_PT_timeline(_SubPanel, Panel):
    bl_label = "Timeline / Render"

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        holo = _holo_from_context(context)
        s = holo.hg
        layout.prop(s, "transition_frames")
        layout.prop(s, "default_hold")
        layout.prop(s, "intro")
        layout.prop(s, "loop")
        layout.prop(s, "outro")
        layout.prop(s, "from_current_frame")
        col = layout.column()
        col.scale_y = 1.4
        col.operator("hg.bake_sequence", icon='RENDER_ANIMATION')
        layout.operator("hg.clear_animation", icon='X')


# --------------------------------------------------------------------------
#  Registration
# --------------------------------------------------------------------------

classes = (
    HG_ShapeItem,
    HG_Settings,
    HG_OT_create,
    HG_OT_add_selected,
    HG_OT_import,
    HG_OT_remove,
    HG_OT_move,
    HG_OT_rebuild,
    HG_OT_morph,
    HG_OT_bake,
    HG_OT_clear,
    HG_OT_setup_glow,
    HG_UL_shapes,
    HG_PT_main,
    HG_PT_dots,
    HG_PT_morph,
    HG_PT_motion,
    HG_PT_look,
    HG_PT_timeline,
)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Object.hg = PointerProperty(type=HG_Settings)


def unregister():
    for st in list(_LIVE.values()):
        st.cancelled = True
    _LIVE.clear()
    del bpy.types.Object.hg
    for c in reversed(classes):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
