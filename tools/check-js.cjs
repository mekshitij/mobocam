/** Syntax-check every shipped browser module without evaluating browser APIs. */
const fs = require('node:fs');
const path = require('node:path');
const {spawnSync} = require('node:child_process');
const directory = path.resolve(__dirname, '../src/mobocam/web');
for (const name of fs.readdirSync(directory).filter(name => name.endsWith('.js'))) {
  const result = spawnSync(process.execPath, ['--check', path.join(directory, name)], {stdio: 'inherit'});
  if (result.status !== 0) process.exit(result.status || 1);
}
console.log('All shipped JavaScript modules pass syntax checks.');
