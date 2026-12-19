"""Compare metric plan footprints. Python 3.10+, Shapely 2. No Blender required."""
import argparse
import json
from math import isfinite
from pathlib import Path
from shapely import Polygon, STRtree, union_all, hausdorff_distance


def check(ok, message):
    if not ok:
        raise ValueError(message)


def fields(pairs):
    d = dict(pairs)
    check(len(d) == len(pairs), 'Duplicate JSON key')
    return d


def read(path):
    data = json.loads(path.read_text('utf-8-sig'),object_pairs_hook=fields)
    check(data["units"] == "m" and isinstance(data["frame"], str) and data["frame"].strip(),
          'Metric data and a named local frame are required')
    return data


def polygons(items):
    result = {}
    check(isinstance(items,list) and items, "Expected a nonempty list")
    for b in items:
        uid = b["id"]
        check(isinstance(uid,str) and uid.strip()==uid and uid and uid not in result, 'Invalid or duplicate id')
        holes = b.get('holes',[])
        check(isinstance(holes,list),uid)
        for ring in [b['xy'],*holes]:
            check(isinstance(ring,list) and len(ring)>=3 and all(
                isinstance(pt,list) and len(pt)==2 and all(type(x) in (int,float) and isfinite(x) for x in pt)
                for pt in ring),uid+' expected XY rings')
        g = Polygon(b["xy"],holes)
        check(g.is_valid and g.area>0,uid+" invalid polygon")
        result[uid]=g
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('candidate',type=Path)
    p.add_argument('report',type=Path)
    p.add_argument('--reference',type=Path)
    p.add_argument('--parcels',type=Path)
    p.add_argument('--near',type=float,help='review threshold for plan distance in metres')
    a=p.parse_args()
    check(a.report.suffix.lower()=='.json' and not a.report.exists(),'Use a fresh JSON report')
    check(a.near is None or isfinite(a.near) and a.near>0,'--near must be positive')
    data=read(a.candidate)
    def matching(path):
        d=read(path)
        check(d['frame']==data['frame'],'Frame mismatch')
        return d
    shapes=polygons(data['buildings'])
    ids=list(shapes)
    geoms=list(shapes.values())
    tree=STRtree(geoms)
    areas={}
    flags=[]
    for b in data['buildings']:
        key=b['id']
        area=shapes[key].area
        floors=b.get('floors')
        check(floors is None or type(floors) is int and floors>0,key+' invalid floors')
        areas[key]=dict(footprint_m2=area,uniform_floor_proxy_m2=area*floors if floors else None,
                        parcel=b.get('parcel'),source=b.get('source'),estimated=b.get('estimated'))
    out=dict(frame=data['frame'],feature_count=len(ids),features=areas,
             union_m2=union_all(geoms).area,near_m=a.near,review=flags)
    for i,g in enumerate(geoms):
        for j in sorted(tree.query(g.envelope.buffer(a.near,join_style='mitre') if a.near else g)):
            if j<=i:
                continue
            h=geoms[j]
            overlap=g.intersection(h).area
            d=g.distance(h)
            if overlap>0 or (a.near and d<a.near):
                flags.append(dict(pair=[ids[i],ids[j]],overlap_m2=overlap,gap_m=d))
    if a.parcels:
        sites=polygons(matching(a.parcels)['parcels'])
        out['parcels']={}
        assigned={k:[] for k in sites}
        for key,g in shapes.items():
            site=areas[key]['parcel']
            check(site in sites,key+' unknown parcel')
            outside=g.difference(sites[site]).area
            if outside>0:
                flags.append(dict(id=key,outside_m2=outside,parcel=site))
            assigned[site].append(g)
        for key,g in sites.items():
            used=g.intersection(union_all(assigned[key])).area
            out['parcels'][key]=dict(area_m2=g.area,inside_union_m2=used,plan_fraction=used/g.area)
    if a.reference:
        ref=polygons(matching(a.reference)['buildings'])
        delta={}
        old=ref.keys()
        new=shapes.keys()
        out['comparison']=dict(only_reference=sorted(old-new),only_candidate=sorted(new-old),paired=delta)
        for key in sorted(old&new):
            x,y=ref[key],shapes[key]
            delta[key]=dict(iou=x.intersection(y).area/x.union(y).area,
                            shift_m=x.centroid.distance(y.centroid),
                            delta_m2=y.area-x.area,
                            discrete_boundary_hausdorff_m=float(hausdorff_distance(x.boundary,y.boundary,densify=0.25)))
    with a.report.open('x',encoding='utf8') as f:
        json.dump(out,f,ensure_ascii=False,indent=2,allow_nan=False)
    print('PLAN',len(ids),'footprints;',len(flags),'review flags. Inspect comparison separately.')


if __name__=='__main__':
    main()
