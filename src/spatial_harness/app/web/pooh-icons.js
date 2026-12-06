/* One stroke icon set for the whole workbench (24px grid, 1.75 stroke, round joins). */
'use strict';
window.poohIcon=(()=>{
 const paths={
  orbit:'<circle cx="12" cy="12" r="2.5"/><ellipse cx="12" cy="12" rx="9.5" ry="4.5" transform="rotate(-25 12 12)"/>',
  fly:'<circle cx="12" cy="12" r="9"/><path d="m15.5 8.5-2.2 4.8-4.8 2.2 2.2-4.8z"/>',
  pick:'<path d="M5 3.5 18.5 10l-5.8 1.9-1.9 5.8z"/><path d="m13 13 5 5"/>',
  rect:'<rect x="3.5" y="5.5" width="17" height="13" rx="1.5" stroke-dasharray="3 2.4"/>',
  lasso:'<path d="M7.5 17.2C5 16 3.5 14 3.5 11.8 3.5 7.8 7.3 4.5 12 4.5s8.5 3 8.5 6.6-3.8 6.4-8.5 6.4c-1.3 0-2.6-.2-3.7-.6"/><circle cx="7.5" cy="18.5" r="1.6"/>',
  box3d:'<path d="M12 3 20 7.5v9L12 21l-8-4.5v-9z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/>',
  move:'<path d="M12 3v18M3 12h18M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3"/>',
  annotate:'<path d="M4 20h4L19.5 8.5l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
  rebuild:'<path d="M20 11.5A8 8 0 0 0 5.3 7M4 12.5A8 8 0 0 0 18.7 17"/><path d="M5 3v4.5h4.5M19 21v-4.5h-4.5"/>',
  fit:'<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
  clear:'<path d="m6 6 12 12M18 6 6 18"/>',
  menu:'<path d="M4 7h16M4 12h16M4 17h16"/>',
  close:'<path d="m6 6 12 12M18 6 6 18"/>',
  file:'<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>',
  chevron:'<path d="m6 9 6 6 6-6"/>',
  spark:'<path d="M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.8 2.8M15.6 15.6l2.8 2.8M18.4 5.6l-2.8 2.8M8.4 15.6l-2.8 2.8"/>'};
 return name=>`<svg class="pooh-icon" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]||paths.spark}</svg>`;
})();
