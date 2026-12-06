// Shared helpers: robots-aware polite fetching, text extraction, PII redaction, resumable JSONL output.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import * as cheerio from 'cheerio';

export const ROOT = path.resolve(import.meta.dirname, '..', '..');
export const CORPUS_DIR = path.join(ROOT, 'data', 'corpus');
const UA = 'Mozilla/5.0 (compatible; SupportCorpusBot/0.1; academic project; respects robots.txt)';

// ---------- robots.txt (User-agent: * only; supports * and $ wildcards) ----------
export async function loadRobots(origin) {
  const res = await fetch(origin + '/robots.txt', { headers: { 'user-agent': UA } });
  const rules = [];
  if (res.ok) {
    let applies = false;
    for (const raw of (await res.text()).split(/\r?\n/)) {
      const line = raw.split('#')[0].trim();
      const m = line.match(/^([A-Za-z-]+)\s*:\s*(.*)$/);
      if (!m) continue;
      const k = m[1].toLowerCase();
      if (k === 'user-agent') applies = m[2].trim() === '*';
      else if (applies && k === 'disallow' && m[2].trim()) rules.push(toRegex(m[2].trim()));
    }
  }
  return (url) => {
    const u = new URL(url);
    const p = u.pathname + u.search;
    return !rules.some((r) => r.test(p));
  };
}
const toRegex = (pat) =>
  new RegExp('^' + pat.replace(/[.+?^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '.*').replace(/\\\$$/, '$'));

// ---------- polite fetch with retry/backoff ----------
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export async function politeGet(url, { tries = 4, accept = 'text/html,application/xhtml+xml' } = {}) {
  for (let i = 0; i < tries; i++) {
    try {
      const res = await fetch(url, { headers: { 'user-agent': UA, accept }, redirect: 'follow', signal: AbortSignal.timeout(30000) });
      if (res.status === 429 || res.status >= 500) { await sleep(1500 * 2 ** i); continue; }
      if (res.status === 403) return { status: 403, text: '' }; // blocked: do not try to evade
      return { status: res.status, text: await res.text(), finalUrl: res.url };
    } catch (e) {
      if (i === tries - 1) return { status: 0, text: '', error: String(e.message || e) };
      await sleep(1000 * 2 ** i);
    }
  }
  return { status: 0, text: '', error: 'retries exhausted' };
}

// binary fetch (PDFs). Same rules: back off on 429/5xx, never evade a 403, refuse files above maxBytes.
export async function politeGetBytes(url, { tries = 3, maxBytes = 40e6 } = {}) {
  for (let i = 0; i < tries; i++) {
    try {
      const res = await fetch(url, { headers: { 'user-agent': UA, accept: 'application/pdf,*/*' }, redirect: 'follow', signal: AbortSignal.timeout(90000) });
      if (res.status === 429 || res.status >= 500) { await sleep(1500 * 2 ** i); continue; }
      if (res.status !== 200) return { status: res.status, bytes: null };
      if (Number(res.headers.get('content-length') || 0) > maxBytes) return { status: 413, bytes: null };
      const bytes = new Uint8Array(await res.arrayBuffer());
      return bytes.length > maxBytes ? { status: 413, bytes: null } : { status: 200, bytes, type: res.headers.get('content-type') || '' };
    } catch (e) {
      if (i === tries - 1) return { status: 0, bytes: null, error: String(e.message || e) };
      await sleep(1000 * 2 ** i);
    }
  }
  return { status: 0, bytes: null };
}

// ---------- extraction ----------
const DROP = 'script,style,noscript,svg,iframe,nav,header,footer,form,button,aside,[role=navigation],[class*=cookie],[class*=Cookie],[id*=cookie]';
export function extract(html, { selectors = ['article', 'main', '[role=main]', 'body'], drop = '' } = {}) {
  const $ = cheerio.load(html);
  const title = ($('meta[property="og:title"]').attr('content') || $('title').text() || $('h1').first().text() || '').trim();
  const description = ($('meta[name=description]').attr('content') || '').trim();
  $(DROP + (drop ? ',' + drop : '')).remove();
  let root = null;
  for (const s of selectors) { const el = $(s).first(); if (el.length && el.text().trim().length > 200) { root = el; break; } }
  if (!root) root = $('body');
  // keep headings as markdown-ish markers, table rows as "a | b | c"
  root.find('h1,h2,h3,h4').each((_, el) => { const t = $(el).text().trim(); $(el).replaceWith(`\n\n## ${t}\n`); });
  root.find('tr').each((_, el) => { const cells = $(el).find('th,td').map((__, c) => $(c).text().trim().replace(/\s+/g, ' ')).get(); $(el).replaceWith('\n' + cells.join(' | ') + '\n'); });
  root.find('li').each((_, el) => { $(el).prepend('\n- '); });
  root.find('p,div,br').each((_, el) => { $(el).append('\n'); });
  const text = root.text().replace(/[ \tÂ ]+/g, ' ').replace(/ ?\n ?/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
  return { title, description, text };
}

// ---------- PII redaction (project rule: no PII anywhere) ----------
const PII = [
  [/\b[A-Z]{5}[0-9]{4}[A-Z]\b/g, '[PAN]'],
  [/\b\d{4}\s?\d{4}\s?\d{4}\b/g, '[AADHAAR]'],
  [/(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)/g, '[PHONE]'],
  [/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g, '[EMAIL]'],
];
// Public company contact details are not personal data and are useful support facts; keep them.
const KEEP = ['support@groww.in', '9108800604', '9108800000']; // Groww's published customer-care numbers
export function redact(text) {
  let out = text;
  const stash = KEEP.map((k, i) => { const tok = `\u0000K${i}\u0000`; out = out.split(k).join(tok); return [tok, k]; });
  for (const [re, rep] of PII) out = out.replace(re, rep);
  for (const [tok, k] of stash) out = out.split(tok).join(k);
  return out;
}

// ---------- resumable JSONL sink ----------
export function openSink(name) {
  fs.mkdirSync(CORPUS_DIR, { recursive: true });
  const file = path.join(CORPUS_DIR, name + '.jsonl');
  const done = new Set();
  if (fs.existsSync(file)) for (const l of fs.readFileSync(file, 'utf8').split('\n')) { if (l) try { done.add(JSON.parse(l).url); } catch {} }
  const fd = fs.openSync(file, 'a');
  return {
    file, done,
    write(rec) { fs.writeSync(fd, JSON.stringify(rec) + '\n'); done.add(rec.url); },
    close() { fs.closeSync(fd); },
  };
}
export const sha = (s) => crypto.createHash('sha256').update(s).digest('hex').slice(0, 16);

// ---------- bounded-concurrency runner ----------
export async function pool(items, worker, { concurrency = 4, delayMs = 250 } = {}) {
  let i = 0, n = 0;
  const run = async () => {
    while (i < items.length) {
      const item = items[i++];
      await worker(item, ++n);
      await sleep(delayMs);
    }
  };
  await Promise.all(Array.from({ length: concurrency }, run));
}

// ---------- boilerplate learning: lines repeated on most pages of a source (menus, footers, disclaimers) ----------
export function learnBoilerplate(texts, minShare = 0.4) {
  const df = new Map();
  for (const t of texts) for (const l of new Set(t.split('\n').map((x) => x.trim()).filter(Boolean))) df.set(l, (df.get(l) || 0) + 1);
  const cut = Math.max(2, Math.floor(texts.length * minShare));
  return new Set([...df].filter(([, n]) => n >= cut).map(([l]) => l));
}
export function stripBoilerplate(text, bp) {
  return text.split('\n').filter((l) => !bp.has(l.trim())).join('\n').replace(/\n{3,}/g, '\n\n').trim();
}

