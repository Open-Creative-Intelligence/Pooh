/* Session-aware requests shared by the scene console and its batch review page. */
(function (root) {
  async function request(session, path, options = {}) {
    const headers = typeof options.body === 'string' ? {'Content-Type': 'application/json'} : {};
    const send = () => fetch(path, {...options, headers: {...headers, ...options.headers, 'x-workbench-token': session.token}});
    let response = await send();
    if (response.status === 403) {
      const error = await response.clone().json().catch(() => ({}));
      if (error.error === '请从本地工作台提交操作') {
        const boot = await fetch('/api/bootstrap', {cache: 'no-store'});
        if (boot.ok) {
          const fresh = await boot.json();
          if (fresh.token) {
            session.token = fresh.token;
            response = await send();
          }
        }
      }
    }
    return response;
  }
  root.SpatialWorkbenchHTTP = {request};
})(window);
