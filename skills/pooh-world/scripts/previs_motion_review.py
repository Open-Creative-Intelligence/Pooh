"""Sample the baked targets, then make a shot and profile render at the clearest moment of each beat."""
import math
from pathlib import Path

import bpy
from mathutils import Vector
from previs_motion_scene import UP, flat, world


def evaluate(course, rows, terrain, height):
    issues=[];metrics=[]
    for i,(item,samples) in enumerate(zip(course,rows)):
        beat,start,end,wall,_,_=item
        kind=beat['template'];sides=set();swings=set();air=0;below=0;floating=0;collisions={};contact_error=0
        head_error=0;body_error=0;lean=0;hips=[];contacts=0
        both_palms=0;distance=0;last_root=None;last_stride=0;stride_changes=0
        for frame,s,parts in samples:
            root,yaw,head,hip,pitch,_,_,goals,missing=s
            hips.append(hip);lean=max(lean,abs(pitch))
            if last_root is not None:distance+=flat(root-last_root).length
            last_root=root
            if 'hand_L' in goals and 'hand_R' in goals:both_palms+=1
            travel=flat(end-start)
            idx=frame-samples[0][0]
            actual_path=flat(samples[min(len(samples)-1,idx+1)][1][0]-samples[max(0,idx-1)][1][0])
            if kind in ('walk','run') and actual_path.length>1e-7:travel=actual_path
            if kind=='sit' and beat['body']=='travel':travel=Vector((-math.sin(yaw),math.cos(yaw),0))
            if kind in ('turn','point','take','push') and travel.length<height*.01:travel=flat(item[4]-start)
            heading=-math.atan2(travel.x,travel.y) if travel.length>1e-7 else yaw
            for field,actual in [('body',yaw),('head',yaw+head)]:
                want=heading if beat[field]=='travel' else math.radians(beat[field])+math.pi
                error=abs(math.atan2(math.sin(want-actual),math.cos(want-actual)))
                if frame>=samples[len(samples)//2][0]:
                    if field=='head':head_error=max(head_error,error)
                    else:body_error=max(body_error,error)
            fL,fR=parts['foot_L'],parts['foot_R']
            forward=Vector((-math.sin(yaw),math.cos(yaw),0))
            legs=(fL-fR).dot(forward)/height
            arms=(parts['hand_L']-parts['hand_R']).dot(forward)/height
            if abs(legs)>.07:
                side=1 if legs>0 else -1;sides.add(side)
                if last_stride and side!=last_stride:stride_changes+=1
                last_stride=side
            if abs(legs)>.07 and legs*arms<0:swings.add(1 if legs>0 else -1)
            clearance=[]
            for foot in (fL,fR):
                ground=terrain.floor(foot,root.z)
                if ground is not None:clearance.append((foot.z-ground)/height-.029)
            if clearance and min(clearance)>.012:air+=1
            if clearance and min(clearance)<-.035:below+=1
            if missing or (kind in ('stand','turn','point','push','take','wave','walk') and clearance and min(clearance)>.055):floating+=1
            for k,p in goals.items():contacts+=1;contact_error=max(contact_error,(parts[k]-p).length/height)
            for k,p in parts.items():
                # Check limb centres and ends against solid geometry; touches within 2% stature are intentional.
                for ob in terrain.solids:
                    if ob.inside(p,.018*height):collisions.setdefault(ob.obj.name,{'frame':frame,'part':k})
        failures=[]
        if kind=='point' and beat['target']=={'here':True}:
            _, final, parts = samples[-1]
            forward = Vector((-math.sin(final[1]), math.cos(final[1]), 0))
            reach = (parts['hand_R'] - parts['chest']) / height
            if reach.dot(forward) < .23 or reach.z < -.07:
                failures.append('pointing hand stays low or behind the chest')
        if below:failures.append('foot below floor')
        if floating:failures.append('unsupported body')
        if collisions:failures.append('intersects '+', '.join(collisions))
        seconds=beat['end']-beat['start']
        speed=distance/height/seconds
        if kind=='run' and speed<.85:
            failures.append('run advances at walking speed')
        if kind in ('run','walk') and distance>height*.8:
            if speed>8 or (stride_changes and stride_changes/seconds>10):failures.append('gait too fast to read')
            if not stride_changes:failures.append('no change of support during travel')
        if kind=='run' and (end-start).length>height*.8:
            if len(sides)!=2 or len(swings)!=2:failures.append('alternating stride / opposing arm swing')
            if not air:failures.append('no flight phase')
            if lean<.18:failures.append('run has no forward lean')
        if kind in ('jump','vault','climb') and max(hips)-min(hips)<.09:failures.append('no landing compression')
        if kind in ('climb','vault') and not both_palms:failures.append('missing double-hand support on obstacle')
        if contact_error>.115:failures.append('hand or foot misses contact')
        if max(head_error,body_error)>.65 and kind not in ('turn','jump'):failures.append('facing differs from beat')
        metrics.append({'beat':i,'action':beat['action'],'template':kind,'frames':len(samples),'lean_degrees':round(math.degrees(lean),1),
            'stride_sides':sorted(sides),'opposing_sides':sorted(swings),'airborne_frames':air,'hip_range':round(max(hips)-min(hips),3),
            'duration_seconds':round(seconds,3),'travel_in_heights':round(distance/height,3),'speed_heights_per_second':round(speed,3),
            'stride_changes':stride_changes,'double_palm_frames':both_palms,'contact_samples':contacts,'max_contact_error_heights':round(contact_error,4),'body_error_deg':round(math.degrees(body_error),1),
            'head_error_deg':round(math.degrees(head_error),1),'floating_frames':floating,'sunken_frames':below,'collisions':collisions})
        issues.extend(f'beat {i+1}: {f}' for f in failures)
    return issues,metrics


def check_views(scene,plan,course,rows,root,h):
    """Inspect the actual evaluated shot rays; select a visible key within each action's defining phase."""
    visible_nodes=set(root.children_recursive)
    result=[];issues=[]
    for i,(item,frames) in enumerate(zip(course,rows)):
        b=item[0];view=b.get('camera') or plan.get('camera')
        support=b['template'] in ('vault','climb')
        fractions=(.52,.46,.61) if support else (.66,.42,.77)
        best=None
        for frac in fractions:
            index=round((len(frames)-1)*frac);frame,_,pts=frames[index]
            if not view:
                best=(1,index,len(pts),len(pts),None);break
            eye=world(view['position']);forward=(world(view['target'])-eye).normalized()
            right=forward.cross(UP).normalized()
            if right.length<.01:right=Vector((1,0,0))
            up=right.cross(forward).normalized()
            ty=math.tan(math.radians(view.get('fov',45))/2);tx=ty*view.get('aspect',1.6)
            scene.frame_set(frame);deps=bpy.context.evaluated_depsgraph_get()
            seen=inside=0;projected=[]
            for pt in pts.values():
                d=pt-eye;z=d.dot(forward)
                if z>0:projected.append(d.dot(up)/(2*ty*z))
                if z<=0 or abs(d.dot(right))>tx*z or abs(d.dot(up))>ty*z:continue
                inside+=1
                hit,_,_,_,obj,_=scene.ray_cast(deps,eye,d.normalized(),distance=d.length+h*.03)
                if not hit or obj in visible_nodes or obj.original in visible_nodes:seen+=1
            score=(seen,index,inside,len(pts),round(max(projected)-min(projected),4) if projected else 0)
            if best is None or seen>best[0]:best=score
        seen,index,inside,total,fraction=best
        result.append({'sample':index,'frame':frames[index][0],'parts_visible':seen,'parts_in_frame':inside,'parts_tested':total,'actor_height_fraction_of_shot':fraction})
        if view and not view.get('pov') and seen<2:issues.append(f'beat {i+1}: actor occluded or outside shot')
    return result,issues


def pictures(scene,plan,course,rows,folder,h,observations):
    scene.render.engine='BLENDER_WORKBENCH'
    scene.display.shading.light='STUDIO';scene.display.shading.color_type='MATERIAL'
    scene.display.shading.show_shadows=True;scene.display.shading.show_cavity=True
    scene.display.shading.background_type='WORLD';scene.display.render_aa='OFF'
    scene.render.resolution_x=480;scene.render.resolution_y=300;scene.render.resolution_percentage=100
    camera=bpy.data.objects.new('Motion audit camera',bpy.data.cameras.new('Motion audit'))
    scene.collection.objects.link(camera);scene.camera=camera
    camera.data.clip_start=h*.004;camera.data.clip_end=max(1000,h*1000)
    views=[]
    for i,(item,frames) in enumerate(zip(course,rows)):
        b,start,end,_,_,_=item
        # Sample support on the coping, a clear split stride, or the authored key pose.
        frame,s,parts=frames[observations[i]['sample']];scene.frame_set(frame)
        center=(parts['hips']+parts['chest'])*.5
        direction=flat(end-start).normalized()
        if not direction.length:direction=Vector((-math.sin(s[1]),math.cos(s[1]),0))
        side=Vector((direction.y,-direction.x,0))
        view=b.get('camera') or plan.get('camera')
        for name in ('shot','side'):
            eye=center+side*2.5*h+UP*.30*h;look=center
            camera.data.angle=math.radians(46)
            if name=='shot' and view:
                eye=world(view['position']);look=world(view['target'])
                # Blender fits the horizontal sensor in a landscape render; the web supplies vertical FOV.
                vf=math.radians(view.get('fov',45))
                aspect=view.get('aspect',1.6);scene.render.resolution_y=300;scene.render.resolution_x=round(300*aspect)
                camera.data.angle=2*math.atan(math.tan(vf/2)*max(aspect,1))
            else:
                scene.render.resolution_x=480
                if name=='shot':eye+=direction*1.3*h
            camera.location=eye;camera.rotation_euler=(look-eye).to_track_quat('-Z','Y').to_euler()
            path=f'beat-{i+1:02d}-{name}.png'
            scene.render.filepath=str(folder/path);bpy.ops.render.render(write_still=True)
            views.append({'beat':i,'view':name,'frame':frame,'path':path})
    scene.camera=None;bpy.data.objects.remove(camera,do_unlink=True)
    return views
