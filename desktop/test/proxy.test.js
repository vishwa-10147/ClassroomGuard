const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const os = require('node:os');
const fs = require('node:fs');
const {
  apiTarget, contentSecurityPolicy, forwardHeaders, isApiPath, normaliseServerUrl, staticFile,
} = require('../src/proxy');
const { createSecureStore } = require('../src/storage');

test('server address is reduced to an origin', () => {
  assert.equal(normaliseServerUrl('classroomguard.college.edu'), 'https://classroomguard.college.edu');
  assert.equal(normaliseServerUrl(' https://cg.example.edu/some/path/ '), 'https://cg.example.edu');
  assert.equal(normaliseServerUrl('http://10.0.5.20:3000'), 'http://10.0.5.20:3000');
});

test('bad server addresses are refused', () => {
  for (const bad of ['', 'ftp://x.edu', 'file:///etc/passwd', 'https://user:pw@x.edu', 'http://']) {
    assert.throws(() => normaliseServerUrl(bad), undefined, bad);
  }
});

test('only /api/ is forwarded, to the chosen server, query intact', () => {
  assert.equal(isApiPath('/api/v1/alerts'), true);
  assert.equal(isApiPath('/assets/index.js'), false);
  assert.equal(isApiPath('/apikeys'), false);
  assert.equal(
    apiTarget('https://cg.edu', 'app://classroomguard/api/v1/recordings/1/file?token=abc&download=true'),
    'https://cg.edu/api/v1/recordings/1/file?token=abc&download=true',
  );
});

test('origin and cookies are not forwarded; auth and range are', () => {
  const headers = new Headers({
    authorization: 'Bearer x', range: 'bytes=0-', origin: 'app://classroomguard', cookie: 'a=b', 'content-type': 'application/json',
  });
  assert.deepEqual(forwardHeaders(headers), { authorization: 'Bearer x', 'content-type': 'application/json', range: 'bytes=0-' });
});

test('static files cannot escape the web folder; SPA routes get index.html', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'cgweb-'));
  fs.writeFileSync(path.join(root, 'index.html'), '<html>');
  fs.mkdirSync(path.join(root, 'assets'));
  fs.writeFileSync(path.join(root, 'assets', 'app.js'), '');
  const exists = (p) => fs.existsSync(p) && fs.statSync(p).isFile();
  const index = path.join(root, 'index.html');
  assert.equal(staticFile(root, '/assets/app.js', exists), path.join(root, 'assets', 'app.js'));
  assert.equal(staticFile(root, '/alerts', exists), index);
  assert.equal(staticFile(root, '/', exists), index);
  assert.equal(staticFile(root, '/../../etc/passwd', exists), index);
  assert.equal(staticFile(root, '/%2e%2e/%2e%2e/etc/passwd', exists), index);
  assert.equal(staticFile(root, '/%E0%A4%A', exists), index);
});

test('CSP allows the live socket only to the chosen server', () => {
  const csp = contentSecurityPolicy('https://cg.edu');
  assert.match(csp, /connect-src 'self' wss:\/\/cg\.edu;/);
  assert.match(csp, /script-src 'self'/);
});

function fakeSafeStorage(available) {
  return {
    isEncryptionAvailable: () => available,
    encryptString: (s) => Buffer.from(`enc:${s}`),
    decryptString: (b) => b.toString().replace(/^enc:/, ''),
  };
}

test('tokens are stored encrypted on disk when the OS can encrypt', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cgsec-'));
  const store = createSecureStore(dir, fakeSafeStorage(true));
  store.set('token', 'secret-access-token');
  assert.equal(store.get('token'), 'secret-access-token');
  const raw = fs.readFileSync(path.join(dir, 'session.json'), 'utf8');
  assert.ok(!raw.includes('secret-access-token'));
  store.remove('token');
  assert.equal(store.get('token'), null);
});

test('without OS encryption tokens stay in memory only', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cgsec-'));
  const store = createSecureStore(dir, fakeSafeStorage(false));
  store.set('refresh_token', 'r');
  assert.equal(store.get('refresh_token'), 'r');
  assert.equal(fs.existsSync(path.join(dir, 'session.json')), false);
});
