/* Presentation only: official login lifecycles stay in the provider controllers. */
(function () {
  'use strict';
  const get = id => document.getElementById(id), panel = get('pooh-account-dialog');
  if (!panel) return;
  const keys = ['codex', 'minimax', 'deepseek-harness'];
  const names = { codex: 'Codex', minimax: 'MiniMax', 'deepseek-harness': 'DeepSeek' };
  const statuses = {};
  let selected = 'minimax';

  function status(key, info) {
    if (!keys.includes(key)) return;
    const pending = key === 'codex' ? !!info.login : ['starting', 'waiting'].includes(info.login?.status);
    const value = pending ? ['pending', '等待授权'] : info.checking ? ['checking', '检查中…']
      : info.connected ? ['connected', info.busy ? '任务运行中' : '已连接']
      : info.installed === false ? ['unavailable', '尚未安装']
      : info.available === false ? ['unavailable', '连接不可用'] : ['disconnected', '未连接'];
    statuses[key] = value;
    const tab = get('account-tab-' + key);
    tab.dataset.status = value[0];
    get('account-tab-status-' + key).textContent = value[1];
    if (key === 'codex' || key === selected) {
      const badge = get(key === 'codex' ? 'account-codex-badge' : 'account-agent-badge');
      badge.dataset.status = value[0];
      badge.textContent = value[1];
    }
  }

  function choose(key) {
    if (!keys.includes(key)) return;
    selected = key;
    for (const item of keys) {
      const tab = get('account-tab-' + item);
      tab.setAttribute('aria-selected', String(item === key));
      tab.tabIndex = item === key ? 0 : -1;
    }
    get('account-codex-panel').hidden = key !== 'codex';
    get('account-agent-panel').hidden = key === 'codex';
    if (key === 'codex') {
      window.poohCodexAccount?.refresh();
    } else {
      get('account-agent-panel').setAttribute('aria-labelledby', 'account-tab-' + key);
      get('account-agent-title').textContent = names[key];
      const value = statuses[key] || ['unknown', '账号登录'];
      get('account-agent-badge').dataset.status = value[0];
      get('account-agent-badge').textContent = value[1];
      window.poohAgentAccounts?.show(key);
    }
  }

  for (const [index, key] of keys.entries()) {
    const tab = get('account-tab-' + key);
    tab.onclick = () => choose(key);
    tab.onkeydown = event => {
      let next;
      if (event.key === 'ArrowRight') next = (index + 1) % keys.length;
      if (event.key === 'ArrowLeft') next = (index + keys.length - 1) % keys.length;
      if (event.key === 'Home') next = 0;
      if (event.key === 'End') next = keys.length - 1;
      if (next === undefined) return;
      event.preventDefault();
      choose(keys[next]);
      get('account-tab-' + keys[next]).focus();
    };
  }

  // Mirror the existing Codex picker, keeping its model validation and preference owner.
  const source = get('codex-model'), target = get('account-codex-model');
  function syncModel() {
    target.replaceChildren(...[...source.options].map(option => option.cloneNode(true)));
    target.value = source.value;
    target.disabled = source.disabled;
  }
  new MutationObserver(syncModel).observe(source, {childList: true, subtree: true, attributes: true});
  source.addEventListener('change', syncModel);
  target.onchange = () => {
    source.value = target.value;
    source.dispatchEvent(new Event('change', {bubbles: true}));
  };
  syncModel();

  window.poohAccountPanel = {
    status,
    open(key) {
      const backend = get('backend').value;
      const pending = statuses[selected]?.[0] === 'pending' ? selected : keys.find(item => statuses[item]?.[0] === 'pending');
      if (!panel.open) panel.showModal();
      choose(keys.includes(key) ? key : pending || (keys.includes(backend) ? backend : selected));
    }
  };
})();
