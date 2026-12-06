'use strict';

function batchJob(detail, id) {
  return detail?.jobs.find(job => job.id === id);
}

function candidatePin(job) {
  return {id: job.id, base_version: job.base_version, candidate_digest: job.candidate_digest || ''};
}

function sameCandidate(job, pin) {
  return job && job.id === pin.id && job.base_version === pin.base_version &&
    (job.candidate_digest || '') === pin.candidate_digest;
}

function candidateStatus(detail, version) {
  if (!detail) return '状态读取失败';
  const job = batchJob(detail, version.id);
  if (!job) return '候选已不可用';
  if (version.candidate_digest && version.candidate_digest !== job.candidate_digest) return '候选文件已变化';
  if (job.status === 'accepted') return '已采用';
  if (job.status === 'continued') return '已有下一轮';
  if (detail.project.archived) return '项目已归档';
  if (job.status !== 'review') return ({rejected: '已舍弃', interrupted: '已中断', failed: '生成失败'})[job.status] || '当前不可采用';
  if (job.base_version !== detail.project.version) return '项目已有新版本';
  if (job.motion_repair_only) return '需先继续纠正';
  if (job.scope_validation?.status === 'failed') return '修改范围检查未通过';
  if (!job.candidate) return '未找到候选场景';
  if (detail.jobs.some(item => ['queued', 'running'].includes(item.status))) return '项目正在运行';
  return '待采用';
}

async function adoptCandidate(pin, read, post) {
  const detail = await read();
  const job = batchJob(detail, pin.id);
  if (!sameCandidate(job, pin)) throw new Error('候选已变化，请刷新后重新勾选。');
  if (job.status === 'accepted') return;
  const status = candidateStatus(detail, pin);
  if (status !== '待采用') throw new Error(status);
  try {
    const result = await post(pin.id);
    if (result.id !== pin.id || result.status !== 'accepted') throw new Error('尚未确认采用结果');
  } catch (error) {
    // A response can be lost after the server has already checkpointed the project.
    const latest = await read().catch(() => null);
    const after = batchJob(latest, pin.id);
    if (!sameCandidate(after, pin) || after.status !== 'accepted') throw error;
  }
}

export {candidatePin, candidateStatus, adoptCandidate};

if (typeof document !== 'undefined') {
  const el = id => document.getElementById(id);
  const session = {token: ''};
  const batch = new URLSearchParams(location.search).get('batch');
  const selected = new Map();
  let rows = [], active, locked = false, previewKey = '';
  const node = (tag, text, cls) => {
    const element = document.createElement(tag);
    if (text) element.textContent = text;
    if (cls) element.className = cls;
    return element;
  };
  async function api(path, options = {}) {
    const response = await window.SpatialWorkbenchHTTP.request(session, path, {cache: 'no-store', ...options});
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.error || '请求失败（HTTP ' + response.status + '）');
    }
    return response.json();
  }
  const projectPath = row => '/api/projects/' + encodeURIComponent(row.project);
  const chosen = row => row.versions.find(v => v.id === row.choice);
  const eligible = row => !!chosen(row) && candidateStatus(row.detail, chosen(row)) === '待采用';
  const pinned = row => candidatePin(batchJob(row.detail, row.choice));
  async function readProject(row) {
    const detail = await api(projectPath(row));
    row.detail = detail;
    return detail;
  }
  function mediaUrl(path) {
    if (!batch || !path || !/^[\w.-]+(?:\/[\w.-]+)*$/.test(path) || path.split('/').some(p => p === '..' || p === '.')) return '';
    return '/' + batch + '/' + path;
  }
  function updateControls() {
    const items = rows.filter(eligible);
    el('total').textContent = rows.length + ' 个项目 · ' + items.length + ' 项可采用';
    el('count').textContent = '已选 ' + selected.size + ' 项';
    el('adopt').disabled = locked || !selected.size;
    el('refresh').disabled = locked;
    el('all').disabled = locked || !items.length;
    el('all').checked = !!items.length && items.every(r => selected.has(r.project));
    el('all').indeterminate = selected.size > 0 && !el('all').checked;
    el('variant').disabled = locked || !active || active.versions.length < 2;
  }
  function toggle(row, checked) {
    if (checked && eligible(row)) selected.set(row.project, pinned(row));
    else selected.delete(row.project);
  }
  function renderRows() {
    const list = el('projects'), scroll = list.scrollTop;
    list.replaceChildren();
    for (const row of rows) {
      const item = node('li', '', 'project' + (row === active ? ' active' : ''));
      const check = node('input');
      check.type = 'checkbox';
      check.checked = selected.has(row.project);
      check.disabled = locked || !eligible(row);
      check.setAttribute('aria-label', '勾选《' + row.title + '》');
      check.onchange = () => {toggle(row, check.checked); updateControls();};
      const body = node('div'), pick = node('button', row.title, 'pick');
      pick.type = 'button';
      pick.setAttribute('aria-pressed', String(row === active));
      pick.onclick = () => {
        active = row;
        for (const li of list.children) {
          li.classList.toggle('active', li === item);
          li.querySelector('.pick').setAttribute('aria-pressed', String(li === item));
        }
        showPreview();
        updateControls();
      };
      const v = chosen(row);
      body.append(pick, node('div', v ? v.label + ' · ' + candidateStatus(row.detail, v) : '状态读取失败', 'detail'));
      if (row.issue) body.append(node('div', row.issue, 'issue'));
      item.append(check, body);
      list.append(item);
    }
    list.scrollTop = scroll;
    updateControls();
  }
  function showPreview() {
    const row = active, v = row && chosen(row), job = v && batchJob(row.detail, v.id);
    el('preview-title').textContent = row?.title || '候选预览';
    el('variant').replaceChildren();
    for (const option of row?.versions || []) {
      el('variant').add(new Option(option.label + ' · ' + option.id.slice(0, 8), option.id));
    }
    if (v) el('variant').value = v.id;
    const link = el('open-project');
    link.hidden = !row?.detail;
    if (!link.hidden) {
      const query = new URLSearchParams({project: row.project});
      const exact = job?.status === 'review' && job.candidate && job.base_version === row.detail.project.version;
      if (exact) query.set('candidate', job.id);
      link.href = '/?' + query;
      link.textContent = exact ? '打开此版三维场景 ↗' : '打开项目 ↗';
    }
    const matched = job && (!v.candidate_digest || job.candidate_digest === v.candidate_digest);
    const movie = matched && mediaUrl(v.media);
    const sheet = matched && mediaUrl(v.sheet);
    const image = matched && !movie && job.candidate && projectPath(row) + '/files/jobs/' + encodeURIComponent(job.id) + '/branch/work/scene.png';
    el('review-note').textContent = matched ? v.note || '' : '';
    el('evidence').hidden = !sheet;
    if (sheet) el('evidence').href = sheet;
    el('media-label').textContent = movie ? '左为原片，右为白模 · ' + v.camera + ' · ' + v.frames + ' 帧' : (image ? '该候选保存的预览图' : '');
    const key = [row?.project, v?.id, movie, image].join('|');
    if (previewKey === key) return;
    previewKey = key;
    const video = el('movie'), still = el('still'), empty = el('no-preview');
    video.pause();
    video.removeAttribute('src');
    video.load();
    still.removeAttribute('src');
    video.hidden = !movie;
    still.hidden = !image;
    empty.hidden = !!(movie || image);
    empty.textContent = row ? '此版本的对照暂不可用' : '选择项目查看候选';
    if (movie) video.src = movie;
    if (image) still.src = image;
  }
  function previewError(event) {
    if (event.currentTarget.hidden || !event.currentTarget.hasAttribute('src')) return;
    event.currentTarget.hidden = true;
    el('no-preview').hidden = false;
    el('no-preview').textContent = '此候选的预览未能加载';
  }
  el('movie').onerror = el('still').onerror = previewError;
  el('variant').onchange = () => {
    selected.delete(active.project);
    active.choice = el('variant').value;
    active.issue = '';
    renderRows();
    showPreview();
  };
  el('all').onchange = () => {
    const checked = el('all').checked;
    for (const row of rows) toggle(row, checked);
    renderRows();
  };
  async function refresh() {
    if (locked) return;
    locked = true;
    renderRows();
    el('notice').textContent = '正在读取项目…';
    try {
      const boot = await api('/api/bootstrap');
      session.token = boot.token;
      let projects;
      if (batch !== null) {
        if (!/^[a-z0-9-]+$/.test(batch)) throw new Error('复查清单地址无效');
        const manifest = await api('/' + batch + '/candidates.json');
        if (!Array.isArray(manifest.projects) || !manifest.projects.length ||
            new Set(manifest.projects.map(p => p.project)).size !== manifest.projects.length ||
            manifest.projects.some(p => !p.project || !p.versions?.some(v => v.id === p.preferred))) throw new Error('复查清单不完整');
        projects = manifest.projects;
        el('collection').textContent = manifest.title;
        el('gallery').href = '/' + batch + '/';
        el('gallery').hidden = false;
      } else {
        projects = boot.projects.map(p => ({project: p.id, title: p.title}));
        el('collection').textContent = '工作台待审候选';
      }
      const prior = new Map(rows.map(row => [row.project, row.choice]));
      const next = projects.map(p => ({...p, versions: p.versions || [], detail: null, issue: ''}));
      let cursor = 0;
      async function worker() {
        while (cursor < next.length) {
          const row = next[cursor++];
          try {
            const detail = await readProject(row);
            if (!batch) row.versions = detail.jobs.filter(j => j.status === 'review').map(j => ({id: j.id, label: '待审候选'}));
          } catch (error) { row.issue = error.message; }
          row.choice = row.versions.find(v => v.id === prior.get(row.project))?.id || row.preferred || row.versions[0]?.id;
        }
      }
      await Promise.all(Array.from({length: Math.min(next.length, 4)}, worker));
      rows = next.filter(row => batch || row.versions.length || row.issue);
      for (const [id, pin] of selected) {
        const row = rows.find(r => r.project === id);
        if (!row || !eligible(row) || !sameCandidate(batchJob(row.detail, row.choice), pin)) selected.delete(id);
      }
      active = rows.find(r => r.project === active?.project) || rows[0];
      const failures = rows.filter(r => !r.detail).length;
      el('notice').textContent = failures ? failures + ' 个项目读取失败，可以刷新重试。' :
        (rows.length ? '点片名看对照，勾选要采用的版本。' : '当前没有待审候选。');
    } catch (error) {
      rows = []; active = null; selected.clear();
      el('notice').textContent = '读取失败：' + error.message + '。';
      if (batch !== null) {
        const all = node('a', '查看工作台全部待审候选'); all.href = '/batch-review.html';
        el('notice').append(' ', all);
      }
    } finally {
      locked = false;
      renderRows();
      showPreview();
    }
  }
  el('refresh').onclick = refresh;
  el('adopt').onclick = async () => {
    if (locked || !selected.size) return;
    const choices = [...selected];
    let done = 0;
    locked = true;
    renderRows();
    try {
      for (const [index, [pid, pin]] of choices.entries()) {
        const row = rows.find(r => r.project === pid);
        el('notice').textContent = '正在采用 ' + (index + 1) + ' / ' + choices.length + ' · ' + row.title;
        row.issue = '';
        try {
          await adoptCandidate(pin, () => readProject(row), id => api(projectPath(row) + '/jobs/' + encodeURIComponent(id),
            {method: 'POST', body: JSON.stringify({action: 'accept'})}));
          done++;
          selected.delete(pid);
          await readProject(row).catch(() => {row.detail = null; row.issue = '已采用，刷新可更新项目状态。';});
        } catch (error) {
          row.issue = error.message;
          if (!eligible(row) || !sameCandidate(batchJob(row.detail, row.choice), pin)) selected.delete(pid);
        }
        renderRows();
        if (active === row) showPreview();
      }
      el('notice').textContent = '已采用 ' + done + ' 项' + (choices.length > done ?
        '，' + (choices.length - done) + ' 项需要处理。请查看对应项目的提示。' : '。');
    } finally {
      locked = false;
      renderRows();
    }
  };
  refresh();
}
