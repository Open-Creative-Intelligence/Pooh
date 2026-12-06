/* Scene-layout drafts: world-space translation, local rotation/scale, grouped picking and reversible history. */
(() => {
  'use strict';
  const panel = $('move-panel'),
    canvas = renderer.domElement;
  let loaded = null,
    key = '',
    moves = {},
    undo = [],
    redo = [],
    drag = null;
  let operation = 'translate';
  const objects = () => (state.layer === 'model' ? visibleObjects() : []);
  const selected = () =>
    objects().find((o) => o.userData.spatial_id === state.mark?.objects?.[0]?.id);
  const world = (o) => o.getWorldPosition(new THREE.Vector3());
  function position(o, p) {
    o.parent.updateMatrixWorld(true);
    o.position.copy(o.parent.worldToLocal(p.clone()));
    o.updateMatrixWorld(true);
  }
  function capture(o) {
    o.updateWorldMatrix(true, false);
    return {
      matrix_world: o.matrixWorld.toArray(),
      position: o.position.toArray(),
      quaternion: o.quaternion.toArray(),
      scale: o.scale.toArray(),
      world_position: world(o).toArray()
    };
  }
  function valid(t) {
    return (
      t &&
      [
        ['position', 3],
        ['quaternion', 4],
        ['scale', 3]
      ].every(
        ([k, n]) => Array.isArray(t[k]) && t[k].length === n && t[k].every(Number.isFinite)
      ) &&
      t.scale.every((v) => v > 0) &&
      Math.abs(Math.hypot(...t.quaternion) - 1) < 0.001
    );
  }
  function apply(o, t) {
    o.position.fromArray(t.position);
    o.quaternion.fromArray(t.quaternion);
    o.scale.fromArray(t.scale);
    o.updateMatrixWorld(true);
  }
  function same(a, b) {
    return ['position', 'quaternion', 'scale'].every((k) =>
      a[k].every((v, i) => Math.abs(v - b[k][i]) < 1e-9)
    );
  }
  function editable(o) {
    if (state.preview || state.layer !== 'model') return false;
    let animated = false;
    for (const clip of model?.animations || [])
      for (const track of clip.tracks) {
        let n = o;
        while (n && n !== model) {
          if (track.name.startsWith(n.name + '.') || track.name.startsWith(n.uuid + '.'))
            animated = true;
          n = n.parent;
        }
        o.traverse((n) => {
          if (track.name.startsWith(n.name + '.') || track.name.startsWith(n.uuid + '.'))
            animated = true;
        });
      }
    if (animated) {
      toast('此物体有动画，请通过修改要求调整连续运动');
      return false;
    }
    return true;
  }
  function begin(o) {
    if (!o || !editable(o)) return false;
    window.spatialDirector?.endActorPreview();
    window.spatialSceneAnimation?.pause();
    window.poohSceneTools?.detachTransform?.();
    return true;
  }
  function pivot(o, ground = false) {
    const box = new THREE.Box3().setFromObject(o),
      p = box.getCenter(new THREE.Vector3());
    if (ground) p.y = box.min.y;
    return p;
  }
  function around(o, p, fn) {
    const local = o.worldToLocal(p.clone());
    fn();
    o.updateMatrixWorld(true);
    const after = o.localToWorld(local);
    position(o, world(o).add(p.clone().sub(after)));
  }
  function turn(degrees) {
    const o = selected();
    if (!begin(o)) return;
    cancel();
    const before = capture(o),
      p = pivot(o),
      q = new THREE.Quaternion().setFromAxisAngle(
        new THREE.Vector3(0, 1, 0),
        (degrees * Math.PI) / 180
      ),
      parent = o.parent.getWorldQuaternion(new THREE.Quaternion());
    around(o, p, () => {
      o.quaternion.copy(
        parent.clone().invert().multiply(q).multiply(parent).multiply(o.quaternion)
      );
    });
    record(o, before, capture(o));
    repaint(o);
  }
  function changeOperation(value) {
    cancel();
    operation = value;
    setMode('move');
    sync();
  }
  function save() {
    window.spatialAvatars?.save();
    try {
      localStorage.setItem(key, JSON.stringify(moves));
      $('move-status').textContent = '布局草稿已保存在此浏览器';
    } catch {
      $('move-status').textContent = '草稿保存失败，请导出布局';
    }
  }
  function loadedScene() {
    loaded = model;
    drag = null;
    undo = [];
    redo = [];
    moves = {};
    key = state.project
      ? 'spatial-layout-v1:' + state.project.id + ':' + state.project.version
      : '';
    if (model && !state.preview)
      try {
        const saved = JSON.parse(localStorage.getItem(key) || '{}');
        for (const o of objects()) {
          const r = saved[o.userData.spatial_id];
          if (
            !o.userData.previs_avatar &&
            r &&
            [r.from, r.to].every(
              (a) => Array.isArray(a) && a.length === 3 && a.every(Number.isFinite)
            )
          ) {
            moves[o.userData.spatial_id] = r;
            if (!valid(r.transform_from)) r.transform_from = capture(o);
            if (valid(r.transform_to)) apply(o, r.transform_to);
            else position(o, new THREE.Vector3(...r.to));
          }
        }
      } catch {}
    sync();
  }
  function sync() {
    const o = selected();
    panel.hidden = !(state.mode === 'move' || (state.mode === 'pick' && o)) || !!state.preview;
    if (panel.hidden) return;
    if (typeof viewport !== 'undefined' && panel.parentElement !== viewport) viewport.append(panel);
    $('move-name').textContent = o
      ? o.userData.display_name + (assetRoot(o) ? ' · 整体物体' : ' · 独立组件')
      : '点击物体，再调整位置或方向';
    $('move-undo').disabled = !undo.length;
    $('move-redo').disabled = !redo.length;
    for (const b of panel.querySelectorAll('[data-move-operation]')) {
      b.setAttribute('aria-pressed', String(operation === b.dataset.moveOperation));
    }
    $('move-position-fields').hidden = operation !== 'translate';
    $('move-rotation-fields').hidden = operation !== 'rotate';
    $('move-scale-fields').hidden = operation !== 'scale';
    for (let i = 0; i < 3; i++) {
      const input = $('move-' + i);
      input.disabled = !o;
      if (document.activeElement !== input)
        input.value = o ? Number(world(o).getComponent(i).toFixed(4)) : '';
      const angle = $('move-angle-' + i);
      angle.disabled = !o;
      if (document.activeElement !== angle)
        angle.value = o
          ? Number(((o.rotation[['x', 'y', 'z'][i]] * 180) / Math.PI).toFixed(1))
          : '';
    }
    $('move-scale-factor').disabled = !o;
    for (const id of ['move-left', 'move-right']) $(id).disabled = !o;
    $('move-commit').disabled = !Object.keys(moves).length || !!state.preview;
  }
  function repaint(o) {
    if (o) {
      highlight([o]);
      if (state.mark) state.mark.objects = [objectRecord(o)];
    }
    sync();
    draw();
  }
  function record(o, from, to) {
    if (same(from, to)) return;
    const id = o.userData.spatial_id;
    undo.push({ id, from, to });
    if (undo.length > 100) undo.shift();
    redo = [];
    store(o, from, to);
  }
  function store(o, from, to) {
    if (o.userData.previs_avatar) {
      save();
      sync();
      return;
    }
    const id = o.userData.spatial_id,
      origin = moves[id]?.from || from.world_position,
      initial = moves[id]?.transform_from || from;
    moves[id] = {
      id,
      name: o.userData.display_name,
      blender_name: o.name,
      parts: objectRecord(o).parts,
      from: origin,
      to: to.world_position,
      delta: to.world_position.map((v, i) => v - origin[i]),
      transform_from: initial,
      transform_to: to,
      transform_space: 'glTF parent-local; quaternion xyzw; world_position glTF Y-up'
    };
    if (same(initial, to) && new THREE.Vector3(...origin).distanceToSquared(world(o)) < 1e-12)
      delete moves[id];
    save();
    sync();
  }
  function history(source, destination, field) {
    cancel();
    const action = source[source.length - 1];
    if (!action) return;
    const o = objects().find((o) => o.userData.spatial_id === action.id);
    if (!begin(o)) return;
    source.pop();
    const before = capture(o),
      after = action[field];
    apply(o, after);
    store(o, before, after);
    destination.push(action);
    selectFromList(o);
    sync();
  }
  function cancel() {
    if (!drag) return;
    const o = drag.obj;
    apply(o, drag.before);
    drag = null;
    repaint(o);
  }
  function point(e, plane) {
    raycaster.setFromCamera(
      new THREE.Vector2(
        ...screenToRender(...localPosition(e)).map((v, i) => (i ? 1 - 2 * v : 2 * v - 1))
      ),
      camera
    );
    return raycaster.ray.intersectPlane(plane, new THREE.Vector3());
  }
  canvas.addEventListener(
    'pointerdown',
    (e) => {
      if (state.mode !== 'move' || e.button !== 0) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      if (state.preview || state.layer !== 'model') return toast('请先返回当前模型场景');
      window.spatialDirector?.endActorPreview();
      stopNavigation();
      canvas.focus({ preventScroll: true });
      const hit = screenHit(...localPosition(e));
      if (!hit) {
        clearMark();
        sync();
        return;
      }
      const obj = window.poohLayout?.pick?.(hit.object) || assetRoot(hit.object) || hit.object;
      selectFromList(obj);
      if (!begin(obj)) return;
      const before = capture(obj),
        start = world(obj),
        axis = e.shiftKey && operation === 'translate' ? 'y' : $('move-axis').value;
      let normal = new THREE.Vector3(0, 1, 0);
      if (axis !== 'ground') camera.getWorldDirection(normal);
      if (axis === 'y') {
        normal.y = 0;
        if (normal.lengthSq() < 0.001) normal.set(0, 0, 1);
        normal.normalize();
      }
      const plane = new THREE.Plane().setFromNormalAndCoplanarPoint(normal, hit.point);
      const anchor = point(e, plane);
      if (operation === 'translate' && !anchor) return;
      drag = {
        obj,
        start,
        before,
        axis,
        plane,
        anchor,
        x: e.clientX,
        y: e.clientY,
        pivot: pivot(obj, operation === 'scale')
      };
      canvas.setPointerCapture(e.pointerId);
      sync();
    },
    true
  );
  canvas.addEventListener(
    'pointermove',
    (e) => {
      if (!drag) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      if (operation !== 'translate') {
        apply(drag.obj, drag.before);
        around(drag.obj, drag.pivot, () => {
          if (operation === 'rotate') {
            let degrees = (e.clientX - drag.x) * 0.5;
            if (e.shiftKey) degrees = Math.round(degrees / 15) * 15;
            const q = new THREE.Quaternion().setFromAxisAngle(
                new THREE.Vector3(0, 1, 0),
                (degrees * Math.PI) / 180
              ),
              parent = drag.obj.parent.getWorldQuaternion(new THREE.Quaternion());
            drag.obj.quaternion.copy(
              parent.clone().invert().multiply(q).multiply(parent).multiply(drag.obj.quaternion)
            );
          } else
            drag.obj.scale.multiplyScalar(
              Math.exp(Math.max(-3, Math.min(3, (drag.x - e.clientX + drag.y - e.clientY) * 0.005)))
            );
        });
        repaint(drag.obj);
        return;
      }
      const p = point(e, drag.plane);
      if (!p) return;
      const delta = p.sub(drag.anchor);
      if (drag.axis === 'ground') delta.y = 0;
      else if (['x', 'y', 'z'].includes(drag.axis)) {
        for (const a of ['x', 'y', 'z']) if (a !== drag.axis) delta[a] = 0;
      }
      const to = drag.start.clone().add(delta);
      if (to.toArray().every(Number.isFinite)) {
        position(drag.obj, to);
        repaint(drag.obj);
      }
    },
    true
  );
  canvas.addEventListener(
    'pointerup',
    (e) => {
      if (!drag) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      const d = drag;
      drag = null;
      record(d.obj, d.before, capture(d.obj));
      selectFromList(d.obj);
      sync();
    },
    true
  );
  canvas.addEventListener('pointercancel', cancel, true);
  window.addEventListener('blur', cancel);
  document.addEventListener(
    'keydown',
    (e) => {
      if (
        state.mode !== 'move' ||
        ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)
      )
        return;
      if (e.key === 'Escape' && drag) {
        e.preventDefault();
        e.stopImmediatePropagation();
        cancel();
        return;
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        e.stopImmediatePropagation();
        e.shiftKey ? history(redo, undo, 'to') : history(undo, redo, 'from');
        return;
      }
      // Blender-style shortcuts in Layout mode (layout-mode.js). G moves, R rotates and S scales.
      const op = { g: 'translate', r: 'rotate', s: 'scale' }[e.key.toLowerCase()];
      if (op && !e.metaKey && !e.ctrlKey && !e.altKey) {
        e.preventDefault();
        e.stopImmediatePropagation();
        changeOperation(op);
      }
    },
    true
  );
  for (let i = 0; i < 3; i++)
    $('move-' + i).onchange = () => {
      const o = selected();
      if (!begin(o)) return;
      const values = [0, 1, 2].map((j) => $('move-' + j).value);
      if (values.some((v) => !v.trim() || !Number.isFinite(Number(v))))
        return toast('请输入有效坐标');
      const from = capture(o),
        to = new THREE.Vector3(...values.map(Number));
      position(o, to);
      record(o, from, capture(o));
      selectFromList(o);
      sync();
    };
  for (const b of panel.querySelectorAll('[data-move-operation]'))
    b.onclick = () => changeOperation(b.dataset.moveOperation);
  $('move-left').onclick = () => turn(90);
  $('move-right').onclick = () => turn(-90);
  for (let i = 0; i < 3; i++)
    $('move-angle-' + i).onchange = () => {
      const o = selected();
      if (!begin(o)) return;
      const values = [0, 1, 2].map((j) => $('move-angle-' + j).value);
      if (values.some((v) => !v.trim() || !Number.isFinite(Number(v))))
        return toast('请输入有效角度');
      const before = capture(o);
      around(o, pivot(o), () =>
        o.rotation.set(...values.map((v) => (Number(v) * Math.PI) / 180), o.rotation.order)
      );
      record(o, before, capture(o));
      repaint(o);
    };
  $('move-scale-factor').onchange = () => {
    const o = selected(),
      input = $('move-scale-factor'),
      factor = Number(input.value);
    input.value = '1';
    if (!begin(o)) return;
    if (!Number.isFinite(factor) || factor < 0.1 || factor > 10)
      return toast('缩放倍数需在 0.1 到 10 之间');
    const before = capture(o);
    around(o, pivot(o, true), () => o.scale.multiplyScalar(factor));
    record(o, before, capture(o));
    repaint(o);
  };
  $('move-undo').onclick = () => history(undo, redo, 'from');
  $('move-redo').onclick = () => history(redo, undo, 'to');
  $('move-close').onclick = () => {
    cancel();
    setMode('orbit');
    sync();
  };
  async function resetLayout(restore = false) {
    if (!model || state.preview) return toast('请先返回当前模型场景');
    cancel();
    window.spatialDirector?.endActorPreview();
    try {
      const backup = key + ':before-reset';
      if (restore) {
        const previous = localStorage.getItem(backup);
        if (!previous) return toast('没有可恢复的布局备份');
        localStorage.setItem(key, previous);
      } else {
        if (!Object.keys(moves).length) return toast('当前已经是原始布局');
        localStorage.setItem(backup, JSON.stringify(moves));
        localStorage.setItem(key, '{}');
      }
    } catch {
      return toast('无法备份布局，未执行恢复');
    }
    clearMark();
    await loadAssets();
    setMode('orbit');
    sync();
    toast(restore ? '已恢复备份草稿' : '已恢复原始布局，拖拽草稿已备份');
  }
  $('move-reset').onclick = () => resetLayout(false);
  $('move-restore-draft').onclick = () => resetLayout(true);
  function evidence() {
    return Object.values(moves).filter((r) => !r.id.startsWith('avatar:'));
  }
  function instructions() {
    const rows = evidence();
    return rows.length
      ? '\n\n用户手动布局草稿（尚未写入 Blender）：请先将以下对象从原始变换调整到指定位置、朝向和大小，再执行本轮其它要求。from/to/world_position 是 glTF 世界坐标，Y 向上；转换到 Blender 通常为 (x,-z,y)，请检查导出坐标变换，勿直接当作 Blender 坐标。transform_from/transform_to 是同一 glTF 父节点下的局部位置、四元数 xyzw 与缩放，必须读取，不能只应用 delta 平移。matrix_world 是列优先的 glTF 世界变换矩阵，可用目标矩阵乘原矩阵的逆得到整体变换。资产若包含 parts 则作为整体应用相对变换，保持组件间关系；不要对每个组件单独绕自身原点旋转。仅有 from/to 的旧草稿才只平移。检查父节点变换，转换后渲染核对用户目标朝向。\n' +
          JSON.stringify(rows)
      : '';
  }
  $('move-commit').onclick = () => {
    $('instruction').value =
      '请将我的手动布局草稿应用到 Blender 场景，应用其中的位置、旋转和缩放，保持材质及未选中物体不变。';
    setMode('orbit');
    sync();
    $('instruction').focus();
    toast('布局要求已填入，点击生成即可交给 Agent 应用');
  };
  $('move-export').onclick = () => {
    const blob = new Blob(
        [
          JSON.stringify(
            {
              project_id: state.project?.id,
              version: state.project?.version,
              coordinates: 'glTF world Y-up',
              moves: evidence()
            },
            null,
            2
          )
        ],
        { type: 'application/json' }
      ),
      url = URL.createObjectURL(blob),
      a = document.createElement('a');
    a.href = url;
    a.download = 'layout-draft.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  window.spatialMover = {
    loadedScene,
    sync,
    evidence,
    instructions,
    hasDraft: () => Object.keys(moves).length > 0
  };
  if (model) loadedScene();
})();
