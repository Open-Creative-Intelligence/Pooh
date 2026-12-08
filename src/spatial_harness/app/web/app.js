'use strict';
const $ = (id) => document.getElementById(id);
const state = {
  token: '',
  project: null,
  feedback: [],
  jobs: [],
  boot: null,
  layer: 'model',
  mode: 'orbit',
  mark: null,
  preview: null,
  busy: false
};
const viewport = $('viewport'),
  overlay = $('mark-overlay'),
  ctx = overlay.getContext('2d');
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(45, 1, 0.01, 1000);
const renderer = new THREE.WebGLRenderer({
  antialias: true,
  alpha: true,
  preserveDrawingBuffer: true
});
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.outputEncoding = THREE.sRGBEncoding;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 0.85;
renderer.domElement.setAttribute('aria-label', '可旋转和标注的三维场景');
renderer.domElement.tabIndex = 0;
renderer.domElement.setAttribute('aria-label', '三维场景：方向键或 WASD 移动，Q/E 升降，双击靠近');
viewport.insertBefore(renderer.domElement, overlay);
const hemi = new THREE.HemisphereLight(0xf6f4ff, 0x7b8292, 0.85);
scene.add(hemi);
const sun = new THREE.DirectionalLight(0xffecd3, 1.0);
sun.position.set(4, 8, 6);
scene.add(sun);
const fill = new THREE.DirectionalLight(0xc7dcff, 0.65);
fill.position.set(-5, 3, -4);
scene.add(fill);
let model = null,
  cloud = null,
  meshList = [],
  helpers = [],
  span = 5,
  yaw = 0.45,
  pitch = 0.25,
  distance = 6,
  target = new THREE.Vector3(0, 1, 0),
  gesture = null,
  lasso = [];
let projectRequest = 0,
  detailRequest = 0,
  changingVersion = null;
const projectDrafts = new Map();
let loadGeneration = 0,
  sceneLoad = null,
  toastTimer,
  pollTimer,
  lastDetailSignature = '';
const raycaster = new THREE.Raycaster();
function toast(text) {
  $('toast').textContent = text;
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($('toast').hidden = true), 4500);
}
async function workbenchFetch(path, options = {}) {
  return window.SpatialWorkbenchHTTP.request(state, path, options);
}
async function api(path, options = {}) {
  const response = await workbenchFetch(path, options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({ error: '请求失败' }));
    throw Error(body.error || '请求失败');
  }
  return response.json();
}
function assetURL(path) {
  return `/api/projects/${state.project.id}/files/${path}?v=${state.project.version}`;
}
function button(text, action, className = '') {
  const b = document.createElement('button');
  b.textContent = text;
  b.className = className;
  b.onclick = () => Promise.resolve(action()).catch((e) => toast(e.message));
  return b;
}
function el(tag, className = '', text = '') {
  const e = document.createElement(tag);
  e.className = className;
  e.textContent = text;
  return e;
}
function timeLabel(time) {
  return new Date(time * 1000).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
}
function dispose(obj) {
  if (!obj) return;
  scene.remove(obj);
  obj.traverse((n) => {
    n.geometry?.dispose();
    const mats = n.material ? (Array.isArray(n.material) ? n.material : [n.material]) : [];
    for (const m of mats) {
      for (const v of Object.values(m)) if (v?.isTexture) v.dispose();
      m.dispose();
    }
  });
}
function removeHelpers() {
  for (const h of helpers) {
    scene.remove(h);
    h.geometry?.dispose();
    h.material?.dispose();
  }
  helpers = [];
}
function draw() {
  window.spatialObjectComposition?.update();
  window.spatialDirector?.applyActors();
  window.spatialAvatars?.syncVisibility();
  camera.position.set(
    target.x + distance * Math.sin(yaw) * Math.cos(pitch),
    target.y + distance * Math.sin(pitch),
    target.z + distance * Math.cos(yaw) * Math.cos(pitch)
  );
  camera.lookAt(target);
  camera.updateMatrixWorld();
  camera.updateProjectionMatrix();
  renderer.setViewport(0, 0, viewport.clientWidth, viewport.clientHeight);
  window.spatialSceneAnimation?.applyCamera();
  window.poohSceneTools?.applyCamera();
  window.poohSourceCameras?.applyCamera();
  window.poohPhone?.applyCamera();
  const renderView = () =>
    window.poohViewportViews ? window.poohViewportViews.render() : renderer.render(scene, camera);
  if (window.poohStage?.modelFrame) window.poohStage.modelFrame(renderView);
  else renderView();
  window.spatialSourceDetails?.updatePins();
  drawOverlay();
  window.spatialDirector?.render();
  window.spatialMover?.sync();
  window.poohFilm?.render();
  window.poohPhone?.didDraw();
}
let scheduledDraw = 0;
function requestDraw() {
  if (!scheduledDraw)
    scheduledDraw = requestAnimationFrame(() => {
      scheduledDraw = 0;
      draw();
    });
}
function releaseViewCamera() {
  if (window.spatialSceneAnimation?.releaseCamera({ temporary: true })) {
    const forward = new THREE.Vector3();
    camera.getWorldDirection(forward);
    // Orbit around what is in front of the camera: the surface at the centre of the view, else the model's
    // centre along the view axis; a fixed short distance only when neither is ahead.
    let depth = null;
    raycaster.setFromCamera(new THREE.Vector2(0, 0), camera);
    const hit = raycaster.intersectObjects(
      meshList.filter((m) => m.visible),
      false
    )[0];
    if (hit) depth = hit.distance;
    else if (model) {
      const c = new THREE.Box3().setFromObject(model).getCenter(new THREE.Vector3()),
        d = c.sub(camera.position).dot(forward);
      if (d > camera.near * 8) depth = d;
    }
    distance = depth ?? Math.max(camera.near * 8, Math.min(distance, span * 0.25));
    target.copy(camera.position).addScaledVector(forward, distance);
    pitch = Math.asin(Math.max(-1, Math.min(1, -forward.y)));
    yaw = Math.atan2(-forward.x, -forward.z);
  }
}
function resize() {
  const rect = viewport.getBoundingClientRect();
  camera.aspect = rect.width / rect.height;
  camera.updateProjectionMatrix();
  renderer.setSize(rect.width, rect.height);
  overlay.width = Math.round(rect.width * devicePixelRatio);
  overlay.height = Math.round(rect.height * devicePixelRatio);
  draw();
}
new ResizeObserver(resize).observe(viewport);
function clearMark() {
  state.mark = null;
  lasso = [];
  removeHelpers();
  updateMark();
  draw();
}
function updateMark() {
  const count = state.mark?.objects?.length || 0;
  const text = state.mark
    ? state.mark.mode === 'lasso'
      ? `${state.mark.shape === 'rectangle' ? '框选' : '圈选'}区域 · ${count} 个对象`
      : `已点选 · ${state.mark.objects[0]?.name || '点云位置'}`
    : '整个场景';
  $('mark-summary').textContent = text;
  renderObjects();
  scheduleReferenceLookup();
}
function setMode(mode, { preserveCamera = false } = {}) {
  window.poohViewportViews?.beginEdit(mode);
  stopNavigation();
  if (!preserveCamera && (mode === 'orbit' || mode === 'fly')) releaseViewCamera();
  state.mode = mode;
  document
    .querySelectorAll('[data-mode]')
    .forEach((b) => b.classList.toggle('active', b.dataset.mode === mode));
  renderer.domElement.style.cursor = mode === 'orbit' || mode === 'fly' ? 'grab' : 'crosshair';
  $('view-help').textContent =
    mode === 'move'
      ? '拖动资产移动 · 可选择地面或单轴 · Esc 取消'
      : mode === 'rect'
        ? '拖动矩形框出问题区域 · 松开后输入修改要求'
        : mode === 'lasso'
          ? '按住拖动圈选可见区域 · 松开后输入修改要求'
          : mode === 'pick'
            ? '点击对象或点云位置 · 输入你希望怎么改'
            : '方向键 / WASD 移动 · Q/E 升降 · 双击靠近 · 拖动旋转';
  window.spatialMover?.sync();
  window.poohFilm?.render();
}
function fit() {
  stopNavigation();
  releaseViewCamera();
  resize();
  const visible = window.poohViewportViews?.evidence || (state.layer === 'cloud' ? cloud : model);
  if (!visible) return;
  const box = new THREE.Box3().setFromObject(visible);
  // Frame the main cloud without deleting distant reconstruction outliers.
  if (state.layer === 'cloud' && cloud.geometry.attributes.position.count > 100) {
    const a = cloud.geometry.attributes.position,
      axes = [[], [], []];
    const step = Math.max(1, Math.floor(a.count / 20000));
    for (let i = 0; i < a.count; i += step) {
      axes[0].push(a.getX(i));
      axes[1].push(a.getY(i));
      axes[2].push(a.getZ(i));
    }
    axes.forEach((values) => values.sort((a, b) => a - b));
    box.min.set(...axes.map((v) => v[Math.floor(v.length * 0.02)]));
    box.max.set(...axes.map((v) => v[Math.floor(v.length * 0.98)]));
    cloud.updateMatrixWorld(true);
    box.applyMatrix4(cloud.matrixWorld);
  }
  if (box.isEmpty()) return;
  target = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3());
  span = Math.max(size.length(), 0.01);
  if (state.layer === 'cloud' && !window.spatialAlignment) cloud.material.size = span / 280;
  yaw = 0.65;
  pitch = 0.32;
  // Fit the projected box at the chosen view, instead of its world-space diagonal.
  const back = new THREE.Vector3(
    Math.sin(yaw) * Math.cos(pitch),
    Math.sin(pitch),
    Math.cos(yaw) * Math.cos(pitch)
  );
  const right = new THREE.Vector3(Math.cos(yaw), 0, -Math.sin(yaw));
  const up = new THREE.Vector3().crossVectors(back, right);
  const tanV = Math.tan((camera.fov * Math.PI) / 360),
    tanH = tanV * camera.aspect;
  distance = 0.01;
  for (const x of [box.min.x, box.max.x])
    for (const y of [box.min.y, box.max.y])
      for (const z of [box.min.z, box.max.z]) {
        const d = new THREE.Vector3(x, y, z).sub(target);
        distance = Math.max(
          distance,
          d.dot(back) + Math.max(Math.abs(d.dot(right)) / tanH, Math.abs(d.dot(up)) / tanV) * 1.22
        );
      }
  camera.near = Math.max(span / 10000, 0.001);
  camera.far = Math.max(span * 100, 100);
  camera.updateProjectionMatrix();
  clearMark();
}
function assetRoot(obj) {
  let node = obj;
  while (node && node !== model) {
    if (node.userData?.asset_id && node.userData?.asset_label) return node;
    node = node.parent;
  }
  return null;
}
function visibleObjects() {
  if (window.poohViewportViews?.evidence) return [];
  if (state.layer === 'cloud') return cloud ? [cloud] : [];
  return [...new Set(meshList.map((obj) => assetRoot(obj) || obj))];
}
function assignIDs(root) {
  meshList = [];
  function visit(obj, path) {
    if (obj.userData?.asset_label) {
      obj.userData.spatial_id = obj.userData.spatial_id || `asset:${obj.userData.asset_id}`;
      obj.userData.display_name = obj.userData.asset_label;
    }
    if (obj.isMesh) {
      obj.userData.spatial_id = obj.userData.spatial_id || `node:${path}`;
      obj.userData.display_name = obj.name || `对象 ${path}`;
      meshList.push(obj);
    }
    obj.children.forEach((c, i) => visit(c, path + '.' + i));
  }
  visit(root, '0');
}
const gltfNodeIds = new WeakMap();
async function fetchSceneBuffer(url, signal) {
  for (const delay of [0, 500, 1500]) {
    if (delay) await new Promise((resolve) => setTimeout(resolve, delay));
    signal?.throwIfAborted();
    try {
      const response = await fetch(url, { signal });
      if (response.ok) return await response.arrayBuffer();
      if (response.status < 500 && response.status !== 408 && response.status !== 429) break;
    } catch (error) {
      if (signal?.aborted || !(error instanceof TypeError)) throw error;
    }
  }
  throw Error('场景文件无法读取');
}
async function loadGLB(url, signal) {
  const buffer = await fetchSceneBuffer(url, signal);
  return new Promise((resolve, reject) =>
    new THREE.GLTFLoader().parse(
      buffer,
      '',
      (gltf) => {
        gltf.scene.animations = gltf.animations || [];
        gltf.scene.traverse((object) => {
          const entry = gltf.parser.associations.get(object);
          if (entry?.type === 'nodes') gltfNodeIds.set(object, entry.index);
        });
        resolve(gltf.scene);
      },
      reject
    )
  );
}
async function loadPersonScene(path, signal) {
  const master = path.endsWith('/scene.glb')
    ? path.slice(0, -'scene.glb'.length) + 'editable.glb'
    : null;
  const masterUrl = master ? assetURL(master) : null;
  const published = await loadGLB(assetURL(path), signal);
  let editable = false;
  published.traverse((o) => {
    if (o.userData.pooh_editable_rig === true) editable = true;
  });
  if (editable && masterUrl) {
    try {
      const full = await loadGLB(masterUrl, signal);
      full.userData.sourceGLBPath = master;
      dispose(published);
      return full;
    } catch (error) {
      if (signal?.aborted) {
        dispose(published);
        throw error;
      }
      // Standalone GLBs also work without the optional editing master.
    }
  }
  return published;
}
function currentModelLoad() {
  const project = state.project;
  return project &&
    changingVersion !== projectRequest &&
    sceneLoad?.project === project.id &&
    sceneLoad.version === project.version &&
    sceneLoad.opening === projectRequest &&
    sceneLoad.preview === state.preview?.candidate
    ? sceneLoad
    : null;
}
function loadedModelAnimation() {
  const project = state.project,
    load = currentModelLoad();
  const status =
    load?.status ?? (project?.model || state.preview?.candidate ? 'loading' : 'unavailable');
  const clips = status === 'ready' ? load.clips : null;
  return {
    status,
    project_version: project?.version ?? null,
    model_version: status === 'ready' && load.path === project.model ? load.version : null,
    asset_kind: load?.path
      ? load.path === project.model
        ? 'published'
        : load.preview === load.path
          ? 'candidate'
          : 'temporary'
      : null,
    candidate_id: load?.candidateId ?? null,
    clips,
    duration_seconds: load?.status === 'ready' ? load.duration : null
  };
}
async function loadAssets({ reset = true, candidate = null, preparedModel = null } = {}) {
  const playback = preparedModel ? window.spatialSceneAnimation?.state() : null;
  window.poohViewportViews?.reset();
  sceneLoad?.controller.abort();
  const generation = ++loadGeneration,
    project = state.project,
    modelPath = candidate || project.model;
  const controller = new AbortController(),
    { signal } = controller;
  const load = (sceneLoad = {
    project: project.id,
    version: project.version,
    opening: projectRequest,
    path: modelPath,
    preview: state.preview?.candidate,
    candidateId: state.preview?.id,
    status: 'loading',
    clips: null,
    controller
  });
  const current = () => generation === loadGeneration && load.opening === projectRequest;
  $('loading').hidden = false;
  $('loading').innerHTML = '<span class="spinner"></span>正在打开场景…';
  try {
    const assets = await Promise.allSettled([
      preparedModel || (modelPath ? loadPersonScene(modelPath, signal) : null),
      project.cloud
        ? fetchSceneBuffer(assetURL(project.cloud), signal).then(
            (buffer) =>
              new THREE.Points(
                readPLY(buffer),
                new THREE.PointsMaterial({ size: 0.008, vertexColors: true, sizeAttenuation: true })
              )
          )
        : null
    ]);
    const failed = assets.find((asset) => asset.status === 'rejected');
    if (failed || !current()) {
      for (const asset of assets) if (asset.status === 'fulfilled') dispose(asset.value);
      if (!current()) return;
      throw failed.reason;
    }
    const [newModel, newCloud] = assets.map((asset) => asset.value);
    window.spatialObjectComposition?.dispose();
    window.spatialSceneAnimation?.dispose();
    window.poohMotion?.release(model);
    dispose(model);
    dispose(cloud);
    model = newModel;
    cloud = newCloud;
    meshList = [];
    if (model) {
      model.userData.loadedPath = modelPath;
      assignIDs(model);
      scene.add(model);
    }
    if (cloud) {
      cloud.userData = { spatial_id: 'reference-cloud', display_name: '参考点云' };
      scene.add(cloud);
    }
    if (!model && cloud) state.layer = 'cloud';
    if (!cloud && model) state.layer = 'model';
    $('model-info').textContent = model ? `${meshList.length} 个可选对象` : '尚未生成';
    $('cloud-info').textContent = cloud
      ? `${cloud.geometry.attributes.position.count.toLocaleString()} 个点`
      : '未导入点云';
    $('loading').hidden = true;
    setLayer(state.layer, false, true);
    if (reset) fit();
    else clearMark();
    $('source-status').hidden = !!model || !cloud;
    $('source-status').textContent =
      cloud && !model
        ? '点云已导入 · ' +
          cloud.geometry.attributes.position.count.toLocaleString() +
          ' 个点 · 等待生成第一版'
        : '';
    window.spatialAlignment?.loadedScene();
    window.spatialAvatars?.loadedScene();
    window.spatialMover?.loadedScene();
    window.spatialDirector?.targets();
    await window.poohDirectorToolsReady;
    if (!current()) return;
    const sceneModel = model;
    await window.spatialSceneAnimation?.loadedScene({
      modelPath,
      onModel: () => window.poohStageHealth?.begin(sceneModel)
    });
    if (!current()) return;
    load.status = sceneModel ? 'ready' : 'unavailable';
    load.clips = sceneModel
      ? (sceneModel.animations || []).map((clip) => ({
          name: clip.name,
          duration_seconds:
            Number.isFinite(clip.duration) && clip.duration >= 0 ? clip.duration : null
        }))
      : null;
    load.duration = load.clips?.every((clip) => clip.duration_seconds !== null)
      ? load.clips.reduce((end, clip) => Math.max(end, clip.duration_seconds), 0)
      : null;
    if (playback) window.spatialSceneAnimation?.restore(playback);
    window.spatialObjectComposition?.loadedScene();
    await window.poohSceneTools?.loadedScene();
    if (current()) {
      window.poohViewportViews?.loaded();
      window.workbenchReady = true;
      window.poohStageHealth?.end(sceneModel);
      window.poohReferenceMaterials?.refresh();
      draw();
    }
  } catch (error) {
    if (!current()) return;
    load.status = 'failed';
    $('loading').hidden = false;
    $('loading').textContent = '加载失败：' + error.message;
    throw error;
  }
}
function setLayer(layer, clear = true, quiet = false) {
  if ((layer === 'model' && !model) || (layer === 'cloud' && !cloud)) {
    if (!quiet) toast('当前项目没有这份素材');
    return;
  }
  state.layer = layer;
  window.poohViewportViews?.layerChanged(layer);
  if (model) model.visible = layer === 'model';
  if (cloud) cloud.visible = layer === 'cloud';
  $('model-layer').classList.toggle('active', layer === 'model');
  $('cloud-layer').classList.toggle('active', layer === 'cloud');
  $('view-title').textContent = layer === 'model' ? '重建场景' : '参考点云';
  $('view-badge').textContent = state.preview
    ? '修改预览'
    : layer === 'cloud'
      ? '参考数据'
      : '当前场景';
  window.spatialAlignment?.sync();
  if (clear) clearMark();
  else draw();
  renderObjects();
}
function renderObjects() {
  const list = $('objects');
  list.replaceChildren();
  const filter = $('object-search').value.toLowerCase();
  const all = visibleObjects();
  $('object-count').textContent = all.length;
  const selected = new Set(state.mark?.objects?.map((o) => o.id) || []);
  for (const obj of all
    .filter((o) => o.userData.display_name.toLowerCase().includes(filter))
    .slice(0, 180)) {
    const b = button(
      obj.userData.display_name,
      () => selectFromList(obj),
      'object-item' + (selected.has(obj.userData.spatial_id) ? ' selected' : '')
    );
    b.title = obj.userData.display_name;
    list.append(b);
  }
}
function objectRecord(obj) {
  const box = new THREE.Box3().setFromObject(obj);
  return {
    id: obj.userData.spatial_id,
    name: obj.userData.display_name,
    type: obj.isPoints ? 'pointcloud' : obj.userData.asset_label ? 'asset' : 'mesh',
    asset_id: obj.userData.asset_id || null,
    blender_name: obj.name,
    parts: obj.userData.asset_label
      ? meshList
          .filter((m) => assetRoot(m) === obj)
          .map((m) => ({ name: m.name, id: m.userData.spatial_id }))
      : undefined,
    bounds: { min: box.min.toArray(), max: box.max.toArray() }
  };
}
function highlight(objects, point) {
  removeHelpers();
  for (const obj of objects.slice(0, 40)) {
    const helper = new THREE.BoxHelper(obj, 0x8b7dff);
    helper.material.depthTest = false;
    helper.material.transparent = true;
    helper.material.opacity = 0.7;
    helper.renderOrder = 9;
    scene.add(helper);
    helpers.push(helper);
  }
  if (point) {
    const marker = new THREE.Mesh(
      new THREE.SphereGeometry(
        Math.min(span * 0.006, camera.position.distanceTo(point) * 0.006),
        12,
        8
      ),
      new THREE.MeshBasicMaterial({ color: 0x8b7dff, depthTest: false })
    );
    marker.position.copy(point);
    marker.renderOrder = 10;
    scene.add(marker);
    helpers.push(marker);
  }
}
function cameraRecord() {
  return {
    position: camera.position.toArray(),
    target: target.toArray(),
    up: camera.up.toArray(),
    quaternion: camera.quaternion.toArray(),
    projection: camera.projectionMatrix.toArray(),
    matrix_world: camera.matrixWorld.toArray(),
    fov: camera.fov,
    near: camera.near,
    far: camera.far,
    viewport: { width: viewport.clientWidth, height: viewport.clientHeight },
    orbit: { yaw, pitch, distance },
    animation: window.spatialSceneAnimation?.state() || null,
    coordinates: 'glTF world, Y up'
  };
}
function projectedToScreen(p) {
  const v = renderer.getViewport(new THREE.Vector4()),
    s = renderer.getSize(new THREE.Vector2());
  return [(v.x + (p.x + 1) * 0.5 * v.z) / s.x, (s.y - v.y - (p.y + 1) * 0.5 * v.w) / s.y];
}
function pointToScreen(point) {
  return projectedToScreen(point.clone().project(camera));
}
function screenToRender(x, y) {
  const v = renderer.getViewport(new THREE.Vector4()),
    s = renderer.getSize(new THREE.Vector2());
  return [(x * s.x - v.x) / v.z, (y * s.y - (s.y - v.y - v.w)) / v.w];
}
function screenHit(x, y) {
  const p = screenToRender(x, y);
  return p.some((n) => n < 0 || n > 1) ? null : hitAt(...p);
}
function selectFromList(obj) {
  if (state.preview) {
    toast('请先接受修改或返回当前场景');
    return;
  }
  const center = new THREE.Box3().setFromObject(obj).getCenter(new THREE.Vector3());
  state.mark = {
    mode: 'pick',
    objects: [objectRecord(obj)],
    samples: [
      {
        object_id: obj.userData.spatial_id,
        point: center.toArray(),
        screen: pointToScreen(center),
        source: 'object_bounds_center'
      }
    ],
    polygon: []
  };
  highlight([obj], center);
  updateMark();
  draw();
}
function hitAt(x, y) {
  raycaster.params.Points.threshold = span * 0.004;
  raycaster.setFromCamera(new THREE.Vector2(x * 2 - 1, 1 - y * 2), camera);
  if (window.poohViewportViews?.evidence)
    return raycaster.intersectObject(window.poohViewportViews.evidence, true)[0] || null;
  const hits = raycaster.intersectObjects(
    state.layer === 'cloud' ? (cloud ? [cloud] : []) : meshList,
    false
  );
  return hits.find((h) => {
    let o = h.object;
    while (o) {
      if (!o.visible) return false;
      o = o.parent;
    }
    return true;
  });
}

// Navigation is scoped to the focused viewport, so typing never moves the camera.
const navigationKeys = new Set();
let navigationFrame = 0,
  focusFrame = 0,
  navigationTime = 0;
function stopNavigation() {
  if (typeof zoomGoal !== 'undefined') {
    cancelAnimationFrame(zoomFrame);
    zoomFrame = 0;
    zoomGoal = null;
  }
  navigationKeys.clear();
  cancelAnimationFrame(navigationFrame);
  cancelAnimationFrame(focusFrame);
  navigationFrame = focusFrame = 0;
  navigationTime = 0;
}
function navigateFrame(now) {
  if (document.activeElement !== renderer.domElement || document.querySelector('dialog[open]')) {
    stopNavigation();
    return;
  }
  const dt = Math.min((now - navigationTime) / 1000, 0.05);
  navigationTime = now;
  const forward =
    Number(navigationKeys.has('w') || navigationKeys.has('arrowup')) -
    Number(navigationKeys.has('s') || navigationKeys.has('arrowdown'));
  const right =
    Number(navigationKeys.has('d') || navigationKeys.has('arrowright')) -
    Number(navigationKeys.has('a') || navigationKeys.has('arrowleft'));
  const up = Number(navigationKeys.has('e')) - Number(navigationKeys.has('q'));
  const delta = new THREE.Vector3(
    -Math.sin(yaw) * forward + Math.cos(yaw) * right,
    up,
    -Math.cos(yaw) * forward - Math.sin(yaw) * right
  );
  const speed =
    Math.max(span * 0.002, Math.min(distance * 0.7, span * 0.15)) *
    (navigationKeys.has('shift') ? 3 : 1);
  if (delta.lengthSq()) {
    target.addScaledVector(delta.normalize(), speed * dt);
    draw();
  }
  if (navigationKeys.size) navigationFrame = requestAnimationFrame(navigateFrame);
  else navigationFrame = 0;
}
renderer.domElement.addEventListener('keydown', (e) => {
  const key = e.key.toLowerCase();
  if (
    e.ctrlKey ||
    e.metaKey ||
    e.altKey ||
    ![
      'w',
      'a',
      's',
      'd',
      'q',
      'e',
      'arrowup',
      'arrowdown',
      'arrowleft',
      'arrowright',
      'shift'
    ].includes(key)
  )
    return;
  if (document.querySelector('dialog[open]')) return;
  e.preventDefault();
  releaseViewCamera();
  cancelAnimationFrame(focusFrame);
  navigationKeys.add(key);
  if (!navigationFrame) {
    navigationTime = performance.now();
    navigationFrame = requestAnimationFrame(navigateFrame);
  }
});
document.addEventListener('keyup', (e) => navigationKeys.delete(e.key.toLowerCase()));
renderer.domElement.addEventListener('blur', stopNavigation);
window.addEventListener('blur', stopNavigation);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) stopNavigation();
});
renderer.domElement.addEventListener('dblclick', (e) => {
  if (!['orbit', 'fly'].includes(state.mode)) return;
  e.preventDefault();
  stopNavigation();
  releaseViewCamera();
  renderer.domElement.focus({ preventScroll: true });
  const hit = screenHit(...localPosition(e));
  if (!hit) return;
  const box = new THREE.Box3().setFromObject(hit.object),
    size = box.getSize(new THREE.Vector3());
  const objectSpan = size.length(),
    local = hit.object.isPoints || objectSpan > span * 0.45;
  const destination = local ? hit.point.clone() : box.getCenter(new THREE.Vector3());
  const radius = local
    ? Math.max(span * 0.008, distance * 0.1)
    : Math.max(objectSpan * 0.5, span * 0.0001);
  const endDistance = Math.max(
    camera.near * 4,
    (radius / Math.sin((camera.fov * Math.PI) / 360) / Math.min(camera.aspect, 1)) * 1.12
  );
  const startTarget = target.clone(),
    startDistance = distance,
    start = performance.now();
  function approach(now) {
    const t = Math.min(1, (now - start) / 420),
      ease = 1 - Math.pow(1 - t, 3);
    target.lerpVectors(startTarget, destination, ease);
    distance = startDistance + (endDistance - startDistance) * ease;
    draw();
    if (t < 1) focusFrame = requestAnimationFrame(approach);
    else focusFrame = 0;
  }
  focusFrame = requestAnimationFrame(approach);
});

function recordHit(hit, x, y) {
  return {
    object_id: hit.object.userData.spatial_id,
    point: hit.point.toArray(),
    screen: [x, y],
    vertex_index: hit.index ?? null,
    face_index: hit.faceIndex ?? null,
    source: 'visible_raycast'
  };
}
function pick(x, y) {
  const hit = screenHit(x, y);
  if (!hit) {
    clearMark();
    toast('这里没有命中对象，请换一个位置');
    return;
  }
  state.mark = {
    mode: 'pick',
    objects: [objectRecord(hit.object)],
    samples: [recordHit(hit, x, y)],
    polygon: []
  };
  highlight([hit.object], hit.point);
  updateMark();
  draw();
}
function inside(point, polygon) {
  let result = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const a = polygon[i],
      b = polygon[j];
    if (
      a[1] > point[1] !== b[1] > point[1] &&
      point[0] < ((b[0] - a[0]) * (point[1] - a[1])) / (b[1] - a[1]) + a[0]
    )
      result = !result;
  }
  return result;
}
function finishLasso() {
  if (lasso.length < 4) {
    lasso = [];
    draw();
    return;
  }
  const polygon = lasso.filter((_, i) => i % Math.max(1, Math.ceil(lasso.length / 180)) === 0);
  lasso = [];
  const xs = polygon.map((p) => p[0]),
    ys = polygon.map((p) => p[1]);
  const minX = Math.min(...xs),
    maxX = Math.max(...xs),
    minY = Math.min(...ys),
    maxY = Math.max(...ys);
  const samples = [],
    objects = new Map();
  if (state.layer === 'cloud' && cloud) {
    const positions = cloud.geometry.attributes.position;
    const p = new THREE.Vector3();
    const cells = new Map();
    for (let i = 0; i < positions.count; i++) {
      p.fromBufferAttribute(positions, i).applyMatrix4(cloud.matrixWorld);
      const world = p.clone();
      p.project(camera);
      if (p.z < -1 || p.z > 1) continue;
      const [x, y] = projectedToScreen(p);
      if (x < minX || x > maxX || y < minY || y > maxY || !inside([x, y], polygon)) continue;
      const key =
        Math.floor((x * viewport.clientWidth) / 8) +
        ',' +
        Math.floor((y * viewport.clientHeight) / 8);
      const prev = cells.get(key);
      if (!prev || p.z < prev.depth)
        cells.set(key, {
          depth: p.z,
          object_id: 'reference-cloud',
          point: world.toArray(),
          screen: [x, y],
          vertex_index: i,
          source: 'projected_front_point_sample'
        });
    }
    const candidates = [...cells.values()];
    const stride = Math.max(1, Math.ceil(candidates.length / 256));
    for (let i = 0; i < candidates.length; i += stride) {
      const { depth, ...sample } = candidates[i];
      samples.push(sample);
    }
    if (samples.length) objects.set('reference-cloud', cloud);
  } else {
    for (let iy = 0; iy < 16; iy++)
      for (let ix = 0; ix < 16; ix++) {
        const x = minX + ((ix + 0.5) / 16) * (maxX - minX),
          y = minY + ((iy + 0.5) / 16) * (maxY - minY);
        if (!inside([x, y], polygon)) continue;
        const hit = screenHit(x, y);
        if (hit) {
          samples.push(recordHit(hit, x, y));
          objects.set(hit.object.userData.spatial_id, hit.object);
        }
      }
  }
  if (!samples.length) toast('该区域没有命中表面；仍会保存框选与视角，请描述需要补全的内容');
  state.mark = {
    mode: 'lasso',
    shape: state.mode === 'rect' ? 'rectangle' : 'freehand',
    polygon,
    objects: [...objects.values()].map(objectRecord),
    samples,
    coverage: 'visible surface sampling; not a precise segmentation mask'
  };
  highlight([...objects.values()]);
  updateMark();
  draw();
  $('instruction').focus();
}
function drawOverlay(targetCtx = ctx, width = overlay.width, height = overlay.height) {
  targetCtx.clearRect(0, 0, width, height);
  const polygon = lasso.length ? lasso : state.mark?.mode === 'lasso' ? state.mark.polygon : [];
  if (polygon.length) {
    targetCtx.beginPath();
    polygon.forEach((p, i) =>
      i
        ? targetCtx.lineTo(p[0] * width, p[1] * height)
        : targetCtx.moveTo(p[0] * width, p[1] * height)
    );
    if (!lasso.length || state.mode === 'rect') targetCtx.closePath();
    targetCtx.fillStyle = 'rgba(139,125,255,.14)';
    targetCtx.strokeStyle =
      state.mode === 'rect' || state.mark?.shape === 'rectangle' ? '#8b7dff' : '#8b7dff';
    targetCtx.lineWidth = 2 * (width / viewport.clientWidth);
    if (!lasso.length) targetCtx.fill();
    targetCtx.stroke();
  }
  if (state.mark?.mode === 'pick') {
    const p = state.mark.samples[0]?.screen;
    if (p) {
      targetCtx.beginPath();
      targetCtx.arc(
        p[0] * width,
        p[1] * height,
        (9 * width) / viewport.clientWidth,
        0,
        Math.PI * 2
      );
      targetCtx.strokeStyle = '#b4abff';
      targetCtx.lineWidth = 2;
      targetCtx.stroke();
    }
  }
}
function screenshot() {
  draw();
  const max = 1400,
    ratio = Math.min(1, max / renderer.domElement.width, max / renderer.domElement.height);
  const c = document.createElement('canvas');
  c.width = Math.round(renderer.domElement.width * ratio);
  c.height = Math.round(renderer.domElement.height * ratio);
  const g = c.getContext('2d');
  g.fillStyle = '#292e38';
  g.fillRect(0, 0, c.width, c.height);
  g.drawImage(renderer.domElement, 0, 0, c.width, c.height);
  const marks = document.createElement('canvas');
  marks.width = c.width;
  marks.height = c.height;
  drawOverlay(marks.getContext('2d'), c.width, c.height);
  g.drawImage(marks, 0, 0);
  return c.toDataURL('image/png');
}
function localPosition(e) {
  const r = renderer.domElement.getBoundingClientRect();
  return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height];
}
renderer.domElement.addEventListener('pointerdown', (e) => {
  if (state.preview && !['orbit', 'fly'].includes(state.mode)) {
    toast('修改预览中，请先接受或返回');
    return;
  }
  stopNavigation();
  renderer.domElement.focus({ preventScroll: true });
  const p = localPosition(e);
  gesture = { last: p, start: p, button: e.button, moved: false };
  renderer.domElement.setPointerCapture(e.pointerId);
  if (state.mode === 'lasso' || state.mode === 'rect') {
    clearMark();
    lasso = [p];
  }
}); // orbit: a drag keeps the selection; a plain click clears it (pointerup)
renderer.domElement.addEventListener('pointermove', (e) => {
  if (!gesture) return;
  const p = localPosition(e),
    dx = p[0] - gesture.last[0],
    dy = p[1] - gesture.last[1];
  if (Math.hypot(p[0] - gesture.start[0], p[1] - gesture.start[1]) > 0.005) gesture.moved = true;
  if (['orbit', 'fly'].includes(state.mode)) {
    if (!gesture.moved) return;
    releaseViewCamera();
    const eye = camera.position.clone();
    if (e.shiftKey || gesture.button === 2) {
      target.addScaledVector(
        new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 0),
        -dx * distance * camera.aspect
      );
      target.addScaledVector(
        new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 1),
        dy * distance
      );
    } else {
      yaw -= dx * 5;
      pitch = Math.max(-1.45, Math.min(1.45, pitch + dy * 4));
      if (state.mode === 'fly')
        target
          .copy(eye)
          .sub(
            new THREE.Vector3(
              Math.sin(yaw) * Math.cos(pitch),
              Math.sin(pitch),
              Math.cos(yaw) * Math.cos(pitch)
            ).multiplyScalar(distance)
          );
    }
    requestDraw();
  } else if (state.mode === 'rect') {
    const a = gesture.start;
    const x = Math.max(0, Math.min(1, p[0])),
      y = Math.max(0, Math.min(1, p[1]));
    lasso = [a, [x, a[1]], [x, y], [a[0], y]];
    drawOverlay();
  } else if (state.mode === 'lasso') {
    lasso.push([Math.max(0, Math.min(1, p[0])), Math.max(0, Math.min(1, p[1]))]);
    drawOverlay();
  }
  gesture.last = p;
});
renderer.domElement.addEventListener('pointerup', (e) => {
  if (!gesture) return;
  const moved = gesture.moved;
  gesture = null;
  if (state.mode === 'orbit' && !moved && state.mark && e.button === 0) clearMark();
  if (state.mode === 'pick' && !moved) pick(...localPosition(e));
  if (state.mode === 'lasso' || state.mode === 'rect') finishLasso();
});
renderer.domElement.addEventListener('pointercancel', () => {
  gesture = null;
  lasso = [];
  draw();
});
renderer.domElement.addEventListener('contextmenu', (e) => e.preventDefault());
let zoomGoal = null,
  zoomFrame = 0;
renderer.domElement.addEventListener(
  'wheel',
  (e) => {
    e.preventDefault();
    releaseViewCamera();
    if (state.mark) clearMark();
    if (state.mode === 'fly') {
      const direction = new THREE.Vector3();
      camera.getWorldDirection(direction);
      target.addScaledVector(direction, -e.deltaY * Math.max(span * 0.0002, distance * 0.001));
      requestDraw();
      return;
    }
    zoomGoal = Math.max(
      Math.max(span / 10000, camera.near * 4),
      Math.min(
        span * 15,
        (zoomGoal ?? distance) * Math.exp(Math.max(-150, Math.min(150, e.deltaY)) * 0.001)
      )
    );
    if (!zoomFrame) {
      let last = performance.now();
      const tick = (now) => {
        const alpha = 1 - Math.exp(-Math.min(now - last, 50) / 45);
        last = now;
        distance += (zoomGoal - distance) * alpha;
        draw();
        if (Math.abs(zoomGoal - distance) > Math.max(0.00001, span * 0.00001))
          zoomFrame = requestAnimationFrame(tick);
        else {
          distance = zoomGoal;
          zoomGoal = null;
          zoomFrame = 0;
        }
      };
      zoomFrame = requestAnimationFrame(tick);
    }
  },
  { passive: false }
);
renderer.domElement.addEventListener('pointercancel', () => {
  gesture = null;
  lasso = [];
  requestDraw();
});

function isAccountAgent(provider = $('backend').value) {
  return provider === 'minimax' || provider === 'deepseek-harness';
}
function modelReady() {
  if (!state.boot?.execution_enabled) return false;
  if ($('backend').value === 'codex') return !!state.codex?.execution_ready;
  if (isAccountAgent()) return !!state.agents?.[$('backend').value]?.execution_ready;
  const provider = state.boot.providers.find((p) => p.provider === $('backend').value);
  return !!provider?.key_configured;
}
function updateProviderUI() {
  const ready = modelReady();
  window.poohCodexModels?.status(state.codex || {}, $('backend').value === 'codex');
  if (isAccountAgent()) {
    $('agent-engine').value = 'acp';
    const connection = state.agents?.[$('backend').value];
    $('connection-status').textContent = ready ? 'Agent 账号已连接' : '请连接 Agent 账号';
    $('model-summary').textContent = $('backend').selectedOptions[0].text + ' · 模型设置';
    $('provider-note').textContent = connection?.message || '在账号与连接中检查官方客户端登录，无需填写 API Key。';
    $('submit-feedback').textContent = ready ? '生成 ↑' : '保存 ↑';
    $('submit-hint').textContent = ready ? '修改后可预览和撤回' : '未连接模型 · 仅保存反馈';
    renderFeedback();
    return;
  }
  if ($('backend').value === 'codex') {
    $('agent-engine').value = 'codex';
    $('connection-status').textContent = ready
      ? 'Codex · 已连接 ChatGPT'
      : 'Codex · 请连接 ChatGPT';
    $('model-summary').textContent =
      'Codex · ' + (window.poohCodexModels?.label() || '默认模型') + ' · 模型设置';
    $('provider-note').textContent = ready
      ? '使用 ChatGPT 的 Codex 连接，按白模 Skill 编辑独立副本。套餐额度以实际运行为准。'
      : '打开“账号与连接”完成登录；无需在此填写 API Key。';
    $('submit-feedback').textContent = ready ? '生成 ↑' : '保存 ↑';
    $('submit-hint').textContent = ready
      ? 'Codex 修改后可预览和撤回'
      : '未连接 ChatGPT · 仅保存反馈';
    renderFeedback();
    return;
  }
  $('agent-engine').value = 'opencode';
  $('connection-status').textContent =
    state.connection?.blender?.ok === false
      ? ready
        ? '模型已配置 · Blender 启动失败'
        : '未连接模型 · Blender 启动失败'
      : ready
        ? '模型已配置'
        : '未连接模型 · 当前仅保存反馈';
  $('model-summary').textContent =
    `${$('backend').selectedOptions[0].text}${$('backend').value === 'openai' ? ' · ' + (state.connection?.model || state.boot?.providers?.find((p) => p.provider === 'openai')?.model || '未选择') : ''} · 模型设置`;
  $('provider-note').textContent = !state.boot?.execution_enabled
    ? '当前为标注模式；服务启动时可开启 Agent 执行。'
    : ready
      ? '已检测到本地配置。真实额度与模型可用性以平台为准。'
      : '尚未配置所选服务的 API Key。你可以先保存反馈，配置后运行。';
  if ($('backend').value === 'claude') {
    $('connection-status').textContent = ready
      ? 'Claude Code · 使用本机登录'
      : 'Claude Code · 尚未安装';
    $('provider-note').textContent = ready
      ? '使用本机 Claude Code 登录与额度；安装已检测，登录状态会在运行时验证。'
      : '请先安装 Claude Code 或设置 CLAUDE_BIN。';
  }
  $('submit-feedback').textContent = ready ? '生成 ↑' : '保存 ↑';
  $('submit-hint').textContent = ready ? '修改后可预览和撤回' : '未连接模型 · 仅保存反馈';
  renderFeedback();
}
window.poohRefreshProviderUI = updateProviderUI;
window.poohSetCodexStatus = function (value) {
  state.codex = {
    connected: !!value.connected,
    execution_ready: !!value.execution_ready,
    busy: !!value.busy
  };
  // Signed in to ChatGPT and no other model is set up: use Codex without asking for a second step.
  if (state.codex.execution_ready && $('backend').value !== 'codex' && !isAccountAgent() && !modelReady()) {
    $('backend').value = 'codex';
    try {
      localStorage.setItem('pooh-execution-backend', 'codex');
    } catch {}
  }
  updateProviderUI();
  window.poohChat?.render();
};
window.poohUseCodex = function () {
  $('backend').value = 'codex';
  try {
    localStorage.setItem('pooh-execution-backend', 'codex');
  } catch {}
  updateProviderUI();
  $('instruction').focus();
};
async function refreshCodexConnection() {
  try {
    window.poohSetCodexStatus(await api('/api/codex/connection'));
  } catch (error) {
    window.poohSetCodexStatus({});
    if ($('backend').value === 'codex') $('provider-note').textContent = error.message;
  }
}
async function refreshBootstrap() {
  const boot = await api('/api/bootstrap');
  state.token = boot.token;
  state.boot = boot;
  $('agent-engine').value = 'opencode';
  const select = $('projects');
  select.replaceChildren();
  for (const p of boot.projects) {
    const option = document.createElement('option');
    option.value = p.id;
    option.textContent = p.title;
    select.append(option);
  }
  if (state.project) select.value = state.project.id;
  const connection = await api('/api/connection');
  state.connection = connection;
  if (connection.connected && !state.connectionInitialized && $('backend').value !== 'codex' && !isAccountAgent()) {
    $('backend').value = connection.provider || 'openrouter';
    $('orchestrator').value = connection.provider || 'openrouter';
  }
  state.connectionInitialized = true;
  updateProviderUI();
  renderProjectList();
  if ($('backend').value === 'codex') refreshCodexConnection();
  if (isAccountAgent()) window.poohAgentAccounts?.refresh($('backend').value);
  return boot;
}
async function openProject(id, candidateId = null) {
  if (window.poohPhone?.info().recording) {
    toast('请先停止手机录制');
    return;
  }
  window.poohHome?.hide();
  const request = ++projectRequest;
  sceneLoad?.controller.abort();
  if (state.project) projectDrafts.set(state.project.id, $('instruction').value);
  clearInterval(pollTimer);
  state.preview = null;
  state.mark = null;
  referenceCrop = null;
  referenceCropEditing = false;
  referenceCropStart = null;
  lastDetailSignature = '';
  const detail = await api(`/api/projects/${id}`);
  if (request !== projectRequest) return;
  state.project = detail.project;
  if (!document.body.classList.contains('home-open')) window.poohHome?.projectAddress(id);
  window.poohProjectFiles?.refresh(state.project);
  $('instruction').value = projectDrafts.get(id) || '';
  try {
    localStorage.setItem('spatial-last-project', id);
  } catch {}
  renderProjectList();
  state.feedback = detail.feedback;
  state.jobs = detail.jobs;
  $('reference-attached').checked = false;
  renderReferences();
  state.preview = latestPendingPreview(candidateId);
  if (candidateId && !state.preview) toast('所选候选状态已变化，请查看项目记录');
  state.layer = state.preview || state.project.model ? 'model' : 'cloud';
  setProjectUI();
  await loadAssets({ candidate: state.preview?.candidate });
  if (request !== projectRequest) return;
  renderFeedback();
  renderVersions();
  pollTimer = setInterval(poll, 1800);
}
function latestPendingPreview(id = null) {
  const pending = state.jobs.filter(
    (j) => j.status === 'review' && j.candidate && j.base_version === state.project.version
  );
  if (id) return pending.find((j) => j.id === id) || null;
  return pending.sort((a, b) => b.created_at - a.created_at)[0] || null;
}
function setProjectUI() {
  window.poohVideoBreakdown?.projectChanged(state.project);
  window.poohSceneCompletion?.refresh();
  window.poohAnnotations?.refresh();
  window.spatialVideoDownloads?.refresh(state.project);
  $('project-title').textContent = state.project.title;
  $('version-label').textContent = `版本 ${state.project.history.length}`;
  $('projects').value = state.project.id;
  $('review-bar').hidden = !state.preview;
  $('review-message').textContent = state.preview?.needs_manual_review
    ? '生成结果 · 待确认（视觉检查仍有问题）'
    : '生成结果 · 待确认';
  $('feedback-form').style.opacity = state.preview ? '.5' : '1';
  $('submit-feedback').disabled = !!state.preview;
}
let pollInFlight = false;
async function refreshProjectDetail({ showNewPreview = true, clearPreview = false } = {}) {
  const id = state.project.id,
    opening = projectRequest,
    request = ++detailRequest;
  const current = () => opening === projectRequest && request === detailRequest;
  const detail = await api('/api/projects/' + id);
  if (!current()) return;
  const previousReviews = new Set(state.jobs.filter((j) => j.status === 'review').map((j) => j.id));
  const signature = JSON.stringify([detail.feedback, detail.jobs]);
  if (signature !== lastDetailSignature) {
    state.feedback = detail.feedback;
    state.jobs = detail.jobs;
    renderFeedback();
    lastDetailSignature = signature;
  }
  if (detail.project.version !== state.project.version || (clearPreview && state.preview)) {
    state.project = detail.project;
    state.preview = null;
    setProjectUI();
    renderVersions();
    await loadAssets({ reset: false });
  } else {
    state.project.comparison_video = detail.project.comparison_video;
    state.project.h3_generation = detail.project.h3_generation;
    state.project.h3_generation_variants = detail.project.h3_generation_variants;
    window.spatialVideoDownloads?.refresh(detail.project);
  }
  if (showNewPreview && current() && !state.preview) {
    const pending = latestPendingPreview();
    if (pending && !previousReviews.has(pending.id)) await previewJob(pending);
  }
}
async function poll() {
  if (!state.project || pollInFlight || changingVersion === projectRequest || document.hidden)
    return;
  pollInFlight = true;
  try {
    await refreshProjectDetail();
  } catch (error) {
    /* Keep the existing scene on a transient local connection error. */
  } finally {
    pollInFlight = false;
  }
}
async function changeProjectVersion(action) {
  const opening = projectRequest;
  if (changingVersion === opening) return false;
  changingVersion = opening;
  ++detailRequest;
  try {
    await action();
    if (opening !== projectRequest) return false;
    await refreshProjectDetail({ showNewPreview: false, clearPreview: true });
    return opening === projectRequest;
  } finally {
    if (changingVersion === opening) changingVersion = null;
  }
}
function appendFeedbackJob(card, job) {
  if (job.status === 'waiting_input') card.append(diagnosisChoices(job));
  if (job.diagnosis_usage) {
    const calls = job.diagnosis_usage.calls.length;
    card.append(el('div', 'small', '诊断模型：' + calls + ' 次调用 · 费用尚未完整计价'));
  }
  if (job.usage) {
    card.append(el('div', 'small', usageSummary(job.usage)));
    const details = document.createElement('details');
    details.append(
      el('summary', 'small', 'Token 用量明细'),
      el('div', 'small', usageBreakdown(job.usage))
    );
    card.append(details);
  }
  if (job.scope_validation) {
    const labels = {
      passed: '通过',
      failed: '未通过',
      unknown: '数据不足，需人工检查',
      not_applicable: '整个场景'
    };
    card.append(
      el('div', 'small', '修改范围检查：' + (labels[job.scope_validation.status] || '未知'))
    );
  }
  if (job.scope_expansions?.length) {
    const expanded = job.scope_expansions.map((x) => x.objects.join('、') + '（' + x.reason + '）');
    card.append(el('div', 'small', 'Agent 扩展了修改范围，请重点检查：' + expanded.join('；')));
  }
  if (job.visual_review) {
    const review = job.visual_review;
    const status = review.acceptable
      ? '视觉检查通过（仍需人工确认）'
      : '视觉检查仍有问题，请人工检查';
    card.append(el('div', 'job-event', status + ' · ' + (review.issues || []).join('；')));
  }
  const statusLabels = { queued: '等待执行', running: 'Agent 正在处理' };
  card.append(el('div', 'job-status', job.message || statusLabels[job.status] || job.status));
  for (const event of job.events.slice(-12)) {
    const time = new Date(event.time * 1000).toLocaleTimeString();
    card.append(el('div', 'job-event', time + ' · ' + event.message));
  }
  if (job.status === 'review') {
    const actions = el('div', 'card-actions');
    actions.append(
      button('预览修改', () => previewJob(job)),
      button('接受修改', () => jobAction(job, 'accept'), 'accept'),
      button('舍弃', () => jobAction(job, 'reject'))
    );
    card.append(actions);
  }
  if (job.output) {
    const report = document.createElement('details');
    report.append(el('summary', 'small', '执行报告'), el('div', 'job-output', job.output));
    card.append(report);
  }
}
function renderFeedback() {
  if (
    document.activeElement?.closest?.('.diagnosis-question') &&
    state.jobs.some((job) => job.status === 'waiting_input')
  )
    return;
  renderActivity();
  const list = $('feedback-list');
  list.replaceChildren();
  document.querySelector('.welcome').hidden = state.feedback.length > 0;

  for (const record of state.feedback) {
    const card = el('article', 'feedback-card');
    const meta = el('div', 'feedback-meta');
    meta.append(el('span', '', '你的反馈'), el('span', '', timeLabel(record.created_at)));
    card.append(meta, el('p', '', record.instruction));

    const image = document.createElement('img');
    image.className = 'feedback-image';
    image.src = assetURL(record.screenshot);
    image.alt = '提交时的标记与视角';
    image.onclick = () => restoreMark(record);
    card.append(image);

    const mark = record.mark;
    let markLabel = '整个场景';
    if (mark.mode === 'lasso') {
      const shape = mark.shape === 'rectangle' ? '框选' : '圈选';
      markLabel = shape + ' · ' + (mark.objects?.length || 0) + ' 个对象';
    } else if (mark.mode === 'pick') {
      markLabel = '点选 · ' + (mark.objects?.[0]?.name || '空间位置');
    }
    card.append(el('div', 'tag', markLabel));
    for (const ref of record.references || []) {
      const link = el('a', 'reference-link', '参考图：' + ref.name);
      link.href = assetURL(ref.path);
      link.target = '_blank';
      link.rel = 'noopener';
      card.append(link);
    }
    for (const region of mark.reference_regions || []) {
      const target = region.target || '选定区域';
      const note = region.note ? ' · ' + region.note : '';
      const video = region.source_video
        ? ' · ' + region.source_video.time_seconds.toFixed(2) + ' 秒'
        : '';
      card.append(el('div', 'small', '重点参考：' + target + note + video));
    }
    if (mark.reference_region)
      card.append(button('查看参考区域', () => showSavedReferenceCrop(record)));

    const jobs = state.jobs.filter((job) => job.feedback_id === record.id);
    const active = jobs.some((job) =>
      ['queued', 'running', 'review', 'waiting_input'].includes(job.status)
    );
    const run = button('运行 Agent', () => runFeedback(record));
    run.disabled = !modelReady() || active || record.version !== state.project.version;
    const actions = el('div', 'card-actions');
    actions.append(
      button('查看标记', () => restoreMark(record)),
      button('下载反馈', () => downloadJSON(record)),
      run
    );
    card.append(actions);
    for (const job of jobs) appendFeedbackJob(card, job);
    list.append(card);
  }
}
function renderVersions() {
  const list = $('versions'),
    tr = window.poohI18n.t;
  list.replaceChildren();
  for (const version of [...state.project.history].reverse()) {
    const card = el('div', 'version-card'),
      current = version.id === state.project.version;
    card.append(
      el('strong', '', tr(version.label) + (current ? ' · ' + tr('Current') : '')),
      el('small', '', window.poohI18n.dateTime(version.time))
    );
    if (!current)
      card.append(
        button(tr('Restore this version'), async () => {
          const id = state.project.id;
          if (
            await changeProjectVersion(() =>
              api(`/api/projects/${id}/restore`, {
                method: 'POST',
                body: JSON.stringify({ version: version.id })
              })
            )
          )
            toast(tr('Version restored. The previous version is still available.'));
        })
      );
    list.append(card);
  }
}
function restoreMark(record) {
  if (record.version !== state.project.version) {
    toast('这是旧版本的标记。可查看截图，或先恢复对应版本。');
    return;
  }
  if (state.preview) {
    toast('请先返回当前场景');
    return;
  }
  setHistoryOpen(false);
  setLayer(record.layer);
  const c = record.camera;
  target.fromArray(c.target);
  if (c.orbit) {
    yaw = c.orbit.yaw;
    pitch = c.orbit.pitch;
    distance = c.orbit.distance;
  }
  camera.fov = c.fov;
  camera.updateProjectionMatrix();
  state.mark = record.mark.mode === 'none' ? null : record.mark;
  highlight(
    visibleObjects().filter((o) => record.mark.objects?.some((s) => s.id === o.userData.spatial_id))
  );
  updateMark();
  draw();
}
function downloadJSON(record) {
  const blob = new Blob([JSON.stringify(record, null, 2)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `feedback-${record.id.slice(0, 8)}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
async function runFeedback(record) {
  await api(`/api/projects/${state.project.id}/jobs`, {
    method: 'POST',
    body: JSON.stringify({
      feedback_id: record.id,
      engine: $('backend').value === 'codex' ? 'codex' : isAccountAgent() ? 'acp' : 'opencode',
      backend: $('backend').value,
      orchestrator: $('backend').value,
      ...($('backend').value === 'codex' ? window.poohCodexModels?.selection() || {} : {}),
      ...(isAccountAgent() ? window.poohAgentAccounts?.selection() || {} : {})
    })
  });
  toast('任务已提交，修改会在独立副本中执行');
  await poll();
}
async function previewJob(job) {
  setHistoryOpen(false);
  state.preview = job;
  state.layer = 'model';
  setProjectUI();
  await loadAssets({ reset: true, candidate: job.candidate });
}
async function returnCurrent() {
  state.preview = null;
  setProjectUI();
  await loadAssets({ reset: false });
}
const diagnosisDrafts = new Map();
function diagnosisChoices(job) {
  const box = el('div', 'diagnosis-question');
  box.append(
    el('strong', '', job.diagnosis?.question || job.diagnosis?.summary || '请确认修改方向')
  );
  const input = document.createElement('textarea');
  input.placeholder = '也可以补充说明，或说明希望参考哪张图…';
  input.maxLength = 2000;
  input.value = diagnosisDrafts.get(job.id) || '';
  input.oninput = () => diagnosisDrafts.set(job.id, input.value);
  const actions = el('div', 'card-actions');
  const send = async (choice) => {
    try {
      await api(`/api/projects/${state.project.id}/jobs/${job.id}`, {
        method: 'POST',
        body: JSON.stringify({ action: 'answer', choice, text: input.value })
      });
      diagnosisDrafts.delete(job.id);
      await poll();
      toast('已收到确认，继续修改');
    } catch (e) {
      toast(e.message);
    }
  };
  for (const [index, c] of (job.diagnosis?.choices || []).entries())
    actions.append(button(c.label, () => send(index)));
  actions.append(button('按补充说明继续', () => send(undefined)));
  if (job.diagnosis?.status === 'failed')
    actions.append(
      button('跳过诊断，按原要求建模', () => {
        input.value = '跳过未完成的诊断，按原始反馈执行，不把诊断失败当作证据。';
        send(undefined);
      })
    );
  actions.append(button('取消本次任务', () => jobAction(job, 'cancel')));
  box.append(input, actions);
  return box;
}
// Refine or Correct runs another round on this candidate and includes the text from the message box.
async function continueJob(job, action) {
  const box = $('instruction'),
    note = box.value.trim().slice(0, 2000);
  await api(`/api/projects/${state.project.id}/jobs/${job.id}`, {
    method: 'POST',
    body: JSON.stringify({ action, note })
  });
  box.value = '';
  box.dispatchEvent(new Event('input'));
  if (state.preview) await returnCurrent();
  await poll();
  toast(action === 'refine' ? '正在这一版上继续细化' : '正在这一版上继续纠正');
}
window.poohContinueJob = continueJob;
async function jobAction(job, action) {
  const id = state.project.id,
    opening = projectRequest;
  const submit = () =>
    api('/api/projects/' + id + '/jobs/' + job.id, {
      method: 'POST',
      body: JSON.stringify({ action })
    });
  if (action === 'accept') {
    if (!(await changeProjectVersion(submit))) return;
  } else {
    await submit();
    if (opening !== projectRequest) return;
    if (state.preview) await returnCurrent();
    await poll();
    if (opening !== projectRequest) return;
  }
  setHistoryOpen(false);
  toast(
    action === 'accept'
      ? '已接受修改，历史版本已保留'
      : action === 'cancel'
        ? '已取消任务，当前场景保留'
        : '已舍弃修改，当前场景保留'
  );
}
async function submitSceneFeedback(instructionOverride) {
  if (state.busy || state.preview) return;
  const instruction = instructionOverride || $('instruction').value.trim();
  if (!instruction) {
    $('instruction').focus();
    toast('请先描述希望如何修改');
    return;
  }
  state.busy = true;
  $('submit-feedback').disabled = true;
  try {
    const record = await api(`/api/projects/${state.project.id}/feedback`, {
      method: 'POST',
      body: JSON.stringify(await buildFeedbackEvidence(instruction))
    });
    if (!instructionOverride) $('instruction').value = '';
    window.poohSceneCompletion?.reset();
    window.spatialEvidencePicks?.clear();
    window.spatialSourceDetails?.cancel();
    window.poohObjectPrompts?.clear();
    window.poohAnnotations?.clear();
    await poll();
    setHistoryOpen(false);
    if (modelReady()) await runFeedback(record);
    else toast('已保存。连接模型后可在对话里运行。');
    return true;
  } catch (error) {
    toast(error.message);
  } finally {
    state.busy = false;
    $('submit-feedback').disabled = !!state.preview;
  }
}
$('feedback-form').onsubmit = (e) => {
  e.preventDefault();
  return submitSceneFeedback();
};
window.poohSubmitDetail = async () => {
  if ((state.jobs || []).some((j) => ['queued', 'running', 'waiting_input'].includes(j.status))) {
    toast('当前项目正在生成，请等待完成');
    return false;
  }
  if (!modelReady()) {
    toast('请先连接模型，再调整精细度生成');
    return false;
  }
  return submitSceneFeedback(
    '按新的精细度目标重新生成当前选定范围；若没有选区则调整整个场景。以当前版本为基础，保持布局、相机与连续运动，在独立候选中细化或简化，不覆盖旧版本。'
  );
};
async function importScene(file) {
  if (!file) return;
  if (state.busy) {
    toast('请等待当前操作完成');
    return;
  }
  state.busy = true;
  try {
    if (file.size > 80000000) throw Error('文件最大支持 80 MB');
    const suffix = file.name.split('.').pop().toLowerCase();
    if (!['ply', 'glb'].includes(suffix)) throw Error('请选择 PLY 点云或 GLB 场景');
    toast('正在检查素材…');
    let data = await file.arrayBuffer();
    if (suffix === 'ply') {
      const geometry = readPLY(data);
      try {
        if (window.poohUpright?.ask) data = await window.poohUpright.ask(data, geometry);
      } finally {
        geometry.dispose();
      }
      if (!data) return;
    } else {
      const parsed = await new Promise((resolve, reject) =>
        new THREE.GLTFLoader().parse(data, '', (g) => resolve(g.scene), reject)
      );
      dispose(parsed);
    }
    const p = await api('/api/projects', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/octet-stream',
        'x-filename': encodeURIComponent(file.name),
        'x-title': encodeURIComponent(file.name.replace(/\.(ply|glb)$/i, ''))
      },
      body: data
    });
    await refreshBootstrap();
    await openProject(p.id);
    document.body.classList.remove('show-assets');
    setHistoryOpen(false);
    if (suffix === 'ply')
      toast('扫描已导入。在右边选择做法，可以补充要求，再发送。'); // runs start from scan-tasks.js, never from the import
    else toast('场景已导入，可以选中区域并在右侧描述修改。');
  } catch (error) {
    toast('导入失败：' + error.message);
  } finally {
    state.busy = false;
    $('upload').value = '';
  }
}
$('upload-button').onclick = () => $('upload').click();
$('import-direct').onclick = () => $('upload').click();
$('upload').onchange = () => importScene($('upload').files[0]);
let dragDepth = 0;
document.addEventListener('dragenter', (e) => {
  if ([...e.dataTransfer.types].includes('Files')) {
    e.preventDefault();
    dragDepth++;
    $('drop-hint').hidden = false;
  }
});
document.addEventListener('dragover', (e) => {
  if ([...e.dataTransfer.types].includes('Files')) e.preventDefault();
});
document.addEventListener('dragleave', () => {
  if (--dragDepth <= 0) {
    dragDepth = 0;
    $('drop-hint').hidden = true;
  }
});
document.addEventListener('drop', (e) => {
  e.preventDefault();
  dragDepth = 0;
  $('drop-hint').hidden = true;
  if (e.dataTransfer.files.length > 1) {
    toast('每次请导入一个点云或场景');
    return;
  }
  importScene(e.dataTransfer.files[0]);
});

$('projects').onchange = () => openProject($('projects').value).catch((e) => toast(e.message));
$('model-layer').onclick = () => setLayer('model');
$('cloud-layer').onclick = () => setLayer('cloud');
$('fit').onclick = fit;
$('clear-mark').onclick = clearMark;
$('object-search').oninput = renderObjects;
document
  .querySelectorAll('[data-mode]')
  .forEach((b) => (b.onclick = () => setMode(b.dataset.mode)));
$('backend').onchange = () => {
  try {
    localStorage.setItem('pooh-execution-backend', $('backend').value);
  } catch {}
  updateProviderUI();
  if ($('backend').value === 'codex') refreshCodexConnection();
  if (isAccountAgent()) window.poohAgentAccounts?.refresh($('backend').value);
};
$('orchestrator').onchange = updateProviderUI;
$('refresh-config').onclick = () =>
  refreshBootstrap()
    .then(() => toast('本地配置状态已更新'))
    .catch((e) => toast(e.message));
$('back-current').onclick = () => returnCurrent().catch((e) => toast(e.message));
$('assets-tab').onclick = () => {
  $('asset-panel').hidden = false;
  $('version-panel').hidden = true;
  $('assets-tab').classList.add('active');
  $('versions-tab').classList.remove('active');
};
$('versions-tab').onclick = () => {
  $('asset-panel').hidden = true;
  $('version-panel').hidden = false;
  $('versions-tab').classList.add('active');
  $('assets-tab').classList.remove('active');
};
$('export').onclick = async () => {
  if (!state.project) return;
  if (window.spatialAvatars?.hasDraft())
    return toast('预演角色尚未写入场景文件，可在镜头中导出 PNG，或导出角色草稿');
  if (window.spatialMover?.hasDraft())
    return toast('当前有本地布局草稿，请先交给 Agent 应用，或在移动工具中导出布局 JSON');
  const path =
    model?.userData.sourceGLBPath ||
    model?.userData.loadedPath ||
    state.project.model ||
    state.project.cloud;
  if (!path) {
    toast('还没有可导出的场景');
    return;
  }
  if (model && window.poohPersonGLB)
    try {
      const blob = await poohPersonGLB.exportModel();
      if (blob) {
        poohSceneTools.download(blob, 'scene.glb');
        return;
      }
    } catch (e) {
      toast(e.message);
      return;
    }
  const a = document.createElement('a');
  a.href = assetURL(path);
  a.download = path.split('/').pop();
  a.click();
};
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && document.body.classList.contains('show-history')) {
    e.preventDefault();
    setHistoryOpen(false, true);
    return;
  }
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) return;
  if (e.key === 'Escape') clearMark();
  if (e.key === '1') setMode('orbit');
});
$('toggle-assets').onclick = () => document.body.classList.toggle('show-assets');
try {
  const preferred = localStorage.getItem('pooh-execution-backend');
  if ([...$('backend').options].some((o) => o.value === preferred)) $('backend').value = preferred;
} catch {}
(async () => {
  try {
    if (document.readyState === 'loading')
      await new Promise((resolve) =>
        document.addEventListener('DOMContentLoaded', resolve, { once: true })
      );
    const boot = await refreshBootstrap();
    const requested = new URLSearchParams(location.search).get('project');
    let last;
    try {
      last = localStorage.getItem('spatial-last-project');
    } catch {}
    const known = (id) => boot.projects.some((p) => p.id === id);
    if (known(requested))
      await openProject(requested, new URLSearchParams(location.search).get('candidate'));
    else if (boot.projects.length) await openProject(known(last) ? last : boot.projects[0].id);
    else {
      $('loading').textContent = '导入一个 PLY 点云或 GLB 场景，开始标注。';
      $('project-title').textContent = '新建场景';
    }
  } catch (error) {
    $('loading').textContent = '工作台启动失败：' + error.message;
  }
  resize();
})();

function setHistoryOpen(open, restoreFocus = false) {
  document.body.classList.toggle('show-history', open);
  $('conversation').hidden = !open;
  $('toggle-history').setAttribute('aria-expanded', String(open));
  $('toggle-history').textContent = open ? '收起记录' : '对话记录';
  if (restoreFocus) $('toggle-history').focus({ preventScroll: true });
}
$('toggle-history').onclick = () =>
  setHistoryOpen(!document.body.classList.contains('show-history'));
$('close-history').onclick = () => setHistoryOpen(false, true);
document.addEventListener('pointerdown', (e) => {
  if (!document.body.classList.contains('show-history')) return;
  if (e.target.closest('#conversation,#toggle-history,#task-activity')) return;
  setHistoryOpen(false);
});

function renderReferences(selected) {
  const select = $('reference-select'),
    previous = selected || select.value;
  select.replaceChildren();
  for (const ref of state.project?.references || []) {
    const option = document.createElement('option');
    option.value = ref.id;
    option.textContent = ref.name;
    option.dataset.user = '';
    select.append(option);
  }
  if ([...select.options].some((o) => o.value === previous)) select.value = previous;
  const ref = (state.project?.references || []).find((r) => r.id === select.value);
  $('reference-stage').hidden = !ref;
  $('reference-crop-tools').hidden = !ref;
  $('reference-image').hidden = !ref;
  $('reference-empty').hidden = !!ref;
  select.hidden = !ref;
  $('reference-use').disabled = !ref;
  $('reference-attached').disabled = !ref;
  if (ref) {
    const url = assetURL(ref.path);
    if ($('reference-image').getAttribute('src') !== url) $('reference-image').src = url;
  } else {
    $('reference-image').removeAttribute('src');
    $('reference-attached').checked = false;
  }
  window.spatialInputMedia?.render();
  window.spatialEvidencePicks?.render();
  window.spatialSceneAnimation?.refreshSourceImages();
  drawReferenceCrop();
  window.poohReferenceMaterials?.refresh();
}
$('reference-toggle').onclick = () => {
  $('reference-panel').hidden = !$('reference-panel').hidden;
  renderReferences();
};
$('reference-close').onclick = () => {
  $('reference-panel').hidden = true;
};
$('reference-select').onchange = () => {
  referenceCrop = null;
  referenceCropEditing = false;
  referenceCropStart = null;
  renderReferences();
  $('reference-attached').checked = false;
};
$('reference-upload-button').onclick = () => $('reference-upload').click();
$('reference-upload').onchange = async () => {
  const files = Array.from($('reference-upload').files);
  if (!files.length || !state.project) return;
  const pid = state.project.id;
  $('reference-upload-button').disabled = true;
  try {
    if (files.length + (state.project.references || []).length > 1024)
      throw Error('每个项目最多 1024 张参考图');
    let ref;
    for (const file of files) {
      if (file.size > 10000000) throw Error(file.name + ' 超过 10 MB');
      const bitmap = await createImageBitmap(file);
      bitmap.close();
      ref = await api('/api/projects/' + pid + '/references', {
        method: 'POST',
        headers: {
          'x-filename': encodeURIComponent(file.name),
          'Content-Type': 'application/octet-stream'
        },
        body: await file.arrayBuffer()
      });
    }
    if (state.project.id !== pid) return;
    const detail = await api('/api/projects/' + pid);
    state.project = detail.project;
    renderReferences(ref.id);
    $('reference-attached').checked = true;
    toast('原图已保存，Agent 将按需选图');
  } catch (error) {
    toast('图片导入失败：' + error.message);
  } finally {
    $('reference-upload').value = '';
    $('reference-upload-button').disabled = false;
  }
};
$('reference-use').onclick = () => {
  const ref = (state.project?.references || []).find((r) => r.id === $('reference-select').value);
  if (!ref) return;
  $('reference-attached').checked = true;
  const area = state.mark ? '标记区域' : '当前场景';
  const sentence =
    '请将' +
    area +
    '与参考图「' +
    ref.name +
    '」对比，调整不一致的结构、比例和材质；保留其他部分。';
  $('instruction').value = $('instruction').value.trim()
    ? $('instruction').value.trim() + '\n' + sentence
    : sentence;
  $('instruction').focus();
};

function renderProjectList() {
  const list = $('project-list');
  if (!list) return;
  const scrollTop = list.scrollTop;
  const expanded = new Set(
    [...list.querySelectorAll('details[open]')].map((x) => x.dataset.series)
  );
  list.replaceChildren();
  const search = $('project-search').value.trim().toLowerCase();
  const groups = SpatialProjectGroups.groupProjects(state.boot?.projects || [], search);
  function addItem(parent, p) {
    const item = button(
      p.title,
      async () => {
        if (p.id === state.project?.id) return;
        await openProject(p.id);
        if (matchMedia('(max-width:850px)').matches) setProjectSidebar(false);
      },
      'project-item'
    );
    item.title = p.title;
    item.dataset.id = p.id;
    item.dataset.pinned = p.pinned ? '1' : '';
    item.classList.toggle('active', p.id === state.project?.id);
    if (p.id === state.project?.id) item.setAttribute('aria-current', 'page');
    parent.append(item);
  }
  for (const group of groups) {
    addItem(list, group.current);
    if (group.history.length) {
      const history = document.createElement('details');
      history.className = 'project-history-group';
      history.dataset.series = group.key;
      history.open =
        !!search ||
        expanded.has(group.key) ||
        group.history.some((p) => p.id === state.project?.id);
      const summary = document.createElement('summary');
      summary.textContent = '历史结果（' + group.history.length + '）';
      history.append(summary);
      group.history.forEach((p) => addItem(history, p));
      list.append(history);
    }
  }
  if (!groups.length)
    list.append(el('p', 'project-empty', search ? '没有匹配的项目' : '导入点云，开始第一个项目'));
  list.scrollTop = scrollTop;
}
function setProjectSidebar(open) {
  document.body.classList.toggle('projects-open', open);
  $('expand-projects').setAttribute('aria-expanded', String(open));
  try {
    localStorage.setItem('spatial-sidebar-open', String(open));
  } catch {}
}
$('expand-projects').onclick = () =>
  setProjectSidebar(!document.body.classList.contains('projects-open'));
$('collapse-projects').onclick = () => setProjectSidebar(false);
$('project-search').oninput = renderProjectList;
$('new-project').onclick = () => {
  toast('选择 PLY 点云或 GLB 场景来创建独立项目');
  $('upload').click();
};
let sidebarOpen = false;
try {
  const saved = localStorage.getItem('spatial-sidebar-open');
  if (saved !== null) sidebarOpen = saved === 'true';
} catch {}
setProjectSidebar(false);

async function showConnection() {
  if (isAccountAgent()) {
    window.poohAgentAccounts?.open($('backend').value);
    return;
  }
  if ($('backend').value === 'codex') {
    window.poohCodexAccount?.open();
    return;
  }
  const dialog = $('connection-dialog');
  document.querySelector('.model-settings').open = false;
  if (!dialog.open) dialog.showModal();
  try {
    const info = await api('/api/connection');
    state.connection = info;
    updateProviderUI();
    $('model-test-result').textContent = info.message;
    if (info.provider === 'openai') {
      $('connection-model').value = info.model || 'gpt-6.1-terra';
      $('openai-api-mode').value = info.api_mode || 'responses';
      $('connection-plan').value = 'openai';
      updateConnectionPlan();
    }
    $('disconnect-model').hidden = !info.connected;
    if (info.blender) $('blender-test-result').textContent = info.blender.message;
  } catch (e) {
    $('model-test-result').textContent = e.message;
  }
}
$('connection-status').onclick = showConnection;
$('open-connection').onclick = showConnection;
$('close-connection').onclick = () => {
  $('connection-key').value = '';
  $('connection-dialog').close();
};
$('connection-dialog').addEventListener('close', () => {
  $('connection-key').value = '';
});
$('connect-form').onsubmit = async (e) => {
  e.preventDefault();
  const input = $('connection-key'),
    key = input.value.trim();
  if (!key && !state.connection?.connected) {
    input.focus();
    return;
  }
  $('connect-submit').disabled = true;
  $('disconnect-model').disabled = true;
  $('model-test-result').textContent = '正在检查所选模型的连接与工具调用…';
  try {
    const response = await workbenchFetch('/api/connection', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'x-workbench-token': state.token },
      body: JSON.stringify({
        api_key: key,
        provider: $('connection-plan').value,
        model: $('connection-model').value.trim(),
        api_mode: $('openai-api-mode').value
      })
    });
    const result = await response.json();
    if (!response.ok) throw Error(result.message || result.error || '连接失败');
    $('backend').value = result.provider || 'openrouter';
    $('orchestrator').value = result.provider || 'openrouter';
    await refreshBootstrap();
    $('model-test-result').textContent = result.message + ' 已自动用于主控和执行器。';
    $('disconnect-model').hidden = false;
    document.querySelector('.model-settings').open = false;
    $('connection-dialog').close();
    $('instruction').focus();
    toast(
      result.blender?.ok === false
        ? '模型已连接。Blender 启动失败，暂时还不能生成场景。'
        : '模型已连接，已返回场景。'
    );
  } catch (error) {
    $('model-test-result').textContent = error.message;
  } finally {
    input.value = '';
    $('connect-submit').disabled = false;
    $('disconnect-model').disabled = false;
  }
};
$('disconnect-model').onclick = async () => {
  try {
    const result = await api('/api/connection', { method: 'DELETE' });
    await refreshBootstrap();
    $('model-test-result').textContent = result.message;
    $('disconnect-model').hidden = true;
  } catch (error) {
    $('model-test-result').textContent = error.message;
  }
};

function renderActivity() {
  const indicator = $('task-activity');
  if (!indicator) return;
  const job = [...state.jobs].sort((a, b) => b.created_at - a.created_at)[0];
  indicator.hidden = !job;
  if (!job) return;
  const labels = {
    waiting_input: '需要你确认修改方向',
    queued: '任务已提交',
    running: '正在修改场景…',
    review: '修改已完成，点击检查结果',
    accepted: '修改已接受',
    rejected: '已保留原场景',
    no_change: '未生成修改，点击查看原因',
    interrupted: '任务已中断，点击查看详情'
  };
  const blenderFailure =
    job.status === 'failed' && /Blender (?:启动失败|未能加载|场景检查失败)/.test(job.message || '');
  const noEdit = job.status === 'failed' && /未产生新的成功/.test(job.message || '');
  indicator.textContent = blenderFailure
    ? '上次任务：Blender 启动失败 · 查看详情'
    : noEdit
      ? '未生成修改，点击查看原因'
      : job.status === 'failed'
        ? '修改失败 · 查看详情'
        : labels[job.status] || '查看任务详情';
  if (job.status === 'running') {
    const last = job.events?.[job.events.length - 1];
    const idle = Math.max(0, Math.floor(Date.now() / 1000 - (last?.time || job.created_at)));
    indicator.textContent =
      (job.message || '任务进行中') +
      ' · 距上次进度 ' +
      idle +
      ' 秒' +
      (idle >= 60 ? '（尚无新响应，不能确认仍在推进）' : '');
  }
  indicator.dataset.status = job.status;
  indicator.title = job.message || '查看任务详情';
}
$('task-activity').onclick = () =>
  setHistoryOpen(!document.body.classList.contains('show-history'));

// Refresh elapsed time even when the server has no new event.
setInterval(renderActivity, 1000);

$('check-quota').onclick = async () => {
  $('check-quota').disabled = true;
  $('quota-result').textContent = '正在查询免费请求额度…';
  try {
    const key = $('connection-key').value.trim();
    const result = await api('/api/connection/diagnostics', {
      method: 'POST',
      body: JSON.stringify(key ? { api_key: key } : {})
    });
    $('quota-result').textContent = result.message;
  } catch (error) {
    $('quota-result').textContent = error.message;
  } finally {
    $('connection-key').value = '';
    $('check-quota').disabled = false;
  }
};

function updateConnectionPlan() {
  const openai = $('connection-plan').value === 'openai';
  $('plan-note').textContent = openai
    ? '使用你选择的型号；连接会测试工具调用，生成时还需要看图和结构化输出能力。不自动更换型号。价格未知时仅记录 Token。'
    : '免费模型自动路由；不切换付费模型。当前不启用自动视觉检查。';
  $('connection-key-link').href = openai
    ? 'https://platform.openai.com/api-keys'
    : 'https://openrouter.ai/settings/keys';
  $('openai-model-fields').hidden = !openai;
  $('check-quota').hidden = openai;
  $('quota-result').textContent = '';
}
$('connection-plan').onchange = updateConnectionPlan;
updateConnectionPlan();
let referenceLookupTimer,
  referenceLookupSequence = 0;
function scheduleReferenceLookup() {
  clearTimeout(referenceLookupTimer);
  referenceLookupSequence++;
  if (window.poohSourcePick?.reverse()) return;
  $('reference-region').hidden = true;
  if (!currentReferenceCrop() && state.mark?.samples?.length)
    referenceLookupTimer = setTimeout(locateMarkedReference, 350);
}
async function locateMarkedReference() {
  const sequence = ++referenceLookupSequence,
    pid = state.project?.id;
  if (!pid || !state.mark?.samples?.length) {
    $('reference-match-status').textContent = '请先在场景中点选或框选。';
    return;
  }
  try {
    const result = await api(`/api/projects/${pid}/locate-reference`, {
      method: 'POST',
      body: JSON.stringify({ version: state.project.version, samples: state.mark.samples })
    });
    if (sequence !== referenceLookupSequence || pid !== state.project?.id || currentReferenceCrop())
      return;
    const match = result.matches[0];
    if (!match) {
      $('reference-match-status').textContent =
        result.status === 'missing_calibration'
          ? '尚无配准原图：请添加照片并导入相机参数。'
          : '采样点未投影到任何原图范围内。';
      return;
    }
    renderReferences(match.reference_id);
    $('reference-attached').checked = true;
    $('reference-panel').hidden = false;
    $('reference-match-status').textContent =
      `找到原图候选：${match.name} · ${match.sample_count} 个采样点。未验证遮挡。`;
    const picture = new Image();
    picture.src = assetURL(match.path);
    await picture.decode();
    if (sequence !== referenceLookupSequence || pid !== state.project?.id || currentReferenceCrop())
      return;
    const canvas = $('reference-region');
    canvas.width = 600;
    canvas.height = Math.round((600 * picture.naturalHeight) / picture.naturalWidth);
    const ctx = canvas.getContext('2d');
    ctx.drawImage(picture, 0, 0, canvas.width, canvas.height);
    const b = match.bbox;
    ctx.strokeStyle = '#ff6565';
    ctx.lineWidth = 3;
    ctx.strokeRect(
      b[0] * canvas.width,
      b[1] * canvas.height,
      (b[2] - b[0]) * canvas.width,
      (b[3] - b[1]) * canvas.height
    );
    canvas.hidden = false;
  } catch (error) {
    if (sequence === referenceLookupSequence)
      $('reference-match-status').textContent = error.message;
  }
}
$('reference-locate').onclick = locateMarkedReference;
$('calibration-button').onclick = () => $('calibration-file').click();
$('calibration-file').onchange = async () => {
  const file = $('calibration-file').files[0],
    rid = $('reference-select').value,
    pid = state.project?.id;
  try {
    if (!file || !rid || !pid) throw Error('请先选择原图');
    if (file.size > 10000) throw Error('相机参数文件过大');
    const data = JSON.parse(await file.text());
    await api(`/api/projects/${pid}/references/${rid}/calibration`, {
      method: 'POST',
      body: JSON.stringify(data)
    });
    if (pid === state.project?.id) {
      state.project = (await api(`/api/projects/${pid}`)).project;
      toast('相机参数已保存');
      await locateMarkedReference();
    }
  } catch (error) {
    toast(error.message);
  } finally {
    $('calibration-file').value = '';
  }
};

$('load-models').onclick = async () => {
  $('load-models').disabled = true;
  try {
    const key = $('connection-key').value.trim();
    const result = await api('/api/connection/models', {
      method: 'POST',
      body: JSON.stringify(key ? { api_key: key } : {})
    });
    if (!result.ok) throw Error(result.message);
    $('openai-model-list').replaceChildren(
      ...result.models.map((id) => {
        const o = document.createElement('option');
        o.value = id;
        return o;
      })
    );
    $('model-list-note').textContent =
      `已加载 ${result.models.length} 个模型。输入名称搜索；列表包含不适合本任务的专用型号，连接通过不等于视觉检查已验证。`;
  } catch (error) {
    $('model-list-note').textContent = error.message;
  } finally {
    $('load-models').disabled = false;
  }
};

// ROI is stored inside each feedback mark, with a frozen crop in its PNG evidence.
let referenceCrop = null,
  referenceCropEditing = false,
  referenceCropStart = null;
function currentReferenceCrop() {
  return referenceCrop?.projectId === state.project?.id &&
    referenceCrop.reference_id === $('reference-select').value
    ? referenceCrop
    : null;
}
function drawReferenceCrop() {
  const img = $('reference-image'),
    canvas = $('reference-crop-overlay');
  canvas.width = 600;
  canvas.height = img.naturalWidth ? Math.round((600 * img.naturalHeight) / img.naturalWidth) : 400;
  const ctx = canvas.getContext('2d'),
    crop = currentReferenceCrop();
  canvas.style.pointerEvents = referenceCropEditing ? 'auto' : 'none';
  $('reference-crop-toggle').setAttribute('aria-pressed', String(referenceCropEditing));
  $('reference-crop-toggle').textContent = referenceCropEditing
    ? '拖动照片框选 · 完成'
    : '框选照片区域';
  $('reference-crop-clear').disabled = !crop;
  if (crop) {
    const [x0, y0, x1, y1] = crop.bbox;
    ctx.strokeStyle = '#8b7dff';
    ctx.lineWidth = 3;
    ctx.fillStyle = 'rgba(139,125,255,.14)';
    ctx.fillRect(
      x0 * canvas.width,
      y0 * canvas.height,
      (x1 - x0) * canvas.width,
      (y1 - y0) * canvas.height
    );
    ctx.strokeRect(
      x0 * canvas.width,
      y0 * canvas.height,
      (x1 - x0) * canvas.width,
      (y1 - y0) * canvas.height
    );
  }
  $('reference-crop-status').textContent = crop
    ? `已选照片的 ${Math.round((crop.bbox[2] - crop.bbox[0]) * (crop.bbox[3] - crop.bbox[1]) * 100)}% · 提交时附上局部和原图。3D 修改范围仍由场景标记决定。`
    : '可框出照片中希望参考的位置。';
}
$('reference-image').addEventListener('load', drawReferenceCrop);
$('reference-crop-toggle').onclick = () => {
  referenceCropEditing = !referenceCropEditing;
  drawReferenceCrop();
};
$('reference-crop-clear').onclick = () => {
  referenceCrop = null;
  referenceCropStart = null;
  drawReferenceCrop();
};
function referencePointer(e) {
  const b = $('reference-crop-overlay').getBoundingClientRect();
  return [
    Math.max(0, Math.min(1, (e.clientX - b.left) / b.width)),
    Math.max(0, Math.min(1, (e.clientY - b.top) / b.height))
  ];
}
$('reference-crop-overlay').onpointerdown = (e) => {
  if (!referenceCropEditing || e.button !== 0) return;
  e.preventDefault();
  clearTimeout(referenceLookupTimer);
  referenceLookupSequence++;
  if (window.poohSourcePick?.reverse()) return;
  referenceCropStart = referencePointer(e);
  e.currentTarget.setPointerCapture(e.pointerId);
};
$('reference-crop-overlay').onpointermove = (e) => {
  if (!referenceCropStart) return;
  const p = referencePointer(e),
    a = referenceCropStart;
  referenceCrop = {
    projectId: state.project.id,
    reference_id: $('reference-select').value,
    bbox: [Math.min(a[0], p[0]), Math.min(a[1], p[1]), Math.max(a[0], p[0]), Math.max(a[1], p[1])]
  };
  drawReferenceCrop();
};
$('reference-crop-overlay').onpointerup = (e) => {
  if (!referenceCropStart) return;
  referenceCropStart = null;
  const c = currentReferenceCrop();
  if (!c || c.bbox[2] - c.bbox[0] < 0.015 || c.bbox[3] - c.bbox[1] < 0.015) {
    referenceCrop = null;
    toast('请拖动框选稍大的区域');
  } else {
    $('reference-attached').checked = true;
    referenceCropEditing = false;
  }
  drawReferenceCrop();
};
$('reference-crop-overlay').onpointercancel = () => {
  referenceCropStart = null;
  referenceCrop = null;
  drawReferenceCrop();
};
// Imports write a long agent instruction for the user; the conversation shows this short label instead.
let pendingRequestLabel = null;
// Imports call this while they still hold state.busy, so the flag is released for the submit itself.
async function autoGenerate(instruction, label) {
  const busy = state.busy;
  state.busy = false;
  pendingRequestLabel = label;
  $('instruction').value = '';
  try {
    return await submitSceneFeedback(instruction);
  } finally {
    pendingRequestLabel = null;
    state.busy = busy;
  }
}
async function buildFeedbackEvidence(instruction) {
  const request = (pendingRequestLabel || instruction).trim(),
    originalInstruction = instruction;
  if (window.poohSceneCompletion?.active())
    return window.poohSceneCompletion.evidence(
      state.project,
      window.poohSceneCompletion.mode(),
      instruction,
      cameraRecord(),
      screenshot(),
      window.poohModelDetail?.selection(),
      window.poohModelDetail?.target()
    );
  const objectPrompts = window.poohObjectPrompts?.submission() || [];
  if (objectPrompts.length)
    instruction +=
      '\n用户已用正点（包含）、负点（排除）及框指定物体；请读取 camera.object_prompts，结合对应原图确定目标。提示尚未执行 SAM，不是已验证的分割轮廓，不把整帧参考范围当作整个编辑对象。';
  const modelingDetail = window.poohModelDetail?.selection() || null;
  if (modelingDetail) instruction += window.poohModelDetail.instructions(modelingDetail);
  // Texture mode follows the user's own words. Automatic prompts, including photo-import instructions about materials, leave it unchanged.
  if (window.poohModelDetail?.look?.(request) && window.poohModelDetail.useLook())
    toast('这次要改材质或灯光，已按「带材质 3D」生成；白模会把颜色全刷成白色');
  const outputProfile = window.poohModelDetail?.target() || 'white_model';
  instruction += window.poohModelDetail?.targetInstructions(outputProfile) || '';
  instruction +=
    '\n编辑证据优先级：以用户选定原图或视频帧及其框选细节为主要视觉依据，优先保持可见轮廓、比例、布局和外观细节。点云、深度和相机用于辅助约束空间、接地与遮挡；冲突时先核对时间、相机和配准，不用不可靠点云强行覆盖原图，不采用固定权重。不可见部分标注推断；保留未指定修改的对象和连续动画。';
  instruction += window.spatialSceneAnimation?.instructions() || '';
  // One set of rules for every upload, photo or video:
  // a whole-scene build keeps each object selectable as one thing, and a 4D run covers the whole clip with a moving body.
  const whole = /生成白模|4D/.test(request),
    fourD = /4D/.test(request);
  instruction +=
    window.poohModelDetail?.compositionInstructions() ||
    window.spatialObjectComposition?.instructions() ||
    '';
  // Photos the user uploaded beside a video (not frames taken from it): what things look like, not where they are.
  const photos = state.project?.videos?.length
    ? (state.project.references || [])
        .filter((r) => !r.source_video && r.reconstruction_frame === undefined && !r.calibration)
        .slice(0, 8)
    : [];
  if (photos.length)
    instruction +=
      '\n用户另外上传的照片（外观参考）：' +
      photos.map((r) => r.path + '（' + String(r.name || '').slice(0, 60) + '）').join('、') +
      '。用来确认人物的衣着、发型、肤色和物体的颜色、材质、细节，补视频里看不清的地方；布局、位置、尺寸和动作以视频与空间证据为准。若它们也进了空间证据（manifest 的 extra_views），可用其相机核对位置。';
  if (whole)
    instruction +=
      "\n新建白模人物统一调用随 Pooh 提供的 scripts/previs_person.py。人物一律用 build(..., representation='full') 做完整关节人偶；单块或头身两块只是导演台里的显示方式，由用户生成后切换，不在生成时把人物做成积木。保留身份色和相应的正面横条。衣物和道具挂到对应部位，导出人物及部件标记供导演台选取。布景保持中性白灰。";
  if (whole)
    instruction +=
      '\n可选中的物体：每个物体（每个人、每只动物、每件家具、每段栏杆、每栋建筑）放在一个以它命名的顶层空物体下，并在这个父级上设自定义属性 asset_label=物体名（随 GLB 导出），子部件都挂在它下面；不要把一个物体拆成几十个散件直接放在场景根下。这样网页上点一下就能整体选中，再点进入部件。';
  if (fourD)
    instruction +=
      '\n这是整段 4D 任务，不是某一刻的局部修改：片场上下文里的时间只是浏览位置。动作覆盖源视频从开头到结尾的每一刻，人物要有完整连续的动作（走或跑要有完整步态循环、摆臂和脚底接触），不能只调一个姿势后平移。有逐帧物体跟踪时逐帧用它约束位置和姿态，并在开头、中间、结尾等至少 5 个分布在全片的时刻渲染对照原视频。';
  instruction += window.spatialAvatars?.instructions() || '';
  instruction += window.spatialMover?.instructions() || '';
  instruction += (await window.poohSceneTools?.instructions()) || '';
  instruction += window.poohFilm?.instructions() || '';
  instruction += window.spatialAlignment?.instructions() || '';
  instruction +=
    window.poohScan?.instructions({ cloud, model, preview: state.preview }, originalInstruction) ||
    '';
  const pid = state.project.id,
    rid = $('reference-select').value,
    attached = $('reference-attached').checked;
  const mark = JSON.parse(
    JSON.stringify(state.mark || { mode: 'none', objects: [], samples: [], polygon: [] })
  );
  delete mark.reference_region;
  mark.reference_regions = [
    ...(window.spatialEvidencePicks?.regions() || []),
    ...(window.spatialSourceDetails?.submissionRegions() || []),
    ...(window.poohObjectPrompts?.regions() || [])
  ];
  if (mark.reference_regions.length > 8) throw Error('每次最多提交 8 个参考区域，请移除多余选区');
  const payload = {
    instruction,
    request,
    reference_ids: $('reference-auto').checked
      ? (state.project.references || []).map((r) => r.id)
      : attached && rid
        ? [rid]
        : [],
    version: state.project.version,
    layer: state.layer,
    mark,
    camera: cameraRecord(),
    screenshot: screenshot()
  };
  payload.camera.output_profile = outputProfile;
  if (fourD && $('video-select').value)
    payload.camera.track_review_video_id = $('video-select').value;
  if (modelingDetail) payload.camera.modeling_detail = modelingDetail;
  if (objectPrompts.length) payload.camera.object_prompts = objectPrompts;
  payload.reference_ids = [
    ...new Set([...mark.reference_regions.map((r) => r.reference_id), ...payload.reference_ids])
  ];
  const crop = attached && currentReferenceCrop();
  if (!crop) return window.poohAnnotations ? await window.poohAnnotations.attach(payload) : payload;
  const bbox = [...crop.bbox],
    img = $('reference-image');
  if (!img.complete || !img.naturalWidth) throw Error('参考图还在加载，请稍后提交');
  const sourceWidth = img.naturalWidth,
    sourceHeight = img.naturalHeight;
  const sw = sourceWidth * (bbox[2] - bbox[0]),
    sh = sourceHeight * (bbox[3] - bbox[1]);
  const frozen = document.createElement('canvas');
  const cropScale = Math.min(1, 800 / sw, 800 / sh);
  frozen.width = Math.max(1, Math.round(sw * cropScale));
  frozen.height = Math.max(1, Math.round(sh * cropScale));
  frozen
    .getContext('2d')
    .drawImage(
      img,
      sourceWidth * bbox[0],
      sourceHeight * bbox[1],
      sw,
      sh,
      0,
      0,
      frozen.width,
      frozen.height
    );
  const sceneImage = new Image();
  sceneImage.src = payload.screenshot;
  await sceneImage.decode();
  if (state.project.id !== pid) throw Error('项目已切换，请重新提交');
  const canvas = document.createElement('canvas');
  canvas.width = 1400;
  canvas.height = Math.min(
    1000,
    Math.max(400, Math.round((1000 * sceneImage.height) / sceneImage.width) + 35)
  );
  const g = canvas.getContext('2d');
  g.fillStyle = '#202226';
  g.fillRect(0, 0, canvas.width, canvas.height);
  g.fillStyle = 'white';
  g.font = '16px sans-serif';
  g.fillText('CURRENT 3D SCENE — selected edit target', 12, 24);
  g.fillText('REFERENCE PHOTO — selected crop', 1010, 24);
  const sceneScale = Math.min(1000 / sceneImage.width, (canvas.height - 35) / sceneImage.height);
  g.drawImage(sceneImage, 0, 35, sceneImage.width * sceneScale, sceneImage.height * sceneScale);
  const scale = Math.min(380 / sw, (canvas.height - 60) / sh);
  g.drawImage(frozen, 1010, 45, sw * scale, sh * scale);
  payload.screenshot = canvas.toDataURL('image/png');
  payload.mark.reference_region = {
    reference_id: rid,
    bbox,
    coordinate_system: 'normalized_image_xyxy',
    source_width: sourceWidth,
    source_height: sourceHeight,
    role: 'User-selected source-photo reference region; right panel of marked.png is its crop. Use as reference for the selected 3D edit target, not as geometry to copy blindly.'
  };
  return window.poohAnnotations ? await window.poohAnnotations.attach(payload) : payload;
}
function showSavedReferenceCrop(record) {
  const c = record.mark.reference_region;
  if (!c) return;
  if (!(state.project.references || []).some((r) => r.id === c.reference_id)) {
    toast('这张参考图已不可用');
    return;
  }
  referenceCrop = { projectId: state.project.id, reference_id: c.reference_id, bbox: [...c.bbox] };
  referenceCropEditing = false;
  renderReferences(c.reference_id);
  $('reference-panel').hidden = false;
  $('reference-attached').checked = true;
  setHistoryOpen(false);
  drawReferenceCrop();
}

// An image project starts with a valid, empty GLB, never a previous generated scene.
function emptySceneGLB() {
  const json = new TextEncoder().encode(
    JSON.stringify({
      asset: { version: '2.0', generator: 'Spatial image project' },
      scene: 0,
      scenes: [{ nodes: [] }],
      nodes: []
    })
  );
  const n = Math.ceil(json.length / 4) * 4,
    buffer = new ArrayBuffer(20 + n),
    view = new DataView(buffer);
  view.setUint32(0, 0x46546c67, true);
  view.setUint32(4, 2, true);
  view.setUint32(8, buffer.byteLength, true);
  view.setUint32(12, n, true);
  view.setUint32(16, 0x4e4f534a, true);
  new Uint8Array(buffer, 20, n).fill(32);
  new Uint8Array(buffer, 20, json.length).set(json);
  return buffer;
}
// Modelling request after a photo import (here and in the import window, import-dialog.js).
function photoModelingPrompt(gpu, count) {
  return (
    (window.poohGpu?.promptNote(gpu) || '') +
    (count > 1 ? '这些照片是同一场景的多个视角。' : '') +
    '根据附上的照片，从空场景生成可编辑的 3D 场景。若本项目已导入 3D 先验证据（VGGT-Ω / SAM 3），结合对应原图、mask、点云、深度和相机建模；没有就直接依据照片建模，回复里不用提这些模型是否运行，也不要声称运行过，不使用其他项目的数据。单图相机原点是坐标约定，米制深度是预测而非实测。参考可见布局、物体比例和材质补齐可见结构；未拍到的部分标为推测。执行建模并导出场景，不要只给计划。'
  );
}
$('image-create').onclick = () => $('image-create-file').click();
$('image-create-file').onchange = async () => {
  const files = Array.from($('image-create-file').files),
    file = files[0];
  if (!file) return;
  if (state.busy) {
    toast('请等待当前操作完成');
    return;
  }
  state.busy = true;
  let created;
  try {
    if (files.length > 32) throw Error('最多选择 32 张图片');
    for (const item of files) {
      if (item.size > 10000000) throw Error(item.name + ' 超过 10 MB');
      if (!['image/png', 'image/jpeg', 'image/webp'].includes(item.type))
        throw Error('请选择 PNG、JPEG 或 WebP 图片');
    }
    const title = window.poohI18n.t('Image project') + ' · ' + file.name;
    created = await api('/api/projects', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/octet-stream',
        'x-filename': 'image-start.glb',
        'x-title': encodeURIComponent(title),
        'x-source-kind': 'image'
      },
      body: emptySceneGLB()
    });
    let ref;
    for (const item of files) {
      const uploaded = await api(`/api/projects/${created.id}/references`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/octet-stream',
          'x-filename': encodeURIComponent(item.name)
        },
        body: await item.arrayBuffer()
      });
      ref ??= uploaded;
    }
    await refreshBootstrap();
    await openProject(created.id);
    renderReferences(ref.id);
    $('reference-attached').checked = true;
    setHistoryOpen(false);
    const gpu = await window.poohGpu?.enhance(created.id);
    if (gpu?.state === 'done') {
      renderReferences(ref.id);
      $('reference-attached').checked = true;
      setHistoryOpen(false);
    }
    await autoGenerate(
      photoModelingPrompt(gpu, files.length),
      window.poohI18n.t('Build a scene from the imported photos')
    );
  } catch (error) {
    if (created) {
      await refreshBootstrap();
      await openProject(created.id);
    }
    toast('图片导入失败：' + error.message);
  } finally {
    state.busy = false;
    $('image-create-file').value = '';
  }
};

$('accept-preview').onclick = () => {
  if (state.preview) jobAction(state.preview, 'accept').catch((e) => toast(e.message));
};
