// npm run test:scripts
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { applyVersion, compareVersions, releaseChangelog } from './release.mjs';

const CHANGELOG = `# Changelog

Intro text.

## [Unreleased]

### Fixed

- Something.

## [1.2.4] - 2026-11-30

- Older.
`;

test('versions compare numerically', () => {
  assert.ok(compareVersions('1.2.10', '1.2.9') > 0);
  assert.ok(compareVersions('1.3.0', '1.2.99') > 0);
  assert.equal(compareVersions('1.2.5', '1.2.5'), 0);
});

test('the Unreleased notes become the version section', () => {
  const out = releaseChangelog(CHANGELOG, '1.2.5', '2026-12-01');
  assert.match(out, /## \[Unreleased\]\n\n## \[1\.2\.5\] - 2026-12-01\n\n### Fixed\n\n- Something\.\n\n## \[1\.2\.4\]/);
  assert.match(out, /^# Changelog\n\nIntro text\./);
});

test('an empty or missing Unreleased section is refused', () => {
  assert.throws(() => releaseChangelog(CHANGELOG.replace('### Fixed\n\n- Something.\n\n', ''), '1.2.5', 'd'), /empty/);
  assert.throws(() => releaseChangelog('# Changelog\n', '1.2.5', 'd'), /no "## \[Unreleased\]"/);
  assert.throws(() => releaseChangelog(CHANGELOG.replace('[1.2.4]', '[1.2.5]'), '1.2.5', 'd'), /already has/);
});

test('every version file is updated, and only them', () => {
  const root = mkdtempSync(join(tmpdir(), 'cg-release-'));
  mkdirSync(join(root, 'desktop'));
  mkdirSync(join(root, 'backend', 'app'), { recursive: true });
  const pkg = (v) => `${JSON.stringify({ name: 'x', version: v, dependencies: { a: '1.2.4' } }, null, 2)}\n`;
  const lock = (v) => `${JSON.stringify({ name: 'x', version: v, lockfileVersion: 3, packages: { '': { name: 'x', version: v }, 'node_modules/a': { version: '1.2.4' } } }, null, 2)}\n`;
  writeFileSync(join(root, 'package.json'), pkg('1.2.4'));
  writeFileSync(join(root, 'package-lock.json'), lock('1.2.4'));
  writeFileSync(join(root, 'desktop', 'package.json'), pkg('1.2.4'));
  writeFileSync(join(root, 'desktop', 'package-lock.json'), lock('1.2.4'));
  writeFileSync(join(root, 'backend', 'app', 'main.py'), 'app = FastAPI(\n    version="1.2.4",\n)\nreturn {\n    "version": "1.2.4",\n}\n');
  writeFileSync(join(root, 'CHANGELOG.md'), CHANGELOG);

  const changed = applyVersion(root, '1.2.5', '2026-12-01');
  assert.deepEqual(changed.sort(), ['CHANGELOG.md', 'backend/app/main.py', 'desktop/package-lock.json', 'desktop/package.json', 'package-lock.json', 'package.json'].sort());
  const read = (p) => readFileSync(join(root, p), 'utf8');
  assert.equal(JSON.parse(read('package.json')).version, '1.2.5');
  assert.equal(JSON.parse(read('package.json')).dependencies.a, '1.2.4', 'dependency versions untouched');
  const l = JSON.parse(read('desktop/package-lock.json'));
  assert.equal(l.version, '1.2.5');
  assert.equal(l.packages[''].version, '1.2.5');
  assert.equal(l.packages['node_modules/a'].version, '1.2.4');
  assert.equal((read('backend/app/main.py').match(/1\.2\.5/g) || []).length, 2);
  assert.match(read('CHANGELOG.md'), /## \[1\.2\.5\] - 2026-12-01/);
});

test('a dry run writes nothing', () => {
  const root = mkdtempSync(join(tmpdir(), 'cg-release-'));
  writeFileSync(join(root, 'package.json'), '{\n  "version": "1.2.4"\n}\n');
  writeFileSync(join(root, 'CHANGELOG.md'), CHANGELOG);
  const changed = applyVersion(root, '1.2.5', 'd', { write: false });
  assert.deepEqual(changed, ['package.json', 'CHANGELOG.md']);
  assert.match(readFileSync(join(root, 'package.json'), 'utf8'), /1\.2\.4/);
});
