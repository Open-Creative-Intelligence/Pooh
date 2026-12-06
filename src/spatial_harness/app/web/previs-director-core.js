/* What the director agent may do to a play, as a closed list of operations. The agent writes data only; this file turns
   it into a changed copy of the play, says what changed in plain words, and reports every problem (unknown names, no
   floor, walls in the way, impossible speed) so a reply is never applied blindly. Pure: the page passes floor and walls.
   A place is [x,y,z], {"mark":n,"index":i?,"offset":[dx,dy,dz]?} (offset in metres) or {"actor":id,"t":s?,"offset":[..]?}. */
(function (root) {
  const finite = (v) => typeof v === 'number' && Number.isFinite(v),
    xyz = (v) =>
      Array.isArray(v) && v.length === 3 && v.every((v) => finite(v) && Math.abs(v) <= 1e6),
    clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const TEXT = {
    zh: {
      add: '加演员 {}',
      remove: '删演员 {}',
      walk: '{}：{}–{} s 走到新位置，{}',
      act: '{}：{} s 起 {}',
      crowd: '加群众 {}（{} 人）',
      crowdset: '改群众 {}',
      crowdgone: '删群众 {}',
      cam: '加机位 {}（{}）',
      camset: '改机位 {}（{}）',
      camgone: '删机位 {}',
      cuts: '镜头表：{}',
      length: '总长 {}',
      shift: '{}：{} s 之后{} {} s',
      later: '推迟',
      stay: '{}：{} s 之后的安排去掉',
      set: '设置：{}',
      rename: '改 {}',
      setmove: '布景：挪动 {}',
      setturn: '布景：转动 {}',
      sethide: '布景：藏起 {}',
      setshow: '布景：显示 {}',
      setreset: '布景：{} 放回原处',
      prop: '加 {}',
      propset: '改 {}',
      propgone: '拿走 {}',
      propmove: '{}：{}–{} s 移动',
      hideon: '隐藏原来的动画',
      hideoff: '显示原来的动画',
      tall: '竖屏 9:16',
      wide: '横屏 16:9',
      person: '一人高 = {} 单位',
      sooner: '提前',
      frame: '机位 {} 重新构图（{}）',
      keys: '{} 个关键帧',
      fixed: '固定',
      follow: '{}，跟着{}',
      pov: '{}的主观视角',
      aim: '盯着{}',
      auto: '自动'
    },
    en: {
      add: 'Add actor {}',
      remove: 'Delete actor {}',
      walk: '{}: walks {}–{} s, then {}',
      act: '{}: from {} s {}',
      crowd: 'Add crowd {} ({} people)',
      crowdset: 'Change crowd {}',
      crowdgone: 'Delete crowd {}',
      cam: 'Add camera {} ({})',
      camset: 'Change camera {} ({})',
      camgone: 'Delete camera {}',
      cuts: 'Shot list: {}',
      length: 'Length {}',
      shift: '{}: from {} s {} by {} s',
      later: 'later',
      stay: '{}: nothing after {} s',
      set: 'Setting: {}',
      rename: 'Change {}',
      setmove: 'Set: move {}',
      setturn: 'Set: turn {}',
      sethide: 'Set: hide {}',
      setshow: 'Set: show {}',
      setreset: 'Set: put {} back',
      prop: 'Add {}',
      propset: 'Change {}',
      propgone: 'Remove {}',
      propmove: '{}: moves {}–{} s',
      hideon: 'hide existing animation',
      hideoff: 'show existing animation',
      tall: 'portrait 9:16',
      wide: 'landscape 16:9',
      person: 'a person is {} units tall',
      sooner: 'sooner',
      frame: 'Reframe camera {} ({})',
      keys: '{} keys',
      fixed: 'static',
      follow: '{}, follows {}',
      pov: 'through the eyes of {}',
      aim: 'aims at {}',
      auto: 'automatic'
    }
  };
  const PACE = { slow: 0.9, walk: 1.35, fast: 2, run: 3.2 };
  /* ctx: {marks, instruction, thingAt(thing,t)→where it is, group(id)→a thing of the set, lang, floor(x,z,y,reach)→y|null, wall(p,q)→bool, underground(p)→bool, newId(prefix)} */
  function apply(S, source, ops, ctx) {
    const doc = JSON.parse(JSON.stringify(source)),
      refs = new Map(),
      changes = [],
      errors = [],
      warnings = [],
      u = doc.scale.units,
      L = TEXT[ctx.lang] || TEXT.zh;
    const say = (k, ...v) => {
      let i = 0;
      changes.push(L[k].replace(/\{\}/g, () => v[i++]));
    };
    const fail = (m) => {
        throw Error(m);
      },
      id = (v) => refs.get(v) || v,
      actor = (v) => doc.actors.find((a) => a.id === id(v)) || fail('unknown actor ' + v),
      camera = (v) => doc.cameras.find((c) => c.id === id(v)) || fail('unknown camera ' + v),
      crowd = (v) => doc.crowds.find((c) => c.id === id(v)) || fail('unknown crowd ' + v);
    const prop = (v) => doc.props.find((p) => p.id === id(v)) || fail('unknown prop ' + v);
    const mark = (n) => ctx.marks.find((m) => m.n === n) || fail('unknown mark ' + n),
      time = (t, name = 't') =>
        finite(t) && t >= 0 && t <= S.MAX_TIME
          ? Math.round(t * 100) / 100
          : fail(name + ' must be 0–60 s');
    const text = (v, d) => {
        v = String(v ?? d)
          .trim()
          .slice(0, 40);
        return v || d;
      },
      num = (v, a, b, d) =>
        v === undefined || v === null ? d : finite(v) ? clamp(v, a, b) : fail('a number is wrong');
    const pick = (v, list, d, what) =>
      v === undefined || v === null ? d : list.includes(v) ? v : fail('unknown ' + what + ' ' + v);
    function tierLabel(target) {
      return (
        target.name +
        ' · ' +
        { one: '1 块', two: '2 块', full: '完整', auto: '自动' }[target.representation]
      );
    }
    function tier(o, target) {
      if (o.representation === undefined) return;
      if (!S.TIERS.includes(o.representation)) fail('unknown representation ' + o.representation);
      target.representation = o.representation;
    }
    function centre(p) {
      return [0, 1, 2].map((k) => p.reduce((s, q) => s + q[k], 0) / p.length);
    }
    function place(v, standing = false) {
      let p;
      if (xyz(v)) p = v.slice();
      else if (v && v.mark !== undefined) {
        const m = mark(v.mark);
        if (m.prop && m.kind === 'point' && doc.props.some((x) => x.id === m.prop))
          p = S.propAt(
            doc.props.find((x) => x.id === m.prop),
            finite(v.t) ? v.t : m.t || 0,
            u
          ).position;
        else if (m.actor && m.kind === 'point' && doc.actors.some((a) => a.id === m.actor))
          p = S.track(
            doc.actors.find((a) => a.id === m.actor).keys,
            finite(v.t) ? v.t : m.t || 0,
            u
          ).position;
        else {
          const list = standing && m.stand ? m.stand : m.points;
          if (!list.length)
            fail('mark ' + v.mark + ' is on the picture and has nothing in the set behind it');
          p =
            m.kind === 'area'
              ? centre(list)
              : list[v.index ?? (m.kind === 'arrow' || m.kind === 'line' ? list.length - 1 : 0)];
          if (!p) fail('mark ' + v.mark + ' has no such index');
          p = p.slice();
        }
      } else if (v && v.prop !== undefined)
        p = S.propAt(prop(v.prop), finite(v.t) ? v.t : 0, u).position;
      else if (v && v.actor !== undefined) {
        const a = actor(v.actor);
        p = S.track(a.keys, finite(v.t) ? v.t : 0, u).position;
      } else fail('a place must be [x,y,z], a mark, an actor or a prop');
      if (v.offset !== undefined) {
        if (!xyz(v.offset)) fail('offset must be three numbers');
        p = p.map((x, i) => x + v.offset[i] * u);
      }
      return p;
    }
    function ground(p, who) {
      const y = ctx.floor(p[0], p[2], p[1], 1.2 * u);
      if (y === null) {
        warnings.push(`${who}: no floor at [${p.map((v) => v.toFixed(2)).join(', ')}]`);
        return p;
      }
      return [p[0], y, p[2]];
    }
    const heading = (from, to) =>
      Math.round((Math.atan2(to[0] - from[0], to[2] - from[2]) * 180) / Math.PI);
    /* face: "camera", an actor id, or a place. Returns {look, yaw}. */
    function facing(v, a, at) {
      if (v === undefined || v === null) return { look: null, yaw: null };
      if (v === 'camera') return { look: 'camera', yaw: null };
      if (typeof v === 'string' || (v.actor !== undefined && v.offset === undefined)) {
        const b = actor(typeof v === 'string' ? v : v.actor);
        if (b === a) fail('an actor cannot look at itself');
        return { look: b.id, yaw: null };
      }
      if (v.mark !== undefined) {
        const m = mark(v.mark);
        if (m.actor && m.actor !== a?.id && doc.actors.some((x) => x.id === m.actor))
          return { look: m.actor, yaw: null };
        if (m.kind === 'arrow' && v.index === undefined)
          return { look: null, yaw: heading(m.points[0], m.points[1]) };
      }
      return { look: null, yaw: heading(at, place(v)) };
    }
    const actName = (x) => S.ACT_NAMES[ctx.lang === 'en' ? 'en' : 'zh'][x];
    // "phone" means the hands: a person who sits stays sitting. Other acts are the whole body and free the hands.
    function doing(k, act, hands) {
      if (act !== undefined && act !== null) {
        if (S.HANDS.includes(act)) {
          k.hands = act;
          if (S.HANDS.includes(k.act)) k.act = 'stand';
        } else {
          k.act = act;
          k.hands = null;
        }
      }
      if (hands !== undefined) k.hands = pick(hands, S.HANDS, null, 'hands');
    }
    const headAt = (a, t) => {
      const q = S.track(a.keys, t, u),
        act = a.keys[q.key].act,
        low = q.act === 'walk' ? 1 : S.LOW[act] || (S.SEATED.has(act) ? 0.78 : 1);
      return [q.position, a.height * u * low];
    };
    const doText = (k) =>
      [k.act === 'stand' && k.hands ? '' : actName(k.act), k.hands ? actName(k.hands) : '']
        .filter(Boolean)
        .join('·');
    function putKey(a, t, fields) {
      let k = a.keys.find((k) => Math.abs(k.t - t) < 0.051);
      if (!k) {
        const s = S.track(a.keys, t, u);
        k = {
          t,
          position: s.position,
          act: s.act === 'walk' ? 'stand' : s.act,
          hands: a.keys[s.key].hands,
          look: a.keys[s.key].look,
          yaw: null
        };
        a.keys.push(k);
        a.keys.sort((m, n) => m.t - n.t);
      }
      return Object.assign(k, fields);
    }
    function walls(a, from, to) {
      for (let i = 1; i < a.keys.length; i++) {
        const p = a.keys[i - 1],
          q = a.keys[i];
        if (q.t < from - 1e-6 || p.t > to + 1e-6 || S.dist(p.position, q.position) < 0.1 * u)
          continue;
        if (ctx.wall(p.position, q.position))
          warnings.push(
            `${a.name}: the walk ${p.t.toFixed(1)}–${q.t.toFixed(1)} s goes through a wall or object`
          );
        const v = S.legSpeed(a, i, u);
        if (v > 7)
          warnings.push(
            `${a.name}: ${v.toFixed(1)} m/s at ${p.t.toFixed(1)}–${q.t.toFixed(1)} s is too fast for a person`
          );
      }
    }
    function camKeys(list, name) {
      if (!Array.isArray(list) || !list.length || list.length > 60)
        fail('camera keys must be a list');
      let last = -1;
      return list.map((k) => {
        const t = time(k.t);
        if (t <= last) fail('camera key times must increase');
        last = t;
        let p = place(k.at);
        if (finite(k.height)) {
          const y = ctx.floor(p[0], p[2], p[1], 2.5 * u);
          p = [p[0], (y ?? p[1]) + clamp(k.height, 0.05, 60) * u, p[2]];
        }
        let aim;
        const g = k.look_at;
        if (g && g.actor !== undefined && !g.offset) {
          const a = actor(g.actor),
            [q, tall] = headAt(a, t);
          aim = [
            q[0],
            q[1] + tall * (g.part === 'full' ? 0.55 : g.part === 'body' ? 0.72 : 0.92),
            q[2]
          ];
        } else aim = place(g);
        if (Math.hypot(...p.map((v, i) => v - aim[i])) < 0.05 * u)
          fail('a camera and what it looks at are at the same place');
        if (ctx.underground?.(p)) warnings.push(`${name}: the camera is below the floor at ${t} s`);
        return {
          id: ctx.newId('k'),
          name: '',
          t,
          position: p,
          target: aim,
          focal: Math.round(num(k.focal, 14, 135, 35)),
          ease: pick(k.ease, ['smooth', 'linear'], 'smooth', 'ease'),
          roll: num(k.roll, -90, 90, 0)
        };
      });
    }
    const SIDE = {
      front: 0,
      front_left: 40,
      front_right: -40,
      left: 90,
      right: -90,
      back: 180,
      back_left: 140,
      back_right: -140
    };
    // Whom a camera goes with: an actor, or (by mark or object id) someone or something already in the set.
    function whom(v) {
      const x =
        v.object ??
        (v.actor && typeof v.actor === 'object'
          ? v.actor
          : typeof v.actor === 'string' && !doc.actors.some((a) => a.id === id(v.actor))
            ? v.actor
            : undefined);
      if (x !== undefined) {
        const m = x && x.mark !== undefined ? mark(x.mark) : null;
        if (m?.actor) return { actor: actor(m.actor), thing: null };
        const g = m ? m.group : ctx.group?.(x);
        if (!g || g.floor)
          fail('that is not someone or something in the set: ' + JSON.stringify(x));
        return { actor: null, thing: { id: g.id, name: g.name, nodes: g.nodes.slice() } };
      }
      return { actor: actor(v.actor), thing: null };
    }
    const pathOf = (c) =>
      c.thing
        ? (t) => ctx.thingAt?.(c.thing, t) || { position: [0, 0, 0], height: 1.7 * u, yaw: null }
        : (t) => {
            const q = S.track(c.actor.keys, t, u);
            return {
              position: q.position,
              height: c.actor.height * u,
              yaw: S.heading(
                c.actor,
                t,
                (l, at) => {
                  const b = doc.actors.find((x) => x.id === l);
                  return b ? S.track(b.keys, at, u).position : null;
                },
                u
              )
            };
          };
    function follow(v) {
      if (v === null) return null;
      const w = whom(v),
        mode = pick(v.mode, ['aim', 'follow', 'pov'], 'follow', 'follow mode'),
        size = pick(v.size, Object.keys(S.SIZES), 'mid', 'size');
      const side =
          v.side === undefined || v.side === null
            ? null
            : (SIDE[v.side] ?? fail('unknown side ' + v.side)),
        t = num(v.t, 0, S.MAX_TIME, 0),
        yaw = ((pathOf(w)(t).yaw ?? 0) * 180) / Math.PI,
        given = v.angle !== undefined && v.angle !== null;
      const angle =
        ((((Math.round(
          side !== null ? yaw + side : num(v.angle, -360, 360, mode === 'pov' ? yaw : yaw + 30)
        ) +
          180) %
          360) +
          360) %
          360) -
        180;
      let over = null;
      if (size === 'over') {
        over =
          v.over !== undefined && v.over !== null
            ? actor(v.over).id
            : (doc.actors.find((b) => b !== w.actor)?.id ??
              fail('an over-the-shoulder shot needs two actors'));
        if (w.actor && over === w.actor.id) fail('over and actor are the same person');
      }
      // A point of view shows what the person really looks at. It is only turned to something else when the director says so.
      const told =
          /看|盯|望|瞧|瞄|注视|视线|目光|look|watch|star(e|ing)|gaze|eyes? on|follow(s|ing)? .* with/i.test(
            ctx.instruction || ''
          ),
        wanted = !(mode === 'pov' && !told);
      const look =
        v.look_at === undefined || v.look_at === null || !wanted
          ? null
          : ((l) => doc.props.find((p) => p.id === id(l))?.id ?? actor(l).id)(
              typeof v.look_at === 'object'
                ? (v.look_at.prop ??
                    v.look_at.actor ??
                    (v.look_at.mark !== undefined
                      ? mark(v.look_at.mark).prop || mark(v.look_at.mark).actor
                      : null))
                : v.look_at
            );
      if (look && w.actor && look === w.actor.id) fail('a point of view cannot look at itself');
      // Where a point of view looks, over time: only what the director said, or what the original video was seen to show.
      let gaze = null;
      if (v.gaze !== undefined && v.gaze !== null) {
        if (mode !== 'pov') fail('gaze belongs to a pov');
        if (!Array.isArray(v.gaze) || v.gaze.length > 40) fail('gaze must be a list');
        const self = w.thing?.id ?? w.actor.id,
          saw = (at) =>
            (ctx.watched || []).some(
              (m) => Math.abs(m.t - at) <= 1.6 && m.people.some((p) => p.who === self && p.looks_at)
            );
        gaze = [];
        for (const g of v.gaze.slice().sort((a, b) => a.t - b.t)) {
          const at = num(g?.t, 0, S.MAX_TIME, 0);
          if (gaze.length && at <= gaze[gaze.length - 1].t) continue;
          if (g.at !== null && g.at !== undefined && !told && !saw(at)) {
            warnings.push(
              `gaze at ${at} s: neither the director nor your reading of the original video says where they look then`
            );
            gaze.push({ t: at, look: null, thing: null, point: null });
            continue;
          }
          const x = g.at,
            e = { t: at, look: null, thing: null, point: null };
          if (x !== null && x !== undefined) {
            const m = x && x.mark !== undefined && !x.offset ? mark(x.mark) : null,
              key = m
                ? m.prop || m.actor || null
                : typeof x === 'string'
                  ? id(x)
                  : typeof x.actor === 'string'
                    ? id(x.actor)
                    : typeof x.prop === 'string'
                      ? id(x.prop)
                      : null,
              set =
                m?.group && !m.group.floor
                  ? m.group
                  : typeof x === 'string' || x.object !== undefined
                    ? ctx.group?.(x.object ?? x)
                    : null;
            if (
              key &&
              (doc.props.some((p) => p.id === key) || doc.actors.some((a) => a.id === key))
            )
              e.look = key;
            else if (set) e.thing = { id: set.id, name: set.name, nodes: set.nodes.slice() };
            else if (typeof x === 'string') fail('unknown place to look at ' + x);
            else e.point = place(x);
            if ((e.look || e.thing?.id) === self) fail('a point of view cannot look at itself');
          }
          gaze.push(e);
        }
        if (!gaze.length) gaze = null;
      }
      return {
        ...(gaze ? { gaze } : {}),
        mode,
        actor: w.actor?.id ?? null,
        thing: w.thing,
        look: gaze ? null : look,
        over,
        size,
        angle,
        lift: num(v.lift, -3, 10, 0),
        zoom: num(v.zoom, 0.3, 3, 1),
        focal: Math.round(
          num(
            v.focal,
            14,
            135,
            mode === 'pov' ? 28 : size === 'close' ? 65 : size === 'wide' ? 24 : 35
          )
        )
      };
    }
    const whoName = (f) => (f.thing ? f.thing.name : doc.actors.find((a) => a.id === f.actor).name);
    /* "Look at this person" means all the time, not where they were at the key: such a camera keeps aiming at them. */
    const aiming = (o, was) => {
      if (o.follow !== undefined) return o.follow ? follow(o.follow) : null;
      if (!o.keys) return was;
      const who = o.keys.map((k) =>
        k.look_at?.actor !== undefined && !k.look_at.offset && k.look_at.t === undefined
          ? id(k.look_at.actor)
          : null
      );
      if (!who[0] || who.some((v) => v !== who[0])) return null;
      const part = o.keys[o.keys.length - 1].look_at.part;
      return follow({
        actor: who[0],
        mode: 'aim',
        size: part === 'full' ? 'full' : part === 'body' ? 'mid' : 'close'
      });
    };
    const fixedTo = (c) => c.follow && c.follow.mode !== 'aim';
    const camText = (c) =>
      c.follow?.mode === 'pov'
        ? L.pov.replace('{}', whoName(c.follow))
        : c.follow?.mode === 'follow'
          ? L.follow
              .replace('{}', ctx.sizes?.[c.follow.size] || c.follow.size)
              .replace('{}', whoName(c.follow))
          : c.follow
            ? L.aim.replace('{}', whoName(c.follow))
            : c.keys.length > 1
              ? L.keys.replace('{}', c.keys.length)
              : L.fixed;
    const ref = (op, real) => {
      if (op.ref !== undefined) {
        if (typeof op.ref !== 'string' || !/^[\w-]{1,40}$/.test(op.ref)) fail('bad ref');
        refs.set(op.ref, real);
      }
    };
    function setEdit(v) {
      const g =
        v && typeof v === 'object' && v.mark !== undefined
          ? mark(v.mark).group
          : typeof v === 'string'
            ? ctx.group?.(v) || doc.set.find((e) => e.id === v)
            : null;
      if (!g) fail('that is not a thing of the set: ' + JSON.stringify(v));
      if (g.floor) fail('the ground cannot be moved');
      const was = doc.set.find((e) => e.id === g.id);
      return (
        was || {
          id: g.id,
          name: g.name,
          nodes: g.nodes.slice(),
          pivot: g.pivot || [(g.min[0] + g.max[0]) / 2, g.min[1], (g.min[2] + g.max[2]) / 2],
          move: [0, 0, 0],
          yaw: 0,
          hidden: false
        }
      );
    }
    function keepEdit(e) {
      if (!doc.set.includes(e)) {
        if (doc.set.length >= 80) fail('too many changes to the set');
        doc.set.push(e);
      }
      if (!e.representation && !e.hidden && !e.yaw && e.move.every((v) => Math.abs(v) < 1e-9))
        doc.set = doc.set.filter((x) => x !== e);
    }
    /* A stand-in built from simple shapes, in metres, floor at y 0, facing +Z. */
    function shapes(list) {
      if (!Array.isArray(list) || !list.length || list.length > 40)
        fail('parts must be a list of 1–40 shapes');
      return list.map((q) => {
        if (!q || !S.SHAPES.includes(q.shape)) fail('unknown shape ' + q?.shape);
        const three = (v, d, a, b, what) =>
          v === undefined
            ? d
            : xyz(v) && v.every((x) => x >= a && x <= b)
              ? v.slice()
              : fail('bad ' + what);
        return {
          shape: q.shape,
          size: three(q.size, null, 0.002, 60, 'size') || fail('a part needs a size'),
          at: three(q.at, [0, 0, 0], -60, 60, 'at'),
          rot: three(q.rot, [0, 0, 0], -360, 360, 'rot'),
          color: /^#[0-9a-f]{6}$/i.test(q.color || '') ? q.color : '#b9b4ab'
        };
      });
    }
    const held = (o) =>
      o.held_by === undefined
        ? undefined
        : o.held_by === null
          ? null
          : { actor: actor(o.held_by).id, hand: pick(o.hand, ['left', 'right'], 'right', 'hand') };
    const turn = (v, at, d) => {
      if (v === undefined || v === null) return d;
      const f =
        v === 'camera'
          ? null
          : facing(typeof v === 'string' ? { actor: v, offset: [0, 0, 0] } : v, null, at);
      return f?.yaw ?? d;
    };
    const DO = {
      /* Things of the set, by a mark on them or their id in the object list. Only this play shows the change. */
      set_move(o) {
        const e = setEdit(o.object);
        let by = [0, 0, 0];
        const at = e.pivot.map((v, i) => v + e.move[i]);
        if (o.to !== undefined) {
          const q = ground(place(o.to, true), e.name);
          by = [q[0] - at[0], q[1] - at[1], q[2] - at[2]];
        } else if (o.by !== undefined) {
          if (!xyz(o.by)) fail('by must be three numbers in metres');
          by = o.by.map((v) => v * u);
        }
        if (o.to !== undefined || o.by !== undefined) {
          e.move = e.move.map((v, i) => v + by[i]);
          say('setmove', e.name);
        }
        if (o.yaw !== undefined) {
          e.yaw = ((((e.yaw + num(o.yaw, -360, 360, 0) + 180) % 360) + 360) % 360) - 180;
          say('setturn', e.name);
        }
        if (o.to === undefined && o.by === undefined && o.yaw === undefined)
          fail('set_move needs to, by or yaw');
        e.hidden = false;
        keepEdit(e);
      },
      set_hide(o) {
        const e = setEdit(o.object);
        e.hidden = o.hidden !== false;
        keepEdit(e);
        say(e.hidden ? 'sethide' : 'setshow', e.name);
      },
      set_reset(o) {
        const e = setEdit(o.object);
        doc.set = doc.set.filter((x) => x.id !== e.id);
        say('setreset', e.name);
      },
      prop_add(o) {
        if (doc.props.length >= 60) fail('too many props');
        const h = held(o),
          at =
            o.at === undefined && h
              ? S.track(actor(o.held_by).keys, 0, u).position
              : ground(place(o.at, true), o.name || 'prop');
        const p = {
          id: ctx.newId('p'),
          name: text(o.name, 'Prop'),
          parts: shapes(o.parts),
          keys: [{ t: 0, position: at, yaw: turn(o.face, at, num(o.yaw, -360, 360, 0)) }],
          held: h || null
        };
        doc.props.push(p);
        ref(o, p.id);
        say('prop', p.name);
      },
      prop_set(o) {
        const p = prop(o.prop);
        if (o.name !== undefined) p.name = text(o.name, p.name);
        if (o.parts !== undefined) p.parts = shapes(o.parts);
        if (o.at !== undefined)
          p.keys = [{ t: 0, position: ground(place(o.at, true), p.name), yaw: p.keys[0].yaw }];
        if (o.face !== undefined || o.yaw !== undefined)
          for (const k of p.keys) k.yaw = turn(o.face, k.position, num(o.yaw, -360, 360, k.yaw));
        const h = held(o);
        if (h !== undefined) p.held = h;
        say('propset', p.name);
      },
      prop_move(o) {
        const p = prop(o.prop),
          start = time(o.start ?? 0, 'start'),
          from = S.propAt(p, start, u).position,
          via = Array.isArray(o.to) && !xyz(o.to) ? o.to : [o.to];
        let pts = [from];
        for (const v of via)
          if (v && v.mark !== undefined && v.index === undefined && mark(v.mark).kind === 'line')
            pts.push(...(mark(v.mark).stand || mark(v.mark).points).map((x) => x.slice()));
          else pts.push(place(v, true));
        pts = S.simplify(
          pts.map((x, i) => (i ? ground(x, p.name) : x)),
          0.15 * u
        );
        const total = pts.slice(1).reduce((s, x, i) => s + S.dist(x, pts[i]), 0) / u;
        if (total < 1e-4) fail(p.name + ' does not move'); // a flinch of a few centimetres is a real beat, and an uncalibrated set may be a miniature
        const end =
          o.arrive !== undefined && o.arrive !== null
            ? time(o.arrive, 'arrive')
            : start + Math.max(0.3, total / num(o.speed, 0.05, 40, 1.2));
        if (end > S.MAX_TIME) fail(p.name + ' would arrive after 60 s');
        if (end - start < 0.1) fail('arrive must be after start');
        const old = p.keys.filter((k) => k.t < start - 0.051),
          out = [{ t: start, position: from, yaw: (S.propAt(p, start, u).yaw * 180) / Math.PI }];
        let run = 0;
        for (let i = 1; i < pts.length; i++) {
          run += S.dist(pts[i], pts[i - 1]) / u;
          const last = i === pts.length - 1,
            t = Math.round((start + ((end - start) * run) / total) * 100) / 100;
          if (t - out[out.length - 1].t < 0.1 && !last) continue;
          out.push({
            t,
            position: pts[i],
            yaw: last
              ? turn(o.face, pts[i], heading(pts[i - 1], pts[i]))
              : heading(pts[i - 1], pts[i])
          });
        }
        p.keys = [...old, ...out];
        p.held = null;
        say('propmove', p.name, start.toFixed(1), end.toFixed(1));
      },
      prop_remove(o) {
        const p = prop(o.prop);
        for (const c of doc.cameras) if (c.follow?.look === p.id) c.follow.look = null;
        doc.props = doc.props.filter((x) => x !== p);
        say('propgone', p.name);
      },
      person_representation(o) {
        const group =
          typeof o.person === 'string'
            ? ctx.group?.(o.person)
            : o.person?.mark !== undefined
              ? mark(o.person.mark).group
              : null;
        if (!group?.person || !S.TIERS.includes(o.representation))
          fail('choose a white-model person and a valid representation');
        const e = setEdit(o.person);
        tier(o, e);
        keepEdit(e);
        changes.push(tierLabel(e));
      },
      actor_add(o) {
        const body = pick(o.body, S.BODIES, 'man', 'body'),
          used = new Set(doc.actors.map((a) => a.color)),
          at = ground(place(o.at, true), o.name || 'actor');
        const a = {
          id: ctx.newId('a'),
          name: text(o.name, 'Actor'),
          color: /^#[0-9a-f]{6}$/i.test(o.color || '')
            ? o.color
            : S.COLORS.find((c) => !used.has(c)) || S.COLORS[doc.actors.length % S.COLORS.length],
          height: num(o.height, 0.6, 2.2, ctx.heights?.[body] || 1.7),
          body,
          keys: []
        };
        if (doc.actors.length >= S.MAX_ACTORS) fail('too many actors');
        a.keys = [{ t: 0, position: at, act: 'stand', hands: null, ...facing(o.face, a, at) }];
        doing(a.keys[0], pick(o.act, S.ACTS, undefined, 'act'), o.hands);
        tier(o, a);
        doc.actors.push(a);
        ref(o, a.id);
        say('add', a.name);
      },
      actor_set(o) {
        const a = actor(o.actor);
        tier(o, a);
        if (o.name !== undefined) a.name = text(o.name, a.name);
        a.body = pick(o.body, S.BODIES, a.body, 'body');
        a.height = num(o.height, 0.6, 2.2, a.height);
        if (o.color !== undefined)
          a.color = /^#[0-9a-f]{6}$/i.test(o.color) ? o.color : fail('bad colour');
        if (o.representation !== undefined) changes.push(tierLabel(a));
        else say('rename', a.name);
      },
      actor_remove(o) {
        const a = actor(o.actor);
        S.removeActor(doc, a.id);
        say('remove', a.name);
      },
      move(o) {
        const a = actor(o.actor),
          start = time(o.start ?? 0, 'start'),
          from = S.track(a.keys, start, u).position,
          via = Array.isArray(o.to) && !xyz(o.to) ? o.to : [o.to];
        let pts = [from];
        for (const v of via) {
          if (v && v.mark !== undefined && v.index === undefined && mark(v.mark).kind === 'line') {
            const m = mark(v.mark);
            pts.push(...(m.stand || m.points).map((p) => p.slice()));
          } else pts.push(place(v, true));
        }
        pts = pts.map((p, i) => (i ? ground(p, a.name) : p));
        pts = S.simplify(pts, 0.15 * u);
        if (pts.length < 2 || pts.slice(1).every((p, i) => S.dist(p, pts[i]) < 0.05 * u))
          fail(a.name + ' does not move');
        const total = pts.slice(1).reduce((s, p, i) => s + S.dist(p, pts[i]), 0) / u,
          speed = PACE[pick(o.pace, Object.keys(PACE), 'walk', 'pace')],
          end =
            o.arrive !== undefined && o.arrive !== null
              ? time(o.arrive, 'arrive')
              : start + Math.max(0.3, total / speed);
        if (end > S.MAX_TIME) fail(a.name + ' would arrive after 60 s');
        if (end - start < 0.1) fail('arrive must be after start');
        const here = a.keys.find((k) => Math.abs(k.t - start) < 0.051),
          old = a.keys.filter((k) => k.t < start - 0.051),
          later = o.keep_after ? a.keys.filter((k) => k.t > end + 0.051) : [],
          act = pick(o.act, S.ACTS, 'stand', 'act'),
          during = pick(o.during, S.HANDS, null, 'during act'),
          end_ = { act: 'stand', hands: null };
        doing(end_, act, o.hands);
        const first = {
            t: start,
            position: from,
            act: here && !S.HANDS.includes(here.act) ? here.act : 'stand',
            hands:
              during || (here && S.HANDS.includes(here.act) ? here.act : here ? here.hands : null),
            look: here ? here.look : null,
            yaw: here ? here.yaw : null
          },
          out = [first];
        let run = 0;
        for (let i = 1; i < pts.length; i++) {
          run += S.dist(pts[i], pts[i - 1]) / u;
          const last = i === pts.length - 1,
            t = Math.round((start + ((end - start) * run) / total) * 100) / 100;
          if (t - out[out.length - 1].t < 0.1 && !last) continue;
          out.push({
            t,
            position: pts[i],
            act: last ? end_.act : 'stand',
            hands: last ? end_.hands : during,
            ...(last ? facing(o.face, a, pts[i]) : { look: null, yaw: null })
          });
        }
        a.keys = [...old, ...out, ...later];
        walls(a, start, end);
        say('walk', a.name, start.toFixed(1), end.toFixed(1), doText(end_));
      },
      face(o) {
        const target = o.to ?? o.face ?? o.at;
        if (target == null) fail('face needs a target');
        DO.act({ ...o, face: target });
      },
      act(o) {
        const a = actor(o.actor),
          t = time(o.t ?? 0),
          act = pick(o.act, S.ACTS, undefined, 'act'),
          k = putKey(a, t, {});
        doing(k, act, o.hands);
        if (o.face !== undefined) Object.assign(k, facing(o.face, a, k.position));
        say('act', a.name, t.toFixed(1), doText(k));
      },
      crowd_add(o) {
        const at = ground(place(o.at, true), o.name || 'crowd'),
          f = facing(o.face, null, at),
          c = {
            id: ctx.newId('g'),
            name: text(o.name, 'Crowd'),
            position: at,
            yaw: f.yaw ?? 0,
            rows: Math.round(num(o.rows, 1, 20, 3)),
            cols: Math.round(num(o.cols, 1, 20, 4)),
            spacing: num(o.spacing, 0.5, 5, 1.2),
            jitter: num(o.jitter, 0, 1, 0.5),
            seed: Math.abs(Math.floor(at[0] * 97 + at[2] * 31 + doc.crowds.length * 13)) % 1e6,
            act: pick(o.act, [...S.ACTS, 'mix'], 'mix', 'act'),
            body: pick(o.body, [...S.BODIES, 'mix'], 'mix', 'body'),
            color: null
          };
        tier(o, c);
        doc.crowds.push(c);
        ref(o, c.id);
        say('crowd', c.name, c.rows * c.cols);
      },
      crowd_set(o) {
        const c = crowd(o.crowd);
        tier(o, c);
        if (o.at !== undefined) c.position = ground(place(o.at, true), c.name);
        if (o.face !== undefined) c.yaw = facing(o.face, null, c.position).yaw ?? c.yaw;
        if (o.name !== undefined) c.name = text(o.name, c.name);
        for (const [k, a, b] of [
          ['rows', 1, 20],
          ['cols', 1, 20],
          ['spacing', 0.5, 5],
          ['jitter', 0, 1]
        ])
          if (o[k] !== undefined)
            c[k] =
              k === 'rows' || k === 'cols'
                ? Math.round(num(o[k], a, b, c[k]))
                : num(o[k], a, b, c[k]);
        c.act = pick(o.act, [...S.ACTS, 'mix'], c.act, 'act');
        c.body = pick(o.body, [...S.BODIES, 'mix'], c.body, 'body');
        if (o.representation !== undefined) changes.push(tierLabel(c));
        else say('crowdset', c.name);
      },
      crowd_remove(o) {
        const c = crowd(o.crowd);
        doc.crowds = doc.crowds.filter((x) => x !== c);
        say('crowdgone', c.name);
      },
      camera_add(o) {
        if (doc.cameras.length >= S.MAX_CAMERAS) fail('too many cameras');
        const own = o.source ? ctx.source?.() || fail('this project has no source camera') : null,
          c = {
            id: ctx.newId('c'),
            name: text(o.name, 'Camera'),
            keys: own || (o.keys ? camKeys(o.keys, o.name || 'camera') : []),
            follow: own ? null : aiming(o, null)
          };
        if (!c.keys.length && !fixedTo(c)) fail('a camera needs keys, or to follow an actor');
        doc.cameras.push(c);
        ref(o, c.id);
        say('cam', c.name, camText(c));
      },
      camera_set(o) {
        const c = camera(o.camera);
        if (o.name !== undefined) c.name = text(o.name, c.name);
        if (o.keys) c.keys = camKeys(o.keys, c.name);
        c.follow = aiming(o, c.follow);
        if (!c.keys.length && !fixedTo(c)) fail('a camera needs keys, or to follow an actor');
        say('camset', c.name, camText(c));
      },
      camera_remove(o) {
        const c = camera(o.camera);
        S.removeCamera(doc, c.id);
        say('camgone', c.name);
      },
      /* Same performance, earlier or later. */
      shift(o) {
        const a = actor(o.actor),
          from = time(o.from ?? 0, 'from'),
          by =
            finite(o.by) && Math.abs(o.by) <= 30 && Math.abs(o.by) >= 0.05
              ? o.by
              : fail('by must be seconds');
        const i = a.keys.findIndex((k) => k.t >= from - 0.051);
        if (i < 0) fail(a.name + ' does nothing after ' + from + ' s');
        if (i === 0 && by !== 0 && from <= a.keys[0].t)
          fail('the first moment of an actor cannot move');
        if (a.keys[i].t + by < a.keys[i - 1].t + 0.1)
          fail(
            `${a.name} can be at most ${(a.keys[i].t - a.keys[i - 1].t - 0.1).toFixed(1)} s sooner there`
          );
        if (a.keys[a.keys.length - 1].t + by > S.MAX_TIME) fail('that is after 60 s');
        for (let k = i; k < a.keys.length; k++)
          a.keys[k].t = Math.round((a.keys[k].t + by) * 100) / 100;
        walls(a, from + Math.min(0, by), a.keys[a.keys.length - 1].t);
        say('shift', a.name, from.toFixed(1), by > 0 ? L.later : L.sooner, Math.abs(by).toFixed(1));
      },
      /* Put a person's head at a place in the picture (x, y from the top left, 0–1) and at a share of its height. */
      reframe(o) {
        const c = camera(o.camera),
          a = actor(o.subject),
          t = time(o.t ?? 0),
          head = (([p, tall]) => [p[0], p[1] + tall * 0.92, p[2]])(headAt(a, t)),
          aspect = doc.portrait ? 9 / 16 : 16 / 9;
        if (c.follow?.mode === 'pov') fail('a point-of-view camera is moved by turning the actor');
        if (c.follow?.mode === 'follow') {
          if (o.x !== undefined || o.y !== undefined || o.side !== undefined)
            fail('a following camera can only be reframed by head; give it keys first');
          c.follow.zoom = clamp(
            num(o.head, 0.02, 0.9, (0.145 * S.PERSON) / S.SIZES[c.follow.size].frame) /
              ((0.145 * S.PERSON) / S.SIZES[c.follow.size].frame),
            0.3,
            3
          );
          say('frame', c.name, Math.round(o.head * 100) + '%');
          return;
        }
        if (!c.keys.length) fail('that camera has no keys');
        const only =
          c.keys.length === 1 || o.all
            ? c.keys
            : [c.keys.reduce((m, k) => (Math.abs(k.t - t) < Math.abs(m.t - t) ? k : m))];
        for (const k of only) {
          const focal = num(o.focal, 14, 135, k.focal),
            half = aspect >= 1 ? 18 / focal / aspect : 18 / focal;
          let dir = k.position.map((v, i) => v - head[i]),
            d = Math.hypot(...dir);
          if (o.side !== undefined) {
            const yaw =
                S.heading(
                  a,
                  t,
                  (l, at) => {
                    const b = doc.actors.find((x) => x.id === l);
                    return b ? S.track(b.keys, at, u).position : null;
                  },
                  u
                ) +
                ((SIDE[o.side] ?? fail('unknown side ' + o.side)) * Math.PI) / 180,
              flat = Math.max(0.2, Math.hypot(dir[0], dir[2]));
            dir = [Math.sin(yaw) * flat, dir[1], Math.cos(yaw) * flat];
          }
          const n = Math.hypot(...dir) || 1;
          dir = dir.map((v) => v / n);
          if (o.lift !== undefined) {
            const e = (num(o.lift, -60, 80, 0) * Math.PI) / 180,
              f = Math.hypot(dir[0], dir[2]) || 1;
            dir = [(dir[0] / f) * Math.cos(e), Math.sin(e), (dir[2] / f) * Math.cos(e)];
          }
          if (o.head !== undefined)
            d = (0.145 * a.height * u) / (2 * num(o.head, 0.02, 0.9, 0.1) * half);
          k.focal = Math.round(focal);
          k.position = head.map((v, i) => v + dir[i] * d);
          const sx = (num(o.x, 0, 1, 0.5) * 2 - 1) * half * aspect,
            sy = (1 - num(o.y, 0, 1, 0.42) * 2) * half;
          let view = dir.map((v) => -v);
          for (let i = 0; i < 6; i++) {
            const h = Math.hypot(view[0], view[2]) || 1e-6,
              right = [-view[2] / h, 0, view[0] / h],
              up = [
                right[1] * view[2] - right[2] * view[1],
                right[2] * view[0] - right[0] * view[2],
                right[0] * view[1] - right[1] * view[0]
              ];
            const want = [0, 1, 2].map(
                (j) =>
                  -dir[j] -
                  right[j] * sx * -dir.reduce((s, v, m) => s + v * view[m], 0) -
                  up[j] * sy * -dir.reduce((s, v, m) => s + v * view[m], 0)
              ),
              l = Math.hypot(...want);
            view = want.map((v) => v / l);
          }
          k.target = k.position.map((v, i) => v + view[i] * d);
        }
        if (c.follow) c.follow = null;
        if (c.keys.some((k) => ctx.underground?.(k.position)))
          warnings.push(c.name + ': the camera is below the floor');
        say(
          'frame',
          c.name,
          [a.name, o.head !== undefined ? Math.round(o.head * 100) + '%' : '', o.side || '']
            .filter(Boolean)
            .join(' ')
        );
      },
      cuts(o) {
        if (!Array.isArray(o.list) || o.list.length > 60) fail('cuts must be a list');
        const list = o.list.map((c) => ({ t: time(c.t), camera: camera(c.camera).id }));
        list.sort((a, b) => a.t - b.t);
        if (list.some((c, i) => i && c.t - list[i - 1].t < 0.1 - 1e-6))
          fail('two cuts are at the same time');
        if (list.length) list[0].t = 0;
        doc.cuts = list;
        say(
          'cuts',
          list
            .map((c) => c.t.toFixed(1) + ' s ' + doc.cameras.find((k) => k.id === c.camera).name)
            .join(' → ') || '–'
        );
      },
      /* Forget what the actor was to do from a time on; they stay as they are then. */
      stay(o) {
        const a = actor(o.actor),
          from = time(o.from ?? 0, 'from'),
          s = S.track(a.keys, from, u),
          k = a.keys[s.key],
          kept = a.keys.filter((x) => x.t < from - 0.051);
        if (kept.length === a.keys.length) fail(a.name + ' has nothing after ' + from + ' s');
        if (!kept.length || S.dist(kept[kept.length - 1].position, s.position) > 0.05 * u)
          kept.push({
            t: from,
            position: s.position,
            act: s.act === 'walk' ? 'stand' : k.act,
            hands: k.hands,
            look: k.look,
            yaw: k.yaw
          });
        a.keys = kept;
        say('stay', a.name, from.toFixed(1));
      },
      settings(o) {
        const did = [];
        if (typeof o.hide_animated === 'boolean') {
          doc.hide_animated = o.hide_animated;
          did.push(o.hide_animated ? L.hideon : L.hideoff);
        }
        if (typeof o.portrait === 'boolean') {
          doc.portrait = o.portrait;
          did.push(o.portrait ? L.tall : L.wide);
        }
        if (o.person_height !== undefined) {
          if (!finite(o.person_height) || o.person_height <= 0)
            fail('person_height must be scene units');
          doc.scale = { units: o.person_height / S.PERSON, calibrated: true };
          did.push(L.person.replace('{}', o.person_height.toFixed(2)));
        }
        if (!did.length) fail('nothing to set');
        say('set', did.join(' · '));
      },
      length(o) {
        doc.length = o.seconds === null ? null : Math.max(0.5, time(o.seconds, 'seconds'));
        say('length', doc.length === null ? L.auto : doc.length.toFixed(1) + ' s');
      }
    };
    if (!Array.isArray(ops) || ops.length > 120)
      return {
        doc: source,
        changes: [],
        errors: ['ops must be a list of at most 120'],
        warnings: []
      };
    ops.forEach((o, i) => {
      const before = JSON.stringify(doc),
        n = changes.length;
      try {
        if (!o || !Object.prototype.hasOwnProperty.call(DO, o.op))
          fail('unknown operation ' + o?.op);
        DO[o.op](o);
        S.validate(doc);
      } catch (e) {
        Object.assign(doc, JSON.parse(before));
        changes.length = n;
        errors.push(`ops[${i}] ${o?.op || ''}: ${e.message}`);
      }
    });
    const end = S.autoEnd(doc);
    if (doc.cuts.length && doc.cuts[doc.cuts.length - 1].t >= S.filmEnd(doc))
      warnings.push('the last cut is at or after the end of the film');
    for (const c of doc.cuts) {
      const k = doc.cameras.find((x) => x.id === c.camera);
      if (k && !k.keys.length && !k.follow) warnings.push('a cut uses a camera without a view');
    }
    return { doc, changes, errors, warnings: [...new Set(warnings)], end };
  }
  /* A note of a review: what is wrong, and where in which picture when the agent could say. */
  function note(n) {
    if (typeof n === 'string') return n.trim() ? { text: n.trim().slice(0, 300) } : null;
    if (!n || typeof n.text !== 'string' || !n.text.trim()) return null;
    const out = { text: n.text.trim().slice(0, 300) },
      ok = (v) => finite(v) && v >= 0 && v <= 1;
    if (Number.isInteger(n.shot) && n.shot > 0) {
      out.shot = n.shot;
      out.at = ['start', 'middle', 'end'].includes(n.at) ? n.at : 'middle';
      if (ok(n.x) && ok(n.y)) {
        out.x = n.x;
        out.y = n.y;
        out.r = finite(n.r) ? clamp(n.r, 0.04, 0.4) : 0.12;
      }
    }
    return out;
  }
  /* Leave out the operations that touch what the person has changed by hand since the agent looked. */
  function spare(ops, before, now) {
    const diff = (k) =>
      new Set(
        now[k]
          .filter((x) => {
            const o = before[k].find((y) => y.id === x.id);
            return !o || JSON.stringify(o) !== JSON.stringify(x);
          })
          .map((x) => x.id)
          .concat(before[k].filter((x) => !now[k].some((y) => y.id === x.id)).map((x) => x.id))
      );
    const touched = new Set([
        ...diff('cameras'),
        ...diff('actors'),
        ...diff('crowds'),
        ...diff('props')
      ]),
      cuts = JSON.stringify(before.cuts) !== JSON.stringify(now.cuts),
      length = before.length !== now.length;
    const kept = ops.filter(
      (o) =>
        !(
          touched.has(o?.camera) ||
          touched.has(o?.actor) ||
          touched.has(o?.crowd) ||
          touched.has(o?.prop) ||
          (cuts && o?.op === 'cuts') ||
          (length && o?.op === 'length')
        )
    );
    const names = [...touched]
      .map(
        (id) =>
          [...now.cameras, ...now.actors, ...now.crowds, ...now.props].find((x) => x.id === id)
            ?.name
      )
      .filter(Boolean);
    return {
      ops: kept,
      names: [...names, ...(cuts ? ['cuts'] : [])],
      left: ops.length - kept.length
    };
  }
  /* What a reply saw in the original video, and what it left out. Shots and acting may only follow after it was watched. */
  const SHOOTS = [
    'camera_add',
    'camera_set',
    'reframe',
    'cuts',
    'actor_add',
    'move',
    'act',
    'shift',
    'crowd_add'
  ];
  function watched(value) {
    return (Array.isArray(value) ? value : [])
      .filter((m) => m && finite(m.t) && typeof m.see === 'string' && m.see.trim().length > 3)
      .slice(0, 60)
      .map((m) => ({
        t: m.t,
        see: m.see.trim().slice(0, 300),
        people: (Array.isArray(m.people) ? m.people : [])
          .filter((p) => p && typeof p.who === 'string')
          .slice(0, 12)
          .map((p) => ({
            who: p.who.slice(0, 160),
            doing: String(p.doing ?? '').slice(0, 160),
            looks_at:
              typeof p.looks_at === 'string' && p.looks_at.trim()
                ? p.looks_at.trim().slice(0, 160)
                : null
          }))
      }));
  }
  function unwatched(reply, source) {
    if (!source || !reply.ops.some((o) => SHOOTS.includes(o?.op))) return [];
    const out = [],
      gone = source.moments.filter((m) => !reply.watched.some((w) => Math.abs(w.t - m.t) <= 0.3));
    if (gone.length)
      out.push(
        'watched: say what the original video shows at ' +
          gone.map((m) => m.t).join(', ') +
          ' s (one entry per moment) before staging anything'
      );
    for (const o of reply.ops) {
      const f = o?.follow,
        x =
          f?.mode === 'pov'
            ? typeof f.object === 'string'
              ? f.object
              : typeof f.actor === 'string'
                ? f.actor
                : null
            : null;
      if (
        x &&
        x.startsWith('set:') &&
        !reply.watched.some((w) => w.people.some((p) => p.who === x))
      )
        out.push(
          'watched: say in people what "' +
            x +
            '" does and looks at in the original video before shooting through their eyes'
        );
    }
    return out;
  }
  /* The reply is one JSON object; models sometimes wrap it in a fence or a sentence. */
  function parse(value) {
    const s = String(value || ''),
      a = s.indexOf('{'),
      b = s.lastIndexOf('}');
    if (a < 0 || b <= a) throw Error('no JSON in the reply');
    const r = JSON.parse(s.slice(a, b + 1));
    if (
      !['plan', 'ask', 'model', 'ok', 'preview'].includes(r.kind) ||
      typeof r.message !== 'string'
    )
      throw Error('the reply has no kind or message');
    if (r.kind === 'plan' && (!Array.isArray(r.ops) || !r.ops.length))
      throw Error('a plan needs ops');
    const result = {
      kind: r.kind,
      message: r.message.slice(0, 3000),
      ops: r.kind === 'plan' ? r.ops : [],
      notes: Array.isArray(r.notes) ? r.notes.map(note).filter(Boolean).slice(0, 12) : [],
      watched: watched(r.watched)
    };
    if (r.kind === 'preview') {
      const { start, end } = r.preview || {};
      if (!finite(start) || !finite(end) || start < 0 || end < start)
        throw Error('a source preview needs an ordered numeric time range');
      result.preview = { start, end };
    }
    return result;
  }
  function sourceAnimationIntent(instruction, editEnd) {
    const text = String(instruction || '').normalize('NFKC');
    const affirmative = text.replace(
      /(?:不要|别|无需|不用|do not|don't|without)\s*[^,，。;；\n]+/gi,
      ''
    );
    if (
      /(?:加入|插入|剪进|添加|追加|合入|替换).{0,28}(?:成片|剪辑|镜头|补拍)|(?:延长|调整|修改)(?:成片|剪辑(?:时长|长度))|(?:新建|重拍|生成|新增|增加|调整|修改).{0,12}(?:机位|镜头|动作)|\b(?:insert|add|cut|extend|edit|change|replace)\b.{0,40}\b(?:film|cut|edit|shot|camera|action)\b/i.test(
        affirmative
      )
    )
      return null;
    const source =
      /(?:源(?:模型)?|模型|glb)\s*动画|动画(?:片段|时长)|源模型|补拍|source (?:model|animation)|(?:model|glb|loaded|embedded) animation|animation clips?|pick[ -]?ups?/i.test(
        text
      );
    const pastCut =
      /(?:剪辑|成片)(?:范围)?(?:之外|以外|之后)|(?:超过|超出)(?:了)?(?:剪辑|成片)|(?:after|beyond|outside|past) (?:the )?(?:edit|cut|film)/i.test(
        text
      ) ||
      [...text.matchAll(/(\d+(?:\.\d+)?)\s*(?:秒|s(?:ec(?:ond)?s?)?\b)/gi)].some(
        (m) => Number(m[1]) > editEnd
      );
    const viewing =
      /预览|查看|想看|看看|看一下|看\s*(?:第|\d)|检查|播放|跳到|定位到|(?:扩展|延长|拉长).*时间轴|时间轴.{0,12}(?:扩|延长|拉长)|\b(?:show|preview|play|replay|inspect|watch|seek|jump to)\b|\b(?:extend|expand)\b.{0,20}\btimeline\b/i.test(
        affirmative
      );
    const asksDuration = /时长是多少|多长|多久|多少秒|\b(?:duration|how long)\b/i.test(text);
    if (source && asksDuration && !pastCut) return 'info';
    if (viewing && (source || pastCut)) return 'preview';
    const timing =
      /多长|多久|多少秒|时长|长度|载入|加载|版本|存在|还在|有没有|是否有|有(?:没有)?补拍|\b(?:duration|length|loaded|version|exist|how long|which model)\b/i.test(
        text
      );
    return (source && timing) || /模型版本|model version/i.test(text) ? 'info' : null;
  }
  /* Physics faults of a draft (previs-stage-core.js physics) as problems for the agent: only people the draft changed (before: the
    play before it), only hard faults, and not what the request asks for (a jump, a fall, a swim, a climb, a tumble on ice). */
  const ASKED = {
    drop: /跳|摔|掉|落下|坠|扑|fall|jump|dive|leap|drop/i,
    deep: /游|潜|swim|dive/i,
    climb: /爬|翻|攀|跨上|climb|vault|scramble/i,
    block: /爬|翻|钻|弯腰|跨|climb|vault|duck|crawl/i,
    ice: /滑|slide|slip|skate/i
  };
  function physicsFaults(issues, doc, before, instruction = '') {
    const was = new Map((before?.actors || []).map((a) => [a.id, JSON.stringify(a)])),
      m = (v) => (Number.isFinite(v) ? (Math.round(v * 10) / 10).toFixed(1) : 'unknown'),
      out = [];
    for (const x of issues) {
      const a = doc.actors.find((k) => k.id === x.actor);
      if (!a || !x.hard || was.get(a.id) === JSON.stringify(a) || ASKED[x.type]?.test(instruction))
        continue;
      const who = `actor "${a.name}" at ${m(x.t0)}–${m(x.t1)} s: `,
        slow = `; at most ${m(x.limit)} m/s there, so arrive later (or pace slow)`;
      out.push(
        who +
          ({
            water: `walks ${m(x.speed)} m/s through water ${x.height < 1 ? x.height.toFixed(2) : m(x.height)} m deep${slow}`,
            sand: `walks ${m(x.speed)} m/s on sand${slow}`,
            ice: `walks ${m(x.speed)} m/s on ice and would slip${slow}`,
            stairs: `goes up or down stairs at ${m(x.speed)} m/s${slow}`,
            deep: `walks into water too deep to wade (${m(x.height)} m); go round it`,
            climb: `meets a rise of ${m(x.height)} m, too high to step up; go round or by steps`,
            block: `walks into something ${m(x.height)} m high (a box, table or beam); go round it with a list of places`,
            drop: `walks off an edge and falls ${m(x.height)} m, which would hurt; go round or by steps`,
            void: 'walks where the set has no floor'
          }[x.type] || x.type)
      );
    }
    return out.slice(0, 12);
  }
  root.PoohDirector = {
    apply,
    parse,
    spare,
    unwatched,
    physicsFaults,
    PACE,
    sourceAnimationIntent
  };
})(typeof window !== 'undefined' ? window : globalThis);
