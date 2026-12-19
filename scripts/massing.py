"""Create a NEW metric Blender scene from a checked block file. See references/massing.md."""
import json
import math
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy


def require(ok, why):
    if not ok:
        raise ValueError(why)


def unique(pairs):
    d = {}
    for k, v in pairs:
        require(k not in d, f"duplicate JSON key {k}")
        d[k] = v
    return d


def label(value):
    require(isinstance(value, str) and value.strip() == value and value
            and value.isprintable(), "expected nonempty plain text")
    return value


def number(v, positive=False):
    require(type(v) in (float, int) and math.isfinite(v) and abs(v) <= 100000,
            "expected finite metric value within local range ±100000 m")
    require(not positive or v > 0, "expected positive height")
    return float(v)


def turn(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def intersect(a, b, c, d):
    for k in (0, 1):
        if max(a[k], b[k]) < min(c[k], d[k]) or max(c[k], d[k]) < min(a[k], b[k]):
            return False
    return turn(a, b, c)*turn(a, b, d) <= 0 and turn(c, d, a)*turn(c, d, b) <= 0


def footprint(ring):
    require(isinstance(ring, list) and len(ring) >= 3, "xy needs a single simple ring")
    p = []
    for row in ring:
        require(isinstance(row, list) and len(row) == 2, "xy expects [x,y] pairs only")
        p.append(tuple(number(v) for v in row))
    if p[-1] == p[0]:
        p.pop()
    n = len(p)
    require(n >= 3 and len(set(p)) == n, "repeated or missing vertices")
    for i, a in enumerate(p):
        b = p[(i+1) % n]
        require(math.dist(a, b) >= .001 and abs(turn(p[i-1], a, b)) > 1e-8,
                "edge shorter than 1 mm or redundant collinear vertex")
        for j in range(i+2, n):
            if i or j < n-1:
                require(not intersect(a, b, p[j], p[(j+1) % n]), "xy self-intersects")
    area = sum(turn(p[0], p[i], p[i+1]) for i in range(1, n-1)) / 2
    require(abs(area) > 1e-6, "degenerate footprint")
    return p, area


def prepare(b):
    base = {"id", "parcel", "source", "estimated", "base_z", "xy", "roof"}
    fields = set(b)
    require(base <= fields, f"required fields missing {sorted(base - fields)}")
    for key in ("id", "parcel", "source"):
        label(b[key])
    for key in ("id", "parcel"):
        require(len(b[key].encode()) <= 60, "id or parcel exceeds 60 UTF-8 bytes")
    require(type(b["estimated"]) is bool, "estimated must be boolean")
    gable = b["roof"] == "gable"
    require(gable or b["roof"] == "flat", "unknown roof")
    if gable:
        base |= {"ridge_edge", "rise"}
    z = number(b["base_z"])
    if "eave_height" in fields:
        base.add("eave_height")
        h = number(b["eave_height"], True)
    else:
        base |= {"floors", "floor_height"}
        require(type(b.get("floors")) is int and 0 < b["floors"] <= 10000, "invalid floors")
        h = b["floors"] * number(b.get("floor_height"), True)
    require(base == fields, f"missing or unsupported fields {sorted(base ^ fields)}")
    p, area = footprint(b["xy"])
    n = len(p)
    rise = 0.0
    if gable:
        e = b["ridge_edge"]
        require(n == 4 and type(e) is int and e in (0, 1), "gable needs 4 corners and edge 0 or 1")
        rise = number(b["rise"], True)
        for i, a in enumerate(p):
            u, v = p[i-1], p[(i+1) % n]
            dot = sum((u[j]-a[j])*(v[j]-a[j]) for j in (0, 1))
            require(abs(dot) <= 1e-6*math.dist(a, u)*math.dist(a, v), "gable is not rectangular")
        p = p[e:] + p[:e]
    if area < 0:
        p.reverse()  # the first edge is still parallel to the selected ridge
    number(z+h+rise)
    require(h <= 100000, "height outside local range")
    x, y = (sum(q[j] for q in p)/n for j in (0, 1))
    vertices = [(a-x, c-y, dz) for dz in (0.0, h) for a, c in p]
    faces = [tuple(reversed(range(n)))]
    for i in range(n):
        k = (i+1) % n
        faces.append((i, k, k+n, i+n))
    if gable:
        for a, c in ((0, 3), (1, 2)):
            vertices.append(((p[a][0]+p[c][0])/2-x, (p[a][1]+p[c][1])/2-y, h+rise))
        faces.extend([(5, 6, 9), (7, 4, 8), (4, 5, 9, 8), (6, 7, 8, 9)])
    else:
        faces.append(tuple(range(n, 2*n)))
    return b, vertices, faces, (x, y, z), abs(area), h, rise


def material(name, color):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*color, 1)
    if m.node_tree is None:
        m.use_nodes = True
    m.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value = m.diffuse_color
    return m


def build(data, ready):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.name = "Massing"
    s.unit_settings.system = "METRIC"
    s.unit_settings.scale_length = 1.0
    s["frame"] = data["frame"]
    walls = material("Limestone", (.81, .79, .72))
    roof = material("Slate", (.37, .43, .47))
    parcels, points = {}, []
    for b, verts, faces, pos, area, h, rise in ready:
        bid, parcel = b["id"], b["parcel"]
        if parcel not in parcels:
            parcels[parcel] = bpy.data.collections.new(parcel)
            s.collection.children.link(parcels[parcel])
        me = bpy.data.meshes.new(bid)
        me.from_pydata(verts, [], faces)
        me.update()
        require(not me.validate(), f"{bid} invalid mesh")
        me.materials.append(walls)
        me.materials.append(roof)
        for i in range(1 if not rise else 2):
            me.polygons[-1-i].material_index = 1
        ob = bpy.data.objects.new(bid, me)
        parcels[parcel].objects.link(ob)
        ob.location = pos
        for k, v in b.items():
            if k != "xy":
                ob[k] = v
        ob["building_id"] = bid
        ob["eave_height"] = h
        ob["footprint_m2"] = area
        ob["peak_z"] = pos[2]+h+rise
        for v in me.vertices:
            points.append(tuple(v.co[i]+pos[i] for i in range(3)))
    (x0, x1), (y0, y1), (z0, z1) = [(min(d), max(d)) for d in zip(*points)]
    size = max(x1-x0, y1-y0, 1.0)*1.12
    camera = bpy.data.cameras.new("Plan")
    camera.type = 'ORTHO'
    camera.ortho_scale = size
    camera.clip_end = size + z1-z0 + 100
    top = bpy.data.objects.new("Plan", camera)
    top.location = ((x0+x1)/2, (y0+y1)/2, z1+size+10)
    s.collection.objects.link(top)
    s.camera = top
    sun = bpy.data.lights.new("Sun", 'SUN')
    sun.energy = 2.5
    lamp = bpy.data.objects.new("Sun", sun)
    lamp.rotation_euler = (.35, -.51, -.44)
    lamp.location = top.location
    s.collection.objects.link(lamp)
    s.render.resolution_x = s.render.resolution_y = 1400
    s.render.resolution_percentage = 100
    s.render.engine = 'CYCLES'
    s.cycles.samples = 4
    s.world = bpy.data.worlds.new("Sky")
    s.world.color = (.5, .5, .5)
    for screen in bpy.data.screens:
        for a in screen.areas:
            if a.type == 'VIEW_3D':
                sp = a.spaces.active
                sp.clip_end = max(1000, 5 * (size + z1-z0))
                sp.shading.color_type = 'MATERIAL'
                rv = sp.region_3d
                rv.view_location = ((x0+x1)/2, (y0+y1)/2, (z0+z1)/2)
                rv.view_distance = max(size, z1-z0)*1.4
                rv.view_perspective = 'ORTHO'
    bpy.context.view_layer.update()


def main():
    require(bpy.app.background and not bpy.data.filepath, "use background factory startup only")
    args = sys.argv[sys.argv.index("--")+1:]
    require(len(args) == 2, "expected INPUT.json OUTPUT.blend")
    src, dst = map(Path, args)
    require(src.suffix.lower() == ".json" and src.is_file(), "missing input JSON")
    require(dst.suffix == ".blend" and dst.parent.is_dir(), "choose an existing folder and .blend suffix")
    require(not os.path.lexists(dst), "output already exists")
    data = json.loads(src.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    require(type(data) is dict and set(data) == {"units", "frame", "buildings"} and data["units"] == "m",
            "expected units=m, frame, buildings")
    label(data["frame"])
    require(type(data["buildings"]) is list and data["buildings"], "no buildings")
    seen, ready = set(), []
    for idx, item in enumerate(data["buildings"]):
        require(type(item) is dict, f"invalid object at index {idx}")
        try:
            ready.append(prepare(item))
            require(item["id"] not in seen, "duplicate id")
            seen.add(item["id"])
        except ValueError as ex:
            raise ValueError(f"buildings[{idx}] {item.get('id')}: {ex}") from ex
    build(data, ready)
    with TemporaryDirectory(dir=dst.parent.resolve(), prefix=".massing-") as tmp:
        draft = Path(tmp) / "draft.blend"
        result = bpy.ops.wm.save_as_mainfile(filepath=str(draft), copy=True, compress=True)
        require("FINISHED" in result and draft.stat().st_size > 0, "save failed")
        if os.name == "nt":
            os.rename(draft, dst)  # Windows rename fails if target exists
        else:
            os.link(draft, dst)    # atomic no-clobber on POSIX
    print("MASSING OK", len(ready), str(dst))


if __name__ == "__main__":
    main()
