"""Bake a selected GLB person's director beats. blender -b -P previs_motion.py -- input.glb plan.json work/"""
import json
import math
import re
import sys
import time
from pathlib import Path

import bpy
from mathutils import Quaternion, Vector
sys.path.insert(0, str(Path(__file__).resolve().parent))
import previs_person as person
import previs_motion_attachments as clothing
from previs_motion_scene import Set, UP, bounds, flat, legacy, meshes, world

FPS = 24
V = Vector
PI = math.pi


def smooth(x):
    x = max(0,min(1,x))
    return x*x*(3-2*x)


def curve(t, knots):
    for (a,x),(b,y) in zip(knots,knots[1:]):
        if t <= b: return x+(y-x)*smooth((t-a)/(b-a))
    return knots[-1][1]


def angle(v):
    return -math.atan2(v.x,v.y)


def mix_angle(a,b,x):
    return a+math.atan2(math.sin(b-a),math.cos(b-a))*x


def solve(a, b, pole, lengths):
    delta=b-a
    direction=delta.normalized() if delta.length>1e-7 else -UP
    l,r=lengths
    d=max(abs(l-r)+.0001,min(l+r-.0001,delta.length))
    along=(l*l-r*r+d*d)/(2*d)
    normal=(pole-direction*pole.dot(direction)).normalized()
    return a+direction*along+normal*math.sqrt(max(0,l*l-along*along)), a+direction*d


def ancestors(obj):
    parent = obj.parent
    while parent is not None:
        yield parent
        parent = parent.parent


def split_members(source):
    match = re.fullmatch(r'(p\d+-o\d+)[ _]body[ _]skeleton', source.name, re.I)
    if not match:
        return []
    track = match[1]
    members = [o for o in bpy.context.scene.objects
               if o.get('track_id') == track or re.match(re.escape(track) + r'[ _]', o.name, re.I)]
    if not all(any(re.search(r'[ _]' + part + '$', o.name, re.I) for o in members) for part in ('head', 'torso')):
        return []
    return [o for o in members if not any(p in members for p in ancestors(o))]


def identify(source, siblings=()):
    tagged = {}
    for obj in source.children_recursive:
        key = obj.get('pooh_previs_part') or obj.name.rsplit('__', 1)[-1]
        if key in (*clothing.BODY, *person.BARS):
            tagged[key] = obj
    sources=list(dict.fromkeys([source,*siblings]))
    children=list(dict.fromkeys(o for s in sources for o in [s,*s.children_recursive]))
    geometry=[o for o in children if o.type=='MESH']
    deps=bpy.context.evaluated_depsgraph_get()
    lo,hi=bounds([o.evaluated_get(deps) for o in geometry])
    h=hi.z-lo.z
    if source.get('pooh_actor') and any(o.type not in ('MESH','EMPTY') for o in source.children_recursive):
        raise ValueError('含特殊绑定的角色需要继续纠正')
    if not .0001<h<1e4: raise ValueError('人物高度无效')
    key=source.name
    if source.get('pooh_actor') and all(k in tagged for k in ('head','hips','chest',*(p+'_'+s for p in person.LIMB for s in ('L','R')))):
        root=source
        start=root.matrix_world.translation.copy()
        scale=root.matrix_world.to_scale()
        rot=root.matrix_world.to_quaternion()
        forward=rot @ V((0,1,0))
        if 'chest_bar' in tagged:
            forward=tagged['chest_bar'].matrix_world.translation-tagged['chest'].matrix_world.translation
        yaw=angle(flat(forward))
        # Measure the rigid shin in its own mesh space; a crouching first frame still has the same stature.
        shin=tagged['shin_L']
        z=[v.co.z for v in shin.data.vertices]
        h=(max(z)-min(z))*shin.matrix_world.to_scale().z/person.LIMB['shin'][2]
        local_h=h/max(scale.z,1e-8)
        matrix = root.matrix_world.copy()
        root.parent = None
        root.matrix_world = matrix
        parts=tagged
    elif siblings or legacy(source) or source.get('pooh_actor'):
        start=(lo+hi)*.5 if siblings else source.matrix_world.translation.copy()
        start.z=lo.z
        yaw=angle(flat(source.matrix_world.to_quaternion() @ V((0,1,0))))
        label=source.get('asset_label',key)
        # The largest painted mesh supplies the identity colour of an unrigged person.
        painted=sorted((o for o in geometry if o.active_material),key=lambda o:(siblings and o.name.lower().endswith('torso'),len(o.data.vertices)),reverse=True)
        mat=painted[0].active_material if painted else None
        extras={k:source[k] for k in ('asset_id','spatial_id') if k in source}
        aliases=[o.name for o in children if o!=source]
        worn = {o for o in children if o != source and
                (o.get('pooh_previs_part') in ('costume', 'prop') or
                 any(re.search(pattern, clothing.label(o), re.I) for pattern, _ in clothing.LABELS))}
        worn.update(child for obj in list(worn) for child in obj.children_recursive)
        for obj in worn:
            if obj.parent not in worn:
                matrix = obj.matrix_world.copy()
                obj.parent = None
                obj.matrix_world = matrix
        children = [o for o in children if o not in worn]
        for o in sorted(children,key=lambda o:sum(1 for _ in ancestors(o)),reverse=True): bpy.data.objects.remove(o,do_unlink=True)
        parts=person.build('Motion person',h)
        root=parts['carrier'];root.name=key;root['asset_label']=label;root['motion_old_parts']=json.dumps(aliases)
        for k,v in extras.items():root[k]=v
        color=tuple(mat.diffuse_color[:3]) if mat else (0,0,0)
        if mat and mat.use_nodes:
            shader=next((n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED'),None)
            if shader:color=tuple(shader.inputs['Base Color'].default_value[:3])
        if mat and max(color)-min(color)>.04:
            for k,o in parts.items():
                if k!='carrier' and not k.endswith('_bar'):o.data.materials[0]=mat
            root['pooh_identity_material']=mat.name
        local_h=h
        person.stand(parts, height=h, at=start, facing_deg=math.degrees(yaw))
        bpy.context.view_layer.update()
        for obj in worn:
            if obj.parent is None:
                clothing.parent_at_rest(obj, root)
    else:
        raise ValueError('请选择已标记的人物或带独立人物标签的旧形态键人物')
    for o in [root,*parts.values()]:
        if o.animation_data: o.animation_data_clear()
    root.rotation_mode='XYZ'
    root['pooh_actor']=True
    root['motion_height']=h
    return root,parts,h,local_h,start,yaw


def courses(beats, terrain, start):
    result=[]
    at=start.copy();upcoming=None
    for i,beat in enumerate(beats):
        if beat.get('poses'):
            beat['template']='poses'
        kind=beat['template']
        target,nodes=terrain.target(beat['target'],at)
        dest=at.copy()
        wall=None
        if kind in ('vault','climb'):
            beyond=terrain.target(beats[i+1]['target'],at)[0] if i+1<len(beats) else target+flat(target-at)
            if not nodes:
                nodes=[s for s in terrain.solids if s.top(target,terrain.ceiling) is not None]
            entry,top,dest,direction=upcoming or terrain.obstacle(at,target,nodes,beyond)
            upcoming=None
            wall=(entry,top,dest.copy(),direction,nodes)
        elif kind in ('walk','run','jump') or (kind=='poses' and beat['speed']>0):
            dest=target.copy()
            arrival=beat.get('arrival')
            if nodes:
                if arrival=='near':
                    dest=terrain.approach(at,nodes,target if 'point' in beat['target'] else None)
                elif arrival=='through' or (arrival is None and any(n.doorway for n in nodes)):
                    dest=terrain.passage(at,target,nodes)
            if i+1<len(beats) and beats[i+1]['template'] in ('vault','climb') and nodes and beats[i+1]['target']==beat['target']:
                far=terrain.target(beats[i+2]['target'],at)[0] if i+2<len(beats) else target+flat(target-at)
                upcoming=terrain.obstacle(at,target,nodes,far)
                dest=upcoming[0].copy()
        elif kind=='sit' and nodes:
            dest=target.copy()
        floor=terrain.floor(dest, max(at.z,target.z))
        dest.z=floor if floor is not None else at.z
        result.append((beat,at.copy(),dest.copy(),wall,target,nodes))
        at=dest
    return result


def on_path(points,u):
    lengths=[flat(b-a).length for a,b in zip(points,points[1:])]
    total=sum(lengths);along=u*total
    for a,b,length in zip(points,points[1:],lengths):
        if along<=length:return a.lerp(b,along/max(1e-8,length)),flat(b-a),total
        along-=length
    return points[-1],flat(points[-1]-points[-2]),total


def pose_at(course,t,h,terrain,yaw0,extra,path=None,head0=None):
    b,start,end,wall,target,nodes=course
    kind=b['template'];duration=b['end']-b['start']
    d=flat(end-start);direction=d.normalized()
    moving=d.length>h*.01
    aim=flat(target-start)
    heading=angle(direction) if moving else (angle(aim) if kind in ('turn','point','take','push') and aim.length>h*.06 else yaw0)
    # Director angles are Three yaw in degrees (+Z = Blender -Y).
    body=heading if b['body']=='travel' else math.radians(b['body'])+PI
    head=body if b['head']=='travel' else math.radians(b['head'])+PI
    yaw=mix_angle(yaw0,body,smooth(t if kind=='turn' else min(1,t*6)))
    rot=Quaternion(UP,yaw)
    p=start.lerp(end,t)
    foot={'L':V((-.064,.03,.029)), 'R':V((.064,.03,.029))}
    hand={'L':V((-.18,.025,.44)), 'R':V((.18,.025,.44))}
    hip=.52;lean=0;air=0;contact={};plant={};seated=kind in ('sit','rise')
    if kind in ('walk','run') or wall and t<.30 and flat(wall[0]-start).length>h*.12:
        running=kind!='walk'
        dest=wall[0] if wall else end
        q=min(1,t/.30) if wall else t
        travel=flat(dest-start)
        course_path=path or [start,dest]
        p,tangent,length=on_path(course_path,q)
        dt=1/max(1,FPS*duration*(.30 if wall else 1))
        tangent=flat(on_path(course_path,min(1,q+dt))[0]-on_path(course_path,max(0,q-dt))[0])
        if b['body']=='travel' and tangent.length:
            yaw=mix_angle(yaw0,angle(tangent),smooth(min(1,t*6)));rot=Quaternion(UP,yaw)
            if b['head']=='travel':head=yaw
        stride=(.83+.08*min(4,b['speed'])) if running else (.58+.08*min(2,b['speed']))
        cycles=max(.5,round(length/h/stride*2)/2)
        phase=q*cycles
        duty=.38 if running else .60
        for i,s in enumerate(('L','R')):
            shift=i*.5
            u=(phase+shift)%1
            anchor=math.floor(phase+shift)-shift+duty*.5
            swing=max(0,(u-duty)/(1-duty))
            place=max(0,min(1,(anchor+smooth(swing))/cycles))
            pt,forward,_=on_path(course_path,place)
            side=V((forward.y,-forward.x,0)).normalized();pt+=side*(i-.5)*.128*h
            ground=terrain.floor(pt,start.z+(end.z-start.z)*place)
            pt.z=(ground if ground is not None else p.z)+(.029+(.17 if running else .09)*math.sin(PI*swing))*h
            plant[s]=pt
            hand[s].y=.065-.22*math.cos(2*PI*(u-duty*.5))
            hand[s].z=.52+.065*math.cos(2*PI*(u+.13))
        hip=.50+(.035 if running else .016)*(-math.cos(phase*4*PI))
        lean=17 if running else 6
    elif wall:
        entry,top,land,direction,obstacles=wall
        if t<.3:p=start.lerp(entry,smooth(t/.3))
        elif t<.56:p=entry.lerp(top,smooth((t-.30)/.26))
        else:p=top.lerp(land,smooth((t-.56)/.44))
        ground=terrain.floor(p,start.z+(end.z-start.z)*t)
        base=start.z+(end.z-start.z)*t if ground is None else ground
        # Lift *before* reaching the near face, keep both feet tucked until past the far face.
        lift=curve(t,[(0,0),(.25,0),(.32,.10),(.46,1),(.69,1),(.86,.04),(.90,0),(1,0)])
        air=max(0,top.z-base+h*(.12+extra))*lift/h
        hip=curve(t,[(0,.52),(.27,.39),(.48,.45),(.66,.40),(.87,.37),(1,.52)])
        lean=curve(t,[(0,8),(.32,28),(.50,49),(.68,35),(.88,19),(1,9)])
        for i,s in enumerate(('L','R')):
            foot[s].y+=(-.12 if i else .16)*lift
            foot[s].z+=(.14+.07*i)*lift
            hand[s].y+=.19*lift
            if .34<=t<=.68:
                cross=V((direction.y,-direction.x,0))*((i-.5)*.24*h)
                a=top+cross
                z=max((v for ob in obstacles if (v:=ob.top(a,terrain.ceiling)) is not None),default=top.z)
                a.z=z+.025*h
                contact['hand_'+s]=a
    elif kind=='jump':
        p=on_path(path,t)[0] if path else p
        air=(.37+extra)*math.sin(PI*max(0,min(1,(t-.2)/.6)))
        hip=curve(t,[(0,.52),(.17,.36),(.32,.53),(.59,.43),(.78,.52),(.86,.36),(1,.52)])
        lean=12;hand['L'].z+=air;hand['R'].z+=air
    elif seated:
        # Approach the front of a distant seat, then back the hips over the cushion.
        # Feet stay in front of the seat throughout the lowering phase.
        if kind=='sit' and nodes and d.length>h*.34:
            front=-direction
            endpoint=end+front*.24*h
            portion=min(.72,max(.4,d.length/(d.length+h*.60)))
            if t<portion:
                walk={**b,'template':'walk','body':'travel','head':'travel','contacts':[],
                      'end':b['start']+duration*portion}
                return pose_at((walk,start,endpoint,None,endpoint,[]),t/portion,h,terrain,yaw0,extra)
            t=(t-portion)/(1-portion)
            p=endpoint.lerp(end,smooth(t))
            if b['body']=='travel':
                yaw=mix_angle(angle(direction),angle(front),smooth(min(1,3*t)));rot=Quaternion(UP,yaw)
                if b['head']=='travel':head=yaw
        s=smooth(t if kind=='sit' else 1-t)
        seat=(max((z for n in nodes if (z:=n.top(target,terrain.ceiling)) is not None),default=p.z+.25*h)-p.z)/h
        hip=.52+(min(.48,max(.15,seat+.07))-.52)*s
        lean=16*math.sin(t*PI);foot['L'].y+=.17*s;foot['R'].y+=.17*s
    elif kind in ('fall','get_up'):
        s=smooth(t if kind=='fall' else 1-t)
        hip=.52-.44*s;lean=83*s
        for k in foot:foot[k].y-=.4*s;hand[k].y+=.48*s;hand[k].z-=.32*s
    elif kind in ('wave','point','push','take'):
        u=smooth(min(1,t*5))
        if kind=='wave':hand['R']+=V((.12+.10*math.sin(t*duration*8),.06,.46))*u
        else:
            for k in (('L','R') if kind=='push' else ('R',)):
                hand[k].y+=(.43 if kind!='take' else .35-.16*smooth(max(0,t*2-1)))*u
                hand[k].z+=.24*u
            lean=(20 if kind=='push' else 8)*u
    elif kind=='poses':
        poses=b['poses'];i=next((i for i,k in enumerate(poses[1:]) if k['at']>=t),len(poses)-2)
        a,c=poses[i:i+2];u=smooth((t-a['at'])/(c['at']-a['at']))
        hip=a['hip']+(c['hip']-a['hip'])*u;lean=a['lean']+(c['lean']-a['lean'])*u
        for s in foot:
            foot[s]=V(a['foot_'+s]).lerp(V(c['foot_'+s]),u)
            hand[s]=V(a['hand_'+s]).lerp(V(c['hand_'+s]),u)
    z=terrain.floor(p,start.z+(end.z-start.z)*t)
    no_floor=z is None
    p.z=(z if z is not None else start.z+(end.z-start.z)*t)+air*h
    for k,pt in plant.items():foot[k]=rot.inverted()@(pt-p)/h
    if not plant and kind in ('stand','walk','run','wave','turn','point','push','take','sit','rise'):
        for k,f in foot.items():
            sole=p+rot@f*h
            ground=terrain.floor(sole,p.z)
            if ground is not None:f.z=(ground-p.z)/h+.029
    if kind in ('run','walk') and 'arrival' not in b and nodes and any(n.doorway for n in nodes):
        grips=[]
        for k,f in hand.items():
            q=terrain.grip(p+rot@f*h,nodes)
            sign=-1 if k=='L' else 1
            shoulder=V((sign*.15,.343*math.sin(math.radians(lean)),hip+.343*math.cos(math.radians(lean))))
            if q and q[0]<.15*h and (q[1]-p-rot@shoulder*h).length<.38*h:grips.append((q[0],k,q[1]))
        if grips:
            _,k,point=min(grips);contact['hand_'+k]=point
    if kind=='point':
        shoulder=V((.15,0,.85))
        # "Here" keeps the feet in place. Only an explicit spatial target aims the arm at a point.
        aim=V((0,1,0)) if b['target']=={'here':True} else rot.inverted()@(target-p)/h-shoulder
        if aim.length>.08:hand['R']=hand['R'].lerp(shoulder+aim.normalized()*.38,smooth(t*5))
    if kind in ('take','push') and nodes and .30<=t<=.64:
        k='R';q=terrain.grip(p+rot@hand[k]*h,nodes)
        if q:contact['hand_R']=q[1]
    for c in b['contacts']:
        if c['from']<=t<=c['to']:
            if c['at']=={'ground':True}:
                side=c['limb'].split('_')[-1]
                local=foot[side] if c['limb'].startswith('foot') else hand[side]
                pt=p+rot@local*h
                surface=terrain.floor(pt,p.z)
                if surface is None:continue
                pt.z=surface+(.029 if c['limb'].startswith('foot') else .025)*h
                contact[c['limb']]=pt
                continue
            pt,obs=terrain.target(c['at'],p)
            if wall and obs and set(obs)&set(wall[-1]) and 'point' not in c['at'] and c['limb'] in contact:continue
            if obs and (kind in ('run','walk','push','take') or c['limb'].startswith('hand')) and 'point' not in c['at']:
                side=c['limb'].split('_')[-1];ref=hand[side] if c['limb'].startswith('hand') else foot[side]
                q=terrain.grip(p+rot@ref*h,obs);pt=q[1] if q else pt
            elif obs and isinstance(c['at'],dict) and 'point' not in c['at']:
                pt.z=max((v for o in obs if (v:=o.top(pt,terrain.ceiling)) is not None),default=pt.z)
            contact[c['limb']]=pt
    if wall and .25<t<.83:
        palms=(contact['hand_L']+contact['hand_R'])*.5 if 'hand_L' in contact and 'hand_R' in contact else wall[1]+UP*.025*h
        weight=smooth((t-.25)/.09)*smooth((.83-t)/.15)
        # With the pelvis crossing above the coping the torso folds forward. Keep
        # shoulder-to-palm reach anatomical; lift the knees relative to the lowered pelvis.
        lean+=(max(lean,60+extra*45)-lean)*weight
        shoulder=rot @ V((0,.343*math.sin(math.radians(lean)), hip+.343*math.cos(math.radians(lean))))
        swing=.22*(2*smooth((t-.34)/.34)-1)
        wanted=palms+(wall[3]*swing+UP*math.sqrt(.32**2-swing**2)-shoulder)*h
        shift=(wanted-p)*weight
        p+=shift
        for i,f in enumerate(foot.values()):
            f.z-=shift.z/h
            # Tuck the knees and skim the coping with the soles. Raising the feet by
            # the full shoulder correction would put the heels above the head.
            clearance=(wall[1].z-p.z)/h+.075+.035*i
            folded=max(clearance,hip-.18+.035*i)
            f.z+=(min(f.z,folded)-f.z)*weight
            f.y+=(-.10 if i else .065)*weight
    for k,f in foot.items():
        pt=p+rot@f*h;floor=terrain.floor(pt,p.z)
        if floor is not None:f.z=max(f.z,(floor-p.z)/h+.029)
    if extra and kind in ('poses','point','wave'):
        spine=Quaternion(V((1,0,0)),-math.radians(lean))
        for side,sign in (('L',-1),('R',1)):
            if 'hand_'+side in contact:
                continue
            shoulder=V((0,0,hip))+spine@V((sign*.15,0,.343))
            goal=terrain.clear_reach(p+rot@shoulder*h,p+rot@hand[side]*h)
            hand[side]=rot.inverted()@(goal-p)/h
    for limb,pt in contact.items():
        part,s=limb.split('_');(hand if part=='hand' else foot)[s]=rot.inverted()@(pt-p)/h
    if kind=='turn' and b['head']!='travel':
        # Begin at the preceding gaze. A glance can settle before the chest finishes turning.
        head=mix_angle(yaw0 if head0 is None else head0,head,smooth(min(1,2*t)))
    return p,yaw,mix_angle(yaw,head,1)-yaw,hip,math.radians(lean),hand,foot,contact,no_floor


def place(parts,root,h,lh,sample,frame):
    p,yaw,head,hip,lean,hands,feet,contacts,missing=sample
    root.location=p;root.rotation_euler=(0,0,yaw)
    root.keyframe_insert('location',frame=frame);root.keyframe_insert('rotation_euler',frame=frame)
    spine=Quaternion(V((1,0,0)),-lean)
    pelvis=V((0,0,hip))
    points={}
    def put(name,at,rot):
        o=parts[name];o.location=at*lh;o.rotation_mode='QUATERNION'
        if o.rotation_quaternion.dot(rot)<0: rot=rot.copy();rot.negate()
        o.rotation_quaternion=rot;o.keyframe_insert('location',frame=frame);o.keyframe_insert('rotation_quaternion',frame=frame)
        points[name]=p+Quaternion(UP,yaw)@at*h
    def link(name,a,b):
        put(name,(a+b)*.5,(-UP).rotation_difference((b-a).normalized()))
    put('hips',pelvis,spine);put('chest',pelvis+spine@V((0,0,.224)),spine)
    put('head',pelvis+spine@V((0,0,.417)),Quaternion(UP,head)@Quaternion(V((1,0,0)),-lean*.4))
    for s,sign in [('L',-1),('R',1)]:
        ankle=feet[s]+V((0,-.032,.029))
        socket=pelvis+V((sign*.064,0,0))
        knee,ankle=solve(socket,ankle,V((sign*.09,1,0)),(.259,.247))
        link('thigh_'+s,socket,knee);link('shin_'+s,knee,ankle)
        put('foot_'+s,ankle+V((0,.032,-.029)),Quaternion())
        shoulder=pelvis+spine@V((sign*.15,0,.343))
        elbow,wrist=solve(shoulder,hands[s],V((sign*.55,-1,-.24)),(.194,.188))
        link('upper_arm_'+s,shoulder,elbow);link('forearm_'+s,elbow,wrist)
        put('hand_'+s,wrist,Quaternion())
    return points


def animate_props(course, rows, h, *, apply=False):
    """Move an explicitly named prop with the supporting hand, including subsequent beats."""
    moved={}
    for i,(beat,_,_,_,_,nodes) in enumerate(course):
        if beat['template'] not in ('push','take') or not nodes or 'node' not in beat['target']:continue
        obj=bpy.data.objects.get(beat['target']['node'])
        bounds_lo,bounds_hi=bounds(meshes(obj))
        if max(bounds_hi-bounds_lo)>2.5*h:continue
        samples=rows[i]
        # Find the closest reachable surface and hand during the reach phase.
        best=None
        for j,(frame,_,parts) in enumerate(samples):
            if not .2<=j/max(1,len(samples)-1)<=.78:continue
            for hand in ('hand_L','hand_R'):
                for s in nodes:
                    near,_,_,_=s.tree.find_nearest(s.inverse@parts[hand])
                    if near is None:continue
                    d=(s.matrix@near-parts[hand]).length
                    if best is None or d<best[0]:best=(d,j,hand)
        if best is None or best[0]>.07*h:
            if not apply:return [f'beat {i+1}: hand cannot reach '+obj.name]
            continue
        if not apply:continue
        _,j,hand=best
        matrix=obj.matrix_world.copy()
        obj.parent=None;obj.matrix_world=matrix;obj.animation_data_clear()
        origin=matrix.translation.copy();anchor=samples[j][2][hand]
        obj.location=origin;obj.keyframe_insert('location',frame=0)
        track=samples[j:]+([row for later in rows[i+1:] for row in later] if beat['template']=='take' else [])
        for frame,_,parts in track:
            delta=parts[hand]-anchor
            obj.location=origin+(flat(delta) if beat['template']=='push' else delta)
            obj.keyframe_insert('location',frame=frame)
        moved[obj.name]=obj
    return moved if apply else []


def compact_display(root, parts, height, tier):
    # Keep the solved joints for contact measurements and held props. Export their compact display.
    original = list(root.children_recursive)
    ident = parts['chest'].active_material
    proxy = person.build(root.name+' display', height, representation=tier)
    person.stand(proxy, height)
    holder = proxy.pop('carrier')
    for name, obj in proxy.items():
        if obj.parent == holder:
            obj.parent = root
        if not name.endswith('_bar'):
            obj.data.materials[0] = ident
    # The head bar can look independently of the body even in the two-block display.
    if 'head' in proxy:
        scene = bpy.context.scene
        for frame in range(scene.frame_start, scene.frame_end + 1):
            scene.frame_set(frame)
            proxy['head'].rotation_mode = 'QUATERNION'
            proxy['head'].rotation_quaternion = parts['head'].rotation_quaternion.copy()
            proxy['head'].keyframe_insert('rotation_quaternion', frame=frame)
        scene.frame_set(scene.frame_start)
    bpy.data.objects.remove(holder, do_unlink=True)
    for obj in original:
        if obj.type == 'MESH' and obj.get('pooh_previs_part') != 'prop':
            obj.hide_render = True
    root['pooh_geometry_tier'] = tier
    root['pooh_editable_rig'] = True


def main():
    from previs_motion_review import evaluate, pictures, check_views
    source,plan_path,folder=map(Path,sys.argv[sys.argv.index('--')+1:])
    began=time.perf_counter();plan=json.loads(plan_path.read_text());folder.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    editable_source=source.with_name('editable.glb') if source.name=='scene.glb' and source.with_name('editable.glb').is_file() else source
    bpy.ops.import_scene.gltf(filepath=str(editable_source))
    scene=bpy.context.scene;scene.render.fps=FPS;scene.render.fps_base=1
    scene.frame_start=0;scene.frame_set(0)
    actor=bpy.data.objects.get(plan['actor'])
    if actor is None:raise ValueError('源模型里没有选中的人')
    requested=plan.get('representation',actor.get('pooh_representation','auto'))
    siblings=split_members(actor)
    retired=[o.name for o in siblings]
    root,parts,h,lh,start,yaw=identify(actor,siblings)
    bpy.context.view_layer.update()
    # Explicit interaction targets stay part of the set until their directed contact.
    refs = [ref for beat in plan['beats'] for ref in (beat['target'], *(c['at'] for c in beat['contacts']))]
    reserved = {bpy.data.objects.get(ref['node']) for ref in refs if isinstance(ref, dict) and 'node' in ref}
    inventory = clothing.wardrobe(root, parts, h, reserved)
    external, expected = clothing.bind(root, parts, inventory, h)
    if plan.get('initial'):
        initial=plan['initial'];start=world(initial['position']);yaw=math.radians(initial['yaw'])+PI
    bpy.context.view_layer.update();terrain=Set(root,h);beats=plan['beats']
    if root is not actor: bpy.context.view_layer.update()
    course=courses(beats,terrain,start)
    scene.frame_end=round(beats[-1]['end']*FPS)
    attempts=[];rows=[];times=[]
    for attempt in range(2):
        rows=[];times=[];facing=yaw;previous_frame=None;previous_sample=None
        for i,item in enumerate(course):
            before=time.perf_counter();beat=item[0];samples=[]
            first,last=round(beat['start']*FPS),round(beat['end']*FPS)
            if previous_frame is not None and first>previous_frame+1:
                place(parts,root,h,lh,previous_sample,first-1)
            if previous_frame is None and first>0:
                hold={**beat,'template':'stand','body':'travel','head':'travel','contacts':[]}
                rest=pose_at((hold,start,start,None,start,[]),0,h,terrain,yaw,0)
                place(parts,root,h,lh,rest,0);place(parts,root,h,lh,rest,first-1)
            path=terrain.walking_path(item[1],item[2]) if attempt and beat['template'] in ('walk','run','jump') else None
            initial_head=previous_sample[1]+previous_sample[2] if previous_sample is not None else facing
            for frame in range(first,last+1):
                t=(frame-first)/max(1,last-first)
                sample=pose_at(item,t,h,terrain,facing,.14*attempt,path,initial_head)
                points=place(parts,root,h,lh,sample,frame)
                samples.append((frame,sample,points))
            previous_frame,previous_sample=last,sample
            facing=sample[1];rows.append(samples);times.append(time.perf_counter()-before)
        issues,metrics=evaluate(course,rows,terrain,h)
        stuck = set()
        attachment_motion = {}
        for metric, samples in zip(metrics, rows):
            frames = range(samples[0][0], samples[-1][0] + 1)
            stationary, measured = clothing.motion_check(scene, parts, expected, h, frames)
            metric['stationary_parts'] = stationary
            if stationary:
                stuck.update(stationary)
                issues.append(f"beat {metric['beat']+1}: 人物动作中留在原地的零件：" + '、'.join(stationary))
            for name, row in measured.items():
                peak = attachment_motion.setdefault(name, row.copy())
                for key in ('movement_in_heights', 'body_movement_in_heights'):
                    peak[key] = max(peak[key], row[key])
        stuck = sorted(stuck)
        issues.extend(animate_props(course,rows,h))
        observations,view_issues=check_views(scene,plan,course,rows,root,h)
        issues.extend(view_issues)
        attempts.append({'issues':issues,'beats':metrics,'shot_visibility':observations,'stationary_parts':stuck})
        if not issues:break
        if not attempt:
            rejected=folder/'attempt-1';rejected.mkdir(exist_ok=True)
            attempts[-1]['views']=pictures(scene,plan,course,rows,rejected,h,observations)
            for view in attempts[-1]['views']:view['path']='attempt-1/'+view['path']
    scene.frame_set(0)
    moved=animate_props(course,rows,h,apply=True) if not issues else {}
    scene.frame_set(0)
    tmp=folder/'candidate.glb'
    exported=time.perf_counter()
    from previs_motion_glb import replace_actor
    action=next((b['template'] for b in beats if b['template'] not in ('stand','walk')),beats[0]['template'])
    fraction=max((v.get('actor_height_fraction_of_shot',0) or 0 for v in observations),default=0)
    tier=person.choose_representation(requested,action=action,frame_fraction=fraction)
    root['pooh_representation']=requested
    root['pooh_action']=action
    root['pooh_geometry_tier']='full'
    root['pooh_person_height']=lh
    def export_actor():
        bpy.ops.object.select_all(action='DESELECT')
        for owner in [root,*moved.values()]:
            for o in [owner,*owner.children_recursive]:
                if not o.hide_render:o.select_set(True)
        bpy.ops.export_scene.gltf(filepath=str(tmp),use_selection=True,export_format='GLB',export_extras=True,export_lights=True,
            export_animations=True,export_animation_mode='ACTIVE_ACTIONS',export_frame_range=True,
            export_force_sampling=True,export_current_frame=False,export_anim_slide_to_zero=False)
    export_actor()
    if tier!='full' or editable_source!=source:
        replace_actor(editable_source,tmp,folder/'editable.glb',plan['actor'],[*moved,*retired],external)
    if tier!='full':
        compact_display(root, parts, lh, tier)
        export_actor()
    export_time=time.perf_counter()-exported
    replace_actor(source,tmp,folder/'scene.glb',plan['actor'],[*moved,*retired],external)
    tmp.unlink()
    bake_time=time.perf_counter()-began
    if issues:
        bpy.ops.wm.save_as_mainfile(filepath=str(folder/'scene.blend'))
    images=pictures(scene,plan,course,rows,folder,h,observations)
    report={'passed':not issues,'issues':issues,'attempts':attempts,'stationary_parts':stuck,'attachment_motion':attachment_motion,'views':images,'height':h,
            'keyframe_seconds':times,'glb_export_seconds':export_time,'through_glb_seconds':bake_time,'total_seconds':time.perf_counter()-began}
    (folder/'motion-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print('MOTION',json.dumps({k:v for k,v in report.items() if k not in ('attempts','views','attachment_motion')}))
if __name__=='__main__':main()
