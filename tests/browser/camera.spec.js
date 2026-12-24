import {test, expect, devices} from '@playwright/test';

test('Android mobile layout streams synthetic video and honors PC controls', async ({page, browser}) => {
  const mobile = await browser.newContext({...devices['Pixel 7'], ignoreHTTPSErrors: true});
  try {
    await page.goto('/control');
    const info = await page.request.get('/connection.json').then(response => response.json());
    await expect(page.locator('#setup')).toContainText('Android');
    const phone = await mobile.newPage();
    await phone.goto(info.connections[0].camera);
    await expect(phone.locator('#audio')).not.toBeChecked();
    await phone.locator('#start').tap();
    await expect(page.locator('#connection')).toHaveText('Live');
    const receiver = await page.context().newPage();
    await receiver.goto(info.viewer); await decoded(receiver);
    await phone.locator('#controls summary').tap();
    await expect(phone.locator('#quality')).toBeHidden();
    await page.locator('#pause').click();
    await expect(page.locator('#pause')).toHaveText('Resume video');
    await page.locator('#pause').click();
    await expect(page.locator('#pause')).toHaveText('Pause video');
    await page.locator('#stop').click();
    await expect(page.locator('#connection')).toHaveText('Camera stopped');
    expect(await phone.locator('#video').evaluate(video => video.srcObject)).toBeNull();
  } finally { await mobile.close(); }
});

/** Wait for decoded moving video instead of merely an attached media stream. */
async function decoded(page, width = 0) {
  await page.waitForFunction(expected => {
    const video = document.getElementById('video');
    return video?.videoWidth > 0 && (!expected || video.videoWidth === expected)
      && video.getVideoPlaybackQuality().totalVideoFrames > 4;
  }, width);
}

/** Track synthetic camera ownership and optionally expose controlled hardware capabilities. */
async function instrument(page, hardware = false) {
  await page.addInitScript(withHardware => {
    window.testTracks = []; window.testSockets = [];
    const NativeSocket = window.WebSocket;
    window.WebSocket = class extends NativeSocket {
      constructor(...args) { super(...args); window.testSockets.push(this); }
    };
    const original = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getUserMedia = async constraints => {
      const stream = await original(constraints); window.testTracks.push(...stream.getTracks());
      if (withHardware) for (const track of stream.getVideoTracks()) {
        const actual = track.getSettings.bind(track), apply = track.applyConstraints.bind(track);
        const values = {zoom: 1, torch: false, focusMode: 'continuous', focusDistance: 0};
        track.getCapabilities = () => ({zoom: {min: 1, max: 4, step: 0.1}, torch: true,
          focusMode: ['continuous', 'manual'], focusDistance: {min: 0, max: 10, step: 0.1}});
        track.getSettings = () => ({...actual(), ...values});
        track.applyConstraints = async next => {
          if (next.advanced) Object.assign(values, ...next.advanced); else await apply(next);
        };
      }
      return stream;
    };
  }, hardware);
}

test('PC controls, OBS plus preview, hardware capability readback and connection recovery', async ({page, context}) => {
  const errors = []; page.on('pageerror', error => errors.push(error.message));
  await page.goto('/control');
  const info = await page.request.get('/connection.json').then(response => response.json());
  const phone = await context.newPage(); phone.on('pageerror', error => errors.push(error.message));
  await instrument(phone, true); await phone.goto(info.connections[0].camera);
  await expect(page.locator('#start')).toBeDisabled();
  await phone.locator('#start').click();
  await expect(page.locator('#connection')).toHaveText('Live');
  const obs = await context.newPage(); obs.on('pageerror', error => errors.push(error.message));
  await obs.goto(info.viewer); await decoded(obs);
  await expect.poll(() => page.frameLocator('#preview').locator('#video').evaluate(video => video.videoWidth)).toBeGreaterThan(0);
  await phone.locator('#controls summary').click();
  await expect(phone.locator('#quality')).toBeHidden();
  await expect.poll(() => phone.evaluate(() => window.testTracks.every(track => track.readyState === 'live'))).toBe(true);
  await page.locator('#pause').click();
  await expect(page.locator('#pause')).toHaveText('Resume video');
  await expect.poll(() => phone.evaluate(() => window.testTracks.at(-1).enabled)).toBe(false);
  await page.locator('#pause').click();
  await expect(page.locator('#pause')).toHaveText('Pause video');
  await page.locator('#hardware-zoom').evaluate(input => { input.value = '2'; input.dispatchEvent(new Event('change')); });
  await expect.poll(() => phone.locator('#video').evaluate(video => video.srcObject.getVideoTracks()[0].getSettings().zoom)).toBe(2);
  await phone.evaluate(() => {
    const track = document.getElementById('video').srcObject.getVideoTracks()[0];
    const apply = track.applyConstraints.bind(track);
    track.applyConstraints = async constraints => { if (constraints.advanced?.[0]?.zoom !== 3) await apply(constraints); };
  });
  await page.locator('#hardware-zoom').focus();
  await page.locator('#hardware-zoom').evaluate(input => { input.value = '3'; input.dispatchEvent(new Event('change')); });
  await expect(page.locator('#notice')).toContainText('did not apply zoom');
  await expect(page.locator('#hardware-zoom')).toHaveValue('2');
  await page.locator('#hardware-focusMode').selectOption('manual');
  await expect(page.locator('#hardware-focusDistance')).toBeEnabled();
  await page.locator('#hardware-torch').check();
  await expect.poll(() => phone.locator('#video').evaluate(video => video.srcObject.getVideoTracks()[0].getSettings().torch)).toBe(true);
  await page.locator('#mirror').check();
  await expect.poll(() => obs.locator('#video').evaluate(video => video.style.transform)).toContain('scaleX(-1)');
  await page.locator('#rotation').selectOption('90');
  await expect.poll(() => obs.locator('#video').evaluate(video => video.style.transform)).toContain('rotate(90deg)');
  await page.locator('#display-brightness').evaluate(input => { input.value = '1.2'; input.dispatchEvent(new Event('change')); });
  await expect.poll(() => obs.locator('#video').evaluate(video => video.style.filter)).toContain('brightness(1.2)');
  await page.locator('#display-digitalZoom').evaluate(input => { input.value = '1.5'; input.dispatchEvent(new Event('change')); });
  await expect.poll(() => obs.locator('#video').evaluate(video => video.style.transform)).toContain('scale(1.5)');
  await page.locator('#resetImage').click();
  await expect.poll(() => obs.locator('#video').evaluate(video => video.style.filter)).toContain('brightness(1)');
  await phone.evaluate(() => window.testSockets.filter(socket => socket.readyState === 1).forEach(socket => socket.close()));
  await expect(page.locator('#connection')).toHaveText('Live', {timeout: 20000});
  await decoded(obs);
  await page.locator('#stop').click();
  await expect(page.locator('#connection')).toHaveText('Camera stopped');
  await expect.poll(() => phone.evaluate(() => window.testTracks.every(track => track.readyState === 'ended'))).toBe(true);
  await page.locator('#start').click();
  await expect(page.locator('#connection')).toHaveText('Live'); await decoded(obs);
  await phone.locator('#controls summary').click();
  await phone.locator('#allowControl').uncheck();
  await expect(page.locator('#camera')).toBeDisabled();
  await phone.locator('#allowControl').check();
  await expect(page.locator('#camera')).toBeEnabled();
  await page.screenshot({path: 'test-results/studio.png', fullPage: true});
  expect(errors).toEqual([]);
});

test('4K capture, remote quality, orientation and unsupported hardware are reported honestly', async ({page, context}) => {
  await page.goto('/control'); await page.locator('#showPreview').uncheck();
  const info = await page.request.get('/connection.json').then(response => response.json());
  const phone = await context.newPage();
  await instrument(phone);
  await phone.addInitScript(() => {
    const original = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getUserMedia = async constraints => {
      const stream = await original(constraints);
      for (const track of stream.getVideoTracks()) track.getCapabilities = () => ({});
      return stream;
    };
  });
  await phone.goto(info.connections[0].camera); await phone.locator('#start').click();
  await expect(page.locator('#connection')).toHaveText('Live');
  await expect(page.locator('#hardware input')).toHaveCount(0);
  await expect(page.locator('#hardwareHint')).toContainText('does not expose');
  const obs = await context.newPage(); await obs.goto(info.viewer); await decoded(obs);
  await page.locator('#quality').selectOption('4k30');
  await expect.poll(() => phone.locator('#video').evaluate(video => video.srcObject.getVideoTracks()[0].getSettings().width)).toBe(3840);
  await decoded(obs, 3840);
  await expect(page.locator('#captureInfo')).toContainText('3840 × 2160');
  await page.locator('#quality').selectOption('720p30');
  await expect(phone.locator('#quality')).toHaveValue('720p30');
  await decoded(obs);
});

test('Stop cancels a pending permission request and releases a late camera result', async ({page}) => {
  const info = await page.request.get('/connection.json').then(response => response.json());
  await page.addInitScript(() => {
    const original = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getUserMedia = constraints => new Promise(resolve => {
      window.finishCameraRequest = async () => {
        const stream = await original(constraints); window.lateTracks = stream.getTracks(); resolve(stream);
      };
    });
  });
  await page.goto(info.connections[0].camera); await page.locator('#start').click();
  await expect(page.locator('#stop')).toBeEnabled(); await page.locator('#stop').click();
  await page.evaluate(() => window.finishCameraRequest());
  await expect.poll(() => page.evaluate(() => window.lateTracks?.every(track => track.readyState === 'ended'))).toBe(true);
  await expect(page.locator('#start')).toBeEnabled();
  expect(await page.locator('#video').evaluate(video => video.srcObject)).toBeNull();
});

test('PC Stop interrupts an in-flight camera switch without restoring or leaking a late track', async ({page, context}) => {
  await page.goto('/control');
  const info = await page.request.get('/connection.json').then(response => response.json());
  const phone = await context.newPage(); await instrument(phone);
  await phone.goto(info.connections[0].camera); await phone.locator('#start').click();
  await expect(page.locator('#connection')).toHaveText('Live');
  await phone.evaluate(() => {
    const original = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getUserMedia = constraints => new Promise(resolve => {
      window.finishSwitch = async () => { const stream = await original(constraints); resolve(stream); };
    });
  });
  await page.locator('#camera').selectOption('user');
  await expect(page.locator('#connection')).toHaveText('Opening camera');
  await expect(page.locator('#stop')).toBeEnabled();
  await page.locator('#stop').click();
  await expect(page.locator('#connection')).toHaveText('Camera stopped');
  await phone.evaluate(() => window.finishSwitch());
  await expect.poll(() => phone.evaluate(() => window.testTracks.every(track => track.readyState === 'ended'))).toBe(true);
  expect(await phone.locator('#video').evaluate(video => video.srcObject)).toBeNull();
  await expect(page.locator('#start')).toBeEnabled();
});
