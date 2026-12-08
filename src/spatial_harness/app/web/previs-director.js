/* Director agent conversation in Shot mode. The director marks locations (previs-marks.js) and describes the action. The agent
   answers with operations (app/director.py), which become a draft of the play (previs-director-core.js). Nothing takes
   effect until acceptance. A reply that does not fit the set is sent back once with the problems found. */
'use strict';
(() => {
  const D = window.PoohDirector,
    S = window.PoohPrevisStage,
    stage = window.poohStage,
    shot = window.poohShotMode,
    M = window.poohMarks,
    chat = document.getElementById('pooh-chat'),
    $ = (id) => document.getElementById(id);
  const SEL = window.poohSelect;
  if (!D || !stage || !M || !SEL || !chat || window.poohDirector) return;
  const tr = (t) => window.poohI18n?.t(t) ?? t,
    lang = () => (window.poohI18n?.lang === 'en' ? 'en' : 'zh'),
    el = (tag, cls, text) => {
      const e = document.createElement(tag);
      if (cls) e.className = cls;
      if (text !== undefined) e.textContent = text;
      return e;
    };
  const tabs = el('div');
  tabs.id = 'director-tabs';
  tabs.setAttribute('role', 'tablist');
  tabs.innerHTML =
    '<button type="button" role="tab" data-tab="director" aria-selected="true">导演</button><button type="button" role="tab" data-tab="model" aria-selected="false">改模型</button>';
  chat.querySelector('.chat-head').after(tabs);
  const pane = el('section');
  pane.id = 'director';
  pane.setAttribute('aria-label', '导演');
  pane.innerHTML = `<div id="director-top"><button type="button" id="director-watch">▶ 看片</button><button type="button" id="director-source-preview" aria-pressed="false" hidden>预览源动画</button><button type="button" id="director-undo">撤销</button><button type="button" id="director-export" aria-expanded="false">导出</button></div><div id="director-more" hidden></div><div id="director-thread" role="log" aria-live="polite"></div>
 <div id="director-composer"><div id="director-pens" role="toolbar" aria-label="在模型上指点"><button type="button" data-pen="point" title="指一个物体、演员或位置">点</button><button type="button" data-pen="arrow" title="往哪走、朝哪看">箭头</button><button type="button" data-pen="area" title="圈一块区域">圈</button><button type="button" data-pen="line" title="画走位或运镜路线">线</button><button type="button" id="director-clear" hidden>清除标记</button></div>
 <div id="director-marks"></div><textarea id="director-text" rows="2" maxlength="4000" placeholder="在模型上指一指，再说要怎么排。例如：小雨从 ① 走到 ②，坐下" aria-label="对导演 agent 说"></textarea>
 <div id="director-bar"><div class="director-mode" role="group" aria-label="看片方式"><button type="button" data-mode="fast" title="排完直接给你看">快</button><button type="button" data-mode="fine" title="排完自己看画面、挑毛病、改一轮，多用 1 次额度">细</button></div><small>每次发送会消耗 Codex 额度</small><button type="button" class="solid" id="director-send">发送</button></div></div>`;
  chat.append(pane);
  let tab = 'director',
    turns = [],
    pid = null,
    loadToken = null,
    running = null,
    draftOf = null;
  const input = $('director-text'),
    thread = $('director-thread');
  const on = () => shot.active();
  window.poohVoice?.attach(input, $('director-send'), () =>
    on() &&
    tab === 'director' &&
    state.project?.id &&
    !document.body.classList.contains('chat-collapsed') &&
    !document.querySelector('.image-canvas:not([hidden])')
      ? state.project.id
      : null
  );
  /* Director opens directing with the manual panels folded away. Edit model returns to the model. */
  const simple = true;
  function layout() {
    const show = on() && tab === 'director',
      has = !!state.project && typeof model !== 'undefined' && !!model;
    document.body.classList.toggle('director-available', has);
    document.body.classList.toggle('director-simple', show && simple);
    requestAnimationFrame(() => {
      if (on()) draw();
    });
    document.body.classList.toggle('director-on', show);
    for (const b of tabs.children)
      b.setAttribute('aria-selected', String(b.dataset.tab === (show ? 'director' : 'model')));
    if (!show && M.pen()) M.setPen(null);
  }
  tabs.onclick = (e) => {
    const b = e.target.closest('[data-tab]');
    if (!b) return;
    if (b.dataset.tab === 'director') {
      tab = 'director';
      if (!on()) shot.enter();
    } else {
      tab = 'model';
      if (on() && !draftOf) shot.exit();
    }
    was = on();
    layout();
    load();
  };

  // ---------------------------------------------------------------- marks in the composer
  for (const b of pane.querySelectorAll('[data-pen]'))
    b.onclick = () => M.setPen(M.pen() === b.dataset.pen ? null : b.dataset.pen);
  $('director-clear').onclick = () => M.clear();
  const nameOf = (m) =>
    m.actor
      ? stage.doc.actors.find((a) => a.id === m.actor)?.name
      : m.camera
        ? stage.doc.cameras.find((c) => c.id === m.camera)?.name
        : m.prop
          ? stage.doc.props.find((c) => c.id === m.prop)?.name
          : m.crowd
            ? stage.doc.crowds.find((c) => c.id === m.crowd)?.name
            : m.object?.name || '';
  function insert(text) {
    const a = input.selectionStart ?? input.value.length,
      b = input.selectionEnd ?? a;
    input.setRangeText(text, a, b, 'end');
  }
  const showChips = (added) => {
    if (added) {
      insert(M.symbol(added.n));
      input.focus({ preventScroll: true });
    }
    for (const b of pane.querySelectorAll('[data-pen]'))
      b.setAttribute('aria-pressed', String(b.dataset.pen === M.pen()));
    const list = M.list(),
      box = $('director-marks');
    $('director-clear').hidden = !list.length;
    box.replaceChildren();
    SEL.list().forEach((x, i) => {
      const c = el('span', 'director-chip is-selected'),
        n = el('b', '', x.name || tr('这里')),
        d = el('button', 'director-x', '×');
      n.dataset.noI18n = '';
      d.type = 'button';
      d.setAttribute('aria-label', tr('不选'));
      d.onclick = () => SEL.remove(i);
      c.append(n, d);
      box.append(c);
    });
    for (const m of list) {
      const c = el('span', 'director-chip'),
        open = el('button');
      open.append(M.symbol(m.n) + ' ', el('span', '', M.KINDS[m.kind]));
      open.type = 'button';
      open.title = tr('写一句说明');
      const who = el(
        'em',
        '',
        (
          (m.frame
            ? (m.frame.shot ? tr('镜头') + ' ' + m.frame.shot : m.frame.camera_name) +
              ' · ' +
              m.frame.time.toFixed(1) +
              ' s '
            : '') + (nameOf(m) || '')
        ).slice(0, 26)
      );
      who.dataset.noI18n = '';
      const x = el('button', 'director-x', '×');
      x.type = 'button';
      x.setAttribute('aria-label', tr('删除标记'));
      x.onclick = () => M.remove(m.n);
      open.onclick = () => {
        if (m.frame) M.show(m.n);
        const n = el('input');
        n.value = m.note;
        n.maxLength = 200;
        n.placeholder = tr('这个标记的说明');
        n.onkeydown = (e) => {
          if (e.key === 'Enter' || e.key === 'Escape') {
            e.preventDefault();
            n.blur();
          }
        };
        n.onblur = () => {
          m.note = n.value.trim();
          note.textContent = m.note;
          setTimeout(() => n.remove());
        };
        c.append(n);
        n.focus();
      };
      const note = el('i', '', m.note);
      note.dataset.noI18n = '';
      c.append(open, who, note, x);
      box.append(c);
    }
  };
  M.onChange(showChips);
  SEL.onChange(() => {
    showChips();
    if (placing !== null && SEL.list().length && ['place', 'thing'].includes(SEL.list()[0].kind))
      placed(SEL.list()[0]);
  });

  // ---------------------------------------------------------------- looking at the pictures
  let mode = 'fine';
  try {
    mode = localStorage.getItem('pooh-director-mode') === 'fast' ? 'fast' : 'fine';
  } catch {}
  function showMode() {
    for (const b of pane.querySelectorAll('[data-mode]'))
      b.setAttribute('aria-pressed', String(b.dataset.mode === mode));
  }
  for (const b of pane.querySelectorAll('[data-mode]'))
    b.onclick = () => {
      mode = b.dataset.mode;
      try {
        localStorage.setItem('pooh-director-mode', mode);
      } catch {}
      showMode();
    };
  showMode();
  /* A contact sheet of the play on screen (start, middle and end of every shot) with facts about each picture. */
  const seenBy = (pose, people, aspect, t, cam) => {
    const self = cam?.follow?.mode === 'pov' ? cam.follow.thing?.id : null;
    return [
      ...PoohReview.measure(pose, people, aspect, (p, q) => stage.between(p, q)),
      ...PoohReview.measure(
        pose,
        (window.poohWatch?.standing(t) || []).filter((p) => p.id !== self),
        aspect,
        null
      )
    ].sort((a, b) => b.head - a.head);
  };
  /* A point of view the draft made, so close to a face that it fills the picture, gets a wider lens; a lens the director named stays. */
  function fitViews(doc, changes) {
    if (/\d{2,3} ?(mm|毫米)|特写|close.?up/i.test(said || '')) return;
    const before = new Map(stage.doc.cameras.map((c) => [c.id, JSON.stringify(c)])),
      end = S.filmEnd(doc),
      aspect = doc.portrait ? 9 / 16 : 16 / 9;
    for (const c of doc.cameras) {
      if (c.follow?.mode !== 'pov' || before.get(c.id) === JSON.stringify(c)) continue;
      const spans = doc.cuts
        .map((k, i) => [k, doc.cuts[i + 1]?.t ?? end])
        .filter(([k]) => k.camera === c.id)
        .map(([k, b]) => [k.t, b]);
      if (!doc.cuts.length) spans.push([0, end]);
      const heads = stage.withDoc(doc, () =>
        spans
          .flatMap(([a, b]) => Array.from({ length: 12 }, (_, i) => a + ((i + 0.5) * (b - a)) / 12))
          .map((t) => {
            const p = shot.poseOf(c.id, t),
              people = doc.actors
                .filter((a) => a.id !== c.follow.actor)
                .map((a) => {
                  const v = stage.subject(a.id, t);
                  return {
                    id: a.id,
                    name: a.name,
                    position: v.position,
                    height: v.height,
                    size: v.size,
                    yaw: v.yaw
                  };
                });
            return p
              ? seenBy(p, people, aspect, t, c).find(
                  (x) => x.x > 0.1 && x.x < 0.9 && x.y > -0.2 && x.y < 1.2
                )?.head
              : 0;
          })
          .filter(Boolean)
      );
      const f = window.PoohRules.widen(c.follow.focal, heads);
      if (f < c.follow.focal) {
        changes.push(
          lang() === 'en'
            ? `${c.name}: too close to a face, lens ${c.follow.focal} → ${f} mm`
            : `${c.name}：离脸太近，镜头 ${c.follow.focal} → ${f} mm`
        );
        c.follow.focal = f;
      }
    }
  }
  /* The film as facts for the rules of shot grammar (previs-rules-core.js). */
  function grammar(doc, watched = []) {
    const before = new Map(stage.doc.cameras.map((c) => [c.id, JSON.stringify(c)])),
      was = JSON.stringify(stage.doc.cuts);
    return stage.withDoc(doc, () => {
      const aspect = doc.portrait ? 9 / 16 : 16 / 9,
        standing = (t) => window.poohWatch?.standing(t) || [],
        actors = (t) =>
          doc.actors.map((a) => {
            const v = stage.subject(a.id, t);
            return {
              id: a.id,
              name: a.name,
              position: v.position,
              height: v.height,
              size: v.size,
              yaw: v.yaw
            };
          }),
        at = (id, t) =>
          actors(t).find((p) => p.id === id) || standing(t).find((p) => p.id === id) || null;
      const shots = PoohReview.shots(S, doc, null, 40)
        .map((s) => {
          const c = doc.cameras.find((k) => k.id === s.camera),
            f = c?.follow,
            pov = f?.mode === 'pov',
            self = pov ? f.thing?.id || f.actor : null,
            times = [
              ...new Set(
                [
                  s.start + 0.02,
                  ...[0.25, 0.5, 0.75].map((k) => s.start + (s.end - s.start) * k),
                  s.end - 0.05,
                  ...(pov ? watched.map((m) => m.t).filter((t) => t > s.start && t < s.end) : [])
                ].map((t) => Math.round(t * 1000) / 1000)
              )
            ].sort((a, b) => a - b),
            frames = [];
          for (const t of times) {
            const p = shot.poseOf(s.camera, t);
            if (p)
              frames.push({
                t,
                position: p.position,
                target: p.target,
                focal: p.focal,
                people: seenBy(
                  p,
                  actors(t).filter((x) => x.id !== self),
                  aspect,
                  t,
                  c
                )
              });
          }
          return {
            n: s.n,
            camera: s.camera,
            name: c?.name || '',
            start: s.start,
            end: s.end,
            mode: f?.mode || null,
            self,
            selfName: pov ? f.thing?.name || doc.actors.find((a) => a.id === f.actor)?.name : null,
            frames
          };
        })
        .filter((s) => s.frames.length);
      // The framing of the original camera is not the agent's to answer for.
      const spots = (c) => JSON.stringify(c.keys.map((k) => [k.t, k.position])),
        raw = window.poohLibrary?.keys(),
        src = raw ? spots({ keys: raw }) : null,
        cam = (s) => doc.cameras.find((c) => c.id === s.camera),
        fresh = (s) => before.get(s.camera) !== JSON.stringify(cam(s)),
        original_ = (s) => !cam(s).follow && spots(cam(s)) === src;
      const cutsSame = was === JSON.stringify(doc.cuts);
      return window.PoohRules.check(shots, {
        at,
        lang: lang(),
        units: doc.scale.units,
        allow: said || '',
        watched,
        changed: (s) => !cutsSame || fresh(s),
        made: (s) => fresh(s) && !original_(s)
      });
    });
  }
  async function contact() {
    const doc = stage.doc,
      aspect = doc.portrait ? 9 / 16 : 16 / 9,
      list = PoohReview.shots(S, doc),
      w = doc.portrait ? 180 : 400,
      h = Math.round(w / aspect),
      frames = [];
    for (const s of list)
      for (const time of s.times) {
        const pose = shot.poseOf(s.camera, time);
        if (pose) frames.push({ s, time, pose });
      }
    if (!frames.length) return null;
    const pics = await window.poohFilmExport.pictures(frames, w, h),
      sheet = document.createElement('canvas'),
      row = h + 26;
    sheet.width = w * 3 + 16;
    sheet.height = list.length * row;
    const g = sheet.getContext('2d');
    g.fillStyle = '#fff';
    g.fillRect(0, 0, sheet.width, sheet.height);
    g.textBaseline = 'middle';
    const measures = list.map((s) => ({
      shot: s.n,
      camera: s.camera,
      camera_name: doc.cameras.find((c) => c.id === s.camera)?.name || '',
      from: s.start,
      to: s.end,
      frames: []
    }));
    frames.forEach((f, i) => {
      const r = list.indexOf(f.s),
        col = f.s.times.indexOf(f.time),
        x = col * (w + 8),
        y = r * row + 24;
      g.drawImage(pics[i], x, y);
      const people = doc.actors
        .filter((a) => a.id !== f.pose.pov?.actor)
        .map((a) => {
          const v = stage.subject(a.id, f.time);
          return {
            id: a.id,
            name: a.name,
            position: v.position,
            height: v.height,
            size: v.size,
            yaw: v.yaw
          };
        });
      measures[r].frames.push({
        t: f.time,
        focal: Math.round(f.pose.focal || 0),
        empty: PoohReview.empty(pics[i].getContext('2d').getImageData(0, 0, w, h).data),
        people: seenBy(
          f.pose,
          people,
          aspect,
          f.time,
          doc.cameras.find((c) => c.id === f.s.camera)
        ).slice(0, 6)
      });
    });
    list.forEach((s, r) => {
      g.fillStyle = '#16161a';
      g.font = '600 15px Inter,-apple-system,"PingFang SC",sans-serif';
      g.fillText(
        `${s.n}  ${doc.cameras.find((c) => c.id === s.camera)?.name || ''}  ${s.start.toFixed(1)}–${s.end.toFixed(1)} s`,
        4,
        r * row + 13
      );
    });
    return {
      url: sheet.toDataURL('image/jpeg', 0.82),
      measures,
      cells: frames.map((f, i) => ({
        shot: f.s.n,
        camera: f.s.camera,
        at: ['start', 'middle', 'end'][f.s.times.indexOf(f.time)],
        time: f.time,
        canvas: pics[i]
      })),
      w,
      h
    };
  }
  /* Before and after next to each other, at the same moments: every spot the review pointed at, else the middle of each changed shot. */
  async function compare(c, notes, before) {
    const changed = (id) =>
        JSON.stringify(before.cameras.find((k) => k.id === id)) !==
        JSON.stringify(stage.doc.cameras.find((k) => k.id === id)),
      rows = [];
    for (const n of notes)
      if (n.shot && rows.length < 6) {
        const cell =
          c.cells.find((x) => x.shot === n.shot && x.at === n.at) ||
          c.cells.find((x) => x.shot === n.shot);
        if (!cell) continue;
        const r = rows.find((x) => x.cell === cell);
        if (r) r.notes.push(n);
        else rows.push({ cell, notes: [n] });
      }
    if (!rows.length)
      for (const x of c.cells)
        if (x.at === 'middle' && rows.length < 5 && changed(x.camera))
          rows.push({ cell: x, notes: [] });
    if (!rows.length) return null;
    const doc = stage.doc,
      list = rows
        .map((r) => ({
          time: r.cell.time,
          pose: shot.poseOf(S.program(doc, r.cell.time) ?? doc.cameras[0]?.id, r.cell.time)
        }))
        .map((f) => (f.pose ? f : null));
    if (list.some((f) => !f)) return null;
    const after = await window.poohFilmExport.pictures(list, c.w, c.h),
      out = document.createElement('canvas'),
      gap = 10,
      row = c.h + gap;
    out.width = c.w * 2 + gap;
    out.height = rows.length * row + 26;
    const g = out.getContext('2d'),
      font = (s) => `600 ${s}px Inter,-apple-system,"PingFang SC",sans-serif`;
    g.fillStyle = '#16161a';
    g.fillRect(0, 0, out.width, out.height);
    g.fillStyle = '#f2f2f3';
    g.font = font(15);
    g.fillText(tr('改之前'), 6, 18);
    g.fillText(tr('改之后'), c.w + gap + 6, 18);
    rows.forEach((r, i) => {
      const y = 26 + i * row;
      g.drawImage(r.cell.canvas, 0, y);
      g.drawImage(after[i], c.w + gap, y);
      g.save();
      g.beginPath();
      g.rect(0, y, c.w, c.h);
      g.clip();
      for (const n of r.notes)
        if (n.x !== undefined) {
          g.strokeStyle = '#ff2f7b';
          g.lineWidth = 3;
          g.beginPath();
          g.arc(n.x * c.w, y + n.y * c.h, n.r * c.h, 0, 7);
          g.stroke();
        }
      g.restore();
      g.font = font(14);
      let ty = y + c.h - 8;
      for (const n of r.notes.slice().reverse()) {
        const t = n.text.slice(0, 26),
          w = Math.min(c.w - 8, g.measureText(t).width + 14);
        g.fillStyle = 'rgba(255,47,123,.92)';
        g.fillRect(4, ty - 16, w, 22);
        g.fillStyle = '#fff';
        g.fillText(t, 11, ty, c.w - 22);
        ty -= 26;
      }
      g.fillStyle = 'rgba(0,0,0,.55)';
      g.fillRect(4, y + 4, 92, 20);
      g.fillStyle = '#fff';
      g.font = font(12);
      g.fillText(
        (lang() === 'en' ? 'Shot ' : '镜头 ') + r.cell.shot + ' · ' + r.cell.time.toFixed(1) + ' s',
        10,
        y + 18
      );
    });
    return out.toDataURL('image/jpeg', 0.85);
  }
  async function look(t, instruction, again = false) {
    const health = window.poohStageHealth,
      checks = health?.review() || [],
      system = health?.system(checks);
    if (system) {
      t.reviewNote = system;
      renderThread();
      return;
    }
    let c = null;
    try {
      c = await contact();
    } catch (e) {
      t.lookError = e.message;
    }
    t.sheet = c?.url || null;
    renderThread();
    if (!c || !(again || mode === 'fine')) return;
    const before = JSON.parse(JSON.stringify(stage.doc)),
      marks = sent || allMarks().map((m) => ({ ...m, t: m.time }));
    t.looking = true;
    t.lookingSince = performance.now();
    renderThread();
    try {
      const v = await ask(
        instruction,
        {
          review: {
            measures: [
              ...c.measures,
              ...(checks.length ? [{ stage_health: checks.slice(0, 16) }] : []),
              ...(t.rules?.length ? [{ rules: t.rules }] : [])
            ]
          }
        },
        c.url
      );
      if (t.skip) return;
      if (v.status !== 'done') {
        t.reviewNote = v.message;
        return;
      }
      let r = read(v, marks);
      outcome(v, 'answered');
      if (!r.reply) {
        t.reviewNote = '看片的结果读不出来，保留原来的排法';
        return;
      }
      if (r.reply.kind !== 'plan') {
        t.notes = [];
        t.reviewNote = '看过画面，没有要改的';
        return;
      }
      t.notes = r.reply.notes;
      let use = r;
      // Hand edits made while it was looking stay; the rest of its fix still goes in.
      if (JSON.stringify(stage.doc) !== JSON.stringify(before)) {
        const s = D.spare(r.reply.ops, before, stage.doc);
        if (s.left) t.spared = s.names;
        if (!s.ops.length) {
          t.reviewNote = '它想改的正好都是你刚动过的，保留了你的版本';
          return;
        }
        use = read(v, marks, s.ops);
      }
      if (!use.changes.length || use.problems.length > (t.card?.problems.length || 0) + 1) {
        t.reviewNote = '看出了问题，但它改的办法和场景对不上，没有用';
        return;
      }
      r = use;
      const mine = JSON.parse(JSON.stringify(stage.doc));
      t.versions = [{ doc: mine, sheet: c.url }];
      stage.beginDraft(r.doc);
      t.card.fixes = r.changes;
      t.card.problems = r.problems;
      const repeated = health?.system(health.review(), checks);
      if (repeated) {
        t.reviewNote = repeated;
        return;
      }
      let after = await contact().catch(() => null);
      // A shot that measures clearly worse goes back to how it was; the other fixes stay.
      const bad = after
        ? PoohReview.worse(c.measures, after.measures).filter(
            (id) =>
              before.cameras.some((k) => k.id === id) &&
              JSON.stringify(before.cameras.find((k) => k.id === id)) !==
                JSON.stringify(r.doc.cameras.find((k) => k.id === id))
          )
        : [];
      if (bad.length) {
        const names = bad.map((id) => before.cameras.find((k) => k.id === id).name),
          next = JSON.parse(JSON.stringify(stage.doc));
        next.cameras = next.cameras.map((k) =>
          bad.includes(k.id)
            ? JSON.parse(JSON.stringify(before.cameras.find((o) => o.id === k.id)))
            : k
        );
        stage.beginDraft(next);
        t.kept = names;
        after = await contact().catch(() => after);
      }
      t.compare = await compare(c, t.notes, before).catch(() => null);
      t.sheet = after?.url || t.sheet;
      t.versions.push({ doc: JSON.parse(JSON.stringify(stage.doc)), sheet: t.sheet });
      t.version = 1;
    } catch (e) {
      if (!e.quiet) t.reviewNote = e.message;
      else throw e;
    } finally {
      t.looking = false;
      renderThread();
    }
  }
  function showVersion(t, i) {
    if (draftOf !== t || busy) return;
    t.versions[t.version].doc = JSON.parse(JSON.stringify(stage.doc));
    t.version = i;
    t.sheet = t.versions[i].sheet;
    stage.beginDraft(JSON.parse(JSON.stringify(t.versions[i].doc)));
    renderThread();
  }

  // ---------------------------------------------------------------- conversation
  function draftControls(turn) {
    const row = el('div', 'director-actions');
    const play = el('button', 'ghost', '▶ 看片');
    const discard = el('button', 'ghost', '放弃');
    const accept = el('button', 'solid', turn.looking ? '先用这版' : '接受');
    const again = el('button', 'ghost', '再看一遍');
    for (const control of [play, discard, accept, again]) {
      control.type = 'button';
      control.disabled = busy && (control === again || !turn.looking);
    }
    again.title = tr('让它再看一次画面并修改，用 1 次额度');
    again.onclick = async () => {
      if (busy) return;
      busy = true;
      turn.notes = turn.reviewNote = turn.kept = turn.spared = turn.compare = null;
      turn.versions = null;
      turn.card.fixes = null;
      sync();
      try {
        await look(turn, turn.instruction, true);
      } catch (error) {
        if (!error.quiet) shot.say(error.message);
      } finally {
        running = null;
        busy = false;
        sync();
      }
    };
    play.onclick = () => shot.watch();
    discard.onclick = () => finish(false);
    accept.onclick = () => finish(true);
    row.append(again, play, discard, accept);
    return row;
  }
  function renderThread() {
    thread.replaceChildren();
    const ask_ = () => {
      const e = el('div', 'director-place');
      e.append(
        el('strong', '', '这场戏在哪里发生？'),
        el('p', '', '直接在左边画面上点一下那个地方。滚轮可以先拉近。')
      );
      const row = el('div', 'director-actions'),
        h = el('button', 'ghost', '就在画面中间'),
        x = el('button', 'ghost', '取消');
      h.type = x.type = 'button';
      h.onclick = here;
      x.onclick = () => {
        placing = null;
        M.setPen(null);
        renderThread();
      };
      row.append(x, h);
      e.append(row);
      return e;
    };
    if (!turns.length && placing !== null) {
      thread.append(ask_());
      return;
    }
    if (!turns.length) {
      const e = el('div', 'director-empty');
      e.append(el('strong', '', '三步排一场戏'));
      const ol = el('ol');
      for (const t of [
        '把画面转到想拍的地方，滚轮拉近',
        '点一下这场戏的位置（或点任何人和东西），再说这场戏，或点一个例子',
        '点「▶ 看片」，哪里不对就直接在画面上圈，再说一句'
      ])
        ol.append(el('li', '', t));
      e.append(ol, el('p', '', '例子（点一下填进去，再按发送）'));
      for (const t of [
        '两个人面对面聊天，一个全景、两个过肩来回切，10 秒',
        '一个人从这里走向远处，走三秒停下，镜头跟着',
        '一个人坐着打电话，镜头慢慢推到脸'
      ]) {
        const b = el('button', '', t);
        b.type = 'button';
        b.onclick = () => {
          input.value = tr(t);
          input.focus();
          $('director-send').classList.add('is-hint');
        };
        e.append(b);
      }
      thread.append(e);
      return;
    }
    for (const t of turns) {
      if (t.review) continue;
      if (!t.repair) {
        const u = el('div', 'director-user', t.originalInstruction || t.instruction);
        u.dataset.noI18n = '';
        thread.append(u);
      }
      const a = el('div', 'director-agent');
      if (['queued', 'running'].includes(t.status)) {
        const s = el('p', 'director-live');
        s.append(el('span', 'spin'), document.createTextNode(tr(t.message || '正在排队…')));
        a.append(s);
        if (t.repair) a.append(el('small', '', '第一次的结果和场景对不上，正在让它改一次'));
        const b = el('button', 'ghost', '停止');
        b.type = 'button';
        b.onclick = () => stopTurn(t);
        a.append(b);
      } else {
        if (t.say) {
          const p = el('p', '', t.say);
          p.dataset.noI18n = '';
          a.append(p);
        } else if (t.message) a.append(el('p', 'director-bad', t.message));
        if (t.watched?.length) {
          const d = el('details', 'director-watched'),
            s = el('summary', '', '看过原视频');
          s.append(document.createTextNode(' · ' + t.watched.length));
          d.append(s);
          const n = el('ul');
          n.dataset.noI18n = '';
          for (const m of t.watched) n.append(el('li', '', m.t.toFixed(1) + ' s  ' + m.see));
          d.append(n);
          a.append(d);
        }
        if (t.card) {
          const ul = el('ul');
          for (const c of t.card.changes) {
            const li = el('li', '', c);
            li.dataset.noI18n = '';
            ul.append(li);
          }
          a.append(ul);
          if (t.compare) {
            const b_ = el('button', 'director-sheet director-compare');
            b_.type = 'button';
            b_.title = tr('放大');
            const im = el('img');
            im.src = t.compare;
            im.alt = tr('改之前和改之后');
            b_.append(im);
            b_.onclick = () => zoom(t.compare);
            a.append(el('p', 'director-sub', '它看片后改的，左边是改之前'), b_);
          }
          if (t.sheet && !t.compare) {
            const a_ = el('button', 'director-sheet');
            a_.type = 'button';
            a_.title = tr('放大');
            const im = el('img');
            im.src = t.sheet;
            im.alt = tr('每个镜头的开头、中间和结尾');
            a_.append(im);
            a_.onclick = () => zoom(t.sheet);
            a.append(a_);
          }
          if (t.looking) {
            const s = el('p', 'director-live');
            s.append(
              el('span', 'spin'),
              el('span', '', '第一版已经能看了；它正在看自己拍的画面'),
              el(
                'span',
                'director-clock',
                Math.round((performance.now() - t.lookingSince) / 1000) + ' s'
              )
            );
            a.append(s);
          }
          if (t.notes?.length) {
            a.append(el('p', 'director-sub', '它看片挑出的毛病'));
            const n = el('ul');
            for (const x of t.notes) {
              const li = el('li', '', (x.shot ? tr('镜头') + ' ' + x.shot + '：' : '') + x.text);
              li.dataset.noI18n = '';
              n.append(li);
            }
            a.append(n);
          }
          if (t.card.fixes) {
            a.append(el('p', 'director-sub', '看片后改了'));
            const n = el('ul');
            for (const x of t.card.fixes) {
              const li = el('li', '', x);
              li.dataset.noI18n = '';
              n.append(li);
            }
            a.append(n);
          }
          if (t.spared?.length) {
            const p = el('small', '', '你动过的保留了你的版本：'),
              n = el('span', '', t.spared.map((x) => (x === 'cuts' ? tr('镜头表') : x)).join('、'));
            n.dataset.noI18n = '';
            p.append(n);
            a.append(p);
          }
          if (t.kept?.length) {
            const p = el('small', '', '这些镜头改完更差，已退回原来的：'),
              n = el('span', '', t.kept.join('、'));
            n.dataset.noI18n = '';
            p.append(n);
            a.append(p);
          }
          if (t.reviewNote) a.append(el('small', '', t.reviewNote));
          if (t.versions?.length > 1 && draftOf === t) {
            const seg = el('div', 'director-mode');
            ['改之前', '改之后'].forEach((x, i) => {
              const b = el('button', '', x);
              b.type = 'button';
              b.setAttribute('aria-pressed', String(t.version === i));
              b.disabled = busy;
              b.onclick = () => showVersion(t, i);
              seg.append(b);
            });
            a.append(seg);
          }
          if (t.card.problems.length) {
            a.append(el('p', 'director-bad', '还有这些问题，请留意：'));
            const w = el('ul', 'director-bad');
            for (const c of t.card.problems.slice(0, 8)) {
              const li = el('li', '', c);
              li.dataset.noI18n = '';
              w.append(li);
            }
            a.append(w);
          }
          if (draftOf === t) {
            a.append(
              draftControls(t),
              el('small', '', '草稿还没生效。可以先播放、继续指着说，也可以手动改完再接受。')
            );
          }
        }
        if (t.kind === 'model') {
          const b = el('button', 'solid', '交给「改模型」');
          b.type = 'button';
          const n = t.things?.length ? t.things.map((x) => x.name).join('、') : '';
          if (t.motionRepair) b.textContent = tr('继续纠正');
          b.onclick = async () => {
            if (!t.motionRepair) return handOver(t);
            b.disabled = true;
            try {
              const base = '/api/projects/' + state.project.id;
              const job = await api(base + '/motion/' + t.motionRepair + '/correction', {
                method: 'POST',
                body: JSON.stringify({ instruction: t.originalInstruction })
              });
              await api(base + '/jobs/' + job.id, {
                method: 'POST',
                body: JSON.stringify({ action: 'correct' })
              });
              shot.say('已交给 Codex 在 Blender 中继续纠正');
            } catch (e) {
              shot.say(e.message);
            } finally {
              b.disabled = false;
            }
          };
          a.append(
            b,
            el(
              'small',
              '',
              t.motionRepair
                ? tr('将用这次节拍、截图和检查报告继续制作')
                : n
                  ? tr('会带上选中的') + ' ' + n + tr('，按发送才开始')
                  : tr('按发送才开始')
            )
          );
        }
        if (t.kind === 'plan' && (!t.outcome || t.outcome === 'answered') && !t.card) {
          const reply = D.parse(t.reply),
            cameraOps = reply.ops.filter(
              (op) => op?.op === 'camera_add' && op.follow?.mode === 'pov'
            );
          if (
            cameraOps.length === 1 &&
            reply.ops.every((op) => op === cameraOps[0] || op?.op === 'cuts')
          ) {
            const preview = el('button', 'ghost', '预览第一视角机位');
            preview.type = 'button';
            preview.disabled = busy || !!draftOf;
            preview.onclick = () => {
              try {
                if (busy || draftOf || !stage.ready()) return shot.say('请先完成当前操作');
                stage.objects();
                const r = D.apply(S, stage.doc, cameraOps, {
                  marks: Array.isArray(t.marks) ? t.marks : [],
                  watched: reply.watched,
                  instruction: t.instruction,
                  lang: lang(),
                  group: (id) => stage.thing(id),
                  thingAt: stage.thingAt,
                  newId: () => crypto.randomUUID().replace(/-/g, '')
                });
                if (r.errors.length || !r.changes.length)
                  throw Error(r.errors.join('、') || '无法预览这个机位');
                stage.beginDraft(r.doc);
                draftOf = t;
                t.card = { changes: r.changes, problems: r.warnings };
                shot.setActive(r.doc.cameras[r.doc.cameras.length - 1].id);
                sync();
              } catch (e) {
                shot.say(e.message);
              }
            };
            a.append(preview);
          }
        }
        if (t.outcome)
          a.append(
            el(
              'small',
              '',
              { accepted: '已接受', discarded: '已放弃', invalid: '没有生效', answered: '' }[
                t.outcome
              ] || ''
            )
          );
      }
      thread.append(a);
    }
    if (placing !== null) thread.append(ask_());
    thread.scrollTop = thread.scrollHeight;
  }
  const big = el('dialog');
  big.id = 'director-zoom';
  big.innerHTML = '<img alt=""><button type="button" aria-label="关闭">×</button>';
  document.body.append(big);
  big.onclick = () => big.close();
  function zoom(url) {
    big.querySelector('img').src = url;
    big.showModal();
  }
  let facts = [],
    sent = null,
    said = '';
  const drawnTop = () => Math.max(0, ...M.list().map((m) => m.n)),
    allMarks = () => [...M.export(), ...SEL.marks(drawnTop())];
  const clean = (k, v) =>
    typeof v === 'number' && Number.isFinite(v) ? Math.round(v * 1000) / 1000 : v;
  function context(sourceIntent = null) {
    const doc = stage.doc,
      info = shot.info(),
      box = model ? new THREE.Box3().setFromObject(model) : null;
    const sceneContext = JSON.parse(
      JSON.stringify(
        {
          scale: { units: doc.scale.units, calibrated: doc.scale.calibrated },
          bounds: box && !box.isEmpty() ? { min: box.min.toArray(), max: box.max.toArray() } : null,
          marks: allMarks().map(({ group, ...m }) => ({
            ...m,
            ...(group ? { group: group.id } : {})
          })),
          frames: facts,
          scene_people: SEL.list()
            .filter((x) => x.group?.person)
            .map((x) => x.group.person),
          play: {
            actors: doc.actors,
            crowds: doc.crowds,
            props: doc.props,
            cameras: doc.cameras,
            cuts: doc.cuts,
            length: doc.length,
            portrait: doc.portrait,
            film_end: S.filmEnd(doc)
          },
          selection: SEL.list().map((x, i) => drawnTop() + i + 1),
          ground: stage.surfaces?.() || [],
          selected: {
            camera: shot.activeCamera(),
            time: info.t,
            shot_camera: S.program(doc, info.t),
            looking_through: shot.picture()?.full ? shot.picture().camera : null,
            shot: shot.picture()?.shot ?? null
          },
          view: {
            position: camera.position.toArray(),
            target: target.toArray(),
            vertical_fov: camera.fov
          },
          objects: stage.objects()
        },
        clean
      )
    );
    return {
      ...sceneContext,
      source_animation: loadedModelAnimation(),
      ...(sourceIntent ? { source_animation_intent: sourceIntent } : {})
    };
  }
  /* The pictures that were drawn on, with the drawing, then the 3D view when something was marked there. */
  async function marked() {
    const groups = new Map();
    for (const m of M.list())
      if (m.frame) {
        const k = m.frame.camera + '@' + m.frame.time;
        if (!groups.has(k)) groups.set(k, { ...m.frame, marks: [] });
        groups.get(k).marks.push(m);
      }
    const list = [...groups.values()].slice(0, 4),
      facts = [];
    if (!list.length) return { url: picture(), facts };
    const doc = stage.doc,
      aspect = doc.portrait ? 9 / 16 : 16 / 9,
      w = doc.portrait ? 405 : 960,
      h = Math.round(w / aspect),
      frames = list
        .map((f) => ({ time: f.time, pose: shot.poseOf(f.camera, f.time) }))
        .map((f, i) => (f.pose ? f : null));
    if (frames.some((f) => !f)) return { url: picture(), facts };
    const pics = await window.poohFilmExport.pictures(frames, w, h),
      with3d = M.list().some((m) => !m.frame),
      view = with3d ? await load_(picture()) : null,
      vh = view ? Math.round((w * view.height) / view.width) : 0,
      c = document.createElement('canvas');
    c.width = w;
    c.height = list.length * (h + 28) + (view ? vh + 28 : 0);
    const g = c.getContext('2d');
    g.fillStyle = '#fff';
    g.fillRect(0, 0, c.width, c.height);
    const font = (s) => `600 ${s}px Inter,-apple-system,"PingFang SC",sans-serif`;
    list.forEach((f, i) => {
      const y = i * (h + 28) + 28,
        people = doc.actors
          .filter((a) => a.id !== frames[i].pose.pov?.actor)
          .map((a) => {
            const v = stage.subject(a.id, f.time);
            return {
              id: a.id,
              name: a.name,
              position: v.position,
              height: v.height,
              size: v.size,
              yaw: v.yaw
            };
          });
      facts.push({
        camera: f.camera,
        camera_name: f.camera_name,
        shot: f.shot,
        time: f.time,
        marks: f.marks.map((m) => m.n),
        focal: Math.round(frames[i].pose.focal || 0),
        empty: PoohReview.empty(pics[i].getContext('2d').getImageData(0, 0, w, h).data),
        people: PoohReview.measure(frames[i].pose, people, aspect, (p, q) =>
          stage.between(p, q)
        ).slice(0, 6)
      });
      g.fillStyle = '#16161a';
      g.font = font(16);
      g.fillText(
        (f.shot ? 'shot ' + f.shot + '  ' : '') + f.camera_name + '  ' + f.time.toFixed(1) + ' s',
        6,
        y - 9
      );
      g.drawImage(pics[i], 0, y);
      g.strokeStyle = '#ff2f7b';
      g.lineWidth = 4;
      g.lineJoin = 'round';
      const spot = M.spots(f.marks, aspect);
      f.marks.forEach((m, mi) => {
        for (const s of M.strokes(m, aspect)) {
          g.save();
          g.translate(0, y);
          const p = new Path2D();
          p.addPath(new Path2D(s.getAttribute('d')), new DOMMatrix([w, 0, 0, h, 0, 0]));
          g.stroke(p);
          g.restore();
        }
        const q = spot[mi],
          x = q[0] * w,
          yy = y + q[1] * h;
        g.beginPath();
        g.arc(x, yy, 15, 0, 7);
        g.fillStyle = '#ff2f7b';
        g.fill();
        g.lineWidth = 2;
        g.strokeStyle = '#fff';
        g.stroke();
        g.strokeStyle = '#ff2f7b';
        g.lineWidth = 4;
        g.fillStyle = '#fff';
        g.font = font(17);
        g.textAlign = 'center';
        g.fillText(m.n, x, yy + 6);
        g.textAlign = 'left';
      });
    });
    if (view) {
      const y = list.length * (h + 28) + 28;
      g.fillStyle = '#16161a';
      g.font = font(16);
      g.fillText('3D view', 6, y - 9);
      g.drawImage(view, 0, y, w, vh);
    }
    return { url: c.toDataURL('image/jpeg', 0.82), facts };
  }
  const load_ = (url) =>
    new Promise((ok, no) => {
      const i = new Image();
      i.onload = () => ok(i);
      i.onerror = no;
      i.src = url;
    });
  function picture() {
    draw();
    const src = renderer.domElement,
      k = Math.min(1, 1280 / src.width),
      c = document.createElement('canvas');
    c.width = Math.max(1, Math.round(src.width * k));
    c.height = Math.max(1, Math.round(src.height * k));
    const g = c.getContext('2d');
    g.fillStyle = '#1b1b20';
    g.fillRect(0, 0, c.width, c.height);
    g.drawImage(src, 0, 0, c.width, c.height);
    return c.toDataURL('image/jpeg', 0.8);
  }
  const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
  let original = null,
    reading = [];
  async function ask(instruction, extra, image, sourceIntent = null) {
    const accountAgent = ['minimax', 'deepseek-harness'].includes($('backend').value);
    const codex = accountAgent ? {} : window.poohCodexModels?.selection?.() || {};
    const agent = accountAgent ? window.poohAgentAccounts?.selection?.() || {} : {};
    const projectId = state.project.id;
    const url = '/api/projects/' + projectId + '/director';
    if (!sourceIntent && window.poohWatch?.needed()) original ||= await window.poohWatch.look();
    if (state.project?.id !== projectId) throw Object.assign(Error('项目已切换'), { quiet: true });

    const history = turns
      .filter((turn) => turn.reply && !turn.repair && !turn.review && turn.outcome)
      .slice(-3)
      .map((turn) => ({
        instruction: turn.instruction.slice(0, 4000),
        reply: (turn.say || '').slice(0, 2000),
        outcome: turn.outcome
      }));
    const payload = {
      instruction,
      context: context(sourceIntent),
      image,
      ...(!sourceIntent && original
        ? { source: { images: original.images, facts: original.facts } }
        : {}),
      history,
      ...(codex.codex_model ? { model: codex.codex_model } : {}),
      ...(codex.codex_effort ? { effort: codex.codex_effort } : {}),
      ...(accountAgent ? { agent: $('backend').value, ...(agent.agent_model ? { model: agent.agent_model } : {}) } : {}),
      ...extra
    };
    const turn = await api(url, { method: 'POST', body: JSON.stringify(payload) });
    turns.push(turn);
    running = turn;
    sync();

    for (;;) {
      await sleep(900);
      if (state.project?.id !== projectId)
        throw Object.assign(Error('项目已切换'), { quiet: true });
      let update;
      try {
        update = await api(url + '/' + turn.id);
      } catch {
        continue;
      }
      Object.assign(turn, update);
      renderThread();
      if (!['queued', 'running'].includes(turn.status)) break;
    }
    running = null;
    return turn;
  }
  async function stopTurn(t) {
    try {
      Object.assign(
        t,
        await api(`/api/projects/${state.project.id}/director/${t.id}`, { method: 'DELETE' })
      );
    } catch (e) {
      shot.say(e.message);
    }
    renderThread();
  }
  const outcome = (t, value) => {
    t.outcome = value;
    api(`/api/projects/${state.project.id}/director/${t.id}`, {
      method: 'PATCH',
      body: JSON.stringify({
        outcome: value,
        ...(t.motionRepair ? { motion_repair: t.motionRepair } : {})
      })
    }).catch(() => {});
  };
  /* Edit Model receives the request and its selection for the user to send. */
  function handOver(t) {
    tab = 'model';
    if (!draftOf) shot.exit();
    layout();
    const key = (v) =>
        String(v || '')
          .toLowerCase()
          .replace(/[\s_.\-]+/g, ' ')
          .trim(),
      all = typeof meshList !== 'undefined' ? meshList : [];
    let nodes = new Set((t.things || []).flatMap((x) => x.nodes)),
      objs = nodes.size ? all.filter((m) => nodes.has(m.name)) : [];
    // Older turns kept no selection; the names before "：" are the selected things (BG native roof → BG_native_roof…).
    if (!objs.length) {
      const lead = t.instruction.match(/^([^：:\n]{1,80})[：:]/)?.[1],
        names = lead
          ? lead
              .split(/、| \+ /)
              .map(key)
              .filter(Boolean)
          : [];
      objs = all.filter((m) =>
        names.some((n) =>
          [m.name, m.userData.display_name].some((v) => {
            const k = key(v);
            return k === n || (k.startsWith(n + ' ') && /^\d+$/.test(k.slice(n.length + 1)));
          })
        )
      );
    }
    if (objs.length && typeof objectRecord === 'function' && !state.preview) {
      const box = new THREE.Box3();
      for (const o of objs) box.expandByObject(o);
      const c = box.getCenter(new THREE.Vector3());
      state.mark = {
        mode: 'pick',
        objects: objs.slice(0, 40).map(objectRecord),
        samples: [
          {
            object_id: objs[0].userData.spatial_id,
            point: c.toArray(),
            screen: pointToScreen(c),
            source: 'object_bounds_center'
          }
        ],
        polygon: []
      };
      highlight(objs, c);
      updateMark();
      draw();
    }
    const box = $('instruction'),
      text = t.instruction.replace(/^[^：:\n]{1,80}[：:]\s*/, '');
    box.value = objs.length ? text : t.instruction;
    box.dispatchEvent(new Event('input'));
    box.focus();
  }
  function read(t, marks, ops = null) {
    let reply;
    try {
      reply = D.parse(t.reply);
    } catch (e) {
      return { problems: [e.message], changes: [] };
    }
    t.say = reply.message;
    t.kind = reply.kind;
    if (!t.review) {
      const missing = reply.kind === 'plan' ? D.unwatched(reply, original?.facts) : [];
      if (missing.length) return { reply, problems: missing, changes: [], unseen: true };
      reading = reply.watched;
      t.watched = reply.watched;
    }
    // Model edits carry the selection into Edit model so the user can keep working on it.
    if (reply.kind === 'model')
      t.things = (marks || [])
        .filter((m) => m.group && !m.group.floor)
        .map((m) => ({ name: m.group.name, nodes: m.group.nodes.slice(0, 200) }));
    if (reply.kind !== 'plan') return { reply, problems: [], changes: [] };
    const requested = ops || reply.ops,
      motions = requested.filter((o) => o.op === 'motion_beats');
    if (
      !motions.length &&
      marks.some((m) => m.selected && m.group?.person) &&
      requested.some((o) => ['actor_add', 'act', 'move'].includes(o.op))
    )
      return {
        reply,
        changes: [],
        problems: ['为选中的 GLB 人物使用 motion_beats，人物节点在 scene_people 中']
      };
    if (motions.length > 1)
      return { reply, changes: [], problems: ['请一次为一个选中人物编排节拍'] };
    const r = D.apply(
      S,
      stage.doc,
      requested.filter((o) => o.op !== 'motion_beats'),
      {
        marks,
        lang: lang(),
        floor: stage.floor,
        wall: stage.wall,
        underground: stage.underground,
        group: (id) => stage.thing(id),
        thingAt: stage.thingAt,
        source: () => window.poohLibrary?.keys() || null,
        instruction: said,
        watched: reading,
        newId: (p) =>
          p +
          (crypto.randomUUID?.() || Math.random().toString(16).slice(2))
            .replace(/[^\w]/g, '')
            .slice(0, 16),
        heights: Object.fromEntries(S.BODIES.map((b) => [b, PoohFigure.BODY[b].height])),
        sizes: window.PoohPrevisExport?.SIZE[lang()]
      }
    );
    if (motions.length) {
      try {
        r.motion = poohMotion.make(motions[0], marks, r.doc);
        r.changes.push(...r.motion.beats.map((b) => b.start + '–' + b.end + ' s · ' + b.action));
      } catch (e) {
        r.errors.push(e.message);
      }
    }
    try {
      fitViews(r.doc, r.changes);
    } catch (e) {
      console.warn('shot rules', e);
    }
    let g = { hard: [], soft: [] };
    if (!r.errors.length || r.changes.length)
      try {
        g = grammar(r.doc, reading);
      } catch (e) {
        console.warn('shot rules', e);
      }
    if (!t.review) t.rules = [...g.hard, ...g.soft];
    let phys = [];
    try {
      phys = D.physicsFaults(stage.physics(r.doc), r.doc, stage.doc, said || '');
    } catch (e) {
      console.warn('physics', e);
    }
    return {
      reply,
      doc: r.doc,
      motion: r.motion,
      changes: r.changes,
      problems: [...r.errors, ...r.warnings, ...blockedViews(r.doc), ...g.hard, ...phys]
    };
  }
  /* Shots whose subject is hidden behind something at the start, middle or end; only cameras the draft changed. */
  function blockedViews(doc) {
    const before = new Map(stage.doc.cameras.map((c) => [c.id, JSON.stringify(c)])),
      out = [],
      end = S.filmEnd(doc);
    stage.withDoc(doc, () => {
      const spans = doc.cuts.length
        ? doc.cuts.map((c, i) => [c.camera, c.t, doc.cuts[i + 1]?.t ?? end])
        : doc.cameras.map((c) => [c.id, 0, end]);
      for (const [id, a, b] of spans) {
        const c = doc.cameras.find((x) => x.id === id);
        if (!c || before.get(id) === JSON.stringify(c)) continue;
        let hidden = 0,
          what = null,
          name = '',
          seen = false;
        const times = [0.1, 0.5, 0.9].map((k) => a + (b - a) * k);
        for (const t of times) {
          const p = shot.poseOf(id, t);
          if (!p) continue;
          const who = c.follow && c.follow.mode !== 'pov' && stage.followed(c.follow, t),
            q = who
              ? [who.position[0], who.position[1] + who.height * 0.9, who.position[2]]
              : p.target;
          if (who)
            name =
              c.follow.thing?.name || doc.actors.find((x) => x.id === c.follow.actor)?.name || '';
          const w = stage.between(p.position, q);
          if (w) {
            hidden++;
            what = w;
          }
          seen =
            seen ||
            !!c.follow?.thing ||
            stage.inFrame(p, t, doc.portrait ? 9 / 16 : 16 / 9) ||
            PoohReview.measure(
              p,
              window.poohWatch?.standing(t) || [],
              doc.portrait ? 9 / 16 : 16 / 9,
              null
            ).length > 0;
        }
        if (
          !seen &&
          c.follow?.mode !== 'pov' &&
          (doc.actors.length || doc.crowds.length || doc.props.length)
        )
          out.push(
            `camera "${c.name}" at ${a.toFixed(1)}–${b.toFixed(1)} s: nobody is in the picture`
          );
        if (hidden >= 2)
          out.push(
            `camera "${c.name}" at ${a.toFixed(1)}–${b.toFixed(1)} s: the view of ${name || 'its target'} is blocked by "${what}"; use another side, lift or distance`
          );
      }
    });
    return out;
  }
  /* The first scene of a play starts with a place: the director points, the view goes there, then the agent works. */
  let placing = null;
  function askPlace() {
    placing = input.value.trim();
    shot.leaveLook();
    renderThread();
    thread.scrollTop = thread.scrollHeight;
  }
  function here() {
    const r = renderer.domElement.getBoundingClientRect(),
      a = shot.freeArea(),
      h = stage.pointAt({
        clientX: r.left + (a.left + a.right) / 2,
        clientY: r.top + (a.top + a.bottom) / 2
      });
    if (!h) return shot.say('画面中间没有模型，转一下再点');
    SEL.click(h);
  }
  function placed(x) {
    const text = placing;
    placing = null;
    const p = x.stand || x.p,
      u = stage.doc.scale.units;
    if (p) {
      target.set(p[0], p[1] + 1 * u, p[2]);
      distance = Math.min(distance, 9 * u);
      pitch = Math.max(0.12, Math.min(0.5, pitch));
      draw();
    }
    input.value = text;
    send(true);
  }
  async function bakeMotion(t, r, instruction) {
    const id = state.project.id,
      version = state.project.version,
      parent = r.doc.motion_take?.version === version ? r.doc.motion_take.id : null;
    const end = r.motion.beats.at(-1).end;
    try {
      poohMotion.preview(r.motion);
      stage.beginDraft({ ...r.doc, length: Math.max(r.doc.length || 0, end) });
      shot.say('正在 Blender 里生成动作，先看走位');
      shot.play?.();
      const res = await api('/api/projects/' + id + '/motion', {
        method: 'POST',
        body: JSON.stringify({ version, parent, plan: r.motion })
      });
      if (state.project?.id !== id || state.project.version !== version || draftOf !== t) return;
      if (!res.passed) t.motionRepair = res.id;
      if (!res.passed)
        throw Error('动作自检未通过：' + res.issues.join('、') + '。报告 ' + res.report);
      poohMotion.stop();
      shot.pause();
      r.doc.motion_take = {
        id: res.id,
        version,
        ...(res.editable ? { editable: true } : {}),
        duration: Math.max(parent ? r.doc.motion_take.duration : 0, end)
      };
      if (r.doc.length != null) r.doc.length = Math.max(r.doc.length, end);
      if (!shot.active()) throw Error('已退出导演台，动作已经烘焙');
      stage.beginDraft(r.doc);
      await poohMotion.sync(r.doc.motion_take);
      if (state.project?.id === id && draftOf === t) {
        shot.seek(0);
        shot.say('Blender 动作已载入');
      }
    } catch (e) {
      if (state.project?.id !== id || draftOf !== t) return;
      stage.discardDraft();
      draftOf = null;
      t.card = null;
      t.kind = 'model';
      t.message = t.say = e.message;
      t.originalInstruction = instruction;
      t.things = (sent || []).filter((m) => m.group?.person).map((m) => m.group);
      t.instruction =
        instruction +
        '\n在 Blender 中继续纠正以下动作，保留布景。\n' +
        JSON.stringify(r.motion) +
        '\n' +
        e.message;
      outcome(t, 'invalid');
    } finally {
      poohMotion.stop(r.motion);
    }
  }
  function readSourceReply(turn, intent, load) {
    try {
      const reply = D.parse(turn.reply);
      if (load !== currentModelLoad()) throw Error('模型已切换，请在新模型上重新查看源动画。');
      if (reply.kind === 'preview' && intent === 'preview')
        shot.previewSource(reply.preview.start, reply.preview.end);
      else if (reply.kind !== 'ok' && reply.kind !== 'ask')
        throw Error('导演没有返回有效的源动画预览。');
      turn.say = reply.message;
      turn.kind = reply.kind;
      outcome(turn, 'answered');
    } catch (error) {
      turn.message = error.message;
      outcome(turn, 'invalid');
    }
  }
  async function send(ready = false) {
    if (window.poohPhone?.info().recording) return shot.say('请先停止手机录制');
    const instruction = input.value.trim(),
      id = state.project?.id;
    if (!instruction || running || busy || !id) return;
    const sourceIntent = D.sourceAnimationIntent(instruction, S.filmEnd(stage.doc));
    if (
      !sourceIntent &&
      ready !== true &&
      stage.ready() &&
      !stage.doc.actors.length &&
      !stage.doc.props.length &&
      !M.list().some((m) => !m.frame) &&
      !SEL.list().length
    ) {
      if (placing) {
        placing = instruction;
        return;
      }
      return askPlace();
    }
    placing = null;
    if (!stage.ready()) return shot.say('演员还没有载入，稍后再试');
    const used = new Set(
        [...instruction].map((c) => c.charCodeAt(0) - 0x245f).filter((n) => n >= 1 && n <= 20)
      ),
      missing = [...used].filter((n) => !M.list().some((m) => m.n === n));
    if (missing.length) return shot.say('没有这个标记：' + missing.map(M.symbol).join(' '));
    M.setPen(null);
    shot.pause();
    busy = true;
    $('director-send').classList.remove('is-hint');
    said = instruction;
    const marks = (sent = allMarks().map((m) => ({ ...m, t: m.time })));
    let image;
    facts = [];
    if (!sourceIntent)
      try {
        const v = await marked();
        image = v.url;
        facts = v.facts;
      } catch (e) {
        busy = false;
        return shot.say(e.message);
      }
    if (state.project?.id !== id) {
      busy = false;
      return sync();
    }
    input.value = '';
    reading = [];
    if (!sourceIntent && window.poohWatch?.needed()) {
      watching = true;
      sync();
      try {
        original = await window.poohWatch.look();
      } catch (e) {
        busy = watching = false;
        input.value = instruction;
        sync();
        return shot.say('没有看到原视频，所以没有排：' + e.message);
      }
      watching = false;
    } else original = null;
    if (state.project?.id !== id) {
      busy = false;
      return sync();
    }
    sync();
    try {
      const load = currentModelLoad();
      let t = await ask(instruction, {}, image, sourceIntent);
      if (t.status === 'done') {
        if (sourceIntent) return readSourceReply(t, sourceIntent, load);
        let r;
        try {
          r = read(t, marks);
        } catch (e) {
          console.error('director read', e);
          r = { problems: [tr('页面读不了这次的结果：') + e.message], changes: [] };
        }
        if (
          r.problems.length &&
          (!r.reply || r.reply.kind === 'plan') &&
          !(r.changes.length && window.poohStageHealth?.system())
        ) {
          // The repair needs Codex again; when it is busy or fails, the usable part of the first reply still becomes a draft.
          const first = t;
          let fixed = null;
          try {
            fixed = await ask(
              instruction,
              {
                repair: {
                  reply: String(first.reply).slice(0, 100000),
                  problems: r.problems.slice(0, 40).map((p) => p.slice(0, 400))
                }
              },
              image
            );
          } catch (e) {
            if (e.quiet) throw e;
            running = null;
            shot.say(
              (r.changes.length
                ? tr('没能让它自动修改，先给出第一次的结果：')
                : tr('没能让它自动修改：')) + e.message
            );
          }
          if (fixed?.status === 'done') {
            const again = read(fixed, marks);
            if (
              (again.changes.length && again.problems.length <= r.problems.length) ||
              (again.reply && again.reply.kind !== 'plan') ||
              !r.changes.length
            ) {
              outcome(first, 'invalid');
              first.say = null;
              first.message = tr('第一次的结果和场景对不上，正在让它改一次').replace(
                /，正在.*$/,
                ''
              );
              t = fixed;
              r = again;
            } else outcome(fixed, 'invalid');
          }
        }
        if (r.reply?.kind === 'preview') {
          t.say = null;
          t.message = tr('请明确要求预览源动画，或点击「预览源动画」。');
          outcome(t, 'invalid');
        } else if (r.reply && r.reply.kind !== 'plan') outcome(t, 'answered');
        else if (!r.changes.length) {
          t.say = null;
          t.message = r.unseen
            ? tr('它没有说清原视频里发生了什么，所以没有采用。可以再发一次。')
            : tr('这次的结果用不上：') + (r.problems[0] || '');
          outcome(t, 'invalid');
        } else {
          t.card = { changes: r.changes, problems: r.problems };
          if (draftOf) {
            outcome(draftOf, 'discarded');
          }
          draftOf = t;
          stage.beginDraft(r.doc);
          shot.seek(0);
          sync();
          if (r.motion) await bakeMotion(t, r, instruction);
          else await look(t, instruction);
        }
      } else if (t.status !== 'cancelled' && !input.value) input.value = instruction;
    } catch (e) {
      if (!e.quiet) {
        shot.say(e.message);
        if (!input.value) input.value = instruction;
      }
    } finally {
      running = null;
      busy = false;
      sync();
    }
  }

  $('director-watch').onclick = () => {
    if (!stage.doc.cameras.length) return shot.say('还没有镜头，先让它排一场');
    shot.watch();
  };
  const sourceButton = $('director-source-preview');
  function renderSourcePreview() {
    const { sourcePreview, editEnd } = shot.info(),
      duration = loadedModelAnimation().duration_seconds;
    const visible = sourcePreview || duration > editEnd,
      pressed = String(sourcePreview);
    if (sourceButton.hidden === visible) sourceButton.hidden = !visible;
    if (sourceButton.getAttribute('aria-pressed') !== pressed)
      sourceButton.setAttribute('aria-pressed', pressed);
    const label = tr(sourcePreview ? '返回剪辑' : '预览源动画');
    if (sourceButton.textContent !== label) sourceButton.textContent = label;
  }
  sourceButton.onclick = () => {
    const { sourcePreview, editEnd } = shot.info();
    try {
      if (sourcePreview) shot.endSourcePreview();
      else shot.previewSource(editEnd, loadedModelAnimation().duration_seconds);
    } catch (error) {
      shot.say(error.message);
    }
    renderSourcePreview();
  };
  let busy = false,
    watching = false;
  function finish(accept) {
    const t = draftOf;
    if (!t || (busy && !t.looking)) return;
    if (t.looking) {
      t.skip = true;
      if (running) stopTurn(running);
    }
    draftOf = null;
    if (accept) {
      stage.acceptDraft();
      outcome(t, 'accepted');
      M.clear();
      SEL.clear();
      stage.save().then(
        () =>
          shot.say('已接受并保存', () => {
            stage.undo();
            return stage.save();
          }),
        (e) => shot.say(e.message, e.action)
      );
    } else {
      stage.discardDraft();
      outcome(t, 'discarded');
      shot.say('已放弃草稿');
    }
    sync();
  }
  function sync() {
    $('director-send').disabled = busy;
    $('director-send').textContent = watching ? '正在看原视频…' : busy ? '正在排…' : '发送';
    document.body.classList.toggle('director-draft', !!draftOf);
    renderThread();
  }
  $('director-send').onclick = () => send();
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send();
    }
  });
  async function load() {
    const id = state.project?.id || null;
    if (id === pid) return;
    pid = id;
    turns = [];
    draftOf = null;
    placing = null;
    SEL.clear();
    const token = (loadToken = {});
    M.refresh();
    M.list();
    renderThread();
    if (!id) return;
    try {
      const v = await api(`/api/projects/${id}/director`);
      if (token !== loadToken) return;
      turns = v.turns.filter((t) => !['queued', 'running'].includes(t.status));
      for (const t of turns)
        if (t.reply)
          try {
            const r = D.parse(t.reply);
            if (t.outcome === 'invalid' && (t.source_animation_intent || r.kind === 'preview'))
              continue;
            t.say = r.message;
            t.kind = r.kind;
            if (t.motion_repair) {
              t.kind = 'model';
              t.motionRepair = t.motion_repair;
              t.originalInstruction = t.instruction;
              t.say = '动作自检未通过，可以在 Blender 中继续纠正。';
            }
            if (r.kind === 'model')
              t.things = (t.marks || [])
                .filter((m) => m.group && !m.group.floor && Array.isArray(m.group.nodes))
                .map((m) => ({ name: m.group.name, nodes: m.group.nodes.slice(0, 200) }));
            if ((!t.review && !t.repair) || r.watched.length) t.watched = r.watched;
          } catch {}
    } catch {}
    renderThread();
  }
  var was = null;
  setInterval(() => {
    const now = on(),
      has = !!state.project && typeof model !== 'undefined' && !!model;
    if (now !== was || has !== document.body.classList.contains('director-available')) {
      if (now && !was) tab = 'director';
      was = now;
      layout();
    }
    if (now) {
      load();
      renderSourcePreview();
    }
  }, 300);
  // ---------------------------------------------------------------- export, undo, and talking to whoever was clicked
  const more = $('director-more'),
    out = document.querySelector('#shot-panel .shot-out');
  if (out) {
    more.append(out);
  }
  const shape = document.querySelector('#shot-panel header .shot-seg');
  if (shape) more.prepend(shape);
  $('director-export').onclick = () => {
    more.hidden = !more.hidden;
    $('director-export').setAttribute('aria-expanded', String(!more.hidden));
  };
  $('director-undo').onclick = () => {
    if (draftOf) return shot.say('草稿还没接受，不要就点「放弃」');
    if (!stage.canUndo()) return shot.say('没有可以撤销的');
    stage.undo();
    stage.save().then(
      () => shot.say('已撤销'),
      (e) => shot.say(e.message, e.action)
    );
  };
  const bubble = el('form');
  bubble.id = 'director-bubble';
  bubble.hidden = true;
  bubble.innerHTML =
    '<b data-no-i18n></b><input type="text" maxlength="400" placeholder="要做什么？" aria-label="对选中的人说"><button type="submit" class="solid" aria-label="发送">↑</button><button type="button" class="bubble-delete" title="删除（场景里原有的东西会藏起来）" aria-label="删除"><svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg></button><button type="button" class="bubble-x" title="取消选择">返回</button>';
  viewport.append(bubble);
  const say_ = bubble.querySelector('input');
  bubble.addEventListener('pointerdown', (e) => e.stopPropagation());
  bubble.querySelector('.bubble-x').onclick = () => {
    SEL.clear();
    bubble.hidden = true;
  };
  function wipe() {
    if (busy) return shot.say('它还在排上一句，等一下');
    const r = SEL.removeSelected();
    if (!r) return;
    const keep = () =>
      stage.drafting() ? null : stage.save().catch((e) => shot.say(e.message, e.action));
    keep();
    shot.say((r.hidden ? '已藏起 ' : '已删除 ') + r.names, () => {
      stage.undo();
      return keep();
    });
  }
  bubble.querySelector('.bubble-delete').onclick = wipe;
  window.addEventListener(
    'keydown',
    (e) => {
      if (
        (e.key === 'Delete' || e.key === 'Backspace') &&
        on() &&
        tab === 'director' &&
        SEL.list().length &&
        !e.target.closest?.('input,textarea,select,[contenteditable]')
      ) {
        e.preventDefault();
        e.stopImmediatePropagation();
        wipe();
      }
    },
    true
  );
  say_.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.key === 'Escape' && !e.isComposing) {
      e.preventDefault();
      bubble.querySelector('.bubble-x').click();
    }
  });
  bubble.onsubmit = (e) => {
    e.preventDefault();
    const text = say_.value.trim();
    if (!SEL.list().length || !text) return;
    if (busy) return shot.say('它还在排上一句，等一下');
    say_.value = '';
    const names = SEL.names(tr('这里')).join(lang() === 'en' ? ' + ' : '、');
    input.value = names + (lang() === 'en' ? ': ' : '：') + text;
    send(true);
  };
  const drawn = window.draw;
  window.draw = function () {
    const r = drawn.apply(this, arguments),
      s =
        on() &&
        tab === 'director' &&
        !shot.info().lookThrough &&
        !shot.info().playing &&
        !shot.info().exporting &&
        !M.pen() &&
        placing === null &&
        !stage.plan() &&
        SEL.list().length
          ? SEL.top()
          : null;
    const v = s ? new THREE.Vector3(...s).project(camera) : null;
    bubble.hidden = !s || v.z > 1;
    if (bubble.hidden) return r;
    bubble.querySelector('.bubble-delete').hidden = SEL.list().every((x) => x.kind === 'place');
    bubble.querySelector('b').textContent = SEL.names(tr('这里')).join(' + ');
    const margin = bubble.offsetWidth / 2 + 8;
    bubble.style.left =
      Math.max(
        margin,
        Math.min(viewport.clientWidth - margin, ((v.x + 1) / 2) * viewport.clientWidth)
      ) + 'px';
    bubble.style.top = Math.max(110, ((1 - v.y) / 2) * viewport.clientHeight) + 'px';
    return r;
  };
  sync();
  layout();
  function phoneDraft(next, id) {
    if (busy || draftOf || stage.drafting()) throw Error('请先完成当前草稿或操作');
    next.cameras.find((c) => c.id === id).name = tr(next.cameras.find((c) => c.id === id).name);
    const t = {
      id: 'phone-' + Date.now(),
      instruction: tr('手机手持机位'),
      kind: 'plan',
      status: 'done',
      card: { changes: [tr('手机机位已生成草稿')], problems: [] }
    };
    stage.beginDraft(next);
    draftOf = t;
    turns.push(t);
    shot.enter();
    shot.setActive(id);
    sync();
  }
  window.poohDirector = {
    phoneDraft,
    reading: () => [...turns].reverse().find((t) => t.watched?.length)?.watched || [],
    here,
    placing: () => placing,
    contact,
    send,
    load,
    context,
    info: () => ({
      tab,
      busy,
      turns: turns.length,
      draft: !!draftOf,
      last: turns[turns.length - 1] || null
    })
  };
})();
