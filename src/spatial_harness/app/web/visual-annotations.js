/* Full-frame visual feedback. Drafts never alter project reference images. */
(() => {
  const copy = (x) => JSON.parse(JSON.stringify(x));
  function shape(kind, a, b, note = '') {
    if (
      !['box', 'arrow'].includes(kind) ||
      ![...a, ...b].every((n) => Number.isFinite(n) && n >= 0 && n <= 1) ||
      a.length !== 2 ||
      b.length !== 2
    )
      throw Error('标注坐标无效');
    if (Math.hypot(a[0] - b[0], a[1] - b[1]) < 0.008) throw Error('请拖动以画出标注');
    return { kind, start: [...a], end: [...b], note: note.slice(0, 2000) };
  }
  function move(item, dx, dy) {
    const p = copy(item);
    dx = Math.max(
      -Math.min(...[p.start[0], p.end[0]]),
      Math.min(dx, 1 - Math.max(p.start[0], p.end[0]))
    );
    dy = Math.max(
      -Math.min(p.start[1], p.end[1]),
      Math.min(dy, 1 - Math.max(p.start[1], p.end[1]))
    );
    p.start = [p.start[0] + dx, p.start[1] + dy];
    p.end = [p.end[0] + dx, p.end[1] + dy];
    return p;
  }
  globalThis.PoohAnnotationMath = { shape, move };
  if (typeof document === 'undefined') return;
  const drafts = new Map(),
    key = () => (state.project ? `${state.project.id}:${state.project.version}` : null);
  let draft = null,
    openedKey = null,
    source = 'scene',
    selected = -1,
    tool = 'box',
    drag = null,
    loadSerial = 0;
  const style = document.createElement('style');
  style.textContent = `
 #pooh-annotation-dialog{width:min(1120px,94vw);max-width:94vw;max-height:92vh;padding:20px;border:1px solid #cdd0d5;border-radius:20px;background:#f7f7f5;color:#23252a;z-index:20000}
 #pooh-annotation-dialog::backdrop{background:#1119}#pooh-annotation-dialog button,#pooh-annotation-dialog select,#pooh-annotation-dialog textarea{color:#23252a;background:white;border:1px solid #ccc;border-radius:9px;padding:9px;font:inherit}
 .pa-tools{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:12px}.pa-work{display:grid;grid-template-columns:minmax(0,1fr) 250px;gap:16px}.pa-image{position:relative;align-self:start;background:#e8e9eb}.pa-image canvas{display:block;width:auto;max-width:100%;max-height:60vh;height:auto;touch-action:none;cursor:crosshair}.pa-list{max-height:26vh;overflow:auto}.pa-list button{display:block;width:100%;margin:4px 0;text-align:left}.pa-note{width:100%;box-sizing:border-box;min-height:110px}.pa-muted{font-size:12px;color:#606570}.pa-footer{display:flex;justify-content:space-between;gap:10px;margin-top:14px}#pooh-annotation-dialog [aria-pressed=true]{border-color:#7765d9;background:#eee9ff}#pooh-annotation-launch{white-space:nowrap}
 @media(max-width:700px){.pa-work{grid-template-columns:1fr}.pa-list{max-height:14vh}}`;
  document.head.append(style);
  const modal = document.createElement('dialog');
  modal.id = 'pooh-annotation-dialog';
  modal.innerHTML = `<div class="pa-tools"><strong>画面批注</strong><select aria-label="选择完整画面" id="pa-source"></select><button data-tool="box">框选</button><button data-tool="arrow">箭头</button><button data-tool="move">移动标注</button></div><div class="pa-work"><div class="pa-image"><canvas id="pa-canvas"></canvas></div><aside><p class="pa-muted">原图不会裁剪。箭头尖端指向要修改的位置。选择编号后填写说明，可继续画多处。</p><div class="pa-list" id="pa-list"></div><textarea class="pa-note" id="pa-note" maxlength="2000" aria-label="当前标注说明" placeholder="这处需要怎样修改？"></textarea><button id="pa-remove">删除选中标注</button><p class="pa-muted" id="pa-status" role="status"></p></aside></div><div class="pa-footer"><button id="pa-cancel">取消本次编辑</button><button id="pa-confirm">确认标注，附到下一次生成</button></div>`;
  document.body.append(modal);
  modal.addEventListener('keydown', (e) => e.stopPropagation());
  const canvas = $('pa-canvas'),
    g = canvas.getContext('2d'),
    select = $('pa-source'),
    note = $('pa-note');
  const launch = button('批注', () => open().catch((e) => toast(e.message)));
  launch.id = 'pooh-annotation-launch';
  launch.title = '在完整画面上框选或画箭头，附上修改说明';
  $('clear-mark').parentElement.append(launch);
  const attached = el('section', 'pa-attached');
  attached.id = 'pooh-attached-annotations';
  attached.hidden = true;
  attached.setAttribute('aria-label', '本次生成附加的批注');
  const attachedHead = el('div', 'pa-attached-head'),
    attachedCount = el('strong', ''),
    attachedRows = el('ol', 'pa-attached-rows');
  attachedCount.setAttribute('aria-live', 'polite');
  const editAttached = button('查看／编辑', () => open()),
    clearAttached = button('移除全部', () => window.poohAnnotations.clear());
  editAttached.type = 'button';
  clearAttached.type = 'button';
  attachedHead.append(attachedCount, editAttached, clearAttached);
  attached.append(attachedHead, attachedRows);
  $('instruction').insertAdjacentElement('afterend', attached);
  function refreshAttached() {
    const saved = drafts.get(key()),
      items = saved?.items || [];
    const label = items.length ? `批注 · ${items.length}` : '批注';
    // The icon-only toolbar keeps its icon; the count goes in the icon and the name in the tooltip.
    if (launch.classList.contains('tool-icon')) {
      launch.title = label;
      launch.setAttribute('aria-label', label);
      let badge = launch.querySelector('.tool-badge');
      if (!badge) {
        badge = document.createElement('b');
        badge.className = 'tool-badge';
        launch.append(badge);
      }
      badge.textContent = items.length || '';
      badge.hidden = !items.length;
    } else launch.textContent = label;
    attached.hidden = !items.length;
    attachedCount.textContent = `已附加 ${items.length} 条批注`;
    attachedRows.replaceChildren();
    items.forEach((item) => {
      const frame = saved.frames[item.source];
      const row = el(
        'li',
        '',
        `${item.source === 'scene' ? '3D 画面' : frame?.name || '原图'} · ${item.note || '已标记位置，未填写说明'}`
      );
      row.title = row.textContent;
      attachedRows.append(row);
    });
    window.poohInlineAnnotations?.refresh();
  }

  const image = () => draft?.frames[source];
  const current = () => draft?.items.filter((x) => x.source === source) || [];
  function paint(context, item, w, h, label) {
    const a = [item.start[0] * w, item.start[1] * h],
      b = [item.end[0] * w, item.end[1] * h];
    context.strokeStyle = '#f04452';
    context.fillStyle = '#f04452';
    context.lineWidth = Math.max(2, w / 400);
    context.beginPath();
    if (item.kind === 'box')
      context.rect(
        Math.min(a[0], b[0]),
        Math.min(a[1], b[1]),
        Math.abs(a[0] - b[0]),
        Math.abs(a[1] - b[1])
      );
    else {
      context.moveTo(...a);
      context.lineTo(...b);
      const angle = Math.atan2(b[1] - a[1], b[0] - a[0]),
        s = Math.max(12, w / 50);
      context.moveTo(b[0] - s * Math.cos(angle - 0.45), b[1] - s * Math.sin(angle - 0.45));
      context.lineTo(...b);
      context.lineTo(b[0] - s * Math.cos(angle + 0.45), b[1] - s * Math.sin(angle + 0.45));
    }
    context.stroke();
    context.font = `bold ${Math.max(15, w / 45)}px sans-serif`;
    context.fillText(label, Math.min(w - 25, Math.max(3, a[0] + 5)), Math.max(22, a[1] - 5));
  }
  function render() {
    const frame = image();
    if (!frame?.img) return;
    canvas.width = frame.img.naturalWidth;
    canvas.height = frame.img.naturalHeight;
    g.drawImage(frame.img, 0, 0);
    draft.items.forEach((x, i) => {
      if (x.source === source) paint(g, x, canvas.width, canvas.height, String(i + 1));
    });
    if (drag?.preview) paint(g, drag.preview, canvas.width, canvas.height, '+');
    $('pa-list').replaceChildren();
    draft.items.forEach((x, i) => {
      const b = button(
        `${i + 1}. ${x.source === 'scene' ? '3D' : draft.frames[x.source]?.name || '原图'} · ${x.note || '未填写说明'}`,
        () => {
          selected = i;
          source = x.source;
          select.value = source;
          note.value = x.note;
          render();
        }
      );
      b.setAttribute('aria-pressed', String(i === selected));
      $('pa-list').append(b);
    });
    note.disabled = selected < 0;
    note.value = draft.items[selected]?.note || '';
    $('pa-status').textContent = `已标注 ${draft.items.length}/12 处 · 完整画面与原图一同提交`;
    modal
      .querySelectorAll('[data-tool]')
      .forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.tool === tool)));
  }
  async function decode(url) {
    const img = new Image();
    img.src = url;
    await img.decode();
    return img;
  }
  async function open(referenceId = null) {
    if (!state.project || state.preview) throw Error('请先打开已保存的项目');
    window.spatialSceneAnimation?.pause();
    openedKey = key();
    const old = drafts.get(openedKey);
    draft = old
      ? { ...old, items: copy(old.items), frames: { ...old.frames } }
      : {
          project_id: state.project.id,
          version: state.project.version,
          camera: cameraRecord(),
          frames: { scene: { name: '当前完整 3D 画面', img: await decode(screenshot()) } },
          items: []
        };
    if (key() !== openedKey) throw Error('项目已变化，请重新打开批注');
    source = 'scene';
    selected = -1;
    select.replaceChildren();
    select.add(new Option('完整 3D 画面', 'scene'));
    for (const r of state.project.references || []) select.add(new Option(r.name || r.id, r.id));
    render();
    modal.showModal();
    if (referenceId) {
      select.value = referenceId;
      await select.onchange();
    }
  }
  select.onchange = async () => {
    const wanted = select.value,
      serial = ++loadSerial;
    try {
      if (!draft.frames[wanted]) {
        if (Object.keys(draft.frames).length >= 5)
          throw Error('每次最多标注 4 张原图；可确认后分次修改');
        const r = state.project.references.find((x) => x.id === wanted);
        const img = await decode(assetURL(r.path));
        if (serial !== loadSerial || key() !== openedKey) return;
        draft.frames[wanted] = { name: r.name || r.id, path: r.path, img };
      }
      source = wanted;
      selected = -1;
      render();
    } catch (e) {
      select.value = source;
      toast(e.message);
    }
  };
  modal.querySelectorAll('[data-tool]').forEach(
    (b) =>
      (b.onclick = () => {
        tool = b.dataset.tool;
        render();
      })
  );
  const xy = (e) => {
    const r = canvas.getBoundingClientRect();
    return [
      Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)),
      Math.max(0, Math.min(1, (e.clientY - r.top) / r.height))
    ];
  };
  canvas.onpointerdown = (e) => {
    if (e.button !== 0) return;
    const p = xy(e);
    if (tool === 'move') {
      if (selected < 0 || draft.items[selected].source !== source) {
        toast('先在右侧选中一个标注');
        return;
      }
      drag = { start: p, original: copy(draft.items[selected]) };
    } else drag = { start: p };
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = (e) => {
    if (!drag) return;
    const p = xy(e);
    if (tool === 'move')
      draft.items[selected] = move(drag.original, p[0] - drag.start[0], p[1] - drag.start[1]);
    else {
      try {
        drag.preview = shape(tool, drag.start, p);
      } catch {
        drag.preview = null;
      }
    }
    render();
  };
  canvas.onpointerup = () => {
    if (!drag) return;
    if (drag.preview) {
      if (draft.items.length >= 12) toast('每次最多 12 处标注');
      else {
        draft.items.push({ ...drag.preview, source });
        selected = draft.items.length - 1;
      }
    }
    drag = null;
    render();
  };
  canvas.onpointercancel = () => {
    if (drag?.original) draft.items[selected] = drag.original;
    drag = null;
    render();
  };
  note.oninput = () => {
    if (selected >= 0) draft.items[selected].note = note.value;
  };
  $('pa-remove').onclick = () => {
    if (selected >= 0) draft.items.splice(selected, 1);
    selected = -1;
    render();
  };
  $('pa-cancel').onclick = () => modal.close();
  $('pa-confirm').onclick = () => {
    if (key() !== openedKey) {
      toast('项目版本已变化，请重新标注');
      modal.close();
      return;
    }
    drafts.set(openedKey, draft);
    modal.close();
    refreshAttached();
    toast('标注已确认。输入整体要求后点击生成；此时尚未调用模型。');
  };
  async function attach(payload) {
    if (window.poohInlineAnnotations?.isPending()) throw Error('批注画面正在保存，请稍后再生成');
    const saved = drafts.get(key());
    if (!saved?.items.length) return payload;
    if (payload.version !== saved.version) throw Error('批注版本已变化，请重新标注');
    const ids = [...new Set(saved.items.filter((x) => x.source !== 'scene').map((x) => x.source))];
    if (ids.some((id) => !state.project.references.some((r) => r.id === id)))
      throw Error('批注原图已不存在，请重新标注');
    const sources = ['scene', ...ids],
      out = document.createElement('canvas');
    out.width = 1400;
    const heights = sources.map((id) => {
      const im = saved.frames[id].img;
      return Math.round((1400 * im.naturalHeight) / im.naturalWidth) + 44;
    });
    out.height = heights.reduce((a, b) => a + b, 0);
    if (out.height > 14000) throw Error('画面过长，请减少本次参考图片');
    const c = out.getContext('2d');
    c.fillStyle = '#fff';
    c.fillRect(0, 0, out.width, out.height);
    let y = 0;
    sources.forEach((id, n) => {
      const frame = saved.frames[id],
        h = heights[n] - 44;
      c.fillStyle = '#222';
      c.font = '22px sans-serif';
      c.fillText(id === 'scene' ? '3D VIEW — full frame' : `SOURCE ${id} — full image`, 12, y + 29);
      c.save();
      c.translate(0, y + 44);
      c.drawImage(frame.img, 0, 0, 1400, h);
      saved.items.forEach((item, i) => {
        if (item.source === id) paint(c, item, 1400, h, String(i + 1));
      });
      c.restore();
      y += heights[n];
    });
    payload.screenshot = out.toDataURL('image/png');
    if (payload.screenshot.length > 6600000)
      throw Error('批注完整画面超过大小限制，请减少本次图片数量');
    payload.mark.visual_annotations = {
      schema_version: 1,
      project_id: saved.project_id,
      version: saved.version,
      coordinate_system: 'normalized full image xy; arrow END is target; boxes span start/end',
      camera: saved.camera,
      items: saved.items.map((x, i) => ({
        ...copy(x),
        id: i + 1,
        reference_id: x.source === 'scene' ? null : x.source
      })),
      frames: sources.map((id) => ({
        source: id,
        reference_id: id === 'scene' ? null : id,
        path: saved.frames[id].path || null,
        width: saved.frames[id].img.naturalWidth,
        height: saved.frames[id].img.naturalHeight
      }))
    };
    payload.reference_ids = [...new Set([...ids, ...payload.reference_ids])];
    payload.instruction +=
      '\n本次包含已确认的多处视觉批注。先读取 evidence/feedback.json 的 mark.visual_annotations，再查看 evidence/marked.png（完整 3D 画面及完整原图的带编号对照）。逐条按编号与 note 处理；箭头 end 是目标。原图沿用当前项目，不要要求用户重新上传；从 evidence/reference-catalog.json 查找 reference_id，先查看完整原图，再按需放大局部。标注的相机/时间以 visual_annotations.camera 为准，可能与提交时当前视图不同。屏幕标注不是已验证的 3D 命中点，不得捏造深度；结合完整上下文确定对象，有歧义时明确报告。逐项报告修改或未解决原因。' +
      (saved.items.some((x) => x.for_selection)
        ? '带 for_selection 的批注是用户为 3D 选区找到的原图依据：这些 3D 部分做得不对，按批注框出的原图区域修复 for_selection 里的物体（若有涂抹三角面，以 evidence/painted-faces.json 为准限定范围），保持选区以外不变；note 为空时，以原图该区域的形状、比例和结构为准。'
        : '');
    return payload;
  }
  async function openSource() {
    if (!state.project || state.preview || state.busy) throw Error('请先返回当前项目，再添加批注');
    const captured = window.spatialSceneAnimation?.captureSource();
    const ref = await resolveSource(captured, key());
    await open(ref.id);
  }
  async function resolveSource(captured, k) {
    if (key() !== k) throw Error('项目已变化，请重新批注');
    const pid = state.project.id;
    if (!captured) throw Error('输入画面尚未就绪');
    window.spatialSourceDetails?.cancel();
    window.poohObjectPrompts?.cancel();
    let ref = captured.reference;
    if (!ref) {
      const video = (state.project.videos || []).find((v) => v.path === captured.path);
      if (!video) throw Error('没有找到对应的原视频');
      ref = (state.project.references || []).find(
        (r) =>
          r.source_video?.id === video.id &&
          Math.abs(r.source_video.time_seconds - captured.time) < 0.0001
      );
      if (!ref) {
        const frame = document.createElement('canvas');
        frame.width = captured.frozenFrame?.width || captured.video.videoWidth;
        frame.height = captured.frozenFrame?.height || captured.video.videoHeight;
        frame.getContext('2d').drawImage(captured.frozenFrame || captured.video, 0, 0);
        const blob = await new Promise((resolve) => frame.toBlob(resolve, 'image/jpeg', 0.94));
        if (!blob) throw Error('无法读取完整视频帧');
        if (key() !== k) throw Error('项目已切换，请重新打开批注');
        ref = await api(`/api/projects/${pid}/references`, {
          method: 'POST',
          headers: {
            'x-filename': encodeURIComponent(`完整画面批注 @ ${captured.time.toFixed(3)}s.jpg`),
            'x-video-id': video.id,
            'x-video-time': String(captured.time),
            'x-video-time-basis': captured.basis
          },
          body: blob
        });
        if (key() !== k) throw Error('项目已切换，原视频帧已保存至原项目');
        state.project.references.push(ref);
        renderReferences(ref.id);
      }
    }
    return ref;
  }
  window.poohAnnotations = {
    open,
    openSource,
    attach,
    refresh: refreshAttached,
    clear() {
      drafts.delete(key());
      refreshAttached();
    }
  };
  // Direct annotation on the source comparison. The modal remains available for 3D/multi-image review.
  const host = $('source-video-comparison');
  if (!host) return;
  const inlineStyle = document.createElement('style');
  inlineStyle.textContent = `
 .pi-tools,.pi-canvas,.pi-note{display:none}
 .source-open .pi-tools{display:flex;position:absolute;right:0;bottom:calc(100% + 6px);gap:4px;align-items:center;z-index:20;background:#fff;border:1px solid #e5e3e9;border-radius:10px;padding:3px;box-shadow:0 3px 10px #20203008}
 .source-open #source-video-comparison>.source-detail-video-button,.source-open #source-video-comparison>.object-prompt-start{display:none}
 .studio .pi-tools button,.studio .pi-note button{background:white;border:0;color:#5c5965;border-radius:7px;padding:6px 9px;font-size:12px;cursor:pointer}
 .studio .pi-tools button[aria-pressed=true],.studio .pi-note button[aria-pressed=true]{background:#eee9fb;color:#7057c8}
 .source-open .pi-canvas{display:block;position:absolute;z-index:12;touch-action:none;cursor:crosshair}
 .source-open .pi-note:not([hidden]){display:block;position:absolute;left:8px;right:8px;top:8px;z-index:21;background:#fffffff5;border:1px solid #e1ddeb;border-radius:12px;padding:10px;box-shadow:0 5px 20px #0001}
 .pi-note-head{display:flex;gap:4px;align-items:center;flex-wrap:wrap}.pi-note-head strong{margin-right:auto;font-size:12px;color:#635b76}
 .studio .pi-note textarea{width:100%;box-sizing:border-box;resize:vertical;min-height:44px;max-height:100px;margin-top:6px;padding:8px;background:#fff;border:1px solid #e5e3e9;border-radius:8px;color:#252525;font:inherit;font-size:13px}
 .pi-note small{display:block;color:#777;font-size:11px;margin-top:5px}
 `;
  document.head.append(inlineStyle);
  const inlineCanvas = el('canvas', 'pi-canvas'),
    ink = inlineCanvas.getContext('2d'),
    bar = el('div', 'pi-tools');
  bar.setAttribute('aria-label', '原图批注');
  const editor = el('div', 'pi-note');
  editor.hidden = true;
  const editHead = el('div', 'pi-note-head'),
    editTitle = el('strong', ''),
    numbers = el('span', ''),
    editNote = el('textarea', '');
  editNote.placeholder = '这里需要怎么改？';
  editNote.maxLength = 2000;
  editNote.setAttribute('aria-label', '原图批注说明');
  const remove = button('删除', () => {
    const saved = drafts.get(key());
    if (!saved || !activeItem) return;
    saved.items = saved.items.filter((x) => x !== activeItem);
    activeItem = null;
    editor.hidden = true;
    refreshAttached();
  });
  const done = button('收起', () => {
    editor.hidden = true;
    editNote.blur();
  });
  remove.type = done.type = 'button';
  editHead.append(editTitle, numbers, remove, done);
  const editorHint = el('small', '', '已附到修改要求 · 完整原图一同提交');
  editor.append(editHead, editNote, editorHint);
  host.append(bar, inlineCanvas, editor);
  let inlineTool = 'box',
    stroke = null,
    pending = false,
    activeItem = null,
    shownKey = null;
  const tools = [];
  for (const [mode, label] of [
    ['box', '框参考'],
    ['arrow', '箭头'],
    ['browse', '浏览']
  ]) {
    const b = button(label, () => {
      inlineTool = mode;
      stroke = null;
      window.poohObjectPrompts?.cancel();
      window.spatialSourceDetails?.cancel();
      refreshInline();
    });
    b.type = 'button';
    tools.push([b, mode]);
    bar.append(b);
  }
  const locate = button('定位', () => {
    inlineTool = 'browse';
    refreshInline();
    host.querySelector('.object-prompt-start')?.click();
  });
  locate.type = 'button';
  locate.title = '点原图上的东西，在 3D 里找到它（需要原图机位）';
  bar.append(locate);
  for (const [b, mode] of [
    [tools[0][0], 'box'],
    [tools[1][0], 'arrow']
  ])
    b.title =
      mode === 'box'
        ? '框出原图上对应的地方，模型会参考这里修右边选中的部分'
        : '从一处指向另一处，比如“延伸到这里”';
  function media() {
    const img = $('source-comparison-image');
    return img && !img.hidden ? img : host.querySelector('video');
  }
  function matching(item) {
    const ref = (state.project?.references || []).find((r) => r.id === item.source);
    const m = media();
    if (!m || !ref) return false;
    if (m.tagName === 'IMG') return ref.id === $('source-comparison-select').value;
    const v = (state.project.videos || []).find((v) => v.id === ref.source_video?.id);
    return (
      !!v &&
      m.src === new URL(assetURL(v.path), location.href).href &&
      Math.abs(ref.source_video.time_seconds - m.currentTime) < 0.025 &&
      !m.seeking
    );
  }
  function currentItems() {
    return (drafts.get(key())?.items || []).filter(matching);
  }
  function refreshInline() {
    if (shownKey !== key()) {
      shownKey = key();
      activeItem = null;
      editor.hidden = true;
      stroke = null;
    }
    tools.forEach(([b, mode]) => b.setAttribute('aria-pressed', String(mode === inlineTool)));
    const shownRef =
      (state.project?.references || []).find(
        (r) => r.id === $('source-comparison-select')?.value
      ) || (state.project?.references || [])[0];
    const calibrated = !!(
      shownRef?.calibration?.world_to_camera ||
      window.spatialSceneAnimation?.cameraEvidence?.().length
    );
    locate.hidden = !calibrated;
    host
      .querySelector('.source-pick-status')
      ?.toggleAttribute('hidden', !calibrated || inlineTool !== 'browse');
    const hint = host.querySelector(':scope>small');
    if (hint) {
      const sel = selectionLink(),
        text =
          inlineTool === 'arrow'
            ? '从一处拖到另一处，比如“延伸到这里”'
            : inlineTool === 'browse'
              ? calibrated
                ? '点原图上的东西，在 3D 里找到它'
                : '只看原图'
              : sel
                ? '在原图上框出「' +
                  sel.objects[0].name +
                  (sel.objects.length > 1 ? ' 等' : '') +
                  '」对应的地方，模型会参考这里修'
                : '先在右边选出做得不好的部分，再在原图上框出对应的地方';
      if (hint.textContent !== text) hint.textContent = text;
    }
    inlineCanvas.style.pointerEvents = inlineTool === 'browse' || pending ? 'none' : 'auto';
    const m = media(),
      w = m?.naturalWidth || m?.videoWidth,
      h = m?.naturalHeight || m?.videoHeight;
    if (!m || !w || !h) {
      inlineCanvas.style.visibility = 'hidden';
      return;
    }
    const rect = m.getBoundingClientRect(),
      outer = host.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    inlineCanvas.style.visibility = 'visible';
    const ratio = Math.min(rect.width / w, rect.height / h),
      width = w * ratio,
      height = h * ratio;
    Object.assign(inlineCanvas.style, {
      left: rect.left - outer.left + (rect.width - width) / 2 + 'px',
      top: rect.top - outer.top + (rect.height - height) / 2 + 'px',
      width: width + 'px',
      height: height + 'px'
    });
    inlineCanvas.width = Math.max(1, Math.round(width * devicePixelRatio));
    inlineCanvas.height = Math.max(1, Math.round(height * devicePixelRatio));
    const saved = drafts.get(key()),
      items = currentItems();
    items.forEach((x) =>
      paint(ink, x, inlineCanvas.width, inlineCanvas.height, String(saved.items.indexOf(x) + 1))
    );
    if (stroke?.preview) paint(ink, stroke.preview, inlineCanvas.width, inlineCanvas.height, '+');
    if (activeItem && !items.includes(activeItem)) {
      activeItem = null;
      editor.hidden = true;
    }
    numbers.replaceChildren();
    items.forEach((x) => {
      const index = saved.items.indexOf(x) + 1,
        b = button(String(index), () => edit(x));
      b.type = 'button';
      b.setAttribute('aria-pressed', String(x === activeItem));
      numbers.append(b);
    });
    if (activeItem) editTitle.textContent = '批注 ' + (saved.items.indexOf(activeItem) + 1);
  }
  // What is selected in 3D right now: a box drawn on the photo becomes the reference for it.
  function selectionLink() {
    const m = state.mark;
    if (!m || m.mode === 'none' || !(m.objects || []).length) return null;
    return {
      objects: m.objects.slice(0, 8).map((o) => ({ id: o.id, name: o.name })),
      surface: m.shape === 'surface',
      shape: m.shape || m.mode
    };
  }
  function linkText(item) {
    const n = item.for_selection?.objects?.map((o) => o.name).filter(Boolean) || [];
    return n.length
      ? '参考它修：' + n.slice(0, 2).join('、') + (n.length > 2 ? ` 等 ${n.length} 个` : '')
      : '';
  }
  function edit(item) {
    activeItem = item;
    editor.hidden = false;
    editNote.value = item.note || '';
    editNote.placeholder = item.for_selection
      ? '哪里不对？比如“栏杆应该是这样的圆木”（可不填）'
      : '这里需要怎么改？';
    editorHint.textContent = item.for_selection
      ? linkText(item) + ' · 提交时一起发送'
      : '已附到修改要求 · 完整原图一同提交';
    refreshInline();
    editNote.focus({ preventScroll: true });
  }
  editNote.oninput = () => {
    if (activeItem) {
      activeItem.note = editNote.value.slice(0, 2000);
      refreshAttached();
    }
  };
  editor.addEventListener('keydown', (e) => e.stopPropagation());
  const coords = (e) => {
    const r = inlineCanvas.getBoundingClientRect();
    return [
      Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)),
      Math.max(0, Math.min(1, (e.clientY - r.top) / r.height))
    ];
  };
  inlineCanvas.onpointerdown = (e) => {
    if (e.button !== 0 || pending || inlineTool === 'browse') return;
    e.preventDefault();
    e.stopPropagation();
    try {
      if (!state.project || state.preview || state.busy)
        throw Error('请先返回当前项目，再添加批注');
      if (window.poohSurfaceBrush?.painted?.()) window.poohSurfaceBrush.finish(); // a box on the photo refers to what was just painted
      const captured = window.spatialSceneAnimation.captureSource();
      window.spatialSourceDetails?.cancel();
      window.poohObjectPrompts?.cancel();
      if (captured.video) {
        const frozen = document.createElement('canvas');
        frozen.width = captured.video.videoWidth;
        frozen.height = captured.video.videoHeight;
        frozen.getContext('2d').drawImage(captured.video, 0, 0);
        captured.frozenFrame = frozen;
      }
      stroke = {
        start: coords(e),
        captured,
        key: key(),
        camera: cameraRecord(),
        scene: screenshot()
      };
      inlineCanvas.setPointerCapture(e.pointerId);
      editor.hidden = true;
    } catch (err) {
      toast(err.message);
    }
  };
  inlineCanvas.onpointermove = (e) => {
    if (!stroke) return;
    e.preventDefault();
    e.stopPropagation();
    try {
      stroke.preview = shape(inlineTool, stroke.start, coords(e));
    } catch {
      stroke.preview = null;
    }
    refreshInline();
  };
  inlineCanvas.onpointercancel = () => {
    stroke = null;
    refreshInline();
  };
  inlineCanvas.onpointerup = async (e) => {
    if (!stroke) return;
    e.preventDefault();
    e.stopPropagation();
    const d = stroke;
    stroke = null;
    if (!d.preview) {
      const p = coords(e),
        item = currentItems().find((x) => Math.hypot(x.start[0] - p[0], x.start[1] - p[1]) < 0.06);
      if (item) edit(item);
      refreshInline();
      return;
    }
    pending = true;
    refreshInline();
    try {
      if ((drafts.get(d.key)?.items.length || 0) >= 12)
        throw Error('每次最多 12 处批注，请先提交这一组');
      const ref = await resolveSource(d.captured, d.key);
      if (key() !== d.key) throw Error('项目已变化，请重新批注');
      let saved = drafts.get(d.key);
      if (!saved)
        saved = {
          project_id: state.project.id,
          version: state.project.version,
          camera: d.camera,
          frames: { scene: { name: '当前完整 3D 画面', img: await decode(d.scene) } },
          items: []
        };
      if (!saved.frames[ref.id]) {
        if (Object.keys(saved.frames).length >= 5) throw Error('每次最多批注 4 张原图');
        saved.frames[ref.id] = {
          name: ref.name || ref.id,
          path: ref.path,
          img: await decode(assetURL(ref.path))
        };
      }
      if (key() !== d.key) throw Error('项目已变化，请重新批注');
      const item = { ...d.preview, source: ref.id };
      const sel = selectionLink();
      if (sel) item.for_selection = sel;
      saved.items.push(item);
      drafts.set(d.key, saved);
      refreshAttached();
      refreshInline();
    } catch (err) {
      toast(err.message);
    } finally {
      pending = false;
      refreshInline();
    }
  };
  $('source-comparison-select').addEventListener('change', () => {
    stroke = null;
    editor.hidden = true;
    refreshInline();
  });
  $('source-comparison-image').addEventListener('load', refreshInline);
  const video = host.querySelector('video');
  for (const event of ['loadeddata', 'seeked', 'timeupdate', 'play', 'seeking'])
    video.addEventListener(event, () => {
      if (event === 'play' || event === 'seeking') {
        stroke = null;
        editor.hidden = true;
      }
      refreshInline();
    });
  new ResizeObserver(refreshInline).observe(host);
  new MutationObserver(refreshInline).observe(document.body, {
    attributes: true,
    attributeFilter: ['class']
  });
  // Photo references that belong to the current 3D selection (shown in the prompt next to the selection).
  function linked() {
    const ids = new Set((state.mark?.objects || []).map((o) => o.id));
    if (!ids.size) return [];
    const saved = drafts.get(key());
    return (saved?.items || [])
      .map((x, i) => ({ item: x, index: i + 1 }))
      .filter(({ item }) => item.for_selection?.objects?.some((o) => ids.has(o.id)));
  }
  const baseUpdateMark = updateMark;
  updateMark = function () {
    const r = baseUpdateMark.apply(this, arguments);
    refreshInline();
    return r;
  };
  window.poohInlineAnnotations = {
    refresh: refreshInline,
    isPending: () => pending || !!stroke,
    linked: () => linked().map((x) => x.index),
    setTool(mode) {
      inlineTool = mode;
      refreshInline();
    }
  };
  refreshInline();
})();
