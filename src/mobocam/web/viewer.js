/** Independent OBS/preview receiver with reconnect and actual decoded-frame telemetry. */
import {LocalSocket, closePeer, gatherIce, id, presentation} from './common.js';

const query = new URLSearchParams(location.search);
const preview = query.get('preview') === '1', diagnostics = query.get('stats') === '1';
const video = id('video'); video.muted = preview;
let record = null, peerId = null, session = null, socket = null, retryTimer = null;
let display = {mirror: false, rotation: 0, fit: 'contain'};
let previousFrames = 0, previousTime = performance.now(), retryCount = 0;
const MAX_MEDIA_RETRIES = 3, MEDIA_RETRY_DELAY = 1500, REPORT_INTERVAL = 1000;

/** Display useful waiting/error information outside an active clean OBS image. */
function status(text) { id('status').textContent = text; id('status').hidden = !text; }

/** Clear only the owned media connection and its decoder state. */
function reset() {
  closePeer(record); record = null; video.srcObject = null;
  previousFrames = 0; previousTime = performance.now();
  id('received').hidden = true;
}

/** Ask for a fresh receiver identity after a failed media path, with bounded attempts. */
function retryMedia() {
  if (retryTimer || retryCount >= MAX_MEDIA_RETRIES) return;
  retryCount++;
  retryTimer = setTimeout(() => {
    retryTimer = null; socket?.send({type: 'retry'});
  }, MEDIA_RETRY_DELAY);
}

/** Play without silently discarding microphone audio when a gesture is required. */
async function play() {
  try { await video.play(); id('play').hidden = true; }
  catch { id('play').hidden = false; }
}

/** Handle only current-session offers; old asynchronous work cannot overwrite a new peer. */
async function incoming(message) {
  if (message.display) { display = message.display; presentation(video, display); }
  if (message.type === 'ready') {
    clearTimeout(retryTimer); retryTimer = null;
    reset(); peerId = message.peerId; session = message.session; status('Waiting for camera video…');
  } else if (['waiting', 'phone-left', 'media-stopped'].includes(message.type)) {
    clearTimeout(retryTimer); retryTimer = null; reset();
    status(message.type === 'media-stopped' ? 'Camera stopped.' : 'Waiting for the phone…');
  } else if (message.type === 'offer' && message.peerId === peerId && message.session === session) {
    reset();
    const pc = new RTCPeerConnection({iceServers: []});
    const current = {pc, active: true}; record = current;
    const stream = new MediaStream(); video.srcObject = stream;
    pc.ontrack = event => { if (current.active) { stream.addTrack(event.track); void play(); } };
    pc.onconnectionstatechange = () => {
      if (!current.active) return;
      if (pc.connectionState === 'connected') { status(''); retryCount = 0; }
      else if (pc.connectionState === 'failed') { status('Media connection failed. Retrying…'); retryMedia(); }
    };
    try {
      await pc.setRemoteDescription({type: 'offer', sdp: message.sdp});
      await pc.setLocalDescription(await pc.createAnswer()); await gatherIce(pc);
      if (record !== current || !current.active) return;
      socket.send({type: 'answer', peerId, session, sdp: pc.localDescription.sdp});
    } catch (error) {
      if (current.active && error.name !== 'AbortError') { status(error.message); retryMedia(); }
    }
  }
}

/** Measure received dimensions and decoded frame rate rather than requested capture settings. */
function report() {
  const now = performance.now(), frames = video.getVideoPlaybackQuality?.().totalVideoFrames || 0;
  const fps = Math.max(0, Math.round((frames - previousFrames) * 1000 / (now - previousTime)));
  previousFrames = frames; previousTime = now;
  if (!record || !video.videoWidth) return;
  const detail = {type: 'mobocam-viewer-stats', width: video.videoWidth, height: video.videoHeight, fps};
  id('received').textContent = `Received: ${detail.width} × ${detail.height} · ${detail.fps} fps`;
  id('received').hidden = !diagnostics;
  if (preview && parent !== window) parent.postMessage(detail, location.origin);
}

socket = new LocalSocket('/ws', location.hash.slice(1), incoming, (state, message) => {
  if (['retrying', 'failed', 'rejected'].includes(state)) reset();
  status(message);
});
id('play').onclick = play;
addEventListener('resize', () => presentation(video, display));
const reporter = setInterval(report, REPORT_INTERVAL);
addEventListener('pagehide', () => { clearInterval(reporter); clearTimeout(retryTimer); reset(); socket.close(); });
addEventListener('pageshow', event => { if (event.persisted) location.reload(); });
