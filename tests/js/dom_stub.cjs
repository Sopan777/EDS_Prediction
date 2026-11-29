/**
 * tests/js/dom_stub.cjs
 * =====================
 * Minimal browser stand-in for loading the page scripts in static/js with
 * node:vm. No jsdom dependency: every element is a permissive stub that
 * records innerHTML / textContent writes, so a test can search everything a
 * script rendered.
 */
'use strict';

const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.resolve(__dirname, '..', '..');

function makeStorage(initial) {
  const data = new Map(Object.entries(initial || {}));
  return {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => { data.set(k, String(v)); },
    removeItem: (k) => { data.delete(k); },
    clear: () => data.clear(),
    key: (i) => Array.from(data.keys())[i] ?? null,
    get length() { return data.size; },
    _dump: () => Object.fromEntries(data),
  };
}

function makeClassList() {
  const set = new Set();
  return {
    add: (...c) => c.forEach((x) => set.add(x)),
    remove: (...c) => c.forEach((x) => set.delete(x)),
    toggle: (c, force) => {
      const on = force === undefined ? !set.has(c) : !!force;
      if (on) set.add(c); else set.delete(c);
      return on;
    },
    contains: (c) => set.has(c),
  };
}

function createDom() {
  const writes = [];
  const byId = new Map();

  function makeElement(id, tag) {
    const el = {
      id: id || '',
      tagName: (tag || 'div').toUpperCase(),
      _innerHTML: '',
      _textContent: '',
      value: '',
      checked: false,
      disabled: false,
      style: {},
      dataset: {},
      children: [],
      classList: makeClassList(),
      addEventListener() {},
      removeEventListener() {},
      appendChild(c) { this.children.push(c); return c; },
      removeChild(c) { return c; },
      insertBefore(c) { return c; },
      replaceChildren() {},
      prepend() {},
      append() {},
      querySelector() { return makeElement(); },
      querySelectorAll() { return []; },
      getElementsByTagName() { return []; },
      getElementsByClassName() { return []; },
      setAttribute(k, v) { this[`attr:${k}`] = v; },
      getAttribute(k) { return this[`attr:${k}`] ?? null; },
      removeAttribute() {},
      hasAttribute() { return false; },
      insertAdjacentHTML(_pos, html) { this._innerHTML += String(html); writes.push(String(html)); },
      remove() {},
      focus() {},
      blur() {},
      click() {},
      scrollIntoView() {},
      closest() { return null; },
      contains() { return false; },
      getBoundingClientRect() { return { top: 0, left: 0, width: 0, height: 0, bottom: 0, right: 0 }; },
    };
    Object.defineProperty(el, 'innerHTML', {
      get() { return this._innerHTML; },
      set(v) { this._innerHTML = String(v); writes.push(String(v)); },
    });
    Object.defineProperty(el, 'outerHTML', { get() { return this._innerHTML; } });
    Object.defineProperty(el, 'textContent', {
      get() { return this._textContent; },
      set(v) { this._textContent = String(v); writes.push(String(v)); },
    });
    Object.defineProperty(el, 'innerText', {
      get() { return this._textContent; },
      set(v) { this._textContent = String(v); writes.push(String(v)); },
    });
    return el;
  }

  const listeners = {};
  const document = {
    cookie: '',
    readyState: 'loading',
    body: makeElement('body', 'body'),
    documentElement: makeElement('html', 'html'),
    head: makeElement('head', 'head'),
    getElementById(id) {
      if (!byId.has(id)) byId.set(id, makeElement(id));
      return byId.get(id);
    },
    createElement: (tag) => makeElement('', tag),
    createTextNode: (t) => ({ textContent: String(t) }),
    createDocumentFragment: () => makeElement('', 'fragment'),
    querySelector() { return makeElement(); },
    querySelectorAll() { return []; },
    getElementsByClassName() { return []; },
    addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
    removeEventListener() {},
  };
  return { document, writes, byId, listeners };
}

/**
 * Load scripts (paths relative to the repo root) into one fresh context.
 * Returns {ctx, dom, sessionStorage, errors, fire(type)}.
 */
function loadPage(scripts, { globals = {}, session = {}, fetchImpl } = {}) {
  const dom = createDom();
  const errors = [];
  const sessionStorage = makeStorage(session);
  const localStorage = makeStorage({});
  const consoleStub = {
    log() {}, info() {}, debug() {}, table() {},
    warn: (...a) => errors.push(['warn', a.map(String).join(' ')]),
    error: (...a) => errors.push(['error', a.map(String).join(' ')]),
  };
  const ctx = {
    document: dom.document,
    sessionStorage,
    localStorage,
    console: consoleStub,
    navigator: { userAgent: 'node', clipboard: { writeText: async () => {} } },
    location: { href: 'http://testserver/', pathname: '/', search: '', hash: '', reload() {} },
    history: { pushState() {}, replaceState() {} },
    fetch: fetchImpl || (async () => ({ ok: false, json: async () => ({}) })),
    setTimeout: (fn) => { try { fn(); } catch (e) { errors.push(['timeout', String(e && e.stack || e)]); } return 0; },
    clearTimeout() {},
    setInterval: () => 0,
    clearInterval() {},
    requestAnimationFrame: (fn) => { try { fn(0); } catch (e) { errors.push(['raf', String(e)]); } return 0; },
    performance: { now: () => 0 },
    alert() {},
    confirm: () => true,
    prompt: () => null,
    Blob: class { constructor(parts) { this.parts = parts; } },
    URL: { createObjectURL: () => 'blob:x', revokeObjectURL() {} },
    URLSearchParams,
    FormData: class { append() {} },
    Event: class { constructor(t) { this.type = t; } },
    CustomEvent: class { constructor(t, o) { this.type = t; this.detail = o && o.detail; } },
    MutationObserver: class { observe() {} disconnect() {} },
    IntersectionObserver: class { observe() {} disconnect() {} },
    getComputedStyle: () => ({}),
    addEventListener() {},
    removeEventListener() {},
    matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
    Chart: class { constructor() {} destroy() {} update() {} },
    ...globals,
  };
  ctx.window = ctx;
  ctx.self = ctx;
  ctx.globalThis = ctx;
  vm.createContext(ctx);
  for (const rel of scripts) {
    const file = path.join(ROOT, rel);
    const code = fs.readFileSync(file, 'utf8');
    vm.runInContext(code, ctx, { filename: rel });
  }
  function fire(type) {
    for (const fn of dom.listeners[type] || []) {
      try { fn({ type }); } catch (e) { errors.push(['listener', String(e && e.stack || e)]); }
    }
  }
  return { ctx, dom, sessionStorage, errors, fire };
}

module.exports = { loadPage, createDom, makeStorage, ROOT };
