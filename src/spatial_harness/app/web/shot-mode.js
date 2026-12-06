/* Shot mode designs camera moves directly in the scene.
   - Shots on the bottom toolbar opens this mode. The camera and camera movement tools in More tools,
     the drawn path tool, the film workspace's Shots step and the browser preview also open it.
   - Keyframes are cameras in the scene: drag one to move it (Shift: height), drag its aim dot to turn it.
     A centripetal curve joins them; each segment eases or runs at constant speed. K places one at the view.
   - A viewfinder shows the shot at the playhead in 16:9 or 9:16. Look through camera makes it the main view.
   - Camera presets (orbit, push in, pull back, track and rise) and a drawn ground path write editable keyframes.
   - The source video's reconstructed camera is a grey reference path; a dot on it copies that pose.
   Save stores keys in the project's scene draft (scene-tools.js) as cameras with position,
   quaternion, fov and time, plus target, focal, ease and aspect; PoohStudioCore.samplePath follows the same
   curve, so path playback, MP4 recording and provider frames match the preview. Nothing here calls a model. */
'use strict';
(() => {
  const tools = window.poohSceneTools,
    C = window.PoohStudioCore,
    S = window.PoohPrevisStage;
  if (!tools || !C || window.poohShotMode) return;
  const $ = (id) => document.getElementById(id),
    body = document.body,
    engine = () => window.spatialSceneAnimation;
  const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z);
  const uid = () =>
    globalThis.crypto?.randomUUID?.() || String(Date.now()) + Math.random().toString(16).slice(2);
  const fmt = (s, precision = 1) => {
    s = Math.max(0, s || 0);
    const m = Math.floor(s / 60);
    return (
      String(m).padStart(2, '0') +
      ':' +
      (s - m * 60).toFixed(precision).padStart(3 + precision, '0')
    );
  };
  const ICON = {
    play: '<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M4 2.5v11l9-5.5z" fill="currentColor"/></svg>',
    pause:
      '<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M4 2.5h3v11H4zM9 2.5h3v11H9z" fill="currentColor"/></svg>',
    camera:
      '<svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true"><path d="M2 5.2h8.2v6.6H2zM10.2 7.2 14 5.2v6.6l-3.8-2" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>'
  };

  const manualAspects = new Map();
  let on = false,
    keys = [],
    selected = null,
    t = 0,
    playing = false,
    aspect = 16 / 9,
    lookThrough = false,
    showRef = true,
    drawing = null,
    undoKeys = null,
    active = null,
    filmView = false,
    rate = 1;
  const stage = () => (window.poohStage?.ready() ? window.poohStage : null),
    cameras = () => stage()?.doc.cameras || [],
    activeCam = () => cameras().find((c) => c.id === active) || null;
  let loadedFor = null,
    lastNow = 0,
    raf = 0,
    exporting = false,
    prevShowCameras = null,
    groundY = 0,
    sourcePreview = null;

  // ---------------------------------------------------------------- UI
  const toolButton = document.createElement('button');
  toolButton.type = 'button';
  toolButton.id = 'toolbar-shot';
  toolButton.className = 'tool tb-text';
  toolButton.title = '镜头 · 在场景里摆机位、设计运镜';
  toolButton.setAttribute('aria-pressed', 'false');
  toolButton.innerHTML = ICON.camera + '<span class="tb-label">镜头</span>';
  toolButton.onclick = () => (on ? exit() : enter());

  const panel = document.createElement('aside');
  panel.id = 'shot-panel';
  panel.hidden = true;
  panel.setAttribute('aria-label', '镜头');
  panel.innerHTML = `<header><strong>镜头</strong><div class="shot-seg" role="group" aria-label="画幅"><button type="button" id="shot-ar-auto" aria-pressed="true">自动</button><button type="button" id="shot-ar-169" aria-pressed="false">16:9</button><button type="button" id="shot-ar-916" aria-pressed="false">9:16</button></div><button type="button" id="shot-close" class="shot-x" aria-label="退出镜头模式">×</button></header>
 <div class="shot-scroll">
  <section id="shot-cam-section"><h3>机位</h3><div id="shot-cams" role="listbox" aria-label="机位"></div>
   <div class="shot-row stage-tools"><button type="button" class="shot-btn shot-primary" id="shot-cam-add">在当前视角放机位</button><span class="shot-row"><button type="button" class="shot-btn" id="shot-cam-copy">复制</button><button type="button" class="shot-btn" id="shot-cam-delete">删除</button></span></div>
   <div class="shot-props" id="shot-cam-props" hidden>
    <label for="shot-cam-name">名字</label><input type="text" id="shot-cam-name" maxlength="40">
    <label>跟拍</label><div class="shot-seg" role="group" aria-label="跟拍"><button type="button" data-follow="">自由</button><button type="button" data-follow="aim" title="按关键帧移动，一直对着演员">盯着</button><button type="button" data-follow="follow" title="和演员一起移动">跟着</button></div>
    <label class="shot-f-any" for="shot-f-actor">演员</label><select class="shot-f-any" id="shot-f-actor"></select>
    <label class="shot-f-any">景别</label><div class="shot-seg shot-f-any" role="group" aria-label="景别"><button type="button" data-size="wide">远</button><button type="button" data-size="full">全</button><button type="button" data-size="mid">中</button><button type="button" data-size="close">近</button><button type="button" data-size="over">过肩</button></div>
    <label class="shot-f-over" for="shot-f-over">从谁的肩后</label><select class="shot-f-over" id="shot-f-over"></select>
    <label class="shot-f-follow" for="shot-f-angle">角度</label><div class="shot-row shot-f-follow"><input type="range" id="shot-f-angle" min="-180" max="180" step="5"><span id="shot-f-angle-v"></span></div>
    <label class="shot-f-follow"></label><div class="shot-seg shot-f-follow" role="group" aria-label="角度"><button type="button" data-side="0">正面</button><button type="button" data-side="40">侧前</button><button type="button" data-side="90">侧面</button><button type="button" data-side="180">背面</button></div>
    <label class="shot-f-follow" for="shot-f-lift">高低</label><div class="shot-row shot-f-follow"><input type="range" id="shot-f-lift" min="-1.5" max="4" step="0.05"><span id="shot-f-lift-v"></span></div>
    <label class="shot-f-follow" for="shot-f-zoom">远近</label><div class="shot-row shot-f-follow"><input type="range" id="shot-f-zoom" min="0.4" max="2.5" step="0.05"><span id="shot-f-zoom-v"></span></div>
    <label class="shot-f-follow" for="shot-f-focal">焦距</label><div class="shot-row shot-f-follow"><input type="range" id="shot-f-focal" min="14" max="135" step="1"><span id="shot-f-focal-v"></span></div>
   </div></section>
  <section id="shot-cut-section"><h3>镜头表</h3><div id="shot-cuts"></div><div class="shot-row stage-tools"><button type="button" class="shot-btn shot-primary" id="shot-cut">从这里切到这个机位</button></div>
   <div class="shot-toggle"><span>总长<small id="shot-length-note"></small></span><span class="shot-row"><input type="number" id="shot-length" class="shot-num" min="0.5" max="60" step="0.5" aria-label="总长（秒）"><button type="button" class="shot-btn" id="shot-length-auto">自动</button></span></div></section>
  <section class="shot-free"><h3>快速起稿</h3><div class="shot-chips" id="shot-presets"><button type="button" data-preset="orbit">环绕</button><button type="button" data-preset="push">推近</button><button type="button" data-preset="pull">拉远</button><button type="button" data-preset="truck">横移</button><button type="button" data-preset="crane">升起</button><button type="button" id="shot-draw">手绘轨迹</button></div></section>
  <section class="shot-free"><h3>运镜关键帧</h3><div id="shot-keys" role="listbox" aria-label="运镜关键帧"></div><div class="shot-add"><button type="button" class="shot-btn shot-primary" id="shot-add">在当前视角加关键帧</button></div></section>
  <div class="shot-props" id="shot-props" hidden>
   <label for="shot-time">时间</label><div class="shot-row"><input type="range" id="shot-time" min="0" max="60" step="0.1"><span id="shot-time-v"></span></div>
   <label for="shot-focal">焦距</label><div class="shot-row"><input type="range" id="shot-focal" min="14" max="135" step="1"><span id="shot-focal-v"></span></div>
   <label for="shot-roll">侧倾</label><div class="shot-row"><input type="range" id="shot-roll" min="-90" max="90" step="1"><span id="shot-roll-v"></span></div>
   <label>到下一个</label><div class="shot-seg" role="group" aria-label="到下一个关键帧的运动方式"><button type="button" id="shot-ease-smooth" aria-pressed="true">缓入缓出</button><button type="button" id="shot-ease-linear" aria-pressed="false">匀速</button></div>
   <div class="shot-actions"><button type="button" class="shot-btn" id="shot-replace">用当前视角替换</button><button type="button" class="shot-btn" id="shot-look-key">从这一帧看</button><button type="button" class="shot-btn" id="shot-delete">删除</button></div>
  </div>
  <section id="shot-ref-section" hidden><h3>参考</h3><div class="shot-toggle"><span>原片机位<small>灰色轨迹；点圆点可复制成关键帧</small></span><button type="button" class="shot-switch" id="shot-ref" role="switch" aria-checked="true" aria-label="显示原片机位"></button></div></section>
  <section><h3>输出</h3><div class="shot-out"><button type="button" class="shot-btn" id="shot-mp4">录制白模预演 MP4</button><button type="button" class="shot-btn" id="shot-light">光照</button><button type="button" class="shot-btn" id="shot-image" title="从选中的机位看出去，再打开 AI 出图（用当前场景和原图生成一张真实感图片）">AI 出图 · 选中的机位</button><button type="button" class="shot-btn" disabled>AI 视频 · 之后</button></div></section>
 </div>
 <footer><span id="shot-save-state"></span><button type="button" class="shot-btn shot-primary" id="shot-save">保存</button></footer>`;
  const host = document.querySelector('.viewport-panel') || viewport;
  host.append(panel);

  const bar = document.createElement('div');
  bar.id = 'shot-timeline';
  bar.hidden = true;
  bar.innerHTML =
    '<button type="button" class="shot-play" aria-label="播放"></button><div class="shot-track" role="slider" tabindex="0" aria-label="镜头时间" aria-valuemin="0"><div class="shot-rail"></div><div class="shot-span"></div><div class="shot-ticks"></div><div class="shot-dias"></div><div class="shot-head"></div></div><span class="shot-time"></span><button type="button" class="shot-look shot-rate" title="播放速度" data-no-i18n>1×</button><button type="button" class="shot-look shot-film" aria-pressed="false" title="取景器按镜头表切换机位">看成片</button><button type="button" class="shot-look" aria-pressed="false">从镜头看</button>';
  host.append(bar);
  const finder = document.createElement('div');
  finder.id = 'shot-finder';
  finder.hidden = true;
  finder.setAttribute('aria-hidden', 'true');
  finder.innerHTML =
    '<span></span><i></i><i></i><div class="finder-bar"><button type="button" data-finder="find" title="在场景里找到这个机位">找到它</button><button type="button" data-finder="next" title="看下一个机位">换一个</button><button type="button" data-finder="delete" title="删除这个机位">删除</button></div>';
  finder.removeAttribute('aria-hidden');
  host.append(finder);
  finder.querySelector('.finder-bar').onclick = (e) => {
    const what = e.target.closest('[data-finder]')?.dataset.finder,
      c = viewCam();
    if (!what || !c) return;
    pause();
    if (what === 'next') {
      const list = cameras(),
        i = list.findIndex((x) => x.id === c.id);
      setActive(list[(i + 1) % list.length].id);
    } else if (what === 'delete') deleteCamera(c.id);
    else findCamera(c.id);
  };
  function deleteCamera(id) {
    const s = stage(),
      c = cameras().find((x) => x.id === id);
    if (!s || !c) return;
    setLook(false);
    s.edit(() => {
      S.removeCamera(s.doc, id);
    });
    const keep = () => (s.drafting() ? null : s.save().catch((e) => say(e.message, e.action)));
    keep();
    say('已删除「' + c.name + '」', () => {
      s.undo();
      return keep();
    });
  }
  /* Turn the view so the camera is in the middle, seen from behind and above, and select it. */
  function findCamera(id) {
    const p = camPose(
        cameras().find((x) => x.id === id),
        t
      ),
      s = stage();
    if (!p || !s) return;
    s.leavePlan();
    setLook(false);
    const u = s.doc.scale.units,
      d = p.target.map((v, i) => v - p.position[i]);
    target.set(...p.position);
    distance = Math.max(5 * u, Math.min(distance, 9 * u));
    yaw = Math.atan2(-d[0], -d[2]) + 0.6;
    pitch = 0.5;
    redraw();
    window.poohSelect?.camera(id);
    say('机位在画面中间，粉色框就是它');
  }
  const note = document.createElement('div');
  note.id = 'shot-toast';
  note.hidden = true;
  note.setAttribute('role', 'status');
  note.innerHTML = '<span></span><button type="button" class="shot-btn"></button>';
  host.append(note);
  const play = bar.querySelector('.shot-play'),
    track = bar.querySelector('.shot-track'),
    lookButton = bar.querySelector('.shot-look:not(.shot-rate):not(.shot-film)'),
    filmButton = bar.querySelector('.shot-film'),
    rateButton = bar.querySelector('.shot-rate');
  play.innerHTML = ICON.play;

  // ---------------------------------------------------------------- keys <-> scene draft
  const sorted = () => keys.slice().sort((a, b) => a.t - b.t);
  const endTime = () => (keys.length ? Math.max(...keys.map((k) => k.t)) : 0);
  const cutEnd = () => (stage() ? S.filmEnd(stage().doc) : endTime());
  const cameraLimit = () => S?.cameraTimeLimit?.(stage()?.doc) ?? 60;
  const sourceView = () =>
    sourcePreview?.load.status === 'ready' && sourcePreview.load === currentModelLoad()
      ? sourcePreview
      : null;
  // An unauthored stage can play its model in the viewport. Film output uses cutEnd.
  const playEnd = () =>
    sourceView()?.end ??
    (cutEnd() || Math.min(cameraLimit(), loadedModelAnimation().duration_seconds || 0));
  const trackLength = () =>
    Math.max(
      sourceView()?.end ?? 0,
      Math.min(
        cameraLimit(),
        Math.max(
          12,
          Math.ceil(Math.max(playEnd(), endTime(), stage() ? S.autoEnd(stage().doc) : 0) + 2)
        )
      )
    );
  const sel = () => keys.find((k) => k.id === selected) || null;
  function fromDraft(cams) {
    const own = cams.filter((c) => C.validateCamera(c) && c.source !== 'estimated');
    if (own[0]?.aspect > 0) aspect = own[0].aspect < 1 ? 9 / 16 : 16 / 9;
    return own.map((c) => {
      const pos = V(...c.position);
      let aimAt;
      if (C.isShotKey(c)) aimAt = V(...c.target);
      else {
        const forward = V(0, 0, -1).applyQuaternion(new THREE.Quaternion(...c.quaternion));
        aimAt = pos
          .clone()
          .addScaledVector(forward, Math.max(span * 0.15, pos.distanceTo(target) * 0.9));
      }
      return {
        id: c.id || uid(),
        name: c.name || '',
        t: Math.max(0, Math.min(60, c.time)),
        pos,
        target: aimAt,
        focal: Math.round(
          Number.isFinite(c.focal) ? c.focal : C.focalFor(c.fov, c.aspect || 16 / 9)
        ),
        ease: c.ease === 'linear' ? 'linear' : 'smooth',
        roll: Number.isFinite(c.roll) ? c.roll : 0
      };
    });
  }
  const fromStage = (list) =>
    list.map((k) => ({
      id: k.id,
      name: k.name,
      t: k.t,
      pos: V(...k.position),
      target: V(...k.target),
      focal: k.focal,
      ease: k.ease,
      roll: k.roll
    }));
  // Two keys cannot share a time: the later one in the list moves on by a tenth of a second.
  function toStage(list = keys) {
    let last = -1;
    return list
      .slice()
      .sort((a, b) => a.t - b.t)
      .map((k) => {
        const t = (last =
          Math.max(0, k.t) > last
            ? Math.round(Math.max(0, k.t) * 1e6) / 1e6
            : Math.round((last + 0.1) * 1e6) / 1e6);
        return {
          id: String(k.id).slice(0, 64),
          name: (k.name || '').slice(0, 40),
          t,
          position: k.pos.toArray(),
          target: k.target.toArray(),
          focal: Math.max(8, Math.min(400, k.focal)),
          ease: k.ease,
          roll: k.roll || 0
        };
      })
      .filter((k) => k.t <= cameraLimit());
  }
  function toDraft(list = keys) {
    return list
      .slice()
      .sort((a, b) => a.t - b.t)
      .map((k, i) => ({
        id: k.id,
        name: k.name || '关键帧 ' + (i + 1),
        position: k.pos.toArray(),
        target: k.target.toArray(),
        quaternion: C.aim(THREE, k.pos.toArray(), k.target.toArray()),
        focal: k.focal,
        fov: C.verticalFov(k.focal, aspect),
        aspect,
        ease: k.ease,
        roll: k.roll || 0,
        time: Math.round(k.t * 1e6) / 1e6,
        source: 'authored'
      }));
  }
  // Cameras are part of the play (stage document). The active one is also kept in the scene draft for the older exports.
  function commit() {
    const s = stage();
    if (s)
      s.edit(() => {
        let c = activeCam();
        if (!c) {
          if (!keys.length) return false;
          c = newCam(s.doc);
        }
        c.keys = toStage();
      });
    if (keys.length || tools.cameras?.length)
      try {
        tools.setCameras(toDraft());
      } catch (e) {
        if (!s) say(e.message);
      }
    status();
  }
  function newCam(doc) {
    if (doc.cameras.length >= S.MAX_CAMERAS) throw Error('机位过多');
    const word = window.poohI18n?.lang === 'en' ? 'Camera ' : '机位 ',
      names = new Set(doc.cameras.map((c) => c.name));
    let n = 1;
    while (names.has(word + n)) n++;
    const c = {
      id: 'c' + uid().replace(/[^\w]/g, '').slice(0, 16),
      name: word + n,
      keys: [],
      follow: null
    };
    doc.cameras.push(c);
    active = c.id;
    return c;
  }
  /* The play changed (edit, undo, load): read the active camera back from it. */
  function stageChanged(loaded = false) {
    const s = stage();
    if (!s) return refresh();
    if (loaded && !s.doc.cameras.length && s.info().revision === 0) {
      // only for a play that was never saved: deleted cameras stay deleted
      const own = fromDraft(tools.cameras || []);
      if (own.length) {
        const d = s.doc;
        newCam(d);
        d.cameras[0].keys = toStage(own);
        s.importCameras(d.cameras);
        d.portrait = aspect < 1;
      }
    }
    aspect = outputAspect();
    if (!activeCam()) active = s.doc.cameras[0]?.id ?? null;
    const c = activeCam();
    keys = c ? fromStage(c.keys) : [];
    if (selected !== null && !keys.some((k) => k.id === selected))
      selected = loaded ? (keys[0]?.id ?? null) : null;
    refresh();
  }
  function setActive(id) {
    active = id;
    const c = activeCam();
    keys = c ? fromStage(c.keys) : [];
    selected = keys[0]?.id ?? null;
    window.poohStage?.deselect();
    setFilm(false);
    refresh();
  }
  function snapshot() {
    undoKeys = keys.map((k) => ({ ...k, pos: k.pos.clone(), target: k.target.clone() }));
  }
  function restore() {
    if (stage()) {
      undoKeys = null;
      stage().undo();
      return;
    }
    if (!undoKeys) return;
    keys = undoKeys;
    undoKeys = null;
    selected = sorted()[0]?.id ?? null;
    commit();
    refresh();
  }
  function load() {
    keys = fromDraft(tools.cameras || []);
    selected = sorted()[0]?.id ?? null;
    t = sorted()[0]?.t ?? 0;
    undoKeys = null;
    const box = model ? new THREE.Box3().setFromObject(model) : null;
    groundY = box && !box.isEmpty() ? box.min.y : 0;
    buildReference();
    refresh();
    window.poohStage?.load();
  }
  function status() {
    const s = $('shot-save-state'),
      unsaved = tools.dirty || !!window.poohStage?.dirty;
    s.textContent = unsaved ? '有未保存的修改' : '已保存';
    $('shot-save').disabled = !unsaved;
  }

  // ---------------------------------------------------------------- 3D helpers
  const helpers = new THREE.Group();
  helpers.name = 'Pooh shot keys';
  helpers.userData.referenceHelper = true;
  helpers.visible = false;
  scene.add(helpers);
  const keyMat = new THREE.LineBasicMaterial({ color: 0xf0b85a }),
    keySelMat = new THREE.LineBasicMaterial({ color: 0xffe0a6 }),
    headMat = new THREE.LineBasicMaterial({ color: 0xa89eff });
  function glyph(mat) {
    const g = new THREE.Group(),
      w = 0.68,
      h = 0.4,
      d = 1,
      c = [V(-w, h, d), V(w, h, d), V(w, -h, d), V(-w, -h, d)],
      pts = [];
    for (const p of c) pts.push(V(), p);
    for (let i = 0; i < 4; i++) pts.push(c[i], c[(i + 1) % 4]);
    pts.push(V(-0.2, h + 0.04, d), V(0, h + 0.24, d), V(0, h + 0.24, d), V(0.2, h + 0.04, d));
    g.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts), mat));
    const box = new THREE.Mesh(
      new THREE.BoxGeometry(0.44, 0.32, 0.4),
      new THREE.MeshBasicMaterial({ color: mat.color.getHex() })
    );
    box.position.z = -0.16;
    g.add(box);
    const pick = new THREE.Mesh(
      new THREE.SphereGeometry(0.8, 10, 8),
      new THREE.MeshBasicMaterial({ visible: false })
    );
    g.add(pick);
    g.userData.pick = pick;
    g.traverse((o) => {
      o.userData.referenceHelper = true;
      o.renderOrder = 7;
    });
    return g;
  }
  const glyphs = new Map();
  const pathLine = new THREE.Line(
    new THREE.BufferGeometry(),
    new THREE.LineBasicMaterial({ color: 0xf0b85a, transparent: true, opacity: 0.9 })
  );
  helpers.add(pathLine);
  const drops = new THREE.LineSegments(
    new THREE.BufferGeometry(),
    new THREE.LineBasicMaterial({ color: 0xf0b85a, transparent: true, opacity: 0.25 })
  );
  helpers.add(drops);
  const aimLine = new THREE.Line(
    new THREE.BufferGeometry(),
    new THREE.LineDashedMaterial({ color: 0xffe0a6, dashSize: 1, gapSize: 0.6 })
  );
  helpers.add(aimLine);
  const aimDot = new THREE.Mesh(
    new THREE.SphereGeometry(1, 16, 12),
    new THREE.MeshBasicMaterial({ color: 0xffe0a6, depthTest: false })
  );
  aimDot.renderOrder = 8;
  helpers.add(aimDot);
  const head = glyph(headMat);
  helpers.add(head);
  const otherMat = new THREE.LineBasicMaterial({ color: 0x7fb4e6 }),
    others = new Map(); // the other cameras of the play
  const gimbal = new THREE.Group();
  gimbal.visible = false;
  helpers.add(gimbal); // rings to turn the selected key: yaw, pitch, roll
  for (const [name, color] of [
    ['yaw', 0xc89000],
    ['pitch', 0xc81c10],
    ['roll', 0x1058d8]
  ]) {
    const r = new THREE.Mesh(
      new THREE.TorusGeometry(name === 'roll' ? 0.86 : name === 'pitch' ? 0.93 : 1, 0.022, 8, 72),
      new THREE.MeshBasicMaterial({
        color,
        depthTest: false,
        transparent: true,
        opacity: 0.95,
        toneMapped: false
      })
    );
    r.renderOrder = 9;
    r.userData = { spin: name, referenceHelper: true };
    gimbal.add(r);
  }
  const reference = new THREE.Group();
  helpers.add(reference);
  let refDots = [];
  const unit = () => Math.max(0.02, span * 0.03);
  function buildReference() {
    for (const o of [...reference.children]) {
      reference.remove(o);
      o.geometry?.dispose();
    }
    refDots = [];
    const evidence = (tools.evidence?.() || []).filter((c) => C.validateCamera(c));
    $('shot-ref-section').hidden = !evidence.length;
    if (evidence.length < 2) return;
    const line = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints(evidence.map((c) => V(...c.position))),
      new THREE.LineDashedMaterial({
        color: 0x8a909a,
        dashSize: unit() * 0.6,
        gapSize: unit() * 0.4
      })
    );
    line.computeLineDistances();
    reference.add(line);
    const step = Math.max(1, Math.ceil(evidence.length / 24));
    for (let i = 0; i < evidence.length; i += step) {
      const c = evidence[i],
        dot = new THREE.Mesh(
          new THREE.SphereGeometry(1, 12, 8),
          new THREE.MeshBasicMaterial({ color: 0x9aa0aa })
        );
      dot.position.fromArray(c.position);
      dot.userData.ref = c;
      reference.add(dot);
      refDots.push(dot);
    }
  }
  function refreshHelpers() {
    const s = unit();
    for (const [id, g] of glyphs)
      if (!keys.some((k) => k.id === id)) {
        helpers.remove(g);
        glyphs.delete(id);
      }
    for (const k of keys) {
      let g = glyphs.get(k.id);
      if (!g) {
        g = glyph(keyMat);
        g.userData.pick.userData.keyId = k.id;
        glyphs.set(k.id, g);
        helpers.add(g);
      }
      const chosen = k.id === selected;
      g.children[0].material = chosen ? keySelMat : keyMat;
      g.children[1].material.color.set(chosen ? 0xffe0a6 : 0xf0b85a);
      g.position.copy(k.pos);
      g.lookAt(k.target);
    }
    const ks = sorted();
    if (ks.length > 1) {
      pathLine.geometry.setFromPoints(
        new THREE.CatmullRomCurve3(
          ks.map((k) => k.pos),
          false,
          'centripetal'
        ).getPoints(ks.length * 24)
      );
      pathLine.visible = true;
    } else pathLine.visible = false;
    const d = [];
    for (const k of ks) d.push(k.pos, V(k.pos.x, groundY, k.pos.z));
    drops.geometry.setFromPoints(d);
    const k = sel();
    aimLine.visible = aimDot.visible = !!k;
    if (k) {
      aimLine.geometry.setFromPoints([k.pos, k.target]);
      aimLine.material.dashSize = s * 0.5;
      aimLine.material.gapSize = s * 0.3;
      aimLine.computeLineDistances();
      aimDot.position.copy(k.target);
    }
    reference.visible = showRef;
    const moving = ['follow', 'pov'].includes(activeCam()?.follow?.mode);
    for (const g of glyphs.values()) g.visible = !moving;
    if (moving) pathLine.visible = drops.visible = aimLine.visible = aimDot.visible = false;
    else drops.visible = true;
    if (activeCam()?.follow) aimLine.visible = aimDot.visible = false;
    gimbal.visible = !!k && !moving && !document.body.classList.contains('director-simple');
    if (gimbal.visible) {
      gimbal.position.copy(k.pos);
      const q = new THREE.Quaternion(...C.aim(THREE, k.pos.toArray(), k.target.toArray()));
      gimbal.children[0].quaternion.setFromAxisAngle(V(1, 0, 0), Math.PI / 2);
      gimbal.children[1].quaternion
        .copy(q)
        .multiply(new THREE.Quaternion().setFromAxisAngle(V(0, 1, 0), Math.PI / 2));
      gimbal.children[2].quaternion.copy(q);
      gimbal.children[0].visible = gimbal.children[1].visible = !activeCam()?.follow;
    }
    for (const [id, g] of others)
      if (id === active || !cameras().some((c) => c.id === id)) {
        helpers.remove(g);
        others.delete(id);
      }
    for (const c of cameras())
      if (c.id !== active && !others.has(c.id)) {
        const g = glyph(otherMat);
        g.userData.pick.userData.camId = c.id;
        others.set(c.id, g);
        helpers.add(g);
      }
  }
  // Markers keep a steady size on screen (like move/rotate handles), never larger than ~3 % of the scene:
  // sized by the scene alone they became metres wide in a large set and filled the view up close.
  function fitSizes() {
    const eye = V(
      target.x + distance * Math.sin(yaw) * Math.cos(pitch),
      target.y + distance * Math.sin(pitch),
      target.z + distance * Math.cos(yaw) * Math.cos(pitch)
    );
    const perPixel =
        (2 * Math.tan((camera.fov * Math.PI) / 360)) / Math.max(1, viewport.clientHeight),
      cap = unit();
    const size = (at, pixels) =>
      Math.min((cap * pixels) / 36, Math.max(1e-4, eye.distanceTo(at) * perPixel * pixels));
    for (const g of glyphs.values()) g.scale.setScalar(size(g.position, 36));
    if (head.visible) head.scale.setScalar(size(head.position, 30));
    for (const g of others.values()) g.scale.setScalar(size(g.position, 28));
    if (gimbal.visible) gimbal.scale.setScalar(size(gimbal.position, 64));
    if (aimDot.visible) {
      aimDot.scale.setScalar(size(aimDot.position, 6));
      const s = size(aimDot.position, 10);
      aimLine.material.dashSize = s;
      aimLine.material.gapSize = s * 0.6;
    }
    for (const d of refDots) d.scale.setScalar(size(d.position, 5));
  }

  // ---------------------------------------------------------------- panel and timeline
  function renderPanel() {
    const list = $('shot-keys'),
      ks = sorted();
    list.replaceChildren();
    if (!ks.length) {
      const empty = document.createElement('p');
      empty.className = 'shot-empty';
      empty.textContent = '还没有关键帧。转到想要的视角按 K，或者用上面的快速起稿。';
      list.append(empty);
    }
    ks.forEach((k, i) => {
      const row = document.createElement('button');
      row.type = 'button';
      row.className = 'shot-key';
      row.setAttribute('role', 'option');
      row.setAttribute('aria-selected', String(k.id === selected));
      row.innerHTML = '<b></b><span></span><small></small><small></small>';
      row.children[0].textContent = i + 1;
      row.children[1].textContent = k.name || '关键帧 ' + (i + 1);
      row.children[2].textContent = k.focal + ' mm';
      row.children[3].textContent = k.t.toFixed(1) + ' s';
      row.onclick = () => select(k.id, true);
      list.append(row);
    });
    const k = sel();
    $('shot-props').hidden = !k;
    if (k) {
      $('shot-time').value = k.t;
      $('shot-time-v').textContent = k.t.toFixed(1) + ' s';
      $('shot-focal').value = k.focal;
      $('shot-focal-v').textContent = k.focal + ' mm';
      $('shot-roll').value = k.roll || 0;
      $('shot-roll-v').textContent = Math.round(k.roll || 0) + '°';
      const last = ks[ks.length - 1] === k;
      for (const id of ['shot-ease-smooth', 'shot-ease-linear']) $(id).disabled = last;
      $('shot-ease-smooth').setAttribute('aria-pressed', String(k.ease !== 'linear'));
      $('shot-ease-linear').setAttribute('aria-pressed', String(k.ease === 'linear'));
    }
    const manual = manualAspects.get(state.project?.id);
    $('shot-ar-auto').setAttribute('aria-pressed', String(!manual));
    $('shot-ar-auto').textContent = outputAspect(true) < 1 ? '自动 · 9:16' : '自动 · 16:9';
    $('shot-ar-169').setAttribute('aria-pressed', String(manual === 16 / 9));
    $('shot-ar-916').setAttribute('aria-pressed', String(manual === 9 / 16));
    $('shot-ref').setAttribute('aria-checked', String(showRef));
    for (const id of ['shot-mp4', 'film-board', 'film-pack']) if ($(id)) $(id).disabled = !film();
    renderCams();
    status();
  }
  function cameraRow(c, n) {
    const row = document.createElement('button');
    row.type = 'button';
    row.className = 'shot-key';
    row.setAttribute('role', 'option');
    row.setAttribute('aria-selected', String(c.id === active));
    row.innerHTML = '<b></b><span data-no-i18n></span><small></small><small></small>';
    row.children[0].textContent = n + 1;
    row.children[0].style.background = S.COLORS[n % S.COLORS.length];
    row.children[0].style.color = '#16161a';
    row.children[1].textContent = c.name;
    row.children[2].textContent = c.follow
      ? { follow: '跟着', aim: '盯着', pov: '主观' }[c.follow.mode]
      : '';
    row.children[3].textContent = c.follow?.mode === 'follow' ? '' : c.keys.length + ' 个关键帧';
    row.onclick = () => setActive(c.id);
    return row;
  }
  function renderCams() {
    const s = stage(),
      c = activeCam(),
      f = c?.follow;
    $('shot-cam-section').hidden = $('shot-cut-section').hidden = !s;
    for (const e of panel.querySelectorAll('.shot-free')) e.hidden = f?.mode === 'follow';
    if (f?.mode === 'follow') $('shot-props').hidden = true;
    filmButton.hidden = !s?.doc.cuts.length;
    if (!s) return;
    $('shot-cams').replaceChildren(...s.doc.cameras.map(cameraRow));
    $('shot-cam-copy').disabled = $('shot-cam-delete').disabled = !c;
    $('shot-cam-props').hidden = !c;
    $('shot-cut').disabled = !c;
    if (c) {
      if (document.activeElement !== $('shot-cam-name')) $('shot-cam-name').value = c.name;
      for (const b of panel.querySelectorAll('[data-follow]')) {
        b.setAttribute('aria-pressed', String(b.dataset.follow === (f?.mode || '')));
        b.disabled = !!b.dataset.follow && !s.doc.actors.length;
      }
      for (const e of panel.querySelectorAll('.shot-f-any')) e.hidden = !f;
      for (const e of panel.querySelectorAll('.shot-f-follow')) e.hidden = f?.mode !== 'follow';
      for (const e of panel.querySelectorAll('.shot-f-over'))
        e.hidden = f?.mode !== 'follow' || f.size !== 'over';
      if (f) {
        const option = (a) => {
          const o = new Option(a.name, a.id);
          o.dataset.noI18n = '';
          return o;
        };
        $('shot-f-actor').replaceChildren(...s.doc.actors.map(option));
        $('shot-f-actor').value = f.actor || '';
        $('shot-f-over').replaceChildren(
          ...s.doc.actors.filter((a) => a.id !== f.actor).map(option)
        );
        $('shot-f-over').value = f.over || '';
        for (const b of panel.querySelectorAll('[data-size]')) {
          b.setAttribute('aria-pressed', String(b.dataset.size === f.size));
          b.disabled =
            b.dataset.size === 'over' && (s.doc.actors.length < 2 || f.mode !== 'follow');
        }
        for (const [id, v, text] of [
          ['angle', f.angle, f.angle + '°'],
          ['lift', f.lift, f.lift.toFixed(2) + ' m'],
          ['zoom', f.zoom, f.zoom.toFixed(2) + '×'],
          ['focal', f.focal, f.focal + ' mm']
        ]) {
          if (document.activeElement !== $('shot-f-' + id)) $('shot-f-' + id).value = v;
          $('shot-f-' + id + '-v').textContent = text;
        }
      }
    }
    const end = S.filmEnd(s.doc),
      list = $('shot-cuts');
    list.replaceChildren();
    s.doc.cuts.forEach((cut, i) => {
      const row = document.createElement('div');
      row.className = 'shot-cut-row';
      const no = document.createElement('b'),
        pick = document.createElement('select'),
        when = document.createElement('button'),
        x = document.createElement('button'),
        n = s.doc.cameras.findIndex((k) => k.id === cut.camera);
      no.textContent = i + 1;
      no.style.background = S.COLORS[n % S.COLORS.length];
      pick.setAttribute('aria-label', '镜头 ' + (i + 1) + ' 的机位');
      for (const k of s.doc.cameras) {
        const o = new Option(k.name, k.id);
        o.dataset.noI18n = '';
        pick.append(o);
      }
      pick.value = cut.camera;
      pick.onchange = () =>
        s.edit(() => {
          s.doc.cuts[i].camera = pick.value;
        });
      when.type = x.type = 'button';
      when.className = 'shot-cut-time';
      when.textContent =
        cut.t.toFixed(1) + ' – ' + Math.max(cut.t, s.doc.cuts[i + 1]?.t ?? end).toFixed(1) + ' s';
      when.title = '跳到这个镜头';
      when.onclick = () => {
        pause();
        setTime(cut.t);
      };
      x.className = 'shot-x';
      x.textContent = '×';
      x.setAttribute('aria-label', '删除镜头');
      x.onclick = () => {
        s.edit(() => S.removeCut(s.doc, i));
        say('已删除镜头', () => s.undo());
      };
      row.append(no, pick, when, x);
      list.append(row);
    });
    if (!s.doc.cuts.length) {
      const p = document.createElement('p');
      p.className = 'shot-empty';
      p.textContent = '还没有镜头。选一个机位，把时间拖到要切的地方，再点下面的按钮。';
      list.append(p);
    }
    if (document.activeElement !== $('shot-length')) $('shot-length').value = end.toFixed(1);
    $('shot-length-note').textContent = s.doc.length === null ? '到最后一个动作为止' : '手动设定';
    $('shot-length-auto').disabled = s.doc.length === null;
  }
  $('shot-cam-add').onclick = () => {
    const s = stage();
    if (!s) return;
    setFilm(false);
    s.edit(() => {
      const c = newCam(s.doc);
      c.keys = [
        {
          id: uid(),
          name: '',
          t: 0,
          position: camera.position.toArray(),
          target: target.toArray(),
          focal: Math.max(14, Math.min(135, Math.round(C.focalFor(camera.fov, aspect)))),
          ease: 'smooth',
          roll: 0
        }
      ];
    });
    setActive(active);
    say('已放好机位', () => s.undo());
  };
  $('shot-cam-copy').onclick = () => {
    const s = stage(),
      c = activeCam();
    if (!c) return;
    s.edit(() => {
      const name = c.name,
        n = newCam(s.doc);
      n.keys = c.keys.map((k) => ({ ...JSON.parse(JSON.stringify(k)), id: uid() }));
      n.follow = c.follow ? { ...c.follow } : null;
      n.name = (name + ' 2').slice(0, 40);
    });
    setActive(active);
  };
  $('shot-cam-delete').onclick = () => {
    const s = stage(),
      c = activeCam();
    if (!c) return;
    s.edit(() => {
      S.removeCamera(s.doc, c.id);
    });
    say('已删除机位', () => s.undo());
  };
  $('shot-cam-name').onchange = () =>
    stage().edit(() => {
      const c = activeCam();
      c.name = $('shot-cam-name').value.trim().slice(0, 40) || c.name;
    });
  panel.querySelector('[aria-label="跟拍"]').onclick = (e) => {
    const b = e.target.closest('[data-follow]'),
      s = stage(),
      c = activeCam();
    if (!b || !c) return;
    s.edit(() => {
      const mode = b.dataset.follow;
      if (!mode) {
        // When follow mode ends without any keys, retain its view so the camera still has a pose.
        if (c.follow?.mode === 'follow' && !c.keys.length) {
          const p = camPose(c, t);
          if (p)
            c.keys = [
              {
                id: uid(),
                name: '',
                t: 0,
                position: p.position,
                target: p.target,
                focal: p.focal,
                ease: 'smooth',
                roll: 0
              }
            ];
        }
        c.follow = null;
        return;
      }
      const who = c.follow?.actor || s.doc.actors[0].id,
        sub = s.subject(who, t);
      if (!c.follow)
        c.follow = S.newFollow(
          mode,
          who,
          wrap(Math.round(((sub.yaw * 180) / Math.PI + 25) / 5) * 5)
        );
      c.follow.mode = mode;
      if (mode === 'aim' && c.follow.size === 'over') c.follow.size = 'mid';
      if (mode === 'aim' && !c.keys.length) throw Error('「盯着」需要先有一个关键帧');
    });
  };
  const wrap = (d) => ((((d + 180) % 360) + 360) % 360) - 180;
  const follow = (change) =>
    stage()?.edit(() => {
      const f = activeCam()?.follow;
      if (!f) return false;
      change(f, stage().doc);
    });
  $('shot-f-actor').onchange = () =>
    follow((f) => {
      f.actor = $('shot-f-actor').value;
      if (f.over === f.actor) f.over = stage().doc.actors.find((a) => a.id !== f.actor)?.id || null;
    });
  $('shot-f-over').onchange = () =>
    follow((f) => {
      f.over = $('shot-f-over').value || null;
    });
  panel.querySelector('[aria-label="景别"]').onclick = (e) => {
    const b = e.target.closest('[data-size]');
    if (b)
      follow((f, d) => {
        f.size = b.dataset.size;
        if (f.size === 'over' && !f.over)
          f.over = d.actors.find((a) => a.id !== f.actor)?.id || null;
      });
  };
  panel.querySelector('[data-side]').parentNode.onclick = (e) => {
    const b = e.target.closest('[data-side]');
    if (b)
      follow((f) => {
        const y = stage().subject(f.actor, t);
        f.angle = wrap(Math.round(((y.yaw * 180) / Math.PI + +b.dataset.side) / 5) * 5);
      });
  };
  let followPreview = null;
  for (const id of ['angle', 'lift', 'zoom', 'focal']) {
    const el = $('shot-f-' + id);
    el.oninput = () => {
      const f = activeCam()?.follow;
      if (!f) return;
      followPreview = { id: active, follow: { ...(followPreview?.follow || f), [id]: +el.value } };
      $('shot-f-' + id + '-v').textContent =
        id === 'angle'
          ? el.value + '°'
          : id === 'lift'
            ? (+el.value).toFixed(2) + ' m'
            : id === 'zoom'
              ? (+el.value).toFixed(2) + '×'
              : el.value + ' mm';
      redraw();
    };
    el.onchange = () => {
      followPreview = null;
      follow((f) => {
        f[id] = +el.value;
      });
    };
  }
  $('shot-cut').onclick = () => {
    const s = stage(),
      c = activeCam();
    if (!c) return;
    s.edit(() => {
      S.cutAt(s.doc, t, c.id);
    });
    say('从 ' + t.toFixed(1) + ' s 切到这个机位', () => s.undo());
  };
  $('shot-length').onchange = () => {
    const v = +$('shot-length').value,
      s = stage();
    if (s && v >= 0.5 && v <= 60)
      s.edit(() => {
        s.doc.length = Math.round(v * 10) / 10;
      });
    else renderCams();
  };
  $('shot-length-auto').onclick = () =>
    stage().edit(() => {
      stage().doc.length = null;
    });
  function setFilm(value) {
    filmView = value && !!stage()?.doc.cuts.length;
    filmButton.setAttribute('aria-pressed', String(filmView));
    redraw();
  }
  filmButton.onclick = () => setFilm(!filmView);
  rateButton.onclick = () => {
    rate = rate === 1 ? 2 : rate === 2 ? 0.5 : 1;
    rateButton.textContent = rate + '×';
  };
  $('shot-roll').oninput = (e) => {
    const k = sel();
    if (!k) return;
    k.roll = +e.target.value;
    $('shot-roll-v').textContent = k.roll + '°';
    setTime(k.t);
  };
  $('shot-roll').onchange = () => {
    commit();
    renderPanel();
  };
  function renderTrack() {
    const len = trackLength(),
      ticks = track.querySelector('.shot-ticks'),
      dias = track.querySelector('.shot-dias');
    if (ticks.dataset.len !== String(len)) {
      ticks.dataset.len = len;
      ticks.replaceChildren();
      const every = len > 30 ? Math.max(5, Math.ceil(len / 100)) : len > 15 ? 2 : 1;
      for (let s = 0; s <= len; s += every) {
        const i = document.createElement('i');
        i.style.left = (s / len) * 100 + '%';
        ticks.append(i);
      }
    }
    dias.replaceChildren();
    for (const k of sorted()) {
      const d = document.createElement('button');
      d.type = 'button';
      d.className = 'shot-dia';
      d.dataset.id = k.id;
      d.style.left = (k.t / len) * 100 + '%';
      d.setAttribute('aria-selected', String(k.id === selected));
      d.setAttribute('aria-label', '关键帧 ' + k.t.toFixed(1) + ' 秒');
      d.title = (k.name || '关键帧') + ' · ' + k.t.toFixed(1) + ' s';
      dias.append(d);
    }
    const ks = sorted(),
      span_ = track.querySelector('.shot-span');
    span_.style.left = ks.length ? (ks[0].t / len) * 100 + '%' : '0';
    span_.style.width = ks.length ? ((endTime() - ks[0].t) / len) * 100 + '%' : '0';
    updateHead();
  }
  function updateHead() {
    const len = trackLength();
    track.querySelector('.shot-head').style.left = (Math.min(t, len) / len) * 100 + '%';
    const precision = sourceView() ? 2 : 1;
    bar.querySelector('.shot-time').textContent =
      fmt(t, precision) + ' / ' + fmt(playEnd(), precision);
    track.setAttribute('aria-valuemax', String(len));
    track.setAttribute('aria-valuenow', t.toFixed(precision));
  }
  function refresh() {
    refreshHelpers();
    renderPanel();
    renderTrack();
    redraw();
  }
  function select(id, jump) {
    selected = id;
    window.poohStage?.deselect();
    const k = sel();
    if (jump && k) setTime(k.t, false);
    refresh();
  }

  // Shot time drives the scene animation too, so a move is designed against the motion it frames.
  function setTime(value, redrawNow = true) {
    const source = sourceView();
    const limit = Math.max(cameraLimit(), source?.load.duration ?? 0);
    t = Math.max(0, Math.min(limit, value));
    const e = engine(),
      info = e?.info?.();
    if (info && (info.clips > 0 || state.project?.location_verification) && info.duration > 0) {
      if (!playing) e.pause();
      e.seek(t, !source);
    }
    updateHead();
    if (redrawNow) redraw();
  }
  function previewSource(start, end) {
    const load = currentModelLoad();
    if (load?.status !== 'ready' || load.duration === null)
      throw Error('源动画时长暂时未知，请等模型加载完成。');
    if (
      !Number.isFinite(start) ||
      !Number.isFinite(end) ||
      start < 0 ||
      end < start ||
      !(load.duration > 0) ||
      end > load.duration
    )
      throw Error('请求的时间超出了已加载的源动画。');
    pause();
    window.poohStage?.leavePlan();
    window.poohCompare?.set?.(false);
    window.poohSourceCameras?.exit?.();
    if (model && state.layer !== 'model') setLayer('model');
    sourcePreview = { start, end, load };
    setTime(start);
    renderTrack();
    window.poohCuts?.showTime(start, end);
  }
  function endSourcePreview() {
    if (!sourcePreview) return;
    sourcePreview = null;
    pause();
    setTime(Math.min(t, cutEnd()));
    renderTrack();
  }
  function redraw() {
    if (typeof requestDraw === 'function') requestDraw();
    else draw();
  }

  $('shot-time').oninput = (e) => {
    const k = sel();
    if (!k) return;
    k.t = +e.target.value;
    setTime(k.t, false);
    refreshHelpers();
    renderTrack();
    $('shot-time-v').textContent = k.t.toFixed(1) + ' s';
    redraw();
  };
  $('shot-time').onchange = () => {
    commit();
    renderPanel();
  };
  $('shot-focal').oninput = (e) => {
    const k = sel();
    if (!k) return;
    k.focal = +e.target.value;
    $('shot-focal-v').textContent = k.focal + ' mm';
    setTime(k.t);
  };
  $('shot-focal').onchange = () => {
    commit();
    renderPanel();
  };
  $('shot-ease-smooth').onclick = () => {
    const k = sel();
    if (k) {
      k.ease = 'smooth';
      commit();
      refresh();
    }
  };
  $('shot-ease-linear').onclick = () => {
    const k = sel();
    if (k) {
      k.ease = 'linear';
      commit();
      refresh();
    }
  };
  $('shot-replace').onclick = () => {
    const k = sel();
    if (!k) return;
    snapshot();
    k.pos.copy(camera.position);
    k.target.copy(target);
    commit();
    refresh();
    say('已用当前视角替换这一帧', true);
  };
  $('shot-look-key').onclick = () => {
    const k = sel();
    if (!k) return;
    setTime(k.t);
    setLook(true);
  };
  $('shot-delete').onclick = removeSelected;
  function removeSelected() {
    const k = sel();
    if (!k) return;
    snapshot();
    keys = keys.filter((o) => o !== k);
    selected = sorted()[0]?.id ?? null;
    commit();
    refresh();
    say('已删除关键帧', true);
  }
  $('shot-add').onclick = addKeyHere;
  function addKeyHere() {
    if (keys.length >= 200) return say('最多 200 个关键帧');
    const free = (v) => !keys.some((o) => Math.abs(o.t - v) < 0.05);
    let at = keys.length ? Math.min(60, Math.round((endTime() + 2) * 10) / 10) : 0;
    if (keys.length && t < endTime() && free(t)) at = Math.round(t * 10) / 10; // a playhead parked inside the move inserts there
    snapshot();
    const k = {
      id: uid(),
      name: '',
      t: at,
      pos: camera.position.clone(),
      target: target.clone(),
      focal: Math.round(C.focalFor(camera.fov, aspect > 1 ? 16 / 9 : 9 / 16)),
      ease: 'smooth',
      roll: 0
    };
    k.focal = Math.max(14, Math.min(135, k.focal));
    keys.push(k);
    selected = k.id;
    commit();
    setTime(at, false);
    refresh();
    say(`已在 ${at.toFixed(1)} s 加一个关键帧`, true);
  }
  function outputAspect(ignoreOverride = false) {
    const manual = manualAspects.get(state.project?.id);
    if (manual && !ignoreOverride) return manual;
    const video = document.querySelector('#source-video-comparison video');
    if (video && !video.hidden && video.videoWidth && video.videoHeight)
      return video.videoWidth < video.videoHeight ? 9 / 16 : 16 / 9;
    const c = engine()?.cameraEvidence()?.[0]?.calibration;
    if (c?.width && c.height) return c.width < c.height ? 9 / 16 : 16 / 9;
    return stage()?.doc.portrait ? 9 / 16 : 16 / 9;
  }
  function refreshAutoAspect() {
    if (!on || manualAspects.has(state.project?.id)) return;
    aspect = outputAspect();
    renderPanel();
    redraw();
  }
  document
    .querySelector('#source-video-comparison video')
    ?.addEventListener('resize', refreshAutoAspect);
  $('shot-ar-auto').onclick = () => {
    manualAspects.delete(state.project?.id);
    refreshAutoAspect();
  };
  function setAspect(next) {
    manualAspects.set(state.project?.id, next);
    aspect = next;
    const s = stage();
    if (s)
      s.edit(() => {
        s.doc.portrait = next < 1;
      });
    if (keys.length) commit();
    renderPanel();
    redraw();
  }
  $('shot-ar-169').onclick = () => setAspect(16 / 9);
  $('shot-ar-916').onclick = () => setAspect(9 / 16);
  $('shot-ref').onclick = () => {
    showRef = !showRef;
    refresh();
  };
  $('shot-close').onclick = () => exit();
  $('shot-save').onclick = async () => {
    try {
      await window.poohStage?.save();
      if (tools.dirty) {
        commit();
        await tools.save();
      }
      say('已保存到当前项目');
    } catch (e) {
      say(e.message, e.action);
    }
    status();
  };
  // Lighting and AI Image open their scene-tool pages. AI Image first frames the selected key.
  function bindOutput() {
    $('shot-light').onclick = () => tools.page('light');
    $('shot-image').onclick = () => {
      const k = sel(),
        at = k?.t ?? t,
        p = camPose(activeCam(), at);
      if (!p) return say('先选一个机位或关键帧');
      setTime(at);
      setLook(false);
      target.fromArray(p.target);
      const d = V(...p.position).sub(target);
      distance = Math.max(1e-3, d.length());
      yaw = Math.atan2(d.x, d.z);
      pitch = Math.asin(Math.max(-1, Math.min(1, d.y / distance)));
      camera.fov = p.fov;
      camera.updateProjectionMatrix();
      redraw();
      tools.page('images');
      window.poohViewImages?.fromShot(p, aspect, at);
    };
  }
  bindOutput();

  // presets: start from the current view and the orbit centre, write keyframes you can still drag
  function preset(kind) {
    snapshot();
    const c = target.clone(),
      from = camera.position.clone(),
      flat = from.clone().sub(c);
    flat.y = 0;
    const r = Math.max(span * 0.12, flat.length()),
      dir = flat.lengthSq() > 1e-9 ? flat.normalize() : V(0, 0, 1),
      side = V(-dir.z, 0, dir.x);
    const h = Math.max(groundY + span * 0.03, Math.min(from.y, groundY + span * 0.35)),
      at = (p, y) => V(p.x, y, p.z),
      make = (time, p, aimAt, focal = 35) => ({
        id: uid(),
        name: '',
        t: time,
        pos: p,
        target: aimAt.clone(),
        focal,
        ease: 'smooth',
        roll: 0
      });
    let made = [];
    if (kind === 'orbit') {
      const a0 = Math.atan2(dir.z, dir.x);
      for (let i = 0; i < 5; i++) {
        const a = a0 + (i * Math.PI) / 4;
        made.push(make(i * 2.25, V(c.x + Math.cos(a) * r, h, c.z + Math.sin(a) * r), c));
      }
    }
    if (kind === 'push')
      made = [
        make(0, at(c.clone().addScaledVector(dir, r), h), c, 28),
        make(6, at(c.clone().addScaledVector(dir, r * 0.45), h), c, 40)
      ];
    if (kind === 'pull')
      made = [
        make(0, at(c.clone().addScaledVector(dir, r * 0.45), h), c, 40),
        make(6, at(c.clone().addScaledVector(dir, r * 1.3), h + span * 0.03), c, 28)
      ];
    if (kind === 'truck')
      made = [
        make(
          0,
          at(
            c
              .clone()
              .addScaledVector(dir, r)
              .addScaledVector(side, -r * 0.6),
            h
          ),
          c.clone().addScaledVector(side, -r * 0.45)
        ),
        make(
          6,
          at(
            c
              .clone()
              .addScaledVector(dir, r)
              .addScaledVector(side, r * 0.6),
            h
          ),
          c.clone().addScaledVector(side, r * 0.45)
        )
      ];
    if (kind === 'crane')
      made = [
        make(0, at(c.clone().addScaledVector(dir, r), groundY + span * 0.03), c, 32),
        make(6, at(c.clone().addScaledVector(dir, r * 0.9), groundY + span * 0.3), c, 32)
      ];
    keys = made;
    selected = made[0].id;
    commit();
    setTime(0, false);
    frameKeys();
    refresh();
    say(
      '已换成「' +
        { orbit: '环绕', push: '推近', pull: '拉远', truck: '横移', crane: '升起' }[kind] +
        '」，关键帧都可以再拖',
      true
    );
  }
  // Pull the free view back (same direction) until every key and its aim point is in sight.
  function frameKeys() {
    if (!keys.length) return;
    const box = new THREE.Box3();
    for (const k of keys) {
      box.expandByPoint(k.pos);
      box.expandByPoint(k.target);
    }
    const sphere = box.getBoundingSphere(new THREE.Sphere()),
      half = (camera.fov * Math.PI) / 360,
      fit =
        (Math.max(sphere.radius, span * 0.05) /
          Math.sin(Math.min(half, half * Math.max(0.6, camera.aspect)))) *
        1.15;
    target.copy(sphere.center);
    distance = Math.max(distance, fit);
  }
  $('shot-presets').addEventListener('click', (e) => {
    const b = e.target.closest('[data-preset]');
    if (b) preset(b.dataset.preset);
  });
  $('shot-draw').onclick = () => (drawing ? endDraw() : startDraw());
  function startDraw() {
    window.poohStage?.leavePlan();
    drawing = {
      points: [],
      line: new THREE.Line(
        new THREE.BufferGeometry(),
        new THREE.LineBasicMaterial({ color: 0xffe0a6 })
      )
    };
    drawing.line.userData.referenceHelper = true;
    helpers.add(drawing.line);
    $('shot-draw').classList.add('active');
    $('shot-draw').textContent = '在地面上拖出一条线…';
    say('在地面上拖出镜头要走的路线');
  }
  function endDraw() {
    if (drawing) {
      helpers.remove(drawing.line);
      drawing.line.geometry.dispose();
      drawing = null;
    }
    $('shot-draw').classList.remove('active');
    $('shot-draw').textContent = '手绘轨迹';
    redraw();
  }
  function finishDraw() {
    const pts = drawing.points;
    if (pts.length < 3) {
      endDraw();
      return say('线太短，再拖长一点');
    }
    snapshot();
    const curve = new THREE.CatmullRomCurve3(pts),
      n = 5,
      len = Math.max(6, endTime()),
      c = target.clone();
    const eye = Math.max(span * 0.03, Math.min((camera.position.y - groundY) * 0.5, span * 0.2));
    keys = Array.from({ length: n }, (_, i) => ({
      id: uid(),
      name: '',
      t: Math.round(((i * len) / (n - 1)) * 10) / 10,
      pos: curve.getPointAt(i / (n - 1)).setY(groundY + eye),
      target: c.clone(),
      focal: 35,
      ease: 'smooth',
      roll: 0
    }));
    selected = keys[0].id;
    endDraw();
    commit();
    setTime(0, false);
    frameKeys();
    refresh();
    say('已沿手绘线放了 5 个关键帧，都朝向当前观察中心', true);
  }

  // timeline
  const timeAt = (x) => {
    const r = track.getBoundingClientRect();
    return Math.max(
      0,
      Math.min(trackLength(), ((x - r.left) / Math.max(1, r.width)) * trackLength())
    );
  };
  let trackDrag = null;
  track.addEventListener('pointerdown', (e) => {
    const d = e.target.closest('.shot-dia');
    track.setPointerCapture(e.pointerId);
    e.preventDefault();
    if (d) {
      select(d.dataset.id, true);
      snapshot();
      trackDrag = { id: d.dataset.id, moved: false };
    } else {
      pause();
      trackDrag = { scrub: true };
      setTime(timeAt(e.clientX));
    }
  });
  track.addEventListener('pointermove', (e) => {
    if (!trackDrag) return;
    const time = Math.round(timeAt(e.clientX) * 10) / 10;
    if (trackDrag.scrub) return setTime(time);
    const k = keys.find((k) => k.id === trackDrag.id);
    if (k && k.t !== time) {
      k.t = time;
      trackDrag.moved = true;
      setTime(time, false);
      refreshHelpers();
      renderTrack();
      redraw();
    }
  });
  track.addEventListener('pointerup', () => {
    if (trackDrag?.moved) {
      commit();
      renderPanel();
    }
    trackDrag = null;
  });
  track.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowRight') {
      setTime(t + (e.shiftKey ? 1 : 0.1));
      e.preventDefault();
    }
    if (e.key === 'ArrowLeft') {
      setTime(t - (e.shiftKey ? 1 : 0.1));
      e.preventDefault();
    }
  });
  function pause() {
    playing = false;
    window.poohSound?.stop();
    play.innerHTML = ICON.play;
    play.setAttribute('aria-label', '播放');
  }
  function start() {
    if (playEnd() <= 0) return say('放两个关键帧，或者给演员两个走位点，才能播放');
    const first = sourceView()?.start ?? (stage() ? 0 : (sorted()[0]?.t ?? 0));
    if (t < first || t >= playEnd() - 0.01) setTime(first, false);
    for (const c of cameras())
      if (c.follow)
        try {
          camPose({ ...c, id: 'copy' }, t);
        } catch {}
    /* people of the set are measured once, before the picture and the sound run */ playing = true;
    lastNow = performance.now();
    play.innerHTML = ICON.pause;
    play.setAttribute('aria-label', '暂停');
  }
  play.onclick = () => (playing ? pause() : start());
  function setLook(value) {
    if (value) window.poohStage?.leavePlan();
    lookThrough = value;
    lookButton.setAttribute('aria-pressed', String(value));
    lookButton.textContent = value ? '回到场景' : '从镜头看';
    body.classList.toggle('shot-looking', value);
    redraw();
  }
  lookButton.onclick = () => setLook(!lookThrough);

  // short status line with an optional undo
  let noteTimer = 0;
  function say(text, canUndo = false) {
    note.querySelector('span').textContent = text;
    const act = note.querySelector('button');
    const run = typeof canUndo === 'function' ? canUndo : canUndo?.run;
    act.hidden = !(run || (canUndo && undoKeys));
    act.textContent = canUndo?.label || '撤销';
    act.onclick = () => {
      note.hidden = true;
      Promise.resolve((run || restore)()).catch((e) => say(e.message, e.action));
    };
    note.hidden = false;
    clearTimeout(noteTimer);
    noteTimer = setTimeout(() => {
      note.hidden = true;
    }, 4500);
  }
  function offerReference(c) {
    note.querySelector('span').textContent = '原片机位 · ' + fmt(c.time);
    const act = note.querySelector('button');
    act.hidden = false;
    act.textContent = '复制成关键帧';
    note.hidden = false;
    clearTimeout(noteTimer);
    act.onclick = () => {
      snapshot();
      const at = Math.round(Math.max(0, Math.min(60, c.time)) * 10) / 10,
        pos = V(...c.position),
        forward = V(0, 0, -1).applyQuaternion(new THREE.Quaternion(...c.quaternion));
      keys = keys.filter((k) => Math.abs(k.t - at) > 0.05);
      const k = {
        id: uid(),
        name: '原片 ' + fmt(at),
        t: at,
        pos,
        target: pos
          .clone()
          .addScaledVector(forward, Math.max(span * 0.15, pos.distanceTo(target) * 0.9)),
        focal: Math.round(Math.max(14, Math.min(135, C.focalFor(c.fov, 16 / 9)))),
        ease: 'smooth',
        roll: 0
      };
      keys.push(k);
      selected = k.id;
      commit();
      setTime(at, false);
      refresh();
      say('已复制成关键帧，可以再拖', true);
    };
    noteTimer = setTimeout(() => {
      note.hidden = true;
    }, 6000);
  }

  // ---------------------------------------------------------------- dragging in the scene
  const ray = new THREE.Raycaster(),
    ndc = new THREE.Vector2(),
    canvas = renderer.domElement;
  let drag = null;
  function aimRay(e) {
    const r = canvas.getBoundingClientRect();
    ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    camera.updateMatrixWorld(true);
    ray.setFromCamera(ndc, camera);
  }
  const hitPlane = (plane) => {
    const p = V();
    return ray.ray.intersectPlane(plane, p) ? p : null;
  };
  // Angle of the pointer around a ring's axis.
  function spinAngle(d) {
    const p = hitPlane(d.plane);
    if (!p) return null;
    p.sub(d.key.pos);
    const u = Math.abs(d.axis.y) > 0.9 ? V(1, 0, 0) : V(0, 1, 0);
    u.addScaledVector(d.axis, -u.dot(d.axis)).normalize();
    const w = V().crossVectors(d.axis, u);
    return Math.atan2(p.dot(w), p.dot(u));
  }
  const groundPlane = () => new THREE.Plane(V(0, 1, 0), -groundY);
  function picks() {
    const list = [...glyphs.values()].filter((g) => g.visible).map((g) => g.userData.pick);
    for (const g of others.values()) if (g.visible) list.push(g.userData.pick);
    if (gimbal.visible) list.push(...gimbal.children.filter((r) => r.visible));
    if (aimDot.visible) list.push(aimDot);
    if (showRef) list.push(...refDots);
    return list;
  }
  canvas.addEventListener(
    'pointerdown',
    (e) => {
      if (!on || (e.button !== 0 && !lookThrough) || window.poohStage?.plan()) return;
      if (lookThrough) {
        e.stopImmediatePropagation();
        e.preventDefault();
        return;
      }
      aimRay(e);
      if (drawing) {
        const p = hitPlane(groundPlane());
        drawing.points = p ? [p] : [];
        drag = { draw: true };
      } else {
        const hits = ray.intersectObjects(picks(), false),
          hit = hits.find((h) => h.object.userData.spin) || hits[0];
        if (!hit) return;
        if (hit.object.userData.camId) {
          e.stopImmediatePropagation();
          e.preventDefault();
          setActive(hit.object.userData.camId);
          return;
        }
        if (hit.object.userData.ref) {
          e.stopImmediatePropagation();
          e.preventDefault();
          offerReference(hit.object.userData.ref);
          return;
        }
        snapshot();
        if (hit.object.userData.spin) {
          const k = sel(),
            q = new THREE.Quaternion(...C.aim(THREE, k.pos.toArray(), k.target.toArray())),
            kind = hit.object.userData.spin,
            axis =
              kind === 'yaw'
                ? V(0, 1, 0)
                : V(kind === 'pitch' ? 1 : 0, 0, kind === 'roll' ? 1 : 0).applyQuaternion(q);
          drag = {
            spin: kind,
            key: k,
            axis,
            plane: new THREE.Plane().setFromNormalAndCoplanarPoint(axis, k.pos),
            from: k.target.clone(),
            roll: k.roll || 0,
            x: e.clientX,
            flat: Math.abs(ray.ray.direction.dot(axis)) < 0.2
          };
          drag.angle = drag.flat ? 0 : spinAngle(drag);
        } else if (hit.object === aimDot) {
          const k = sel();
          drag = {
            aim: k,
            plane: new THREE.Plane().setFromNormalAndCoplanarPoint(
              camera.getWorldDirection(V()).negate(),
              k.target
            )
          };
        } else {
          const k = keys.find((k) => k.id === hit.object.userData.keyId);
          if (k.id !== selected) select(k.id, true);
          const vertical = e.shiftKey,
            plane = vertical
              ? new THREE.Plane().setFromNormalAndCoplanarPoint(
                  V(camera.position.x - k.pos.x, 0, camera.position.z - k.pos.z).normalize(),
                  k.pos
                )
              : new THREE.Plane(V(0, 1, 0), -k.pos.y);
          const at = hitPlane(plane);
          drag = { key: k, plane, vertical, offset: at ? k.pos.clone().sub(at) : V() };
        }
      }
      e.stopImmediatePropagation();
      e.preventDefault();
      canvas.setPointerCapture(e.pointerId);
    },
    { capture: true }
  );
  canvas.addEventListener(
    'pointermove',
    (e) => {
      if (!on) return;
      if (window.poohStage?.plan()) return;
      if (!drag) {
        if (!lookThrough) {
          aimRay(e);
          canvas.style.cursor = drawing
            ? 'crosshair'
            : ray.intersectObjects(picks(), false).length
              ? 'pointer'
              : '';
        }
        return;
      }
      e.stopImmediatePropagation();
      aimRay(e);
      if (drag.draw) {
        const p = hitPlane(groundPlane());
        if (
          p &&
          (!drawing.points.length ||
            p.distanceTo(drawing.points[drawing.points.length - 1]) > unit() * 0.3)
        ) {
          drawing.points.push(p);
          drawing.line.geometry.setFromPoints(
            drawing.points.map((q) => q.clone().setY(groundY + unit() * 0.05))
          );
          redraw();
        }
        return;
      }
      if (drag.spin) {
        const a = drag.flat ? (e.clientX - drag.x) * 0.01 : spinAngle(drag);
        if (a === null) return;
        const d = drag.flat ? a : Math.atan2(Math.sin(a - drag.angle), Math.cos(a - drag.angle)),
          k = drag.key;
        drag.moved = true;
        if (drag.spin === 'roll') k.roll = wrap(Math.round(drag.roll + (d * 180) / Math.PI));
        else {
          const v = drag.from.clone().sub(k.pos).applyAxisAngle(drag.axis, d),
            n = v.clone().normalize();
          if (Math.abs(n.y) < 0.995) k.target.copy(k.pos).add(v);
        }
        $('shot-roll').value = k.roll;
        $('shot-roll-v').textContent = Math.round(k.roll) + '°';
        refreshHelpers();
        redraw();
        return;
      }
      const p = hitPlane(drag.plane);
      if (!p) return;
      drag.moved = true;
      if (drag.aim) drag.aim.target.copy(p);
      else if (drag.vertical)
        drag.key.pos.y = Math.max(groundY + unit() * 0.2, p.y + drag.offset.y);
      else {
        drag.key.pos.x = p.x + drag.offset.x;
        drag.key.pos.z = p.z + drag.offset.z;
      }
      refreshHelpers();
      redraw();
    },
    { capture: true }
  );
  canvas.addEventListener(
    'pointerup',
    (e) => {
      if (!on || !drag) return;
      e.stopImmediatePropagation();
      if (drag.draw) finishDraw();
      else if (drag.moved) {
        commit();
        renderPanel();
      } else undoKeys = null;
      drag = null;
    },
    { capture: true }
  );
  canvas.addEventListener(
    'wheel',
    (e) => {
      if (on && lookThrough) {
        e.preventDefault();
        e.stopImmediatePropagation();
      }
    },
    { capture: true, passive: false }
  );
  document.addEventListener(
    'keydown',
    (e) => {
      if (!on || e.target.closest?.('input,textarea,select,[contenteditable]')) return;
      if (e.code === 'Space') {
        e.preventDefault();
        e.stopImmediatePropagation();
        playing ? pause() : start();
      } else if (e.key === 'k' || e.key === 'K') {
        e.preventDefault();
        e.stopImmediatePropagation();
        if (window.poohImagePins) poohImagePins.add();
        else addKeyHere();
      } else if ((e.key === 'Delete' || e.key === 'Backspace') && sel()) {
        e.preventDefault();
        e.stopImmediatePropagation();
        removeSelected();
      } else if (e.key === 'Escape') {
        if (drawing) endDraw();
        else if (lookThrough) setLook(false);
      }
    },
    true
  );

  // ---------------------------------------------------------------- drawing: viewfinder and looking through the shot
  const shotCam = new THREE.PerspectiveCamera(40, 16 / 9, 0.01, 10000);
  /* Show keys for one camera at a time. Follow mode can aim at or travel with an actor. */
  function camPose(c, at) {
    const phone = window.poohPhone?.pose(c?.id);
    if (phone) return { ...phone, time: at, focal: C.focalFor(phone.fov, aspect) };
    const f = followPreview?.id === c?.id && c ? followPreview.follow : c?.follow,
      s = stage();
    const sample = !f && window.poohLibrary?.originalSample(c, at);
    if (sample) {
      const { position, quaternion } = sample.pose,
        intr = sample.intr;
      const fov = (2 * Math.atan(intr.height / (2 * intr.fy)) * 180) / Math.PI;
      return {
        position: position.toArray(),
        quaternion: quaternion.toArray(),
        intr,
        fov,
        time: at,
        focal: C.focalFor(fov, intr.width / intr.height),
        target: V(0, 0, -5 * s.doc.scale.units)
          .applyQuaternion(quaternion)
          .add(position)
          .toArray()
      };
    }
    if (f?.mode === 'follow' && s) {
      const sub = s.followed(f, at);
      if (!sub) return null;
      const fov = C.verticalFov(f.focal, aspect),
        p = S.followPose(f, sub, f.over ? s.subject(f.over, at) : null, s.doc.scale.units, fov);
      return {
        position: p.position,
        target: p.target,
        quaternion: C.aim(THREE, p.position, p.target),
        fov,
        focal: f.focal,
        time: at
      };
    }
    if (f?.mode === 'pov' && s) {
      const e = s.pov(f, at);
      if (!e) return null;
      return {
        position: e.position,
        target: e.target,
        quaternion: C.aim(THREE, e.position, e.target),
        fov: C.verticalFov(f.focal, aspect),
        focal: f.focal,
        time: at,
        pov: f
      };
    }
    const p = C.shotSample(THREE, toDraft(!c || c.id === active ? keys : fromStage(c.keys)), at);
    if (!p) return null;
    if (f?.mode === 'aim' && s) {
      const sub = s.followed(f, at);
      if (sub) {
        p.target = [
          sub.position[0],
          sub.position[1] + sub.height * S.SIZES[f.size].at,
          sub.position[2]
        ];
        const q = new THREE.Quaternion(...C.aim(THREE, p.position, p.target));
        if (p.roll)
          q.multiply(new THREE.Quaternion().setFromAxisAngle(V(0, 0, 1), (p.roll * Math.PI) / 180));
        p.quaternion = q.toArray();
      }
    }
    return p;
  }
  const programCam = (at) => {
    const s = stage();
    return s ? cameras().find((c) => c.id === S.program(s.doc, at)) || null : null;
  };
  const viewCam = () => (filmView && !sourceView() ? programCam(t) || activeCam() : activeCam());
  const programPose = (at) => camPose(programCam(at) || activeCam(), at);
  // What a recording plays: the cut film, or the active camera when there are no cuts.
  function film() {
    const duration = cutEnd();
    return duration > 0 && programPose(0) ? { duration, pose: programPose } : null;
  }
  function applyPose(cam, p, aspect) {
    cam.position.fromArray(p.position);
    cam.quaternion.fromArray(p.quaternion);
    cam.fov = p.fov;
    cam.near = camera.near;
    cam.far = camera.far;
    cam.aspect = p.intr ? p.intr.width / p.intr.height : aspect;
    cam.updateProjectionMatrix();
    if (p.intr) {
      cam.projectionMatrix.copy(
        SpatialAnimation.projectionMatrix(THREE, p.intr, cam.near, cam.far)
      );
      cam.projectionMatrixInverse.copy(cam.projectionMatrix).invert();
    }
    cam.updateMatrixWorld(true);
    window.poohPhone?.rendered(p);
  }
  function pose() {
    const p = camPose(viewCam(), t);
    if (p) applyPose(shotCam, p, aspect);
    return p;
  }
  function freeArea() {
    const v = viewport.getBoundingClientRect(),
      a = { left: 16, top: 44, right: v.width - 16, bottom: v.height - 16 };
    const chat = $('pooh-chat');
    if (chat && !chat.hidden && getComputedStyle(chat).display !== 'none') {
      const r = chat.getBoundingClientRect();
      if (r.left > v.left + v.width / 2) a.right = Math.min(a.right, r.left - v.left - 16);
    }
    if (!panel.hidden) {
      const r = panel.getBoundingClientRect();
      if (r.right < v.left + v.width / 2) a.left = Math.max(a.left, r.right - v.left + 16);
    }
    if (!bar.hidden) {
      const lanes = $('stage-lanes'),
        lib = $('shot-library'),
        edit = $('cut-track'),
        r = (
          lib && lib.offsetHeight
            ? lib
            : edit && edit.offsetHeight
              ? edit
              : lanes && lanes.offsetHeight
                ? lanes
                : bar
        ).getBoundingClientRect();
      a.bottom = Math.min(a.bottom, r.top - v.top - 12);
    }
    return a;
  }
  function renderThroughShot() {
    const p = pose();
    finder.hidden = !p || !on;
    if (finder.hidden) return;
    const aspect = shotCam.aspect,
      W = viewport.clientWidth,
      H = viewport.clientHeight,
      a = freeArea();
    let x, y, w, h;
    if (lookThrough) {
      const k = Math.min((a.right - a.left) / aspect, a.bottom - a.top);
      w = k * aspect;
      h = k;
      x = a.left + (a.right - a.left - w) / 2;
      y = a.top + (a.bottom - a.top - h) / 2;
    } else {
      h = Math.round(
        Math.min(
          aspect > 1 ? Math.max(120, H * 0.3) : Math.max(170, H * 0.45),
          (a.bottom - a.top) * 0.45,
          ((a.right - a.left) * 0.27) / aspect
        )
      );
      w = Math.round(h * aspect);
      x = a.right - w;
      y = a.bottom - h;
    }
    const vp = renderer.getViewport(new THREE.Vector4()),
      sc = renderer.getScissor(new THREE.Vector4()),
      test = renderer.getScissorTest(),
      color = renderer.getClearColor(new THREE.Color()),
      alpha = renderer.getClearAlpha(),
      auto = renderer.autoClear;
    try {
      if (lookThrough) {
        renderer.setScissorTest(false);
        renderer.setViewport(0, 0, W, H);
        renderer.setClearColor(0x0d0d10, 1);
        renderer.clear();
      }
      renderer.setScissorTest(true);
      renderer.setScissor(x, H - y - h, w, h);
      renderer.setViewport(x, H - y - h, w, h);
      renderer.setClearColor(0x1b1b20, 1);
      renderer.clear();
      renderer.autoClear = false;
      const shown = helpers.visible;
      helpers.visible = false;
      const show = () => tools.renderShot(renderer, shotCam);
      if (p.pov && stage()) stage().without(p.pov, show);
      else show();
      helpers.visible = shown;
    } finally {
      renderer.autoClear = auto;
      renderer.setClearColor(color, alpha);
      renderer.setScissor(sc);
      renderer.setScissorTest(test);
      renderer.setViewport(vp);
    }
    Object.assign(finder.style, {
      left: x + 'px',
      top: y + 'px',
      width: w + 'px',
      height: h + 'px'
    });
    finder.classList.toggle('shot-finder-full', lookThrough);
    finder.querySelector('span').textContent =
      (lookThrough ? '镜头' : '取景器') +
      (viewCam() ? ' · ' + viewCam().name : '') +
      ' · ' +
      fmt(t) +
      ' · ' +
      Math.round(p.focal || C.focalFor(p.fov, aspect)) +
      ' mm · ' +
      (aspect > 1 ? '16:9' : '9:16');
  }
  const baseDraw = window.draw;
  window.draw = function () {
    if (exporting) return;
    helpers.visible = on && !lookThrough && !window.poohStage?.plan();
    if (helpers.visible) {
      const p = pose();
      head.visible = !!p;
      if (p) {
        head.position.copy(shotCam.position);
        head.quaternion.copy(shotCam.quaternion);
        head.rotateY(Math.PI);
      }
      for (const [id, g] of others) {
        const c = cameras().find((c) => c.id === id),
          q = c && camPose(c, t);
        g.visible = !!q;
        if (q) {
          g.position.fromArray(q.position);
          g.quaternion.fromArray(q.quaternion);
          g.rotateY(Math.PI);
        }
      }
      fitSizes();
    }
    const result = baseDraw.apply(this, arguments);
    if (on) {
      window.poohStage?.drawPlan();
      renderThroughShot();
    }
    return result;
  };

  // ---------------------------------------------------------------- layout and lifecycle
  function place() {
    const v = viewport.getBoundingClientRect(),
      views = $('viewport-views')?.getBoundingClientRect(),
      tb = document.querySelector('.toolbar')?.getBoundingClientRect();
    const top = views && views.height ? Math.max(64, views.bottom - v.top + 12) : 64,
      bottom = tb && tb.height ? Math.max(80, v.bottom - tb.top + 12) : 80;
    panel.style.top = top + 'px';
    panel.style.bottom = bottom + 'px';
    if (tb && tb.width) {
      const right = bar.getBoundingClientRect().right - v.left,
        beside = tb.right - v.left + 12;
      if (right - beside >= (body.classList.contains('stage-has-actors') ? 700 : 500)) {
        bar.style.left = beside + 'px';
        bar.style.bottom = '';
      } else {
        bar.style.left =
          Math.max(tb.left - v.left, panel.getBoundingClientRect().right - v.left + 12) + 'px';
        bar.style.bottom = v.bottom - tb.top + 10 + 'px';
      }
    }
  }
  function placeButton() {
    const tb = document.querySelector('.toolbar');
    toolButton.hidden = true;
    toolButton.style.display = 'none';
    if (tb && toolButton.parentNode !== tb) {
      tb.append(toolButton);
      window.poohToolbar?.sync();
    }
  } // pooh-toolbar.js orders the tools
  function sceneKey() {
    return (
      (state.project?.id || '') +
      ':' +
      (state.project?.version || '') +
      ':' +
      (state.preview?.candidate || '') +
      ':' +
      (model?.uuid || '')
    );
  }
  function tick(now) {
    raf = 0;
    if (!on) return;
    if (sceneKey() !== loadedFor) {
      loadedFor = sceneKey();
      if (playing) pause();
      setTimeout(() => {
        if (on) {
          load();
          status();
        }
      }, 80);
    }
    if (sourcePreview && !sourceView()) {
      sourcePreview = null;
      pause();
      renderTrack();
    }
    if (playing) {
      const dt = Math.min(0.1, (now - lastNow) / 1000);
      lastNow = now;
      const end = playEnd(),
        clock = sourceView() ? null : window.poohSound?.clock(t, rate);
      setTime(Math.min(end, clock ?? t + dt * rate), false);
      if (t >= end) pause();
      redraw();
    }
    place();
    placeButton();
    window.poohStage?.place();
    raf = requestAnimationFrame(tick);
  }
  function enter() {
    if (on) return;
    if (!state.project || !model) return toast?.('先打开一个有模型的项目');
    if (state.preview) return toast?.('请先接受或返回当前修改预览');
    on = true;
    body.classList.add('shot-mode');
    toolButton.classList.add('active');
    toolButton.setAttribute('aria-pressed', 'true');
    window.poohCompare?.set?.(false);
    window.poohSourceCameras?.exit?.();
    engine()?.pause?.();
    engine()?.releaseCamera?.();
    for (const id of ['scene-tools', 'camera-panel', 'sketch-path-panel'])
      if ($(id)) $(id).hidden = true;
    const show = $('show-cameras');
    if (show) {
      prevShowCameras = show.checked;
      if (show.checked) {
        show.checked = false;
        show.dispatchEvent(new Event('change'));
      }
    }
    if (typeof setMode === 'function') setMode('orbit');
    panel.hidden = false;
    bar.hidden = false;
    loadedFor = sceneKey();
    load();
    place();
    lastNow = performance.now();
    raf = requestAnimationFrame(tick);
  }
  function exit() {
    if (!on) return;
    endSourcePreview();
    pause();
    endDraw();
    setLook(false);
    on = false;
    window.poohMotion?.stop();
    window.poohMotion?.sync(null).catch((e) => say(e.message));
    body.classList.remove('shot-mode');
    toolButton.classList.remove('active');
    toolButton.setAttribute('aria-pressed', 'false');
    panel.hidden = true;
    bar.hidden = true;
    finder.hidden = true;
    note.hidden = true;
    cancelAnimationFrame(raf);
    raf = 0;
    window.poohStage?.exit();
    const show = $('show-cameras');
    if (show && prevShowCameras) {
      show.checked = true;
      show.dispatchEvent(new Event('change'));
    }
    prevShowCameras = null;
    redraw();
  }

  // Older camera entry points open this mode.
  const basePage = tools.page;
  tools.page = function (name) {
    if (name === 'cameras') {
      enter();
      return;
    }
    return basePage.apply(this, arguments);
  };
  $('flow-more-menu')?.addEventListener(
    'click',
    (e) => {
      const item = e.target.closest('[data-act="cameras"]');
      if (!item) return;
      e.stopImmediatePropagation();
      $('flow-more-menu').hidden = true;
      $('flow-more-button')?.setAttribute('aria-expanded', 'false');
      enter();
    },
    true
  );
  for (const id of ['draw-camera-path', 'camera-toggle', 'previs-toggle'])
    $(id)?.addEventListener(
      'click',
      (e) => {
        e.stopImmediatePropagation();
        e.preventDefault();
        enter();
        if (id === 'draw-camera-path' && on && !drawing) startDraw();
      },
      true
    );

  placeButton();
  setInterval(placeButton, 1000);
  window.poohShotMode = {
    outputAspect,
    applyPose,
    enter,
    exit,
    active: () => on,
    info: () => ({
      on,
      keys: keys.length,
      t,
      aspect,
      lookThrough,
      playing,
      exporting,
      camera: activeCam()?.name || null,
      film: filmView && !sourceView(),
      sourcePreview: !!sourceView(),
      editEnd: cutEnd(),
      selected: sel()?.name || null
    }),
    keys: () => toDraft(),
    // for previs-actors.js
    say,
    pause,
    play: start,
    previewSource,
    endSourcePreview,
    status,
    setFilm,
    length: trackLength,
    groundY: () => groundY,
    seek: (value) => setTime(value),
    stageChanged,
    film,
    setActive,
    findCamera,
    deleteCamera,
    /* Locate the on-screen picture from the viewfinder or camera view and identify its camera. */
    picture() {
      if (!on || exporting || finder.hidden) return null;
      const c = viewCam(),
        p = pose();
      if (!c || !p) return null;
      const r = finder.getBoundingClientRect(),
        cuts = stage()?.doc.cuts || [];
      let n = 0;
      cuts.forEach((k, i) => {
        if (k.t <= t + 1e-6) n = i + 1;
      });
      return {
        rect: { left: r.left, top: r.top, width: r.width, height: r.height },
        camera: c.id,
        name: c.name,
        shot: !sourceView() && (filmView || cuts[n - 1]?.camera === c.id) ? n || null : null,
        t,
        full: lookThrough,
        three: shotCam
      };
    },
    showPicture(id, at, film) {
      pause();
      if (film && stage()?.doc.cuts.length) setFilm(true);
      else if (id !== active) {
        setActive(id);
      }
      setTime(at);
      setLook(true);
    },
    renderPose: (at) => camPose(viewCam(), at),
    programAt: (at) => programCam(at)?.id,
    sourcePose: camPose,
    poseOf: (id, at) => {
      const c = cameras().find((c) => c.id === id);
      return c ? camPose(c, at) : null;
    },
    activeCamera: () => active,
    cameraList: () =>
      cameras()
        .map((c) => {
          const p = camPose(c, t);
          return p && { id: c.id, name: c.name, position: p.position };
        })
        .filter(Boolean),
    watch() {
      window.poohStage?.leavePlan();
      endSourcePreview();
      pause();
      setTime(0);
      if (stage()?.doc.cuts.length) setFilm(true);
      setLook(true);
      start();
      say('看到不对的地方，直接在画面上圈或画箭头，再说一句');
    },
    playFromStart() {
      endSourcePreview();
      pause();
      setTime(0);
      if (stage()?.doc.cuts.length) setFilm(true);
      start();
    },
    freeArea,
    planCameras: () =>
      cameras()
        .map((c, i) => {
          const p = camPose(c, t);
          return (
            p && {
              position: p.position,
              target: p.target,
              color: c.id === active ? 0xd08000 : 0x4a90d0
            }
          );
        })
        .filter(Boolean),
    bindOutput,
    setExporting(v) {
      exporting = v;
    },
    viewPose: (at) => camPose(viewCam(), at),
    leaveLook: () => setLook(false),
    deselect() {
      if (selected !== null) {
        selected = null;
        refresh();
      }
    },
    cameraAt: (at) => programPose(at)?.position || null,
    pathTime(value) {
      if (on) setTime(value, false);
    }
  };
})();
