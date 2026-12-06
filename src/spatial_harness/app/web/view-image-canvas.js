/* Full-screen image workspace. Server generation contracts live in the shared API adapter. */
'use strict';
(() => {
  const L = PoohFrameList,
    C = PoohImageCanvasCore,
    A = poohImageCanvasAPI,
    V = poohImageCamera,
    tr = (s) => window.poohI18n?.t(s) || s;
  const el = (tag, text, cls) => {
    const e = document.createElement(tag);
    if (text != null) e.textContent = tr(text);
    if (cls) e.className = cls;
    return e;
  };
  const button = (label, fn, cls) => {
    const e = el('button', label, cls);
    e.type = 'button';
    e.title = tr(label);
    e.onclick = fn;
    return e;
  };
  const iconButton = (label, path, fn) => {
    const b = button(label, fn);
    b.setAttribute('aria-label', tr(label));
    b.innerHTML =
      '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="' +
      path +
      '"/></svg>';
    return b;
  };
  const root = el('section', null, 'image-canvas');
  root.id = 'image-canvas';
  root.hidden = true;
  root.setAttribute('aria-label', tr('AI 出图画布'));
  const header = el('header'),
    back = button('← 返回', () => close()),
    fitButton = button('适应画面', fit),
    addCamera = button('＋ 机位', () => {
      frames.push(V.current());
      invalidate();
      render();
      fit();
    }),
    boardButton = button('分镜表', storyboard);
  header.append(
    back,
    el('strong', 'AI 出图'),
    addCamera,
    fitButton,
    button('已核对方案', () => reviewedPlans()),
    button('出图记录', () => reviewedPlans(true)),
    boardButton
  );
  const viewport = el('div', null, 'ic-viewport'),
    world = el('div', null, 'ic-world'),
    svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.classList.add('ic-wires');
  world.append(svg);
  viewport.append(world);
  fitButton.classList.add('ic-fit');
  const composer = el('footer', null, 'ic-composer'),
    direction = el('textarea'),
    aspect = el('select'),
    send = button('↑ 准备方案', prepare, 'ic-primary'),
    message = el('output');
  direction.placeholder = tr('写下导演的要求…');
  direction.rows = 2;
  direction.setAttribute('aria-label', tr('导演要求'));
  for (const [label, value] of [
    ['当前画幅', ''],
    ['16:9', 16 / 9],
    ['9:16', 9 / 16],
    ['1:1', 1],
    ['2.39:1', 2.39]
  ])
    aspect.append(new Option(tr(label), value));
  send.title = tr('准备并核对方案；使用已连接的 Codex 账号额度');
  const averages = el('small', null, 'ic-edit-averages');
  composer.append(direction, aspect, send, message, averages);
  root.append(header, viewport, composer);
  document.body.append(root);
  const style = el('link');
  style.rel = 'stylesheet';
  style.href = '/view-image-canvas.css?v=frame-list-1';
  document.head.append(style);
  const selectedResults = new Map(),
    cameraThumbnails = new Map();
  let waitingLook = null,
    stopQueue = false,
    viewMode = 'canvas',
    currentFrame = null,
    onlyCurrent = false,
    pinSession = false,
    pinSignature = '',
    seenPins = new Set();
  let frames = [],
    refs = [],
    jobs = [],
    versions = {},
    project = null,
    busy = false,
    selected = null,
    reviewing = false,
    transform = { x: 20, y: 20, z: 1 },
    space = false,
    drag = null,
    phoneFrame = null;
  window.poohVoice?.attach(direction, send, () =>
    !root.hidden && !busy && !reviewing && project === state.project?.id ? project : null
  );
  let options = {
    strength: 'strict',
    controls: ['render', 'colour-ids', 'depth', 'skeleton'],
    mode: 'keyframe',
    base: '',
    editBase: '',
    consistency: true,
    batchLook: 'wait'
  };
  const listButton = button('清单', () => switchView('list')),
    canvasButton = button('画布', () => switchView('canvas')),
    onlyLabel = el('label', '只看这一帧', 'ic-only-frame'),
    onlyCheck = el('input');
  onlyCheck.type = 'checkbox';
  onlyCheck.onchange = () => {
    onlyCurrent = onlyCheck.checked;
    render();
    fit();
  };
  onlyLabel.prepend(onlyCheck);
  header.insertBefore(listButton, addCamera);
  header.insertBefore(canvasButton, addCamera);
  header.append(onlyLabel, button('出图设置', settings));
  const frameList = L.create({
    frames: () => frames,
    refs: () => refs,
    busy: () => busy,
    reviewing: () => reviewing,
    path: (t, n) => taskPath(t, n),
    file: A.file,
    preview: (f) => {
      if (!f.preview) {
        const c = el('canvas');
        try {
          V.render(f, c);
        } catch {}
      }
      return f.preview;
    },
    results: resultsFor,
    prepare,
    confirm,
    current: (id) => (currentFrame = id),
    canvas: (id) => {
      currentFrame = id;
      switchView('canvas');
      focusFrame();
    },
    director: (f) => {
      close();
      if (f.cameraId) poohShotMode.setActive(f.cameraId);
      poohShotMode.seek(f.time);
    },
    reference: (r) => metadata(r),
    reorder: (from, to) => {
      frames = C.reorder(frames, from, to);
      render();
    },
    remove: removeFrame,
    render,
    resultTools: resultCard
  });
  root.insertBefore(frameList.host, composer);
  function switchView(mode) {
    viewMode = mode;
    render();
    if (mode === 'canvas') fit();
  }
  function focusFrame() {
    requestAnimationFrame(() => {
      const n = world.querySelector('[data-node="camera:' + currentFrame + '"]');
      if (n && innerWidth >= 900) {
        transform.z = 1;
        transform.x = 20;
        transform.y = 20 - parseFloat(n.closest('.ic-frame').style.top || 0);
        applyTransform();
      } else n?.scrollIntoView({ block: 'center' });
    });
  }
  function removeFrame(f) {
    frames = frames.filter((x) => x.id !== f.id);
    if (f.pinId && window.poohStage) {
      poohStage.edit(() => C.removePin(poohStage.doc, f.pinId));
      poohStage.save().catch(showError);
      pinSignature = '';
    }
    reviewing = frames.some((f) => f.status === 'reviewed');
    render();
    message.replaceChildren(
      el('span', '已移除出图帧，结果保留在历史中'),
      button('撤销', async () => {
        if (f.pinId) {
          poohStage.undo();
          await poohStage.save();
          await syncPins();
        } else {
          frames.push(f);
          render();
        }
      })
    );
  }
  async function syncPins() {
    if (!pinSession || busy || project !== state.project?.id) return;
    const pins = window.poohStage?.doc?.image_frames || [],
      signature = JSON.stringify([pins, poohStage.doc.cameras]);
    if (signature === pinSignature) return;
    pinSignature = signature;
    const old = new Map(frames.map((f) => [f.pinId, f])),
      next = [];
    for (const pin of pins) {
      if (!old.has(pin.id) && pin.selected === false) continue;
      let fresh;
      try {
        fresh = V.frameFor(pin);
      } catch {
        continue;
      }
      const prior = old.get(pin.id);
      if (
        prior &&
        prior.time === fresh.time &&
        JSON.stringify(prior.pose) === JSON.stringify(fresh.pose)
      )
        next.push(prior);
      else next.push({ ...fresh, enabled: prior?.enabled ?? true, isNew: !seenPins.has(pin.id) });
      seenPins.add(pin.id);
    }
    const rank = new Map(frames.map((f, i) => [f.id, i]));
    frames = next.sort((a, b) => (rank.get(a.id) ?? 1e9) - (rank.get(b.id) ?? 1e9));
    if (active()) {
      busy = true;
      render();
      try {
        await initialize(frames);
      } finally {
        busy = false;
        render();
      }
    }
  }
  const active = () => !root.hidden,
    showError = (e) => (message.textContent = e.message || String(e));
  const image = (src, label) => {
    const e = el('img');
    e.src = src;
    e.alt = tr(label || '');
    e.draggable = false;
    return e;
  };
  const node = (id, cls) => {
    const e = el('article', null, 'ic-node ' + cls);
    e.dataset.node = id;
    return e;
  };
  const taskPath = (t, n) => A.path(t, n),
    refId = (r) => r.id || (r.id = C.id());
  function invalidate() {
    reviewing = false;
    for (const f of frames) {
      if (['reviewed', 'candidate_available'].includes(f.status)) f.status = 'idle';
    }
    send.disabled = busy;
  }
  direction.oninput = invalidate;
  aspect.onchange = () => {
    if (busy) return;
    for (const f of frames) {
      if (aspect.value) {
        f.aspect = +aspect.value;
        delete f.pose.projection_matrix;
        f.snapshot = null;
        f.preview = null;
      }
    }
    invalidate();
    render();
  };
  function applyTransform() {
    world.style.transform =
      innerWidth < 900
        ? 'none'
        : `translate(${transform.x}px,${transform.y}px) scale(${transform.z})`;
  }
  function fit() {
    if (innerWidth < 900) return;
    transform.z = Math.max(
      0.25,
      Math.min(
        1,
        (viewport.clientWidth - 40) / 1320,
        (viewport.clientHeight - 30) / Math.max(600, world.offsetHeight)
      )
    );
    transform.x = (viewport.clientWidth - 1320 * transform.z) / 2;
    transform.y = 20;
    applyTransform();
  }
  function modal(title) {
    const d = el('dialog', null, 'ic-dialog'),
      h = el('header');
    h.append(
      el('strong', title),
      button('×', () => d.close())
    );
    d.append(h);
    d.addEventListener('close', () => d.remove());
    document.body.append(d);
    d.showModal();
    return d;
  }
  function details(f) {
    if (!f.task) return;
    const d = modal('出图资料'),
      tabs = el('nav'),
      view = image(A.file(f.task.guide), '当前白模');
    d.append(tabs, view);
    for (const [label, path] of [
      ['原始白模', 'render.png'],
      ...(f.task.layout_strength !== 'strict' ? [['去细节白模', 'render-layout.png']] : []),
      ...(f.task.plan.images || []).map((r) => [
        {
          render: '白模图',
          'source-colour': '原片上色图',
          'colour-ids': '人物和物体色块图',
          depth: '深度图',
          skeleton: '骨架图',
          'identity-sheet': '认人图板',
          'appearance-sheet': '外观图板',
          'layout-sheet': '构图图板'
        }[r.role] || r.role,
        r.path
      ]),
      ['标注图', f.task.annotated?.split('/').at(-1)]
    ])
      if (path) tabs.append(button(label, () => (view.src = taskPath(f.task, path))));
    const text = el(
      'pre',
      JSON.stringify(
        { changes: f.task.changes_zh, scene: f.task.scene_info_zh, omitted: f.task.dropped },
        null,
        2
      )
    );
    d.append(text);
    const a = el('a', '下载出图资料');
    a.href = A.file(f.task.package) + '?download=1';
    d.append(
      a,
      button('导入其他生成图片', () => importImage(f.task))
    );
  }
  async function importImage(t) {
    const input = el('input');
    input.type = 'file';
    input.accept = 'image/png';
    input.onchange = async () => {
      try {
        const file = input.files[0];
        if (!file) return;
        if (file.size > 10000000) throw Error('图片超过 10 MB');
        await A.importResult(t.id, await readFile(file));
        await refresh();
        render();
      } catch (e) {
        showError(e);
      }
    };
    input.click();
  }
  const readFile = (f) =>
    new Promise((ok, no) => {
      const r = new FileReader();
      r.onload = () => ok(r.result);
      r.onerror = no;
      r.readAsDataURL(f);
    });
  async function pick(r = null, frame = null) {
    if (busy) return;
    try {
      const catalogue = await A.sources();
      await poohViewReferencePicker.open({
        catalogue,
        file: A.file,
        objects: frames
          .flatMap((f) => f.task?.objects || [])
          .filter((o, i, a) => a.findIndex((x) => x.id === o.id) === i),
        initial: r,
        onselect: async (value) => {
          const next = {
            ...value,
            id: r?.id || C.id(),
            frames: frame ? [frame.id] : r?.frames || [],
            connected: true
          };
          try {
            await saveBinding(next);
          } catch (e) {
            showError(e);
            return;
          }
          if (r) refs.splice(refs.indexOf(r), 1, next);
          else refs.push(next);
          invalidate();
          render();
        }
      });
    } catch (e) {
      showError(e);
    }
  }
  async function saveBinding(r, remove = false) {
    const reference = r.reference_id || r.source?.reference_id;
    if (!reference) return;
    const f = frames.find((f) => f.task?.objects?.some((o) => o.asset_label === r.person));
    await A.bindReference({
      reference_id: reference,
      task_id: f?.task?.id,
      person: r.person,
      purpose: remove ? null : r.purpose,
      note: r.note
    });
  }
  function metadata(r) {
    const d = modal('参考图用途');
    d.classList.add('ic-metadata');
    const purpose = el('select'),
      who = el('select'),
      note = el('input'),
      error = el('p');
    note.value = r.note || '';
    note.maxLength = 500;
    for (const [key, label] of Object.entries(poohViewReferencePicker.roles))
      purpose.append(new Option(tr(label), key));
    purpose.value = r.purpose;
    const objects = frames
      .flatMap((f) => f.task?.objects || [])
      .filter((o, i, a) => a.findIndex((x) => x.id === o.id) === i);
    function subjects() {
      who.replaceChildren(new Option(tr('请选择对应人物或物体'), ''));
      const subject = ['identity', 'expression', 'prop', 'design-card'].includes(purpose.value);
      who.parentElement.hidden = !subject;
      for (const object of objects.filter((o) =>
        purpose.value === 'design-card'
          ? true
          : purpose.value === 'prop'
            ? !(o.person || o.animal)
            : o.person || o.animal
      ))
        who.append(new Option(object.asset_label, String(object.id)));
      who.value = String(objects.find((o) => o.asset_label === r.person)?.id || r.object_id || '');
    }
    for (const [title, input] of [
      ['用途', purpose],
      ['对应人物或物体', who],
      ['说明', note]
    ]) {
      const label = el('label', title);
      label.append(input);
      d.append(label);
    }
    purpose.onchange = subjects;
    subjects();
    d.append(
      el('small', '外观卡只用于所选物体，不改变其他物体'),
      error,
      button('替换 / 裁剪', () => {
        d.close();
        pick(r);
      }),
      button(
        '完成',
        async () => {
          const object = objects.find((o) => String(o.id) === who.value);
          if (
            ['identity', 'expression', 'prop', 'design-card'].includes(purpose.value) &&
            !object
          ) {
            error.textContent = tr('请选择对应人物或物体');
            return;
          }
          const change = {
            purpose: purpose.value,
            person: object?.asset_label,
            object_id: object?.id,
            note: note.value,
            manual: true
          };
          try {
            await saveBinding({ ...r, ...change });
            Object.assign(r, change);
            invalidate();
            d.close();
            render();
          } catch (e) {
            error.textContent = e.message;
          }
        },
        'ic-primary'
      )
    );
  }
  function referenceCard(r) {
    const n = node('ref:' + refId(r), 'ic-reference');
    n.draggable = !busy;
    n.classList.toggle('is-disconnected', r.connected === false);
    n.classList.toggle('is-selected', selected === r.id);
    n.append(image(r.src, r.name));
    const label = el(
      'small',
      (poohViewReferencePicker.roles[r.purpose] || r.purpose) + (r.person ? ' · ' + r.person : '')
    );
    n.append(label);
    if (['design-card', 'established-look'].includes(r.purpose))
      n.append(el('em', r.temporary ? '临时设定' : '已确定'));
    else if (!r.manual) n.append(el('em', '自动'));
    const tools = el('nav');
    tools.append(
      iconButton('替换参考图', 'M4 7v5h5 M4 12a8 8 0 1 1 2 6', (e) => {
        e.stopPropagation();
        pick(r);
      }),
      iconButton('裁剪参考图', 'M7 3v14h14 M3 7h14v14', (e) => {
        e.stopPropagation();
        pick(r);
      }),
      iconButton('删除参考图', 'M6 6l12 12 M18 6L6 18', (e) => {
        e.stopPropagation();
        removeRef(r.id);
      })
    );
    n.append(tools);
    n.onclick = () => {
      selected = r.id;
      if (!r.look_key && r.purpose !== 'established-look') metadata(r);
    };
    n.ondragstart = (e) => {
      e.dataTransfer.setData('application/pooh-reference', r.id);
    };
    n.ondragover = (e) => e.preventDefault();
    n.ondrop = (e) => {
      e.preventDefault();
      e.stopPropagation();
      const id = e.dataTransfer.getData('application/pooh-reference');
      refs = C.reorder(refs, id, r.id);
      invalidate();
      render();
    };
    if (r.connected === false)
      n.append(
        button('重新连接', () => {
          r.connected = true;
          invalidate();
          render();
        })
      );
    return n;
  }
  async function removeRef(id) {
    if (busy) return;
    const removed = refs.find((r) => r.id === id);
    try {
      if (removed) await saveBinding(removed, true);
    } catch (e) {
      showError(e);
      return;
    }
    if (removed?.look_key)
      options.excludedLooks = [...new Set([...(options.excludedLooks || []), removed.look_key])];
    refs = refs.filter((r) => r.id !== id);
    selected = null;
    invalidate();
    render();
  }
  function cameraCard(f) {
    if (frames.length > 1 && f.id !== currentFrame) {
      const n = node('camera:' + f.id, 'ic-camera is-collapsed');
      n.append(
        image(f.task ? A.file(f.task.guide) : f.preview || '', f.name),
        el('small', L.caption(f))
      );
      n.onclick = () => {
        currentFrame = f.id;
        render();
        focusFrame();
      };
      return n;
    }
    const n = node('camera:' + f.id, 'ic-camera'),
      h = el('header');
    h.append(
      el('strong', f.name),
      button(
        f.frozen ? '🔒' : '○',
        () => {
          if (busy) return;
          f.frozen = !f.frozen;
          if (f.frozen) {
            f.pose = C.clone(f.pose);
            if (phoneFrame === f.id) {
              const owned = !!phoneFrame;
              phoneFrame = null;
              if (owned) window.poohPhone?.controlCanvas?.(false);
            }
          }
          invalidate();
          render();
        },
        'ic-shutter'
      )
    );
    const shutter = h.querySelector('.ic-shutter');
    shutter.title = tr(f.frozen ? '解冻机位' : '快门 · 定格机位');
    shutter.setAttribute('aria-label', shutter.title);
    shutter.innerHTML = f.frozen
      ? '<svg width=16 height=16 viewBox="0 0 24 24" fill=none stroke=currentColor stroke-width=1.6><rect x=5 y=10 width=14 height=11 rx=2 /><path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg>'
      : '<svg width=16 height=16 viewBox="0 0 24 24" fill=none stroke=currentColor stroke-width=2><circle cx=12 cy=12 r=9 /></svg>';
    n.append(h);
    const cams = el('nav', null, 'ic-camera-list');
    for (const c of window.poohStage?.doc?.cameras || []) {
      const at = c.keys[0]?.t || 0,
        b = button(c.name, () => {
          if (busy) return;
          const p = poohShotMode.poseOf(c.id, at);
          Object.assign(f, {
            pose: C.clone(p),
            time: at,
            name: c.name,
            cameraId: c.id,
            frozen: false,
            snapshot: null,
            preview: null
          });
          poohShotMode.seek(at);
          invalidate();
          render();
        });
      const cover = poohStage.doc.image_covers?.[c.id];
      if (cover) b.prepend(image(A.file(cover), c.name));
      else {
        const key = JSON.stringify([c, at, state.project.version, poohStage.revision]);
        let src = cameraThumbnails.get(key);
        if (!src) {
          const thumb = el('canvas');
          thumb.width = 176;
          thumb.height = 99;
          try {
            const pose = poohShotMode.poseOf(c.id, at);
            if (pose) poohLibrary.paint(pose, thumb, at);
            src = thumb.toDataURL('image/png');
            cameraThumbnails.set(key, src);
            if (cameraThumbnails.size > 100)
              cameraThumbnails.delete(cameraThumbnails.keys().next().value);
          } catch {}
        }
        if (src) b.prepend(image(src, c.name));
      }
      cams.append(b);
    }
    n.append(cams);
    const finder = el('div', null, 'ic-finder'),
      canvas = el('canvas'),
      thirds = el('i');
    finder.style.aspectRatio = String(f.aspect);
    finder.append(canvas, thirds);
    finder.ondblclick = () => {
      n.classList.toggle('is-large');
      requestAnimationFrame(wires);
    };
    n.append(finder);
    try {
      V.bind(f, canvas, invalidate);
    } catch (e) {
      showError(e);
    }
    const footer = el('nav', null, 'ic-pills');
    for (const focal of [24, 35, 50, 85])
      footer.append(
        button(focal + ' mm', () => {
          if (busy || f.frozen) return;
          f.pose.focal = focal;
          f.pose.fov = THREE.MathUtils.radToDeg(2 * Math.atan(36 / (2 * focal * f.aspect)));
          delete f.pose.projection_matrix;
          delete f.pose.intr;
          f.snapshot = null;
          V.render(f, canvas);
          invalidate();
        })
      );
    if (window.poohPhone?.info().connected)
      footer.append(
        button('手机', () => {
          if (f.frozen || busy) return;
          phoneFrame = f.id;
          poohPhone.controlCanvas?.(true, f.pose);
          message.textContent = tr('手机接管取景器');
        })
      );
    const time = el('input');
    time.type = 'range';
    time.min = 0;
    time.max = Math.max(
      f.time,
      window.spatialSceneAnimation?.info()?.duration || 0,
      window.PoohPrevisStage?.filmEnd(poohStage.doc) || 0
    );
    time.step = 0.001;
    time.value = f.time;
    time.disabled = f.frozen || busy;
    time.setAttribute('aria-label', tr('出图时间'));
    const stamp = el('small', f.time.toFixed(3) + ' s');
    time.oninput = () => {
      f.time = +time.value;
      stamp.textContent = f.time.toFixed(3) + ' s';
      window.spatialSceneAnimation?.seek?.(f.time);
      f.snapshot = null;
      V.render(f, canvas);
      invalidate();
    };
    n.append(footer, time, stamp);
    const delta = f.task?.comparison?.delta;
    n.append(
      el(
        'small',
        f.task
          ? f.task.plan?.workflow === 'keyframe'
            ? tr('当前动画帧 · 原图仅作风格参考')
            : f.task.comparison.auto_mode === 'new_view'
              ? tr('新视角') + ' · ' + (delta?.rotation_deg || 0) + '°'
              : tr('接近原片 · 可以改原图')
          : '拖动调整机位，按快门定格'
      )
    );
    n.title = delta
      ? tr('旋转差') +
        ' ' +
        delta.rotation_deg +
        '° · ' +
        tr('位置差') +
        ' ' +
        delta.position_percent +
        '% · ' +
        tr('视野差') +
        ' ' +
        delta.fov_delta_deg +
        '°'
      : '';
    return n;
  }
  function settings() {
    const d = modal('出图设置');
    for (const [key, label, items] of [
      [
        'mode',
        '模式',
        [
          ['keyframe', '动画关键帧'],
          ['edit_original', '改原图'],
          ['new_view', '新视角']
        ]
      ],
      [
        'base',
        '基准版本',
        Object.keys(versions).map((id) => [
          id,
          state.project.history.find((h) => h.id === id)?.label || id.slice(0, 8)
        ])
      ],
      [
        'editBase',
        '目标机位编辑底图',
        [
          ['', '不指定'],
          ['render', '白模图'],
          ['source-colour', '原片上色图']
        ]
      ]
    ]) {
      const l = el('label', label),
        s = el('select');
      for (const [value, name] of items) s.append(new Option(tr(name), value));
      s.value = options[key];
      s.disabled = busy || (key === 'editBase' && options.mode === 'keyframe');
      s.onchange = () => {
        options[key] = s.value;
        if (key === 'mode' && s.value === 'keyframe') {
          options.editBase = '';
          options.controls = ['render', 'colour-ids', 'depth', 'skeleton'];
          refs = refs
            .filter((r) => r.manual || r.look_key)
            .map((r) =>
              ['base', 'setting', 'appearance', 'lighting'].includes(r.purpose)
                ? { ...r, purpose: 'style' }
                : r
            );
        }
        if (key === 'mode' || key === 'base')
          for (const f of frames) {
            f.autoReady = false;
            f.snapshot = null;
          }
        if (options.editBase || options.mode === 'edit_original') options.strength = 'strict';
        invalidate();
        render();
      };
      l.append(s);
      d.append(l);
    }
    const check = el('input');
    check.type = 'checkbox';
    check.checked = options.consistency;
    check.disabled = busy;
    check.onchange = () => {
      options.consistency = check.checked;
      invalidate();
    };
    const mode = el('select');
    for (const [v, t] of [
      ['wait', '等待采用或指定设定'],
      ['temporary', '一次出完，沿用临时设定']
    ])
      mode.append(new Option(tr(t), v));
    mode.value = options.batchLook;
    mode.disabled = busy;
    mode.onchange = () => (options.batchLook = mode.value);
    d.append(mode);
    const l = el('label', '参考之前采用过的生成图');
    l.prepend(check);
    d.append(l);
  }
  function generationCard(frame) {
    const card = node('generation:' + frame.id, 'ic-generation');
    const header = el('header');
    const strengthNames = { strict: '严格', moderate: '适中', loose: '宽松' };
    const strengthHints = {
      strict: '严格：推荐，站位和大小最准。',
      moderate: '适中：白模头手很差时用。',
      loose: '宽松：允许重新构图，探索用。'
    };
    const displayStrength =
      reviewing && frame.status === 'reviewed'
        ? frame.task.layout_strength || 'strict'
        : options.strength;
    const changeStrength = () => {
      if (busy || options.editBase || options.mode === 'edit_original') return;
      const strengths = Object.keys(strengthNames);
      options.strength = strengths[(strengths.indexOf(options.strength) + 1) % strengths.length];
      if (options.strength === 'loose') options.controls = ['colour-ids', 'depth', 'skeleton'];
      else if (options.mode === 'keyframe')
        options.controls = ['render', 'colour-ids', 'depth', 'skeleton'];
      else options.controls = ['render', 'source-colour', 'colour-ids'];
      invalidate();
      render();
    };
    header.append(
      el('strong', '出图'),
      button(strengthNames[displayStrength], changeStrength),
      button('⋯', settings)
    );
    header.title = tr(strengthHints[options.strength]);
    card.append(header);

    const controls = [
      ['source-colour', '上色'],
      ['colour-ids', '色块'],
      ['depth', '深度'],
      ['skeleton', '骨架']
    ];
    const references = (frame.task?.references || []).filter((ref) =>
      ['design-card', 'established-look'].includes(ref.purpose)
    );
    const selected = frame.controlPreview || 'colour-ids';
    if (frame.task) {
      const reference = references.find((ref) => ref.path === selected);
      const layoutMap =
        frame.task.layout_strength !== 'strict' && ['colour-ids', 'depth'].includes(selected);
      const filename = reference?.path ?? selected + (layoutMap ? '-layout' : '') + '.png';
      const preview = image(taskPath(frame.task, filename), '控制图预览');
      preview.onclick = () => details(frame);
      card.append(preview);
    }

    const pills = el('nav', null, 'ic-pills');
    for (const [key, name] of controls) {
      const pill = button(name, () => {
        frame.controlPreview = key;
        render();
      });
      pill.setAttribute('aria-pressed', String(selected === key));
      pill.title = tr('预览控制图');
      pills.append(pill);
    }
    for (const ref of references) {
      pills.append(
        button(ref.person || '已确定外观', () => {
          frame.controlPreview = ref.path;
          render();
        })
      );
    }
    card.append(pills);

    const sent = el('details');
    sent.append(el('summary', '发送的控制图'));
    for (const [key, name] of controls) {
      const label = el('label', name);
      const check = el('input');
      check.type = 'checkbox';
      check.checked = options.controls.includes(key);
      check.disabled = busy || options.strength === 'loose';
      check.onchange = () => {
        options.controls = check.checked
          ? [...options.controls, key]
          : options.controls.filter((control) => control !== key);
        invalidate();
        render();
      };
      label.prepend(check);
      sent.append(label);
    }
    card.append(sent);
    if (frame.lookFrom)
      card.append(el('small', tr('沿用第 {} 张的设定（未采用）').replace('{}', frame.lookFrom)));

    const direction = el('input');
    direction.placeholder = tr('这一帧的补充要求');
    direction.value = frame.direction || '';
    direction.disabled = busy;
    direction.oninput = () => {
      frame.direction = direction.value;
      invalidate();
    };
    const statusLabels = {
      idle: '待准备',
      preparing: '准备中',
      reviewed: '已核对',
      queued: '排队中',
      running: '生成中',
      candidate_available: '待查看',
      failed: '失败'
    };
    card.append(
      direction,
      button('＋ 此帧参考', () => pick(null, frame)),
      el('small', frame.error || statusLabels[frame.status] || frame.status)
    );
    if (['queued', 'running', 'preparing'].includes(frame.status))
      card.append(el('div', '', 'ic-skeleton'));
    if (frame.status === 'failed') card.append(button('重新核对此帧', () => prepareOnly(frame)));

    if (reviewing && frame.status === 'reviewed') {
      const bubble = el('aside', null, 'ic-plan');
      const task = frame.task;
      const review = task.plan.review || {};
      bubble.dataset.plan = task.id;
      bubble.append(
        el('p', review.zh || task.understanding_zh || task.plan.layout_meaning?.zh || '请核对方案')
      );
      const english = el('details');
      english.append(
        el('summary', 'English'),
        el('pre', review.en || JSON.stringify(review, null, 2))
      );
      bubble.append(english);
      card.append(bubble);
    }
    return card;
  }
  function resultsFor(f) {
    return jobs
      .filter((j) => j.camera && sameCamera(j.camera, f))
      .sort((a, b) => a.created_at - b.created_at)
      .flatMap((j) =>
        (j.results || [])
          .map((r, index) => ({ j, r, index, frame: f.id, id: j.id + ':' + index }))
          .filter((x) => !x.r.deleted)
      );
  }
  function sameCamera(c, f) {
    return (
      Math.abs((c.time_seconds || 0) - f.time) < 0.002 &&
      Math.abs(
        (c.projection_matrix?.[5] || 0) -
          (f.pose.projection_matrix?.[5] || 1 / Math.tan((f.pose.fov * Math.PI) / 360))
      ) < 0.001 &&
      c.position.every((v, i) => Math.abs(v - f.pose.position[i]) < 0.0001) &&
      c.quaternion.every((v, i) => Math.abs(v - f.pose.quaternion[i]) < 0.0001)
    );
  }
  function resultCard(result, old) {
    const { j: task, r: output, index, frame, id } = result;
    const card = node('result:' + id, 'ic-result');
    card.draggable = true;
    card.classList.toggle('is-old', old && !output.accepted);
    card.classList.toggle('is-adopted', !!output.accepted);
    card.classList.toggle('is-selected', selectedResults.get(frame) === id);

    const preview = image(A.file(output.path), '生成结果');
    preview.onclick = () => {
      selectedResults.set(frame, id);
      render();
    };
    card.append(preview);

    const refreshAndRender = async () => {
      await refresh();
      render();
    };
    const resolvePendingLook = (selection) => {
      if (waitingLook?.id !== task.id) return;
      waitingLook.resolve(selection);
      waitingLook = null;
    };
    const adopt = async () => {
      try {
        await A.adopt(task.id, index);
        selectedResults.set(frame, id);
        await refresh();
        lookChanged(task.id);
        resolvePendingLook({ task_id: task.id, result_index: index });
        render();
      } catch (error) {
        showError(error);
      }
    };
    const establish = async () => {
      try {
        await A.establish(task.id, index);
        options.temporaryLook = { task_id: task.id, result_index: index };
        resolvePendingLook(options.temporaryLook);
        render();
      } catch (error) {
        showError(error);
      }
    };

    const tools = el('nav');
    tools.append(
      button('修改', () => poohImageEdit.open(result, refreshAndRender)),
      button('放大对比', () => compare(result)),
      button(output.accepted ? '已采用' : '采用', adopt),
      button('作为参考图', () => asReference(result)),
      button('先用这张做设定', establish),
      button('框选物体设为外观卡', () => designCrop(result))
    );
    const download = el('a', '↓');
    download.title = tr('下载生成图片');
    download.href = A.file(output.path) + '?download=1';
    tools.append(download);
    card.append(tools);

    const warnings = (output.look_checks || []).filter((check) => check.warning);
    if (warnings.length || output.lookOutdated) {
      card.classList.add('ic-look-warning');
      const partNames = { upper: '上半部', lower: '下半部', left: '左半部', right: '右半部' };
      for (const check of warnings) {
        const parts = (check.parts || []).filter((part) => part.warning);
        const message = tr(
          check.colour_warning !== false ? '颜色和设定不一致' : '轮廓与设定差异较大，请核对'
        );
        for (const part of parts.length ? parts : [null]) {
          const label = part ? tr(partNames[part.part]) : '';
          card.append(
            el('small', check.object + ' · ' + label + ' ' + message),
            button('按设定修正', () => {
              const repair = { object_id: check.object_id, box: part?.box };
              return window.poohImageEdit.open({ ...result, repair }, refreshAndRender);
            })
          );
        }
      }
      if (output.lookOutdated) card.append(el('small', '设定已更新，请重新核对'));
      card.append(
        button('按设定重出', () => {
          const target = frames.find((entry) => entry.id === frame);
          if (target) {
            target.autoReady = false;
            prepareOnly(target);
          }
        })
      );
    }
    card.ondragstart = (e) => e.dataTransfer.setData('application/pooh-result', id);
    return card;
  }
  function lookChanged(id) {
    for (const j of jobs)
      if (j.id !== id) for (const result of j.results || []) result.lookOutdated = true;
    for (const f of frames) f.autoReady = false;
  }
  function designCrop({ j, r, index }) {
    const d = modal('框选物体设为外观卡'),
      select = el('select'),
      img = image(A.file(r.path), '生成结果'),
      area = el('div'),
      box = el('div');
    for (const obj of j.objects || []) select.append(new Option(obj.asset_label, obj.asset_label));
    area.style.cssText = 'position:relative;max-width:700px';
    img.style.cssText = 'display:block;width:100%;max-height:none';
    box.style.cssText = 'position:absolute;border:2px solid #8099ff;pointer-events:none';
    area.append(img, box);
    let start = null,
      crop = null;
    const point = (e) => {
      const r = img.getBoundingClientRect();
      return [
        Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)),
        Math.max(0, Math.min(1, (e.clientY - r.top) / r.height))
      ];
    };
    img.onpointerdown = (e) => {
      start = point(e);
      img.setPointerCapture(e.pointerId);
    };
    img.onpointermove = (e) => {
      if (!start) return;
      const end = point(e);
      crop = [
        Math.min(start[0], end[0]),
        Math.min(start[1], end[1]),
        Math.max(start[0], end[0]),
        Math.max(start[1], end[1])
      ];
      box.style.left = crop[0] * 100 + '%';
      box.style.top = crop[1] * 100 + '%';
      box.style.width = (crop[2] - crop[0]) * 100 + '%';
      box.style.height = (crop[3] - crop[1]) * 100 + '%';
    };
    img.onpointerup = () => (start = null);
    d.append(
      select,
      area,
      button('以后按这个样子', async () => {
        try {
          if (!crop) throw Error(tr('请先框选物体'));
          await A.establish(j.id, index, { crop_fraction: crop, label: select.value });
          lookChanged(j.id);
          d.close();
          render();
        } catch (e) {
          showError(e);
        }
      })
    );
  }
  function asReference({ j, r, index }) {
    refs.push({
      id: C.id(),
      source: { task_id: j.id, result_index: index },
      manual: true,
      purpose: 'style',
      name: '生成结果',
      src: A.file(r.path),
      frames: [],
      connected: true
    });
    invalidate();
    render();
  }
  function compare({ j, r }) {
    const d = modal('结果 / 原图 / 白模'),
      row = el('div', null, 'ic-compare');
    for (const [label, src] of [
      ['生成结果', A.file(r.path)],
      [
        '原图',
        j.references.find((r) => r.purpose === 'base' || r.purpose === 'setting') &&
          taskPath(
            j,
            j.references.find((r) => r.purpose === 'base' || r.purpose === 'setting').path
          )
      ],
      ['当前白模', A.file(j.guide)]
    ]) {
      const cell = el('figure');
      cell.append(el('figcaption', label));
      if (src) cell.append(image(src, label));
      row.append(cell);
    }
    for (let i = 0; i < 2; i++) {
      const divider = el('button', '↔', 'ic-divider');
      divider.style.left = ((i + 1) * 100) / 3 + '%';
      divider.onpointerdown = (e) => {
        divider.setPointerCapture(e.pointerId);
        divider.onpointermove = (event) => {
          const r = row.getBoundingClientRect(),
            x = Math.max(10, Math.min(90, ((event.clientX - r.left) / r.width) * 100));
          divider.style.left = x + '%';
          const a = parseFloat(row.querySelectorAll('.ic-divider')[0].style.left),
            b = parseFloat(row.querySelectorAll('.ic-divider')[1].style.left);
          row.style.gridTemplateColumns = `${Math.min(a, b)}fr ${Math.abs(b - a)}fr ${100 - Math.max(a, b)}fr`;
        };
        divider.onpointerup = () => (divider.onpointermove = null);
      };
      row.append(divider);
    }
    d.append(row);
    const checks = el('ul');
    const labels = {
      outside_similarity: '未改动区域相似度',
      inside_mean_change: '改动区域平均变化',
      edge_alignment: '轮廓对齐度',
      guide_edge_recall: '白模轮廓召回率',
      result_edge_precision: '结果轮廓精确率'
    };
    for (const [key, value] of Object.entries(r.checks || {}))
      checks.append(
        el(
          'li',
          key === 'warning'
            ? value
            : tr(labels[key] || key) +
                ' · ' +
                (value == null ? '—' : (100 * value).toFixed(1) + '%')
        )
      );
    d.append(
      checks,
      button('本次出图资料', () => {
        d.close();
        details({ task: j });
      })
    );
  }
  function sharedReferences() {
    return frames.length > 1 ? refs.filter((ref) => L.common(ref, frames)) : [];
  }
  function referenceColumn() {
    const shared = sharedReferences();
    const visible = onlyCurrent
      ? refs.filter((ref) => !ref.frames?.length || ref.frames.includes(currentFrame))
      : refs;
    const column = el('div', null, 'ic-references');
    column.onscroll = wires;

    if (shared.length) {
      const group = node('shared', 'ic-shared-group');
      group.append(el('strong', '共用参考'), ...shared.map(referenceCard));
      column.append(group);
    }
    column.append(
      ...visible.filter((ref) => !shared.includes(ref)).map(referenceCard),
      button('＋ 参考图', () => pick(), 'ic-add')
    );
    column.ondragover = (event) => event.preventDefault();
    column.ondrop = (event) => {
      const id = event.dataTransfer.getData('application/pooh-result');
      if (!id) return;
      event.preventDefault();
      const result = frames.flatMap(resultsFor).find((entry) => entry.id === id);
      if (result) asReference(result);
    };
    return column;
  }
  function render() {
    if (!active()) return;
    world.querySelectorAll(':scope > :not(svg)').forEach((node) => node.remove());
    if (!frames.some((frame) => frame.id === currentFrame)) currentFrame = frames[0]?.id;
    const isList = viewMode === 'list';
    const isCanvas = viewMode === 'canvas';
    frameList.host.hidden = !isList;
    viewport.hidden = !isCanvas;
    onlyLabel.hidden = !isCanvas;
    listButton.setAttribute('aria-pressed', String(isList));
    canvasButton.setAttribute('aria-pressed', String(isCanvas));
    if (isList) frameList.render();
    world.append(referenceColumn());

    if (isCanvas) {
      const shown = onlyCurrent ? frames.filter((frame) => frame.id === currentFrame) : frames;
      shown.forEach((frame, index) => {
        const row = el('div', null, 'ic-frame');
        row.style.top = index * 380 + 'px';
        row.append(cameraCard(frame), generationCard(frame));
        const results = el('div', null, 'ic-results');
        resultsFor(frame)
          .reverse()
          .forEach((result, resultIndex) => results.append(resultCard(result, resultIndex > 0)));
        row.append(results);
        world.append(row);
      });
    }
    let offset = 0;
    for (const row of world.querySelectorAll('.ic-frame')) {
      row.style.top = offset + 'px';
      offset += row.offsetHeight + (reviewing ? 240 : 65);
    }
    world.style.height = Math.max(600, offset) + 'px';

    const enabledFrames = L.enabled(frames);
    send.disabled = busy || !enabledFrames.length;
    addCamera.disabled = busy;
    aspect.disabled = busy;
    direction.disabled = busy;
    root.classList.toggle('is-busy', busy);
    header.querySelectorAll('.ic-confirm,.ic-cancel').forEach((node) => node.remove());
    if (busy) {
      const cancel = async () => {
        stopQueue = true;
        if (waitingLook) {
          waitingLook.resolve(null);
          waitingLook = null;
        }
        const running = frames.find((frame) => frame.status === 'running');
        if (running) {
          try {
            await A.cancel(running.task.id);
          } catch (error) {
            showError(error);
          }
        }
      };
      header.append(button('取消生成', cancel, 'ic-cancel'));
    }
    if (isCanvas && reviewing && enabledFrames.some((frame) => frame.status === 'reviewed')) {
      const confirmButton = button('确认出图', confirm, 'ic-confirm ic-primary');
      confirmButton.title = tr('确认后生成图片并消耗账号额度；不能保证像素级不变');
      const editButton = button(
        '修改',
        () => {
          invalidate();
          render();
          direction.focus();
        },
        'ic-confirm'
      );
      header.append(confirmButton, editButton);
    }
    applyTransform();
    requestAnimationFrame(wires);
  }
  function wires() {
    svg.replaceChildren();
    if (innerWidth < 900 || viewMode !== 'canvas') return;
    const shared = sharedReferences();
    const individual = refs.filter((ref) => !shared.includes(ref));
    const { edges } = C.graph(individual, frames, frames.flatMap(resultsFor));
    const canvasBounds = world.getBoundingClientRect();
    if (shared.length) {
      const target = onlyCurrent ? frames.find((frame) => frame.id === currentFrame) : frames[0];
      if (target) edges.unshift({ from: 'shared', to: 'generation:' + target.id, shared: true });
    }
    for (const edge of edges) {
      const source = world.querySelector('[data-node="' + edge.from + '"]');
      const target = world.querySelector('[data-node="' + edge.to + '"]');
      if (!source || !target) continue;
      const sourceBounds = source.getBoundingClientRect();
      const sourceMidY = sourceBounds.top + sourceBounds.height / 2;
      const clip = source.closest('.ic-references');
      if (clip && !edge.shared) {
        const clipBounds = clip.getBoundingClientRect();
        if (sourceMidY < clipBounds.top || sourceMidY > clipBounds.bottom) continue;
      }

      const targetBounds = target.getBoundingClientRect();
      const startY = edge.shared ? sourceBounds.top + 30 : sourceMidY;
      const x1 = (sourceBounds.right - canvasBounds.left) / transform.z;
      const y1 = (startY - canvasBounds.top) / transform.z;
      const x2 = (targetBounds.left - canvasBounds.left) / transform.z;
      const y2 = (targetBounds.top + targetBounds.height / 2 - canvasBounds.top) / transform.z;
      const path = document.createElementNS(svg.namespaceURI, 'path');
      path.setAttribute('d', `M${x1},${y1} C${x1 + 55},${y1} ${x2 - 55},${y2} ${x2},${y2}`);
      if (edge.shared) {
        path.classList.add('ic-shared-wire');
        const label = document.createElementNS(svg.namespaceURI, 'text');
        label.setAttribute('x', x1 + 10);
        label.setAttribute('y', y1 - 10);
        label.textContent = tr('用于全部 {} 帧').replace('{}', frames.length);
        svg.append(label);
      }
      if (edge.reference) {
        path.setAttribute('tabindex', '0');
        path.setAttribute('role', 'button');
        path.setAttribute('aria-label', tr('断开参考图'));
        const disconnect = () => {
          if (busy) return;
          refs.find((ref) => ref.id === edge.reference).connected = false;
          invalidate();
          render();
        };
        path.onclick = disconnect;
        path.onkeydown = (event) => {
          if (event.key === 'Enter' || event.key === 'Delete') disconnect();
        };
      }
      svg.append(path);
    }
  }
  function requestOptions() {
    return {
      ...options,
      excludedLooks: [
        ...new Set([
          ...(options.excludedLooks || []),
          ...refs.filter((r) => r.connected === false && r.look_key).map((r) => r.look_key)
        ])
      ]
    };
  }
  async function initialize(list) {
    for (const f of list) {
      if (f.autoReady && f.snapshot) continue;
      const locked = f.frozen;
      f.frozen = true;
      let t;
      try {
        t = await A.prepare(f, requestOptions());
      } catch (e) {
        f.status = 'failed';
        f.error = e.message;
        continue;
      } finally {
        f.frozen = locked;
      }
      f.task = t;
      f.autoReady = true;
      const prior = refs.slice();
      refs = refs.filter((r) => {
        if (r.manual) return true;
        r.frames = (r.frames || []).filter((id) => id !== f.id);
        return r.frames.length > 0;
      });
      const merged = C.mergeReferences([[f.id, A.references(t)]]);
      for (const r of merged) {
        const old = prior.find((x) => C.referenceKey(x) === C.referenceKey(r));
        if (old) {
          r.connected = old.connected;
          r.id = old.id;
        }
        const existing = refs.find((x) => C.referenceKey(x) === C.referenceKey(r));
        if (existing) existing.frames = [...new Set([...existing.frames, f.id])];
        else refs.push(r);
      }
    }
  }
  async function prepareOnly(frame) {
    await prepare([frame]);
  }
  async function prepare(chosen) {
    if (busy) return;
    const list = Array.isArray(chosen) ? chosen : L.enabled(frames);
    if (!list.length) return;
    busy = true;
    reviewing = false;
    message.textContent = tr('正在准备方案…');
    try {
      for (const f of list)
        if (!f.frozen) {
          f.frozen = true;
          f.pose = C.clone(f.pose);
        }
      render();
      await initialize(list);
      await C.prepareBatch(
        list.filter((f) => f.autoReady),
        async (f) => {
          const t = await A.prepare(f, requestOptions(), C.forFrame(refs, f.id));
          return A.review(t.id, [direction.value, f.direction].filter(Boolean).join('\n'));
        },
        render
      );
      reviewing = true;
      message.textContent = tr(
        frames.some((f) => f.status === 'reviewed')
          ? '请核对后确认出图'
          : '方案未能完成，请查看节点提示'
      );
    } catch (e) {
      showError(e);
    } finally {
      busy = false;
      render();
      if (frames.length > 1) fit();
    }
  }
  async function confirm() {
    if (busy || !reviewing) return;
    const projectId = state.project.id,
      list = L.enabled(frames).filter((f) => f.status === 'reviewed');
    busy = true;
    reviewing = false;
    stopQueue = false;
    for (const f of list) f.status = 'queued';
    render();
    try {
      for (let i = 0; i < list.length; i++) {
        if (stopQueue || state.project.id !== projectId) break;
        const f = list[i];
        try {
          if (i > 0 && options.consistency) {
            f.status = 'preparing';
            render();
            const fresh = await A.prepare(f, requestOptions(), C.forFrame(refs, f.id));
            f.task = await A.review(
              fresh.id,
              [direction.value, f.direction].filter(Boolean).join('\n')
            );
            refs = C.mergeReferences([
              ...frames.filter((x) => x !== f).map((x) => [x.id, C.forFrame(refs, x.id)]),
              [f.id, A.references(f.task)]
            ]);
          }
          if (stopQueue || state.project.id !== projectId) break;
          message.textContent = tr('正在出图') + ' ' + (i + 1) + ' / ' + list.length;
          f.status = 'running';
          render();
          await A.generate(f.task.id, f.task.plan_sha256);
          f.task = await A.wait(f.task.id);
          f.status = f.task.status;
          jobs = jobs.filter((j) => j.id !== f.task.id).concat(f.task);
          render();
          if (i < list.length - 1 && f.task.results?.length && options.consistency) {
            const index = f.task.results.length - 1;
            if (options.batchLook === 'temporary') {
              await A.establish(f.task.id, index);
              options.temporaryLook = { task_id: f.task.id, result_index: index };
              list[i + 1].lookFrom = i + 1;
            } else {
              message.textContent = tr('等待采用或指定设定');
              options.temporaryLook = await new Promise((resolve) => {
                waitingLook = { id: f.task.id, resolve };
                render();
              });
            }
          }
        } catch (e) {
          f.status = 'failed';
          f.error = e.message;
          render();
        }
      }
      message.textContent =
        tr('生成完成') +
        ' ' +
        list.filter((f) => f.status === 'candidate_available').length +
        ' / ' +
        list.length;
    } catch (e) {
      showError(e);
    } finally {
      waitingLook = null;
      busy = false;
      render();
      if (frames.length > 1) fit();
    }
  }
  async function refresh() {
    const data = await A.list();
    jobs = data.jobs;
    versions = data.versions || {};
    averages.textContent = ['quick', 'full']
      .map((k) => {
        const a = jobs
          .flatMap((j) => j.results || [])
          .filter((r) => !r.deleted && r.timing?.kind === k)
          .sort((a, b) => b.created_at - a.created_at)
          .slice(0, 5)
          .map((r) => r.timing);
        return (
          tr(k === 'quick' ? '快速修改平均用时' : '完整流程平均用时') +
          ' ' +
          (a.length
            ? (
                a.reduce(
                  (n, t) => n + t.queue_seconds + t.review_seconds + t.generation_seconds,
                  0
                ) / a.length
              ).toFixed(1) + ' s'
            : '—')
        );
      })
      .join(' · ');
    return data;
  }
  async function restoreReviewed(items, results = false) {
    if (busy) return;
    await refresh();
    const next = items.map((item) => {
      const t = jobs.find((j) => j.id === item.taskId);
      if (
        !t ||
        (!results && (t.status !== 'reviewed' || !t.plan_sha256)) ||
        (results && !t.results?.length)
      )
        throw Error('方案已锁定或正在核对');
      const c = t.camera,
        f = C.freeze(
          {
            position: c.position,
            quaternion: c.quaternion,
            projection_matrix: c.projection_matrix,
            fov: THREE.MathUtils.radToDeg(2 * Math.atan(1 / c.projection_matrix[5]))
          },
          c.time_seconds,
          c.width / c.height,
          item.name || '当前机位',
          item.cameraId || null
        );
      f.task = t;
      f.status = results ? 'candidate_available' : 'reviewed';
      f.autoReady = true;
      return f;
    });
    project = state.project.id;
    cameraThumbnails.clear();
    frames = next;
    pinSession = false;
    viewMode = frames.length > 1 ? 'list' : 'canvas';
    currentFrame = frames[0]?.id;
    refs = C.mergeReferences(frames.map((f) => [f.id, A.references(f.task)]));
    reviewing = !results;
    direction.value = '';
    root.hidden = false;
    document.body.classList.add('image-canvas-open');
    document.getElementById('scene-tools').hidden = true;
    options = {
      ...options,
      strength: frames[0].task.layout_strength || 'strict',
      mode: frames[0].task.plan.workflow === 'keyframe' ? 'keyframe' : frames[0].task.mode,
      base: frames[0].task.base_version,
      controls: frames[0].task.controls,
      editBase: frames[0].task.plan.target_edit_base || ''
    };
    render();
    fit();
  }
  async function reviewedPlans(results = false) {
    await refresh();
    const d = modal(results ? '出图记录' : '已核对方案'),
      chosen = new Set();
    for (const t of jobs.filter((j) => (results ? j.results?.length : j.status === 'reviewed'))) {
      const label = el('label'),
        check = el('input');
      check.type = 'checkbox';
      check.onchange = () => (check.checked ? chosen.add(t.id) : chosen.delete(t.id));
      const img = image(
        A.file(results ? t.results.at(-1).path : t.guide),
        results ? '生成结果' : '当前白模'
      );
      img.style.cssText = 'width:90px;height:60px;object-fit:contain';
      label.append(
        check,
        img,
        el('span', t.camera.time_seconds.toFixed(2) + ' s · ' + t.id.slice(0, 8))
      );
      d.append(label);
    }
    d.append(
      button(results ? '查看结果' : '查看已核对方案', async () => {
        if (!chosen.size) return;
        try {
          await restoreReviewed(
            [...chosen].map((taskId) => ({ taskId })),
            results
          );
          d.close();
        } catch (e) {
          showError(e);
        }
      })
    );
  }
  async function open(input) {
    if (busy) {
      if (project !== state.project?.id) return;
      root.hidden = false;
      document.body.classList.add('image-canvas-open');
      render();
      return;
    }
    if (project !== state.project?.id) {
      project = state.project.id;
      selectedResults.clear();
      refs = [];
      jobs = [];
      frames = [];
      options.temporaryLook = null;
      options.excludedLooks = [];
      seenPins = new Set();
      pinSession = false;
      direction.value = '';
      options.base = state.project.version;
    }
    cameraThumbnails.clear();
    if (input?.length) {
      const old = new Map(frames.map((f) => [f.id, f])),
        rank = new Map(frames.map((f, i) => [f.id, i]));
      frames = input
        .map((f) => {
          const prior = old.get(f.id);
          return prior &&
            prior.time === f.time &&
            JSON.stringify(prior.pose) === JSON.stringify(f.pose)
            ? prior
            : { ...f, isNew: seenPins.size > 0 && !seenPins.has(f.id) };
        })
        .sort((a, b) => (rank.get(a.id) ?? 1e9) - (rank.get(b.id) ?? 1e9));
      pinSession = input.every((f) => !!f.pinId);
      seenPins = new Set(input.map((f) => f.id));
      pinSignature = JSON.stringify([
        window.poohStage?.doc?.image_frames || [],
        window.poohStage?.doc?.cameras || []
      ]);
      refs = refs.filter(
        (r) =>
          r.manual || !r.frames?.length || r.frames.some((id) => frames.some((f) => f.id === id))
      );
      reviewing = false;
    } else if (!busy) {
      pinSession = false;
      frames = [V.current()];
      refs = refs.filter((r) => r.manual);
      reviewing = false;
    }
    viewMode = frames.length > 1 ? 'list' : 'canvas';
    currentFrame = frames[0]?.id;
    root.hidden = false;
    document.body.classList.add('image-canvas-open');
    document.getElementById('scene-tools').hidden = true;
    busy = true;
    render();
    try {
      await refresh();
      render();
      fit();
      message.textContent = tr('正在读取原片和场景…');
      await initialize(frames);
      message.textContent = '';
    } catch (e) {
      showError(e);
    } finally {
      busy = false;
      render();
      fit();
    }
  }
  function close() {
    root.hidden = true;
    document.body.classList.remove('image-canvas-open');
    const owned = !!phoneFrame;
    phoneFrame = null;
    if (owned) window.poohPhone?.controlCanvas?.(false);
  }
  async function storyboard() {
    const d = modal('分镜表'),
      grid = el('div', null, 'ic-storyboard'),
      entries = [];
    for (const f of frames) {
      const list = resultsFor(f),
        result = list.find((r) => r.id === selectedResults.get(f.id)) || list.at(-1);
      if (!result) continue;
      entries.push({ f, ...result });
      const card = el('figure');
      card.append(
        image(A.file(result.r.path), f.name),
        el(
          'figcaption',
          f.name +
            ' · ' +
            f.time.toFixed(2) +
            ' s · ' +
            Math.round(
              f.pose.focal || 36 / (2 * Math.tan(((f.pose.fov || 40) * Math.PI) / 360) * f.aspect)
            ) +
            ' mm'
        )
      );
      if (f.cameraId)
        card.append(
          button('设为镜头封面', async () => {
            poohStage.edit(() => {
              poohStage.doc.image_covers ??= {};
              poohStage.doc.image_covers[f.cameraId] = result.r.path;
            });
            await poohStage.save();
          })
        );
      grid.append(card);
    }
    d.append(
      grid,
      button('导出分镜表 PNG', async () => {
        const c = el('canvas');
        c.width = 480 * Math.min(3, Math.max(1, entries.length));
        c.height = 320 * Math.ceil(entries.length / 3) || 320;
        const ctx = c.getContext('2d');
        ctx.fillStyle = '#18191c';
        ctx.fillRect(0, 0, c.width, c.height);
        for (const [i, e] of entries.entries()) {
          const img = new Image();
          img.src = A.file(e.r.path);
          await img.decode();
          const x = (i % 3) * 480,
            y = Math.floor(i / 3) * 320;
          const scale = Math.min(460 / img.width, 260 / img.height),
            w = img.width * scale,
            h = img.height * scale;
          ctx.drawImage(img, x + 10 + (460 - w) / 2, y + 10 + (260 - h) / 2, w, h);
          ctx.fillStyle = '#ececef';
          ctx.font = '18px ' + getComputedStyle(root).fontFamily;
          await document.fonts.load(ctx.font);
          ctx.fillText(
            e.f.name +
              ' · ' +
              e.f.time.toFixed(2) +
              ' s · ' +
              Math.round(
                e.f.pose.focal || 36 / (2 * Math.tan((e.f.pose.fov * Math.PI) / 360) * e.f.aspect)
              ) +
              ' mm',
            x + 10,
            y + 300
          );
        }
        const link = el('a');
        link.download = 'storyboard.png';
        link.href = c.toDataURL('image/png');
        link.click();
      })
    );
  }
  viewport.onpointerdown = (e) => {
    if (innerWidth < 900 || (!space && e.target !== viewport && e.target !== world)) return;
    drag = { x: e.clientX, y: e.clientY };
    viewport.setPointerCapture(e.pointerId);
  };
  viewport.onpointermove = (e) => {
    if (!drag) return;
    transform.x += e.clientX - drag.x;
    transform.y += e.clientY - drag.y;
    drag = { x: e.clientX, y: e.clientY };
    applyTransform();
  };
  viewport.onpointerup = () => (drag = null);
  viewport.onwheel = (e) => {
    if (innerWidth < 900 || e.target.closest('.ic-references,.ic-results,.ic-camera-list')) return;
    e.preventDefault();
    const r = viewport.getBoundingClientRect(),
      x = e.clientX - r.left,
      y = e.clientY - r.top,
      z = Math.max(0.2, Math.min(2, transform.z * Math.exp(-e.deltaY * 0.001)));
    transform.x = x - ((x - transform.x) * z) / transform.z;
    transform.y = y - ((y - transform.y) * z) / transform.z;
    transform.z = z;
    applyTransform();
  };
  root.ondragover = (e) => e.preventDefault();
  root.ondrop = async (e) => {
    if (!e.dataTransfer.files.length || busy) return;
    e.preventDefault();
    for (const file of e.dataTransfer.files) {
      if (!file.type.startsWith('image/') || file.size > 10000000) continue;
      const src = await readFile(file);
      refs.push({
        id: C.id(),
        manual: true,
        purpose: 'style',
        source: { upload: src, name: file.name },
        src,
        name: file.name,
        frames: [],
        connected: true
      });
    }
    invalidate();
    render();
  };
  window.addEventListener(
    'keydown',
    (e) => {
      if (!active() || document.querySelector('dialog[open]')) return;
      if (e.key === 'Escape') {
        e.stopImmediatePropagation();
        close();
        return;
      }
      if (e.target.matches('input,textarea,select')) return;
      if (viewMode === 'list' && frameList.key(e)) return;
      if (e.key.toLowerCase() === 'k') e.stopImmediatePropagation();
      if (e.code === 'Space') {
        e.preventDefault();
        e.stopImmediatePropagation();
        space = true;
      }
      if (e.key === 'Delete' && selected) {
        e.preventDefault();
        e.stopImmediatePropagation();
        removeRef(selected);
      }
    },
    true
  );
  window.addEventListener('keyup', (e) => {
    if (e.code === 'Space') space = false;
  });
  window.addEventListener('resize', () => {
    const confirmButton = header.querySelector('.ic-confirm.ic-primary');
    if (confirmButton) confirmButton.title = tr('确认后生成图片并消耗账号额度；不能保证像素级不变');
    applyTransform();
    requestAnimationFrame(wires);
  });
  setInterval(() => {
    if (active() && !busy) syncPins().catch(showError);
  }, 500);
  setInterval(() => {
    if (!active() || busy) return;
    if (phoneFrame) {
      const f = frames.find((f) => f.id === phoneFrame),
        p = poohPhone.info().pose;
      if (f && !f.frozen && p) {
        f.pose = C.clone(p);
        const canvas = world.querySelector('[data-node="camera:' + f.id + '"] canvas');
        if (canvas) V.render(f, canvas);
      }
    }
  }, 120);
  window.addEventListener('pooh-image-adopted', (e) => {
    const { task, index } = e.detail;
    for (const f of frames)
      if (sameCamera(task.camera, f)) selectedResults.set(f.id, task.id + ':' + index);
  });
  window.poohImageCanvas = {
    open,
    restoreReviewed,
    openResults: (items) => restoreReviewed(items, true),
    active,
    close,
    prepare,
    confirm,
    storyboard,
    frames: () => frames,
    references: () => refs,
    panning: () => space,
    phoneSnapshot(p) {
      const f = frames.find((f) => f.id === phoneFrame);
      if (!active() || !f) return false;
      f.pose = C.clone(p);
      f.frozen = true;
      f.snapshot = null;
      phoneFrame = null;
      invalidate();
      render();
      return true;
    }
  };
})();
