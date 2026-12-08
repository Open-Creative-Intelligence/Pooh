/* Account access stays in the official clients. Only model choices are stored here. */
(function () {
  'use strict';
  const get = id => document.getElementById(id);
  const provider = get('account-agent-provider'), model = get('account-agent-model');
  if (!provider || !model) return;
  const note = get('account-agent-status'), check = get('account-agent-check'), use = get('account-agent-use');
  const panel = get('pooh-account-dialog'), start = get('account-agent-start'), cancel = get('account-agent-cancel');
  const region = get('account-agent-region'), auth = get('account-agent-authorization'), link = get('account-agent-link');
  let timer;
  let reconnect = false;
  const choices = {}, requests = {}, versions = {};
  const specs = {
    minimax: { login: 'mcode login', url: 'https://github.com/MiniMax-AI/minimax-code' },
    'deepseek-harness': { login: 'dsh web', url: 'https://github.com/deepseek-ai/deepseek-harness' }
  };
  for (const key of Object.keys(specs)) {
    try { choices[key] = localStorage.getItem('pooh-agent-model-' + key) || ''; } catch {}
  }
  function render() {
    const key = provider.value, info = state.agents?.[key] || {};
    const pending = ['starting', 'waiting'].includes(info.login?.status);
    get('account-agent-signin').hidden = key !== 'minimax' || (info.connected && !pending && !reconnect);
    get('account-agent-manual').hidden = key !== 'deepseek-harness';
    get('account-agent-relogin').hidden = key !== 'minimax' || !info.connected || pending;
    get('account-agent-model-field').hidden = !info.connected && !(info.models || []).length;
    get('account-agent-login').textContent = key === 'minimax' && region.value === 'global' ? 'mcode login --region global' : specs[key].login;
    get('account-agent-docs').href = specs[key].url;
    note.textContent = info.connected && !pending ? '账号已连接，选择一个模型开始创作。' : info.message || (key === 'minimax'
      ? '连接你的 MiniMax 账号，无需填写 API Key。' : '连接 DeepSeek 官方客户端，使用你的账号模型。');
    use.textContent = key === 'minimax' ? '使用 MiniMax' : '使用 DeepSeek';
    use.hidden = !info.connected;
    start.hidden = pending;
    start.disabled = !!requests[key] || pending || info.busy || info.installed === false;
    cancel.hidden = !pending;
    cancel.disabled = !!requests[key];
    region.disabled = !!requests[key] || pending || info.busy;
    if (pending && info.login.region) region.value = info.login.region;
    clearAuthorization();
    if (panel.open && !get('account-agent-panel').hidden && key === 'minimax' && info.login?.status === 'waiting') {
      try {
        const url = new URL(info.login.verification_url);
        if (url.protocol === 'https:' && ['account.minimax.cn', 'account.minimax.io'].includes(url.host)
            && url.pathname === '/oauth-authorize' && !url.username && !url.password && !url.hash) {
          link.href = url.href;
          get('account-agent-code').textContent = info.login.user_code;
          auth.hidden = false;
        }
      } catch {}
    }
    model.replaceChildren(...(info.models || []).map(row => {
      const option = new Option(row.name, row.id);
      option.dataset.noI18n = '';
      return option;
    }));
    const selected = choices[key] || info.model;
    const available = [...model.options].some(o => o.value === selected);
    if (selected && !available) {
      const unavailable = new Option('原模型不可用，请重新选择', selected);
      unavailable.disabled = true;
      model.append(unavailable);
    }
    if (selected) model.value = selected;
    choices[key] = model.value;
    check.disabled = !!requests[key] || pending;
    model.disabled = !!requests[key] || pending || !info.execution_ready;
    use.disabled = !!requests[key] || pending || !info.execution_ready || !model.value || !available;
    window.poohAccountPanel?.status(key, {...info, checking: !!requests[key]});
  }
  function clearAuthorization() {
    auth.hidden = true;
    link.removeAttribute('href');
    get('account-agent-code').textContent = '';
  }
  function schedule() {
    clearTimeout(timer);
    if (panel.open && ['starting', 'waiting'].includes(state.agents?.[provider.value]?.login?.status))
      timer = setTimeout(() => refresh(provider.value), 2000);
  }
  async function refresh(key, action) {
    if (!specs[key] || requests[key]) return;
    clearTimeout(timer);
    const version = versions[key] = (versions[key] || 0) + 1;
    requests[key] = true;
    render();
    let info;
    try {
      info = await api('/api/agents/' + key + '/connection' + (action ? '/' + action : ''),
        action ? { method: 'POST', body: JSON.stringify(action === 'login' ? { region: region.value } : {}) } : {});
    } catch (error) {
      info = { ...state.agents?.[key], connected: false, execution_ready: false, models: [], message: error.message };
    }
    if (versions[key] === version) {
      state.agents ||= {};
      state.agents[key] = info;
    }
    delete requests[key];
    render();
    window.poohRefreshProviderUI?.();
    window.poohChat?.render();
    schedule();
  }
  provider.onchange = () => { reconnect = false; clearTimeout(timer); render(); refresh(provider.value); };
  region.onchange = render;
  start.onclick = () => { reconnect = false; return refresh('minimax', 'login'); };
  get('account-agent-relogin').onclick = () => { reconnect = true; render(); region.focus(); };
  cancel.onclick = () => refresh('minimax', 'cancel');
  panel.addEventListener('close', () => { clearTimeout(timer); clearAuthorization(); });
  check.onclick = () => refresh(provider.value);
  model.onchange = () => {
    choices[provider.value] = model.value;
    try { localStorage.setItem('pooh-agent-model-' + provider.value, model.value); } catch {}
    render();
  };
  use.onclick = () => {
    if (use.disabled) return;
    choices[provider.value] = model.value;
    get('backend').value = provider.value;
    try { localStorage.setItem('pooh-execution-backend', provider.value); } catch {}
    window.poohRefreshProviderUI?.();
    window.poohChat?.render();
    get('pooh-account-dialog').close();
    get('instruction').focus();
  };
  window.poohAgentAccounts = {
    refresh,
    show(key) {
      if (!specs[key]) return;
      if (provider.value !== key) reconnect = false;
      provider.value = key;
      render();
      return refresh(key);
    },
    selection() {
      const key = get('backend').value;
      return specs[key] && choices[key] ? { agent_model: choices[key] } : {};
    },
    open(key) {
      if (window.poohAccountPanel) return window.poohAccountPanel.open(key || provider.value);
      if (specs[key]) provider.value = key;
      render();
      const dialog = get('pooh-account-dialog');
      if (!dialog.open) dialog.showModal();
      refresh(provider.value);
    }
  };
  render();
})();
