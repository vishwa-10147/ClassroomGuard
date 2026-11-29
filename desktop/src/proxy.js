// Pure helpers for the app:// protocol: serving the bundled web app and forwarding API calls
// to the chosen ClassroomGuard server. Kept free of Electron imports so they can be unit tested.
const path = require('node:path');

const APP_HOST = 'classroomguard';
const APP_ORIGIN = `app://${APP_HOST}`;

/** Normalise what the user typed into a server origin, or throw with a readable message. */
function normaliseServerUrl(input) {
  let value = String(input || '').trim();
  if (!value) throw new Error('Enter the address of your ClassroomGuard server.');
  const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(value);
  if (scheme && !/^https?$/i.test(scheme[1]) && value.includes('://')) {
    throw new Error('The address must start with https:// or http://');
  }
  if (!/^https?:\/\//i.test(value)) value = `https://${value}`;
  let url;
  try {
    url = new URL(value);
  } catch {
    throw new Error('That is not a valid web address.');
  }
  if (url.protocol !== 'https:' && url.protocol !== 'http:') {
    throw new Error('The address must start with https:// or http://');
  }
  if (url.username || url.password) throw new Error('Do not put a username or password in the address.');
  if (!url.hostname) throw new Error('That is not a valid web address.');
  return url.origin; // scheme://host[:port], no path or trailing slash
}

function isPlainHttp(serverUrl) {
  return new URL(serverUrl).protocol === 'http:';
}

/** API paths that are forwarded to the server. Anything else is served from the bundled app. */
function isApiPath(pathname) {
  return pathname.startsWith('/api/');
}

function apiTarget(serverUrl, requestUrl) {
  const url = new URL(requestUrl);
  return `${serverUrl}${url.pathname}${url.search}`;
}

/** Request headers passed on to the server; the app:// origin and cookies are not. */
const FORWARDED_HEADERS = ['accept', 'authorization', 'content-type', 'range', 'if-none-match', 'if-modified-since'];

function forwardHeaders(headers) {
  const out = {};
  for (const name of FORWARDED_HEADERS) {
    const value = headers.get(name);
    if (value) out[name] = value;
  }
  return out;
}

/** File in the bundled web app for an app:// path; unknown paths get index.html (SPA routes). */
function staticFile(webRoot, pathname, exists) {
  let decoded;
  try {
    decoded = decodeURIComponent(pathname);
  } catch {
    return path.join(webRoot, 'index.html');
  }
  const candidate = path.normalize(path.join(webRoot, decoded));
  const root = path.normalize(webRoot + path.sep);
  if (!candidate.startsWith(root)) return path.join(webRoot, 'index.html');
  if (decoded !== '/' && exists(candidate)) return candidate;
  return path.join(webRoot, 'index.html');
}

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.webmanifest': 'application/manifest+json',
};

function mimeType(file) {
  return MIME_TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream';
}

/** Same policy as the website (nginx.conf), with the live-alert socket limited to the chosen server. */
function contentSecurityPolicy(serverUrl) {
  const socket = serverUrl.replace(/^http/, 'ws');
  return [
    "default-src 'self'",
    `connect-src 'self' ${socket}`,
    "img-src 'self' data: blob:",
    "media-src 'self' blob:",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' data: https://fonts.gstatic.com",
    "script-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "frame-ancestors 'none'",
  ].join('; ');
}

module.exports = {
  APP_HOST,
  APP_ORIGIN,
  apiTarget,
  contentSecurityPolicy,
  forwardHeaders,
  isApiPath,
  isPlainHttp,
  mimeType,
  normaliseServerUrl,
  staticFile,
};
