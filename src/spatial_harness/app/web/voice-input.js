'use strict';
(function (root) {
  function insert(draft, start, end, speech, lang, limit = Infinity) {
    const left = draft.slice(0, start), right = draft.slice(end);
    const boundary = (first, second) => {
      const a = first.slice(-1), b = second.slice(0, 1);
      return /[\p{L}\p{N}]/u.test(a) && /[\p{L}\p{N}]/u.test(b)
        && !(lang.startsWith('zh') && /\p{Script=Han}/u.test(a + b)) ? ' ' : '';
    };
    const allowance = Math.max(0, limit - left.length - right.length);
    if (!allowance) return {value: draft, cursor: start};
    const spacing = boundary(left, speech).length + boundary(speech, right).length;
    speech = speech.slice(0, Math.max(0, allowance - spacing));
    if (!speech) return {value: draft, cursor: start};
    const prefix = left + boundary(left, speech) + speech;
    return {value: prefix + boundary(speech, right) + right, cursor: prefix.length};
  }

  function controller(factory) {
    let current = null;
    function finish(session, error, abort = false) {
      if (session !== current) return;
      current = null;
      session.target.update('idle', error);
      if (abort) try { session.recognition.abort(); } catch {}
    }
    function cancel() {
      if (current) finish(current, null, true);
    }
    function reconcile() {
      if (current && current.target.context() !== current.context) cancel();
    }
    function toggle(target, language) {
      if (current?.target === target) {
        const session = current;
        if (session.stopping) return;
        session.stopping = true;
        target.update('stopping');
        try { session.recognition.stop(); }
        catch { finish(session, 'start', true); }
        return;
      }
      cancel();
      const context = target.context();
      if (context == null) return;
      let recognition;
      try { recognition = factory(); }
      catch { target.update('idle', 'start'); return; }
      const session = current = {target, recognition, context, initial: target.read(), parts: [], stopping: false};
      recognition.lang = language;
      recognition.continuous = true;
      recognition.interimResults = false;
      recognition.onresult = event => {
        if (current !== session) return;
        for (let index = event.resultIndex; index < event.results.length; index++) {
          const result = event.results[index];
          if (result.isFinal) session.parts[index] = result[0].transcript.trim();
        }
      };
      recognition.onerror = event => finish(session, event.error || 'start', true);
      recognition.onend = () => {
        if (current !== session) return;
        const speech = session.parts.filter(Boolean).join(language.startsWith('zh') ? '' : ' ');
        if (context !== target.context()) { finish(session); return; }
        finish(session, speech ? null : 'no-speech');
        if (!speech) return;
        const now = target.read();
        const {value, start, end} = session.initial;
        const unchanged = value === now.value;
        target.write(insert(now.value, unchanged ? start : now.value.length,
          unchanged ? end : now.value.length, speech, language, now.limit));
      };
      target.update('listening');
      try { recognition.start(); }
      catch { finish(session, 'start', true); }
    }
    return {toggle, cancel, reconcile};
  }

  if (typeof module !== 'undefined') module.exports = {controller, insert};
  if (!root.document) return;
  const Recognition = root.SpeechRecognition || root.webkitSpeechRecognition;
  const controls = controller(() => new Recognition());
  const tr = text => root.poohI18n?.t(text) ?? text;
  const errors = {
    'not-allowed': '请在浏览器里允许使用麦克风。',
    'service-not-allowed': '浏览器没有启用语音识别服务。',
    'audio-capture': '找不到可用的麦克风。',
    'no-speech': '没有听到语音，请再试一次。',
    'network': '浏览器语音识别暂时不可用。',
    'start': '无法启动语音输入，请重试。',
  };
  function attach(input, before, context) {
    const button = root.document.createElement('button');
    const status = root.document.createElement('span');
    button.type = 'button';
    button.className = 'pooh-voice-button';
    status.className = 'pooh-voice-status';
    status.setAttribute('role', 'status');
    before.before(button, status);
    let phase = 'idle', error = null;
    let watch = null;
    function render() {
      button.textContent = tr(phase === 'idle' ? '语音' : '停止听写');
      button.title = tr(!Recognition ? '此浏览器不支持语音输入。' :
        !root.isSecureContext ? '语音输入需要 HTTPS 或 localhost。' :
        '使用浏览器听写，识别服务可能在线处理音频。');
      button.setAttribute('aria-label', tr(phase === 'idle' ? '开始语音输入' : '停止听写'));
      button.setAttribute('aria-pressed', String(phase !== 'idle'));
      button.disabled = !Recognition || !root.isSecureContext || phase === 'stopping';
      const message = error === 'aborted' ? '' : error ? errors[error] || errors.start :
        phase === 'listening' ? '正在听写…' : phase === 'stopping' ? '正在整理文字…' : '';
      status.textContent = message ? tr(message) : '';
      status.hidden = !message;
    }
    const target = {
      context,
      read: () => ({value: input.value, start: input.selectionStart, end: input.selectionEnd,
        limit: input.maxLength >= 0 ? input.maxLength : Infinity}),
      write({value, cursor}) {
        input.value = value;
        input.focus();
        input.setSelectionRange(cursor, cursor);
        input.dispatchEvent(new Event('input', {bubbles: true}));
      },
      update(next, problem) {
        phase = next;
        error = problem;
        clearInterval(watch);
        watch = phase === 'idle' ? null : setInterval(controls.reconcile, 250);
        render();
      },
    };
    button.onclick = () => controls.toggle(target, root.poohI18n?.lang === 'en' ? 'en-US' : 'zh-CN');
    root.addEventListener('pooh-language', render);
    render();
  }

  root.poohVoice = {attach, cancel: controls.cancel};
  root.addEventListener('pagehide', controls.cancel);
})(typeof window === 'undefined' ? globalThis : window);
