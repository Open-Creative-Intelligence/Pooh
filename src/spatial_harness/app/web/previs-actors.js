/* Stand-in actors in Shot mode. Place people on the white model, block them over time and see them through the
   shot. Timing and ground rules are in previs-stage-core.js; the play is stored once per project (app/previs_stage.py),
   so it stays when a new model version is accepted. Stand-ins are never part of the model: they live in their own scene
   group, appear only in Shot mode and stay out of exports. This code runs locally. */
'use strict';
(() => {
  const S = window.PoohPrevisStage,
    shot = window.poohShotMode,
    $ = (id) => document.getElementById(id);
  if (!S || !shot || window.poohStage) return;
  const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z),
    canvas = renderer.domElement;
  const clone = (x) => JSON.parse(JSON.stringify(x)),
    uid = () =>
      'a' +
      (globalThis.crypto?.randomUUID?.() || String(Date.now())).replace(/[^\w]/g, '').slice(0, 16);
  let propId = null,
    draft = null,
    crowdId = null,
    plan = null,
    line = null,
    doc = S.empty(),
    revision = 0,
    pid = null,
    loading = null,
    loadError = '',
    dirty = false,
    selected = null,
    undo = [],
    mode = null,
    ground = null,
    groundKey = '',
    moved = [],
    blocked = new Set(),
    animated = [];
  const kept = new Map(); // unsaved plays of projects visited earlier in this page
  const units = () => doc.scale.units,
    actor = () => doc.actors.find((a) => a.id === selected) || null,
    now = () => shot.info().t;
  const propNow = () => doc.props.find((p) => p.id === propId) || null;
  const crowdNow = () => doc.crowds.find((c) => c.id === crowdId) || null;
  const redraw = () => requestDraw(),
    say = (text, act) => shot.say(text, act);

  // ---------------------------------------------------------------- stand-in figure, 1.7 m tall, facing +z
  const root = new THREE.Group();
  root.name = 'Pooh stage actors';
  root.userData.stageActors = true;
  root.visible = false;
  scene.add(root);
  const marks = new THREE.Group();
  marks.name = 'Pooh stage marks';
  marks.userData.referenceHelper = true;
  marks.visible = false;
  scene.add(marks);
  const F = window.PoohFigure;
  function figure(a, tier) {
    const g = F.build(THREE, a.body, a.color, tier),
      pick = new THREE.Mesh(
        new THREE.CylinderGeometry(0.3, 0.3, 1.75, 10),
        new THREE.MeshBasicMaterial({ visible: false })
      );
    pick.position.y = 0.87;
    pick.userData.actor = a.id;
    g.add(pick);
    g.userData.pick = pick;
    root.add(g);
    return g;
  }
  function drop(g) {
    g.parent.remove(g);
    g.traverse((o) => {
      o.geometry?.dispose();
      o.material?.dispose?.();
    });
  }
  const figures = new Map();
  function syncFigures() {
    for (const [id, g] of figures) {
      const a = doc.actors.find((a) => a.id === id);
      if (!a || a.color !== g.userData.color || a.body !== g.userData.body) {
        drop(g);
        figures.delete(id);
      }
    }
    for (const a of doc.actors)
      if (!figures.has(a.id))
        figures.set(
          a.id,
          figure(
            a,
            a.representation === 'one' || a.representation === 'two' ? a.representation : 'full'
          )
        );
    syncCrowds();
    syncProps();
  }
  /* Crowds: one instanced mesh per body part, so hundreds of people stay cheap. People stand on the floor under them. */
  const crowdRoot = new THREE.Group();
  root.add(crowdRoot);
  const crowds = new Map(),
    bodies = new Map();
  function rigOf(body, tier = 'full') {
    const key = body + '/' + tier;
    if (!bodies.has(key)) bodies.set(key, F.build(THREE, body, '#ffffff', tier));
    return bodies.get(key);
  }
  function dropCrowd(entry) {
    for (const m of entry.meshes) {
      crowdRoot.remove(m);
      m.material.dispose();
      m.dispose?.();
    }
  }
  function syncCrowds(pose, locked) {
    const want = new Set(doc.crowds.map((c) => c.id));
    for (const [id, entry] of crowds)
      if (!want.has(id)) {
        dropCrowd(entry);
        crowds.delete(id);
      }
    for (const c of doc.crowds) {
      const key = JSON.stringify(c) + groundKey + units(),
        old = crowds.get(c.id);
      const people = old?.key === key ? old.people : S.members(c, units());
      if (people !== old?.people)
        people.forEach((m, i) => {
          m.ordinal = i + 1;
          m.y = floorAt(m.x, m.z, c.position[1]) ?? c.position[1];
        });
      const tiers = people.map((m) => {
        const fraction = S.frameFraction([m.x, m.y, m.z], m.height * units(), pose);
        const act = c.act === 'mix' && fraction > 0.12 ? m.act : c.act;
        return S.exportTier(
          locked,
          'crowd/' + c.id + '/' + m.ordinal,
          S.representation(c.representation, act, true, fraction)
        );
      });
      const signature = tiers.join('/');
      if (old?.key === key && old.signature === signature) continue;
      if (old) dropCrowd(old);
      const groups = new Map();
      people.forEach((m, i) => {
        const k = m.body + '/' + tiers[i];
        if (!groups.has(k)) groups.set(k, []);
        groups.get(k).push(m);
      });
      const entry = {
        key,
        signature,
        people,
        meshes: [],
        groups: [],
        moving: people.some((m) => F.MOVING.has(m.act)),
        drawn: null
      };
      for (const [body, list] of groups) {
        const rig = rigOf(...body.split('/')),
          parts = [];
        rig.traverse((o) => {
          if (o.isMesh) parts.push(o);
        });
        const meshes = parts.map((o) => {
          const own = o.userData.kind === 'top' || o.userData.kind === 'leg',
            mat = new THREE.MeshStandardMaterial({
              color: own ? 0xffffff : o.material.color,
              roughness: 0.85
            }),
            im = new THREE.InstancedMesh(o.geometry, mat, list.length);
          im.frustumCulled = false;
          if (own)
            list.forEach((m, i) =>
              im.setColorAt(
                i,
                new THREE.Color(m.color).multiplyScalar(o.userData.kind === 'leg' ? 0.45 : 1)
              )
            );
          crowdRoot.add(im);
          entry.meshes.push(im);
          return im;
        });
        entry.groups.push({ rig, parts, meshes, list });
      }
      crowds.set(c.id, entry);
    }
  }
  function poseCrowds(t) {
    for (const e of crowds.values()) {
      if (e.drawn !== null && (!e.moving || e.drawn === t)) continue;
      e.drawn = t;
      for (const g of e.groups) {
        g.list.forEach((m, i) => {
          const k = (units() * m.height) / S.PERSON,
            sit = S.SEATED.has(m.act);
          let y = m.y,
            seat = null;
          if (sit) {
            const q = ground?.count
              ? ground.seat(m.x, m.y, m.z, m.yaw, units())
              : { seat: m.y + 0.45 * units(), floor: m.y };
            y = q.floor;
            seat = Math.max(0.3, Math.min(0.8, (q.seat - q.floor) / k + 0.1));
          }
          g.rig.position.set(m.x, y, m.z);
          g.rig.rotation.y = m.yaw;
          g.rig.scale.setScalar(k);
          F.apply(
            THREE,
            g.rig.userData.parts,
            { mix: m.act === 'stand' ? [] : [[m.act, 1]], seat, time: t + m.phase },
            S.reach
          );
          g.rig.updateMatrixWorld(true);
          g.parts.forEach((o, n) => g.meshes[n].setMatrixAt(i, o.matrixWorld));
        });
        for (const m of g.meshes) m.instanceMatrix.needsUpdate = true;
      }
    }
  }
  const floorAt = (x, z, y) => ground?.nearest(x, z, y, 1 * units()) ?? null;
  function resolve(look, t) {
    if (look === 'camera') return shot.cameraAt(t);
    const a = doc.actors.find((a) => a.id === look);
    return a ? S.track(a.keys, t, units()).position : null;
  }
  /* Where an actor really stands: the key path on the floor reached step by step (previs-stage-core.js profile: water is
    waded through to its bottom, a drop is a fall under gravity), averaged over a step so stairs read as a climb. */
  const profiles = new Map();
  function profileOf(a) {
    const key = JSON.stringify(a.keys) + a.height + ':' + groundKey + ':' + units();
    let e = profiles.get(a.id);
    if (!e || e.key !== key) {
      e = { key, prof: S.profile(a, ground?.count ? ground : null, units()) };
      profiles.set(a.id, e);
      if (profiles.size > 60) profiles.delete(profiles.keys().next().value);
    }
    return e.prof;
  }
  function stand(a, t) {
    const s = S.track(a.keys, t, units()),
      p = s.position,
      prof = profileOf(a),
      f = S.feetAt(prof, t);
    if (!f) return s;
    s.feet = f;
    p[1] = f.y;
    if (s.act === 'walk' && !f.fall) {
      const o = S.feetAt(prof, Math.max(0, t - 0.12)),
        q = S.feetAt(prof, t + 0.12);
      if (!o.fall && !q.fall) p[1] = (o.y + f.y + q.y) / 3;
    }
    return s;
  }
  // What the actor is doing around a time, as weights that add up to one, so actions blend.
  function doing(a, t) {
    const out = new Map(),
      hands = new Map();
    out.hands = hands;
    for (let i = -2; i <= 2; i++) {
      const q = S.track(a.keys, Math.max(0, t + i * 0.1), units()),
        act = a.keys[q.key].act,
        h = a.keys[q.key].hands;
      if (h) hands.set(h, (hands.get(h) || 0) + 0.2);
      const name = q.act === 'walk' ? (S.CARRY.has(act) ? 'carry:' + act : 'walk') : q.act;
      out.set(name, (out.get(name) || 0) + 0.2);
    }
    return out;
  }
  const seated = (mix) => (mix.get('sit') || 0) + (mix.get('sit_type') || 0);
  // Weighted one after another by apply(): turn plain weights into successive blends.
  function successive(mix) {
    let rest = 1;
    const list = [...mix].filter(([n]) => n !== 'walk' && n !== 'stand'),
      base = 1 - list.reduce((n, x) => n + x[1], 0);
    rest = Math.max(0, base);
    return list
      .map(([n, k]) => {
        rest += k;
        return [n, rest > 0 ? Math.min(1, k / rest) : 0];
      })
      .concat(overlay(mix.hands));
  }
  // What the hands do lies over whatever the body does: sitting on the phone, walking and waving.
  function overlay(hands) {
    if (!hands) return [];
    let rest = 1 - [...hands].reduce((n, x) => n + x[1], 0);
    return [...hands].map(([n, k]) => {
      rest += k;
      return ['carry:' + n, rest > 0 ? Math.min(1, k / rest) : 0];
    });
  }
  function poseActor(a, g, t) {
    const s = stand(a, t),
      u = units(),
      k = (u * a.height) / S.PERSON,
      yaw = S.heading(a, t, resolve, u),
      p = s.position,
      key = a.keys[s.key],
      mix = doing(a, t),
      sit = seated(mix);
    const seat = sit > 0 ? sitPlace(a, t, yaw) : null,
      floor = seat ? p[1] + (seat.floor - p[1]) * sit : p[1];
    g.scale.setScalar(k);
    g.position.set(p[0], floor, p[2]);
    g.rotation.y = yaw;
    // What the feet are in: water lifts the knees and spreads the arms, sand lets the feet sink, ice spreads the arms;
    // in the air the legs stop stepping, and landing bends the knees.
    const under = s.feet || {},
      deep = under.kind === 'water' ? Math.min(1, (under.depth || 0) / a.height) : 0,
      falling = !!under.fall,
      landing =
        under.landed != null && under.landed >= 0 && under.landed < 0.35
          ? 1 - under.landed / 0.35
          : 0;
    const spread = falling
        ? 0.85
        : Math.max(
            deep > 0 ? Math.min(0.55, 0.15 + deep * 1.4) : 0,
            under.kind === 'ice' ? 0.35 : 0
          ),
      liftBy =
        deep > 0
          ? 1 + Math.min(1.2, deep * 4)
          : under.kind === 'sand'
            ? 1.35
            : under.kind === 'ice'
              ? 0.55
              : 1;
    if (under.kind === 'sand' && !falling) g.position.y -= 0.03 * k;
    const dir = [Math.sin(yaw), Math.cos(yaw)],
      step = S.stepLength(s.speed),
      w = s.walk * (1 - sit) * (falling ? 0 : 1),
      phase = (s.strides * S.PERSON) / a.height,
      feet = {};
    for (const [n, side] of [
      ['l', 1],
      ['r', -1]
    ]) {
      const f = S.foot(phase, side),
        at = (d) => {
          const x = p[0] + dir[0] * d * k,
            z = p[2] + dir[1] * d * k,
            h = floorAt(x, z, p[1]);
          return h === null ? 0 : Math.max(-0.35, Math.min(0.35, (h - p[1]) / k));
        };
      let y = 0;
      if (w > 0)
        if (f.stance) y = at(f.forward * step);
        else {
          const e = f.forward + 0.5,
            run = (((phase + (side > 0 ? 0.5 : 0)) % 1) - 0.5) * 2;
          y =
            at(-(run + 0.5) * step) * (1 - e) +
            at((1 - run + 0.5) * step) * e +
            f.lift * Math.min(0.16, 0.06 + 0.04 * s.speed) * liftBy;
        }
      feet[n] = { forward: f.forward * step * w, y: y * w };
    }
    const to = key.look ? resolve(key.look, t) : null;
    let turn = 0;
    if (to) {
      turn = Math.atan2(to[0] - p[0], to[2] - p[2]) - yaw;
      turn = Math.atan2(Math.sin(turn), Math.cos(turn));
      turn = Math.max(-1.1, Math.min(1.1, turn)) * (Math.abs(turn) > 2.4 ? 0 : 1);
    }
    F.apply(
      THREE,
      g.userData.parts,
      {
        mix: successive(mix),
        feet,
        walk: w,
        spread,
        dip: landing * 0.16,
        swing: -Math.cos(phase * 2 * Math.PI) * 0.45 * w * (1 - spread * 0.6),
        speed: s.speed,
        seat: seat ? Math.max(0.3, Math.min(0.8, (seat.seat - seat.floor) / k + 0.1)) : null,
        time: t,
        look: turn
      },
      S.reach
    );
  }
  /* Who a camera frames: feet, body height and size, averaged over a moment so the camera does not bob with the steps. */
  function subject(id, t) {
    const a = doc.actors.find((a) => a.id === id);
    if (!a) return null;
    const u = units(),
      p = [0, 0, 0];
    for (let i = -2; i <= 2; i++) {
      const q = stand(a, Math.max(0, t + i * 0.18)).position;
      for (let k = 0; k < 3; k++) p[k] += q[k] / 5;
    }
    const mix = doing(a, t),
      sit = seated(mix);
    const size = a.height * u,
      yaw = S.heading(a, t, (look, at) => (look === 'camera' ? null : resolve(look, at)), u);
    let height = size;
    if (sit) {
      const s = sitPlace(a, t, yaw);
      height += (s.seat - s.floor + 0.5 * size - size) * sit;
      p[1] += (s.floor - p[1]) * sit;
    }
    let low = 1;
    for (const [n, w] of mix) if (S.LOW[n]) low += (S.LOW[n] - 1) * w;
    return { position: p, height: height * low, size, yaw };
  }
  /* Someone or something of the set over the whole clip: measured once by running the set's own animation, then put back. */
  const measured = new Map();
  let bodyIndex = null;
  function modelBodies() {
    if (!bodyIndex || bodyIndex.model !== model)
      bodyIndex = { model, ...PoohHealth.groups(model, window.poohMotion) };
    return bodyIndex;
  }
  function ownerOf(o) {
    let g = modelBodies().owner.get(o);
    if (!g)
      o?.traverse((n) => {
        g ||= modelBodies().owner.get(n);
      });
    return g;
  }
  function nodesOf(thing) {
    return [
      ...new Set(
        thing.nodes
          .map((n) => model?.getObjectByName(n) || window.poohMotion?.oldPart(n))
          .filter(Boolean)
      )
    ];
  }
  // A skinned mesh still reports the box of its bind pose, which can be metres away: rigid parts and bones are used instead.
  function rigidBox(list, bones = false) {
    const b = new THREE.Box3(),
      p = V();
    for (const n of list)
      n.traverse((o) => {
        if (o.isSkinnedMesh) {
          if (bones) for (const k of o.skeleton.bones) b.expandByPoint(k.getWorldPosition(p));
        } else if (o.isMesh && o.geometry) {
          if (!o.geometry.boundingBox) o.geometry.computeBoundingBox();
          b.union(o.geometry.boundingBox.clone().applyMatrix4(o.matrixWorld));
        }
      });
    return b;
  }
  function measureThing(nodes) {
    const b = new THREE.Box3(),
      p = V();
    let skinned = false,
      meshes = 0;
    for (const n of nodes)
      n.traverse((o) => {
        if (o.isSkinnedMesh) {
          skinned = true;
          for (const bone of o.skeleton.bones) b.expandByPoint(bone.getWorldPosition(p));
        } else if (o.isMesh) {
          meshes++;
          b.expandByObject(o);
        }
      });
    // Which way they face: eyes, glasses, nose or mouth against the head; else the toes against the ankles; else left against right of the skeleton.
    const FACE = /(nose|lens|spectacle|glasses|eye(?!brow)|iris|mouth|lips?(_|$)|pupil)/i,
      HEAD = /(head|neck|face|skull)/i,
      FOOT = /(shoe|foot|toe|boot)/i,
      mid = (o) => {
        const x = rigidBox([o]);
        return x.isEmpty() ? null : x.getCenter(V());
      },
      mean = (l) =>
        l.length ? l.reduce((s, q) => s.add(q), V()).multiplyScalar(1 / l.length) : null;
    const faces = [],
      eyes = [];
    let head = null,
      feet = V(),
      left = [],
      right = [];
    for (const n of nodes)
      n.traverse((o) => {
        const nm = o.name || '';
        if (!head && !o.isMesh && !o.isBone && HEAD.test(nm) && o.children.length) head = o;
        if (o.isMesh && !o.isSkinnedMesh && FACE.test(nm)) {
          const q = mid(o);
          if (q) {
            faces.push(q);
            if (/(lens|eye(?!brow)|iris|pupil)/i.test(nm)) eyes.push(q.clone());
          }
        }
        if (o.isMesh && !o.isSkinnedMesh && FOOT.test(nm)) {
          const q = mid(o),
            a = o.parent.getWorldPosition(V());
          if (q) feet.add(q.sub(a).setY(0));
        }
        if (o.isBone) {
          const s = /(^|[^a-z])(left|l)([^a-z]|$)|left/i.test(nm)
            ? left
            : /(^|[^a-z])(right|r)([^a-z]|$)|right/i.test(nm)
              ? right
              : null;
          if (s) s.push(o.getWorldPosition(V()));
        }
      });
    let face = null;
    const hc = head && faces.length ? mid(head) : null,
      f = mean(faces);
    if (hc && f) {
      const d = f.clone().sub(hc);
      if (Math.hypot(d.x, d.z) > 0.015 * units()) face = Math.atan2(d.x, d.z);
      // Two eyes give it exactly: straight out from the line between them, on the side away from the middle of the head.
      let pair = null,
        far = 0.02 * units();
      for (let i = 0; i < eyes.length; i++)
        for (let j = 0; j < i; j++) {
          const w = Math.hypot(eyes[i].x - eyes[j].x, eyes[i].z - eyes[j].z);
          if (w > far && w < 0.16 * units()) {
            far = w;
            pair = [eyes[i], eyes[j]];
          }
        }
      if (pair && face !== null) {
        const e = pair[0].clone().sub(pair[1]),
          n = [-e.z, e.x],
          s = n[0] * d.x + n[1] * d.z < 0 ? -1 : 1;
        face = Math.atan2(n[0] * s, n[1] * s);
      }
    }
    if (face === null && feet.lengthSq() > 1e-4 * units() * units())
      face = Math.atan2(feet.x, feet.z);
    if (face === null && left.length && right.length) {
      const d = mean(left).sub(mean(right));
      if (Math.hypot(d.x, d.z) > 0.03 * units()) face = Math.atan2(-d.z, d.x);
    }
    let eye = mean(eyes);
    const group = ownerOf(nodes[0]);
    if (group) {
      const posed = PoohHealth.body(THREE, group.meshes);
      if (posed) {
        eye = posed.head;
        b.copy(posed.box);
      }
    }
    if (b.isEmpty()) return null;
    const c = b.getCenter(V()),
      pad = skinned && !meshes ? 0.08 * units() : 0;
    return {
      position: [c.x, b.min.y - pad * 0.5, c.z],
      height: b.max.y - b.min.y + pad,
      face,
      eye: eye ? eye.toArray() : null
    };
  }
  function thingPath(thing) {
    // The set's animation player loads after the model: a path measured before it is ready would be frozen at the
    // first pose for good, so its length is part of the key and the path is measured again once it is there.
    const e = window.spatialSceneAnimation,
      info = e?.info?.();
    const key = PoohHealth.pathKey(model?.uuid, thing, info, doc.set);
    if (measured.has(key)) return measured.get(key);
    const nodes = nodesOf(thing);
    if (!nodes.length) {
      measured.set(key, null);
      return null;
    }
    const moves =
      info &&
      info.clips > 0 &&
      info.duration > 0 &&
      animated.some((a) =>
        nodes.some((n) => {
          for (let x = a; x; x = x.parent) if (x === n) return true;
          for (let x = n; x; x = x.parent) if (x === a) return true;
          return false;
        })
      );
    const step = 1 / 24,
      count = moves ? Math.min(1441, Math.ceil(info.duration / step) + 1) : 1,
      out = [];
    const was = shot.info().exporting,
      back = info?.time ?? 0;
    shot.setExporting(true);
    try {
      for (let i = 0; i < count; i++) {
        if (moves) {
          e.sampleModel(i * step);
          model.updateMatrixWorld(true);
        }
        const m = withSet(() => measureThing(nodes));
        if (m) out.push(m);
      }
    } finally {
      if (moves) {
        e.sampleModel(back);
        model.updateMatrixWorld(true);
      }
      shot.setExporting(was);
    }
    const f = out.length ? S.path(out, step) : null;
    if (measured.size > 60) measured.clear();
    measured.set(key, f);
    return f;
  }
  const thingAt = (thing, t) => thingPath(thing)?.(t) || null;
  /* Whoever a camera goes with, actor or thing of the set. */
  function followed(f, t) {
    if (!f.thing) return subject(f.actor, t);
    const q = thingAt(whole(f.thing), t);
    return q && { ...q, size: q.height, yaw: q.yaw ?? (f.angle * Math.PI) / 180 };
  }
  /* Through an actor's eyes at a time: what they look at decides the direction, else where they are heading. */
  /* A reconstructed person is often split into parts named by their track (p0-o0 torso, p0-o0 head, p0-o0 arm_L, ...).
    Whatever part was picked, a point of view belongs to the whole person: their eyes, and none of them in the picture. */
  function whole(thing) {
    const g = ownerOf(nodesOf(thing)[0]);
    if (g) return { ...thing, nodes: g.meshes.map((n) => n.name) };
    const m = /^(p\d+-o\d+)[ _]/.exec(thing?.name || thing?.nodes?.[0] || '');
    if (!m || !model) return thing;
    const pre = m[1],
      tops = [];
    model.traverse((o) => {
      if (!(
        o.name.startsWith(pre + '_') ||
        o.name.startsWith(pre + ' ') ||
        o.userData?.track_id === pre
      ))
        return;
      for (let x = o.parent; x; x = x.parent) if (tops.includes(x)) return;
      tops.push(o);
    });
    return tops.length ? { ...thing, nodes: tops.map((o) => o.name) } : thing;
  }
  function pov(f, t) {
    if (f.thing) f = { ...f, thing: whole(f.thing) };
    const id = f.actor,
      u = units(),
      gaze = (at) => {
        let aim = f.look;
        if (f.gaze) {
          let e = null;
          for (const g of f.gaze) if (g.t <= at + 1e-6) e = g;
          if (e?.point) return e.point;
          if (e?.thing) {
            const q = thingAt(e.thing, at);
            return q
              ? q.eye || [
                  q.position[0],
                  q.position[1] + q.height * (q.yaw === null ? 0.5 : 0.93),
                  q.position[2]
                ]
              : null;
          }
          aim = e ? e.look : null;
        }
        const w = aim && doc.props.find((x) => x.id === aim);
        if (w) {
          const q = S.propAt(w, at, u).position,
            e = props.get(w.id);
          return [q[0], q[1] + (e ? Math.max(0.05, e.box.max.y * 0.7) : 0.2) * u, q[2]];
        }
        const b = aim && doc.actors.find((x) => x.id === aim);
        if (b) {
          const s = subject(b.id, at);
          return [s.position[0], s.position[1] + s.height * 0.93, s.position[2]];
        }
        return null;
      };
    if (f.thing) {
      if (!thingPath(f.thing)) return null;
      return S.povPose((at) => {
        const s = thingAt(f.thing, at),
          p = s.eye || [s.position[0], s.position[1] + s.height * 0.93, s.position[2]],
          g = gaze(at);
        let dir = g ? g.map((v, i) => v - p[i]) : [Math.sin(s.yaw), -0.06, Math.cos(s.yaw)];
        const l = Math.hypot(...dir) || 1;
        dir = dir.map((v) => v / l);
        return {
          position: [p[0] + dir[0] * 0.025 * s.height, p[1], p[2] + dir[2] * 0.025 * s.height],
          dir
        };
      }, t);
    }
    const a = doc.actors.find((x) => x.id === id);
    if (!a) return null;
    const yawOf = (look, at) => (look === 'camera' ? null : resolve(look, at));
    const eyeOf = (b, at) => {
      const fig = rigOf(b.body);
      if (fig) {
        poseActor(b, fig, at);
        fig.updateWorldMatrix(true, true);
        return fig.userData.parts.head.children[0].getWorldPosition(V()).toArray();
      }
      const s = subject(b.id, at);
      return [s.position[0], s.position[1] + s.height * 0.93, s.position[2]];
    };
    return S.povPose((at) => {
      const p = eyeOf(a, at),
        s = S.track(a.keys, at, u),
        k = a.keys[s.key],
        other =
          gaze(at) ||
          (k.look && k.look !== 'camera' && doc.actors.some((b) => b.id === k.look)
            ? eyeOf(
                doc.actors.find((b) => b.id === k.look),
                at
              )
            : null);
      let dir;
      if (other) {
        const q = other;
        dir = q.map((v, i) => v - p[i]);
        const l = Math.hypot(...dir) || 1;
        dir = dir.map((v) => v / l);
      } else {
        const y = S.heading(a, at, yawOf, u);
        dir = [
          Math.sin(y),
          s.act === 'sit_type' ? -0.45 : k.act === 'lie' ? 0.9 : -0.06,
          Math.cos(y)
        ];
      }
      return {
        position: [
          p[0] + dir[0] * 0.025 * a.height * u,
          p[1],
          p[2] + dir[2] * 0.025 * a.height * u
        ],
        dir
      };
    }, t);
  }
  // The person whose eyes these are is not in their own picture.
  /* Skinned parts (arms and legs of a rigged figure) often stand beside their skeleton in the file, so they are found by their bones. */
  function partsOf(thing) {
    const nodes = nodesOf(thing),
      held = (o) => {
        for (; o; o = o.parent) if (nodes.includes(o)) return true;
        return false;
      },
      out = [...nodes];
    if (nodes.length)
      model?.traverse((o) => {
        if (o.isSkinnedMesh && !held(o) && o.skeleton?.bones.length && o.skeleton.bones.every(held))
          out.push(o);
      });
    return out;
  }
  function without(who, work) {
    const list = !who
      ? []
      : who.thing
        ? partsOf(whole(who.thing))
        : [figures.get(who.actor)].filter(Boolean);
    if (who?.thing) {
      const carrier = ownerOf(nodesOf(who.thing)[0])?.root,
        proxy = window.poohMotion?.displayFor?.(carrier);
      if (proxy) list.push(proxy);
    }
    const was = list.map((o) => o.visible);
    for (const o of list) o.visible = false;
    try {
      return work();
    } finally {
      list.forEach((o, i) => (o.visible = was[i]));
    }
  }
  const seats = new Map();
  function sitPlace(a, t, yaw) {
    let i = S.segment(a.keys, t);
    const is = (x) => x && S.SEATED.has(x.act),
      k = is(a.keys[i])
        ? a.keys[i]
        : is(a.keys[i + 1])
          ? a.keys[i + 1]
          : a.keys[Math.max(0, i - 1)],
      p = k.position,
      u = units();
    const id = [a.id, ...p, yaw.toFixed(1), u, groundKey].join();
    let found = seats.get(id);
    if (!found) {
      found = ground?.count
        ? ground.seat(p[0], p[1], p[2], yaw, u)
        : { seat: p[1] + 0.45 * u, floor: p[1] };
      if (seats.size > 500) seats.clear();
      seats.set(id, found);
    }
    return found;
  }

  // ---------------------------------------------------------------- the set: floors, walls, animated people
  function findAnimated() {
    animated = [];
    if (!model) return;
    const names = new Set();
    for (const c of model.animations || [])
      for (const t of c.tracks)
        try {
          names.add(THREE.PropertyBinding.parseTrackName(t.name).nodeName);
        } catch {}
    for (const n of names) {
      const o = n && THREE.PropertyBinding.findNode(model, n);
      if (o && o !== model && !animated.includes(o)) animated.push(o);
    }
    model.traverse((o) => {
      if (o.isSkinnedMesh && !animated.includes(o)) animated.push(o);
    });
  }
  const isAnimated = (o) => {
    for (let n = o; n; n = n.parent) if (animated.includes(n)) return true;
    return false;
  };
  const isShown = (o) => {
    for (let n = o; n; n = n.parent) if (!n.visible || n.userData?.referenceHelper) return false;
    return true;
  };
  let solids = [];
  /* Whole things of the set: asset tags when the model has them, else top-level groups joined by where they are
    (asset-library.js). A click means the whole thing; clicking it again means the part. */
  let things = null;
  const thingOf = new Map();
  function buildThings() {
    thingOf.clear();
    things = [];
    if (!model) return;
    let tops = model.children;
    while (tops.length === 1 && tops[0].children.length && !tops[0].isMesh) tops = tops[0].children;
    const top = new Set(tops),
      units = new Map();
    for (const o of meshList) {
      if (!o.isMesh) continue;
      let u = window.poohMotion?.root(o) || (typeof assetRoot === 'function' ? assetRoot(o) : null);
      if (!u)
        for (let n = o; n && n !== model; n = n.parent) {
          if (n.userData.asset_label) {
            u = n;
            break;
          }
        }
      if (!u)
        for (let n = o; n && n !== model; n = n.parent) {
          u = n;
          if (top.has(n)) break;
        }
      if (!units.has(u)) units.set(u, []);
      units.get(u).push(o);
    }
    const list = [...units]
      .map(([u, meshes], i) => {
        const b = rigidBox(meshes, true);
        return {
          id: i,
          u,
          meshes,
          min: b.min.toArray(),
          max: b.max.toArray(),
          animated: meshes.some(isAnimated),
          tagged: !!u.userData?.asset_label || window.poohMotion?.person(u)
        };
      })
      .filter((n) => n.min.every(Number.isFinite));
    const loose = list.filter((n) => !n.tagged),
      clusters = [
        ...list
          .filter((n) => n.tagged)
          .map((n) => ({ main: n.id, members: [n.id], ground: false })),
        ...(window.PoohAssets && loose.length < 1500
          ? window.PoohAssets.group(loose)
          : loose.map((n) => ({ main: n.id, members: [n.id], ground: false })))
      ];
    const span_ = Math.max(
      ...[0, 2].map(
        (k) => Math.max(...list.map((n) => n.max[k])) - Math.min(...list.map((n) => n.min[k]))
      ),
      1e-6
    );
    for (const c of clusters) {
      const of = c.members.map((k) => list[k]),
        main = list[c.main],
        min = [0, 1, 2].map((k) => Math.min(...of.map((n) => n.min[k]))),
        max = [0, 1, 2].map((k) => Math.max(...of.map((n) => n.max[k]))),
        label = main.u.userData?.asset_label || main.u.userData?.display_name || main.u.name;
      const t = make(
        of.map((n) => n.u),
        label,
        min,
        max,
        c.ground ||
          (Math.max(max[0] - min[0], max[2] - min[2]) > 0.3 * span_ &&
            max[1] - min[1] < 0.06 * span_)
      );
      if (window.poohMotion?.person(main.u)) {
        t.person = poohMotion.describe(main.u);
        t.nodes = [...new Set([main.u, ...poohMotion.parts(main.u)])].map((n) => n.name);
        t.floor = false;
      }
      things.push(t);
      for (const n of of)
        for (const m of n.meshes)
          thingOf.set(
            m,
            [
              t,
              of.length > 1
                ? make([n.u], n.u.userData?.display_name || n.u.name, n.min, n.max, t.floor)
                : null,
              n.meshes.length > 1
                ? make(
                    [m],
                    m.userData.display_name || m.name,
                    ...((b) => [b.min.toArray(), b.max.toArray()])(rigidBox([m], true)),
                    t.floor
                  )
                : null
            ].filter(Boolean)
          );
    }
  }
  const make = (nodes, label, min, max, floor) => ({
    id: 'set:' + nodes[0].name.slice(0, 120) + (nodes.length > 1 ? '+' + nodes.length : ''),
    name: (window.PoohAssets ? window.PoohAssets.family(label) : String(label)).slice(0, 60),
    nodes: nodes
      .map((n) => n.name)
      .filter(Boolean)
      .slice(0, 600),
    min,
    max,
    floor: !!floor
  });
  const thing = (id) => (things || []).find((t) => t.id === id) || null;
  /* Show the set as the play has it while something is drawn or measured, then put the model back exactly. */
  function transformRoots(entry) {
    const nodes = new Set(nodesOf(entry));
    return [...nodes].filter((o) => {
      for (let parent = o.parent; parent; parent = parent.parent)
        if (nodes.has(parent)) return false;
      return true;
    });
  }
  let inSet = 0;
  function withSet(work) {
    if (!doc.set.length || !model || inSet) return work();
    inSet++;
    const saved = [];
    try {
      for (const e of doc.set) {
        const turn = new THREE.Matrix4()
          .makeTranslation(...e.pivot.map((v, i) => v + e.move[i]))
          .multiply(new THREE.Matrix4().makeRotationY((e.yaw * Math.PI) / 180))
          .multiply(new THREE.Matrix4().makeTranslation(...e.pivot.map((v) => -v)));
        for (const o of transformRoots(e)) {
          saved.push([o, o.matrix.clone(), o.matrixAutoUpdate, o.visible]);
          if (e.hidden) {
            o.visible = false;
            continue;
          }
          o.updateWorldMatrix(true, false);
          const world = turn.clone().multiply(o.matrixWorld);
          o.matrixAutoUpdate = false;
          o.matrix.copy(o.parent.matrixWorld.clone().invert().multiply(world));
          o.updateMatrixWorld(true);
        }
      }
      return work();
    } finally {
      for (const [o, m, auto, v] of saved.reverse()) {
        o.matrix.copy(m);
        o.matrixAutoUpdate = auto;
        o.visible = v;
        o.updateMatrixWorld(true);
      }
      inSet--;
    }
  }
  const setHits = (r) => withSet(() => r.intersectObjects(solids, false));
  let setKey = '';
  const setOf = () => JSON.stringify([doc.set, doc.surfaces]);
  function buildSet() {
    things = null;
    setKey = setOf();
    withSet(readSet);
  }
  function readSet() {
    findAnimated();
    model?.updateMatrixWorld(true);
    solids = meshList.filter(
      (o) => o.isMesh && !isAnimated(o) && !modelBodies().owner.has(o) && isShown(o)
    );
    let count = 0;
    for (const o of solids) {
      const g = o.geometry;
      count += (g.index ? g.index.count : g.attributes.position.count) / 3;
    }
    groundKey = (model?.uuid || '') + ':' + count + ':' + setKey.length + ':' + setKey.slice(-120);
    seats.clear();
    if (!count || count > 4e6) {
      ground = null;
      return;
    } // beyond this the index costs too much memory; feet then keep key heights
    const tri = new Float32Array(Math.floor(count) * 9),
      kinds = new Uint8Array(Math.floor(count)),
      p = V();
    let at = 0;
    surfaceKinds.clear();
    for (const o of solids) {
      const pos = o.geometry.attributes.position,
        index = o.geometry.index,
        n = index ? index.count : pos.count,
        of = surfacesOf(o);
      for (let i = 0; i < n - (n % 3); i++) {
        p.fromBufferAttribute(pos, index ? index.getX(i) : i).applyMatrix4(o.matrixWorld);
        if (i % 3 === 0) kinds[at / 9] = S.KIND[of(i)];
        tri[at++] = p.x;
        tri[at++] = p.y;
        tri[at++] = p.z;
      }
    }
    ground = new S.Ground(tri, kinds);
    showSurfaces();
  }
  /* What each floor is made of: set by hand in the play (doc.surfaces, by node name, for the node and what is under it),
    else read from the names of its material and object (previs-stage-core.js surfaceOf). One mesh may have several
    materials (geometry groups); of(i) gives the surface of the i-th index. */
  const surfaceKinds = new Map(); // mesh → its main surface, for the overlay and the panel
  function surfacesOf(o) {
    const set = new Map(doc.surfaces.map((e) => [e.node, e.kind])),
      names = [];
    let hand = null;
    for (let n = o; n && n !== model; n = n.parent) {
      if (hand === null && set.has(n.name)) hand = set.get(n.name);
      names.push(n.userData?.display_name, n.userData?.asset_label, n.name);
    }
    const mats = Array.isArray(o.material) ? o.material : [o.material],
      kindOf = (m) => hand || S.surfaceOf(m?.name, names),
      list = mats.map(kindOf);
    const main = list.find((k) => k !== 'hard') || 'hard';
    if (main !== 'hard') surfaceKinds.set(o, main);
    if (!Array.isArray(o.material) || !o.geometry.groups.length) return () => list[0];
    const groups = o.geometry.groups;
    return (i) => {
      for (const g of groups)
        if (i >= g.start && i < g.start + g.count) return list[g.materialIndex] || 'hard';
      return 'hard';
    };
  }
  // Show ground material tints the recognized floors in the editor view only.
  const SURF_COLOR = { water: 0x3aa0ff, sand: 0xe0b050, ice: 0xb8f0ff },
    surfView = new THREE.Group();
  surfView.visible = false;
  marks.add(surfView);
  let surfOn = false;
  function showSurfaces() {
    for (const m of [...surfView.children]) {
      surfView.remove(m);
      m.material.dispose();
    }
    if (!surfOn) return;
    for (const [o, kind] of surfaceKinds) {
      const m = new THREE.Mesh(
        o.geometry,
        new THREE.MeshBasicMaterial({
          color: SURF_COLOR[kind],
          transparent: true,
          opacity: 0.5,
          depthWrite: false,
          polygonOffset: true,
          polygonOffsetFactor: -2,
          polygonOffsetUnits: -2,
          side: THREE.DoubleSide,
          toneMapped: false
        })
      );
      m.matrixAutoUpdate = false;
      o.updateWorldMatrix(true, false);
      m.matrix.copy(o.matrixWorld);
      m.renderOrder = 3;
      surfView.add(m);
    }
    surfView.visible = surfOn;
    redraw();
  }
  /* Top view uses an orthographic camera and clips above head height to reveal the floor. Dragging works as
    in the scene. Draw path turns a drawn line into walking points. */
  const planCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.01, 100),
    planMarks = new THREE.Group(),
    planMaterial = new THREE.MeshDepthMaterial({ side: THREE.DoubleSide });
  planMarks.visible = false;
  marks.add(planMarks);
  function enterPlan() {
    const box = new THREE.Box3();
    for (const a of doc.actors) for (const k of a.keys) box.expandByPoint(V(...k.position));
    for (const c of doc.crowds) box.expandByPoint(V(...c.position));
    for (const w of doc.props) for (const k of w.keys) box.expandByPoint(V(...k.position));
    const c = box.isEmpty() ? target.clone() : box.getCenter(V()),
      y = box.isEmpty() ? shot.groundY() : box.min.y,
      size = box.isEmpty() ? 0 : Math.max(box.max.x - box.min.x, box.max.z - box.min.z);
    plan = {
      x: c.x,
      z: c.z,
      y,
      half: Math.max(4 * units(), size * 0.8),
      cut: 2.1 * units() + Math.max(0, box.isEmpty() ? 0 : box.max.y - box.min.y)
    };
    const a = shot.freeArea(),
      per = (plan.half * 2) / Math.max(1, viewport.clientHeight);
    plan.x -= ((a.left + a.right) / 2 - viewport.clientWidth / 2) * per;
    plan.z -= ((a.top + a.bottom) / 2 - viewport.clientHeight / 2) * per;
    shot.leaveLook();
    say('俯视图：滚轮缩放，按住右键或空白处拖动平移');
    render();
    redraw();
  }
  function leavePlan() {
    if (!plan) return;
    endLine(false);
    plan = null;
    render();
    redraw();
  }
  function aimPlan() {
    const w = viewport.clientWidth,
      h = Math.max(1, viewport.clientHeight),
      a = w / h;
    Object.assign(planCam, {
      left: -plan.half * a,
      right: plan.half * a,
      top: plan.half,
      bottom: -plan.half,
      near: 0,
      far: plan.cut + 1e3 * units()
    });
    planCam.position.set(plan.x, plan.y + plan.cut, plan.z);
    planCam.up.set(0, 0, -1);
    planCam.lookAt(plan.x, plan.y, plan.z);
    planCam.updateProjectionMatrix();
    planCam.updateMatrixWorld(true);
  }
  function drawPlan() {
    if (!plan) return false;
    aimPlan();
    for (const o of [...planMarks.children]) {
      planMarks.remove(o);
      o.geometry.dispose();
      o.material.dispose();
    }
    planMarks.visible = true;
    for (const c of shot.planCameras()) {
      const s = plan.half * 0.05,
        g = new THREE.BufferGeometry().setFromPoints([
          V(0, 0, 0),
          V(-0.6 * s, 0, -1.3 * s),
          V(0.6 * s, 0, -1.3 * s)
        ]),
        m = new THREE.Mesh(
          g,
          new THREE.MeshBasicMaterial({
            color: c.color,
            side: THREE.DoubleSide,
            depthTest: false,
            transparent: true,
            opacity: 0.9,
            toneMapped: false
          })
        );
      m.position.set(c.position[0], plan.y + plan.cut * 0.98, c.position[2]);
      m.rotation.y = Math.atan2(c.target[0] - c.position[0], c.target[2] - c.position[2]) + Math.PI;
      m.renderOrder = 12;
      planMarks.add(m);
    }
    const back = scene.getObjectByName('Pooh backdrop'),
      shown = back?.visible;
    if (back) back.visible = false;
    const others = scene.children.map((o) => [o, o.visible]),
      auto = renderer.autoClear,
      over = scene.overrideMaterial;
    renderer.setScissorTest(false);
    renderer.setViewport(0, 0, viewport.clientWidth, viewport.clientHeight);
    const col = renderer.getClearColor(new THREE.Color()),
      al = renderer.getClearAlpha();
    renderer.setClearColor(0x15151a, 1);
    renderer.clear();
    try {
      // The set by height, floor dark and tops light, so white furniture stands out; then people and marks in colour.
      planCam.far = plan.cut * 1.3;
      planCam.updateProjectionMatrix();
      for (const [o] of others) if (o !== model && o.name !== 'Pooh blockout') o.visible = false;
      scene.overrideMaterial = planMaterial;
      renderer.render(scene, planCam);
      scene.overrideMaterial = over;
      renderer.autoClear = false;
      for (const [o, v] of others)
        o.visible = v && o !== model && o.name !== 'Pooh blockout' && o !== back;
      planCam.far = plan.cut + 1e3 * units();
      planCam.updateProjectionMatrix();
      renderer.clearDepth();
      renderer.render(scene, planCam);
    } finally {
      scene.overrideMaterial = over;
      renderer.autoClear = auto;
      for (const [o, v] of others) o.visible = v;
      renderer.setClearColor(col, al);
      if (back) back.visible = shown;
      planMarks.visible = false;
    }
    return true;
  }
  // Draw a walk path by dragging or clicking points. Done or Enter finishes the path.
  const lineMesh = new THREE.Line(
    new THREE.BufferGeometry(),
    new THREE.LineBasicMaterial({ color: 0xffffff, depthTest: false })
  );
  lineMesh.renderOrder = 13;
  lineMesh.visible = false;
  lineMesh.frustumCulled = false;
  marks.add(lineMesh);
  function showLine() {
    const pts = (line?.points || []).map((q) => V(q[0], q[1] + 0.06 * units(), q[2]));
    lineMesh.visible = pts.length > 1;
    if (pts.length > 1) {
      lineMesh.geometry.dispose();
      lineMesh.geometry = new THREE.BufferGeometry().setFromPoints(pts);
    }
    redraw();
  }
  function startLine() {
    const a = actor();
    if (!a) return;
    if (!plan) enterPlan();
    const p = S.track(a.keys, now(), units()).position;
    line = { actor: a.id, t: now(), points: [p] };
    say('从演员脚下开始画：拖出一条线，或一个点一个点地点，最后点「完成」');
    render();
  }
  function endLine(keep) {
    const l = line;
    line = null;
    lineMesh.visible = false;
    if (!l) {
      return;
    }
    const a = doc.actors.find((x) => x.id === l.actor);
    let cut = false;
    if (keep && a && l.points.length > 1)
      edit(() => {
        const t0 = Math.round(l.t * 100) / 100,
          ks = S.walkKeys(l.points, t0, units()),
          here = a.keys[S.segment(a.keys, t0)],
          first = S.pointAt(a, t0);
        cut = ks[ks.length - 1].position.some(
          (v, i) => i !== 1 && Math.abs(v - l.points[l.points.length - 1][i]) > 0.01
        );
        const look = here.look,
          act = first ? first.act : S.CARRY.has(here.act) ? here.act : 'stand',
          old = a.keys.filter((k) => k.t < t0 - 0.051);
        a.keys = [
          ...old,
          ...ks.map((k, i) => ({
            ...k,
            act: i === 0 || S.CARRY.has(act) ? act : 'stand',
            hands: here.hands || null,
            look,
            yaw: i === 0 && first ? first.yaw : null
          }))
        ];
        if (a.keys.length > 200) throw Error('走位点过多');
      });
    if (a) {
      const wall = checkWalls(a);
      drawPaths();
      if (keep && l.points.length > 1)
        say(
          cut
            ? '超过 60 秒的部分没有放进去'
            : wall
              ? '走位会穿过墙或物体（红线），可以再加一个走位点绕开'
              : '走位画好了，按走路速度排好了时间',
          undoEdit
        );
    }
    render();
    redraw();
  }
  const ray = new THREE.Raycaster(),
    ndc = new THREE.Vector2();
  function aim(e) {
    const r = canvas.getBoundingClientRect();
    ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    if (plan) {
      aimPlan();
      ray.setFromCamera(ndc, planCam);
    } else {
      camera.updateMatrixWorld(true);
      ray.setFromCamera(ndc, camera);
    }
    ray.near = 0;
    ray.far = Infinity;
  }
  const normalY = (h) =>
    h.face ? Math.abs(h.face.normal.clone().transformDirection(h.object.matrixWorld).y) : 0;
  /* The floor under the pointer. While dragging (y known) floors a storey away, such as a roof in front, are passed over.
    A wall gives the floor below it; no floor at all keeps the height and says so. */
  function pointOnSet(y = null) {
    const u = units(),
      hits = setHits(ray),
      floors = hits.filter((h) => normalY(h) > 0.5);
    if (y !== null && plan) {
      const near = floors
        .filter((h) => Math.abs(h.point.y - y) < 0.6 * u)
        .sort((a, b) => Math.abs(a.point.y - y) - Math.abs(b.point.y - y))[0];
      if (near) return { p: near.point.toArray(), floor: true };
    } else if (y !== null) {
      const near = floors.find((h) => Math.abs(h.point.y - y) < 2.2 * u);
      if (near) return { p: near.point.toArray(), floor: true };
    } else if (hits[0]) {
      const h = hits[0];
      if (normalY(h) > 0.5) return { p: h.point.toArray(), floor: true };
      const below = (ground?.heights(h.point.x, h.point.z) || []).filter(
        (v) => v <= h.point.y + 0.05 * u
      );
      if (below.length) return { p: [h.point.x, Math.max(...below), h.point.z], floor: true };
    }
    const at = V(),
      plane = new THREE.Plane(V(0, 1, 0), -(y ?? shot.groundY()));
    return ray.ray.intersectPlane(plane, at) ? { p: at.toArray(), floor: false } : null;
  }
  // ---- for the director agent (previs-director.js)
  /* What is under the pointer: an actor, crowd or camera near it, else the set. stand is where a person would stand there. */
  function pointAt(e, { surface = false, y = null, through = null } = {}) {
    if (through) {
      ray.setFromCamera(new THREE.Vector2(through.x * 2 - 1, 1 - through.y * 2), through.camera);
      ray.near = 0;
      ray.far = Infinity;
    } else aim(e);
    const u = units();
    if (!surface) {
      // The visible body first: the pick cylinder is wide, so a near shoulder would hide the face beside it.
      const owner = (o) => {
          for (let n = o; n; n = n.parent) for (const [id, g] of figures) if (g === n) return id;
          return null;
        },
        body = ray
          .intersectObjects([...figures.values()], true)
          .find((h) => !h.object.userData.actor);
      if (body) body.object = { userData: { actor: owner(body.object) } };
      const pr = propHit(),
        near = body && (!pr || body.distance < pr.distance) ? body : null;
      if (pr && !near) {
        const first = setHits(ray)[0];
        if (!first || first.distance > pr.distance - 0.3 * u) {
          const p = S.propAt(
            doc.props.find((x) => x.id === pr.object.userData.prop),
            now(),
            u
          ).position;
          return { p, stand: p.slice(), hit: true, prop: pr.object.userData.prop };
        }
      }
      const who =
          body ||
          crowdHit() ||
          ray.intersectObjects(
            [
              ...dots.filter((d) => d.userData.crowd),
              ...(through ? [] : [...figures.values()].map((g) => g.userData.pick))
            ],
            false
          )[0],
        r = canvas.getBoundingClientRect(),
        eye = plan ? planCam : camera;
      if (who) {
        const a = doc.actors.find((x) => x.id === who.object.userData.actor),
          c = doc.crowds.find((x) => x.id === who.object.userData.crowd),
          first = setHits(ray)[0];
        if ((a || c) && ((plan && !through) || !first || first.distance > who.distance - 0.4 * u)) {
          const p = a ? S.track(a.keys, now(), u).position : c.position.slice();
          return { p, stand: p.slice(), hit: true, actor: a?.id || null, crowd: c?.id || null };
        }
      }
      if (!through)
        for (const c of shot.cameraList()) {
          const v = V(...c.position).project(eye);
          if (
            v.z < 1 &&
            Math.hypot(
              r.x + ((v.x + 1) / 2) * r.width - e.clientX,
              r.y + ((1 - v.y) / 2) * r.height - e.clientY
            ) < 16
          )
            return { p: c.position.slice(), stand: c.position.slice(), hit: true, camera: c.id };
        }
    }
    const h = withSet(
      () =>
        ray.intersectObjects(
          meshList.filter((o) => o.isMesh && isShown(o) && !(doc.hide_animated && isAnimated(o))),
          false
        )[0]
    );
    if (!h) {
      if (y === null) return null;
      const at = V();
      return ray.ray.intersectPlane(new THREE.Plane(V(0, 1, 0), -y), at)
        ? { p: at.toArray(), stand: at.toArray(), hit: false }
        : null;
    }
    const p = h.point.toArray(),
      list = (ground?.heights(p[0], p[2]) || []).filter((v) => v <= p[1] + 0.05 * u),
      low = list.length
        ? Math.min(...list.filter((v) => p[1] - v < 2.6 * u).concat(Math.max(...list)))
        : p[1];
    // A top face is stood on when it is low (a step, a low table), or when the floor below is no place to stand: a slab modelled
    // inside a roof has no head room, there or a little to the side, while the floor beside a counter has.
    const room = (x, z) => {
        const hs = ground?.heights(x, z) || [];
        return (
          hs.some((w) => Math.abs(w - low) < 0.1 * u) &&
          !hs.some((w) => w > low + 0.3 * u && w <= low + 1.6 * u)
        );
      },
      r = 0.6 * u;
    const standable = [
      [0, 0],
      [r, 0],
      [-r, 0],
      [0, r],
      [0, -r]
    ].some(([dx, dz]) => room(p[0] + dx, p[2] + dz));
    if (!things) buildThings();
    const levels = thingOf.get(h.object) || [],
      top = normalY(h) > 0.5,
      stand = [p[0], top && (p[1] - low <= 0.75 * u || !standable) ? p[1] : low, p[2]];
    return {
      p,
      stand,
      hit: true,
      levels,
      group: levels[0] || null,
      floor: !!levels[0]?.floor || (top && !levels.length),
      object: {
        id: h.object.userData.spatial_id || null,
        name: String(h.object.userData.display_name || h.object.name || '').slice(0, 80)
      }
    };
  }
  /* The named things a director may mean: those near what is being talked about first, then the largest. */
  function objects() {
    if (!things) buildThings();
    const u = units(),
      near = [target.clone()];
    for (const x of window.poohSelect?.list() || []) if (x.p) near.push(V(...x.p));
    for (const a of doc.actors) for (const k of a.keys.slice(-3)) near.push(V(...k.position));
    for (const m of window.poohMarks?.list() || [])
      if (m.points.length)
        for (const p of [m.points[0], m.points[m.points.length - 1]]) near.push(V(...p));
    const moved_ = new Map(doc.set.map((e) => [e.id, e])),
      all = things
        .filter((t) => !moved_.get(t.id)?.hidden)
        .map((t) => {
          const e = moved_.get(t.id),
            add = e ? e.move : [0, 0, 0],
            b = new THREE.Box3(
              V(...t.min.map((v, i) => v + add[i])),
              V(...t.max.map((v, i) => v + add[i]))
            ),
            s = b.getSize(V());
          return {
            t,
            b,
            s,
            size: s.length(),
            d: Math.min(...near.map((p) => b.distanceToPoint(p)))
          };
        })
        .filter(
          (x) =>
            x.size > 0.25 * u ||
            x.t.person ||
            x.t.nodes.some((name) => model.getObjectByName(name)?.userData?.asset_label)
        );
    const pick = new Set(
      all
        .slice()
        .sort((a, b) => a.d - b.d)
        .slice(0, 70)
    );
    for (const x of all
      .slice()
      .sort((a, b) => b.size - a.size)
      .slice(0, 20))
      pick.add(x);
    return [...pick].map((x) => ({
      id: x.t.id,
      name: x.t.name,
      ...(x.t.person
        ? { person: x.t.person.node, representation: moved_.get(x.t.id)?.representation || 'auto' }
        : {}),
      ...(x.t.floor ? { floor: true } : {}),
      min: x.b.min.toArray(),
      max: x.b.max.toArray()
    }));
  }
  const floorNear = (x, z, y, reach) => (ground?.count ? ground.nearest(x, z, y, reach) : y);
  const wallTest = new THREE.Raycaster();
  function wallBetween(p, q) {
    const u = units(),
      from = V(...p),
      to = V(...q);
    from.y += 1.1 * u;
    to.y += 1.1 * u;
    const d = to.clone().sub(from);
    wallTest.far = d.length();
    if (wallTest.far < 0.05 * u) return false;
    wallTest.set(from, d.normalize());
    return setHits(wallTest).length > 0;
  }
  /* The thing in the way between two points, or null. Objects that contain either point's last bit (the seat under a person) do not count. */
  function between(p, q) {
    const from = V(...p),
      d = V(...q).sub(from),
      len = d.length();
    if (len < 0.1 * units()) return null;
    wallTest.far = len * 0.92;
    wallTest.set(from, d.normalize());
    const h = setHits(wallTest)[0];
    return h
      ? String(h.object.userData.display_name || h.object.name || 'object').slice(0, 60)
      : null;
  }
  // Under every floor here: there is something above and nothing below.
  const underground = (p) => {
    const h = ground?.count ? ground.heights(p[0], p[2]) : [];
    return h.length > 0 && h.every((v) => v > p[1] + 0.02 * units());
  };
  // Whether any head is inside a camera's picture at a time.
  function inFrame(p, t, aspect) {
    const c = new THREE.PerspectiveCamera(p.fov, aspect, 0.01, 1e5);
    c.position.fromArray(p.position);
    c.quaternion.fromArray(p.quaternion);
    c.updateMatrixWorld(true);
    c.updateProjectionMatrix();
    const sees = (q) => {
      const v = V(...q).project(c);
      return v.z < 1 && Math.abs(v.x) < 0.98 && Math.abs(v.y) < 0.98;
    };
    return (
      doc.actors.some((a) => {
        const s = subject(a.id, t);
        return sees([s.position[0], s.position[1] + s.height * 0.9, s.position[2]]);
      }) ||
      doc.props.some((w) => {
        const q = S.propAt(w, t, units()).position;
        return sees([q[0], q[1] + 0.2 * units(), q[2]]);
      }) ||
      doc.crowds.some((g) => sees([g.position[0], g.position[1] + 1.5 * units(), g.position[2]]))
    );
  }
  // Ask a question about another version of the play without showing it.
  function withDoc(other, work) {
    const real = doc;
    doc = other;
    try {
      return work();
    } finally {
      doc = real;
    }
  }
  /* A draft replaces the play on screen until it is accepted or discarded; hand edits made meanwhile go into it. */
  function refreshTake() {
    if (shot.active() && pid === state.project?.id)
      window.poohMotion?.sync(doc.motion_take).catch((e) => say(e.message));
  }
  function swap() {
    refreshTake();
    if (!propNow()) propId = null;
    if (!actor()) selected = null;
    if (!crowdNow()) crowdId = null;
    setChanged();
    blocked.clear();
    doc.actors.forEach(checkWalls);
    syncFigures();
    shot.stageChanged();
    render();
    redraw();
  }
  function beginDraft(next) {
    S.validate(next);
    if (line) endLine(false);
    if (!draft) draft = { doc, undo: undo.slice(), dirty };
    doc = next;
    undo = [];
    swap();
  }
  function acceptDraft() {
    if (!draft) return;
    undo = [...draft.undo, JSON.stringify(draft.doc)];
    draft = null;
    dirty = true;
    swap();
  }
  function discardDraft() {
    if (!draft) return;
    ({ doc, undo, dirty } = draft);
    draft = null;
    swap();
  }
  function checkWalls(a) {
    const u = units(),
      test = new THREE.Raycaster();
    let hit = false;
    for (let i = 1; i < a.keys.length; i++) {
      const k = a.keys[i],
        from = V(...a.keys[i - 1].position),
        to = V(...k.position);
      blocked.delete(k);
      if (from.distanceTo(to) < 0.2 * u) continue;
      from.y += 1.1 * u;
      to.y += 1.1 * u;
      const dir = to.clone().sub(from);
      test.far = dir.length();
      test.set(from, dir.normalize());
      if (setHits(test).length) {
        blocked.add(k);
        hit = true;
      }
    }
    return hit;
  }

  // ---------------------------------------------------------------- paths and marks on the floor
  const ring = new THREE.Mesh(
    new THREE.RingGeometry(0.36, 0.42, 40),
    new THREE.MeshBasicMaterial({
      color: 0xffffff,
      transparent: true,
      opacity: 0.85,
      depthWrite: false,
      side: THREE.DoubleSide
    })
  );
  ring.rotation.x = -Math.PI / 2;
  marks.add(ring);
  const paths = new THREE.Group();
  marks.add(paths);
  const dots = [];
  const rule = new THREE.Line(
    new THREE.BufferGeometry(),
    new THREE.LineBasicMaterial({ color: 0xffe0a6, depthTest: false })
  );
  rule.visible = false;
  rule.renderOrder = 9;
  marks.add(rule);
  function drawPaths() {
    for (const o of [...paths.children]) {
      paths.remove(o);
      o.geometry.dispose();
      o.material.dispose();
    }
    dots.length = 0;
    for (const a of doc.actors) {
      const u = units(),
        lift = 0.03 * u;
      a.keys.forEach((k, i) => {
        if (i && S.dist(a.keys[i - 1].position, k.position) > 1e-6) {
          const p = a.keys[i - 1].position,
            q = k.position,
            n = Math.min(40, Math.max(2, Math.ceil(S.dist(p, q) / (0.4 * u)))),
            pts = [];
          for (let m = 0; m <= n; m++) {
            const f = m / n,
              x = p[0] + (q[0] - p[0]) * f,
              z = p[2] + (q[2] - p[2]) * f,
              y = p[1] + (q[1] - p[1]) * f;
            pts.push(V(x, (floorAt(x, z, y) ?? y) + lift, z));
          }
          paths.add(
            new THREE.Line(
              new THREE.BufferGeometry().setFromPoints(pts),
              new THREE.LineBasicMaterial({
                color: blocked.has(k) ? 0xff6b5e : a.color,
                transparent: true,
                opacity: a.id === selected ? 1 : 0.5
              })
            )
          );
        }
        const d = new THREE.Mesh(
          new THREE.CircleGeometry(1, 24),
          new THREE.MeshBasicMaterial({
            color: moved.some((m) => m.key === k) ? 0xff6b5e : a.color,
            transparent: true,
            opacity: a.id === selected ? 1 : 0.6,
            side: THREE.DoubleSide,
            depthWrite: false
          })
        );
        d.rotation.x = -Math.PI / 2;
        d.position.set(k.position[0], k.position[1] + lift, k.position[2]);
        d.userData = { actor: a.id, key: k };
        paths.add(d);
        dots.push(d);
      });
    }
    for (const c of doc.crowds) {
      const d = new THREE.Mesh(
        new THREE.CircleGeometry(1, 28),
        new THREE.MeshBasicMaterial({
          color: c.id === crowdId ? 0xffffff : 0xb8bfca,
          transparent: true,
          opacity: c.id === crowdId ? 1 : 0.7,
          side: THREE.DoubleSide,
          depthWrite: false
        })
      );
      d.rotation.x = -Math.PI / 2;
      d.position.set(c.position[0], c.position[1] + 0.04 * units(), c.position[2]);
      d.userData = { crowd: c.id };
      paths.add(d);
      dots.push(d);
    }
  }

  // ---------------------------------------------------------------- panel and timeline lanes
  const section = document.createElement('section');
  section.id = 'stage-actors';
  section.innerHTML = `<h3>演员</h3><p class="shot-empty" id="stage-load-error" hidden></p><div id="stage-list" role="listbox" aria-label="演员"></div>
  <div class="shot-row stage-tools"><button type="button" class="shot-btn shot-primary" id="stage-add">放一个演员</button><span class="shot-row"><button type="button" class="shot-btn" id="crowd-add">放一群人</button><button type="button" class="shot-btn" id="stage-undo" disabled>撤销</button></span></div>
  <div class="shot-row stage-tools"><button type="button" class="shot-btn" id="stage-plan" aria-pressed="false">俯视图</button><button type="button" class="shot-btn" id="stage-draw" disabled>画走位</button></div>
  <div id="stage-crowds" role="listbox" aria-label="群众"></div>
  <div class="shot-props" id="crowd-props" hidden>
   <label for="crowd-name">名字</label><input type="text" id="crowd-name" maxlength="40">
   <label for="crowd-rows">排</label><div class="shot-row"><input type="range" id="crowd-rows" min="1" max="20" step="1"><span id="crowd-rows-v"></span></div>
   <label for="crowd-cols">列</label><div class="shot-row"><input type="range" id="crowd-cols" min="1" max="20" step="1"><span id="crowd-cols-v"></span></div>
   <label for="crowd-spacing">间距</label><div class="shot-row"><input type="range" id="crowd-spacing" min="0.5" max="4" step="0.1"><span id="crowd-spacing-v"></span></div>
   <label for="crowd-jitter">随意</label><div class="shot-row"><input type="range" id="crowd-jitter" min="0" max="1" step="0.05"><span id="crowd-jitter-v"></span></div>
   <label for="crowd-yaw">朝向</label><div class="shot-row"><input type="range" id="crowd-yaw" min="-180" max="180" step="5"><span id="crowd-yaw-v"></span></div>
   <label for="crowd-act">动作</label><select id="crowd-act"></select><label for="crowd-body">体型</label><select id="crowd-body"></select>
   <div class="shot-actions"><button type="button" class="shot-btn" id="crowd-shuffle">换一批人</button><button type="button" class="shot-btn" id="crowd-delete">删除群众</button></div>
  </div>
  <div class="shot-props" id="stage-props" hidden>
   <label for="stage-name">名字</label><input type="text" id="stage-name" maxlength="40">
   <label for="stage-body">体型</label><select id="stage-body"></select>
   <label for="stage-height">身高</label><div class="shot-row"><input type="range" id="stage-height" min="0.8" max="2.2" step="0.01"><span id="stage-height-v"></span></div>
   <label>走位点</label><span id="stage-key"></span>
   <label>动作</label><div class="shot-chips" role="group" aria-label="动作" id="stage-acts"></div>
   <label>手上</label><div class="shot-chips" role="group" aria-label="手上" id="stage-hands"></div>
   <label for="stage-look">看向</label><select id="stage-look"></select>
   <label for="stage-yaw">朝向</label><div class="shot-row"><input type="range" id="stage-yaw" min="-180" max="180" step="5"><span id="stage-yaw-v"></span></div>
   <div class="shot-actions"><button type="button" class="shot-btn" id="stage-pace" title="按正常走路速度重新安排到达时间">按走路速度</button><button type="button" class="shot-btn" id="stage-key-delete">删除走位点</button><button type="button" class="shot-btn" id="stage-actor-delete">删除演员</button></div>
  </div>
  <div class="shot-toggle"><span>一人高<small id="stage-scale-note"></small></span><button type="button" class="shot-btn" id="stage-scale">标定</button></div>
  <div class="shot-toggle" id="stage-hide-row" hidden><span>隐藏原有动画<small>只在镜头模式里隐藏，不改模型</small></span><button type="button" class="shot-switch" id="stage-hide" role="switch" aria-checked="false" aria-label="隐藏原有动画"></button></div>
  <div class="shot-toggle" id="stage-moved" hidden><span>模型换了新版本<small id="stage-moved-note"></small></span><button type="button" class="shot-btn" id="stage-snap">重新贴地</button></div>`;
  const BODY_NAMES = {
      man: '男',
      woman: '女',
      child: '小孩',
      elder: '老人',
      heavy: '胖',
      slim: '瘦'
    },
    actButtons = () =>
      S.ACTS.filter((x) => !S.HANDS.includes(x)).map((x) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.dataset.act = x;
        b.textContent = S.ACT_NAMES.zh[x];
        return b;
      });
  section.querySelector('#stage-hands').append(
    ...S.HANDS.map((x) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.dataset.hands = x;
      b.textContent = S.ACT_NAMES.zh[x];
      return b;
    })
  );
  section
    .querySelector('#crowd-act')
    .append(new Option('各做各的', 'mix'), ...S.ACTS.map((x) => new Option(S.ACT_NAMES.zh[x], x)));
  section
    .querySelector('#crowd-body')
    .append(new Option('男女老少', 'mix'), ...S.BODIES.map((x) => new Option(BODY_NAMES[x], x)));
  section.querySelector('#stage-acts').append(...actButtons());
  section.querySelector('#stage-body').append(...S.BODIES.map((x) => new Option(BODY_NAMES[x], x)));
  document.querySelector('#shot-panel .shot-scroll').prepend(section);
  const lanes = document.createElement('div');
  lanes.id = 'stage-lanes';
  lanes.hidden = true;
  $('shot-timeline').parentNode.append(lanes);
  const track = document.querySelector('#shot-timeline .shot-track');
  // The key the panel edits: the one at the playhead, else the one that still holds.
  function current() {
    const a = actor();
    return a ? S.pointAt(a, now()) || a.keys[S.segment(a.keys, now())] : null;
  }
  function render() {
    const list = $('stage-list'),
      a = actor(),
      k = current();
    list.replaceChildren();
    $('stage-load-error').hidden = !loadError;
    $('stage-load-error').textContent = loadError;
    for (const x of doc.actors) {
      const row = document.createElement('button');
      row.type = 'button';
      row.className = 'shot-key stage-row';
      row.setAttribute('role', 'option');
      row.setAttribute('aria-selected', String(x.id === selected));
      row.innerHTML = '<b></b><span data-no-i18n></span><small></small><small></small>';
      row.children[0].style.background = x.color;
      row.children[1].textContent = x.name;
      row.children[2].textContent = x.height.toFixed(2) + ' m';
      row.children[3].textContent = x.keys[x.keys.length - 1].t.toFixed(1) + ' s';
      row.onclick = () => select(x.id);
      list.append(row);
    }
    if (!doc.actors.length && !loadError) {
      const e = document.createElement('p');
      e.className = 'shot-empty';
      e.textContent = '还没有演员。放一个，再把时间拖到后面、把人拖到新位置，他就会走过去。';
      list.append(e);
    }
    $('stage-add').classList.toggle('active', mode?.place === true);
    $('stage-add').textContent = mode?.place ? '在模型上点一下…' : '放一个演员';
    $('stage-add').disabled = !!loadError || doc.actors.length >= S.MAX_ACTORS;
    $('stage-undo').disabled = !undo.length;
    $('stage-props').hidden = !a;
    $('stage-scale').textContent = mode?.scale
      ? '从脚底往上拖…'
      : doc.scale.calibrated
        ? '重新标定'
        : '标定';
    $('stage-scale').classList.toggle('shot-primary', !doc.scale.calibrated);
    $('stage-scale').disabled = !!loadError;
    $('stage-scale-note').textContent = doc.scale.calibrated
      ? '已标定'
      : '还没标定，人的大小是估计的';
    $('stage-hide-row').hidden = !animated.length;
    $('stage-hide').setAttribute('aria-checked', String(doc.hide_animated));
    $('stage-moved').hidden = !moved.length;
    $('stage-moved-note').textContent = moved.length + ' 个走位点的地面变了';
    if (a) {
      if (document.activeElement !== $('stage-name')) $('stage-name').value = a.name;
      $('stage-body').value = a.body;
      $('stage-height').value = a.height;
      $('stage-height-v').textContent = a.height.toFixed(2) + ' m';
      const i = a.keys.indexOf(k),
        v = S.legSpeed(a, i, units()),
        walked = i > 0 && S.dist(a.keys[i - 1].position, k.position) > 0.08 * units();
      $('stage-key').textContent =
        k.t.toFixed(1) + ' s' + (walked ? ' · ' + v.toFixed(1) + ' m/s' : '');
      $('stage-key').classList.toggle('stage-fast', walked && v > S.RUN);
      for (const b of section.querySelectorAll('[data-act]'))
        b.setAttribute(
          'aria-pressed',
          String(b.dataset.act === (S.HANDS.includes(k.act) ? 'stand' : k.act))
        );
      for (const b of section.querySelectorAll('[data-hands]'))
        b.setAttribute(
          'aria-pressed',
          String(b.dataset.hands === (k.hands || (S.HANDS.includes(k.act) ? k.act : null)))
        );
      const look = $('stage-look');
      look.replaceChildren(
        new Option('跟着走向', ''),
        new Option('看镜头', 'camera'),
        ...doc.actors
          .filter((x) => x !== a)
          .map((x) => {
            const o = new Option(x.name, x.id);
            o.dataset.noI18n = '';
            return o;
          })
      );
      look.value = k.look || '';
      const yaw =
        k.yaw ?? Math.round((S.heading(a, k.t, resolve, units()) * 180) / Math.PI / 5) * 5;
      $('stage-yaw').value = ((((yaw + 180) % 360) + 360) % 360) - 180;
      $('stage-yaw-v').textContent = $('stage-yaw').value + '°';
      $('stage-yaw').disabled = !!k.look;
      $('stage-pace').disabled = !walked;
      $('stage-key-delete').disabled = a.keys.length < 2;
    }
    const cl = $('stage-crowds'),
      c = crowdNow();
    cl.replaceChildren();
    for (const x of doc.crowds) {
      const row = document.createElement('button');
      row.type = 'button';
      row.className = 'shot-key stage-row';
      row.setAttribute('role', 'option');
      row.setAttribute('aria-selected', String(x.id === crowdId));
      row.innerHTML = '<b></b><span data-no-i18n></span><small></small><small></small>';
      row.children[0].style.background = x.color || '#8f98a3';
      row.children[1].textContent = x.name;
      row.children[2].textContent = x.rows * x.cols + ' 人';
      row.onclick = () => selectCrowd(x.id);
      cl.append(row);
    }
    $('crowd-add').textContent = mode?.crowd ? '在模型上点一下…' : '放一群人';
    $('crowd-add').disabled = !!loadError;
    $('crowd-props').hidden = !c;
    if (c) {
      if (document.activeElement !== $('crowd-name')) $('crowd-name').value = c.name;
      for (const id of ['rows', 'cols', 'spacing', 'jitter', 'yaw']) {
        $('crowd-' + id).value = c[id];
        showCrowd(id, c[id]);
      }
      $('crowd-act').value = c.act;
      $('crowd-body').value = c.body;
    }
    $('stage-plan').setAttribute('aria-pressed', String(!!plan));
    $('stage-draw').disabled = !a;
    $('stage-draw').textContent = line ? '完成' : '画走位';
    $('stage-draw').classList.toggle('shot-primary', !!line);
    renderPhysics();
    renderLanes();
    drawPaths();
    shot.status();
  }
  // ---------------------------------------------------------------- physics check (previs-stage-core.js physics)
  const SURF_NAMES = { hard: '硬地', water: '水', sand: '沙', ice: '冰' };
  const physBox = document.createElement('div');
  physBox.id = 'physics-box';
  physBox.hidden = true;
  physBox.innerHTML = `<button type="button" id="physics-head" aria-expanded="false" aria-controls="physics-body"><i aria-hidden="true"></i><span>物理检查</span><small id="stage-physics-note"></small></button>
  <div id="physics-body" hidden>
   <div class="physics-actions"><button type="button" class="physics-btn" id="stage-physics-fix" title="在水、沙、冰、台阶上走得太快的地方放慢，后面的走位点一起往后挪">按物理放慢</button>
    <button type="button" class="physics-switch" id="stage-surfaces" role="switch" aria-checked="false">显示地面材质</button>
    <button type="button" class="physics-switch" id="physics-scale" title="从脚底往上拖到一个人头顶的高度，例如照着门或原视频里的人来量">标定一人高</button></div>
   <small id="stage-surface-note"></small>
   <div class="stage-physics" id="stage-physics-list" role="list" aria-label="物理检查"></div>
   <div id="stage-surface-row" hidden><span><b id="stage-surface-name" data-no-i18n></b><small>的地面</small></span><select id="stage-surface-kind" aria-label="选中物体的地面材质"><option value="">自动</option><option value="hard">硬地</option><option value="water">水</option><option value="sand">沙</option><option value="ice">冰</option></select></div>
  </div>`;
  $('viewport').append(physBox);
  $('physics-head').onclick = () => {
    const open = $('physics-body').hidden;
    $('physics-body').hidden = !open;
    $('physics-head').setAttribute('aria-expanded', String(open));
  };
  let physicsKey = '',
    issues = [];
  function physicsNow() {
    const key = JSON.stringify([doc.actors, doc.scale.units]) + groundKey;
    if (key !== physicsKey) {
      physicsKey = key;
      try {
        issues = S.physics(doc, ground?.count ? ground : null);
      } catch (e) {
        issues = [];
        console.warn('physics check', e);
      }
    }
    return issues;
  }
  const m1 = (v) => (Number.isFinite(v) ? (Math.round(v * 10) / 10).toFixed(1) : '');
  function issueText(x) {
    switch (x.type) {
      case 'water':
        return (
          (x.height < 1 ? x.height.toFixed(2) : m1(x.height)) +
          ' m 深的水里走 ' +
          m1(x.speed) +
          ' m/s，最快约 ' +
          m1(x.limit) +
          ' m/s'
        );
      case 'sand':
        return '沙地上走 ' + m1(x.speed) + ' m/s，最快约 ' + m1(x.limit) + ' m/s';
      case 'ice':
        return '冰面上走 ' + m1(x.speed) + ' m/s 会滑倒，最快约 ' + m1(x.limit) + ' m/s';
      case 'stairs':
        return '台阶上走 ' + m1(x.speed) + ' m/s 腿跟不上，最快约 ' + m1(x.limit) + ' m/s';
      case 'deep':
        return Number.isFinite(x.height)
          ? '水深 ' + m1(x.height) + ' m，走不过去，要游或绕开'
          : '水太深，走不过去，要游或绕开';
      case 'climb':
        return '前面高 ' + m1(x.height) + ' m，一步迈不上去，要爬或绕开';
      case 'block':
        return '撞上 ' + m1(x.height) + ' m 高的东西，要绕开、爬上去或弯腰';
      case 'drop':
        return x.hard
          ? '从 ' + m1(x.height) + ' m 高处掉下去，人会受伤'
          : '从 ' + m1(x.height) + ' m 高处跳下，按重力落下';
      default:
        return '脚下没有地面';
    }
  }
  function renderPhysics() {
    const list = $('stage-physics-list'),
      found = doc.actors.length ? physicsNow() : [],
      faults = found.filter((x) => x.hard),
      fix = found.filter((x) => x.fixable).length;
    list.replaceChildren();
    physBox.classList.toggle('physics-bad', faults.length > 0);
    $('stage-physics-note').textContent = !ground?.count
      ? '模型里没有找到地面'
      : faults.length
        ? faults.length + ' 处不合物理'
        : found.length
          ? '没有问题，有 ' + found.length + ' 处提示'
          : '没有问题';
    if (ground?.count && !doc.scale.calibrated)
      $('stage-physics-note').textContent = doc.actors.length
        ? $('stage-physics-note').textContent + '（人的大小还没标定，按估计的比例算）'
        : '还没标定一人高';
    $('physics-scale').textContent = mode?.scale
      ? '从脚底往上拖…'
      : doc.scale.calibrated
        ? '重新标定'
        : '标定一人高';
    $('physics-scale').classList.toggle('physics-btn', !doc.scale.calibrated);
    $('stage-physics-fix').disabled = !fix || !!draft;
    for (const x of found.slice(0, 12)) {
      const a = doc.actors.find((a) => a.id === x.actor),
        row = document.createElement('button');
      row.type = 'button';
      row.className = 'stage-issue';
      row.setAttribute('role', 'listitem');
      row.classList.toggle('stage-issue-soft', !x.hard);
      row.innerHTML = '<b></b><span data-no-i18n></span><small></small><span></span>';
      row.children[0].style.background = a?.color || '#888';
      row.children[1].textContent = a?.name || '';
      row.children[2].textContent = x.t0.toFixed(1) + ' s';
      row.children[3].textContent = issueText(x);
      row.onclick = () => {
        select(x.actor);
        shot.pause();
        shot.seek(Math.round(x.t0 * 10) / 10);
      };
      list.append(row);
    }
    if (found.length > 12) {
      const e = document.createElement('p');
      e.className = 'shot-empty';
      e.textContent = '还有 ' + (found.length - 12) + ' 处';
      list.append(e);
    }
    const n = { water: 0, sand: 0, ice: 0 };
    for (const k of surfaceKinds.values()) n[k]++;
    $('stage-surface-note').textContent =
      n.water + n.sand + n.ice
        ? '认出 ' + n.water + ' 块水、' + n.sand + ' 块沙、' + n.ice + ' 块冰'
        : '按名字没有认出水、沙、冰';
    $('stage-surfaces').setAttribute('aria-checked', String(surfOn));
    renderSurfacePick();
  }
  // The thing of the set selected in the director: what its floor is made of, automatic or set by hand.
  let pickedThing = null;
  function renderSurfacePick() {
    const sel = window.poohSelect?.list?.() || [],
      x = sel.length === 1 && sel[0].kind === 'thing' ? sel[0].group : null;
    pickedThing = x;
    $('stage-surface-row').hidden = !x;
    if (!x) return;
    $('stage-surface-name').textContent = x.name;
    const hand = new Map(doc.surfaces.map((e) => [e.node, e.kind])),
      set = x.nodes.map((n) => hand.get(n)).filter(Boolean),
      meshes = [];
    for (const name of x.nodes)
      model?.getObjectByName(name)?.traverse((o) => {
        if (o.isMesh) meshes.push(o);
      });
    const auto = meshes.map((o) => surfaceKinds.get(o)).find(Boolean) || 'hard',
      sel_ = $('stage-surface-kind');
    sel_.options[0].textContent = '自动（' + SURF_NAMES[auto] + '）';
    if (document.activeElement !== sel_)
      sel_.value =
        set.length && set.every((k) => k === set[0]) && set.length === x.nodes.length ? set[0] : '';
  }
  $('stage-surface-kind').onchange = () => {
    const x = pickedThing;
    if (!x) return;
    const v = $('stage-surface-kind').value;
    edit(() => {
      doc.surfaces = doc.surfaces.filter((e) => !x.nodes.includes(e.node));
      if (v) {
        if (doc.surfaces.length + x.nodes.length > 300) throw Error('手动设的地面材质太多了');
        for (const n of x.nodes) doc.surfaces.push({ node: n, kind: v });
      }
    });
    say(
      v ? '「' + x.name + '」按' + SURF_NAMES[v] + '算' : '「' + x.name + '」改回自动识别',
      undoEdit
    );
  };
  $('stage-surfaces').onclick = () => {
    surfOn = !surfOn;
    showSurfaces();
    render();
  };
  $('physics-scale').onclick = () => $('stage-scale').onclick();
  $('stage-physics-fix').onclick = () => {
    let n = 0;
    edit(() => {
      n = S.fixPhysics(doc, ground?.count ? ground : null);
      if (!n) return false;
    });
    if (n) say('已按物理放慢 ' + n + ' 段走位，后面的走位点一起往后挪', undoEdit);
  };
  const showCrowd = (id, v) => {
    $('crowd-' + id + '-v').textContent =
      id === 'spacing'
        ? (+v).toFixed(1) + ' m'
        : id === 'jitter'
          ? Math.round(v * 100) + '%'
          : id === 'yaw'
            ? v + '°'
            : String(v);
  };
  function renderLanes() {
    lanes.hidden = !shot.active() || (!doc.actors.length && !doc.cuts.length);
    document.body.classList.toggle('stage-has-actors', !lanes.hidden);
    lanes.replaceChildren();
    if (lanes.hidden) return;
    const len = shot.length(),
      pc = (t) => (t / len) * 100 + '%';
    if (doc.cuts.length) {
      const row = document.createElement('div'),
        name = document.createElement('span'),
        line = document.createElement('div');
      row.className = 'stage-lane stage-film';
      row.dataset.id = 'film';
      name.className = 'stage-lane-name';
      name.textContent = '成片';
      line.className = 'stage-lane-track';
      const end = Math.max(S.filmEnd(doc), doc.cuts[doc.cuts.length - 1].t);
      doc.cuts.forEach((c, i) => {
        const next = doc.cuts[i + 1]?.t ?? end,
          n = doc.cameras.findIndex((k) => k.id === c.camera),
          b = document.createElement('i');
        b.className = 'stage-cut';
        b.dataset.noI18n = '';
        b.style.left = pc(c.t);
        b.style.width = pc(Math.max(0, next - c.t));
        b.style.background = S.COLORS[n % S.COLORS.length];
        b.textContent = doc.cameras[n]?.name || '';
        line.append(b);
        if (i) {
          const h = document.createElement('button');
          h.type = 'button';
          h.className = 'stage-cut-edge';
          h.dataset.cut = i;
          h.style.left = pc(c.t);
          h.setAttribute('aria-label', '切点 ' + c.t.toFixed(1) + ' 秒');
          line.append(h);
        }
      });
      line.append(document.createElement('em'));
      row.append(name, line);
      lanes.append(row);
    }
    for (const a of doc.actors) {
      const row = document.createElement('div');
      row.className = 'stage-lane';
      row.dataset.id = a.id;
      row.setAttribute('aria-selected', String(a.id === selected));
      const name = document.createElement('button');
      name.type = 'button';
      name.className = 'stage-lane-name';
      name.dataset.noI18n = '';
      name.textContent = a.name;
      name.style.setProperty('--c', a.color);
      name.onclick = () => select(a.id);
      const line = document.createElement('div');
      line.className = 'stage-lane-track';
      line.style.setProperty('--c', a.color);
      a.keys.forEach((k, i) => {
        const q = a.keys[i + 1];
        if (q && S.dist(k.position, q.position) > 0.08 * units()) {
          const b = document.createElement('i');
          b.style.left = pc(k.t);
          b.style.width = pc(q.t - k.t);
          b.classList.toggle('stage-fast', S.legSpeed(a, i + 1, units()) > S.RUN);
          line.append(b);
        }
        const d = document.createElement('button');
        d.type = 'button';
        d.className = 'stage-dot';
        d.dataset.key = i;
        d.style.left = pc(k.t);
        d.setAttribute('aria-label', '走位点 ' + k.t.toFixed(1) + ' 秒');
        d.title = k.t.toFixed(1) + ' s';
        const tag = (k) =>
          k
            ? [
                k.act !== 'stand' ? S.ACT_NAMES.zh[k.act] : '',
                k.hands ? S.ACT_NAMES.zh[k.hands] : ''
              ].filter(Boolean)
            : [];
        if (tag(k).length && tag(k).join() !== tag(a.keys[i - 1]).join())
          d.dataset.act = tag(k)
            .map((x) => window.poohI18n?.t(x) ?? x)
            .join('·');
        line.append(d);
      });
      const head = document.createElement('em');
      line.append(head);
      row.append(name, line);
      lanes.append(row);
    }
    headLanes();
  }
  function headLanes() {
    const left = Math.min(100, (now() / shot.length()) * 100) + '%';
    for (const e of lanes.querySelectorAll('em')) e.style.left = left;
  }
  let laneDrag = null;
  const laneTime = (x, el) => {
    const r = el.getBoundingClientRect();
    return Math.max(
      0,
      Math.min(shot.length(), ((x - r.left) / Math.max(1, r.width)) * shot.length())
    );
  };
  lanes.addEventListener('pointerdown', (e) => {
    const line = e.target.closest('.stage-lane-track');
    if (!line) return;
    e.preventDefault();
    if (line.parentNode.dataset.id === 'film') {
      shot.pause();
      const edge = e.target.closest('.stage-cut-edge'),
        cut = edge ? +edge.dataset.cut : 0;
      laneDrag = { id: 'film', cut, before: JSON.stringify(doc) };
      shot.seek(cut ? doc.cuts[cut].t : laneTime(e.clientX, line));
      lanes.setPointerCapture(e.pointerId);
      return;
    }
    const a = doc.actors.find((a) => a.id === line.parentNode.dataset.id);
    if (!a) return;
    shot.pause();
    const dot = e.target.closest('.stage-dot'),
      k = dot ? a.keys[+dot.dataset.key] : null;
    selected = a.id;
    shot.deselect();
    shot.seek(k ? k.t : laneTime(e.clientX, line));
    laneDrag = { a, k, before: k ? JSON.stringify(doc) : null, id: a.id };
    render();
    lanes.setPointerCapture(e.pointerId);
  });
  lanes.addEventListener('pointermove', (e) => {
    if (!laneDrag) return;
    const line = [...lanes.children]
      .find((r) => r.dataset.id === laneDrag.id)
      ?.querySelector('.stage-lane-track');
    if (!line) return;
    const t = laneTime(e.clientX, line);
    if (laneDrag.cut) {
      const was = doc.cuts[laneDrag.cut].t;
      if (S.moveCut(doc, laneDrag.cut, t) !== was) {
        laneDrag.moved = true;
        shot.seek(doc.cuts[laneDrag.cut].t);
        renderLanes();
      }
      return;
    }
    if (!laneDrag.k) {
      shot.seek(t);
      return;
    }
    const was = laneDrag.k.t;
    S.retime(laneDrag.a, laneDrag.k, t);
    if (laneDrag.k.t !== was) {
      laneDrag.moved = true;
      shot.seek(laneDrag.k.t);
      renderLanes();
    }
  });
  lanes.addEventListener('pointerup', () => {
    if (laneDrag?.moved) commit(laneDrag.before);
    laneDrag = null;
    render();
  });

  // ---------------------------------------------------------------- edits
  function commit(before) {
    undo.push(before);
    if (undo.length > 60) undo.shift();
    dirty = true;
    if (!crowdNow()) crowdId = null;
    moved = moved.filter((m) => doc.actors.some((a) => a.keys.includes(m.key)));
    setChanged();
    syncFigures();
    shot.stageChanged();
    render();
    redraw();
  }
  function setChanged() {
    if (setOf() === setKey) return;
    const t = things;
    buildSet();
    things = t;
    for (const e of crowds.values()) e.key = '';
  }
  function edit(change) {
    const before = JSON.stringify(doc);
    try {
      if (change() === false) return;
    } catch (e) {
      doc = JSON.parse(before);
      say(e.message);
    }
    if (JSON.stringify(doc) !== before) commit(before);
    else render();
  }
  function undoEdit() {
    if (line) endLine(false);
    if (!undo.length) return;
    doc = JSON.parse(undo.pop());
    refreshTake();
    dirty = true;
    blocked.clear();
    doc.actors.forEach(checkWalls);
    if (ground && moved.length) moved = S.recheck(doc, ground);
    if (!actor()) selected = null;
    if (!crowdNow()) crowdId = null;
    setChanged();
    syncFigures();
    shot.stageChanged();
    render();
    redraw();
  }
  function select(id) {
    selected = id;
    crowdId = propId = null;
    if (id) shot.deselect();
    render();
    redraw();
  }
  function selectProp(id) {
    propId = id;
    selected = crowdId = null;
    shot.deselect();
    render();
    redraw();
  }
  function selectCrowd(id) {
    crowdId = id;
    selected = propId = null;
    shot.deselect();
    render();
    redraw();
  }
  function deselect() {
    if (selected === null && crowdId === null && propId === null) return;
    selected = crowdId = propId = null;
    render();
    redraw();
  }
  function setMode(next) {
    mode = next;
    canvas.style.cursor = next ? 'crosshair' : '';
    rule.visible = false;
    render();
  }
  $('stage-add').onclick = () => {
    if (mode?.place) return setMode(null);
    shot.leaveLook();
    setMode({ place: true });
    say('在地面上点一下，放一个演员');
  };
  $('stage-plan').onclick = () => (plan ? leavePlan() : enterPlan());
  $('stage-draw').onclick = () => (line ? endLine(true) : startLine());
  $('stage-undo').onclick = undoEdit;
  $('stage-scale').onclick = () => {
    if (mode?.scale) return setMode(null);
    shot.leaveLook();
    setMode({ scale: true });
    say('从地面往上拖到一个人的头顶高度，例如照着门来量');
  };
  $('stage-hide').onclick = () =>
    edit(() => {
      doc.hide_animated = !doc.hide_animated;
    });
  $('stage-snap').onclick = () => {
    let gone = 0;
    edit(() => {
      for (const m of moved) {
        if (m.y === null) gone++;
        else m.key.position[1] = m.y;
      }
    });
    moved = [];
    render();
    say(gone ? gone + ' 个走位点下面没有地面，保持原来的高度' : '走位点已贴到新的地面');
  };
  $('stage-name').onchange = () =>
    edit(() => {
      actor().name = $('stage-name').value.trim().slice(0, 40) || actor().name;
    });
  $('stage-height').oninput = () => {
    const a = actor();
    if (!a) return;
    $('stage-height-v').textContent = (+$('stage-height').value).toFixed(2) + ' m';
    heightPreview = { id: a.id, height: +$('stage-height').value };
    redraw();
  };
  let heightPreview = null,
    yawPreview = null;
  $('stage-body').onchange = () =>
    edit(() => {
      const a = actor(),
        was = F.BODY[a.body].height,
        b = $('stage-body').value;
      if (Math.abs(a.height - was) < 0.06) a.height = F.BODY[b].height;
      a.body = b;
    });
  $('stage-height').onchange = () => {
    heightPreview = null;
    edit(() => {
      actor().height = +$('stage-height').value;
    });
  };
  $('stage-yaw').oninput = () => {
    const k = current();
    if (!k) return;
    yawPreview = { k, yaw: +$('stage-yaw').value };
    $('stage-yaw-v').textContent = $('stage-yaw').value + '°';
    redraw();
  };
  $('stage-yaw').onchange = () => {
    yawPreview = null;
    edit(() => {
      current().yaw = +$('stage-yaw').value;
    });
  };
  $('stage-look').onchange = () =>
    edit(() => {
      current().look = $('stage-look').value || null;
    });
  section.querySelector('[aria-label="动作"]').onclick = (e) => {
    const act = e.target.closest('[data-act]')?.dataset.act;
    if (!act) return;
    // Between two points the act changes from the playhead on, so it gets its own point.
    edit(() => {
      const a = actor(),
        t = now(),
        s = S.track(a.keys, t, units());
      if (!S.pointAt(a, t) && s.act !== 'walk' && t > a.keys[0].t) {
        S.blockAt(a, t, s.position);
      }
      (S.pointAt(a, t) || current()).act = act;
    });
  };
  section.querySelector('[aria-label="手上"]').onclick = (e) => {
    const h = e.target.closest('[data-hands]')?.dataset.hands;
    if (!h) return;
    edit(() => {
      const a = actor(),
        t = now(),
        s = S.track(a.keys, t, units());
      if (!S.pointAt(a, t) && s.act !== 'walk' && t > a.keys[0].t) S.blockAt(a, t, s.position);
      const k = S.pointAt(a, t) || current(),
        was = k.hands || (S.HANDS.includes(k.act) ? k.act : null);
      if (S.HANDS.includes(k.act)) k.act = 'stand';
      k.hands = was === h ? null : h;
    });
  };
  $('stage-pace').onclick = () =>
    edit(() => {
      const a = actor(),
        k = current(),
        i = a.keys.indexOf(k),
        need = S.dist(a.keys[i - 1].position, k.position) / units() / 1.35 + 0.35,
        shift = Math.round((a.keys[i - 1].t + need - k.t) * 10) / 10;
      if (a.keys[a.keys.length - 1].t + shift > S.MAX_TIME) throw Error('超过 60 秒了');
      for (let m = i; m < a.keys.length; m++)
        a.keys[m].t = Math.round((a.keys[m].t + shift) * 10) / 10;
      shot.seek(k.t);
    });
  function removeKey() {
    const a = actor(),
      k = current();
    if (!a) return;
    if (a.keys.length < 2) return say('演员至少要有一个走位点；要整个去掉请用「删除演员」');
    edit(() => {
      a.keys = a.keys.filter((x) => x !== k);
    });
    say('已删除走位点', undoEdit);
  }
  $('stage-key-delete').onclick = removeKey;
  $('stage-actor-delete').onclick = () => {
    const a = actor();
    if (!a) return;
    edit(() => {
      S.removeActor(doc, a.id);
      selected = null;
    });
    say('已删除演员', undoEdit);
  };
  function addActor(p) {
    edit(() => {
      const n = doc.actors.length,
        names = new Set(doc.actors.map((a) => a.name)),
        word = window.poohI18n?.lang === 'en' ? 'Actor ' : '演员 ';
      let i = 0;
      while (names.has(word + String.fromCharCode(65 + i))) i++;
      const used = new Set(doc.actors.map((a) => a.color)),
        a = {
          id: uid(),
          name: word + String.fromCharCode(65 + i),
          color: S.COLORS.find((c) => !used.has(c)) || S.COLORS[n % S.COLORS.length],
          height: 1.75,
          body: 'man',
          keys: []
        };
      if (!doc.scale.calibrated && !n) doc.scale.units = guessUnits();
      const yaw =
        Math.round(
          (Math.atan2(camera.position.x - p[0], camera.position.z - p[2]) * 180) / Math.PI / 5
        ) * 5;
      a.keys = [{ t: 0, position: p.slice(), act: 'stand', hands: null, look: null, yaw }];
      doc.actors.push(a);
      selected = a.id;
      shot.deselect();
    });
  }
  function addCrowd(p) {
    edit(() => {
      const word = window.poohI18n?.lang === 'en' ? 'Crowd ' : '群众 ';
      let n = 1;
      while (doc.crowds.some((c) => c.name === word + n)) n++;
      if (!doc.scale.calibrated && !doc.actors.length && !doc.crowds.length)
        doc.scale.units = guessUnits();
      const c = {
        id: 'g' + uid(),
        name: word + n,
        position: p.slice(),
        yaw:
          Math.round(
            (Math.atan2(camera.position.x - p[0], camera.position.z - p[2]) * 180) / Math.PI / 5
          ) * 5,
        rows: 3,
        cols: 4,
        spacing: 1.2,
        jitter: 0.5,
        seed: Math.floor(Math.random() * 1e6),
        act: 'mix',
        body: 'mix',
        color: null
      };
      doc.crowds.push(c);
      if (
        doc.crowds.length > 20 ||
        doc.crowds.reduce((s, x) => s + x.rows * x.cols, 0) > S.MAX_CROWD
      )
        throw Error('群众最多 400 人');
      crowdId = c.id;
      selected = null;
      shot.deselect();
    });
  }
  for (const id of ['rows', 'cols', 'spacing', 'jitter', 'yaw']) {
    const el = $('crowd-' + id);
    el.oninput = () => showCrowd(id, el.value);
    el.onchange = () =>
      edit(() => {
        const c = crowdNow();
        c[id] = +el.value;
        if (doc.crowds.reduce((s, x) => s + x.rows * x.cols, 0) > S.MAX_CROWD)
          throw Error('群众最多 400 人');
      });
  }
  $('crowd-name').onchange = () =>
    edit(() => {
      const c = crowdNow();
      c.name = $('crowd-name').value.trim().slice(0, 40) || c.name;
    });
  $('crowd-act').onchange = () =>
    edit(() => {
      crowdNow().act = $('crowd-act').value;
    });
  $('crowd-body').onchange = () =>
    edit(() => {
      crowdNow().body = $('crowd-body').value;
    });
  $('crowd-shuffle').onclick = () =>
    edit(() => {
      crowdNow().seed = Math.floor(Math.random() * 1e6);
    });
  $('crowd-delete').onclick = () => {
    edit(() => {
      doc.crowds = doc.crowds.filter((c) => c.id !== crowdId);
    });
    say('已删除群众', undoEdit);
  };
  $('crowd-add').onclick = () => {
    if (mode?.crowd) return setMode(null);
    shot.leaveLook();
    setMode({ crowd: true });
    say('在地面上点一下，放一群人');
  };
  // Until the user sets the scale: metres when the scene is room- to street-sized, else a person 1/12 of the scene height.
  function guessUnits() {
    const box = new THREE.Box3().setFromObject(model),
      h = box.getSize(V());
    return h.y >= 1.8 && h.y <= 60 && span <= 400
      ? 1
      : Math.max(1e-4, (Math.max(h.y, span * 0.15) / 12 / S.PERSON) * 2);
  }

  // ---------------------------------------------------------------- pointer: runs after the camera markers of shot-mode.js
  // Any person of a crowd stands for the crowd.
  function crowdHit() {
    for (const [id, e] of crowds) {
      const h = ray.intersectObjects(e.meshes, false)[0];
      if (h) return { object: { userData: { crowd: id } }, distance: h.distance, point: h.point };
    }
    return null;
  }
  let drag = null,
    pending = 0;
  canvas.addEventListener(
    'pointerdown',
    (e) => {
      if (!shot.active() || shot.info().lookThrough || (!plan && e.button !== 0)) return;
      aim(e);
      if (plan && e.button !== 0) {
        drag = { pan: true, x: e.clientX, z: e.clientY, px: plan.x, pz: plan.z };
        e.stopImmediatePropagation();
        e.preventDefault();
        canvas.setPointerCapture(e.pointerId);
        return;
      }
      if (line) {
        const at = pointOnSet(line.points[line.points.length - 1][1]);
        if (at) {
          line.points.push(at.p);
          showLine();
        }
        drag = { line: true, n: line.points.length };
        e.stopImmediatePropagation();
        e.preventDefault();
        canvas.setPointerCapture(e.pointerId);
        return;
      }
      if (mode?.crowd) {
        const at = pointOnSet();
        setMode(null);
        if (at) {
          addCrowd(at.p);
          say('已放好一群人；拖动中间的圆点可以移动', undoEdit);
        }
        drag = { swallow: true };
      } else if (mode?.place) {
        const at = pointOnSet();
        if (at) {
          mode = null;
          addActor(at.p);
          say(
            at.floor
              ? doc.scale.calibrated
                ? '已放好；拖动人物可以改位置'
                : '已放好。人的大小不对就点「标定」'
              : '这里没有地面，先放在地平面上',
            undoEdit
          );
        }
        setMode(null);
        drag = { swallow: true };
      } else if (mode?.scale) {
        const at = pointOnSet();
        if (!at) return;
        const n = V(camera.position.x - at.p[0], 0, camera.position.z - at.p[2]).normalize();
        drag = {
          scale: at.p,
          plane: new THREE.Plane().setFromNormalAndCoplanarPoint(n, V(...at.p)),
          h: 0
        };
      } else {
        const chosen = window.poohSelect?.movableGroup();
        if (chosen && !plan) {
          const h = withSet(
              () =>
                ray.intersectObjects(
                  meshList.filter((o) => o.isMesh && isShown(o)),
                  false
                )[0]
            ),
            lv = h && thingOf.get(h.object);
          if (lv && lv.some((t) => t.id === chosen.id)) {
            const ev = e,
              was = doc.set.find((x) => x.id === chosen.id);
            drag = {
              s: chosen,
              y: h.point.y,
              from: h.point.toArray(),
              move: was ? was.move.slice() : [0, 0, 0],
              before: JSON.stringify(doc),
              x: ev.clientX,
              z: ev.clientY
            };
            ev.stopImmediatePropagation();
            ev.preventDefault();
            canvas.setPointerCapture(ev.pointerId);
            return;
          }
        }
        const hit =
          ray.intersectObjects(
            [...dots, ...[...figures.values()].map((g) => g.userData.pick)],
            false
          )[0] ||
          propHit() ||
          crowdHit();
        if (!hit) {
          if (!plan) return;
          drag = { pan: true, x: e.clientX, z: e.clientY, px: plan.x, pz: plan.z };
          e.stopImmediatePropagation();
          e.preventDefault();
          canvas.setPointerCapture(e.pointerId);
          return;
        }
        const w = doc.props.find((x) => x.id === hit.object.userData.prop);
        // Only what is already selected moves: the first press selects, a drag on anything else turns the view.
        if (w && propId !== w.id) {
          selectProp(w.id);
          return;
        }
        if (w) {
          drag = {
            w,
            y: S.propAt(w, now(), units()).position[1],
            before: JSON.stringify(doc),
            x: e.clientX,
            z: e.clientY
          };
          e.stopImmediatePropagation();
          e.preventDefault();
          canvas.setPointerCapture(e.pointerId);
          return;
        }
        const g = doc.crowds.find((x) => x.id === hit.object.userData.crowd);
        if (g && crowdId !== g.id) {
          selectCrowd(g.id);
          return;
        }
        if (g) {
          drag = { g, y: g.position[1], before: JSON.stringify(doc), x: e.clientX, z: e.clientY };
          e.stopImmediatePropagation();
          e.preventDefault();
          canvas.setPointerCapture(e.pointerId);
          return;
        }
        const a = doc.actors.find((x) => x.id === hit.object.userData.actor),
          k = hit.object.userData.key || null;
        if (!a) return;
        if (!k && selected !== a.id) {
          select(a.id);
          return;
        }
        shot.pause();
        if (k) shot.seek(k.t);
        select(a.id);
        const from = k ? k.position : S.track(a.keys, now(), units()).position;
        drag = { a, k, y: from[1], before: JSON.stringify(doc), x: e.clientX, z: e.clientY };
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
      if (!shot.active()) return;
      if (!drag) {
        if (e.buttons || shot.info().lookThrough) return;
        if (mode) {
          canvas.style.cursor = 'crosshair';
          return;
        }
        aim(e);
        if (
          ray.intersectObjects(
            [...dots, ...[...figures.values()].map((g) => g.userData.pick)],
            false
          ).length
        )
          canvas.style.cursor = 'grab';
        return;
      }
      e.stopImmediatePropagation();
      drag.event = e;
      if (!pending)
        pending = requestAnimationFrame(() => {
          pending = 0;
          if (drag?.event) move(drag.event);
        });
    },
    { capture: true }
  );
  function move(e) {
    if (drag.swallow) return;
    if (drag.pan) {
      const per = (plan.half * 2) / Math.max(1, viewport.clientHeight);
      plan.x = drag.px - (e.clientX - drag.x) * per;
      plan.z = drag.pz - (e.clientY - drag.z) * per;
      redraw();
      return;
    }
    aim(e);
    if (drag.line) {
      const last = line?.points[line.points.length - 1],
        at = last && pointOnSet(last[1]);
      if (at && S.dist(at.p, last) > 0.12 * units()) {
        line.points.push(at.p);
        showLine();
      }
      return;
    }
    if (drag.scale) {
      const p = V();
      if (!ray.ray.intersectPlane(drag.plane, p)) return;
      drag.h = Math.max(0, p.y - drag.scale[1]);
      rule.visible = true;
      rule.geometry.setFromPoints([
        V(...drag.scale),
        V(drag.scale[0], drag.scale[1] + drag.h, drag.scale[2])
      ]);
      redraw();
      return;
    }
    if (!drag.moved && Math.hypot(e.clientX - drag.x, e.clientY - drag.z) < 8) return;
    if (drag.s) {
      const p = V();
      if (!ray.ray.intersectPlane(new THREE.Plane(V(0, 1, 0), -drag.y), p)) return;
      let k = doc.set.find((x) => x.id === drag.s.id);
      if (!k) {
        if (doc.set.length >= 80) return;
        k = {
          id: drag.s.id,
          name: drag.s.name,
          nodes: drag.s.nodes.slice(),
          pivot: [
            (drag.s.min[0] + drag.s.max[0]) / 2,
            drag.s.min[1],
            (drag.s.min[2] + drag.s.max[2]) / 2
          ],
          move: [0, 0, 0],
          yaw: 0,
          hidden: false
        };
        doc.set.push(k);
      }
      k.move = [drag.move[0] + p.x - drag.from[0], drag.move[1], drag.move[2] + p.z - drag.from[2]];
      drag.moved = true;
      redraw();
      return;
    }
    const at = pointOnSet(drag.y);
    if (!at) return;
    try {
      if (drag.w) {
        const w = drag.w,
          t = Math.round(now() * 10) / 10;
        w.held = null;
        let k = w.keys.length === 1 ? w.keys[0] : w.keys.find((k) => Math.abs(k.t - t) < 0.06);
        if (!k) {
          k = { t, position: at.p, yaw: (S.propAt(w, t, units()).yaw * 180) / Math.PI };
          w.keys.push(k);
          w.keys.sort((a, b) => a.t - b.t);
        }
        k.position = at.p;
      } else if (drag.g) drag.g.position = at.p;
      else if (drag.k) drag.k.position = at.p;
      else drag.k = S.blockAt(drag.a, now(), at.p);
    } catch (err) {
      drag = null;
      return say(err.message);
    }
    drag.moved = true;
    drag.floor = at.floor;
    drag.y = at.p[1];
    drawPaths();
    redraw();
  }
  const release = (e) => {
    if (!drag) return;
    e.stopImmediatePropagation();
    const d = drag;
    drag.event && e.type === 'pointerup' && move(drag.event);
    drag = null;
    if (d.pan) return;
    if (d.line) {
      if (line && line.points.length > d.n + 2) endLine(true);
      return;
    }
    if (d.scale) {
      setMode(null);
      if (d.h > 0.01 * Math.max(1e-6, span * 0.01))
        edit(() => {
          doc.scale = { units: d.h / S.PERSON, calibrated: true };
        });
      else say('拖得太短，没有改');
      if (d.h && doc.scale.calibrated) say('人的大小已标定，整个项目都按这个比例', undoEdit);
      return;
    }
    if (!d.moved) return;
    if (d.s) {
      commit(d.before);
      say('已挪动，只在这场戏里；原模型没改', undoEdit);
      return;
    }
    if (d.g || d.w) {
      commit(d.before);
      if (!d.floor) say('这里没有地面，保持原来的高度', undoEdit);
      return;
    }
    const wall = checkWalls(d.a);
    commit(d.before);
    if (!d.floor) say('这里没有地面，保持原来的高度', undoEdit);
    else if (wall) say('走位会穿过墙或物体（红线），可以再加一个走位点绕开', undoEdit);
  };
  canvas.addEventListener('pointerup', release, { capture: true });
  canvas.addEventListener('pointercancel', release, { capture: true });
  canvas.addEventListener(
    'wheel',
    (e) => {
      if (!plan || !shot.active()) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      plan.half = Math.max(
        0.5 * units(),
        Math.min(span * 2, plan.half * Math.exp(e.deltaY * 0.0012))
      );
      redraw();
    },
    { capture: true, passive: false }
  );
  canvas.addEventListener(
    'contextmenu',
    (e) => {
      if (plan) e.preventDefault();
    },
    true
  );
  window.addEventListener(
    'keydown',
    (e) => {
      if (!shot.active() || e.target.closest?.('input,textarea,select,[contenteditable]')) return;
      const stop = () => {
        e.preventDefault();
        e.stopImmediatePropagation();
      };
      if (e.key === 'Enter' && line) {
        stop();
        endLine(true);
      } else if (e.key === 'Escape' && line) {
        stop();
        endLine(false);
      } else if (e.key === 'Escape' && mode) {
        stop();
        setMode(null);
      } else if (e.key === 'Escape' && plan) {
        stop();
        leavePlan();
      } else if ((e.key === 'Delete' || e.key === 'Backspace') && crowdNow()) {
        stop();
        $('crowd-delete').click();
      } else if ((e.key === 'Delete' || e.key === 'Backspace') && actor()) {
        stop();
        removeKey();
      } else if (
        (e.ctrlKey || e.metaKey) &&
        !e.shiftKey &&
        e.key.toLowerCase() === 'z' &&
        actor() &&
        undo.length
      ) {
        stop();
        undoEdit();
      }
    },
    true
  );

  // ---------------------------------------------------------------- drawing
  /* Props: stand-ins built from simple shapes; they stand, travel by their keys, or follow a hand. */
  const props = new Map(),
    propRoot = new THREE.Group();
  root.add(propRoot);
  const SHAPE = {
    box: () => new THREE.BoxGeometry(1, 1, 1),
    sphere: () => new THREE.SphereGeometry(0.5, 20, 14),
    cylinder: () => new THREE.CylinderGeometry(0.5, 0.5, 1, 20),
    cone: () => new THREE.ConeGeometry(0.5, 1, 20)
  };
  function syncProps() {
    for (const [id, e] of props) {
      const p = doc.props.find((x) => x.id === id);
      if (!p || e.key !== JSON.stringify(p.parts)) {
        propRoot.remove(e.group);
        e.group.traverse((o) => {
          o.geometry?.dispose();
          o.material?.dispose();
        });
        props.delete(id);
      }
    }
    for (const p of doc.props) {
      if (props.has(p.id)) continue;
      const g = new THREE.Group();
      for (const q of p.parts) {
        const m = new THREE.Mesh(
          SHAPE[q.shape](),
          new THREE.MeshStandardMaterial({
            color: new THREE.Color(q.color).convertSRGBToLinear(),
            roughness: 0.85
          })
        );
        m.scale.set(...q.size);
        m.position.set(...q.at);
        m.rotation.set(...q.rot.map((v) => (v * Math.PI) / 180));
        m.userData.prop = p.id;
        g.add(m);
      }
      propRoot.add(g);
      props.set(p.id, {
        group: g,
        key: JSON.stringify(p.parts),
        box: new THREE.Box3().setFromObject(g)
      });
    }
  }
  function poseProps(t) {
    const u = units();
    for (const p of doc.props) {
      const e = props.get(p.id);
      if (!e) continue;
      const g = e.group;
      g.scale.setScalar(u);
      const f = p.held && figures.get(p.held.actor);
      if (f) {
        f.updateMatrixWorld(true);
        const hand = V(0, -0.29, 0.02);
        f.userData.parts[p.held.hand === 'left' ? 'lf' : 'rf'].localToWorld(hand);
        g.position.copy(hand);
        g.rotation.set(0, f.rotation.y, 0);
        continue;
      }
      const s = S.propAt(p, t, u),
        y = s.walk
          ? (floorAt(s.position[0], s.position[2], s.position[1]) ?? s.position[1])
          : s.position[1];
      g.position.set(
        s.position[0],
        y + Math.abs(Math.sin((s.distance / (0.22 * u)) * Math.PI)) * 0.02 * u * s.walk,
        s.position[2]
      );
      g.rotation.set(0, s.yaw, 0);
    }
  }
  const propHit = () => {
    const h = ray.intersectObjects(
      [...props.values()].map((e) => e.group),
      true
    )[0];
    return h
      ? {
          object: { userData: { prop: h.object.userData.prop } },
          distance: h.distance,
          point: h.point
        }
      : null;
  };
  function renderPose(t) {
    return (
      shot.renderPose?.(t) || {
        position: camera.position.toArray(),
        quaternion: camera.quaternion.toArray(),
        fov: camera.fov
      }
    );
  }
  function poseAll(t, pose = renderPose(t), locked) {
    syncCrowds(pose, locked);
    window.poohMotion?.tick(t);
    for (const a of doc.actors) {
      let g = figures.get(a.id);
      if (!g) continue;
      const state = S.track(a.keys, t, units()),
        key = a.keys[state.key];
      const action = key.hands || (state.speed > S.RUN && state.walk ? 'run' : key.act);
      const tier = S.exportTier(
        locked,
        'actor/' + a.id,
        S.representation(
          a.representation,
          action,
          false,
          S.frameFraction(state.position, a.height * units(), pose)
        )
      );
      if (tier !== g.userData.tier) {
        drop(g);
        g = figure(a, tier);
        figures.set(a.id, g);
      }
      let view = a;
      if (heightPreview?.id === a.id) view = { ...view, height: heightPreview.height };
      if (yawPreview && a.keys.includes(yawPreview.k))
        view = {
          ...view,
          keys: a.keys.map((k) => (k === yawPreview.k ? { ...k, yaw: yawPreview.yaw } : k))
        };
      poseActor(view, g, t);
    }
    poseCrowds(t);
    poseProps(t);
  }
  function hideAnimated(work, pose, locked) {
    const hidden = [];
    if (doc.hide_animated)
      for (const o of animated)
        if (o.visible) {
          o.visible = false;
          hidden.push(o);
        }
    try {
      return withSet(() =>
        window.poohBlocks?.active()
          ? poohBlocks.frame(work)
          : window.poohMotion?.withFigures
            ? poohMotion.withFigures(modelBodies().by, doc.set, pose, work, locked)
            : work()
      );
    } finally {
      for (const o of hidden) o.visible = true;
    }
  }
  // One exported picture (previs-export.js): everything as it is at a time, whatever the screen shows.
  function frame(t, work, pose = renderPose(t), locked) {
    root.visible = true;
    poseAll(t, pose, locked);
    root.updateMatrixWorld(true);
    return hideAnimated(work, pose, locked);
  }
  const baseDraw = window.draw;
  window.draw = function () {
    const on = shot.active(),
      info = on ? shot.info() : null;
    if (info?.exporting) return;
    root.visible = on || !!window.poohBlocks?.active();
    marks.visible = on && !info.lookThrough;
    if (!on && root.visible) poseAll(window.spatialSceneAnimation?.info?.().time || 0);
    if (on) {
      poseAll(info.t);
      const g = figures.get(selected);
      ring.visible = !!g;
      if (g) {
        ring.position.copy(g.position);
        ring.position.y += 0.02 * units();
        ring.scale.setScalar(units());
      }
      const eye = camera.position,
        per = (2 * Math.tan((camera.fov * Math.PI) / 360)) / Math.max(1, viewport.clientHeight);
      for (const d of dots)
        d.scale.setScalar(
          plan
            ? Math.max(0.1 * units(), ((plan.half * 2) / Math.max(1, viewport.clientHeight)) * 6)
            : Math.max(
                (d.userData.crowd ? 0.18 : 0.1) * units(),
                eye.distanceTo(d.position) * per * (d.userData.crowd ? 8 : 5)
              )
        );
      headLanes();
    }
    return on
      ? hideAnimated(() => baseDraw.apply(this, arguments), renderPose(info.t))
      : baseDraw.apply(this, arguments);
  };
  let lastKey = '';
  function place() {
    // called every frame by shot mode: keep lanes over the track, and the panel on the key at the playhead
    const info = shot.info(),
      showBox =
        (!!doc.actors.length || (!doc.scale.calibrated && !loadError)) &&
        !info.lookThrough &&
        !info.exporting &&
        !plan;
    if (physBox.hidden === showBox) physBox.hidden = !showBox;
    const sel = window.poohSelect?.list?.() || [],
      thingNow = sel.length === 1 && sel[0].kind === 'thing' ? sel[0].group : null;
    if (thingNow !== pickedThing) renderPhysics();
    if (lanes.hidden) return;
    const host = lanes.offsetParent?.getBoundingClientRect(),
      r = track.getBoundingClientRect(),
      bar = $('shot-timeline').getBoundingClientRect();
    if (!host) return;
    lanes.style.left = bar.left - host.left + 'px';
    lanes.style.width = bar.width + 'px';
    lanes.style.bottom = host.bottom - bar.top + 6 + 'px';
    lanes.style.setProperty('--x', r.left - bar.left + 'px');
    lanes.style.setProperty('--w', r.width + 'px');
    const a = actor();
    if (a && !shot.info().playing && !drag && !laneDrag) {
      const key = selected + ':' + current().t;
      if (key !== lastKey) {
        lastKey = key;
        if (!section.contains(document.activeElement) || document.activeElement.tagName !== 'INPUT')
          render();
      }
    }
  }

  // ---------------------------------------------------------------- loading and saving
  async function load() {
    const id = state.project?.id || null;
    if (id !== pid) {
      if (draft) {
        ({ doc, undo, dirty } = draft);
        draft = null;
      }
      if (pid && dirty) kept.set(pid, { doc, revision, undo });
      pid = id;
      doc = S.empty();
      revision = 0;
      undo = [];
      dirty = false;
      selected = null;
      moved = [];
      blocked.clear();
      loadError = '正在载入演员…';
      render();
      const token = (loading = {});
      const held = kept.get(id);
      if (held) {
        ({ doc, revision, undo } = held);
        dirty = true;
        kept.delete(id);
        loadError = '';
      } else
        try {
          token.request = api(`/api/projects/${id}/previs-stage`);
          const value = await token.request;
          if (token !== loading) return;
          doc = S.validate(S.migrate(value.document));
          revision = value.revision;
          loadError = '';
        } catch (e) {
          if (token !== loading) return;
          doc = S.empty();
          loadError = '演员没有载入：' + e.message;
        }
    }
    if (loading?.request && loadError.startsWith('正在')) await loading.request.catch(() => {});
    if (id !== pid) return;
    buildSet();
    refreshTake();
    for (const e of crowds.values()) e.key = '';
    moved =
      !loadError &&
      ground &&
      doc.actors.length &&
      doc.checked_version !== (state.project?.version || null)
        ? S.recheck(doc, ground)
        : [];
    blocked.clear();
    doc.actors.forEach(checkWalls);
    syncFigures();
    shot.stageChanged(true);
    render();
    redraw();
    if (moved.length) say(moved.length + ' 个走位点的地面变了，可以在演员面板里重新贴地');
  }
  // UI edits may request several saves in one turn (for example cross-shot image pins).
  // Each write must observe the revision returned by the preceding one.
  let savingStage = null;
  async function save() {
    if (savingStage) {
      await savingStage;
      return save();
    }
    const operation = saveOnce();
    savingStage = operation;
    try {
      return await operation;
    } finally {
      if (savingStage === operation) savingStage = null;
    }
  }
  async function saveOnce() {
    if (draft) throw Error('先接受或放弃导演草稿，再保存');
    if (!dirty || !pid || loadError) return;
    const id = pid,
      sent = clone(doc);
    if (!moved.length) sent.checked_version = state.project.version;
    S.validate(sent);
    const text = JSON.stringify(doc),
      response = await workbenchFetch(`/api/projects/${id}/previs-stage`, {
        method: 'PUT',
        body: JSON.stringify({ revision, document: sent })
      });
    const out = await response.json().catch(() => ({}));
    if (response.status === 409 && out.conflict) {
      const error = Error('这场戏在别的窗口改过，还没有保存。');
      error.action = {
        label: '用我的版本',
        run: () => {
          revision = out.revision;
          return save().then(() => say('已保存'));
        }
      };
      throw error;
    }
    if (!response.ok) throw Error(out.error || '演员没有保存');
    if (id !== pid) return;
    revision = out.revision;
    doc.checked_version = sent.checked_version;
    if (
      JSON.stringify({ ...doc, checked_version: null }) ===
      JSON.stringify({ ...JSON.parse(text), checked_version: null })
    )
      dirty = false;
    shot.status();
  }
  window.addEventListener('beforeunload', (e) => {
    if (dirty || kept.size) {
      e.preventDefault();
      e.returnValue = '';
    }
  });
  /* For the director agent: the floors that are not hard ground, as boxes in scene units, water with its deepest depth in metres. */
  function surfaceList() {
    const g = ground?.count ? ground : null,
      out = [];
    for (const [o, kind] of surfaceKinds) {
      const b = new THREE.Box3().setFromObject(o);
      if (b.isEmpty()) continue;
      const e = {
        kind,
        name: String(o.userData.display_name || o.name).slice(0, 60),
        min: b.min.toArray(),
        max: b.max.toArray()
      };
      if (kind === 'water' && g) {
        let deep = 0,
          bottomless = false;
        for (const [i, j] of [
          [0.5, 0.5],
          [0.3, 0.5],
          [0.7, 0.5],
          [0.5, 0.3],
          [0.5, 0.7]
        ]) {
          const x = b.min.x + (b.max.x - b.min.x) * i,
            z = b.min.z + (b.max.z - b.min.z) * j,
            w = g.water ? Math.max(-Infinity, ...g.water.heights(x, z)) : -Infinity;
          if (!Number.isFinite(w)) continue;
          const f = g.heights(x, z).filter((h) => h <= w + 1e-6);
          if (!f.length) {
            bottomless = true;
            continue;
          }
          deep = Math.max(deep, (w - Math.max(...f)) / units());
        }
        e.depth_m = bottomless ? null : Math.round(deep * 100) / 100;
      }
      out.push(e);
      if (out.length >= 30) break;
    }
    return out;
  }
  const physicsOf = (d) => S.physics(d, ground?.count ? ground : null),
    contactsOf = (d) =>
      Object.fromEntries(
        d.actors.map((a) => [a.id, S.contacts(a, ground?.count ? ground : null, d.scale.units)])
      );
  window.poohStage = {
    modelFrame(render, eye = camera) {
      if (shot.active() || !model?.visible || !window.poohMotion || state.layer !== 'model')
        return render();
      const edits = state.preview || pid !== state.project?.id ? [] : doc.set;
      const pose = {
        position: eye.position.toArray(),
        quaternion: eye.quaternion.toArray(),
        fov: eye.fov
      };
      return window.poohBlocks?.active()
        ? poohBlocks.frame(render)
        : poohMotion.withFigures(modelBodies().by, edits, pose, render);
    },
    personBounds: (group) => withSet(() => rigidBox(transformRoots(group), true)),
    healthScene: () => ({
      figures,
      crowds,
      props,
      root,
      poseAll,
      withSet,
      ground,
      solids,
      bodies: modelBodies(),
      moving: meshList.filter(
        (object) =>
          object.isMesh && isAnimated(object) && !modelBodies().owner.has(object) && isShown(object)
      )
    }),
    surfaces: surfaceList,
    physics: physicsOf,
    contacts: contactsOf,
    load,
    save,
    place,
    deselect,
    canUndo: () => undo.length > 0 && !draft,
    selection() {
      const activeActor = actor(),
        activeCrowd = crowdNow();
      if (activeActor) {
        const [x, y, z] = S.track(activeActor.keys, now(), units()).position;
        return {
          kind: 'actor',
          id: activeActor.id,
          name: activeActor.name,
          point: [x, y + activeActor.height * units() * 1.12, z]
        };
      }

      const activeProp = propNow();
      const propEntry = activeProp && props.get(activeProp.id);
      if (propEntry) {
        const { x, y, z } = propEntry.group.position;
        const height = Math.max(0.15, propEntry.box.max.y + 0.1) * units();
        return {
          kind: 'prop',
          id: activeProp.id,
          name: activeProp.name,
          point: [x, y + height, z]
        };
      }
      if (activeCrowd) {
        const [x, y, z] = activeCrowd.position;
        return {
          kind: 'crowd',
          id: activeCrowd.id,
          name: activeCrowd.name,
          point: [x, y + 2 * units(), z]
        };
      }
      return null;
    },
    followed,
    thingAt,
    thing,
    moved: (id) => doc.set.find((edit) => edit.id === id) || null,
    pov,
    without,
    edit,
    undo: undoEdit,
    underground,
    inFrame,
    between,
    withDoc,
    pointAt,
    objects,
    floor: floorNear,
    wall: wallBetween,
    beginDraft,
    acceptDraft,
    discardDraft,
    drafting: () => !!draft,
    subject,
    drawPlan,
    plan: () => !!plan,
    planView: () => plan && { ...plan },
    leavePlan,
    frame,
    ready: () => !!pid && !loadError,
    get doc() {
      return doc;
    },
    seedSource(source) {
      if (doc.cameras.length || dirty) return;
      doc.cameras = source.cameras;
      doc.cuts = source.cuts;
      shot.stageChanged(true);
    },
    importCameras(list) {
      doc.cameras = list;
      dirty = true;
    },
    endTime: () => S.endTime(doc),
    get revision() {
      return revision;
    },
    get dirty() {
      return dirty;
    },
    exit() {
      setMode(null);
      line = null;
      lineMesh.visible = false;
      plan = null;
      drag = null;
      root.visible = marks.visible = false;
      physBox.hidden = true;
      lanes.hidden = true;
      document.body.classList.remove('stage-has-actors');
    },
    info: () => ({
      actors: clone(doc.actors),
      crowd: crowdId,
      prop: propId,
      plan: !!plan,
      people: [...crowds.values()].reduce(
        (sum, crowd) => sum + crowd.groups.reduce((n, group) => n + group.list.length, 0),
        0
      ),
      scale: { ...doc.scale },
      selected,
      revision,
      dirty,
      moved: moved.length,
      blocked: blocked.size,
      faces: ground?.count || 0,
      physics: physicsNow().map((result) => ({ ...result })),
      surfaces: [...surfaceKinds].map(([object, kind]) => ({ name: object.name, kind })),
      animated: animated.length,
      error: loadError,
      feet: [...figures].map(([id, figure]) => ({
        id,
        position: figure.position.toArray(),
        scale: figure.scale.x,
        yaw: figure.rotation.y
      }))
    })
  };
})();
