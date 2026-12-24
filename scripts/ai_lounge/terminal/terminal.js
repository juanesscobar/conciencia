/* Terminal player: types commands and streams REAL CLI output from /run. */
const screenEl = document.getElementById('screen');
const PROMPT = [
  { cls: 'prompt-user', text: '(.venv) ' },
  { cls: 'prompt-path', text: 'PS C:\\Users\\juane\\mission-control\\backend' },
  { cls: 'prompt-char', text: '> ' },
];

function mk(tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined) el.textContent = text;
  return el;
}

function promptLine() {
  const line = mk('div', 'line');
  for (const p of PROMPT) line.appendChild(mk('span', p.cls, p.text));
  const cmd = mk('span', 'cmd', '');
  line.appendChild(cmd);
  const cur = mk('span', 'cursor');
  line.appendChild(cur);
  screenEl.appendChild(line);
  return { line, cmd, cur };
}

function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

async function typeCmd(cmdSpan, text, typeMs) {
  if (!typeMs) { cmdSpan.textContent = text; return; }
  for (let i = 0; i < text.length; i++) {
    cmdSpan.textContent += text[i];
    await sleep(typeMs);
  }
}

async function runOne(command, opts) {
  const display = command;
  const args = command.trim().split(/\s+/);
  if (args[0] === 'conciencia') args.shift();
  const { line, cmd, cur } = promptLine();
  await typeCmd(cmd, display, opts.typeMs ?? 30);
  await sleep(opts.afterType ?? 220);
  cur.style.display = 'none';

  const out = mk('pre', 'out', '');
  out.style.margin = '0';
  out.style.font = 'inherit';
  screenEl.appendChild(out);

  const res = await fetch('/run', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ args, cols: 118 }),
  });
  const reader = res.body.getReader();
  const dec = new TextDecoder('utf-8');
  let acc = '';
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    acc += dec.decode(value, { stream: true });
    out.textContent = acc;
  }
  acc += dec.decode();
  out.textContent = acc.replace(/\s+$/, '') + '\n';
  screenEl.appendChild(mk('div', 'line', ''));
  await sleep(opts.between ?? 500);
  return acc;
}

async function runSequence(commands, opts = {}) {
  for (const item of commands) {
    const command = typeof item === 'string' ? item : item.cmd;
    await runOne(command, opts);
    if (item && item.pause) await sleep(item.pause);
  }
  if (opts.endPrompt) {
    promptLine();
  }
}

window.runSequence = runSequence;
window.runOne = runOne;

const SCRIPTS = {
  overview: ['conciencia'],
  orchestration: ['conciencia mission list', 'conciencia mission inspect M-866d39c1'],
  governance: ['conciencia approvals', 'conciencia runtime list'],
  operations: ['conciencia status', 'conciencia economics summary'],
};

window.SCRIPTS = SCRIPTS;

(async () => {
  const name = new URLSearchParams(location.search).get('s');
  if (name && SCRIPTS[name]) {
    await runSequence(SCRIPTS[name], { typeMs: 0, afterType: 60, between: 120, endPrompt: true });
    window.__done = true;
  }
})();
