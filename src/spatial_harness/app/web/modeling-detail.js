/* Modeling fidelity is a generation request, never a viewport subdivision effect. */
(function(root){
 'use strict';
 const levels=[
  {level:1,key:'blockout',label:'粗模',description:'完整布局、主要体块和整体运动。',requirements:'建立完整空间与主要体块，先校准位置、尺度、支撑和整体运动；明确标注仍为占位的对象。'},
  {level:2,key:'structure',label:'结构',description:'清晰轮廓、门窗开口、支撑与连接。',requirements:'在正确布局上生成可辨认的轮廓与结构：门窗开口及框、桌椅支撑、栏杆连接、真实厚度。可见重要对象不能仅以包围盒结束。'},
  {level:3,key:'fine',label:'精细',description:'细化构件、截面、重复细节和接触关系。',requirements:'按原图逐物体细化轮廓、构件截面、凹槽、框饰、重复结构及接触关系；检查局部与整个场景的多视角结果。增加真实结构，不用简单加面数或平滑代替细化。'}
 ];
 const compositions={preserve:'沿用当前结构',proxy:'整体 · 1 块',head_body:'头部＋躯干 · 2 块',simple:'头身＋四肢 · 6 块',articulated:'关节式 · 含肘膝、手脚'};
 function compositionInstructions(mode){if(!Object.hasOwn(compositions,mode)||mode==='preserve')return '';return '\n本次生成的动态物体结构：'+compositions[mode]+'。应用于本次选定动态对象；未选对象时应用于场景动态主体，静态背景保持不变。'+(mode==='articulated'?'人物加入肩、肘、髋、膝的连续弯曲和手脚；动物按实际类别构造，不能套用人体。':'按所选部件数量构建，不额外增加四肢关节。')+'人物例外：一律用 previs_person.build(..., representation=\'full\') 生成完整关节标准人偶，不按块数减少部件；不要自建 arm_L、leg_L 这类非标准部件，保留身份色、pooh_previs_part 和朝向横条。'+({proxy:'所选块数只作为默认显示方式：生成后把人物 carrier 的 pooh_representation 设为 \'one\'，导演台按单块显示，用户可再切换。',head_body:'所选块数只作为默认显示方式：生成后把人物 carrier 的 pooh_representation 设为 \'two\'，导演台按头身两块显示，用户可再切换。'}[mode]||'')+'保持部件尺寸、连接和对象身份稳定，保留整体朝向、倾斜及动作节奏。缺少部件时在新的可编辑候选中补建，不能用隐藏或显示预览冒充生成；检查同帧图像和可靠空间证据。';}
 function profile(value){const n=value==null?50:Number(value),detail=Number.isFinite(n)?Math.max(0,Math.min(100,Math.round(n))):50;return {...levels[detail<34?0:detail<67?1:2],level:detail,scale:100};}
 function targetInstructions(target){return target==='renderable_3d'?'\n生成目标：带材质的可渲染 3D。灯光用 Blender 的点光、聚光或太阳光（网页会显示，强度用 Blender 常用值，如室内点光 300–1500 W、太阳 2–5）；面光源和世界环境光不会显示在网页上。依据原图恢复可见颜色、材质与表面特征，使用可导出的 PBR 材质；需要纹理时记录来源并打包，不能引用丢失的外部文件。保留可编辑物体、共享相机、布局和连续动画。按本次选定范围修改，不扩大局部编辑；不要用贴图掩盖几何缺失。输出可编辑 Blender 场景与保留材质的 GLB，并用同视角彩色渲染对照原图。未知表面明确标记推断，不承诺照片级还原。':'\n生成目标：白模。使用中性白色材质，重点重建几何、布局、轮廓及连续运动，不生成照片纹理；保留可编辑 Blender 场景与 GLB。';}
 function instructions(value){const p=profile(value?.level);return '\n用户选择的建模精细度：'+p.label+'（'+p.level+'/100，'+p.key+'）。'+p.requirements+' 在该范围内按具体数值渐进调整细节密度与细化投入，不把连续数值退化为三个固定执行档。'+' 仅应用于本次指定对象或场景范围，不扩大局部编辑。精细度与动态部件组合独立：保持用户选定组合、稳定对象身份、尺寸和连续运动，不默认增加骨骼或逐帧关节拟合；单块也可细化外形。保持共享相机/空间坐标和静态背景稳定。依原图补充可见但缺点的结构，不虚构不可见细节。完成后对照对应原图/时刻，报告实际达到的细节及未完成项；所选档位是目标，不是质量通过证明。';}
 if(typeof module!=='undefined')module.exports={profile,instructions,targetInstructions,compositionInstructions};
 root.PoohModelingDetail={profile,instructions,targetInstructions,compositionInstructions};
 if(typeof document==='undefined')return;
 const host=document.getElementById('film-advanced-body')||document.getElementById('film-compose');if(!host)return;
 const panel=document.createElement('details');panel.className='modeling-detail';
 panel.innerHTML='<summary class="modeling-detail-heading"><span>建模精细度</span><output id="modeling-detail-value" for="modeling-detail-level"></output></summary><input id="modeling-detail-level" aria-label="建模精细度" type="range" min="0" max="100" step="1" value="50" aria-describedby="modeling-detail-description modeling-detail-note"><div class="modeling-detail-stops" aria-hidden="true"><span>粗模</span><span>结构</span><span>精细</span></div><p id="modeling-detail-description"></p><small id="modeling-detail-note">松手后生成一次 · 旧版本保留 · 更精细通常耗时更长</small><small id="modeling-detail-current"></small>';
 const targetPanel=document.createElement('label');targetPanel.className='generation-target';targetPanel.innerHTML='生成目标 <select aria-label="生成目标"><option value="white_model">白模</option><option value="renderable_3d">带材质 3D</option></select><small>应用于下次生成 · 旧版本保留</small>';host.append(targetPanel,panel);const targetSelect=targetPanel.querySelector('select');
 const compositionPanel=document.createElement('label');compositionPanel.className='generation-target';const compositionSelect=document.createElement('select');compositionSelect.setAttribute('aria-label','生成动态结构');for(const [value,label] of Object.entries(compositions)){const option=document.createElement('option');option.value=value;option.textContent=label;compositionSelect.append(option);}const hint=document.createElement('small');hint.textContent='选择后点生成 · 当前模型不变';compositionPanel.append('动态结构 ',compositionSelect,hint);host.insertBefore(compositionPanel,panel);compositionSelect.onchange=()=>{try{localStorage.setItem('pooh-generation-composition:'+activeProject,compositionSelect.value);}catch{}};
 targetSelect.onchange=()=>{try{localStorage.setItem('pooh-output-target:'+activeProject,targetSelect.value);}catch{}};
 const slider=panel.querySelector('input'),output=panel.querySelector('output');let activeProject,version,committed=50,submitting=false;
 const storageKey=id=>'pooh-modeling-detail-v2:'+id;
 function selection(){return profile(slider.value);}
 function paint(){const p=selection();output.textContent='本次目标：'+p.level+'/100 · '+p.label;slider.setAttribute('aria-valuetext',p.level+'/100 '+p.label);panel.querySelector('#modeling-detail-description').textContent=p.description;}
 function refresh(){
  const id=state.project?.id||null,v=state.project?.version||null;
  if(id!==activeProject){activeProject=id;compositionSelect.value='preserve';try{const saved=localStorage.getItem('pooh-generation-composition:'+id);if(Object.hasOwn(compositions,saved))compositionSelect.value=saved;}catch{}targetSelect.value='white_model';try{if(localStorage.getItem('pooh-output-target:'+id)==='renderable_3d')targetSelect.value='renderable_3d';}catch{}let value=50;try{value=localStorage.getItem(storageKey(id))??50;}catch{}slider.value=profile(value).level;committed=Number(slider.value);paint();}
  if(v!==version){version=v;panel.querySelector('#modeling-detail-current').textContent=state.project?.actor_composition==='proxy'?'当前结果：单块粗模':'当前结果：未记录已达到的精细档位';}
  const referenceColors=state.project?.reference_materials?.enabled===true;
  if(referenceColors)targetSelect.value='renderable_3d';
  compositionSelect.disabled=!id||!!state.busy||!!state.preview;
  targetSelect.disabled=!id||!!state.busy||!!state.preview||referenceColors;
  slider.disabled=!id||!!state.busy||!!state.preview||submitting||(state.jobs||[]).some(j=>['queued','running','waiting_input'].includes(j.status));
 }
 slider.addEventListener('input',()=>{paint();try{localStorage.setItem(storageKey(activeProject),slider.value);}catch{}});
 slider.addEventListener('change',async()=>{
  const value=Number(slider.value);if(value===committed||submitting)return;
  if(!state.project||state.busy||state.preview){refresh();return;}
  submitting=true;refresh();
  try{if(await root.poohSubmitDetail())committed=value;}finally{submitting=false;refresh();}
 });
 root.poohModelDetail={compositionInstructions:(mode)=>compositionInstructions(mode||compositionSelect.value),composition:()=>compositionSelect.value,selection,instructions,refresh,target:()=>targetSelect.value,targetInstructions,
  /* Instructions about materials or light need Textured 3D because white-model runs repaint every surface white. */
  look:text=>/材质|材料|质感|颜色|上色|水|沙|草地|泥|木头|木纹|金属|玻璃|石头|石材|砖|布料|纹理|贴图|反光|透明|发光|灯|光照|光线|打光|阴影|夜景|黄昏|日落|material|texture|colou?r|light|lamp|glass|metal|wood|sand|water|grass|shadow/i.test(text||''),
  useLook(){if(targetSelect.value==='renderable_3d')return false;targetSelect.value='renderable_3d';try{localStorage.setItem('pooh-output-target:'+activeProject,'renderable_3d');}catch{}return true;}};refresh();paint();
})(typeof window==='undefined'?globalThis:window);
