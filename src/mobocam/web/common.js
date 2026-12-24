/** Shared local socket lifecycle, safe DOM helpers and cancellable ICE gathering. */
export const SPEC = await fetch('/camera-controls.json').then(response => {
  if (!response.ok) throw new Error('Cannot load camera configuration. Refresh the page.');
  return response.json();
});
export const ICE_TIMEOUT = 15000;
const RETRY_LIMIT = 8, RETRY_BASE = 500, RETRY_MAX = 8000, STABLE_CONNECTION = 10000;

/** Find an element by its stable page identifier. */
export function id(name) { return document.getElementById(name); }

/** Create a text-only element; remote camera data is never inserted as HTML. */
export function element(tag, text = '') {
  const node = document.createElement(tag); node.textContent = text; return node;
}

/** Populate the same named quality presets on the phone and PC. */
export function presets(select) {
  for (const [value, preset] of Object.entries(SPEC.presets)) {
    const option = element('option', preset.label); option.value = value; select.append(option);
  }
}

/** Close and invalidate one peer connection without touching another receiver. */
export function closePeer(record) {
  if (!record) return;
  record.active = false; record.pc.ontrack = null; record.pc.onconnectionstatechange = null;
  record.pc.close();
}

/** Wait for host-only ICE candidates and release listeners on timeout or closure. */
export function gatherIce(pc) {
  return new Promise((resolve, reject) => {
    /** Release every listener even when the connection was stopped during discovery. */
    function finish(error) {
      clearTimeout(timer);
      pc.removeEventListener('icegatheringstatechange', changed);
      pc.removeEventListener('signalingstatechange', changed);
      if (error) reject(error); else resolve();
    }
    /** Complete or abort discovery after a relevant peer state change. */
    function changed() {
      if (pc.signalingState === 'closed') finish(new DOMException('Connection closed.', 'AbortError'));
      else if (pc.iceGatheringState === 'complete') finish();
    }
    const timer = setTimeout(() => finish(new Error('LAN discovery timed out. Check your network.')), ICE_TIMEOUT);
    pc.addEventListener('icegatheringstatechange', changed);
    pc.addEventListener('signalingstatechange', changed);
    changed();
  });
}

/** Apply output orientation consistently without modifying the captured media track. */
export function presentation(video, display) {
  const rotation = SPEC.rotations.includes(display.rotation) ? display.rotation : 0;
  const sideways = rotation % 180 !== 0;
  const output = Object.fromEntries(Object.entries(SPEC.display).map(([key, definition]) => [key,
    Number.isFinite(display[key]) ? Math.min(definition.max, Math.max(definition.min, display[key])) : definition.default]));
  video.style.width = (sideways ? innerHeight : innerWidth) + 'px';
  video.style.height = (sideways ? innerWidth : innerHeight) + 'px';
  video.style.transform = `translate(-50%, -50%) scaleX(${display.mirror ? -1 : 1}) rotate(${rotation}deg) scale(${output.digitalZoom})`;
  video.style.filter = `brightness(${output.brightness}) contrast(${output.contrast}) saturate(${output.saturation})`;
  video.style.objectFit = display.fit === 'cover' ? 'cover' : 'contain';
}

/** A bounded reconnecting authenticated socket; policy failures never retry. */
export class LocalSocket {
  /** Configure a local endpoint and callbacks; connection begins immediately. */
  constructor(path, token, onMessage, onState) {
    this.path = path; this.token = token; this.onMessage = onMessage; this.onState = onState;
    this.closed = false; this.attempt = 0; this.timer = null; this.ws = null;
    this.connect();
  }

  /** Open a fresh transport while invalidating callbacks from earlier sockets. */
  connect() {
    if (this.closed) return;
    if (!this.token) { this.closed = true; this.onState('rejected', 'Use the full camera link from the PC dashboard.'); return; }
    this.onState('connecting', 'Connecting…');
    const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}${this.path}`);
    this.ws = ws;
    const opened = Date.now();
    ws.onopen = () => {
      if (this.ws !== ws || this.closed) return;
      ws.send(JSON.stringify({token: this.token}));
    };
    ws.onmessage = event => {
      if (this.ws !== ws || this.closed) return;
      if (Date.now() - opened > STABLE_CONNECTION) this.attempt = 0;
      try {
        Promise.resolve(this.onMessage(JSON.parse(event.data))).catch(error => this.onState('error', error.message));
      } catch (error) { this.onState('error', error.message); }
    };
    ws.onclose = event => {
      if (this.ws !== ws || this.closed) return;
      if (event.code === 1008 || this.attempt >= RETRY_LIMIT) {
        this.closed = true;
        this.onState(event.code === 1008 ? 'rejected' : 'failed', event.reason || 'Connection lost. Reload to reconnect.');
        return;
      }
      const delay = Math.min(RETRY_BASE * 2 ** this.attempt++, RETRY_MAX);
      this.onState('retrying', 'Connection lost. Reconnecting…');
      this.timer = setTimeout(() => this.connect(), delay);
    };
    ws.onerror = () => { /* onclose owns retry and error reporting. */ };
  }

  /** Send only on the current open transport. */
  send(message) {
    if (this.closed || this.ws?.readyState !== WebSocket.OPEN) return false;
    this.ws.send(JSON.stringify(message)); return true;
  }

  /** Explicitly stop retries and close the owned browser socket. */
  close() {
    this.closed = true; clearTimeout(this.timer); this.ws?.close(); this.ws = null;
  }
}
