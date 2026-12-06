/* The stand-in figure: a 1.7 m mannequin facing +z with six body types, posed by joints. Poses and looping actions are
   written here as numbers (hip height, lean, where the hands and feet go); nothing is downloaded. */
(function(root){
 const HIP=.87,THIGH=.4,SHIN=.4,ANKLE=.07,UPPER=.28,FORE=.25,SHOULDER=.47;
 const BODY={man:{girth:1,shoulder:1,hip:1,head:1,height:1.75},woman:{girth:.9,shoulder:.88,hip:1.06,head:.97,height:1.65,hair:true},child:{girth:.95,shoulder:.86,hip:.95,head:1.34,height:1.2},
  elder:{girth:1,shoulder:.94,hip:1.02,head:1,height:1.64,stoop:.14},heavy:{girth:1.32,shoulder:1.06,hip:1.18,waist:1.28,head:1.04,height:1.74},slim:{girth:.82,shoulder:.94,hip:.9,head:.98,height:1.74}};
 const DOWN=[0,-1,0];
 /* A pose: hip height; lean/twist/tilt of the torso; head [x,y,z]; l and r: hand positions from the pelvis (x to the
    figure's left); fl and fr: feet [x,height,z]; lie: 0–1. Fields left out keep the standing value. s is a running time. */
 function pose(act,s){
  const w=Math.sin;
  switch(act){
   case 'sit':return {l:[.11,.07,.27],r:[-.11,.07,.27],fl:[0,0,.42],fr:[0,0,.42]};
   case 'sit_type':return {lean:.08,head:[.12,0,0],l:[.1,.17+.012*w(s*11),.36],r:[-.1,.17+.012*w(s*11+2),.36],fl:[0,0,.42],fr:[0,0,.42]};
   case 'sit_ground':return {hip:.13,lean:-.22,head:[.15,0,0],l:[.27,.0,-.26],r:[-.27,.0,-.26],fl:[.08,.02,.66],fr:[-.08,.02,.5]};
   case 'kneel':return {hip:.48,lean:.05,l:[.1,.08,.26],r:[-.2,-.02,.1],fl:[.03,0,.33],fr:[0,.03,-.4]};
   case 'squat':return {hip:.4,lean:.38,head:[-.3,0,0],l:[.12,.1,.36],r:[-.12,.1,.36],fl:[.06,0,.12],fr:[-.06,0,.08]};
   case 'lie':return {lie:1,l:[.27,-.03,.05],r:[-.27,-.03,.05],fl:[.04,0,0],fr:[-.04,0,0]};
   case 'bow':return {lean:.75,head:[.2,0,0],l:[.15,-.08,.1],r:[-.15,-.08,.1]};
   case 'wave':return {r:[-.36+.1*w(s*8),.86,.1]};
   case 'point':return {r:[-.2,.5,.56],head:[0,-.12,0]};
   case 'talk':return {l:[.19,.22+.05*w(s*2.3),.27+.03*w(s*3.1)],r:[-.2,.24+.07*w(s*2.9+1),.28+.04*w(s*2.1)],head:[.04*w(s*2.6),.1*w(s*.9),0]};
   case 'phone':return {r:[-.12,.67,.07],pole:[.3,-.55,.9],head:[.05,.05,.1]};
   case 'think':return {r:[-.03,.57,.15],l:[-.1,.24,.17],pole:[.3,-.6,.8],head:[.14,.1,0]};
   case 'arms_crossed':return {l:[-.12,.27,.19],r:[.12,.31,.21]};
   case 'hands_hips':return {l:[.19,.08,.04],r:[-.19,.08,.04],pole:[1,.1,-.5]};
   case 'clap':{const g=.02+.1*Math.abs(w(s*7));return {l:[g,.34,.3],r:[-g,.34,.3]};}
   case 'cheer':return {hip:HIP-.04+.035*Math.abs(w(s*6)),l:[.3,.92+.04*w(s*6),.06],r:[-.3,.92+.04*w(s*6),.06],head:[-.2,0,0],fl:[.06,0,0],fr:[-.06,0,0]};
   case 'salute':return {r:[-.1,.76,.1],pole:[1,-.1,.2]};
   case 'hold':return {lean:-.05,l:[.13,.2,.31],r:[-.13,.2,.31]};
   case 'push':return {hip:HIP-.07,lean:.36,head:[-.25,0,0],l:[.16,.42,.5],r:[-.16,.42,.5],fl:[0,0,.2],fr:[0,.03,-.34]};
   case 'drink':{const up=.5+.5*w(s*1.1);return {r:[-.06-.08*(1-up),.28+.31*up,.26-.1*up],pole:[.35,-.6,.7],head:[-.18*up,0,0]};}
   case 'fight':return {hip:HIP-.09,lean:.1,twist:-.3,l:[.12,.46+.015*w(s*5),.32],r:[-.1,.42+.015*w(s*5),.22],fl:[.06,0,.2],fr:[-.08,0,-.2]};
   case 'look_around':return {head:[.05*w(s*.7),1.0*w(s*.9),0],twist:.18*w(s*.9-.4)};
   case 'dance':return {hip:HIP-.05-.04*Math.abs(w(s*4.2)),twist:.28*w(s*2.1),tilt:.09*w(s*4.2),l:[.36,.32+.28*w(s*4.2),.18],r:[-.36,.32-.28*w(s*4.2),.18],fl:[.05,.07*Math.max(0,w(s*4.2)),.03],fr:[-.05,.07*Math.max(0,-w(s*4.2)),.03],head:[0,.2*w(s*2.1),0]};
   default:return {};
  }
 }
 const MOVING=new Set(['sit_type','wave','talk','clap','cheer','drink','fight','look_around','dance']);
 // The browser uses the same identity-painted parts and front (+z here) as Blender previs_person.
 function build(T,body='man',color='#8f98a3',tier='full'){
  const b=BODY[body]||BODY.man,g=new T.Group(),rig=new T.Group(),pt={rig,stoop:b.stoop||0};
  const paint=new T.MeshStandardMaterial({color,roughness:.85}),mark=new T.MeshStandardMaterial({color:0xf0f0f0,roughness:.85});
  function joint(parent,x,y,z=0){const j=new T.Group();j.position.set(x,y,z);parent.add(j);return j;}
  function part(parent,name,geometry,x,y,z,isMark=false){
   const mesh=new T.Mesh(geometry,isMark?mark:paint);mesh.name=name;mesh.userData.kind=isMark?'mark':'top';
   mesh.userData.pooh_previs_part=name;mesh.position.set(x,y,z);parent.add(mesh);return mesh;
  }
  function block(parent,name,w,h,d,x,y,z){return part(parent,name,new T.BoxGeometry(w,h,d),x,y,z);}
  function egg(parent,name,w,h,d,x,y,z){const m=part(parent,name,new T.SphereGeometry(.5,12,8),x,y,z);m.scale.set(w,h,d);return m;}
  function bar(parent,name,w,h,z,y){return part(parent,name,new T.BoxGeometry(w,h,.018),0,y,z,true);}
  g.add(rig);const trunk=pt.body=joint(rig,0,HIP),head=pt.head=joint(trunk,0,.69);
  if(tier==='one'){
   part(trunk,'chest',new T.CylinderGeometry(.238,.238,1.7,16),0,.85-HIP,0);
   bar(trunk,'chest_bar',.29,.052,.24,.36);
  }else if(tier==='two'){
   block(trunk,'chest',.46,1.377,.323,0,.6885-HIP,0);bar(trunk,'chest_bar',.30,.052,.164,.19);
   egg(head,'head',.272,.323,.272,0,-.022,0);bar(head,'head_bar',.17,.036,.137,-.022);
  }else{
   block(trunk,'hips',.40*b.hip,.25,.255,0,0,0);block(trunk,'chest',.462*b.shoulder,.50,.257,0,.32,0);
   bar(trunk,'chest_bar',.32,.053,.133,.40);
   egg(head,'head',.215*b.head,.264*b.head,.221*b.head,0,.008,0);bar(head,'head_bar',.17*b.head,.036,.113*b.head,.03);
  }
  for(const [n,side,s] of [['l','L',1],['r','R',-1]]){
   const arm=pt[n+'a']=joint(trunk,s*.25*b.shoulder,SHOULDER),fore=pt[n+'f']=joint(arm,0,-UPPER);
   const thigh=pt[n+'t']=joint(rig,s*.10*b.hip,HIP),shin=pt[n+'s']=joint(thigh,0,-THIGH),foot=pt[n+'o']=joint(shin,0,-SHIN);
   if(tier!=='full')continue;
   block(arm,'upper_arm_'+side,.128,UPPER,.124,0,-UPPER/2,0);block(fore,'forearm_'+side,.111,FORE,.106,0,-FORE/2,0);
   egg(fore,'hand_'+side,.114,.134,.111,0,-FORE-.025,0);
   block(thigh,'thigh_'+side,.19,THIGH,.184,0,-THIGH/2,0);block(shin,'shin_'+side,.148,SHIN,.141,0,-SHIN/2,0);
   block(foot,'foot_'+side,.151,.099,.267,0,-.02,.068);
  }
  g.userData={parts:pt,color,body,tier,materials:{top:paint,mark}};return g;
 }
 let V,tmp;
 function arm(T,j,n,hand,pole){
  V=V||{d:new T.Vector3(),p:new T.Vector3(),e:new T.Vector3(),f:new T.Vector3(),y:new T.Vector3(0,-1,0),q:new T.Quaternion(),r:new T.Quaternion()};
  const s=n==='l'?1:-1,at=j[n+'a'].position;V.d.set(hand[0]-at.x,hand[1]-at.y,hand[2]-at.z);const len=Math.max(.1,Math.min(UPPER+FORE-.005,V.d.length()));V.d.normalize();
  V.p.set((pole?pole[0]:.55)*s,pole?pole[1]:-.75,pole?pole[2]:-.35).addScaledVector(V.d,-V.p.dot(V.d));if(V.p.lengthSq()<1e-6)V.p.set(s,0,0);V.p.normalize();
  const c=Math.max(-1,Math.min(1,(UPPER*UPPER+len*len-FORE*FORE)/(2*UPPER*len)));V.e.copy(V.d).multiplyScalar(c).addScaledVector(V.p,Math.sqrt(1-c*c));
  V.f.copy(V.d).multiplyScalar(len).addScaledVector(V.e,-UPPER).normalize();
  const up=new T.Quaternion().setFromUnitVectors(V.y,V.e);V.r.setFromUnitVectors(V.y,V.f);const fore=up.clone().invert().multiply(V.r);return [up,fore];
 }
 /* o: mix [[act, weight]], feet {l:{forward,y}, r:{…}} while walking, walk 0–1, swing, speed, seat (hip height over the
    floor, or null), time, look (head turn), spread (0–1, arms out for balance), dip (hip lowered on landing). Acts marked 'carry:' only move the arms. */
 function apply(T,j,o,reach){
  const feet=o.feet||{l:{forward:0,y:0},r:{forward:0,y:0}},w=o.walk||0,sw=o.swing||0,spread=o.spread||0;
  let hip=HIP;for(const n of ['l','r'])hip=Math.min(hip,feet[n].y+ANKLE+Math.sqrt(Math.max(.1,(THIGH+SHIN)**2-feet[n].forward**2)));
  hip-=o.dip||0;   // knees bend on landing
  const v={hip,lean:j.stoop+w*.03*Math.min(3,o.speed||0),twist:0,tilt:0,head:[0,0,0],lie:0,l:{x:0,y:feet.l.y,z:feet.l.forward},r:{x:0,y:feet.r.y,z:feet.r.forward}},arms=[];
  for(const [name,k] of o.mix||[]){
   if(!k)continue;const named=typeof name==='string',carry=named&&name.startsWith('carry:'),act=carry?name.slice(6):name,p=named?pose(act,o.time):name;
   if(!carry){
    const mix=(a,b)=>a+(b-a)*k;const target=p.hip??(p.fl&&o.seat&&(act==='sit'||act==='sit_type')?o.seat:null);if(target!==null)v.hip=mix(v.hip,target);
    for(const f of ['lean','twist','tilt','lie'])if(p[f]!==undefined)v[f]=mix(v[f],p[f]);if(p.head)v.head=v.head.map((a,i)=>a+p.head[i]*k);
    for(const [n,f] of [['l',p.fl],['r',p.fr]])if(f){v[n].x=mix(v[n].x,f[0]);v[n].y=mix(v[n].y,f[1]);v[n].z=mix(v[n].z,f[2]);}
   }else if(p.head)v.head=v.head.map((a,i)=>a+p.head[i]*k);
   arms.push([p,k]);
  }
  for(const n of ['l','r']){
   const s=n==='l'?1:-1,r=reach(v[n].z,Math.max(.08,v.hip-ANKLE-v[n].y),THIGH,SHIN);
   j[n+'t'].position.y=v.hip;j[n+'t'].rotation.set(-r.hip,0,Math.atan2(v[n].x,Math.max(.2,v.hip)));j[n+'s'].rotation.x=r.knee;j[n+'o'].rotation.x=r.hip-r.knee;
   j[n+'a'].rotation.set(s*sw,0,s*(.07+.95*spread));j[n+'f'].rotation.set(-.12-.35*w-.3*spread,0,0);   // spread: arms out for balance
   for(const [p,k] of arms)if(p[n]){const q=arm(T,j,n,p[n],p.pole);j[n+'a'].quaternion.slerp(q[0],k);j[n+'f'].quaternion.slerp(q[1],k);}
  }
  j.body.position.y=v.hip;j.body.rotation.set(v.lean,v.twist,v.tilt);j.head.rotation.set(v.head[0]-j.stoop*.7,v.head[1]+(o.look||0),v.head[2]);
  j.rig.rotation.x=-Math.PI/2*v.lie;j.rig.position.set(0,.13*v.lie,.85*v.lie);
 }
 root.PoohFigure={HIP,BODY,MOVING,build,apply,pose};
})(typeof window!=='undefined'?window:globalThis);
