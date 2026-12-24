/** Camera ownership stays on the phone; PC commands are capability checked here. */
import {SPEC, LocalSocket, closePeer, gatherIce, id, presentation, presets} from './common.js';

const MAX_4K_BITRATE = 30000000;
const REPORT_INTERVAL = 1000;
const SETTINGS_FIELDS = ['width', 'height', 'frameRate', 'facingMode', ...Object.keys(SPEC.hardware)];
const token = location.hash.slice(1);
const peers = new Map();
let socket = null, capture = null, mediaVersion = 0, session = null, everStarted = false;
let busy = false, opening = false, queue = Promise.resolve(), wakeLock = null, wakePending = false, warning = '';
let config = {camera: 'environment', quality: '720p30', audio: false};
let display = {mirror: false, rotation: 0, fit: 'contain'};
const video = id('video');
presets(id('quality'));

/** Read only finite, known settings, never camera identifiers or labels. */
function settings() {
  const raw = capture?.getVideoTracks()[0]?.getSettings() || {};
  return Object.fromEntries(SETTINGS_FIELDS.filter(key => ['string', 'boolean'].includes(typeof raw[key])
    || (typeof raw[key] === 'number' && Number.isFinite(raw[key]))).map(key => [key, raw[key]]));
}

/** Normalize only hardware capabilities actually advertised by this browser. */
function capabilities() {
  const raw = capture?.getVideoTracks()[0]?.getCapabilities?.() || {}, result = {};
  for (const [key, definition] of Object.entries(SPEC.hardware)) {
    const value = raw[key];
    if (definition.kind === 'number' && Number.isFinite(value?.min) && Number.isFinite(value?.max) && value.max > value.min)
      result[key] = {kind: 'number', min: value.min, max: value.max, step: value.step > 0 ? value.step : 0.01};
    if (definition.kind === 'mode' && Array.isArray(value)) {
      const values = value.filter(mode => SPEC.modes.includes(mode));
      if (values.length) result[key] = {kind: 'mode', values};
    }
    if (definition.kind === 'boolean' && (value === true || (Array.isArray(value) && value.includes(true))))
      result[key] = {kind: 'boolean'};
  }
  return result;
}

/** Publish actual settings and user consent to the authenticated PC session. */
function publish() {
  const current = settings();
  const active = Boolean(capture?.getVideoTracks().some(track => track.readyState === 'live'));
  socket?.send({type: 'state', state: {capturing: active, opening, allowed: id('allowControl').checked,
    everStarted, config: {...config}, settings: current, capabilities: capabilities(), warning,
    videoEnabled: Boolean(capture?.getVideoTracks()[0]?.enabled),
    audioEnabled: Boolean(capture?.getAudioTracks()[0]?.enabled)}});
  id('captureInfo').textContent = active
    ? `Camera: ${current.width || '?'} × ${current.height || '?'}, ${Math.round(current.frameRate || 0)} fps${warning ? '. ' + warning : ''}` : '';
  id('camera').value = config.camera; id('quality').value = config.quality;
}

/** Close media peers without changing camera ownership or another browser's socket. */
function closePeers() {
  for (const record of peers.values()) closePeer(record);
  peers.clear();
}

/** Release the screen wake lock if this browser granted one. */
function releaseWakeLock() { void wakeLock?.release().catch(() => {}); wakeLock = null; }

/** Best-effort keep the foreground screen awake while camera capture is active. */
async function keepAwake() {
  if (!navigator.wakeLock || document.visibilityState !== 'visible' || !capture || wakeLock || wakePending) return;
  const current = capture;
  wakePending = true;
  try {
    const lock = await navigator.wakeLock.request('screen');
    if (!capture || capture !== current || document.visibilityState !== 'visible') { await lock.release(); return; }
    wakeLock = lock;
    lock.addEventListener('release', () => { if (wakeLock === lock) wakeLock = null; });
  }
  catch { /* Camera capture remains usable when the browser denies a wake lock. */ }
  finally { wakePending = false; }
}

/** Immediately invalidate pending capture requests and release all owned tracks. */
function stopCapture(message = 'Camera stopped.') {
  mediaVersion++;
  opening = false;
  const previous = capture; capture = null;
  previous?.getTracks().forEach(track => track.stop());
  closePeers(); video.srcObject = null; releaseWakeLock();
  id('start').disabled = busy; id('stop').disabled = true; id('audio').disabled = false;
  id('play').hidden = true; id('status').textContent = message;
  socket?.send({type: 'media-stopped'}); publish();
}

/** Build strict 4K or best-effort lower resolution constraints from the shared presets. */
function constraints(next) {
  const preset = SPEC.presets[next.quality];
  if (!preset || !['environment', 'user'].includes(next.camera)) throw new Error('Unknown camera configuration.');
  const mode = preset.exact ? 'exact' : 'ideal';
  return {facingMode: {ideal: next.camera}, width: {[mode]: preset.width},
    height: {[mode]: preset.height}, frameRate: {ideal: preset.frameRate}};
}

/** Capture only after explicit permission and reject results from a cancelled operation. */
async function startCapture(next = config) {
  if (!isSecureContext || !navigator.mediaDevices?.getUserMedia) throw new Error('Install and trust the local camera certificate before starting.');
  const requested = constraints(next);
  const version = ++mediaVersion;
  opening = true;
  id('start').disabled = true; id('stop').disabled = false;
  id('status').textContent = 'Opening camera…'; warning = '';
  publish();
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({video: requested, audio: next.audio}); }
  catch (error) {
    if (version !== mediaVersion) throw new DOMException('Camera request was cancelled.', 'AbortError');
    if (version === mediaVersion) stopCapture(error.name === 'OverconstrainedError'
      ? 'This camera cannot supply that resolution. Choose a lower quality.' : error.message);
    throw error;
  }
  if (version !== mediaVersion) {
    stream.getTracks().forEach(track => track.stop());
    throw new DOMException('Camera request was cancelled.', 'AbortError');
  }
  const actual = stream.getVideoTracks()[0].getSettings(), preset = SPEC.presets[next.quality];
  if ((actual.facingMode && actual.facingMode !== next.camera)
    || (preset.exact && (actual.width !== preset.width || actual.height !== preset.height))) {
    stream.getTracks().forEach(track => track.stop());
    stopCapture('The browser did not supply the requested camera or resolution.');
    throw new Error('The browser did not supply the requested camera or resolution.');
  }
  opening = false; capture = stream; config = {...next}; everStarted = true; id('audio').disabled = true;
  video.srcObject = stream;
  for (const track of stream.getTracks()) track.addEventListener('ended', () => {
    if (capture === stream) stopCapture('Camera or microphone ended. Tap Start camera to reconnect.');
  });
  try { await video.play(); } catch { id('play').hidden = false; }
  if (capture !== stream) return;
  void keepAwake();
  id('status').textContent = 'Camera active. Open OBS or the PC preview.';
  publish(); socket?.send({type: 'renegotiate'});
}

/** Prefer resolution over frame rate for 4K without promising unsupported encoder settings. */
async function configureEncoder(pc) {
  const sender = pc.getSenders().find(item => item.track?.kind === 'video');
  const actual = sender?.track.getSettings();
  if (!actual || actual.width * actual.height < SPEC.presets['4k30'].width * SPEC.presets['4k30'].height) return;
  const parameters = sender.getParameters();
  if (!parameters.encodings?.length) return;
  parameters.degradationPreference = 'maintain-resolution';
  for (const encoding of parameters.encodings) {
    encoding.maxBitrate = MAX_4K_BITRATE; encoding.scaleResolutionDownBy = 1;
  }
  try { await sender.setParameters(parameters); }
  catch (error) {
    if (!['NotSupportedError', 'InvalidModificationError', 'TypeError'].includes(error.name)) throw error;
    warning = 'Encoder preferences unavailable; check received resolution.'; publish();
  }
}

/** Negotiate independently for each viewer so preview never replaces the OBS source. */
async function offer(message) {
  if (!capture || message.session !== session) return;
  closePeer(peers.get(message.peerId));
  const pc = new RTCPeerConnection({iceServers: []});
  const record = {pc, active: true, session}; peers.set(message.peerId, record);
  for (const track of capture.getTracks()) pc.addTrack(track, capture);
  try {
    await pc.setLocalDescription(await pc.createOffer()); await gatherIce(pc);
    if (!record.active || peers.get(message.peerId) !== record || record.session !== session) return;
    socket.send({type: 'offer', peerId: message.peerId, session, sdp: pc.localDescription.sdp});
  } catch (error) {
    if (record.active && error.name !== 'AbortError') id('status').textContent = error.message;
    if (peers.get(message.peerId) === record) { closePeer(record); peers.delete(message.peerId); }
  }
}

/** Apply quality in place, or switch physical cameras with a single rollback attempt. */
async function configure(nextSettings) {
  const next = {...config, ...nextSettings}; constraints(next);
  if (!capture) { config = next; publish(); return; }
  if (next.camera !== config.camera) {
    const previous = {...config}; stopCapture('Switching camera…');
    try { await startCapture(next); }
    catch (error) {
      if (error.name === 'AbortError') throw error;
      try { await startCapture(previous); }
      catch { stopCapture('Camera switch failed. Tap Start on the phone.'); }
      throw new Error('Camera switch failed; previous camera was restored if available.', {cause: error});
    }
  } else {
    const current = capture, version = mediaVersion;
    await current.getVideoTracks()[0].applyConstraints(constraints(next));
    if (version !== mediaVersion || current !== capture) throw new DOMException('Camera stopped.', 'AbortError');
    config = next; closePeers(); publish(); socket?.send({type: 'renegotiate'});
  }
}

/** Validate a hardware setting against current browser capabilities before requesting it. */
async function hardware(patch) {
  if (!capture) throw new Error('Start the camera first.');
  const available = capabilities(), current = capture, version = mediaVersion;
  for (const [key, value] of Object.entries(patch)) {
    const cap = available[key];
    if (!cap) throw new Error('This browser does not expose ' + key + '.');
    if (cap.kind === 'number' && (!Number.isFinite(value) || value < cap.min || value > cap.max)) throw new Error('Setting is outside the camera range.');
    if (cap.kind === 'mode' && !cap.values.includes(value)) throw new Error('Unsupported camera mode.');
    if (cap.kind === 'boolean' && typeof value !== 'boolean') throw new Error('Expected a camera toggle.');
  }
  await current.getVideoTracks()[0].applyConstraints({advanced: [patch]});
  if (current !== capture || version !== mediaVersion) throw new DOMException('Camera stopped.', 'AbortError');
  const actual = settings(); publish();
  for (const [key, value] of Object.entries(patch)) {
    if (actual[key] === undefined) throw new Error('The browser did not confirm the current ' + key + ' value.');
    if (typeof value === 'number'
      ? Math.abs(actual[key] - value) > Math.max(0.001, available[key].step / 2)
      : actual[key] !== value) throw new Error('The browser did not apply ' + key + '.');
  }
}

/** Serialize constraint changes, while Stop remains able to cancel a pending permission prompt. */
function enqueue(task) {
  const result = queue.then(task); queue = result.catch(() => {}); return result;
}

/** Run only consented, implemented PC commands and return an explicit confirmation. */
async function command(message) {
  const receivedVersion = mediaVersion;
  try {
    if (!id('allowControl').checked) throw new Error('PC controls are disabled on the phone.');
    if (message.action === 'stop') stopCapture();
    else await enqueue(async () => {
      if (receivedVersion !== mediaVersion) throw new DOMException('Camera operation was cancelled.', 'AbortError');
      const patch = message.settings || {};
      if (message.action === 'start') {
        if (!everStarted) throw new Error('Tap Start camera on the iPhone once to grant permission.');
        if (!capture) await startCapture();
      } else if (message.action === 'configure') await configure(patch);
      else if (message.action === 'hardware') await hardware(patch);
      else if (['pause', 'resume'].includes(message.action)) {
        if (!capture) throw new Error('Start the camera first.');
        capture.getVideoTracks().forEach(track => { track.enabled = message.action === 'resume'; });
      } else if (message.action === 'mute') {
        if (!capture?.getAudioTracks().length) throw new Error('Enable microphone on the phone and restart capture first.');
        capture.getAudioTracks().forEach(track => { track.enabled = !patch.muted; });
      } else throw new Error('Unsupported camera command.');
    });
    publish(); socket.send({type: 'result', id: message.id, ok: true});
  } catch (error) {
    publish(); socket.send({type: 'result', id: message.id, ok: false, error: error.message});
  }
}

/** Dispatch session messages without blocking other viewers' negotiations. */
async function incoming(message) {
  if (message.type === 'registered') {
    session = message.session; closePeers(); display = message.display; presentation(video, display); publish();
    if (!capture && !busy) { id('status').textContent = 'Ready. Tap Start camera to grant permission.'; id('start').disabled = false; }
  } else if (message.type === 'viewer-joined') await offer(message);
  else if (message.type === 'viewer-left') { closePeer(peers.get(message.peerId)); peers.delete(message.peerId); }
  else if (message.type === 'answer') {
    const record = peers.get(message.peerId);
    if (record?.active && record.session === message.session && session === message.session) {
      try { await record.pc.setRemoteDescription({type: 'answer', sdp: message.sdp}); if (record.active) await configureEncoder(record.pc); }
      catch (error) { if (record.active) id('status').textContent = error.message; }
    }
  } else if (message.type === 'command') await command(message);
  else if (message.type === 'display') { display = message.display; presentation(video, display); }
}

/** Surface bounded connection recovery and release hardware if reconnection fails. */
function connectionState(state, message) {
  if (state === 'connecting' || state === 'retrying') { session = null; if (!capture) id('start').disabled = true; }
  if (state === 'retrying') closePeers();
  if (state === 'failed' || state === 'rejected') stopCapture(message);
  id('status').textContent = message;
}

id('start').onclick = () => {
  if (busy || capture) return;
  if (!session || socket?.closed) { id('status').textContent = 'Reconnect using the full camera link from the PC QR page.'; return; }
  busy = true;
  config = {...config, camera: id('camera').value, quality: id('quality').value, audio: id('audio').checked};
  if (socket?.closed) socket = new LocalSocket('/ws', token, incoming, connectionState);
  void enqueue(() => startCapture()).catch(error => {
    if (error.name !== 'AbortError') id('status').textContent = error.message;
  }).finally(() => { busy = false; id('start').disabled = Boolean(capture) || opening; });
};
id('stop').onclick = () => stopCapture();
for (const key of ['camera', 'quality']) id(key).onchange = () => {
  const value = id(key).value;
  void enqueue(() => configure({[key]: value})).catch(error => { id('status').textContent = error.message; publish(); });
};
id('allowControl').onchange = () => {
  if (!id('allowControl').checked) {
    mediaVersion++;
    if (opening && !capture) stopCapture('Camera request cancelled. PC controls disabled.');
  }
  publish();
};
id('play').onclick = async () => { try { await video.play(); id('play').hidden = true; } catch (error) { id('status').textContent = error.message; } };
addEventListener('resize', () => presentation(video, display));
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') void keepAwake(); });
socket = new LocalSocket('/ws', token, incoming, connectionState);
const reporter = setInterval(publish, REPORT_INTERVAL);
addEventListener('pagehide', () => { clearInterval(reporter); stopCapture(); socket.close(); });
addEventListener('pageshow', event => { if (event.persisted) location.reload(); });
