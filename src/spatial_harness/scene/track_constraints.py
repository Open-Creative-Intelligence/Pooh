"""Agent-declared identity joins with measured temporal geometry; no invented root tracks."""
import hashlib,json
import numpy as np
from spatial_harness.reconstruction.motion import read_points,TO_BLENDER


def enabled(ws):return ws.path('evidence/track-constraints-enabled.json').exists()

def build(ws,bindings):
    manifest_path=ws.path('evidence/reconstruction/manifest.json');raw=manifest_path.read_bytes();m=json.loads(raw)
    if not str(m.get('coordinates','')).startswith('glTF-compatible'):raise ValueError('Shared glTF coordinate evidence required')
    tracks={o['id']:o for o in m['objects']};frames={f['index']:f for f in m['frames']}
    if not 1<=len(bindings)<=20:raise ValueError('Declare 1–20 identity bindings')
    seen_tracks=set();seen_meshes=set();objects=[]
    for b in bindings:
        tid=b.get('track_id');names=b.get('mesh_names',[]);citations=b.get('identity_observations',[])
        if tid not in tracks or tid in seen_tracks:raise ValueError('Choose unique actual track IDs')
        if not 1<=len(names)<=100 or any(not isinstance(n,str) or not n for n in names) or len(set(names))!=len(names) or set(names)&seen_meshes:raise ValueError('Mesh names must be unique and not shared by different tracks')
        if not isinstance(b.get('identity_note'),str) or not b['identity_note'].strip():raise ValueError('Explain visual identity and any uncertainty')
        track=tracks[tid];observed={f['frame_index']:f for f in track['frames']}
        if len({c.get('frame_index') for c in citations})<2:raise ValueError('Cite identity observations in at least two tracked frames')
        refs=[]
        for c in citations:
            i=c.get('frame_index')
            if i not in observed or not isinstance(c.get('reason'),str) or not c['reason'].strip():raise ValueError('Identity citations need tracked frame index and visual reason')
            refs.append({'frame_index':i,'reason':c['reason'],'image':frames[i]['image'],'mask':observed[i].get('mask')})
        rows=[]
        for f in track['frames']:
            path=ws.path('evidence/reconstruction/'+f['path'])
            if not path.is_relative_to(ws.path('evidence/reconstruction')):raise ValueError('Point path outside bundle')
            points=read_points(path,limit=800)@TO_BLENDER.T
            lo,hi=np.quantile(points,[.05,.95],axis=0)
            rows.append({'frame_index':f['frame_index'],'time_seconds':frames[f['frame_index']]['time_seconds'],'path':str(path.relative_to(ws.root)),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'observed_center_blender':np.median(points,axis=0).tolist(),'visible_bounds_p05_p95_blender':[lo.tolist(),hi.tolist()],'source_image':frames[f['frame_index']]['image'],'mask':f.get('mask')})
        rows.sort(key=lambda f:f['time_seconds'])
        if len(rows)<2 or any(b['time_seconds']<=a['time_seconds'] for a,b in zip(rows,rows[1:])):raise ValueError('Need multiple strictly ordered temporal observations')
        objects.append({'track_id':tid,'mesh_names':names,'identity_note':b['identity_note'],'identity_status':'agent_declared_not_independently_verified','identity_observations':refs,'frames':rows,'missing_frame_indices':sorted(set(frames)-set(observed))})
        seen_tracks.add(tid);seen_meshes.update(names)
    value={'schema':'track-constraints-v1','manifest_sha256':hashlib.sha256(raw).hexdigest(),'time_origin_seconds':m['frames'][0]['time_seconds'],'coordinates':'Blender (x,-z,y), shared transform only','objects':objects,'tolerances':{'surface_distance_fraction_of_observed_diagonal':.15,'min_observed_coverage':.65},'verified':False,'limitations':'Visible centroids and bounds are partial observations, not body root positions or full object dimensions. Do not drive the root by blindly copying centroids. Identity remains model-declared. No unseen-part, contact, metric-scale or visual-fidelity certification.'}
    p=ws.path('work/track-constraints.json');p.write_text(json.dumps(value,ensure_ascii=False,indent=2))
    return {'ok':True,'path':'work/track-constraints.json',**value}
