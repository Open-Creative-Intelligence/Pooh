const assert=require('assert'),fs=require('fs'),path=require('path'),vm=require('vm'),test=require('node:test');
const web=path.resolve(__dirname,'../src/spatial_harness/app/web');for(const f of ['previs-stage-core.js','previs-director-core.js'])vm.runInThisContext(fs.readFileSync(path.join(web,f),'utf8'));
const S=globalThis.PoohPrevisStage,D=globalThis.PoohDirector;let n=0;
const ctx=(more={})=>({marks:[{n:1,kind:'point',points:[[0,0,0]],t:0},{n:2,kind:'point',points:[[4,.75,0]],stand:[[4,0,0]],t:0},{n:3,kind:'arrow',points:[[4,0,0],[4,0,5]],t:0},{n:4,kind:'line',points:[[0,0,0],[2,0,0],[2,0,3]],t:0},{n:5,kind:'area',points:[[0,0,0],[2,0,0],[2,0,2],[0,0,2]],t:0}],lang:'en',floor:(x,z,y,r)=>Math.abs(y)<=r&&Math.abs(x)<20?0:null,wall:()=>false,newId:p=>p+(++n),...more});
const run=(ops,doc=S.empty(),c=ctx())=>{const r=D.apply(S,doc,ops,c);S.validate(r.doc);return r;};
const near=(a,b,e=1e-6)=>assert(Math.abs(a-b)<=e,a+' vs '+b);
test('from mark 1 to mark 2, sit, then a follow shot and a cut',()=>{
 const before=S.empty(),r=run([{op:'actor_add',ref:'x',name:'Xiaoyu',body:'woman',at:{mark:1}},{op:'move',actor:'x',start:1,to:{mark:2},act:'sit',face:{mark:3}},
  {op:'camera_add',ref:'a',name:'Wide',keys:[{t:0,at:[0,0,8],height:1.5,look_at:{actor:'x'},focal:28}]},{op:'camera_add',ref:'b',name:'Close',follow:{actor:'x',size:'close',side:'front',t:5}},{op:'cuts',list:[{t:0,camera:'a'},{t:3,camera:'b'}]},{op:'length',seconds:6}],before);
 assert.deepEqual(r.errors,[]);assert.deepEqual(r.warnings,[]);assert.equal(r.changes.length,6);assert.deepEqual(before,S.empty());
 const a=r.doc.actors[0],k=a.keys[a.keys.length-1];assert.deepEqual(k.position,[4,0,0]);assert.equal(k.act,'sit');assert.equal(k.yaw,0);near(k.t,1+4/1.35,.02);assert.equal(a.keys[0].t,0);
 near(r.doc.cameras[0].keys[0].position[1],1.5);assert.equal(r.doc.cameras[1].follow.angle,0);assert.deepEqual(r.doc.cuts.map(c=>c.t),[0,3]);
});
test('a drawn line is walked along; offsets are metres; later moves start where the actor is',()=>{
 const doc={...S.empty(),scale:{units:2,calibrated:true}},r=run([{op:'actor_add',ref:'x',name:'A',at:{mark:1}},{op:'move',actor:'x',start:0,to:{mark:4},during:'phone',arrive:5},{op:'move',actor:'x',start:6,to:{actor:'x',t:6,offset:[0,0,1]}}],doc);
 assert.deepEqual(r.errors,[]);const k=r.doc.actors[0].keys;assert.deepEqual(k[1].position,[2,0,0]);assert.equal(k[1].hands,'phone');assert.deepEqual(k[k.length-1].position,[2,0,5]);near(k[k.length-1].t,6+1/1.35,.05);
});
test('bad operations are refused one by one and reported; good ones stay',()=>{
 const r=run([{op:'actor_add',ref:'x',name:'A',at:{mark:1}},{op:'move',actor:'nobody',to:{mark:2}},{op:'delete_everything'},{op:'constructor'},{op:'act',actor:'x',t:2,act:'fly'},{op:'move',actor:'x',to:{mark:9}},{op:'camera_add',name:'empty'},{op:'cuts',list:[{t:0,camera:'zzz'}]},{op:'actor_add',name:'B',at:[NaN,0,0]},null,{op:'act',actor:'x',t:2,act:'wave'}]);
 assert.equal(r.errors.length,9);assert.equal(r.doc.actors.length,1);assert.equal(r.doc.actors[0].keys.length,2);assert.equal(r.changes.length,2);assert(/ops\[1\].*nobody/.test(r.errors[0]));
 assert.equal(D.apply(S,S.empty(),'x',ctx()).errors.length,1);
});
test('walls, missing floor, speed and cameras under the floor are reported',()=>{
 const r=run([{op:'actor_add',ref:'x',name:'A',at:{mark:1}},{op:'move',actor:'x',to:[15,0,0],arrive:1},{op:'actor_add',name:'B',at:[50,0,0]},{op:'camera_add',name:'low',keys:[{t:0,at:[1,-1,1],look_at:{mark:1}}]}],S.empty(),ctx({wall:()=>true,underground:p=>p[1]<0}));
 assert.deepEqual(r.errors,[]);assert.equal(r.warnings.length,4,r.warnings.join('|'));
});
test('changing and removing keeps references valid',()=>{
 const base=run([{op:'actor_add',ref:'x',name:'A',at:{mark:1}},{op:'actor_add',ref:'y',name:'B',at:{mark:2},face:{actor:'x'}},{op:'camera_add',ref:'c',name:'C',follow:{actor:'x',size:'over',over:'y'}},{op:'cuts',list:[{t:0,camera:'c'}]},{op:'crowd_add',name:'G',at:{mark:5},rows:2,cols:2}]).doc,[a,b]=base.actors;
 assert.equal(b.keys[0].look,a.id);const r=run([{op:'actor_remove',actor:b.id},{op:'camera_set',camera:base.cameras[0].id,follow:{actor:a.id,size:'mid'}},{op:'crowd_set',crowd:base.crowds[0].id,act:'cheer'},{op:'actor_set',actor:a.id,name:'Z'}],base);
 assert.deepEqual(r.errors,[]);assert.equal(r.doc.actors.length,1);assert.equal(r.doc.crowds[0].act,'cheer');assert.deepEqual(r.doc.crowds[0].position,[1,0,1]);
 const gone=run([{op:'camera_remove',camera:base.cameras[0].id}],base);assert.deepEqual(gone.doc.cuts,[]);
});
test('a point mark on an actor means that actor',()=>{
 const base=run([{op:'actor_add',ref:'x',name:'A',at:{mark:1}},{op:'actor_add',ref:'y',name:'B',at:{mark:2}}]).doc,c=ctx();c.marks=[{n:1,kind:'point',points:[[9,9,9]],actor:base.actors[0].id,t:0}];
 const r=run([{op:'act',actor:base.actors[1].id,t:0,face:{mark:1}},{op:'move',actor:base.actors[1].id,to:{mark:1,offset:[.6,0,0]}}],base,c);assert.deepEqual(r.errors,[]);assert.equal(r.doc.actors[1].keys[0].look,base.actors[0].id);near(r.doc.actors[1].keys.at(-1).position[0],.6);
});
test('replies: fences and prose are tolerated, wrong shapes are not',()=>{
 assert.equal(D.parse('Sure\n```json\n{"kind":"plan","message":"ok","ops":[{"op":"length","seconds":5}]}\n```').ops.length,1);assert.equal(D.parse('{"kind":"ask","message":"who?"}').kind,'ask');
 for(const bad of ['','hi','{"kind":"plan","message":"x","ops":[]}','{"kind":"run","message":"x"}','{"kind":"ask"}'])assert.throws(()=>D.parse(bad));
});

test('face at a time keeps the existing seated body and turns to the target',()=>{
 const r=run([{op:'actor_add',ref:'x',at:[0,0,0],act:'sit'},{op:'face',actor:'x',t:1,to:[4,0,0]}]);
 assert.deepEqual(r.errors,[]);assert.equal(r.doc.actors[0].keys.at(-1).act,'sit');assert.equal(r.doc.actors[0].keys.at(-1).yaw,90);
});
test('a camera told to look at a person keeps looking when they walk away',()=>{
 const r=run([{op:'actor_add',ref:'x',name:'A',at:{mark:1}},{op:'move',actor:'x',to:{mark:2}},{op:'camera_add',ref:'c',name:'C',keys:[{t:0,at:[0,1,6],look_at:{actor:'x',part:'face'}}]},{op:'camera_add',name:'P',keys:[{t:0,at:[0,1,6],look_at:{mark:2}}]}]);
 assert.deepEqual(r.errors,[]);assert.equal(r.doc.cameras[0].follow.mode,'aim');assert.equal(r.doc.cameras[0].follow.actor,r.doc.actors[0].id);assert.equal(r.doc.cameras[1].follow,null);
 const off=run([{op:'camera_set',camera:r.doc.cameras[0].id,follow:null}],r.doc);assert.equal(off.doc.cameras[0].follow,null);
});

test('cuts a tenth of a second apart are allowed, and a ceiling over a camera is not a floor',()=>{
 const r=run([{op:'camera_add',ref:'c',name:'C',keys:[{t:0,at:[0,1.5,6],look_at:{mark:1}}]},{op:'cuts',list:[{t:0,camera:'c'},{t:5.9,camera:'c'},{t:6,camera:'c'}]},{op:'length',seconds:8}],S.empty(),ctx({floor:()=>2.15,underground:()=>false}));
 assert.deepEqual(r.errors,[]);assert.deepEqual(r.warnings,[]);
});

const stagePair=()=>run([{op:'actor_add',ref:'x',name:'A',at:{mark:1},face:[0,0,5]},{op:'move',actor:'x',start:2,to:{mark:2}},{op:'act',actor:'x',t:6,act:'wave'},{op:'camera_add',ref:'c',name:'C',keys:[{t:0,at:[.5,0,5],height:1.5,look_at:[0,1,0],focal:40}]}]).doc;
function seen(doc,key,head){const V=(a,b)=>a.map((v,i)=>v-b[i]),dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0),n=a=>{const l=Math.hypot(...a);return a.map(v=>v/l);},cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],view=n(V(key.target,key.position)),right=n(cross(view,[0,1,0])),up=cross(right,view),d=V(head,key.position),depth=dot(d,view),half=18/key.focal/(16/9);
 return {x:(dot(d,right)/(depth*half*16/9)+1)/2,y:(1-dot(d,up)/(depth*half))/2,depth,half};}
test('reframe puts the head where asked, at the size asked, from the side asked',()=>{
 const doc=stagePair(),a=doc.actors[0],cam=doc.cameras[0];
 for(const [x,y,head,focal] of [[.5,.4,.2,40],[.3,.35,.3,50],[.7,.5,.1,28]]){const r=run([{op:'reframe',camera:cam.id,subject:a.id,t:0,x,y,head,focal}],doc);assert.deepEqual(r.errors,[]);const k=r.doc.cameras[0].keys[0],h=[0,a.height*.92,0],s=seen(r.doc,k,h);near(s.x,x,.012);near(s.y,y,.012);near(.145*a.height/(2*s.depth*s.half),head,head*.06);}
 const r=run([{op:'reframe',camera:cam.id,subject:a.id,t:0,side:'left',head:.2}],doc),k=r.doc.cameras[0].keys[0];assert(k.position[0]>1&&Math.abs(k.position[2])<.2,JSON.stringify(k.position));
 assert.equal(run([{op:'reframe',camera:cam.id,subject:'nobody',t:0}],doc).errors.length,1);
});
test('reframe of a following camera only changes the size',()=>{
 const doc=run([{op:'camera_add',ref:'f',name:'F',follow:{actor:stagePair().actors[0].id}}],stagePair());assert.equal(doc.errors.length,1);
 const base=stagePair(),f=run([{op:'camera_add',name:'F',follow:{actor:base.actors[0].id,size:'mid'}}],base).doc,id=f.cameras[1].id;
 const r=run([{op:'reframe',camera:id,subject:base.actors[0].id,head:.4}],f);assert.deepEqual(r.errors,[]);assert(r.doc.cameras[1].follow.zoom>1.2);assert.equal(run([{op:'reframe',camera:id,subject:base.actors[0].id,x:.2}],f).errors.length,1);
});
test('shift moves what follows, never past what comes before',()=>{
 const doc=stagePair(),a=doc.actors[0],times=d=>d.actors[0].keys.map(k=>k.t),t=times(doc);
 const r=run([{op:'shift',actor:a.id,from:6,by:-.5}],doc);assert.deepEqual(r.errors,[]);assert.equal(times(r.doc).at(-1),5.5);assert.deepEqual(times(r.doc).slice(0,-1),t.slice(0,-1));
 for(const bad of [{from:6,by:-9},{from:0,by:1},{from:20,by:1},{from:6,by:0}])assert.equal(run([{op:'shift',actor:a.id,...bad}],doc).errors.length,1,JSON.stringify(bad));
});

test('body and hands combine: sitting on the phone stays seated, walking and talking too',()=>{
 const r=run([{op:'actor_add',ref:'x',name:'A',at:{mark:1},act:'sit',hands:'phone'},{op:'act',actor:'x',t:3,act:'wave'},{op:'act',actor:'x',t:5,act:'kneel'},{op:'act',actor:'x',t:6,hands:'drink'},{op:'move',actor:'x',start:8,to:{mark:2},during:'talk',act:'phone'}]);
 assert.deepEqual(r.errors,[]);const k=r.doc.actors[0].keys,at=t=>k.find(v=>Math.abs(v.t-t)<.01);assert.deepEqual([at(0).act,at(0).hands],['sit','phone']);assert.deepEqual([at(3).act,at(3).hands],['sit','wave']);assert.deepEqual([at(5).act,at(5).hands],['kneel',null]);assert.deepEqual([at(6).act,at(6).hands],['kneel','drink']);
 assert.equal(at(8).hands,'talk');assert.deepEqual([k.at(-1).act,k.at(-1).hands],['stand','phone']);assert(r.changes.some(c=>/sits·on the phone/.test(c)||/sit/.test(c)));
 assert.equal(run([{op:'actor_add',name:'B',at:{mark:1},hands:'sit'}]).errors.length,1);
 const c=run([{op:'actor_add',ref:'x',name:'A',at:{mark:1},act:'sit_ground'},{op:'camera_add',name:'C',keys:[{t:0,at:[0,1,5],look_at:{actor:'x',part:'face'}}]}]).doc.cameras[0];assert(c.keys[0].target[1]<1,c.keys[0].target[1]);
});

test('what the panels did can be said: settings and dropping later blocking',()=>{
 const d=stagePair(),a=d.actors[0],r=run([{op:'stay',actor:a.id,from:3},{op:'settings',hide_animated:true,portrait:true,person_height:3.4}],d);assert.deepEqual(r.errors,[]);
 const k=r.doc.actors[0].keys;assert.equal(k.at(-1).t,3);assert.equal(k.at(-1).act,'stand');assert.equal(r.doc.hide_animated,true);assert.equal(r.doc.portrait,true);near(r.doc.scale.units,2);
 for(const bad of [{op:'stay',actor:a.id,from:50},{op:'settings'},{op:'settings',person_height:0}])assert.equal(run([bad],d).errors.length,1);
});

test('props: a cat is built, walks, is looked at, carried and removed; nonsense is refused',()=>{
 const cat=[{shape:'sphere',size:[.18,.18,.36],at:[0,.2,0],color:'#c08a50'},{shape:'cone',size:[.05,.06,.05],at:[.05,.38,.2]}],r=run([{op:'prop_add',ref:'c',name:'猫',parts:cat,at:{mark:1},face:[5,0,0]},{op:'prop_move',prop:'c',start:1,to:{mark:2},speed:1},{op:'actor_add',ref:'x',name:'A',at:{mark:2},face:{prop:'c'}},{op:'prop_add',ref:'u',name:'伞',parts:cat,held_by:'x'},{op:'camera_add',name:'C',keys:[{t:0,at:[0,1,5],look_at:{prop:'c'}}]}]);
 assert.deepEqual(r.errors,[]);const [c,u_]=r.doc.props;assert.equal(c.keys[0].yaw,90);near(c.keys.at(-1).t,5,.01);assert.deepEqual(c.keys.at(-1).position,[4,0,0]);assert.deepEqual(u_.held,{actor:r.doc.actors[0].id,hand:'right'});assert.equal(c.parts[1].color,'#b9b4ab');
 const g=run([{op:'prop_set',prop:c.id,name:'黑猫',at:[1,0,1]},{op:'prop_remove',prop:u_.id},{op:'actor_remove',actor:r.doc.actors[0].id}],r.doc);assert.deepEqual(g.errors,[]);assert.equal(g.doc.props.length,1);assert.equal(g.doc.props[0].keys.length,1);
 for(const bad of [{parts:[]},{parts:[{shape:'mesh',size:[1,1,1]}]},{parts:[{shape:'box'}]},{parts:[{shape:'box',size:[1,-1,1]}]},{parts:cat,held_by:'no'}])assert.equal(run([{op:'prop_add',name:'x',at:{mark:1},...bad}]).errors.length,1,JSON.stringify(bad));
});

test('a point-of-view camera needs no keys and cannot be reframed',()=>{
 const d=stagePair(),a=d.actors[0],r=run([{op:'camera_add',ref:'p',name:'P',follow:{actor:a.id,mode:'pov'}},{op:'cuts',list:[{t:0,camera:'p'}]}],d);assert.deepEqual(r.errors,[]);assert.equal(r.doc.cameras[1].follow.mode,'pov');assert.equal(r.doc.cameras[1].follow.focal,28);assert(r.changes[0].includes('through the eyes of A'));
 assert.equal(run([{op:'reframe',camera:r.doc.cameras[1].id,subject:a.id,head:.2}],r.doc).errors.length,1);
});

test('things of the set can be moved, turned, hidden and put back; the ground cannot',()=>{
 const bike={id:'set:Bike',name:'Bike',nodes:['Bike','Wheel'],min:[0,0,0],max:[2,1,1]},floor={id:'set:Floor',name:'Floor',nodes:['F'],min:[-9,0,-9],max:[9,0,9],floor:true},c=ctx({group:id=>({[bike.id]:bike,[floor.id]:floor}[id])});c.marks.push({n:9,kind:'point',points:[[1,.5,.5]],stand:[[1,0,.5]],group:bike,t:0});
 let r=run([{op:'set_move',object:{mark:9},by:[1,0,0],yaw:90},{op:'set_move',object:'set:Bike',to:{mark:2}}],S.empty(),c);assert.deepEqual(r.errors,[]);assert.equal(r.doc.set.length,1);const e=r.doc.set[0];assert.deepEqual(e.pivot,[1,0,.5]);assert.deepEqual(e.move,[3,0,-.5]);assert.equal(e.yaw,90);
 r=run([{op:'set_hide',object:{mark:9}}],r.doc,c);assert.equal(r.doc.set[0].hidden,true);r=run([{op:'set_reset',object:{mark:9}}],r.doc,c);assert.deepEqual(r.doc.set,[]);
 for(const bad of [{op:'set_move',object:'set:Floor',by:[1,0,0]},{op:'set_move',object:{mark:1},by:[1,0,0]},{op:'set_hide',object:'nope'},{op:'set_move',object:'set:Bike'}])assert.equal(run([bad],S.empty(),c).errors.length,1,JSON.stringify(bad));
 assert.deepEqual(run([{op:'set_move',object:'set:Bike',by:[1,0,0]},{op:'set_move',object:'set:Bike',by:[-1,0,0]}],S.empty(),c).doc.set,[]);
});

test('a camera can go with someone already in the set, in every mode, and watch a prop',()=>{
 const g={id:'set:Student',name:'Student',nodes:['Student'],min:[0,0,0],max:[1,1.7,1]},c=ctx({instruction:'他一直看着猫',group:id=>id===g.id?g:null,thingAt:()=>({position:[0,0,0],height:1.7,yaw:Math.PI/2})});c.marks.push({n:9,kind:'point',points:[[0,1,0]],stand:[[0,0,0]],group:g,t:0});
 const cat=[{shape:'box',size:[.2,.2,.4]}],r=run([{op:'prop_add',ref:'cat',name:'猫',parts:cat,at:{mark:1}},{op:'camera_add',ref:'p',name:'P',follow:{object:{mark:9},mode:'pov',look_at:'cat'}},{op:'camera_add',name:'F',follow:{actor:'set:Student',size:'full',side:'front'}},{op:'camera_add',name:'A',keys:[{t:0,at:[0,1.5,5],look_at:{mark:9}}],follow:{object:'set:Student',mode:'aim'}},{op:'cuts',list:[{t:0,camera:'p'}]}],S.empty(),c);
 assert.deepEqual(r.errors,[]);const [p,f]=r.doc.cameras;assert.equal(p.follow.thing.id,'set:Student');assert.equal(p.follow.actor,null);assert.equal(p.follow.look,r.doc.props[0].id);assert.equal(f.follow.angle,90);assert(r.changes.some(x=>x.includes('through the eyes of Student')));
 assert.equal(run([{op:'prop_remove',prop:r.doc.props[0].id}],r.doc,c).doc.cameras[0].follow.look,null);assert.equal(run([{op:'camera_add',name:'X',follow:{object:'set:Nobody',mode:'pov'}}],S.empty(),c).errors.length,1);
});

test('a point of view is not turned to something nobody asked the person to look at',()=>{
 const g={id:'set:S',name:'S',nodes:['S'],min:[0,0,0],max:[1,1.7,1]},ops=[{op:'prop_add',ref:'cat',name:'cat',parts:[{shape:'box',size:[.2,.2,.4]}],at:{mark:1}},{op:'camera_add',name:'P',follow:{object:'set:S',mode:'pov',look_at:'cat'}}],look=i=>run(ops,S.empty(),ctx({instruction:i,group:()=>g,thingAt:()=>({position:[0,0,0],height:1.7,yaw:0})})).doc.cameras[0].follow.look;
 assert.equal(look('0-11s 都是以这个 student 第一视角拍摄'),null);assert.equal(look('shoot from the point of view of this student'),null);assert(look('第一视角，他一直盯着猫'));assert(look('his point of view, watching the cat'));
});

test('the original camera can be added as a shot, when there is one',()=>{
 const keys=[{id:'k',name:'',t:0,position:[0,1,5],target:[0,1,0],focal:35,ease:'linear',roll:0}],r=run([{op:'camera_add',ref:'s',name:'原片',source:true},{op:'cuts',list:[{t:0,camera:'s'}]}],S.empty(),ctx({source:()=>keys}));assert.deepEqual(r.errors,[]);assert.deepEqual(r.doc.cameras[0].keys,keys);
 assert.equal(run([{op:'camera_add',name:'原片',source:true}]).errors.length,1);
});

test('nothing is shot before every moment of the original video was read',()=>{
 const source={moments:[{t:.5},{t:1.5}]},reply=(watched,ops=[{op:'camera_add',name:'P',follow:{object:'set:A',mode:'pov'}}])=>D.parse(JSON.stringify({kind:'plan',message:'m',ops,watched}));
 assert.equal(D.unwatched(reply(undefined),source).length,2);assert.equal(D.unwatched(reply(undefined),null).length,0);assert.equal(D.unwatched(reply(undefined,[{op:'length',seconds:4}]),source).length,0);
 const seen=[{t:.5,see:'two people talk',people:[{who:'set:A',doing:'talks',looks_at:'set:B'}]},{t:1.5,see:'they walk off',people:[]}];assert.equal(D.unwatched(reply(seen),source).length,0);assert.equal(D.unwatched(reply(seen.slice(0,1)),source).length,1);assert.equal(D.unwatched(reply([{...seen[0],people:[]},seen[1]]),source).length,1);
});
test('a point of view looks where the video or the director says, and nowhere else',()=>{
 const group=id=>({id,name:id,nodes:['n']}),watched=[{t:1,see:'looks',people:[{who:'set:A',doing:'',looks_at:'set:B'}]}],ops=[{op:'camera_add',name:'P',follow:{object:'set:A',mode:'pov',gaze:[{t:1,at:'set:B'},{t:8,at:'set:C'}]}}],path={group,thingAt:()=>({position:[0,0,0],height:1.7,yaw:0})};
 const r=run(ops,S.empty(),ctx({...path,watched,instruction:'学生视角'})),g=r.doc.cameras[0].follow.gaze;assert.deepEqual(r.errors,[]);assert.equal(g[0].thing.id,'set:B');assert.equal(g[1].thing,null);assert.equal(r.warnings.length,1);
 const told=run(ops,S.empty(),ctx({...path,instruction:'他看着 C'}));assert.equal(told.doc.cameras[0].follow.gaze[1].thing.id,'set:C');
 assert.throws(()=>S.validate({...r.doc,cameras:[{...r.doc.cameras[0],follow:{...r.doc.cameras[0].follow,gaze:[{t:0}]}}]}));
});

test('actor, crowd and selected source keep separate representation overrides',()=>{
 const group={id:'set:Lead',name:'Lead',nodes:['Lead'],min:[0,0,0],max:[1,2,1],person:{node:'Lead'}};
 const ops=[{op:'actor_add',ref:'lead',name:'A',at:{mark:1}},{op:'crowd_add',ref:'extras',name:'People',at:{mark:5},rows:1,cols:2},
  {op:'actor_set',actor:'lead',representation:'two'},{op:'crowd_set',crowd:'extras',representation:'one'},
  {op:'person_representation',person:group.id,representation:'full'}];
 const r=run(ops,S.empty(),ctx({group:id=>id===group.id?group:null}));assert.deepEqual(r.errors,[]);
 const {actors,crowds,set}=r.doc;assert.deepEqual([actors[0].representation,crowds[0].representation,set[0].representation],['two','one','full']);
 const clear=run([{op:'actor_set',actor:actors[0].id,representation:'auto'}],r.doc);
 assert.equal(clear.doc.actors[0].representation,'auto');assert.equal(clear.doc.crowds[0].representation,'one');
 assert.equal(run([{op:'crowd_set',crowd:crowds[0].id,representation:'invalid'}],r.doc).errors.length,1);
});
test('a prop that flinches a few millimetres in a miniature set still moves',()=>{
 const base=run([{op:'prop_add',ref:'d',name:'Dog',at:[0,0,0],parts:[{shape:'box',size:[.02,.02,.04],at:[0,.01,0]}]}]).doc,id=base.props[0].id;
 const r=run([{op:'prop_move',prop:id,start:1,arrive:1.2,to:[.004,0,.003]}],base);assert.deepEqual(r.errors,[]);assert.deepEqual(r.doc.props[0].keys.at(-1).position,[.004,0,.003]);
 assert.match(run([{op:'prop_move',prop:id,start:1,arrive:1.2,to:[0,0,0]}],base).errors[0],/does not move/);
});

test('source animation inspection is distinct from authoring the cut',()=>{
 assert.equal(D.sourceAnimationIntent('当前载入的模型动画时长是多少？',15),'info');
 assert.equal(D.sourceAnimationIntent('Show me how long the loaded animation is.',15),'info');
 assert.equal(D.sourceAnimationIntent('17–18.5 秒的补拍还在吗？',15),'info');
 assert.equal(D.sourceAnimationIntent('预览源动画第 17–18.5 秒，不要加入成片。',15),'preview');
 assert.equal(D.sourceAnimationIntent('跳到 17.75 秒',15),'preview');
 assert.equal(D.sourceAnimationIntent('Expand the timeline so I can preview the source animation.',15),'preview');
 assert.equal(D.sourceAnimationIntent('Preview the pickup beyond the edit.',15),'preview');
 assert.equal(D.sourceAnimationIntent('把 17 秒的补拍插入成片。',15),null);
 assert.equal(D.sourceAnimationIntent('Preview the source animation and add a new shot to the cut.',15),null);
 assert.equal(D.sourceAnimationIntent('用 17–18.5 秒的补拍新建一个机位。',15),null);
});

test('source previews carry ordered real time ranges and no authoring operations',()=>{
 const reply=(preview)=>D.parse(JSON.stringify({kind:'preview',message:'Inspect',preview,ops:[{op:'length',seconds:19}]}));
 const range=reply({start:17.75,end:18.5});
 assert.deepEqual(range.preview,{start:17.75,end:18.5});
 assert.deepEqual(range.ops,[]);
 assert.deepEqual(reply({start:17.75,end:17.75}).preview,{start:17.75,end:17.75});
 for(const invalid of [null,{}, {start:-1,end:0}, {start:5,end:4}, {start:'17',end:18}]){
  assert.throws(()=>reply(invalid),/numeric time range/);
 }
});
