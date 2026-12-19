"""Read-only Blender audit. Distances in metres. See references/audit.md."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import sys
from time import perf_counter
import bpy
import numpy as np


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def numeric(seq, n):
    return isinstance(seq, list) and len(seq)==n and all(
        type(x) in (float, int) and math.isfinite(x) for x in seq)


def segments(routes):
    ids = set()
    for item in routes:
        require(set(item) == {"id","xy","width","z"}, "Route fields must be id, xy, width, z")
        key, path, width, z = (item[k] for k in ("id","xy","width","z"))
        require(isinstance(key, str) and key.strip() and key not in ids, "Invalid/duplicate route ID")
        ids.add(key)
        require(isinstance(path,list) and len(path)>=2 and all(numeric(x,2) for x in path),key)
        require(numeric([width],1) and width>0 and numeric(z,2) and z[0]<z[1],key)
        for i, (a,b) in enumerate(zip(path,path[1:])):
            a,b = np.asarray(a,float),np.asarray(b,float)
            L = np.linalg.norm(b-a)
            require(L>1e-7, key+" zero-length segment")
            dx,dy = (b-a)/L
            rot = np.array([[dx,-dy,0],[dy,dx,0],[0,0,1]])
            mid = np.array([*((a+b)/2),sum(z)/2])
            half = np.array([L,width,z[1]-z[0]])*.5
            bound = np.abs(rot)@half
            yield key,i,mid,rot,half,mid-bound,mid+bound


def overlap(tris, half):
    # SAT: box axes, face normal, and the nine edge/axis cross products.
    half = half + 1e-7
    tris = tris[((tris.min(1)<=half)&(tris.max(1)>=-half)).all(1)]
    if not len(tris):
        return False
    edges = np.roll(tris,-1,axis=1) - tris
    def hits(axis):
        proj = np.einsum('ijk,ik->ij',tris,axis)
        radius = np.abs(axis)@half
        return (proj.min(1)<=radius)&(proj.max(1)>=-radius)
    ok = hits(np.cross(edges[:,0],edges[:,1]))
    for j in range(3):
        for axis in np.eye(3):
            ok &= hits(np.cross(edges[:,j],axis))
            if not ok.any():
                return False
    return bool(ok.any())


def array(collection, name, size, dtype):
    result = np.empty((len(collection),size),dtype=dtype)
    collection.foreach_get(name,result.ravel())
    return result


def intersections(deps, segs, scale, ignore):
    blocked = []
    skipped = Counter()
    tally = Counter()
    bounds_min = np.full(3,np.inf)
    bounds_max = -bounds_min
    for ins in deps.object_instances:
        ob = ins.object
        label = ob.name
        if ignore and ignore.search(label):
            skipped[label]+=1
            continue
        if ob.type != "MESH":
            tally[ob.type]+=1
            continue
        if not ins.show_self:
            tally['not_shown_mesh']+=1
            continue
        me = ob.data
        if not me.polygons:
            tally['empty']+=1
            continue
        tally['mesh']+=1
        mat = np.array(ins.matrix_world)[:3]*scale
        def world(x):
            return x@mat[:,:3].T + mat[:,3]
        bb = world(np.array(ob.bound_box))
        mn,mx = bb.min(0),bb.max(0)
        bounds_min = np.minimum(bounds_min,mn)
        bounds_max = np.maximum(bounds_max,mx)
        tests = [s for s in segs if (mn<=s[6]+1e-6).all() and (mx>=s[5]-1e-6).all()]
        if not tests:
            continue
        coords = world(array(me.vertices,'co',3,'f'))
        require(np.isfinite(coords).all(),label+' non-finite coordinates')
        me.calc_loop_triangles()
        idx = array(me.loop_triangles,'vertices',3,'i')
        remaining = dict(enumerate(tests))
        for start in range(0,len(idx),40000):
            if not remaining:
                break
            tri = coords[idx[start:start+40000]]
            mn,mx = tri.min(1),tri.max(1)
            for k, (key, i, mid, rot, half, low, high) in list(remaining.items()):
                sub = tri[((mn<=high+1e-6)&(mx>=low-1e-6)).all(1)]
                if len(sub) and overlap((sub-mid)@rot,half):
                    blocked.append(dict(route=key,segment=i+1,object=label,
                                        origin_m=mat[:,3].round(4).tolist()))
                    del remaining[k]
    outside = [[key,i+1] for key,i,mid,rot,half,low,high in segs
               if (low[:2]<bounds_min[:2]).any() or (high[:2]>bounds_max[:2]).any()]
    return dict(segments=len(segs),counts=dict(tally),ignored=dict(skipped),
                outside_xy_bounds=outside,hits=blocked)


def summary():
    counts = Counter()
    groups = defaultdict(list)
    bad, unshaded = [], []
    for mesh in bpy.data.meshes:
        n = len(mesh.polygons)
        counts["faces"]+=n
        counts["vertices"]+=len(mesh.vertices)
        counts["shared_meshes"]+=int(mesh.users>1)
        h = hashlib.sha256()
        for items,name,num,typ in ((mesh.vertices,'co',3,'f'),(mesh.loops,'vertex_index',1,'i'),
                                   (mesh.polygons,'loop_total',1,'i')):
            ar = array(items,name,num,typ)
            if typ=='f' and not np.isfinite(ar).all():
                bad.append(mesh.name)
            h.update(str(ar.shape).encode())
            h.update(ar.tobytes())
        if n:
            groups[h.hexdigest()].append(mesh.name)
    for o in bpy.data.objects:
        if o.type=='MESH' and o.data.polygons and (
                not o.material_slots or any(slot.material is None for slot in o.material_slots)):
            unshaded.append(o.name)
    stats = dict(counts)
    stats.update(objects=len(bpy.data.objects),meshes=len(bpy.data.meshes),
                 materials=len(bpy.data.materials),images=len(bpy.data.images),
                 bytes=Path(bpy.data.filepath).stat().st_size)
    return dict(stats=stats,invalid_coords=bad,material_review=unshaded,
                same_base_geometry=[names for names in groups.values() if len(names)>1],
                modifiers=dict(Counter(m.type for o in bpy.data.objects for m in o.modifiers)),
                packed=[i.name for i in bpy.data.images if i.packed_file],
                external=sorted(set(bpy.utils.blend_paths(absolute=True,packed=False))))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("model",type=Path)
    p.add_argument("report",type=Path)
    p.add_argument("--spec",type=Path)
    p.add_argument("--baseline",type=Path)
    a=p.parse_args(sys.argv[sys.argv.index("--")+1:])
    require(a.model.is_file() and a.model.suffix.lower()=='.blend','Input must be a .blend file')
    require(a.report.suffix.lower()=='.json' and not a.report.exists(),'Use a fresh JSON report path')
    spec = json.loads(a.spec.read_text('utf-8-sig')) if a.spec else {}
    require(isinstance(spec,dict) and set(spec)<=set('scene layer rules routes ignore_regex packed_only require_materials require_camera'.split()),'Unexpected spec key')
    for k in ('packed_only','require_materials','require_camera'):
        if k in spec:
            require(type(spec[k]) is bool,k)
    for k in ('scene','layer','ignore_regex'):
        if k in spec:
            require(isinstance(spec[k],str) and spec[k].strip(),k)
    for k in ('routes','rules'):
        if k in spec:
            require(isinstance(spec[k],list) and len(spec[k]),k+' cannot be empty')
    segs=list(segments(spec.get('routes',[])))
    ignore=re.compile(spec['ignore_regex']) if 'ignore_regex' in spec else None
    start=perf_counter()
    result=bpy.ops.wm.open_mainfile(filepath=str(a.model.resolve()),load_ui=False,use_scripts=False)
    require('FINISHED' in result and Path(bpy.data.filepath).samefile(a.model),'Cannot open model')
    load_seconds=round(perf_counter()-start,3)
    w=bpy.context.window
    if "scene" in spec:
        w.scene=bpy.data.scenes[spec['scene']]
    if "layer" in spec:
        w.view_layer=w.scene.view_layers[spec['layer']]
    s=w.scene
    layer=w.view_layer
    layer.update()
    scale=float(s.unit_settings.scale_length)
    out=summary()
    out.update(blender=bpy.app.version_string,model=str(a.model.resolve()),spec=spec,
               active=s.name,scenes=list(bpy.data.scenes.keys()),layer=layer.name,
               frame=s.frame_current,scale_length=scale,units=s.unit_settings.system,
               camera=s.camera.name if s.camera else None,load_s=load_seconds,
               disk_free_bytes=shutil.disk_usage(a.report.parent).free)
    errors=[]
    if out['invalid_coords']:
        errors.append('non-finite mesh')
    if not any(o.type=='MESH' for o in layer.objects):
        errors.append('no mesh objects on layer')
    if spec.get('packed_only') and out['external']:
        errors.append('external paths')
    if spec.get('require_materials') and out['material_review']:
        errors.append('check material slots')
    if spec.get('require_camera') and not s.camera:
        errors.append('missing scene camera')
    out['rules']=[]
    for rule in spec.get('rules',[]):
        require(isinstance(rule,dict) and set(rule)<={"regex","min","max","property","value"}
                and set(rule)&{"min","max"} and set(rule)&{"regex","property"}
                and ("value" not in rule or "property" in rule), 'Invalid rule')
        low,high=rule.get('min',0),rule.get('max',sys.maxsize)
        require(type(low) is int and type(high) is int and 0<=low<=high,'Invalid count')
        rx=re.compile(rule.get('regex','.*'))
        field=rule.get("property")
        require("property" not in rule or isinstance(field,str) and field.strip(), "Property name")
        names=[ob.name for ob in layer.objects if rx.search(ob.name)
               and (field is None or field in ob)
               and ("value" not in rule or ob[field]==rule["value"])]
        out['rules'].append(dict(rule=rule,count=len(names),examples=names[:5]))
        if not low<=len(names)<=high:
            errors.append("count: "+str(rule))
    if segs:
        require(scale>0 and s.unit_settings.system=='METRIC','Set and verify metric units for routes')
        out['clearance']=intersections(bpy.context.evaluated_depsgraph_get(),segs,scale,ignore)
        if not out['clearance']['counts'].get('mesh'):
            errors.append('no evaluated meshes')
        if out['clearance']['outside_xy_bounds']:
            errors.append('route outside model XY bounds')
        if out['clearance']['hits']:
            errors.append('review route hits')
    if a.baseline:
        old=json.loads(a.baseline.read_text('utf-8-sig'))['stats']
        out['delta']={k:v-old[k] for k,v in out['stats'].items() if k in old}
    out.update(issues=errors,total_s=round(perf_counter()-start,3))
    with a.report.open('x',encoding='utf8') as f:
        json.dump(out,f,ensure_ascii=False,indent=2,allow_nan=False)
    print("AUDIT",out["stats"],"issues",errors,flush=True)
    if errors:
        raise RuntimeError("See report: "+str(a.report))


if __name__=='__main__':
    main()
