import {defineConfig} from '@playwright/test';

export default defineConfig({
  testDir: './tests/browser', workers: 1, timeout: 60000,
  use: {baseURL: 'http://localhost:18080', ignoreHTTPSErrors: true, screenshot: 'only-on-failure',
    launchOptions: {args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--autoplay-policy=no-user-gesture-required']}},
  webServer: {
    command: 'python -m mobocam --ip 127.0.0.1 --http-port 18080 --https-port 18443 --state-dir .local/browser-tests',
    url: 'http://localhost:18080/control', reuseExistingServer: false, timeout: 20000
  }
});
