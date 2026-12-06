/* Read-only results attached to a published project. */
(() => {
  const panel = document.getElementById('published-files');
  const list = document.getElementById('published-file-list');
  function refresh(project) {
    list.replaceChildren();
    panel.hidden = true;
    panel.open = false;
    if (!project || !Array.isArray(project.published_files)) return;
    for (const item of project.published_files) {
      if (typeof item?.path !== 'string' || !item.label) continue;
      const parts = item.path.split('/');
      if (!['work', 'evidence'].includes(parts[0]) ||
          parts.some(part => !part || part === '.' || part === '..')) continue;
      const link = document.createElement('a');
      const path = parts.map(encodeURIComponent).join('/');
      link.href = '/api/projects/' + encodeURIComponent(project.id) + '/files/' + path;
      link.textContent = item.label;
      if (item.download) {
        link.search = 'download=1';
        link.download = parts.at(-1);
      } else {
        link.target = '_blank';
        link.rel = 'noopener';
      }
      list.append(link);
    }
    panel.hidden = !list.childElementCount;
  }
  window.poohProjectFiles = {refresh};
  refresh(typeof state === 'undefined' ? null : state.project);
})();
