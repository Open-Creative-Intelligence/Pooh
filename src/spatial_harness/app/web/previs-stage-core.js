/* Pure rules for the director stage document, actor timing and ground contact.
   No DOM, no three.js, no network: previs-actors.js draws it and app/previs_stage.py stores it.
   Lengths in keys are scene units; person-sized lengths are metres × scale.units (units per metre, set once per
   project by drawing one person's height). A key says where the feet are, what the actor does on arrival and where
   they look; the walk between two keys follows from the distance and the time, so moving a key re-times the walk. */
(function (root) {
  const SCHEMA = 'pooh.previs.v7',
    OLD = [
      'pooh.previs.v2',
      'pooh.previs.v3',
      'pooh.previs.v4',
      'pooh.previs.v5',
      'pooh.previs.v6'
    ],
    SHAPES = ['box', 'sphere', 'cylinder', 'cone'],
    HANDS = [
      'wave',
      'point',
      'talk',
      'phone',
      'think',
      'arms_crossed',
      'hands_hips',
      'clap',
      'cheer',
      'salute',
      'hold',
      'drink'
    ],
    ACTS = [
      'stand',
      'sit',
      'sit_type',
      'sit_ground',
      'kneel',
      'squat',
      'lie',
      'bow',
      'wave',
      'point',
      'talk',
      'phone',
      'think',
      'arms_crossed',
      'hands_hips',
      'clap',
      'cheer',
      'salute',
      'hold',
      'push',
      'drink',
      'fight',
      'look_around',
      'dance'
    ],
    BODIES = ['man', 'woman', 'child', 'elder', 'heavy', 'slim'],
    SEATED = new Set(['sit', 'sit_type']),
    CARRY = new Set(['wave', 'talk', 'phone', 'hold', 'drink', 'point']),
    LOW = { sit_ground: 0.52, kneel: 0.76, squat: 0.62, lie: 0.16, bow: 0.72 },
    COLORS = ['#5fb7e8', '#e88b73', '#8fd08a', '#d7b25a', '#b69cf0', '#e58fb5'];
  const MAX_TIME = 60,
    MAX_ACTORS = 24,
    MAX_KEYS = 200,
    PERSON = 1.7,
    RUN = 2.4;
  const finite = (v) => typeof v === 'number' && Number.isFinite(v),
    clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const empty = () => ({
    schema: SCHEMA,
    scale: { units: 1, calibrated: false },
    hide_animated: false,
    checked_version: null,
    portrait: false,
    length: null,
    actors: [],
    crowds: [],
    props: [],
    set: [],
    cameras: [],
    cuts: [],
    surfaces: []
  });
  // v2 had actors only; v3 had cameras and cuts, but no body types or crowds; v4 could not
  // combine a body action with what the hands do (hands); v5 had no props; v6 could not
  // move or hide things of the set.
  // surfaces (what a floor is made of, set by hand) came later without a new schema: plays without it have none.
  const migrate = (doc) => {
    const d = OLD.includes(doc?.schema)
      ? {
          ...empty(),
          ...doc,
          schema: SCHEMA,
          props: doc.props || [],
          set: doc.set || [],
          actors: doc.actors.map((a) => ({
            body: 'man',
            ...a,
            keys: a.keys.map((k) => ({ hands: null, ...k }))
          }))
        }
      : doc;
    return d && d.schema === SCHEMA && d.surfaces === undefined ? { ...d, surfaces: [] } : d;
  };
  const TIERS = ['auto', 'one', 'two', 'full'];
  function representation(requested, action, crowd, fraction) {
    if (requested && requested !== 'auto') return requested;
    if ((action && !['stand', 'walk', 'mix'].includes(action)) || fraction >= 0.35) return 'full';
    if (crowd && (fraction == null || fraction <= 0.12)) return 'one';
    return crowd || action === 'stand' || action === 'walk' ? 'two' : 'full';
  }
  // An animated GLB keeps the mesh layout selected at export time across its animation tracks.
  function exportTier(tiers, key, value) {
    if (!tiers) return value;
    if (!tiers.has(key)) tiers.set(key, value);
    return tiers.get(key);
  }
  // Apparent height in the render camera, using depth along its optical axis.
  function frameFraction(p, height, pose) {
    if (!pose?.position || !pose.fov) return null;
    const d = p.map((x, i) => x + (i === 1 ? height / 2 : 0) - pose.position[i]);
    let depth = Math.hypot(...d);
    if (pose.quaternion) {
      const [x, y, z, w] = pose.quaternion;
      depth =
        d[0] * (-2 * (x * z + w * y)) +
        d[1] * (2 * (w * x - y * z)) +
        d[2] * (2 * (x * x + y * y) - 1);
    } else if (pose.target) {
      const forward = pose.target.map((x, i) => x - pose.position[i]),
        length = Math.hypot(...forward);
      if (length > 0) depth = d.reduce((sum, x, i) => sum + x * forward[i], 0) / length;
    }
    return depth > 0 ? height / (2 * depth * Math.tan((pose.fov * Math.PI) / 360)) : 0;
  }
  function validate(doc) {
    if (!doc || doc.schema !== SCHEMA) throw Error('预演格式不支持');
    const location = doc.source_time_origin !== undefined,
      cameraTime = cameraTimeLimit(doc);
    if (
      location &&
      (!finite(doc.source_time_origin) ||
        doc.source_time_origin < 0 ||
        doc.source_time_origin > 86400)
    )
      throw Error('原片时间无效');
    for (const entry of [...(doc.actors || []), ...(doc.crowds || []), ...(doc.set || [])]) {
      if (entry && entry.representation !== undefined && !TIERS.includes(entry.representation))
        throw Error('人物表示档位无效');
    }
    const take = doc.motion_take;
    if (
      take != null &&
      ((take.editable !== undefined && typeof take.editable !== 'boolean') ||
        !/^[a-f0-9]{32}$/.test(take.id) ||
        !/^[a-f0-9]{32}$/.test(take.version) ||
        !finite(take.duration) ||
        take.duration < 0.08 ||
        take.duration > 60)
    )
      throw Error('动作版本无效');
    if (!doc.scale || !finite(doc.scale.units) || doc.scale.units <= 1e-6 || doc.scale.units > 1e6)
      throw Error('预演比例无效');
    if (!Array.isArray(doc.actors) || doc.actors.length > MAX_ACTORS) throw Error('演员过多');
    const ids = new Set(doc.actors.map((a) => a && a.id));
    if (ids.size !== doc.actors.length) throw Error('演员编号重复');
    for (const a of doc.actors) {
      if (
        typeof a.id !== 'string' ||
        !/^[\w-]{1,64}$/.test(a.id) ||
        typeof a.name !== 'string' ||
        a.name.length > 40 ||
        !/^#[0-9a-f]{6}$/i.test(a.color) ||
        !finite(a.height) ||
        a.height < 0.5 ||
        a.height > 2.5 ||
        !BODIES.includes(a.body)
      )
        throw Error('演员设置无效');
      if (!Array.isArray(a.keys) || !a.keys.length || a.keys.length > MAX_KEYS)
        throw Error('走位点无效');
      let last = -1;
      for (const k of a.keys) {
        if (!finite(k.t) || k.t < 0 || k.t > MAX_TIME || k.t <= last) throw Error('走位时间无效');
        last = k.t;
        if (
          !Array.isArray(k.position) ||
          k.position.length !== 3 ||
          !k.position.every((v) => finite(v) && Math.abs(v) <= 1e6) ||
          !ACTS.includes(k.act) ||
          (k.hands !== null && !HANDS.includes(k.hands))
        )
          throw Error('走位点无效');
        if ((k.look !== null && k.look !== 'camera' && !ids.has(k.look)) || k.look === a.id)
          throw Error('看向对象无效');
        if (k.yaw !== null && !(finite(k.yaw) && Math.abs(k.yaw) <= 1e4)) throw Error('朝向无效');
      }
    }
    const point = (v) =>
        Array.isArray(v) && v.length === 3 && v.every((x) => finite(x) && Math.abs(x) <= 1e6),
      inside = (v, a, b) => finite(v) && v >= a && v <= b;
    if (
      typeof doc.portrait !== 'boolean' ||
      (doc.length !== null && !inside(doc.length, 0.1, cameraTime))
    )
      throw Error('预演格式不支持');
    if (
      !Array.isArray(doc.crowds) ||
      doc.crowds.length > 20 ||
      new Set(doc.crowds.map((c) => c && c.id)).size !== doc.crowds.length
    )
      throw Error('群众设置无效');
    for (const c of doc.crowds) {
      const whole = (v, a, b) => Number.isInteger(v) && v >= a && v <= b;
      if (
        typeof c.id !== 'string' ||
        !/^[\w-]{1,64}$/.test(c.id) ||
        typeof c.name !== 'string' ||
        c.name.length > 40 ||
        !point(c.position) ||
        !inside(c.yaw, -360, 360) ||
        !whole(c.rows, 1, 20) ||
        !whole(c.cols, 1, 20) ||
        !inside(c.spacing, 0.5, 5) ||
        !inside(c.jitter, 0, 1) ||
        !whole(c.seed, 0, 1e9) ||
        (c.act !== 'mix' && !ACTS.includes(c.act)) ||
        (c.body !== 'mix' && !BODIES.includes(c.body)) ||
        (c.color !== null && !/^#[0-9a-f]{6}$/i.test(c.color))
      )
        throw Error('群众设置无效');
    }
    if (doc.crowds.reduce((n, c) => n + c.rows * c.cols, 0) > MAX_CROWD)
      throw Error('群众最多 400 人');
    if (
      !Array.isArray(doc.props) ||
      doc.props.length > 60 ||
      new Set(doc.props.map((p) => p && p.id)).size !== doc.props.length
    )
      throw Error('道具设置无效');
    for (const p of doc.props) {
      if (
        typeof p.id !== 'string' ||
        !/^[\w-]{1,64}$/.test(p.id) ||
        ids.has(p.id) ||
        typeof p.name !== 'string' ||
        p.name.length > 40 ||
        !Array.isArray(p.parts) ||
        !p.parts.length ||
        p.parts.length > 40 ||
        !Array.isArray(p.keys) ||
        !p.keys.length ||
        p.keys.length > MAX_KEYS
      )
        throw Error('道具设置无效');
      for (const q of p.parts)
        if (
          !SHAPES.includes(q.shape) ||
          !Array.isArray(q.size) ||
          q.size.length !== 3 ||
          !q.size.every((v) => inside(v, 0.002, 60)) ||
          !point(q.at) ||
          !q.at.every((v) => Math.abs(v) <= 60) ||
          !point(q.rot) ||
          !q.rot.every((v) => Math.abs(v) <= 360) ||
          !/^#[0-9a-f]{6}$/i.test(q.color)
        )
          throw Error('道具形体无效');
      let t = -1;
      for (const k of p.keys) {
        if (
          !inside(k.t, 0, MAX_TIME) ||
          k.t <= t ||
          !point(k.position) ||
          !inside(k.yaw, -1e4, 1e4)
        )
          throw Error('道具走位无效');
        t = k.t;
      }
      if (
        p.held !== null &&
        (!p.held || !ids.has(p.held.actor) || !['left', 'right'].includes(p.held.hand))
      )
        throw Error('道具设置无效');
    }
    // set: what the play does to things of the set (moved, turned, hidden); the model itself is never changed.
    if (
      !Array.isArray(doc.set) ||
      doc.set.length > 80 ||
      new Set(doc.set.map((e) => e && e.id)).size !== doc.set.length
    )
      throw Error('布景设置无效');
    for (const e of doc.set)
      if (
        typeof e.id !== 'string' ||
        !e.id ||
        e.id.length > 160 ||
        typeof e.name !== 'string' ||
        e.name.length > 80 ||
        !Array.isArray(e.nodes) ||
        !e.nodes.length ||
        e.nodes.length > 600 ||
        !e.nodes.every((n) => typeof n === 'string' && n && n.length <= 160) ||
        !point(e.pivot) ||
        !point(e.move) ||
        !inside(e.yaw, -360, 360) ||
        typeof e.hidden !== 'boolean'
      )
        throw Error('布景设置无效');
    if (!Array.isArray(doc.cameras) || doc.cameras.length > (location ? 124 : MAX_CAMERAS))
      throw Error('机位过多');
    const cams = new Set(doc.cameras.map((c) => c && c.id));
    if (cams.size !== doc.cameras.length) throw Error('机位编号重复');
    const pins = doc.image_frames === undefined ? [] : doc.image_frames;
    if (
      !Array.isArray(pins) ||
      pins.length > 200 ||
      new Set(pins.map((f) => f.id)).size !== pins.length ||
      pins.some(
        (f) =>
          !f ||
          typeof f.id !== 'string' ||
          !/^[A-Za-z0-9_-]{1,64}$/.test(f.id) ||
          !cams.has(f.camera) ||
          !Number.isFinite(f.t) ||
          f.t < 0 ||
          f.t > cameraTime ||
          typeof f.selected !== 'boolean' ||
          (f.version !== null && (typeof f.version !== 'string' || f.version.length > 80))
      )
    )
      throw Error('出图帧无效');
    if (
      doc.image_covers !== undefined &&
      (!doc.image_covers ||
        typeof doc.image_covers !== 'object' ||
        Array.isArray(doc.image_covers) ||
        Object.entries(doc.image_covers).some(
          ([id, path]) =>
            !cams.has(id) ||
            !/^evidence\/view-images\/[a-f0-9]{32}\/result-[a-f0-9]{32}\.png$/.test(path)
        ))
    )
      throw Error('镜头封面无效');
    for (const c of doc.cameras) {
      if (
        typeof c.id !== 'string' ||
        !/^[\w-]{1,64}$/.test(c.id) ||
        typeof c.name !== 'string' ||
        c.name.length > 40 ||
        !Array.isArray(c.keys) ||
        c.keys.length > 1801
      )
        throw Error('机位设置无效');
      let t = -1;
      for (const k of c.keys) {
        if (
          !inside(k.t, 0, cameraTime) ||
          k.t <= t ||
          !point(k.position) ||
          !point(k.target) ||
          !inside(k.focal, 8, 400) ||
          !['smooth', 'linear'].includes(k.ease) ||
          !inside(k.roll, -180, 180) ||
          typeof k.name !== 'string' ||
          k.name.length > 40 ||
          typeof k.id !== 'string'
        )
          throw Error('关键帧无效');
        t = k.t;
      }
      const f = c.follow;
      if (f === null) continue;
      if (f) {
        f.thing ??= null;
        f.look ??= null;
      } // thing: someone or something already in the set; look: whom a point of view keeps looking at
      const thing = f?.thing;
      if (
        thing &&
        (typeof thing.id !== 'string' ||
          !thing.id ||
          thing.id.length > 160 ||
          typeof thing.name !== 'string' ||
          thing.name.length > 80 ||
          !Array.isArray(thing.nodes) ||
          !thing.nodes.length ||
          thing.nodes.length > 600 ||
          !thing.nodes.every((n) => typeof n === 'string' && n && n.length <= 160))
      )
        throw Error('跟拍设置无效');
      if (f?.gaze !== undefined) {
        let g = -1;
        if (
          f.mode !== 'pov' ||
          !Array.isArray(f.gaze) ||
          !f.gaze.length ||
          f.gaze.length > 40 ||
          f.gaze.some((e) => {
            const bad =
              !e ||
              Object.keys(e).sort().join() !== 'look,point,t,thing' ||
              !inside(e.t, 0, MAX_TIME) ||
              e.t <= g ||
              (e.look !== null && (typeof e.look !== 'string' || !/^[\w-]{1,64}$/.test(e.look))) ||
              (e.point !== null && !point(e.point)) ||
              (e.thing !== null &&
                (typeof e.thing.id !== 'string' ||
                  !e.thing.id ||
                  e.thing.id.length > 160 ||
                  typeof e.thing.name !== 'string' ||
                  e.thing.name.length > 80 ||
                  !Array.isArray(e.thing.nodes) ||
                  !e.thing.nodes.length ||
                  e.thing.nodes.length > 600 ||
                  !e.thing.nodes.every((n) => typeof n === 'string' && n && n.length <= 160)));
            g = e?.t;
            return bad;
          })
        )
          throw Error('视线设置无效');
      }
      if (
        !f ||
        !FOLLOW.includes(f.mode) ||
        (thing ? f.actor !== null : !ids.has(f.actor)) ||
        (f.look !== null && !ids.has(f.look) && !doc.props.some((p) => p.id === f.look)) ||
        (f.over !== null && (!ids.has(f.over) || f.over === f.actor)) ||
        !SIZES[f.size] ||
        !inside(f.angle, -360, 360) ||
        !inside(f.lift, -5, 20) ||
        !inside(f.zoom, 0.2, 5) ||
        !inside(f.focal, 8, 400)
      )
        throw Error('跟拍设置无效');
    }
    if (
      !Array.isArray(doc.surfaces) ||
      doc.surfaces.length > 300 ||
      new Set(doc.surfaces.map((e) => e && e.node)).size !== doc.surfaces.length ||
      doc.surfaces.some(
        (e) =>
          !e ||
          Object.keys(e).sort().join() !== 'kind,node' ||
          typeof e.node !== 'string' ||
          !e.node ||
          e.node.length > 160 ||
          !KINDS.includes(e.kind)
      )
    )
      throw Error('地面材质设置无效');
    if (!Array.isArray(doc.cuts) || doc.cuts.length > 200) throw Error('镜头过多');
    let t = -1;
    doc.cuts.forEach((c, i) => {
      if (!inside(c.t, 0, cameraTime) || c.t <= t || (i === 0 && c.t !== 0) || !cams.has(c.camera))
        throw Error('镜头表无效');
      t = c.t;
    });
    return doc;
  }
  /* ---- Cameras. A camera moves through its own keys, may keep aiming at an actor (aim) or travel with one (follow).
    Cuts choose which camera the film shows from a time on; the first one is at 0. */
  const MAX_CAMERAS = 24,
    MAX_CROWD = 400,
    FOLLOW = ['aim', 'follow', 'pov'];
  // frame: metres of height in picture; at: where the picture centre sits on the body (fraction of height).
  const SIZES = {
    wide: { frame: 5, at: 0.55 },
    full: { frame: 2.15, at: 0.52 },
    mid: { frame: 1.05, at: 0.77 },
    close: { frame: 0.5, at: 0.91 },
    over: { frame: 0.95, at: 0.88 }
  };
  const newFollow = (mode, actor, angle = 0) => ({
    mode,
    actor,
    thing: null,
    look: null,
    over: null,
    size: 'mid',
    angle,
    lift: 0,
    zoom: 1,
    focal: 35
  });
  /* subject/over: {position:[x,y,z] feet, height: top of head above the feet, yaw}, scene units; units: units per metre. */
  function followPose(f, subject, over, units, vfov) {
    const size = SIZES[f.size],
      body = subject.height,
      centre = [subject.position[0], subject.position[1] + body * size.at, subject.position[2]];
    if (f.size === 'over' && over) {
      let dx = over.position[0] - subject.position[0],
        dz = over.position[2] - subject.position[2];
      const d = Math.hypot(dx, dz);
      if (d > 1e-6) {
        dx /= d;
        dz /= d;
      } else {
        dx = 0;
        dz = 1;
      }
      const back = (0.75 * units) / f.zoom,
        side = 0.45 * units * (f.angle < 0 ? -1 : 1);
      return {
        position: [
          over.position[0] + dx * back + dz * side,
          over.position[1] + over.height * 0.95 + f.lift * units,
          over.position[2] + dz * back - dx * side
        ],
        target: centre
      };
    }
    const r =
        (size.frame * units * ((subject.size ?? body) / (PERSON * units) || 1)) /
        (2 * Math.tan((vfov * Math.PI) / 360)) /
        f.zoom,
      a = (f.angle * Math.PI) / 180,
      lift = f.lift * units,
      flat = Math.sqrt(Math.max((r * 0.2) ** 2, r * r - lift * lift));
    return {
      position: [centre[0] + Math.sin(a) * flat, centre[1] + lift, centre[2] + Math.cos(a) * flat],
      target: centre
    };
  }
  /* Someone already moving in the set, measured at even times: where they are and which way they go. Standing, they keep the
    last direction they went in; before the first step, the first one they will take. */
  function path(samples, step) {
    const n = samples.length,
      at = (i) => samples[Math.max(0, Math.min(n - 1, i))],
      yaws = samples.map((_, i) => {
        const a = at(i - 3).position,
          b = at(i + 3).position,
          dx = b[0] - a[0],
          dz = b[2] - a[2],
          dt = Math.max(1, Math.min(n - 1, i + 3) - Math.max(0, i - 3)) * step;
        return Math.hypot(dx, dz) / dt > 0.12 * (at(i).height / PERSON || 1)
          ? Math.atan2(dx, dz)
          : null;
      });
    if (samples.some((s) => s.face !== null && s.face !== undefined))
      samples.forEach((s, i) => (yaws[i] = s.face ?? null)); // their own face or feet say more than how they drift
    let last = yaws.find((y) => y !== null) ?? null;
    const face = yaws.map((y) => (last = y ?? last)),
      moving = last !== null;
    return (t) => {
      const x = clamp(t / step, 0, n - 1),
        i = Math.floor(x),
        u = x - i,
        a = at(i),
        b = at(i + 1),
        ya = face[i] ?? 0,
        yb = face[Math.min(n - 1, i + 1)] ?? 0;
      return {
        position: a.position.map((v, k) => v + (b.position[k] - v) * u),
        height: a.height + (b.height - a.height) * u,
        yaw: moving ? ya + Math.atan2(Math.sin(yb - ya), Math.cos(yb - ya)) * u : null,
        eye: a.eye && b.eye ? a.eye.map((v, k) => v + (b.eye[k] - v) * u) : null
      };
    };
  }
  /* Through someone's eyes: eyes(t) → {position, dir}. */
  function povPose(eyes, t) {
    // Yaw is unwrapped before averaging, so looking from one person to another is an even turn the short way, not a snap.
    let w = 0,
      yaw = 0,
      pitch = 0,
      last = null;
    for (let i = -5; i <= 5; i++) {
      const e = eyes(Math.max(0, t + i * 0.08)),
        k = 1 - Math.abs(i) / 6,
        flat = Math.hypot(e.dir[0], e.dir[2]);
      let y = flat > 1e-6 ? Math.atan2(e.dir[0], e.dir[2]) : (last ?? 0);
      if (last !== null) y = last + Math.atan2(Math.sin(y - last), Math.cos(y - last));
      last = y;
      w += k;
      yaw += y * k;
      pitch += Math.atan2(e.dir[1], flat) * k;
    }
    yaw /= w;
    pitch /= w;
    const position = eyes(t).position;
    return {
      position,
      target: [
        position[0] + Math.sin(yaw) * Math.cos(pitch) * 2,
        position[1] + Math.sin(pitch) * 2,
        position[2] + Math.cos(yaw) * Math.cos(pitch) * 2
      ]
    };
  }
  const cameraTimeLimit = (doc) => (doc?.source_time_origin !== undefined ? 86400 : MAX_TIME);
  function program(doc, t) {
    let id = null;
    for (const c of doc.cuts) if (c.t <= t + 1e-6) id = c.camera;
    return id;
  }
  function cutAt(doc, t, camera) {
    t = Math.round(clamp(t, 0, cameraTimeLimit(doc)) * 10) / 10;
    if (!doc.cuts.length && t > 0)
      doc.cuts.push({ t: 0, camera: doc.cameras.find((c) => c.id !== camera)?.id || camera });
    const here = doc.cuts.find((c) => Math.abs(c.t - t) < 0.05);
    if (here) here.camera = camera;
    else doc.cuts.push({ t, camera });
    doc.cuts.sort((a, b) => a.t - b.t);
    return doc.cuts.find((c) => Math.abs(c.t - t) < 0.05);
  }
  function moveCut(doc, i, t) {
    if (i < 1) return 0;
    const lo = doc.cuts[i - 1].t + 0.1,
      hi = i + 1 < doc.cuts.length ? doc.cuts[i + 1].t - 0.1 : cameraTimeLimit(doc);
    return (doc.cuts[i].t = Math.round(clamp(t, lo, Math.max(lo, hi)) * 10) / 10);
  }
  function removeCut(doc, i) {
    doc.cuts.splice(i, 1);
    if (doc.cuts.length) doc.cuts[0].t = 0;
  }
  function removeCamera(doc, id) {
    if (doc.image_frames) doc.image_frames = doc.image_frames.filter((f) => f.camera !== id);
    if (doc.image_covers) delete doc.image_covers[id];
    doc.cameras = doc.cameras.filter((c) => c.id !== id);
    doc.cuts = doc.cuts.filter((c) => c.camera !== id);
    if (doc.cuts.length) doc.cuts[0].t = 0;
  }
  const autoEnd = (doc) =>
    Math.min(
      cameraTimeLimit(doc),
      Math.max(
        endTime(doc),
        0,
        ...doc.cameras.map((c) => (c.keys.length ? c.keys[c.keys.length - 1].t : 0)),
        ...doc.cuts.map((c) => (c.t ? c.t + 1 : 0))
      )
    );
  const filmEnd = (doc) => doc.length ?? autoEnd(doc);
  const dist = (p, q) => Math.hypot(q[0] - p[0], q[2] - p[2]);
  // Constant speed with short ramps, so steps stay even; a short walk becomes a plain ease.
  // from/to: whether the actor is standing at that end; a key walked through has no ramp.
  function travel(d, s, from = true, to = true) {
    if (d <= 0) return s > 0 ? 1 : 0;
    const r = Math.min(0.35, d / 2),
      a = from ? r : 0,
      b = to ? r : 0,
      top = d - a / 2 - b / 2;
    s = clamp(s, 0, d);
    if (s < a) return (s * s) / (2 * a) / top;
    if (s > d - b) return 1 - ((d - s) * (d - s)) / (2 * b) / top;
    return (s - a / 2) / top;
  }
  const pace = (d, s, from = true, to = true) => {
    const r = Math.min(0.35, d / 2);
    return d > 0 ? clamp(Math.min(from ? s / r : 1, to ? (d - s) / r : 1), 0, 1) : 0;
  };
  function segment(keys, t) {
    let i = 0;
    while (i < keys.length - 1 && keys[i + 1].t <= t) i++;
    return i;
  }
  /* Feet and walk at time t, in scene units. still = a distance below which a segment is standing, not walking. */
  function track(keys, t, units = 1) {
    const i = segment(keys, t),
      p = keys[i],
      q = keys[i + 1],
      still = 0.08 * units,
      moves = (k) =>
        k >= 0 && k < keys.length - 1 && dist(keys[k].position, keys[k + 1].position) > still;
    // A key in the middle of a walk is walked through, unless the actor does something there.
    const through = (k) =>
      moves(k - 1) &&
      moves(k) &&
      (keys[k].act === 'stand' || (CARRY.has(keys[k].act) && keys[k].act === keys[k - 1].act));
    const speedOf = (k) => {
      const d = keys[k + 1].t - keys[k].t,
        r = Math.min(0.35, d / 2);
      return (
        dist(keys[k].position, keys[k + 1].position) /
        Math.max(0.05, d - (through(k) ? 0 : r / 2) - (through(k + 1) ? 0 : r / 2)) /
        units
      );
    };
    if (!q || t < p.t)
      return {
        position: p.position.slice(),
        walk: 0,
        distance: 0,
        strides: 0,
        speed: 0,
        key: i,
        act: p.act
      };
    const d = q.t - p.t,
      len = dist(p.position, q.position),
      from = !through(i),
      to = !through(i + 1),
      u = travel(d, t - p.t, from, to),
      moving = moves(i);
    if (t <= p.t && !(moving && !from))
      return {
        position: p.position.slice(),
        walk: 0,
        distance: 0,
        strides: 0,
        speed: 0,
        key: i,
        act: p.act
      };
    let distance = moving ? len * u : 0,
      strides = 0;
    if (moving) {
      strides = (len * u) / units / (2 * stepLength(speedOf(i)));
      for (let k = i; k > 0 && through(k); k--) {
        const l = dist(keys[k - 1].position, keys[k].position);
        distance += l;
        strides += l / units / (2 * stepLength(speedOf(k - 1)));
      }
    }
    return {
      position: p.position.map((v, k) => v + (q.position[k] - v) * u),
      walk: moving ? pace(d, t - p.t, from, to) : 0,
      distance,
      strides,
      speed: moving ? speedOf(i) : 0,
      key: i,
      act: moving ? 'walk' : p.act
    };
  }
  /* A drawn line becomes walking keys from time t0: corners kept, timed at a walking pace. points: [x,y,z], first = where the actor is. */
  function walkKeys(points, t0, units = 1, speed = 1.35) {
    const keep = simplify(points, 0.22 * units),
      out = [];
    let t = t0;
    for (let i = 0; i < keep.length; i++) {
      if (i) t += Math.max(0.11, dist(keep[i - 1], keep[i]) / units / speed);
      if (t > MAX_TIME) break;
      out.push({ t: Math.round(t * 100) / 100, position: keep[i].slice() });
    }
    return out;
  }
  function simplify(p, tol) {
    if (p.length < 3) return p.map((v) => v.slice());
    const a = p[0],
      b = p[p.length - 1],
      L = dist(a, b);
    let far = 0,
      at = 0;
    for (let i = 1; i < p.length - 1; i++) {
      const d =
        L > 1e-9
          ? Math.abs((b[0] - a[0]) * (a[2] - p[i][2]) - (a[0] - p[i][0]) * (b[2] - a[2])) / L
          : dist(a, p[i]);
      if (d > far) {
        far = d;
        at = i;
      }
    }
    return far > tol
      ? [...simplify(p.slice(0, at + 1), tol).slice(0, -1), ...simplify(p.slice(at), tol)]
      : [a.slice(), b.slice()];
  }
  /* Who stands where in a crowd: rows facing yaw, shifted by a repeatable random amount. */
  function members(c, units = 1) {
    let s = (c.seed % 2147483646) + 1;
    const rnd = () => (s = (s * 16807) % 2147483647) / 2147483647;
    for (let i = 0; i < 4; i++) rnd();
    const out = [],
      a = (c.yaw * Math.PI) / 180,
      fx = Math.sin(a),
      fz = Math.cos(a),
      pick = (list) => list[Math.floor(rnd() * list.length)],
      mixed = [
        'stand',
        'stand',
        'talk',
        'arms_crossed',
        'hands_hips',
        'look_around',
        'phone',
        'think'
      ],
      sizes = { man: 1.75, woman: 1.64, child: 1.2, elder: 1.62, heavy: 1.74, slim: 1.72 },
      tint = ['#8f98a3', '#a39a8f', '#8fa39b', '#9c8fa3', '#a3958f', '#8f9fa3'];
    for (let r = 0; r < c.rows; r++)
      for (let q = 0; q < c.cols; q++) {
        const jx = (rnd() - 0.5) * c.jitter * 0.8,
          jz = (rnd() - 0.5) * c.jitter * 0.8,
          along = (q - (c.cols - 1) / 2 + jx) * c.spacing * units,
          back = (r - (c.rows - 1) / 2 + jz) * c.spacing * units,
          body =
            c.body === 'mix'
              ? pick(['man', 'man', 'woman', 'woman', 'slim', 'heavy', 'elder', 'child'])
              : c.body;
        out.push({
          x: c.position[0] + fz * along - fx * back,
          z: c.position[2] - fx * along - fz * back,
          yaw: a + (rnd() - 0.5) * c.jitter * 1.2,
          act: c.act === 'mix' ? pick(mixed) : c.act,
          body,
          height: sizes[body] * (0.95 + rnd() * 0.1),
          color: c.color || pick(tint),
          phase: rnd() * 20
        });
      }
    return out;
  }
  const ACT_NAMES = {
    zh: {
      stand: '站',
      sit: '坐',
      sit_type: '坐着打字',
      sit_ground: '席地坐',
      kneel: '单膝跪',
      squat: '蹲',
      lie: '躺',
      bow: '鞠躬',
      wave: '挥手',
      point: '指',
      talk: '说话',
      phone: '打电话',
      think: '思考',
      arms_crossed: '抱臂',
      hands_hips: '叉腰',
      clap: '鼓掌',
      cheer: '欢呼',
      salute: '敬礼',
      hold: '抱东西',
      push: '推',
      drink: '喝水',
      fight: '戒备',
      look_around: '张望',
      dance: '跳舞'
    },
    en: {
      stand: 'stands',
      sit: 'sits',
      sit_type: 'sits typing',
      sit_ground: 'sits on the ground',
      kneel: 'kneels',
      squat: 'squats',
      lie: 'lies down',
      bow: 'bows',
      wave: 'waves',
      point: 'points',
      talk: 'talks',
      phone: 'on the phone',
      think: 'thinks',
      arms_crossed: 'arms crossed',
      hands_hips: 'hands on hips',
      clap: 'claps',
      cheer: 'cheers',
      salute: 'salutes',
      hold: 'holds something',
      push: 'pushes',
      drink: 'drinks',
      fight: 'on guard',
      look_around: 'looks around',
      dance: 'dances'
    }
  };
  function walkYaw(keys, i) {
    for (let j = i; j < keys.length - 1; j++)
      if (j === i && dist(keys[j].position, keys[j + 1].position) > 1e-6)
        return Math.atan2(
          keys[j + 1].position[0] - keys[j].position[0],
          keys[j + 1].position[2] - keys[j].position[2]
        );
    for (let j = Math.min(i, keys.length - 1); j > 0; j--)
      if (dist(keys[j - 1].position, keys[j].position) > 1e-6)
        return Math.atan2(
          keys[j].position[0] - keys[j - 1].position[0],
          keys[j].position[2] - keys[j - 1].position[2]
        );
    return 0;
  }
  /* Heading before smoothing: along the walk; standing it is the look target, else the set angle, else the last walk. */
  function rawYaw(actor, t, resolve, units) {
    const s = track(actor.keys, t, units),
      k = actor.keys[s.key];
    if (s.act !== 'walk') {
      const to = k.look ? resolve?.(k.look, t) : null;
      if (to && Math.hypot(to[0] - s.position[0], to[2] - s.position[2]) > 1e-4 * units)
        return Math.atan2(to[0] - s.position[0], to[2] - s.position[2]);
      if (finite(k.yaw)) return (k.yaw * Math.PI) / 180;
      let j = s.key;
      while (j > 0 && dist(actor.keys[j - 1].position, actor.keys[j].position) <= 0.08 * units) {
        if (finite(actor.keys[j - 1].yaw)) return (actor.keys[j - 1].yaw * Math.PI) / 180;
        j--;
      }
      if (j > 0) return walkYaw(actor.keys, j - 1);
      return finite(actor.keys[0].yaw) ? (actor.keys[0].yaw * Math.PI) / 180 : 0;
    }
    return walkYaw(actor.keys, s.key);
  }
  // Turning takes about half a second; averaging directions avoids spinning the long way round.
  function heading(actor, t, resolve, units = 1) {
    let x = 0,
      z = 0;
    for (let i = -4; i <= 4; i++) {
      const y = rawYaw(actor, clamp(t + i * 0.06, 0, MAX_TIME), resolve, units),
        w = 1 - Math.abs(i) / 5;
      x += Math.sin(y) * w;
      z += Math.cos(y) * w;
    }
    return Math.hypot(x, z) < 1e-3 ? rawYaw(actor, t, resolve, units) : Math.atan2(x, z);
  }
  /* One leg of a walk. phase counts strides; forward/lift are fractions of the step length and lift height.
    In stance the foot goes straight back at body speed, so it does not slide on the floor. */
  function foot(phase, side) {
    const p = (((phase + (side > 0 ? 0.5 : 0)) % 1) + 1) % 1;
    if (p < 0.5) return { forward: 0.5 - p * 2, lift: 0, stance: true };
    const u = (p - 0.5) * 2,
      e = u * u * (3 - 2 * u);
    return { forward: -0.5 + e, lift: Math.sin(Math.PI * u), stance: false };
  }
  const stepLength = (speed) => clamp(0.38 + 0.24 * speed, 0.4, 1.1);
  function endTime(doc) {
    return Math.max(
      doc.motion_take?.duration || 0,
      ...doc.actors.map((a) => a.keys[a.keys.length - 1].t),
      ...doc.props.map((p) => p.keys[p.keys.length - 1].t)
    );
  }
  /* Where a prop is: between keys it goes like an actor, facing where it goes; standing it keeps its angle. */
  function propAt(p, t, units = 1) {
    const keys = p.keys.map((k) => ({ ...k, act: 'stand', hands: null, look: null })),
      s = track(keys, t, units),
      yaw = s.act === 'walk' ? walkYaw(keys, s.key) : (p.keys[s.key].yaw * Math.PI) / 180;
    return { position: s.position, yaw, walk: s.walk, distance: s.distance };
  }
  const legSpeed = (a, i, units = 1) =>
    i > 0
      ? dist(a.keys[i - 1].position, a.keys[i].position) /
        Math.max(0.05, a.keys[i].t - a.keys[i - 1].t) /
        units
      : 0;
  function pointAt(a, t, eps = 0.051) {
    return a.keys.find((k) => Math.abs(k.t - t) < eps) || null;
  }
  /* Put the actor somewhere at t: moves the key that is there, else adds one that keeps what they were doing. */
  function blockAt(a, t, position) {
    t = Math.round(clamp(t, 0, MAX_TIME) * 10) / 10;
    let k = pointAt(a, t);
    if (k) {
      k.position = position.slice();
      return k;
    }
    if (a.keys.length >= MAX_KEYS) throw Error('走位点过多');
    const prev = a.keys[segment(a.keys, t)];
    k = {
      t,
      position: position.slice(),
      act: t < a.keys[0].t ? 'stand' : SEATED.has(prev.act) || LOW[prev.act] ? 'stand' : prev.act,
      hands: SEATED.has(prev.act) || LOW[prev.act] ? null : prev.hands,
      look: prev.look,
      yaw: null
    };
    a.keys.push(k);
    a.keys.sort((m, n) => m.t - n.t);
    return k;
  }
  function retime(a, k, t) {
    t = Math.round(clamp(t, 0, MAX_TIME) * 10) / 10;
    const i = a.keys.indexOf(k),
      lo = i > 0 ? a.keys[i - 1].t + 0.1 : 0,
      hi = i < a.keys.length - 1 ? a.keys[i + 1].t - 0.1 : MAX_TIME;
    k.t = Math.round(clamp(t, lo, Math.max(lo, hi)) * 10) / 10;
    return k.t;
  }
  function removeActor(doc, id) {
    doc.actors = doc.actors.filter((a) => a.id !== id);
    for (const a of doc.actors) for (const k of a.keys) if (k.look === id) k.look = null;
    for (const p of doc.props) if (p.held?.actor === id) p.held = null;
    for (const c of doc.cameras)
      if (c.follow) {
        if (c.follow.look === id) c.follow.look = null;
        if (c.follow.actor === id) c.follow = null;
        else if (c.follow.over === id) c.follow.over = null;
      }
  }

  /* Where the floor is: triangles binned by x/z. Sides are ignored (steeper than ~60°); faces count either way up.
    kinds (optional): one surface code per triangle (KIND). Water is not stood on: its triangles go to .water, the level
    over the floor below. */
  class Ground {
    constructor(tri, kinds = null) {
      const kept = [],
        wet = [];
      let x0 = Infinity,
        z0 = Infinity,
        x1 = -Infinity,
        z1 = -Infinity;
      for (let i = 0; i + 8 < tri.length; i += 9) {
        const ux = tri[i + 3] - tri[i],
          uy = tri[i + 4] - tri[i + 1],
          uz = tri[i + 5] - tri[i + 2],
          vx = tri[i + 6] - tri[i],
          vy = tri[i + 7] - tri[i + 1],
          vz = tri[i + 8] - tri[i + 2];
        const nx = uy * vz - uz * vy,
          ny = uz * vx - ux * vz,
          nz = ux * vy - uy * vx,
          n = Math.hypot(nx, ny, nz);
        if (!(n > 0) || Math.abs(ny) / n < 0.5) continue;
        if (kinds && kinds[i / 9] === KIND.water) {
          wet.push(i);
          continue;
        }
        kept.push(i);
        for (let k = 0; k < 9; k += 3) {
          x0 = Math.min(x0, tri[i + k]);
          x1 = Math.max(x1, tri[i + k]);
          z0 = Math.min(z0, tri[i + k + 2]);
          z1 = Math.max(z1, tri[i + k + 2]);
        }
      }
      if (wet.length) {
        const w = new Float32Array(wet.length * 9);
        wet.forEach((i, j) => {
          for (let k = 0; k < 9; k++) w[j * 9 + k] = tri[i + k];
        });
        this.water = new Ground(w);
      } else this.water = null;
      this.kinds = kinds;
      this.tri = tri;
      this.count = kept.length;
      if (!kept.length) return;
      const n = (this.n = clamp(Math.round(Math.sqrt(kept.length) / 2), 8, 256));
      this.x0 = x0;
      this.z0 = z0;
      this.sx = Math.max(1e-9, (x1 - x0) / n);
      this.sz = Math.max(1e-9, (z1 - z0) / n);
      const range = (i) => {
        const a = Math.min(tri[i], tri[i + 3], tri[i + 6]),
          b = Math.max(tri[i], tri[i + 3], tri[i + 6]),
          c = Math.min(tri[i + 2], tri[i + 5], tri[i + 8]),
          d = Math.max(tri[i + 2], tri[i + 5], tri[i + 8]);
        return [this.cx(a), this.cx(b), this.cz(c), this.cz(d)];
      };
      const start = (this.start = new Uint32Array(n * n + 1));
      for (const i of kept) {
        const [a, b, c, d] = range(i);
        for (let z = c; z <= d; z++) for (let x = a; x <= b; x++) start[z * n + x + 1]++;
      }
      for (let i = 0; i < n * n; i++) start[i + 1] += start[i];
      const at = start.slice(),
        items = (this.items = new Uint32Array(start[n * n]));
      for (const i of kept) {
        const [a, b, c, d] = range(i);
        for (let z = c; z <= d; z++) for (let x = a; x <= b; x++) items[at[z * n + x]++] = i;
      }
    }
    cx(x) {
      return clamp(Math.floor((x - this.x0) / this.sx), 0, this.n - 1);
    }
    cz(z) {
      return clamp(Math.floor((z - this.z0) / this.sz), 0, this.n - 1);
    }
    heights(x, z, kinds = null) {
      const out = [];
      if (
        !this.count ||
        x < this.x0 - 1e-6 ||
        z < this.z0 - 1e-6 ||
        x > this.x0 + this.sx * this.n + 1e-6 ||
        z > this.z0 + this.sz * this.n + 1e-6
      )
        return out;
      const c = this.cz(z) * this.n + this.cx(x),
        T = this.tri;
      for (let j = this.start[c]; j < this.start[c + 1]; j++) {
        const i = this.items[j],
          ax = T[i],
          az = T[i + 2],
          bx = T[i + 3] - ax,
          bz = T[i + 5] - az,
          dx = T[i + 6] - ax,
          dz = T[i + 8] - az,
          det = bx * dz - bz * dx;
        if (Math.abs(det) < 1e-14) continue;
        const px = x - ax,
          pz = z - az,
          u = (px * dz - pz * dx) / det,
          v = (bx * pz - bz * px) / det;
        if (u < -1e-6 || v < -1e-6 || u + v > 1 + 1e-6) continue;
        out.push(T[i + 1] + u * (T[i + 4] - T[i + 1]) + v * (T[i + 7] - T[i + 1]));
        if (kinds) kinds.push(this.kinds ? this.kinds[i / 9] : 0);
      }
      return out;
    }
    /* What the floor at height y is made of, and how deep water stands over it (scene units; 0 when dry). */
    surface(x, z, y) {
      const ks = [],
        hs = this.heights(x, z, ks);
      let best = -1;
      for (let i = 0; i < hs.length; i++)
        if (best < 0 || Math.abs(hs[i] - y) < Math.abs(hs[best] - y)) best = i;
      const code = best < 0 ? 0 : ks[best];
      let depth = 0;
      if (this.water)
        for (const w of this.water.heights(x, z)) if (w > y - 1e-6) depth = Math.max(depth, w - y);
      return { kind: depth > 0 ? 'water' : KINDS[code] || 'hard', depth };
    }
    /* The surface nearest to a height, within reach; null when there is none (the caller keeps the last height). */
    nearest(x, z, y, reach) {
      let best = null;
      for (const h of this.heights(x, z))
        if (Math.abs(h - y) <= reach && (best === null || Math.abs(h - y) < Math.abs(best - y)))
          best = h;
      return best;
    }
    /* A seat and the floor in front of it: the actor may stand at the chair, or have been put on top of it. */
    seat(x, y, z, yaw, units) {
      const own = this.heights(x, z).filter((h) => h >= y + 0.25 * units && h <= y + 0.7 * units);
      if (own.length) return { seat: Math.max(...own), floor: y };
      const fx = x + Math.sin(yaw) * 0.6 * units,
        fz = z + Math.cos(yaw) * 0.6 * units,
        low = this.heights(fx, fz).filter((h) => h <= y - 0.25 * units && h >= y - 0.75 * units);
      return low.length
        ? { seat: y, floor: Math.max(...low) }
        : { seat: y + 0.45 * units, floor: y };
    }
  }
  /* Two joints of a leg reaching for a foot: hip and knee bend (radians) for foot offset forward/down from the hip. */
  function reach(forward, down, a, b) {
    const d = clamp(Math.hypot(forward, down), Math.abs(a - b) + 1e-4, a + b - 1e-4),
      hip = Math.acos(clamp((a * a + d * d - b * b) / (2 * a * d), -1, 1)),
      knee = Math.PI - Math.acos(clamp((a * a + b * b - d * d) / (2 * a * b), -1, 1));
    return { hip: Math.atan2(forward, down) + hip, knee };
  }
  /* After a new model version: keys whose floor moved by more than a step, with the new height (null = no floor now). */
  function recheck(doc, ground) {
    const out = [],
      u = doc.scale.units;
    for (const a of doc.actors)
      for (const k of a.keys) {
        const y = ground.nearest(k.position[0], k.position[2], k.position[1], 1.5 * u);
        if (y === null || Math.abs(y - k.position[1]) > 0.12 * u)
          out.push({ actor: a.id, key: k, y });
      }
    return out;
  }

  /* ---- Physics common sense for walking (docs/previs-physics.md). Not a simulation: fixed rules a person's body keeps,
    so a walk through water, over sand or ice, up stairs or off an edge looks possible before a video model paints it.
    Surfaces come from the names of a floor's material and object, or from doc.surfaces when the user set them. */
  const KINDS = ['hard', 'water', 'sand', 'ice'],
    KIND = { hard: 0, water: 1, sand: 2, ice: 3 },
    G = 9.81;
  const WORDS = {
    water:
      /\b(water|waters|puddle|pond|lake|river|sea|ocean|liquid|stream|creek|lagoon)\b|水面|水体|池水|湖水|河水|海水|积水|水坑|溪水|^水$/i,
    sand: /\b(sand|sandy|dunes?|beach|desert)\b|沙(?!发)|砂/i,
    ice: /\b(ice|icy|frozen|glacier|rink)\b|冰(?!箱|柜|淇淋|激凌|块)/i
  };
  // Things named after water that nobody walks in.
  const NOT =
    /\b(bottle|pipe|tower|tank|heater|cooler|glass|cup|jug|tap|faucet|fountain|can|gun|melon|lily|color|colour)\b|水管|水箱|水杯|水瓶|水泥|水龙头|水塔/i;
  const words = (s) =>
    String(s || '')
      .replace(/([a-z])([A-Z])/g, '$1 $2')
      .replace(/[_|.\-/\\]+/g, ' ');
  /* One name → a surface, or null when it says nothing. */
  function surfaceOfName(name) {
    const s = words(name);
    if (!s.trim() || NOT.test(s)) return null;
    for (const k of ['ice', 'water', 'sand']) if (WORDS[k].test(s)) return k;
    return null;
  }
  /* The material speaks first (it is what the floor is made of), then the object and its parents. */
  function surfaceOf(material, names = []) {
    return surfaceOfName(material) || names.map(surfaceOfName).find(Boolean) || 'hard';
  }
  const SURF_LIMIT = { sand: 2, ice: 1 }; // m/s: running on soft sand is hard work; on ice anything above a careful walk slips
  // Wading: speed limit by water depth as a fraction of body height (ankle, knee, thigh, chest); deeper is swimming.
  const WADE = [
      [0, 3],
      [0.08, 2.2],
      [0.3, 1.2],
      [0.55, 0.7],
      [0.72, 0.45]
    ],
    DEEP = 0.75;
  function wadeLimit(f) {
    for (let i = 1; i < WADE.length; i++)
      if (f <= WADE[i][0]) {
        const [a, x] = WADE[i - 1],
          [b, y] = WADE[i];
        return x + ((y - x) * (f - a)) / (b - a);
      }
    return WADE[WADE.length - 1][1];
  }
  /* Metres; scaled by body height / 1.7. */
  const HEAD = 1.75,
    CLIMB = 1.2,
    STEP_UP = 0.4,
    STEP_DOWN = 0.6,
    HURT = 2,
    CLIMB_RATE = 0.7,
    DESCENT_RATE = 1.1,
    PROFILE_STEP = 0.04;
  /* Where the feet really are while walking, sampled in time: the floor reached step by step from where the walk began
    (not the height the keys were dragged to), what it is made of, and falls where the floor drops away.
    ground: Ground or null; floorAt-like reach is one person-height. Returns {samples:[{t,x,z,y,kind,depth,fall}],events}. */
  function profile(actor, ground, units = 1) {
    const keys = actor.keys,
      k = actor.height / PERSON,
      u = units,
      out = [],
      events = [],
      t0 = keys[0].t,
      t1 = keys[keys.length - 1].t;
    let cur = null,
      air = null;
    // Where a key puts the feet: on top of what is within a step of the key (not the underside of a slab it was dragged into),
    // else the nearest floor within a person-height, else nowhere.
    // Feet can only be where there is head room: a face with another one just above it is inside something (a slab under a roof,
    // the floor under a table), not a place to stand.
    const roomy = (hs) => (h) => !hs.some((w) => w > h + STEP_UP * k * u && w <= h + HEAD * k * u);
    // A key with no such place within a step is inside something: the feet go on top of it, if that is within head height.
    const settle = (p) => {
      if (!ground?.count) return null;
      const hs = ground.heights(p[0], p[2]),
        open = hs.filter(roomy(hs)),
        near = open.filter((h) => h >= p[1] - STEP_DOWN * k * u && h <= p[1] + STEP_UP * k * u);
      if (near.length) return Math.max(...near);
      const up = open.filter((h) => h > p[1] && h <= p[1] + HEAD * k * u);
      return up.length ? Math.min(...up) : ground.nearest(p[0], p[2], p[1], 1 * u);
    };
    for (let t = t0; t <= t1 + 1e-9; t += PROFILE_STEP) {
      const s = track(keys, t, u),
        p = s.position;
      if (s.act !== 'walk') {
        // standing: on the floor nearest the key, as before
        const h = settle(p),
          y = h ?? p[1],
          f =
            ground?.count && h !== null
              ? ground.surface(p[0], p[2], y)
              : { kind: 'hard', depth: 0 };
        if (air && y < air.y - 1e-6) {
          const q = fallSample(t, p, air, y, f, u);
          q.walk = false;
          out.push(q);
          if (q.landed > 0.5) air = null;
          cur = y;
          continue;
        } // still falling from the last walk
        air = null;
        cur = y;
        out.push({
          t,
          x: p[0],
          z: p[2],
          y,
          kind: f.kind,
          depth: f.depth / u,
          fall: null,
          walk: false
        });
        continue;
      }
      if (cur === null) cur = settle(p) ?? p[1];
      const hs = ground?.count ? ground.heights(p[0], p[2]) : [],
        wet = ground?.water ? ground.water.heights(p[0], p[2]) : [];
      const open = hs.filter(roomy(hs)),
        reach = (h) => h >= cur - STEP_DOWN * k * u && h <= cur + STEP_UP * k * u;
      const step = open.filter(reach),
        below = open.filter((h) => h < cur - STEP_DOWN * k * u),
        above = open.filter((h) => h > cur + STEP_UP * k * u && h <= cur + 2 * k * u),
        inside = hs.filter((h) => reach(h) && !open.includes(h));
      let y = cur,
        kind = 'hard',
        depth = 0,
        event = null;
      // Feet are on the top of whatever is within a step: sand lying on a roof, a tread, a low box (not through them).
      if (step.length) y = Math.max(...step);
      // A rise up to about hip-and-hands height is climbed onto; something higher with floor under it is walked into (a beam, a
      // shelf: duck or go round); a high wall with no floor under it is a climb too.
      else if (above.some((h) => h <= cur + CLIMB * k * u)) {
        event = { type: 'climb', height: (Math.min(...above) - cur) / u };
      } else if (inside.length) {
        const top = hs.filter((h) => h > Math.max(...inside) + STEP_UP * k * u);
        event = {
          type: 'block',
          height: ((top.length ? Math.min(...top) : cur) - Math.max(...inside)) / u
        };
      } else if (below.length) {
        y = Math.max(...below);
        event = { type: 'drop', height: (cur - y) / u };
      } else if (above.length) {
        event = { type: 'climb', height: (Math.min(...above) - cur) / u };
      } else if (wet.some((w) => w >= cur - STEP_DOWN * k * u)) {
        kind = 'water';
        depth = Infinity;
        event = { type: 'deep', height: Infinity };
      } else if (hs.length === 0 && ground?.count) event = { type: 'void', height: 0 };
      if (kind === 'hard' && (step.length || below.length)) {
        const f = ground.surface(p[0], p[2], y);
        kind = f.kind;
        depth = f.depth / u;
      }
      if (kind === 'water' && depth >= DEEP * actor.height && !event)
        event = { type: 'deep', height: depth };
      if (event?.type === 'drop') {
        air = { t, y: cur };
        events.push({ ...event, t, at: [p[0], cur, p[2]] });
      } else if (
        event &&
        !(
          events.length &&
          events[events.length - 1].type === event.type &&
          t - events[events.length - 1].last < 0.3
        )
      )
        events.push({ ...event, t, last: t, at: [p[0], y, p[2]] });
      else if (event) events[events.length - 1].last = t;
      if (air && y < air.y - 1e-6) {
        const q = fallSample(t, p, air, y, { kind, depth: depth * u }, u);
        q.speed = s.speed;
        out.push(q);
        cur = y;
        if (q.landed > 0.5) air = null;
        continue;
      }
      air = null;
      cur = y;
      out.push({ t, x: p[0], z: p[2], y, kind, depth, fall: null, walk: true, speed: s.speed });
    }
    return { samples: out, events };
  }
  /* Gravity from the edge: the feet go down as ½gt² and land on the floor below; landed counts seconds since touching down. */
  function fallSample(t, p, air, floor, f, u) {
    const dt = t - air.t,
      y = air.y - 0.5 * G * dt * dt * u,
      base = { t, x: p[0], z: p[2], kind: f.kind, depth: f.depth / u };
    if (y > floor) return { ...base, y, fall: { from: air.y, since: dt }, walk: false };
    return {
      ...base,
      y: floor,
      fall: null,
      walk: true,
      landed: dt - Math.sqrt(Math.max(0, (2 * (air.y - floor)) / (G * u)))
    };
  }
  /* The feet at time t from a profile (linear between samples; a fall is read exactly). */
  function feetAt(prof, t) {
    const s = prof.samples;
    if (!s.length) return null;
    const x = clamp((t - s[0].t) / PROFILE_STEP, 0, s.length - 1),
      i = Math.floor(x),
      a = s[i],
      b = s[Math.min(s.length - 1, i + 1)],
      w = x - i;
    return {
      y: a.y + (b.y - a.y) * w,
      kind: w < 0.5 ? a.kind : b.kind,
      depth: w < 0.5 ? a.depth : b.depth,
      fall:
        a.fall && b.fall
          ? { from: a.fall.from, since: a.fall.since + (b.fall.since - a.fall.since) * w }
          : a.fall || null,
      landed: a.landed ?? b.landed ?? null
    };
  }
  /* Physics check of a whole play. ground: Ground with kinds. Returns issues, earliest first:
    {actor, t0, t1, type: water|sand|ice|stairs|deep|climb|block|drop|void, speed, limit (m/s), height or depth (m), fixable, hard}.
    Speeds are those of the walk segment; a zone shorter than 0.25 s is ignored. */
  function physics(doc, ground) {
    const out = [],
      u = doc.scale.units;
    for (const a of doc.actors) {
      const prof = profile(a, ground, u),
        s = prof.samples,
        k = a.height / PERSON;
      // Speed zones: where the walk is faster than the surface or the stairs allow.
      let zone = null;
      const close = () => {
        if (zone && zone.t1 - zone.t0 >= 0.25 - 1e-9) out.push(zone);
        zone = null;
      };
      for (let i = 0; i < s.length; i++) {
        const q = s[i];
        if (!q.walk || q.fall || !(q.speed > 0)) {
          close();
          continue;
        }
        let limit = Infinity,
          type = null;
        if (q.kind === 'water' && Number.isFinite(q.depth) && q.depth > 0.02) {
          limit = wadeLimit(q.depth / a.height);
          type = 'water';
        } else if (SURF_LIMIT[q.kind]) {
          limit = SURF_LIMIT[q.kind];
          type = q.kind;
        }
        // Stairs: how fast the floor rises or falls under a walk over about 0.8 s, when it does so in two or more steps
        // (one step up a curb or down into a pool is just a step).
        const j = Math.max(0, i - 10),
          m = Math.min(s.length - 1, i + 10),
          dt = s[m].t - s[j].t;
        let steps = 0,
          ok = dt > 0;
        for (let n = j + 1; n <= m && ok; n++) {
          if (!s[n].walk || s[n].fall) ok = false;
          else if (Math.abs(s[n].y - s[n - 1].y) > 0.03 * u) steps++;
        }
        if (ok && steps >= 2) {
          const rate = (s[m].y - s[j].y) / u / dt,
            cap = rate > 0 ? CLIMB_RATE * k : DESCENT_RATE * k;
          if (Math.abs(rate) > 0.15 && (q.speed * cap) / Math.abs(rate) < limit) {
            limit = (q.speed * cap) / Math.abs(rate);
            type = 'stairs';
          }
        }
        if (type && q.speed > limit * 1.05) {
          if (zone && zone.type === type && q.t - zone.t1 < PROFILE_STEP * 1.5) {
            zone.t1 = q.t;
            zone.limit = Math.min(zone.limit, limit);
            zone.speed = Math.max(zone.speed, q.speed);
            if (type === 'water') zone.height = Math.max(zone.height, q.depth);
          } else {
            close();
            zone = {
              actor: a.id,
              t0: q.t,
              t1: q.t,
              type,
              speed: q.speed,
              limit,
              height: type === 'water' ? q.depth : 0,
              fixable: true,
              hard: true
            };
          }
        } else close();
      }
      close();
      for (const e of prof.events) {
        if (e.type === 'drop' && e.height < STEP_DOWN * k) continue;
        out.push({
          actor: a.id,
          t0: e.t,
          t1: e.last ?? e.t,
          type: e.type,
          speed: 0,
          limit: 0,
          height: e.height,
          fixable: false,
          hard: e.type === 'drop' ? e.height >= HURT * k : true
        });
      }
    }
    return out.sort((a, b) => a.t0 - b.t0);
  }
  /* The original video's own shots, from its tracked camera: a cut is where the camera jumps (over 0.5 m or 14° between two
    tracked pictures, and over three times the motion around it). frames: [{time, position, quaternion, fov}]. A "shot" under 0.3 s is tracking noise and stays with the one
    before; at most max shots (the rest stay in the last). → [{start (s, on the 0.1 s grid; the first is 0), frames}] */
  function sourceShots(frames, units = 1, max = MAX_CAMERAS) {
    const list = frames
      .filter((f) => f && finite(f.time) && f.time >= 0 && f.time <= MAX_TIME)
      .sort((a, b) => a.time - b.time);
    if (!list.length) return [];
    // A camera tracking a runner may move half a metre between pictures, so a jump is measured against the motion around it.
    const move = [0],
      turn = [0];
    for (let i = 1; i < list.length; i++) {
      const a = list[i - 1],
        b = list[i];
      move.push(Math.hypot(...b.position.map((v, k) => v - a.position[k])) / units);
      turn.push(
        (2 *
          Math.acos(
            Math.min(1, Math.abs(b.quaternion.reduce((s, v, k) => s + v * a.quaternion[k], 0)))
          ) *
          180) /
          Math.PI
      );
    }
    const median = (v) => {
        const w = v.slice().sort((a, b) => a - b);
        return w.length ? w[w.length >> 1] : 0;
      },
      around = (v, i) => median([...v.slice(Math.max(1, i - 5), i), ...v.slice(i + 1, i + 6)]);
    const jump = (i) =>
      move[i] > Math.max(0.5, 3 * around(move, i) + 0.2) ||
      turn[i] > Math.max(14, 3 * around(turn, i) + 5);
    const out = [{ start: 0, frames: [list[0]] }];
    for (let i = 1; i < list.length; i++) {
      const last = out[out.length - 1],
        t = Math.round(list[i].time * 10) / 10;
      if (
        jump(i) &&
        out.length < max &&
        t > last.start &&
        list[i].time - last.frames[0].time >= 0.3
      )
        out.push({ start: t, frames: [list[i]] });
      else last.frames.push(list[i]);
    }
    return out;
  }
  /* What is under an actor's feet over time, for words (shot descriptions, the film prompt): spans of water, sand or ice
    of at least 0.3 s, and falls. → [{kind:'water'|'sand'|'ice'|'fall', t0, t1, depth|height (m)}] in time order. */
  function contacts(actor, ground, units = 1) {
    const prof = profile(actor, ground, units),
      out = [];
    let span = null;
    const close = () => {
      if (span && span.t1 - span.t0 >= 0.3 - 1e-9) out.push(span);
      span = null;
    };
    for (const q of prof.samples) {
      const kind = q.fall
        ? null
        : q.kind === 'water' && q.depth > 0.05
          ? 'water'
          : q.kind === 'sand' || q.kind === 'ice'
            ? q.kind
            : null;
      if (kind && span && span.kind === kind && q.t - span.t1 < PROFILE_STEP * 1.5) {
        span.t1 = q.t;
        if (kind === 'water' && Number.isFinite(q.depth))
          span.depth = Math.max(span.depth, q.depth);
        continue;
      }
      close();
      if (kind)
        span = {
          kind,
          t0: q.t,
          t1: q.t,
          ...(kind === 'water' ? { depth: Number.isFinite(q.depth) ? q.depth : 0 } : {})
        };
    }
    close();
    for (const e of prof.events)
      if (e.type === 'drop' && e.height >= (STEP_DOWN * actor.height) / PERSON)
        out.push({ kind: 'fall', t0: e.t, t1: e.t, height: e.height });
    return out.sort((a, b) => a.t0 - b.t0);
  }
  /* Make the walks keep the speed limits found by physics(): a slow zone inside a longer walk gets its own walking keys
    at its ends, then that stretch takes as long as it needs and everything after it in that actor's play moves later.
    Changes doc in place; returns how many stretches were slowed. Throws when the play would pass 60 s. */
  function fixPhysics(doc, ground) {
    const u = doc.scale.units;
    let fixed = 0;
    for (let round = 0; round < 40; round++) {
      const issue = physics(doc, ground).find((x) => x.fixable);
      if (!issue) break;
      const a = doc.actors.find((x) => x.id === issue.actor),
        i = segment(a.keys, issue.t0),
        p = a.keys[i],
        q = a.keys[i + 1];
      if (!q) break;
      const lead = issue.t0 - p.t,
        tail = q.t - issue.t1;
      // Split off the zone when it is only part of the walk (keys are on a 0.1 s grid, so leave room).
      const through = CARRY.has(p.act) ? p.act : 'stand',
        split = (at) => {
          const k = blockAt(a, at, track(a.keys, at, u).position);
          Object.assign(k, { act: through, hands: p.hands, look: p.look, yaw: null });
        };
      if (lead > 0.35 && a.keys.length < MAX_KEYS) {
        const at = Math.floor(issue.t0 * 10) / 10;
        if (at - p.t >= 0.2 && !pointAt(a, at)) {
          split(at);
          continue;
        }
      }
      if (tail > 0.35 && a.keys.length < MAX_KEYS) {
        const at = Math.ceil(issue.t1 * 10) / 10;
        if (q.t - at >= 0.2 && !pointAt(a, at)) {
          split(at);
          continue;
        }
      }
      const d = q.t - p.t,
        need = Math.ceil((((d * issue.speed) / issue.limit) * 1.08 + 0.05) * 10) / 10,
        shift = Math.round((need - d) * 10) / 10;
      if (shift <= 0) break;
      if (a.keys[a.keys.length - 1].t + shift > MAX_TIME) throw Error('按物理放慢后超过 60 秒了');
      for (let m = i + 1; m < a.keys.length; m++)
        a.keys[m].t = Math.round((a.keys[m].t + shift) * 10) / 10;
      fixed++;
    }
    return fixed;
  }
  root.PoohPrevisStage = {
    cameraTimeLimit,
    TIERS,
    representation,
    exportTier,
    frameFraction,
    sourceShots,
    contacts,
    KINDS,
    KIND,
    surfaceOf,
    surfaceOfName,
    profile,
    feetAt,
    physics,
    fixPhysics,
    wadeLimit,
    path,
    povPose,
    SHAPES,
    propAt,
    HANDS,
    BODIES,
    SEATED,
    CARRY,
    LOW,
    MAX_CROWD,
    ACT_NAMES,
    walkKeys,
    simplify,
    members,
    SCHEMA,
    migrate,
    MAX_CAMERAS,
    SIZES,
    newFollow,
    followPose,
    program,
    cutAt,
    moveCut,
    removeCut,
    removeCamera,
    filmEnd,
    autoEnd,
    ACTS,
    COLORS,
    MAX_TIME,
    MAX_ACTORS,
    PERSON,
    RUN,
    empty,
    validate,
    track,
    travel,
    heading,
    foot,
    stepLength,
    endTime,
    legSpeed,
    pointAt,
    blockAt,
    retime,
    removeActor,
    Ground,
    reach,
    recheck,
    dist,
    segment
  };
})(typeof window !== 'undefined' ? window : globalThis);
