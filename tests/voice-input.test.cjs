const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const vm = require('node:vm');
const sandbox = {module:{exports:{}}};
vm.runInNewContext(readFileSync(join(__dirname, '../src/spatial_harness/app/web/voice-input.js'), 'utf8'), sandbox);
const {controller, insert} = sandbox.module.exports;

const english = insert('move camera', 4, 4, 'the', 'en-US');
assert.equal(english.value, 'move the camera');
assert.equal(english.cursor, 8);
assert.equal(insert('跟到门口', 1, 1, '着演员', 'zh-CN').value, '跟着演员到门口');
assert.equal(insert('near door', 4, 4, 'camera', 'en-US', 12).value, 'near ca door');

const streams = [];
const voice = controller(() => {
  const stream = {start(){this.started = true;}, stop(){this.stopped = true;}, abort(){this.aborted = true;}};
  streams.push(stream);
  return stream;
});
let context = 'first', draft = 'move', phase, error, writes = 0;
const target = {
  context: () => context,
  read: () => ({value:draft,start:draft.length,end:draft.length}),
  write: value => {draft = value.value; writes++;},
  update: (next, message) => {phase = next; error = message;},
};
const final = text => Object.assign([{transcript:text}], {isFinal:true});
voice.toggle(target, 'en-US');
assert.equal(phase, 'listening');
let stream = streams.at(-1);
assert.equal(stream.lang, 'en-US');
stream.onresult({resultIndex:0, results:[final('closer')]});
assert.equal(writes, 0);
draft += ' slowly';
voice.toggle(target, 'en-US');
assert.equal(phase, 'stopping');
assert.equal(stream.stopped, true);
stream.onend();
assert.equal(draft, 'move slowly closer');
assert.equal(writes, 1);

voice.toggle(target, 'zh-CN');
stream = streams.at(-1);
context = 'second';
voice.reconcile();
assert.equal(stream.aborted, true);
stream.onresult({resultIndex:0, results:[final('wrong project')]});
stream.onend();
assert.equal(writes, 1);
voice.toggle(target, 'zh-CN');
stream = streams.at(-1);
stream.onerror({error:'not-allowed'});
assert.equal(error, 'not-allowed');
assert.equal(phase, 'idle');
assert.equal(writes, 1);
console.log('Voice input: draft insertion, explicit stopping, project changes and permission errors passed');

class Element {
  setAttribute(key, value){this[key] = value;}
  before(...children){this.siblings = children;}
  focus(){this.focused = true;}
  setSelectionRange(start, end){this.selectionStart = start; this.selectionEnd = end;}
  dispatchEvent(event){this.events.push(event.type);}
}
class Recognition {
  constructor(){Recognition.latest = this;}
  start(){}
  stop(){}
  abort(){}
}
const window = {
  document:{createElement:() => new Element()},
  SpeechRecognition:Recognition,
  isSecureContext:true,
  addEventListener(){},
  poohI18n:{lang:'zh', t:text=>text},
};
vm.runInNewContext(readFileSync(join(__dirname, '../src/spatial_harness/app/web/voice-input.js'), 'utf8'),
  {window, Event, setInterval, clearInterval});
const input = Object.assign(new Element(), {value:'开场', selectionStart:2, selectionEnd:2, maxLength:50, events:[]});
const send = new Element();
window.poohVoice.attach(input, send, () => 'scene');
const [mic, status] = send.siblings;
assert.equal(mic.type,'button');
mic.onclick();
assert.equal(mic['aria-pressed'],'true');
assert.equal(status.hidden,false);
Recognition.latest.onresult({resultIndex:0,results:[final('拉远相机')]});
mic.onclick();
Recognition.latest.onend();
assert.equal(mic['aria-pressed'],'false');
assert.equal(input.value,'开场拉远相机');
assert.deepEqual(input.events,['input']);
assert.equal(input.focused,true);
