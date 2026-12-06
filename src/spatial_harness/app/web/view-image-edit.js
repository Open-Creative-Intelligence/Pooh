/* Mask editing reuses frozen task evidence; every submission creates a retained version. */
'use strict';
window.poohImageEdit = (() => {
  const tr = (s) => window.poohI18n?.t(s) || s,
    A = () => poohImageCanvasAPI,
    C = () => PoohImageEditCore;
  const el = (tag, text, cls) => {
    const n = document.createElement(tag);
    if (text) n.textContent = tr(text);
    if (cls) n.className = cls;
    return n;
  };
  const button = (label, fn) => {
    const b = el('button', label);
    b.type = 'button';
    b.onclick = fn;
    return b;
  };
  const canvas = (w, h) => {
    const c = el('canvas');
    c.width = w;
    c.height = h;
    return c;
  };
  async function open(initial, onchange = () => {}) {
    let current = initial,
      excludeColour = false,
      versions = [],
      regions = [],
      active = -1,
      tool = 'brush',
      brush = 30,
      drag = null,
      undo = [],
      baseImage = null,
      ids = null,
      idSize = null,
      tag = '',
      manual = [],
      excluded = [],
      busy = false,
      previousImage = null;
    const rootId = initial.j.edit?.root_task || initial.j.id;
    const d = el('dialog', null, 'vi-edit'),
      top = el('header'),
      main = el('main'),
      stage = el('div', null, 've-stage'),
      history = el('aside', null, 've-versions'),
      view = canvas(1, 1),
      overlay = canvas(1, 1),
      comparison = el('img', null, 've-comparison'),
      footer = el('footer'),
      text = el('textarea'),
      regionList = el('div', null, 've-regions'),
      status = el('output'),
      refs = el('div', null, 've-refs'),
      locked = el('input'),
      summary = el('p'),
      timing = el('small');
    locked.type = 'checkbox';
    locked.checked = true;
    text.placeholder = tr('写一句修改说明');
    text.maxLength = 4000;
    top.append(el('strong', '修改结果'));
    for (const [key, label] of [
      ['brush', '涂抹 B'],
      ['rectangle', '框选 R'],
      ['object', '点物体 O'],
      ['erase', '橡皮 E']
    ])
      top.append(
        button(label, () => {
          tool = key;
          top.dataset.tool = key;
        })
      );
    const size = el('input');
    size.type = 'range';
    size.min = 3;
    size.max = 160;
    size.value = brush;
    size.title = tr('画笔大小');
    size.oninput = () => (brush = +size.value);
    top.append(
      size,
      button('＋ 区域', () => (active = -1)),
      button('撤销涂抹', restore),
      button('关闭', () => d.close())
    );
    stage.append(view, overlay, comparison);
    main.append(stage, history);
    const lockLabel = el('label', '其余不变');
    lockLabel.prepend(locked);
    const presets = el('nav');
    for (const [key, label, template] of [
      ['colour', '改颜色', '将选中物体改为青绿色'],
      ['remove', '去掉', '去掉选中区域的多余物体'],
      ['expression', '换表情', '让这个人物的表情更惊讶，保持身份'],
      ['lighting', '换光线', '改成柔和的傍晚光线'],
      ['restore', '按设定修正', '按已确定外观卡修正这个物体的设计']
    ])
      presets.append(
        button(label, () => {
          tag = key;
          text.value = tr(template);
          update();
        })
      );
    const quick = button('快速重出', () => submit(false, false)),
      again = button('再来一张', () => submit(false, true)),
      full = button('完整核对', () => submit(true, false)),
      slider = el('input');
    slider.type = 'range';
    slider.min = 0;
    slider.max = 100;
    slider.value = 100;
    slider.title = tr('拖动比较版本');
    slider.oninput = () => {
      comparison.style.display = previousImage ? 'block' : 'none';
      if (previousImage) comparison.src = previousImage.src;
      comparison.style.clipPath = `inset(0 ${slider.value}% 0 0)`;
    };
    footer.append(
      presets,
      regionList,
      refs,
      summary,
      text,
      lockLabel,
      button('＋ 参考', pick),
      quick,
      again,
      full,
      slider,
      status,
      timing
    );
    d.append(top, main, footer);
    document.body.append(d);
    d.showModal();
    const style = el('link');
    style.rel = 'stylesheet';
    style.href = '/view-image-edit.css?v=1';
    document.head.append(style);
    async function image(src) {
      const i = new Image();
      i.src = src;
      await i.decode();
      return i;
    }
    async function refresh() {
      const data = await A().list();
      versions = data.jobs
        .filter((j) => (j.edit?.root_task || j.id) === rootId)
        .sort((a, b) => a.created_at - b.created_at)
        .flatMap((j) =>
          (j.results || []).map((r, index) => ({ j, r, index })).filter((x) => !x.r.deleted)
        );
      history.replaceChildren();
      for (const [i, v] of versions.entries()) {
        const b = button('v' + (i + 1), () => {
          if (!busy) load(v);
        });
        b.setAttribute('aria-label', 'v' + (i + 1));
        const img = el('img');
        img.src = A().file(v.r.path);
        b.prepend(img);
        b.classList.toggle('selected', v.j.id === current.j.id && v.index === current.index);
        if (v.r.timing) {
          const t = v.r.timing;
          b.append(
            el(
              'small',
              tr('排队用时') +
                ' ' +
                t.queue_seconds.toFixed(1) +
                ' s · ' +
                tr('生成用时') +
                ' ' +
                t.generation_seconds.toFixed(1) +
                ' s'
            )
          );
        }
        history.append(b);
        history.append(
          button(v.r.accepted ? '已采用' : '采用此版本', async () => {
            if (busy) return;
            await A().adopt(v.j.id, v.index);
            await refresh();
            onchange();
          })
        );
        if (!v.r.accepted)
          history.append(
            button('删除未采用版本', async () => {
              if (busy) return;
              await A().deleteVersion(v.j.id, v.index);
              await refresh();
              if (current.j.id === v.j.id && current.index === v.index) {
                if (versions.length) await load(versions.at(-1));
                else d.close();
              }
              onchange();
            })
          );
      }
      const samples = versions.map((v) => v.r.timing).filter(Boolean);
      timing.textContent = ['quick', 'full']
        .map((k) => {
          const a = samples.filter((t) => t.kind === k);
          return (
            tr(k === 'quick' ? '快速修改平均用时' : '完整流程平均用时') +
            ' ' +
            (a.length
              ? (
                  a.reduce(
                    (n, t) => n + t.generation_seconds + t.queue_seconds + t.review_seconds,
                    0
                  ) / a.length
                ).toFixed(1) + ' s'
              : '—')
          );
        })
        .join(' · ');
    }
    async function load(v) {
      current = {
        ...v,
        j: { ...v.j, references: (v.j.references || []).filter((r) => !r.external) }
      };
      if (A().editSources) {
        const extra = await A().editSources(v.j.id);
        current.j.references.push(
          ...extra.references.map((r) => ({ ...r, src: A().file(r.file) }))
        );
      }
      regions = [];
      active = -1;
      undo = [];
      manual = [];
      excluded = [];
      excludeColour = false;
      comparison.style.display = 'none';
      baseImage = await image(A().file(v.r.path));
      stage.style.setProperty('--ve-aspect', baseImage.naturalWidth / baseImage.naturalHeight);
      for (const c of [view, overlay]) {
        c.width = baseImage.naturalWidth;
        c.height = baseImage.naturalHeight;
      }
      view.getContext('2d').drawImage(baseImage, 0, 0);
      try {
        const im = await image(A().path(v.j, 'ids.png')),
          c = canvas(im.width, im.height);
        c.getContext('2d').drawImage(im, 0, 0);
        ids = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        idSize = [c.width, c.height];
      } catch {
        ids = null;
      }
      await refresh();
      const at = versions.findIndex((x) => x.j.id === v.j.id && x.index === v.index);
      previousImage = at > 0 ? await image(A().file(versions[at - 1].r.path)) : null;
      paint();
      update();
    }
    function point(e) {
      const r = overlay.getBoundingClientRect();
      return [
        ((e.clientX - r.left) * overlay.width) / r.width,
        ((e.clientY - r.top) * overlay.height) / r.height
      ];
    }
    function saveUndo() {
      undo.push(
        regions.map((r) => ({
          ...r,
          pixels: r.mask.getContext('2d').getImageData(0, 0, view.width, view.height)
        }))
      );
      while (
        undo.length > 8 ||
        (undo.length > 1 &&
          undo.reduce((n, x) => n + x.length * view.width * view.height * 4, 0) > 64000000)
      )
        undo.shift();
    }
    function restore() {
      if (busy || !undo.length) return;
      regions = undo.pop().map((r) => {
        const m = canvas(view.width, view.height);
        m.getContext('2d').putImageData(r.pixels, 0, 0);
        delete r.pixels;
        return { ...r, mask: m };
      });
      active = regions.length - 1;
      paint();
      update();
    }
    function region() {
      if (active < 0) {
        const m = canvas(view.width, view.height);
        regions.push({ mask: m, label: tr('区域') + ' ' + (regions.length + 1), instruction: '' });
        active = regions.length - 1;
      }
      return regions[active];
    }
    function stroke(at, from) {
      const r = region(),
        ctx = r.mask.getContext('2d');
      ctx.globalCompositeOperation = tool === 'erase' ? 'destination-out' : 'source-over';
      ctx.strokeStyle = 'white';
      ctx.fillStyle = 'white';
      ctx.lineWidth = brush;
      ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(...(from || at));
      ctx.lineTo(...at);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(...at, brush / 2, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalCompositeOperation = 'source-over';
    }
    overlay.onpointerdown = (e) => {
      if (busy) return;
      e.preventDefault();
      overlay.setPointerCapture(e.pointerId);
      saveUndo();
      const p = point(e);
      if (tool === 'object') {
        if (!ids) {
          status.textContent = tr('此版本没有物体图');
          return;
        }
        const x = Math.min(idSize[0] - 1, Math.max(0, Math.floor((p[0] * idSize[0]) / view.width))),
          y = Math.min(idSize[1] - 1, Math.max(0, Math.floor((p[1] * idSize[1]) / view.height))),
          id = C().objectId(ids, x, y, idSize[0]),
          obj = (current.j.objects || []).find((o) => o.id === id);
        if (!obj) {
          status.textContent = tr('这里没有可识别物体');
          return;
        }
        active = -1;
        const r = region();
        r.object_id = id;
        r.label = obj.asset_label;
        const m = C().objectMask(ids, id),
          small = canvas(...idSize),
          ctx = small.getContext('2d'),
          data = ctx.createImageData(...idSize);
        for (let i = 0; i < m.length; i++) data.data.set([255, 255, 255, m[i]], i * 4);
        ctx.putImageData(data, 0, 0);
        const target = r.mask.getContext('2d');
        target.imageSmoothingEnabled = false;
        target.drawImage(small, 0, 0, view.width, view.height);
        status.textContent = obj.asset_label;
        paint();
        update();
        return;
      }
      drag = {
        start: p,
        last: p,
        before: region().mask.getContext('2d').getImageData(0, 0, view.width, view.height)
      };
      if (tool !== 'rectangle') stroke(p);
      paint();
    };
    overlay.onpointermove = (e) => {
      if (!drag) return;
      const p = point(e);
      if (tool === 'rectangle') {
        const ctx = region().mask.getContext('2d');
        ctx.putImageData(drag.before, 0, 0);
        ctx.fillStyle = 'white';
        ctx.fillRect(
          Math.min(p[0], drag.start[0]),
          Math.min(p[1], drag.start[1]),
          Math.abs(p[0] - drag.start[0]),
          Math.abs(p[1] - drag.start[1])
        );
      } else stroke(p, drag.last);
      drag.last = p;
      paint();
    };
    overlay.onpointerup = () => {
      drag = null;
      update();
    };
    overlay.onpointercancel = () => (drag = null);
    function paint() {
      const ctx = overlay.getContext('2d');
      ctx.clearRect(0, 0, view.width, view.height);
      for (const [i, r] of regions.entries()) {
        const tint = canvas(view.width, view.height),
          tc = tint.getContext('2d');
        tc.drawImage(r.mask, 0, 0);
        tc.globalCompositeOperation = 'source-in';
        tc.fillStyle = 'rgba(100,130,255,.45)';
        tc.fillRect(0, 0, tint.width, tint.height);
        ctx.drawImage(tint, 0, 0);
        const data = r.mask.getContext('2d').getImageData(0, 0, view.width, view.height).data;
        let at = -1;
        for (let j = 3; j < data.length; j += 4)
          if (data[j]) {
            at = (j - 3) / 4;
            break;
          }
        if (at >= 0) {
          ctx.fillStyle = 'white';
          ctx.font = Math.max(20, view.width / 50) + 'px sans-serif';
          ctx.fillText(String(i + 1), (at % view.width) + 8, Math.floor(at / view.width) + 30);
        }
      }
    }
    function picked() {
      return C().references(current.j.references || [], regions, tag, locked.checked, excluded);
    }
    function update() {
      if (ids)
        for (const r of regions) {
          const small = canvas(...idSize),
            ctx = small.getContext('2d');
          ctx.drawImage(r.mask, 0, 0, ...idSize);
          const bits = ctx.getImageData(0, 0, ...idSize).data,
            counts = new Map();
          for (let i = 0; i < bits.length; i += 4)
            if (bits[i + 3] > 127) {
              const id = ids[i] * 65536 + ids[i + 1] * 256 + ids[i + 2];
              if (id) counts.set(id, (counts.get(id) || 0) + 1);
            }
          r.object_ids = [...counts].filter(([, n]) => n >= 16).map(([id]) => id);
          r.labels = (current.j.objects || [])
            .filter((o) => r.object_ids.includes(o.id))
            .map((o) => o.asset_label);
        }
      regionList.replaceChildren();
      for (const [i, r] of regions.entries()) {
        const l = el('label', i + 1 + ' · ' + r.label),
          input = el('input');
        l.onpointerdown = () => (active = i);
        input.value = r.instruction;
        input.placeholder = tr('此区域的修改说明（可沿用下方输入）');
        input.oninput = () => {
          r.instruction = input.value;
          summaryText();
        };
        l.append(
          input,
          button('×', () => {
            saveUndo();
            regions.splice(i, 1);
            active = -1;
            paint();
            update();
          })
        );
        regionList.append(l);
      }
      refs.replaceChildren();
      for (const { r, index } of picked()) {
        const b = button(
          (r.person || r.name || r.purpose) +
            (r.purpose === 'style' ? ' · ' + tr('风格保留') : ' ×'),
          () => {
            if (r.purpose === 'style') return;
            excluded.push(index);
            update();
          }
        );
        const im = el('img');
        im.src = r.src || A().path(current.j, r.path);
        b.prepend(im);
        refs.append(b);
      }
      if ((!locked.checked || tag === 'lighting') && !excludeColour) {
        const b = button('原片上色图 ×', () => {
            excludeColour = true;
            update();
          }),
          im = el('img');
        im.src = A().path(current.j, 'source-colour.png');
        b.prepend(im);
        refs.append(b);
      }
      for (const [i, r] of manual.entries()) {
        const b = button((r.person || r.name || tr('参考图')) + ' · ' + r.region + ' ×', () => {
          manual.splice(i, 1);
          update();
        });
        if (r.src) {
          const im = el('img');
          im.src = r.src;
          b.prepend(im);
        }
        refs.append(b);
      }
      summaryText();
    }
    function summaryText() {
      summary.textContent =
        tr('将修改') +
        '：' +
        regions
          .map((r, i) => i + 1 + ' ' + r.label + ' → ' + (r.instruction || text.value))
          .join('；');
      quick.textContent = tr(
        C().fast(regions, locked.checked, text.value) ? '快速重出' : '准备完整核对'
      );
    }
    d.ondragover = (e) => e.preventDefault();
    d.ondrop = (e) => {
      e.preventDefault();
      const id = e.dataTransfer.getData('application/pooh-reference'),
        r = window.poohImageCanvas?.references().find((x) => x.id === id);
      if (r) {
        manual.push({ ...r, region: Math.max(1, active + 1) });
        update();
      }
    };
    text.oninput = summaryText;
    locked.onchange = update;
    async function pick() {
      const sub = el('dialog'),
        list = el('div'),
        items = [
          ...(current.j.references || []).map((r, i) => ({
            ...r,
            source: r.source || { task_id: current.j.id, index: i },
            src: r.src || A().path(current.j, r.path)
          })),
          ...(window.poohImageCanvas?.references() || [])
        ];
      for (const r of items) {
        const b = button(r.person || r.name || r.purpose, () => {
          manual.push({ ...r, region: Math.max(1, active + 1) });
          sub.close();
          update();
        });
        if (r.src) {
          const im = el('img');
          im.src = r.src;
          im.style.cssText = 'width:80px;height:60px;object-fit:contain';
          b.prepend(im);
        }
        list.append(b);
      }
      sub.append(
        list,
        button('从其他来源添加', async () => {
          sub.close();
          await poohViewReferencePicker.open({
            catalogue: await A().sources(),
            file: A().file,
            objects: current.j.objects || [],
            onselect: (r) => {
              manual.push({ ...r, region: Math.max(1, active + 1) });
              update();
            }
          });
        }),
        button('关闭', () => sub.close())
      );
      sub.onclose = () => sub.remove();
      document.body.append(sub);
      sub.showModal();
    }
    async function submit(fullReview, variant) {
      if (busy) return;
      busy = true;
      quick.disabled = again.disabled = full.disabled = true;
      status.textContent = tr('正在准备修改…');
      try {
        const data = {
          request_id: crypto.randomUUID(),
          index: current.index,
          variant,
          locked: locked.checked,
          direction: text.value,
          tag,
          full_review: fullReview,
          regions: regions.map((r) => {
            const m = canvas(view.width, view.height),
              ctx = m.getContext('2d');
            ctx.fillStyle = 'black';
            ctx.fillRect(0, 0, m.width, m.height);
            ctx.drawImage(r.mask, 0, 0);
            return {
              mask: m.toDataURL('image/png'),
              label: r.label,
              object_id: r.object_id,
              instruction: r.instruction || text.value
            };
          }),
          excluded_references: excluded,
          exclude_source_colour: excludeColour,
          references: [
            ...manual,
            ...picked()
              .filter((x) => x.r.external)
              .map(({ r }) => ({
                ...r,
                region: Math.max(1, regions.findIndex((x) => x.label === r.person) + 1)
              }))
          ].map((r) => ({
            ...r.source,
            purpose: r.purpose,
            person: r.person,
            note: r.note,
            crop_fraction: r.crop_fraction,
            region: r.region
          }))
        };
        let t = await A().quickEdit(current.j.id, data);
        if (t.status === 'ready_for_review') {
          t = await A().review(t.id, text.value);
          const confirm = el('dialog');
          confirm.append(
            el('p', t.plan.review?.zh || tr('请核对方案')),
            button('确认出图', async () => {
              confirm.close();
              await launch(t);
            }),
            button('返回修改', () => confirm.close())
          );
          confirm.onclose = () => confirm.remove();
          document.body.append(confirm);
          confirm.showModal();
          return;
        }
        await finish(t);
      } catch (e) {
        status.textContent = e.message || String(e);
      } finally {
        busy = false;
        quick.disabled = again.disabled = full.disabled = false;
      }
    }
    async function launch(t) {
      busy = true;
      try {
        await A().generate(t.id, t.plan_sha256);
        await finish(t);
      } catch (e) {
        status.textContent = e.message;
      } finally {
        busy = false;
      }
    }
    async function finish(t) {
      status.textContent = tr('排队或生成中…');
      const endpoint = '/api/projects/' + encodeURIComponent(state.project.id) + '/view-images';
      while (['reviewed', 'queued', 'running'].includes(t.status)) {
        await new Promise((r) => setTimeout(r, 1400));
        const data = await api(endpoint);
        t = data.jobs.find((x) => x.id === t.id);
        if (!t) throw Error(tr('版本不存在'));
        status.textContent =
          t.status === 'queued'
            ? tr('排队位置') + ' ' + (t.queue_position || 1)
            : tr('正在生成修改…');
      }
      if (t.status !== 'candidate_available') throw Error(t.error || t.message || t.status);
      const v = { j: t, r: t.results.at(-1), index: t.results.length - 1 };
      await load(v);
      const result = v.r;
      status.textContent =
        tr('修改完成') +
        (result.edit_checks
          ? ' · ' +
            tr('区域外平均像素差') +
            ' ' +
            result.edit_checks.outside_mean_absolute_difference?.toFixed(2)
          : '');
      onchange();
    }
    d.addEventListener('keydown', (e) => {
      if (e.target.matches('input,textarea,select') && !(e.ctrlKey || e.metaKey)) return;
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
        e.preventDefault();
        submit(false, false);
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        restore();
      } else if (e.code === 'Space' && previousImage) {
        e.preventDefault();
        comparison.src = previousImage.src;
        comparison.style.display = 'block';
        comparison.style.clipPath = 'none';
      } else if ({ b: 'brush', r: 'rectangle', o: 'object', e: 'erase' }[e.key.toLowerCase()])
        tool = { b: 'brush', r: 'rectangle', o: 'object', e: 'erase' }[e.key.toLowerCase()];
      e.stopPropagation();
    });
    d.addEventListener('keyup', (e) => {
      if (e.code === 'Space') comparison.style.display = 'none';
    });
    d.addEventListener('close', () => d.remove());
    await load(initial);
    if (initial.repair && ids) {
      const q = initial.repair,
        obj = (current.j.objects || []).find((o) => o.id === q.object_id);
      if (obj) {
        active = -1;
        const r = region();
        r.object_id = obj.id;
        r.label = obj.asset_label;
        const m = C().objectMask(ids, obj.id),
          small = canvas(...idSize),
          ctx = small.getContext('2d'),
          data = ctx.createImageData(...idSize),
          box = q.box || [0, 0, 1, 1];
        for (let i = 0; i < m.length; i++) {
          const x = ((i % idSize[0]) + 0.5) / idSize[0],
            y = (Math.floor(i / idSize[0]) + 0.5) / idSize[1];
          data.data.set(
            [
              255,
              255,
              255,
              m[i] && x >= box[0] && x < box[2] && y >= box[1] && y < box[3] ? 255 : 0
            ],
            i * 4
          );
        }
        ctx.putImageData(data, 0, 0);
        const target = r.mask.getContext('2d');
        target.imageSmoothingEnabled = false;
        target.drawImage(small, 0, 0, view.width, view.height);
        tag = 'restore';
        text.value = tr('按已确定外观卡修正这个物体的设计');
        paint();
        update();
      }
    }
  }
  return { open };
})();
