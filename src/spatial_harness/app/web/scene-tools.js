/* Local Pooh scene authoring; no external generation provider required. */
'use strict';
(() => {
  const C = PoohStudioCore,
    button = document.createElement('button');
  button.id = 'studio-tools';
  button.textContent = '创作工具';
  button.setAttribute('aria-pressed', 'false');
  document.querySelector('.studio-actions').prepend(button);
  const panel = document.createElement('aside');
  panel.id = 'scene-tools';
  panel.hidden = true;
  panel.innerHTML = `<header><div><small>POOH STUDIO</small><h2>创作空间</h2></div><button id="tools-close" aria-label="关闭创作工具">×</button></header>
 <nav role="tablist"><button data-tab="light">光照</button></nav>
 <section data-page="cameras"><p>显示拍摄位置、保存新镜头，或设计一条游览路径。</p><label><input type="checkbox" id="show-cameras"> 显示相机与轨迹</label><div class="tool-row"><button id="capture-camera">保存当前镜头</button><button id="import-cameras">导入路径</button><button id="export-cameras">导出路径</button></div><fieldset><legend>运镜预演</legend><label>预设<select id="camera-preset"><option value="orbit">环绕目标</option><option value="push">缓慢推进</option><option value="pull">缓慢拉远</option><option value="truck">水平横移</option><option value="crane">镜头升起</option></select></label><label>时长（秒）<input id="preset-duration" type="number" min="1" max="30" value="6"></label><label>运镜幅度<input id="preset-strength" type="range" min="10" max="100" value="50"></label><button id="apply-camera-preset">生成预演轨迹</button><button id="undo-camera-preset">撤销轨迹修改</button><small>从当前机位出发，围绕选中物体或当前观察中心。应用后可播放、调整机位并保存；原视频相机不变。</small></fieldset><div id="camera-list"></div><div id="camera-properties" hidden><label>镜头名称<input id="camera-name" maxlength="80"></label><label>时间（秒）<input id="camera-time" type="number" min="0" max="60" step="0.1"></label><label>视野（度）<input id="camera-fov" type="range" min="15" max="120"></label><div class="xyz" id="camera-position"></div><button id="camera-replace">用当前视角替换</button><button id="camera-remove">删除镜头</button></div><div class="tool-row"><button id="path-play">播放路径</button><button id="path-stop">停止</button><button id="path-record">下载运镜 MP4</button></div><small id="path-status">保存两个以上镜头即可预览</small></section>

 <section data-page="light" hidden><p>实时调整网格的灯光，只影响预览和录制，不改模型。</p><label>预设<select id="light-preset"><option value="studio">柔和摄影棚</option><option value="day">白天</option><option value="warm">暖光</option><option value="night">夜景</option></select></label><label>环境光<input id="light-ambient" type="range" min="0" max="3" step="0.05" value="0.85"></label><label>主光<input id="light-key" type="range" min="0" max="5" step="0.05" value="1"></label><label>方向<input id="light-angle" type="range" min="-180" max="180" value="35"></label><label>颜色<input id="light-color" type="color" value="#ffecd3"></label><label>曝光<input id="light-exposure" type="range" min="0.1" max="3" step="0.05" value="0.85"></label><button id="light-reset">恢复默认光照</button></section>

 <footer><button id="save-studio">保存工作区</button><span id="studio-save-state" role="status">草稿尚未保存</span></footer>`;
  document.body.append(panel);
  let doc = empty(),
    key = '',
    loadToken = 0,
    chosen = null,
    selectedCamera = null,
    previewCamera = null,
    pathRAF = 0,
    pathPlaying = false,
    undo = [],
    redo = [],
    base = new Map(),
    dirty = false,
    gizmoBefore = null,
    drafts = new Map(),
    recording = false,
    pathDone = null;
  const authoring = new THREE.Group();
  authoring.name = 'Pooh blockout';
  scene.add(authoring);
  const visuals = new THREE.Group();
  visuals.userData.referenceHelper = true;
  scene.add(visuals);
  const gizmo = new THREE.TransformControls(camera, renderer.domElement);
  scene.add(gizmo);
  let dragMode = null;
  function empty() {
    return {
      schema: 'pooh-studio-v1',
      cameras: [],
      primitives: [],
      transforms: [],
      lighting: { ambient: 0.85, key: 1, angle: 35, color: '#ffecd3', exposure: 0.85 }
    };
  }
  const pageTitles = {
    cameras: '镜头',
    build: '物体',
    light: '光照',
    images: 'AI 出图',
    metric: '测距'
  };
  function page(name) {
    panel.querySelector('header h2').textContent = pageTitles[name] || '创作空间';
    for (const s of panel.querySelectorAll('[data-page]')) s.hidden = s.dataset.page !== name;
    for (const b of panel.querySelectorAll('[data-tab]'))
      b.classList.toggle('active', b.dataset.tab === name);
    panel.hidden = false;
    button.setAttribute('aria-pressed', 'true');
  }
  button.onclick = () => {
    panel.hidden = !panel.hidden;
    button.setAttribute('aria-pressed', String(!panel.hidden));
  };
  $('tools-close').onclick = () => {
    panel.hidden = true;
    button.setAttribute('aria-pressed', 'false');
    gizmo.detach();
    draw();
  };
  for (const b of panel.querySelectorAll('[data-tab]')) b.onclick = () => page(b.dataset.tab);
  function changed() {
    dirty = true;
    $('studio-save-state').textContent = '有未保存的修改';
    draw();
  }
  function transform(o) {
    return {
      position: o.position.toArray(),
      quaternion: o.quaternion.toArray(),
      scale: o.scale.toArray(),
      visible: o.visible
    };
  }
  function apply(o, t) {
    o.position.fromArray(t.position);
    o.quaternion.fromArray(t.quaternion);
    o.scale.fromArray(t.scale);
    o.visible = t.visible !== false;
    o.updateMatrixWorld(true);
  }
  function record() {
    undo.push(JSON.stringify(snapshot()));
    if (undo.length > 50) undo.shift();
    redo = [];
  }
  function snapshot() {
    doc.primitives = authoring.children.map((o) => ({ ...o.userData.primitive, ...transform(o) }));
    doc.transforms = [];
    for (const [id, entry] of base) {
      const t = transform(entry.object);
      if (JSON.stringify(t) !== JSON.stringify(entry.original)) doc.transforms.push({ id, ...t });
    }
    return JSON.parse(JSON.stringify(doc));
  }
  function primitive(p) {
    const shapes = { box: [1, 1, 1], wall: [4, 2.5, 0.15], floor: [6, 0.12, 6] };
    let geometry;
    if (p.type === 'sphere') geometry = new THREE.SphereGeometry(0.5, 24, 16);
    else if (p.type === 'cylinder') geometry = new THREE.CylinderGeometry(0.5, 0.5, 1, 24);
    else geometry = new THREE.BoxGeometry(...(shapes[p.type] || shapes.box));
    const o = new THREE.Mesh(
      geometry,
      new THREE.MeshStandardMaterial({ color: 0xe8e9ec, roughness: 0.85 })
    );
    o.name = p.name || p.type;
    o.userData = {
      primitive: { id: p.id, type: p.type, name: o.name },
      spatial_id: p.id,
      display_name: o.name
    };
    apply(o, p);
    authoring.add(o);
    meshList.push(o);
    return o;
  }
  function clearAuthoring() {
    for (const o of [...authoring.children]) {
      authoring.remove(o);
      o.geometry.dispose();
      o.material.dispose();
      meshList = meshList.filter((m) => m !== o);
    }
  }
  function restore(value) {
    gizmo.detach();
    chosen = null;
    clearAuthoring();
    for (const e of base.values()) apply(e.object, e.original);
    doc = value;
    for (const t of doc.transforms || []) {
      const e = base.get(t.id);
      if (e) apply(e.object, t);
    }
    for (const p of doc.primitives || []) primitive(p);
    lighting();
    renderCameras();
    changed();
  }
  async function loadedScene() {
    if (key && dirty) drafts.set(key, snapshot());
    const generation = ++loadToken;
    stopPath();
    gizmo.detach();
    chosen = null;
    clearAuthoring();
    base.clear();
    undo = [];
    redo = [];
    key = state.project?.id + ':' + state.project?.version;
    for (const o of meshList)
      base.set(o.userData.spatial_id, { object: o, original: transform(o) });
    doc = empty();
    if (state.project && !state.preview) {
      try {
        const value = await api(`/api/projects/${state.project.id}/studio`);
        if (generation !== loadToken) return;
        const draft = drafts.get(key);
        restore({ ...empty(), ...(draft || value) });
        dirty = !!draft;
        $('studio-save-state').textContent = draft ? '已恢复未保存草稿' : '工作区已载入';
      } catch (e) {
        toast(e.message);
      }
    } else {
      lighting();
      renderCameras();
    }
  }
  async function save() {
    if (!state.project) throw Error('先新建或打开一个项目');
    if (state.preview) throw Error('请先接受或舍弃当前候选');
    await api(`/api/projects/${state.project.id}/studio`, {
      method: 'PUT',
      body: JSON.stringify({ version: state.project.version, document: snapshot() })
    });
    drafts.delete(key);
    dirty = false;
    $('studio-save-state').textContent = '已保存到项目';
  }
  $('save-studio').onclick = () => save().catch((e) => toast(e.message));
  function currentCamera() {
    camera.updateMatrixWorld(true);
    return {
      id: crypto.randomUUID(),
      name: '镜头 ' + (doc.cameras.length + 1),
      position: camera.position.toArray(),
      quaternion: camera.quaternion.toArray(),
      fov: camera.fov,
      time: doc.cameras.length ? Math.max(...doc.cameras.map((c) => c.time)) + 3 : 0,
      source: 'authored'
    };
  }
  function adopt(c) {
    stopPath();
    previewCamera = c;
    window.spatialSceneAnimation?.releaseCamera();
    const q = new THREE.Quaternion(...c.quaternion),
      direction = new THREE.Vector3(0, 0, -1).applyQuaternion(q);
    distance = Math.max(0.1, span * 0.25);
    target.copy(new THREE.Vector3(...c.position)).addScaledVector(direction, distance);
    const delta = new THREE.Vector3(...c.position).sub(target);
    yaw = Math.atan2(delta.x, delta.z);
    pitch = Math.asin(delta.y / distance);
    camera.fov = c.fov;
    draw();
  }
  function stopPath() {
    const done = pathDone;
    pathDone = null;
    done?.();
    pathPlaying = false;
    cancelAnimationFrame(pathRAF);
    previewCamera = null;
    $('path-play').textContent = '播放路径';
  }
  function evidence() {
    return (
      (window.spatialSceneAnimation?.cameraEvidence() || []).length
        ? window.spatialSceneAnimation.cameraEvidence()
        : (state.project?.references || [])
            .filter((r) => r.calibration)
            .map((r, i) => ({ calibration: r.calibration, clip_time_seconds: r.time_seconds || i }))
    ).map((f, i) => {
      const pose = SpatialAnimation.sourceCameraPose(THREE, f.calibration);
      return {
        id: 'source-' + i,
        name: '采样相机 ' + (i + 1),
        position: pose.position.toArray(),
        quaternion: pose.quaternion.toArray(),
        time: f.clip_time_seconds,
        fov: (2 * Math.atan(f.calibration.height / (2 * f.calibration.fy)) * 180) / Math.PI,
        source: 'estimated',
        calibration: f.calibration
      };
    });
  }
  function removeVisuals() {
    for (const o of [...visuals.children]) {
      visuals.remove(o);
      o.geometry?.dispose();
      o.material?.dispose();
    }
  }
  function renderCameras() {
    removeVisuals();
    const all = [...evidence(), ...doc.cameras],
      list = $('camera-list');
    list.replaceChildren();
    visuals.visible = $('show-cameras').checked;
    const stride = Math.max(1, Math.ceil(all.length / 120));
    const positions = [];
    for (let i = 0; i < all.length; i++) {
      const c = all[i];
      positions.push(new THREE.Vector3(...c.position));
      if (i % stride) continue;
      const cam = new THREE.PerspectiveCamera(c.fov, 16 / 9, 0.03, Math.max(0.1, span * 0.04));
      cam.position.fromArray(c.position);
      cam.quaternion.fromArray(c.quaternion);
      if (c.calibration)
        cam.projectionMatrix.copy(
          SpatialAnimation.projectionMatrix(THREE, c.calibration, 0.03, Math.max(0.1, span * 0.04))
        );
      cam.updateMatrixWorld(true);
      const helper = new THREE.CameraHelper(cam);
      helper.userData.cameraId = c.id;
      visuals.add(helper);
      const row = document.createElement('button');
      row.className = 'camera-row';
      row.textContent = `${c.source === 'estimated' ? '◌' : '◇'} ${c.name} · ${c.time.toFixed(2)} s`;
      row.onclick = () => {
        selectedCamera = doc.cameras.find((x) => x.id === c.id) || null;
        cameraFields();
        if (c.source === 'estimated' && window.spatialSceneAnimation?.cameraEvidence().length) {
          window.spatialSceneAnimation?.seek(c.time);
          window.spatialSceneAnimation?.setFollow(true);
          previewCamera = null;
        } else adopt(c);
      };
      list.append(row);
    }
    for (const cameras of [evidence(), doc.cameras.slice().sort((a, b) => a.time - b.time)])
      if (cameras.length > 1) {
        const line = new THREE.Line(
          new THREE.BufferGeometry().setFromPoints(
            cameras.map((c) => new THREE.Vector3(...c.position))
          ),
          new THREE.LineBasicMaterial({
            color: cameras[0].source === 'estimated' ? 0x7cc9c0 : 0xe6be80
          })
        );
        visuals.add(line);
      }
    draw();
  }
  function cameraFields() {
    const c = selectedCamera;
    $('camera-properties').hidden = !c;
    if (!c) return;
    $('camera-name').value = c.name;
    $('camera-time').value = c.time;
    $('camera-fov').value = c.fov;
    const box = $('camera-position');
    box.replaceChildren();
    c.position.forEach((v, i) => {
      const label = document.createElement('label');
      label.textContent = 'XYZ'[i];
      const input = document.createElement('input');
      input.type = 'number';
      input.step = '.1';
      input.value = v.toFixed(3);
      input.onchange = () => {
        if (!Number.isFinite(input.valueAsNumber)) return;
        record();
        c.position[i] = input.valueAsNumber;
        renderCameras();
        adopt(c);
        changed();
      };
      label.append(input);
      box.append(label);
    });
  }
  function captureCamera() {
    record();
    const c = currentCamera();
    doc.cameras.push(c);
    selectedCamera = c;
    cameraFields();
    renderCameras();
    changed();
    return c;
  }
  $('apply-camera-preset').onclick = () => {
    try {
      if (!state.project || state.preview || state.busy)
        throw Error('请先打开当前项目，结束待确认操作');
      let focus = target.clone();
      const ids = new Set((state.mark?.objects || []).map((o) => o.id));
      if (ids.size) {
        const bounds = new THREE.Box3();
        for (const o of meshList) if (ids.has(o.userData.spatial_id)) bounds.expandByObject(o);
        if (!bounds.isEmpty()) bounds.getCenter(focus);
      }
      const keys = C.presetPath(
        THREE,
        currentCamera(),
        focus.toArray(),
        $('camera-preset').value,
        Number($('preset-duration').value),
        Number($('preset-strength').value) / 100
      );
      record();
      stopPath();
      window.spatialSceneAnimation?.pause();
      window.spatialSceneAnimation?.releaseCamera();
      doc.cameras = keys;
      selectedCamera = null;
      cameraFields();
      $('show-cameras').checked = true;
      renderCameras();
      changed();
      toast('预演轨迹已生成，点击播放路径查看；可撤销或保存');
    } catch (e) {
      toast(e.message);
    }
  };
  $('undo-camera-preset').onclick = undoScene;
  $('capture-camera').onclick = captureCamera;
  $('show-cameras').onchange = () => {
    visuals.visible = $('show-cameras').checked;
    draw();
  };
  for (const [id, field] of [
    ['camera-name', 'name'],
    ['camera-time', 'time'],
    ['camera-fov', 'fov']
  ])
    $(id).onchange = () => {
      if (!selectedCamera) return;
      const value = field === 'name' ? $(id).value : Number($(id).value);
      if (
        field === 'time' &&
        (value < 0 ||
          value > 60 ||
          doc.cameras.some((c) => c !== selectedCamera && c.time === value))
      )
        return toast('每个镜头需要不同的时间，范围 0–60 秒');
      record();
      selectedCamera[field] = value;
      renderCameras();
      adopt(selectedCamera);
      changed();
    };
  $('camera-replace').onclick = () => {
    if (!selectedCamera) return;
    record();
    Object.assign(selectedCamera, {
      position: camera.position.toArray(),
      quaternion: camera.quaternion.toArray(),
      fov: camera.fov
    });
    renderCameras();
    changed();
  };
  $('camera-remove').onclick = () => {
    record();
    doc.cameras = doc.cameras.filter((c) => c !== selectedCamera);
    selectedCamera = null;
    cameraFields();
    renderCameras();
    changed();
  };
  function download(value, name, type = 'application/json') {
    const blob =
      value instanceof Blob
        ? value
        : new Blob([typeof value === 'string' ? value : JSON.stringify(value, null, 2)], { type });
    const url = URL.createObjectURL(blob),
      a = document.createElement('a');
    a.href = url;
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  }
  $('export-cameras').onclick = () =>
    download(
      {
        schema: 'pooh-camera-path-v1',
        coordinates: 'glTF Y-up, camera -Z forward',
        cameras: doc.cameras,
        evidence: evidence()
      },
      'pooh-cameras.json'
    );
  $('import-cameras').onclick = () => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.json';
    input.onchange = async () => {
      try {
        const file = input.files[0];
        if (file.size > 1e6) throw Error('路径文件过大');
        const value = JSON.parse(await file.text());
        if (
          value.schema !== 'pooh-camera-path-v1' ||
          !value.cameras?.length ||
          value.cameras.length > 256 ||
          !value.cameras.every(C.validateCamera)
        )
          throw Error('不支持的路径格式');
        record();
        doc.cameras = value.cameras;
        renderCameras();
        changed();
      } catch (e) {
        toast(e.message);
      }
    };
    input.click();
  };
  function play(onEnd, keys = doc.cameras) {
    const film = typeof keys.pose === 'function' ? keys : null;
    if (!film && keys.length < 2) throw Error('请先保存至少两个镜头');
    stopPath();
    window.spatialSceneAnimation?.pause();
    window.spatialSceneAnimation?.releaseCamera();
    pathPlaying = true;
    pathDone = onEnd;
    const duration = film ? film.duration : Math.max(...keys.map((c) => c.time));
    if (duration <= 0) throw Error('路径时长必须大于零');
    const start = performance.now();
    $('path-play').textContent = '播放中';
    function frame(now) {
      if (!pathPlaying) return;
      const time = Math.min(duration, (now - start) / 1000);
      previewCamera = film ? film.pose(time) : C.samplePath(THREE, keys, time);
      window.poohShotMode?.pathTime(time);
      $('path-status').textContent = time.toFixed(2) + ' / ' + duration.toFixed(2) + ' s';
      draw();
      if (time < duration) pathRAF = requestAnimationFrame(frame);
      else {
        pathPlaying = false;
        $('path-play').textContent = '播放路径';
        pathDone = null;
        onEnd?.();
      }
    }
    frame(start);
  }
  $('path-play').onclick = () => {
    try {
      play();
    } catch (e) {
      toast(e.message);
    }
  };
  $('path-stop').onclick = () => {
    stopPath();
    draw();
  };
  renderer.domElement.addEventListener(
    'pointerdown',
    () => {
      if (!gizmo.dragging) stopPath();
    },
    true
  );
  renderer.domElement.addEventListener('wheel', () => stopPath(), { passive: true });
  renderer.domElement.addEventListener('keydown', (e) => {
    if (
      ['w', 'a', 's', 'd', 'q', 'e', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(
        e.key
      )
    )
      stopPath();
  });
  $('path-record').onclick = async () => {
    if (recording) return;
    let recorder, stream;
    try {
      const film = window.poohShotMode?.active() ? window.poohShotMode.film() : null;
      if (!film) C.pathFrames(THREE, doc.cameras);
      recording = true;
      $('path-record').disabled = true;
      const canvas = document.createElement('canvas');
      canvas.width = 1280;
      canvas.height = 720;
      const context = canvas.getContext('2d'),
        chunks = [];
      stream = canvas.captureStream(30);
      const mime = ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm'].find((m) =>
        MediaRecorder.isTypeSupported(m)
      );
      if (!mime) throw Error('浏览器不支持录像');
      recorder = new MediaRecorder(stream, { mimeType: mime });
      recorder.ondataavailable = (e) => {
        if (e.data.size) chunks.push(e.data);
      };
      const finished = new Promise((resolve) => (recorder.onstop = resolve));
      recorder.start(500);
      let capture = 0;
      const copy = () => {
        context.fillStyle = '#202329';
        context.fillRect(0, 0, 1280, 720);
        const source = renderer.domElement;
        const vp = renderer.getViewport(new THREE.Vector4()),
          ratio = renderer.getPixelRatio();
        context.drawImage(
          source,
          vp.x * ratio,
          source.height - (vp.y + vp.w) * ratio,
          vp.z * ratio,
          vp.w * ratio,
          0,
          0,
          1280,
          720
        );
        if (recorder.state === 'recording') capture = requestAnimationFrame(copy);
      };
      copy();
      await new Promise((resolve, reject) => {
        try {
          play(resolve, film || undefined);
        } catch (e) {
          reject(e);
        }
      });
      recorder.stop();
      await finished;
      cancelAnimationFrame(capture);
      toast('正在编码 MP4…');
      const result = await workbenchFetch('/api/export/mp4', {
        method: 'POST',
        headers: { 'Content-Type': 'video/webm' },
        body: new Blob(chunks, { type: mime })
      });
      if (!result.ok) throw Error('MP4 编码失败');
      download(await result.blob(), 'Pooh-camera-path.mp4');
    } catch (e) {
      toast(e.message);
    } finally {
      if (recorder?.state === 'recording') recorder.stop();
      stream?.getTracks().forEach((t) => t.stop());
      recording = false;
      $('path-record').disabled = false;
    }
  };
  // Layout (layout-mode.js) provides move, rotate, scale and hide controls.
  gizmo.addEventListener('change', () => requestDraw());
  function undoScene() {
    if (!undo.length) return;
    redo.push(JSON.stringify(snapshot()));
    restore(JSON.parse(undo.pop()));
  }
  function lighting() {
    const l = doc.lighting || empty().lighting;
    hemi.intensity = l.ambient;
    sun.intensity = l.key;
    sun.color.set(l.color);
    const a = (l.angle * Math.PI) / 180;
    sun.position.set(Math.sin(a) * 8, 8, Math.cos(a) * 8);
    renderer.toneMappingExposure = l.exposure;
    for (const [id, k] of [
      ['light-ambient', 'ambient'],
      ['light-key', 'key'],
      ['light-angle', 'angle'],
      ['light-color', 'color'],
      ['light-exposure', 'exposure']
    ])
      $(id).value = l[k];
    draw();
  }
  for (const [id, k] of [
    ['light-ambient', 'ambient'],
    ['light-key', 'key'],
    ['light-angle', 'angle'],
    ['light-color', 'color'],
    ['light-exposure', 'exposure']
  ])
    $(id).oninput = () => {
      doc.lighting[k] = k === 'color' ? $(id).value : Number($(id).value);
      lighting();
      changed();
    };
  $('light-preset').onchange = () => {
    doc.lighting = {
      studio: empty().lighting,
      day: { ambient: 1.2, key: 1.6, angle: 50, color: '#ffffff', exposure: 1 },
      warm: { ambient: 0.5, key: 2, angle: 75, color: '#ffbe80', exposure: 0.9 },
      night: { ambient: 0.15, key: 0.8, angle: -40, color: '#829fff', exposure: 0.7 }
    }[$('light-preset').value];
    lighting();
    changed();
  };
  $('light-reset').onclick = () => {
    doc.lighting = empty().lighting;
    lighting();
    changed();
  };
  function glb() {
    return new Promise((resolve, reject) => {
      try {
        const roots = [...(model ? [model] : []), authoring];
        const cameras = new THREE.Group();
        cameras.name = 'Pooh authored cameras';
        for (const c of doc.cameras) {
          const cam = new THREE.PerspectiveCamera(c.fov, 16 / 9, 0.01, 10000);
          cam.name = c.name;
          cam.position.fromArray(c.position);
          cam.quaternion.fromArray(c.quaternion);
          cameras.add(cam);
        }
        roots.push(cameras, sun.clone(), fill.clone());
        new THREE.GLTFExporter().parse(roots, resolve, {
          binary: true,
          animations: model?.animations || [],
          onlyVisible: true
        });
      } catch (e) {
        reject(e);
      }
    });
  }
  // Apply to scene (layout-mode.js) saves the visible layout as a reviewable Blender candidate.
  async function bake() {
    let busy = false;
    try {
      if (baking) return;
      baking = busy = true;
      if (state.preview) throw Error('请先接受或舍弃当前候选');
      if (model && state.layer !== 'model') throw Error('请先切换到白模再保存候选');
      if (!model && !authoring.children.length) throw Error('请先添加一个物体');
      await save();
      const data = await glb();
      await api(`/api/projects/${state.project.id}/studio/bake`, {
        method: 'POST',
        headers: { 'x-scene-version': state.project.version, 'Content-Type': 'model/gltf-binary' },
        body: data
      });
      toast('正在导出 Blender 候选；完成后可预览和接受');
    } catch (e) {
      toast(e.message);
    } finally {
      if (busy) baking = false;
    }
  }
  let baking = false;
  function captureDepth() {
    const width = 1280,
      height = 720,
      cam = camera.clone();
    cam.aspect = width / height;
    cam.updateProjectionMatrix();
    cam.updateMatrixWorld(true);
    const saved = renderer.getRenderTarget(),
      savedViewport = renderer.getViewport(new THREE.Vector4()),
      clear = new THREE.Color();
    renderer.getClearColor(clear);
    const alpha = renderer.getClearAlpha(),
      override = scene.overrideMaterial,
      visibility = [visuals.visible, gizmo.visible, cloud?.visible],
      sceneVisibility = scene.children.map((o) => [o, o.visible]);
    const rt = new THREE.WebGLRenderTarget(width, height);
    let data;
    try {
      for (const [o] of sceneVisibility)
        if (o !== model && o !== authoring && !o.isLight && !o.userData.stageActors)
          o.visible = false;
      visuals.visible = false;
      gizmo.visible = false;
      if (cloud) cloud.visible = false;
      scene.overrideMaterial = new THREE.MeshDepthMaterial({
        depthPacking: THREE.RGBADepthPacking
      });
      renderer.setRenderTarget(rt);
      renderer.setClearColor(0xffffff, 1);
      renderer.clear();
      renderer.render(scene, cam);
      const bytes = new Uint8Array(width * height * 4);
      renderer.readRenderTargetPixels(rt, 0, 0, width, height, bytes);
      data = C.encodeLogDepth(C.decodePackedDepth(bytes, cam.near, cam.far));
    } finally {
      scene.overrideMaterial?.dispose();
      scene.overrideMaterial = override;
      renderer.setRenderTarget(saved);
      renderer.setClearColor(clear, alpha);
      renderer.setViewport(savedViewport);
      visuals.visible = visibility[0];
      gizmo.visible = visibility[1];
      if (cloud) cloud.visible = visibility[2];
      for (const [o, visible] of sceneVisibility) o.visible = visible;
      rt.dispose();
      draw();
    }
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext('2d'),
      pixels = ctx.createImageData(width, height);
    for (let y = 0; y < height; y++)
      for (let x = 0; x < width; x++) {
        const v = data.pixels[(height - 1 - y) * width + x],
          i = (y * width + x) * 4;
        pixels.data.set([v, v, v, 255], i);
      }
    ctx.putImageData(pixels, 0, 0);
    return {
      image: canvas.toDataURL('image/png'),
      camera: C.serializeCamera({
        ...currentCamera(),
        position: cam.position.toArray(),
        quaternion: cam.quaternion.toArray(),
        fov: cam.fov
      }),
      zMin: data.zMin,
      zMax: data.zMax
    };
  }
  // A fixed studio light in camera space keeps clay neutral even under coloured scene lights.
  const clay = new THREE.MeshNormalMaterial({
    side: THREE.DoubleSide,
    skinning: true,
    morphTargets: true
  });
  clay.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace(
      'packNormalToRGB( normal )',
      'vec3(0.43 + 0.52 * max(dot(normal, normalize(vec3(-0.45, 0.75, 0.65))), 0.0) + 0.05 * max(normal.z, 0.0))'
    );
  };
  window.poohSceneTools = {
    detachTransform() {
      gizmo.detach();
    },
    bake,
    // Shot mode (shot-mode.js) edits keyframes freely: any count up to 256, times within 0–60 s, one undo step per call.
    setCameras(keys) {
      if (!state.project || state.preview) throw Error('请先打开项目并处理当前候选');
      if (
        !Array.isArray(keys) ||
        keys.length > 256 ||
        !keys.every(C.validateCamera) ||
        keys.some((k) => k.time < 0 || k.time > 60)
      )
        throw Error('镜头格式不正确');
      record();
      stopPath();
      doc.cameras = JSON.parse(JSON.stringify(keys));
      selectedCamera = null;
      cameraFields();
      renderCameras();
      changed();
    },
    get dirty() {
      return dirty;
    },
    replaceCameras(keys) {
      if (!state.project || state.preview) throw Error('请先打开项目并处理当前候选');
      if (
        !Array.isArray(keys) ||
        keys.length < 2 ||
        keys.length > 256 ||
        !keys.every(C.validateCamera) ||
        keys[0].time !== 0 ||
        keys.some((k, i) => k.time < 0 || k.time > 60 || (i > 0 && k.time <= keys[i - 1].time))
      )
        throw Error('镜头轨迹格式不正确');
      record();
      stopPath();
      doc.cameras = JSON.parse(JSON.stringify(keys));
      selectedCamera = null;
      cameraFields();
      $('show-cameras').checked = true;
      visuals.visible = true;
      renderCameras();
      changed();
    },
    async instructions() {
      if (!state.project || state.preview) return '';
      const value = snapshot();
      if (!value.primitives.length && !value.transforms.length && !value.cameras.length) return '';
      await save();
      return (
        '\n用户的场景工作区草稿位于 evidence/studio/' +
        state.project.version +
        '.json。包含在当前版本基础上添加的 primitives、transform 局部变换和相机路径。对象与坐标为 glTF Y-up；请与截图和明确修改要求共同读取，保留未选定对象。草稿不是已验收几何。'
      );
    },
    loadedScene,
    page,
    save,
    snapshot,
    evidence,
    captureDepth,
    glb,
    download,
    play,
    stopPath,
    captureCamera,
    renderShot(render, cam, useClay = false) {
      const previous = scene.overrideMaterial,
        background = scene.background,
        fog = scene.fog;
      const visibility = scene.children.map((o) => [o, o.visible]);
      try {
        if (useClay) {
          scene.overrideMaterial = clay;
          scene.background = null;
          scene.fog = null;
        }
        for (const [o] of visibility)
          if (o !== model && o !== authoring && !o.isLight && !o.userData.stageActors)
            o.visible = false;
        render.render(scene, cam);
      } finally {
        scene.overrideMaterial = previous;
        scene.background = background;
        scene.fog = fog;
        for (const [o, visible] of visibility) o.visible = visible;
      }
    },
    applyCamera() {
      if (previewCamera) {
        camera.position.fromArray(previewCamera.position);
        camera.quaternion.fromArray(previewCamera.quaternion);
        camera.fov = previewCamera.fov;
        const vp = renderer.getViewport(new THREE.Vector4());
        camera.aspect = recording ? 16 / 9 : vp.z / Math.max(1, vp.w);
        camera.updateMatrixWorld(true);
        camera.updateProjectionMatrix();
        if (previewCamera.calibration) {
          camera.projectionMatrix.copy(
            SpatialAnimation.projectionMatrix(
              THREE,
              previewCamera.calibration,
              camera.near,
              camera.far
            )
          );
          camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
        }
      }
    },
    pathFrames: () => C.pathFrames(THREE, doc.cameras),
    currentCamera: () => C.serializeCamera(currentCamera()),
    get cameras() {
      return doc.cameras;
    }
  };
  window.addEventListener('beforeunload', (e) => {
    if (dirty) {
      e.preventDefault();
      e.returnValue = '';
    }
  });
  if (state.project) loadedScene();
})();
