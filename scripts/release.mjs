#!/usr/bin/env node
/**
 * Release ClassroomGuard with one command.
 *
 *   npm run release -- 1.2.5            set the version everywhere, commit and tag v1.2.5
 *   npm run release -- 1.2.5 --push     ...and push main and the tag (starts the Desktop release)
 *   npm run release -- 1.2.5 --dry-run  show what would change, change nothing
 *
 * Before running it, describe the changes under "## [Unreleased]" in CHANGELOG.md. That section
 * becomes the release notes. The version is written to package.json, desktop/package.json, both
 * package-lock.json files and backend/app/main.py, so the tag always matches the app (the
 * Desktop release workflow refuses a tag that does not).
 */
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const SEMVER = /^(\d+)\.(\d+)\.(\d+)$/;

export function compareVersions(a, b) {
  const pa = a.match(SEMVER).slice(1).map(Number);
  const pb = b.match(SEMVER).slice(1).map(Number);
  for (let i = 0; i < 3; i += 1) if (pa[i] !== pb[i]) return pa[i] - pb[i];
  return 0;
}

/** Move the "Unreleased" notes under a heading for `version`, leaving an empty Unreleased section. */
export function releaseChangelog(text, version, date) {
  const heading = /^## \[Unreleased\][^\n]*\n/m;
  const match = heading.exec(text);
  if (!match) throw new Error('CHANGELOG.md has no "## [Unreleased]" section. Add one describing the changes.');
  const start = match.index + match[0].length;
  const next = text.slice(start).search(/^## \[/m);
  const notes = (next === -1 ? text.slice(start) : text.slice(start, start + next)).trim();
  if (!notes) throw new Error('The "## [Unreleased]" section of CHANGELOG.md is empty. Describe the changes first.');
  if (new RegExp(`^## \\[${version.replace(/\./g, '\\.')}\\]`, 'm').test(text)) {
    throw new Error(`CHANGELOG.md already has a section for ${version}.`);
  }
  const rest = next === -1 ? '' : text.slice(start + next);
  return `${text.slice(0, match.index)}## [Unreleased]\n\n## [${version}] - ${date}\n\n${notes}\n\n${rest}`;
}

function setJsonVersion(text, version, lockfile) {
  const data = JSON.parse(text);
  data.version = version;
  if (lockfile && data.packages && data.packages['']) data.packages[''].version = version;
  const indent = text.match(/^\{\n(\s+)"/)?.[1] ?? '  ';
  return `${JSON.stringify(data, null, indent)}\n`;
}

function setPythonVersion(text, version) {
  const out = text
    .replace(/(version=")\d+\.\d+\.\d+(")/, `$1${version}$2`)
    .replace(/("version":\s*")\d+\.\d+\.\d+(")/, `$1${version}$2`);
  if ((out.match(new RegExp(`"${version.replace(/\./g, '\\.')}"`, 'g')) || []).length < 2) {
    throw new Error('backend/app/main.py: could not find both version strings.');
  }
  return out;
}

export const VERSION_FILES = [
  ['package.json', (t, v) => setJsonVersion(t, v, false)],
  ['package-lock.json', (t, v) => setJsonVersion(t, v, true)],
  ['desktop/package.json', (t, v) => setJsonVersion(t, v, false)],
  ['desktop/package-lock.json', (t, v) => setJsonVersion(t, v, true)],
  ['backend/app/main.py', setPythonVersion],
];

/** Write `version` to every version file and release the changelog. Returns the changed paths. */
export function applyVersion(root, version, date, { write = true } = {}) {
  const changed = [];
  for (const [path, update] of VERSION_FILES) {
    const file = join(root, path);
    if (!existsSync(file)) continue;
    const before = readFileSync(file, 'utf8');
    const after = update(before, version);
    if (after !== before) {
      if (write) writeFileSync(file, after);
      changed.push(path);
    }
  }
  const changelog = join(root, 'CHANGELOG.md');
  const released = releaseChangelog(readFileSync(changelog, 'utf8'), version, date);
  if (write) writeFileSync(changelog, released);
  changed.push('CHANGELOG.md');
  return changed;
}

function git(root, args, options = {}) {
  return execFileSync('git', args, { cwd: root, encoding: 'utf8', stdio: options.inherit ? 'inherit' : 'pipe' });
}

function fail(message) {
  console.error(`\n  ✗ ${message}\n`);
  process.exit(1);
}

function main(argv) {
  const root = resolve(fileURLToPath(new URL('..', import.meta.url)));
  const flags = new Set(argv.filter((a) => a.startsWith('--')));
  const [version] = argv.filter((a) => !a.startsWith('--'));
  const push = flags.has('--push');
  const dryRun = flags.has('--dry-run');

  if (!version || !SEMVER.test(version)) fail('Usage: npm run release -- <version> [--push] [--dry-run]   e.g. npm run release -- 1.2.5');
  const current = JSON.parse(readFileSync(join(root, 'package.json'), 'utf8')).version;
  if (compareVersions(version, current) <= 0) fail(`${version} must be higher than the current version ${current}.`);

  const tag = `v${version}`;
  if (git(root, ['tag', '--list', tag]).trim()) fail(`Tag ${tag} already exists. Pick the next version.`);
  if (push) {
    const remote = git(root, ['ls-remote', '--tags', 'origin', `refs/tags/${tag}`]).trim();
    if (remote) fail(`Tag ${tag} already exists on GitHub. Pick the next version.`);
  }
  const dirty = git(root, ['status', '--porcelain'])
    .split('\n')
    .filter(Boolean)
    .filter((line) => line.slice(3) !== 'CHANGELOG.md');
  if (dirty.length && !dryRun) {
    fail(`Commit or stash your changes first (only CHANGELOG.md may be uncommitted):\n    ${dirty.join('\n    ')}`);
  }
  const branch = git(root, ['rev-parse', '--abbrev-ref', 'HEAD']).trim();
  if (branch !== 'main') console.warn(`  ! You are on "${branch}", not main.`);

  const date = new Date().toISOString().slice(0, 10);
  let changed;
  try {
    changed = applyVersion(root, version, date, { write: !dryRun });
  } catch (error) {
    fail(error.message);
  }
  console.log(`\n  ${current} → ${version}${dryRun ? '  (dry run: nothing written)' : ''}`);
  for (const path of changed) console.log(`    updated ${path}`);
  if (dryRun) return;

  git(root, ['add', '--', ...changed]);
  git(root, ['commit', '-m', `Release ${version}`], { inherit: true });
  git(root, ['tag', '-a', tag, '-m', `ClassroomGuard ${version}`]);
  console.log(`\n  Committed "Release ${version}" and tagged ${tag}.`);

  if (push) {
    git(root, ['push', 'origin', branch], { inherit: true });
    git(root, ['push', 'origin', tag], { inherit: true });
    console.log('\n  Pushed. GitHub Actions → "Desktop release" now builds and publishes the installers.\n');
  } else {
    console.log(`\n  To publish:  git push origin ${branch} && git push origin ${tag}\n`);
  }
}

if (process.argv[1] && resolve(process.argv[1]) === resolve(fileURLToPath(import.meta.url))) {
  main(process.argv.slice(2));
}
