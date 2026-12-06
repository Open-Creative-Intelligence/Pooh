// Run the import window's video prompt and feedback builder for a fresh white-model
// project. The small page adapter supplies form state only. All text comes from web/.
import fs from 'node:fs';
import vm from 'node:vm';

const web = new URL('../src/spatial_harness/app/web/', import.meta.url);
const source = name => fs.readFileSync(new URL(name, web), 'utf8');
const {mode, message} = JSON.parse(fs.readFileSync(0, 'utf8'));
if (!['4d', 'static'].includes(mode) || typeof message !== 'string' || !message) {
  throw Error('Expected a video mode and a completed perception message');
}
const controls = new Map();
function control(id) {
  if (!controls.has(id)) controls.set(id, {value: '', prepend() {}});
  return controls.get(id);
}
// preparePrompt checks for a selected source frame before composing the text.
// The HTTP runner independently attaches the real project's reference IDs.
control('video-select').value = 'video';
const context = vm.createContext({
  window: {}, $: control, document: {createElement: () => ({setAttribute() {}})},
  state: {project: {references: [{source_video: {id: 'video'}}]}},
  setHistoryOpen() {}, renderReferences() {}, currentReferenceCrop: () => null,
  cameraRecord: () => ({}), screenshot: () => null,
  toast: message => { throw Error(message); },
});
function loadPage(name) {
  vm.runInContext(source(name), context, {filename: name});
}
// Load the pure modeling-detail exports without mounting the optional settings UI.
const detail = {module: {exports: {}}};
vm.runInNewContext(source('modeling-detail.js'), detail);
context.window.poohModelDetail = {
  ...detail.module.exports, selection: () => null, target: () => 'white_model',
};
loadPage('gpu-enhance.js');
loadPage('video-generation.js');

// app.js also boots a WebGL viewer. Load its complete import/feedback functions
// without starting the viewer or performing the final network submission.
const app = source('app.js');
const start = app.search(/\blet\s+pendingRequestLabel\s*=/);
const boundary = app.slice(Math.max(0, start)).search(/\bfunction\s+showSavedReferenceCrop\s*\(/);
const end = boundary < 0 ? -1 : start + boundary;
if (start < 0 || end < 0) throw Error('Cannot locate the page feedback builder in app.js');
vm.runInContext(app.slice(start, end), context, {filename: 'app.js'});
context.submitSceneFeedback = context.buildFeedbackEvidence;
const payload = await context.window.poohVideoTools.prompt(
  {state: 'done', message}, mode === '4d' ? 'dynamic' : 'static'
);
if (!payload?.instruction || !payload.request) throw Error('Page produced no video request');
process.stdout.write(JSON.stringify({instruction: payload.instruction, request: payload.request}));
