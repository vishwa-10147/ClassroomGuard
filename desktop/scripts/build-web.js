// Builds the React web app (repository root) and copies it into desktop/web, which the
// desktop app serves from its own app:// origin. Same code as the website.
const { execSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..', '..');
const target = path.resolve(__dirname, '..', 'web');

execSync('npm run build', { cwd: root, stdio: 'inherit', shell: true });
fs.rmSync(target, { recursive: true, force: true });
fs.cpSync(path.join(root, 'dist'), target, { recursive: true });
// The service worker is for the website only
fs.rmSync(path.join(target, 'sw.js'), { force: true });
console.log(`Web app copied to ${target}`);
