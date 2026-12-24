/** Local PC camera controls, private pairing and independent muted preview. */
import {SPEC, LocalSocket, element, id, presets} from './common.js';

const CLIENT_COMMAND_TIMEOUT = 22000;
const requests = new Map(), hardwareInputs = new Map(), imageInputs = new Map();
let state = {}, socket = null, connected = false, changing = false, hardwareSignature = '', latestRequest = '';
const preview = id('preview');
presets(id('quality'));
for (const [key, definition] of Object.entries(SPEC.display)) {
  const label = element('label', definition.label), input = element('input'), output = element('output');
  input.type = 'range'; input.min = definition.min; input.max = definition.max; input.step = definition.step;
  input.value = definition.default; input.id = 'display-' + key; input.setAttribute('aria-label', definition.label);
  input.oninput = () => { output.textContent = input.value; };
  input.onchange = () => void perform('display', {[key]: Number(input.value)});
  label.append(input, output); id('imageControls').append(label); imageInputs.set(key, {input, output});
}

/** Show feedback without inserting camera-supplied HTML. */
function notice(text, error = false) { id('notice').textContent = text; id('notice').classList.toggle('error', error); }

/** Copy a private URL using a user gesture, with a manual selection fallback. */
async function copy(input) {
  try { await navigator.clipboard.writeText(input.value); notice('Link copied.'); }
  catch { input.focus(); input.select(); notice('Link selected. Press Ctrl+C to copy.'); }
}

/** Wait for one confirmed command result; a timeout never appears as success. */
async function perform(action, settings = {}) {
  if ((changing && action !== 'stop') || !connected) return;
  changing = true; notice('Applying camera setting…'); render();
  const key = crypto.randomUUID();
  latestRequest = key;
  try {
    const result = await new Promise((resolve, reject) => {
      const timer = setTimeout(() => { requests.delete(key); reject(new Error('The phone did not confirm the change.')); }, CLIENT_COMMAND_TIMEOUT);
      requests.set(key, {resolve, reject, timer});
      if (!socket.send({type: 'command', id: key, action, settings})) {
        clearTimeout(timer); requests.delete(key); reject(new Error('Control connection is unavailable.'));
      }
    });
    if (!result.ok) throw new Error(result.error || 'The camera could not apply that setting.');
    if (latestRequest === key) notice('Setting applied.');
  } catch (error) { if (latestRequest === key) notice(error.message, true); }
  finally { changing = requests.size > 0; render(true); }
}

/** Synchronize a field without interrupting a slider drag or an unconfirmed edit. */
function value(input, next, force = false) {
  if (changing || (!force && document.activeElement === input) || next === undefined) return;
  if (input.type === 'checkbox') input.checked = Boolean(next); else input.value = String(next);
}

/** Create only known controls with valid capability ranges supplied by the phone. */
function renderHardware(force = false) {
  const caps = state.capabilities || {}, actual = state.settings || {};
  const signature = JSON.stringify(caps);
  if (signature !== hardwareSignature) {
    hardwareSignature = signature; hardwareInputs.clear(); id('hardware').replaceChildren();
    for (const [key, definition] of Object.entries(SPEC.hardware)) {
      const cap = caps[key];
      if (!cap || typeof cap !== 'object') continue;
      const label = element('label', definition.label), output = element('output');
      let input;
      if (definition.kind === 'number' && Number.isFinite(cap.min) && Number.isFinite(cap.max) && cap.max > cap.min && cap.step > 0) {
        input = element('input'); input.type = 'range';
        input.min = cap.min; input.max = cap.max; input.step = cap.step;
        input.oninput = () => { output.textContent = input.value; };
      } else if (definition.kind === 'mode' && Array.isArray(cap.values)) {
        input = element('select');
        for (const mode of cap.values.filter(item => SPEC.modes.includes(item))) {
          const option = element('option', mode); option.value = mode; input.append(option);
        }
        if (!input.options.length) continue;
      } else if (definition.kind === 'boolean') { input = element('input'); input.type = 'checkbox'; }
      else continue;
      input.id = 'hardware-' + key; input.dataset.setting = key;
      input.setAttribute('aria-label', definition.label);
      input.onchange = () => void perform('hardware', {[key]: input.type === 'checkbox' ? input.checked
        : input.type === 'range' ? Number(input.value) : input.value});
      label.append(input, output); id('hardware').append(label); hardwareInputs.set(key, {input, output});
    }
  }
  for (const [key, {input, output}] of hardwareInputs) {
    value(input, actual[key], force);
    if (!changing && (force || document.activeElement !== input)) output.textContent = actual[key] === undefined ? '' : String(actual[key]);
    const auto = (key === 'focusDistance' && actual.focusMode && actual.focusMode !== 'manual')
      || (key === 'exposureTime' && actual.exposureMode && actual.exposureMode !== 'manual')
      || (key === 'colorTemperature' && actual.whiteBalanceMode && actual.whiteBalanceMode !== 'manual');
    input.disabled = changing || !connected || !state.capturing || !state.allowed || Boolean(auto);
    input.title = auto ? 'Choose manual mode first.' : '';
  }
  id('hardwareHint').textContent = hardwareInputs.size ? 'Only controls reported by this camera and browser are shown.'
    : state.capturing ? 'This browser does not expose hardware controls such as zoom, focus, exposure or torch.'
    : 'Start the camera to discover supported controls.';
}

/** Reflect actual camera state while keeping display controls available before capture. */
function render(force = false) {
  const online = connected && state.online, allowed = online && state.allowed, active = allowed && state.capturing;
  id('connection').textContent = !connected ? 'Disconnected' : !state.online ? 'Waiting for phone'
    : state.opening ? 'Opening camera' : state.capturing ? (state.videoEnabled ? 'Live' : 'Video paused') : 'Camera stopped';
  id('connection').classList.toggle('live', Boolean(active));
  id('cameraHint').textContent = !online ? 'Scan the setup code to connect your phone.'
    : !state.allowed ? 'PC controls are disabled on the phone.'
    : !state.everStarted ? 'Tap Start camera on the phone once to grant camera permission.'
    : state.warning || 'Camera settings are confirmed by the phone before they are shown as applied.';
  id('start').disabled = changing || !allowed || state.capturing || !state.everStarted;
  id('stop').disabled = !allowed || (!state.capturing && !state.opening && !changing);
  id('pause').disabled = changing || !active;
  id('pause').textContent = state.videoEnabled ? 'Pause video' : 'Resume video';
  id('mute').disabled = changing || !active || !state.config?.audio;
  id('mute').textContent = state.audioEnabled ? 'Mute microphone' : 'Unmute microphone';
  for (const key of ['camera', 'quality']) { id(key).disabled = changing || !allowed; value(id(key), state.config?.[key], force); }
  for (const key of ['mirror', 'rotation', 'fit']) { id(key).disabled = changing || !connected; value(id(key), state.display?.[key], force); }
  for (const [key, {input, output}] of imageInputs) {
    input.disabled = changing || !connected; value(input, state.display?.[key], force);
    if (!changing && (force || document.activeElement !== input)) output.textContent = String(state.display?.[key] ?? SPEC.display[key].default);
  }
  id('resetImage').disabled = changing || !connected;
  const actual = state.settings || {};
  id('captureInfo').textContent = state.capturing
    ? `Capture: ${actual.width || '?'} × ${actual.height || '?'} · ${Math.round(actual.frameRate || 0)} fps setting`
    : 'Capture: —';
  renderHardware(force);
}

/** Start or stop only the dashboard's own muted receiver. */
function setPreview(viewerUrl) {
  if (id('showPreview').checked) {
    const url = new URL(viewerUrl); url.host = location.host; url.searchParams.set('preview', '1');
    preview.src = url.href; preview.hidden = false; id('previewHint').hidden = true;
  } else {
    preview.src = 'about:blank'; preview.hidden = true; id('previewHint').hidden = false;
    id('previewHint').textContent = 'Preview is disabled. OBS remains connected.'; id('receiveInfo').textContent = 'Received: —';
  }
}

/** Render QR targets on the local machine without sending access links to another service. */
function pairing(info) {
  info.connections.forEach((connection, index) => {
    const card = element('article'); card.className = 'pairing-card';
    const qr = element('img'); qr.src = `/qr.svg?index=${index}`; qr.alt = 'Camera link QR code'; qr.className = 'qr';
    const content = element('div'); content.append(element('h3', 'Camera · ' + connection.address));
    const input = element('input'); input.readOnly = true; input.value = connection.camera;
    input.setAttribute('aria-label', 'iPhone camera link');
    const button = element('button', 'Copy camera link'); button.onclick = () => copy(input);
    content.append(input, button);
    const setup = element('details'); setup.append(element('summary', 'First-time certificate setup'));
    setup.append(element('p', 'Scan the certificate code below and verify its SHA-256 fingerprint against this PC before trusting it.'));
    setup.append(element('p', 'iPhone · Safari: install the profile in Settings → General → VPN & Device Management, then enable it in General → About → Certificate Trust Settings.'));
    setup.append(element('p', 'Android · Chrome: download the certificate, search Android Settings for Install a certificate, and choose CA certificate. Menu names vary by phone. Then reopen the camera link in Chrome.'));
    const ca = element('img'); ca.className = 'qr'; ca.src = `/qr.svg?kind=certificate&index=${index}`; ca.alt = 'Certificate download QR code';
    setup.append(ca, element('p', 'Verify certificate SHA-256 on your phone before trusting: ' + info.fingerprint));
    content.append(setup); card.append(qr, content); id('connections').append(card);
  });
  id('viewerLink').value = info.viewer; id('copyViewer').onclick = () => copy(id('viewerLink'));
}

/** Load loopback-only pairing data and authenticate the distinct PC controller role. */
async function start() {
  const response = await fetch('/connection.json', {cache: 'no-store'});
  if (!response.ok) throw new Error('Cannot load local connection settings. Is MoboCam running?');
  const info = await response.json(); pairing(info);
  id('showPreview').onchange = () => setPreview(info.viewer); setPreview(info.viewer);
  socket = new LocalSocket('/control-ws', info.control.split('#')[1], message => {
    if (message.type === 'state') { connected = true; state = message.state; render(); }
    else if (message.type === 'result') {
      const pending = requests.get(message.id);
      if (pending) { clearTimeout(pending.timer); requests.delete(message.id); pending.resolve(message); }
    }
  }, (phase, message) => {
    if (phase !== 'error') connected = false;
    for (const pending of requests.values()) { clearTimeout(pending.timer); pending.reject(new Error(message)); }
    requests.clear(); notice(message, ['failed', 'rejected', 'error'].includes(phase)); render();
  });
}

id('start').onclick = () => void perform('start');
id('stop').onclick = () => void perform('stop');
id('pause').onclick = () => void perform(state.videoEnabled ? 'pause' : 'resume');
id('mute').onclick = () => void perform('mute', {muted: Boolean(state.audioEnabled)});
id('resetImage').onclick = () => void perform('display', Object.fromEntries(Object.entries(SPEC.display).map(([key, definition]) => [key, definition.default])));
for (const key of ['camera', 'quality']) id(key).onchange = () => void perform('configure', {[key]: id(key).value});
for (const key of ['mirror', 'rotation', 'fit']) id(key).onchange = () => void perform('display', {
  [key]: key === 'mirror' ? id(key).checked : key === 'rotation' ? Number(id(key).value) : id(key).value});
addEventListener('message', event => {
  if (event.origin !== location.origin || event.source !== preview.contentWindow || event.data?.type !== 'mobocam-viewer-stats') return;
  const {width, height, fps} = event.data;
  if ([width, height, fps].every(Number.isFinite)) id('receiveInfo').textContent = `Received: ${width} × ${height} · ${fps} fps`;
});
addEventListener('pagehide', () => { socket?.close(); for (const pending of requests.values()) clearTimeout(pending.timer); });
addEventListener('pageshow', event => { if (event.persisted) location.reload(); });
start().catch(error => notice(error.message, true));
