/* Viewport display modes use the editor's camera and leave its export scene intact. */
(() => {
  const bar = document.createElement('div');
  bar.id = 'viewport-views';
  bar.setAttribute('role', 'group');
  bar.setAttribute('aria-label', '模型显示方式');
  bar.hidden = true;
  const panel = document.querySelector('.viewport-panel');
  panel.append(bar);
  const switches = document.createElement('div');
  switches.className = 'view-switches';
  const evidenceMenu = document.createElement('details');
  evidenceMenu.className = 'view-evidence';
  const evidenceLabel = document.createElement('summary');
  evidenceLabel.textContent = '几何证据';
  const choices = document.createElement('div');
  choices.className = 'view-choices';
  evidenceMenu.append(evidenceLabel, choices);
  const stats = document.createElement('span');
  stats.className = 'view-statistics';
  bar.append(switches, stats);
  document.addEventListener('pointerdown', event => {
    if (evidenceMenu.open && !evidenceMenu.contains(event.target)) evidenceMenu.open = false;
  });
  evidenceMenu.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    evidenceMenu.open = false;
    evidenceLabel.focus();
  });

  const studioBackground = new THREE.Color(0x18191c);
  function clayBackdrop() {
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 256;
    const ctx = canvas.getContext('2d');
    const gradient = ctx.createRadialGradient(128, 125, 0, 128, 125, 177);
    gradient.addColorStop(0, '#303133');
    gradient.addColorStop(.62, '#262729');
    gradient.addColorStop(1, '#202123');
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, 256, 256);
    const texture = new THREE.CanvasTexture(canvas);
    texture.encoding = THREE.sRGBEncoding;
    return texture;
  }
  const whiteBackground = clayBackdrop();
  const clayBySource = new Map();
  const depthBySource = new Map();
  let depthTarget;
  const clearColor = new THREE.Color();
  const contact = {
    clayDepth: {value:null},
    clayDepthSize: {value:new THREE.Vector2()},
    clayViewport: {value:new THREE.Vector4()},
    clayInverseProjection: {value:new THREE.Matrix4()},
    clayProjectionScale: {value:new THREE.Vector2()},
    clayRadius: {value:0}
  };
  // Sample a disk around each visible surface. Bent folds and overlapping
  // surfaces block light; a flat plane and the empty background do not.
  const contactShader = `
    #include <packing>
    uniform sampler2D clayDepth;
    uniform vec2 clayDepthSize, clayProjectionScale;
    uniform vec4 clayViewport;
    uniform mat4 clayInverseProjection;
    uniform float clayRadius;
    float clayBlocker(vec2 uv, vec3 surface, vec3 n, float radius) {
      if (any(lessThan(uv,vec2(0.0))) || any(greaterThanEqual(uv,vec2(1.0)))) return 0.0;
      uv = (floor(uv * clayDepthSize) + 0.5) / clayDepthSize;
      float d = unpackRGBAToDepth(texture2D(clayDepth, uv));
      if (d >= 1.0) return 0.0;
      vec4 p = clayInverseProjection * vec4(uv * 2.0 - 1.0, d * 2.0 - 1.0, 1.0);
      vec3 delta = p.xyz / p.w - surface;
      float dist = length(delta);
      float height = max(0.0, dot(delta, n) - 0.012 * radius);
      return max(0.0, height / max(dist, 0.001 * radius) - 0.10)
           * (1.0 - smoothstep(0.35 * radius, 1.3 * radius, dist));
    }
    float clayContact(vec3 surface, vec3 n) {
      if (clayRadius <= 0.0) return 1.0;
      vec2 uv = (gl_FragCoord.xy - clayViewport.xy) / clayViewport.zw;
      float clipW = isOrthographic ? 1.0 : max(0.0001, -surface.z);
      float radius = min(clayRadius, 0.09 * clipW / clayProjectionScale.y);
      vec2 stepUV = 0.5 * radius * clayProjectionScale / clipW;
      float blocked = 0.0;
      // Rotate the spiral per pixel so a bead or thin strand has a soft penumbra.
      float phase = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(.06711056,.00583715))));
      float angle = 6.2831853 * phase;
      vec2 direction = vec2(cos(angle), sin(angle));
      for (int i = 0; i < 32; i++) {
        float fraction = (float(i) + 0.5) / 32.0;
        blocked += clayBlocker(uv + stepUV * direction * fraction, surface, n, radius);
        direction = mat2(-0.737369,0.675490,-0.675490,-0.737369) * direction;
      }
      return exp(-3.1 * blocked / 32.0);
    }`;

  function depthFor(source) {
    if (Array.isArray(source)) return source.map(depthFor);
    if (!source.visible) return source;
    if (!depthBySource.has(source)) {
      depthBySource.set(source, new THREE.MeshDepthMaterial({
        depthPacking:THREE.RGBADepthPacking, side:THREE.DoubleSide, skinning:true,
        morphTargets:true, alphaTest:source.alphaTest || 0,
        map:source.alphaTest ? source.map : null, alphaMap:source.alphaMap || null
      }));
    }
    return depthBySource.get(source);
  }
  function captureClayDepth(originals) {
    renderer.getCurrentViewport(contact.clayViewport.value);
    const viewport = contact.clayViewport.value;
    const scale = Math.min(1, 1400 / Math.max(1, viewport.z, viewport.w));
    const width = Math.max(1, Math.round(viewport.z * scale));
    const height = Math.max(1, Math.round(viewport.w * scale));
    if (!depthTarget) {
      depthTarget = new THREE.WebGLRenderTarget(width, height, {
        minFilter:THREE.NearestFilter, magFilter:THREE.NearestFilter, stencilBuffer:false
      });
      contact.clayDepth.value = depthTarget.texture;
    } else depthTarget.setSize(width, height);
    contact.clayDepthSize.value.set(width, height);
    contact.clayInverseProjection.value.copy(camera.projectionMatrixInverse);
    contact.clayProjectionScale.value.set(camera.projectionMatrix.elements[0], camera.projectionMatrix.elements[5]);
    contact.clayRadius.value = span * .026;
    const previous = renderer.getRenderTarget(), alpha = renderer.getClearAlpha();
    const autoClear = renderer.autoClear;
    renderer.getClearColor(clearColor);
    try {
      meshList.forEach((mesh, i) => {mesh.material = depthFor(originals[i]);});
      renderer.autoClear = true;
      renderer.setRenderTarget(depthTarget);
      renderer.setClearColor(0xffffff, 1);
      // The depth pass renders a Group, so update edits and animated transforms as
      // the renderer normally does for a Scene before reading their world matrices.
      if (scene.autoUpdate) scene.updateMatrixWorld();
      renderer.render(model, camera);
    } finally {
      renderer.setRenderTarget(previous);
      renderer.setClearColor(clearColor, alpha);
      renderer.autoClear = autoClear;
    }
  }
  // A matte studio sphere, lit from upper left in view space.
  function studioMatcap() {
    const size = 192, data = new Uint8Array(size * size * 4);
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        let nx = 2*(x+.5)/size-1, ny = 2*(y+.5)/size-1;
        const radius = Math.max(1,Math.hypot(nx,ny));
        nx /= radius; ny /= radius;
        const nz = Math.sqrt(Math.max(0,1-nx*nx-ny*ny));
        const key = Math.max(0,(-.48*nx+.67*ny+.56*nz+.12)/1.12);
        const fill = Math.max(0,.80*nx+.16*ny+.45*nz);
        const rim = Math.pow(1-nz,3)*Math.max(0,.8*ny+.35);
        const gray = Math.round(255*Math.min(.98,.23+.62*key+.13*fill+.09*nz+.12*rim));
        const offset = (y*size+x)*4;
        data[offset] = data[offset+1] = data[offset+2] = gray;
        data[offset+3] = 255;
      }
    }
    const texture = new THREE.DataTexture(data,size,size);
    texture.encoding = THREE.sRGBEncoding;
    texture.minFilter = texture.magFilter = THREE.LinearFilter;
    texture.needsUpdate = true;
    return texture;
  }
  const studioMap = studioMatcap();
  function clayFor(source) {
    if (Array.isArray(source)) return source.map(clayFor);
    if (!source.visible) return source;
    if (!clayBySource.has(source)) {
      const clay = new THREE.MeshMatcapMaterial({
        matcap:studioMap, normalMap:source.normalMap || null, side:THREE.DoubleSide,
        skinning:true, morphTargets:true, morphNormals:true, toneMapped:false
      });
      // Clay emphasizes the modeled folds while keeping fine textile relief subdued.
      if (source.normalScale) clay.normalScale.copy(source.normalScale).multiplyScalar(.20);
      if (source.normalMapType !== undefined) clay.normalMapType=source.normalMapType;
      // Preserve cut-outs such as hair cards without tinting the clay with the base map.
      if (source.alphaTest > 0) {
        clay.alphaTest=source.alphaTest; clay.alphaMap=source.alphaMap || null;
        if (source.map) {
          clay.map=source.map;
        }
      }
      clay.onBeforeCompile = shader => {
        Object.assign(shader.uniforms, contact);
        shader.fragmentShader = shader.fragmentShader
          .replace('#include <common>', '#include <common>\n' + contactShader)
          .replace('vec4( outgoingLight, diffuseColor.a )',
            'vec4( outgoingLight * clayContact(-vViewPosition, normal), diffuseColor.a )');
        if (clay.map) shader.fragmentShader = shader.fragmentShader.replace('#include <map_fragment>',
          '#ifdef USE_MAP\n diffuseColor.a *= texture2D(map, vUv).a;\n #endif');
      };
      clayBySource.set(source,clay);
    }
    return clayBySource.get(source);
  }
  // GL wireframe traverses the original triangle index. Use a gentler line where several
  // triangles project onto a single pixel, then strengthen it as the user moves closer.
  const wireInk = [.20,.43,.83].map(opacity=>new THREE.MeshBasicMaterial({
    color:0x101513, wireframe:true, transparent:true, opacity, depthTest:true, depthWrite:false,
    skinning:true, morphTargets:true, toneMapped:false
  }));
  const center = new THREE.Vector3(), viewRect = new THREE.Vector4();
  function inkFor(mesh) {
    const geo=mesh.geometry;
    if (!geo.boundingSphere) geo.computeBoundingSphere();
    center.copy(geo.boundingSphere.center).applyMatrix4(mesh.matrixWorld).applyMatrix4(camera.matrixWorldInverse);
    const radius=geo.boundingSphere.radius*mesh.matrixWorld.getMaxScaleOnAxis();
    const pixels=viewRect.w*renderer.getPixelRatio()*Math.abs(camera.projectionMatrix.elements[5]);
    const diameter=radius*pixels/(camera.isOrthographicCamera?1:Math.max(camera.near,-center.z));
    const triangles=(geo.index || geo.attributes.position).count/3;
    const spacing=diameter/Math.sqrt(Math.max(1,triangles));
    return wireInk[spacing<1.3?0:spacing<3.2?1:2];
  }
  const dark = new THREE.Color(0x18191c);
  const evidenceScene = new THREE.Scene();
  evidenceScene.add(new THREE.HemisphereLight(0xffffff, 0x8e929b, 1.12));
  const sun = new THREE.DirectionalLight(0xffffff, .85);
  sun.position.set(-3,5,4);
  evidenceScene.add(sun);
  let kind = 'textured', extra = null, generation = 0, ready = false;
  const cache = new Map();
  let views = [];
  function triangleCount(root) {
    let count = 0;
    root?.traverse(obj => {
      if (!obj.isMesh) return;
      const geometry = obj.geometry;
      const elements = geometry.index || geometry.attributes.position;
      if (elements) count += Math.floor(elements.count / 3) * (obj.isInstancedMesh ? obj.count : 1);
    });
    return count;
  }

  function highlight() {
    for (const b of bar.querySelectorAll('[data-view]')) b.setAttribute('aria-pressed', String(b.dataset.view === kind));
    panel.dataset.displayMode = kind;
    const selected = choices.querySelector('[aria-pressed="true"]');
    evidenceLabel.textContent = selected ? selected.textContent : '几何证据';
    evidenceLabel.setAttribute('aria-label', selected ? '几何证据，当前显示' + selected.textContent : '几何证据');
    evidenceMenu.classList.toggle('active', !!selected);
    const points = kind === 'points';
    const count = points ? cloud?.geometry?.attributes.position?.count : triangleCount(extra || model);
    stats.textContent = count ? count.toLocaleString('zh-CN') + (points ? ' 个点' : ' 三角面') : '';
  }
  function removeExtra() {
    if (extra) evidenceScene.remove(extra);
    extra = null;
  }
  function reset() {
    ++generation;
    ready = false;
    removeExtra();
    for (const result of cache.values()) result.then(dispose, () => {});
    cache.clear();
    for (const clay of clayBySource.values()) clay.dispose();
    clayBySource.clear();
    for (const depth of depthBySource.values()) depth.dispose();
    depthBySource.clear();
    if (depthTarget) depthTarget.dispose();
    depthTarget = null;
    contact.clayDepth.value = null;
    bar.hidden = true;
    evidenceMenu.open = false;
    delete panel.dataset.displayMode;
    bar.removeAttribute('aria-busy');
    kind = 'textured';
  }
  function loaded() {
    ready = true;
    views = [];
    if (model && meshList.length) {
      views.push({mode:'textured', label:'材质'}, {mode:'white', label:'白模'}, {mode:'wire', label:'线框'});
    }
    if (cloud) views.push({mode:'points', label:'点云'});
    for (const v of state.project?.home_showcase?.views || []) {
      if (['native','checked'].includes(v.mode) && /^evidence\/(?:[\w.-]+\/)*[\w.-]+\.glb$/.test(v.asset) && !v.asset.split('/').includes('..')) views.push(v);
    }
    kind = state.layer === 'cloud' ? 'points' : 'textured';
    switches.replaceChildren();
    choices.replaceChildren();
    evidenceMenu.open = false;
    for (const view of views) {
      const isEvidence = !!meshList.length && ['points','native','checked'].includes(view.mode);
      const b = button(view.mode === 'native' ? '原生网格' : view.mode === 'checked' ? '验证网格' : view.label, () => {
        if (isEvidence) {
          evidenceMenu.open = false;
          evidenceLabel.focus();
        }
        return select(view);
      });
      b.type = 'button';
      b.dataset.view = view.mode;
      b.title = view.label + (view.detail ? ' · ' + view.detail : '');
      (isEvidence ? choices : switches).append(b);
    }
    if (choices.childElementCount) switches.append(evidenceMenu);
    highlight();
    bar.hidden = views.length < 2;
  }
  function layerChanged(layer) {
    if (!ready) return;
    ++generation;
    bar.removeAttribute('aria-busy');
    removeExtra();
    kind = layer === 'cloud' ? 'points' : 'textured';
    highlight();
  }
  async function select(view) {
    const serial = ++generation;
    bar.removeAttribute('aria-busy');
    if (view.asset) {
      const key = assetURL(view.asset);
      let result = cache.get(key);
      if (!result) {
        result = loadGLB(key);
        cache.set(key, result);
      }
      bar.setAttribute('aria-busy', 'true');
      let object;
      try { object = await result; }
      catch (error) {
        if (cache.get(key) === result) cache.delete(key);
        if (serial === generation) { bar.removeAttribute('aria-busy'); toast(view.label+'加载失败，点击可重试'); }
        return;
      }
      if (serial !== generation || !ready) return;
      if (!['orbit','fly'].includes(state.mode)) setMode('orbit',{preserveCamera:true});
      if (state.layer !== 'model') setLayer('model');
      removeExtra();
      extra = object;
      evidenceScene.add(extra);
      kind = view.mode;
      bar.removeAttribute('aria-busy');
      clearMark();
    } else {
      const layer = view.mode === 'points' ? 'cloud' : 'model';
      const wasExtra = !!extra;
      removeExtra();
      if (layer !== state.layer) setLayer(layer);
      kind = view.mode;
      if (wasExtra) renderObjects();
    }
    highlight();
    draw();
  }
  function beginEdit(mode) {
    if (['orbit','fly'].includes(mode)) return;
    // Picking or moving always targets the authored model, including after a slow evidence load.
    if (extra || bar.hasAttribute('aria-busy')) {
      layerChanged(state.layer);
      renderObjects();
      requestDraw();
    }
  }
  function render() {
    if (extra) {renderer.render(evidenceScene,camera);return;}
    if (kind === 'points') {
      const original = scene.background;
      scene.background = dark;
      try {renderer.render(scene,camera);} finally {scene.background = original;}
      return;
    }
    if (kind !== 'white' && kind !== 'wire') {renderer.render(scene,camera);return;}
    const originals = meshList.map(mesh => mesh.material);
    const background = scene.background, autoClear = renderer.autoClear, toneMapping = renderer.toneMapping;
    const cameraLayers = camera.layers.mask, masks = [];
    try {
      if (kind === 'white') {
        captureClayDepth(originals);
        renderer.toneMapping = THREE.NoToneMapping;
      } else contact.clayRadius.value = 0;
      scene.background = kind === 'white' ? whiteBackground : studioBackground;
      for (const [i, mesh] of meshList.entries()) {
        mesh.material = clayFor(originals[i]);
        for (const mat of [].concat(mesh.material)) {
          mat.polygonOffset = kind === 'wire';
          mat.polygonOffsetFactor = 1;
          mat.polygonOffsetUnits = 1;
        }
      }
      renderer.render(scene,camera);
      if (kind === 'wire') {
        // Keep the opaque surface's depth buffer; edges on the far side fail the depth test.
        // A null background prevents Three.js from clearing that buffer on the second pass.
        scene.background = null;
        renderer.autoClear = false;
        renderer.getViewport(viewRect);
        for (const [i, mesh] of meshList.entries()) {
          masks.push(mesh.layers.mask);
          // The ink pass uses the same visibility as the surface pass.
          if (originals[i].visible === false) continue;
          if (camera.layers.test(mesh.layers)) mesh.layers.enable(30);
          mesh.material = inkFor(mesh);
        }
        camera.layers.set(30);
        renderer.render(scene,camera);
      }
    } finally {
      meshList.forEach((mesh,i) => {
        mesh.material = originals[i];
        if (i < masks.length) mesh.layers.mask = masks[i];
      });
      camera.layers.mask = cameraLayers;
      scene.background = background;
      renderer.autoClear = autoClear;
      renderer.toneMapping = toneMapping;
    }
  }
  window.poohViewportViews = {reset,loaded,layerChanged,beginEdit,render,get evidence(){return extra;}};
})();
