#!/usr/bin/env python3
"""Browser-based viewer for Craigslist scanner listings.

Navigate with arrow keys, like with Enter, archive with Delete/Backspace.
Run this and open http://localhost:8111 in your browser.
"""

import csv
import json
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse

PROJECT_DIR = Path(__file__).parent
CSV_FILE = PROJECT_DIR / "listings.csv"
ARCHIVE_FILE = PROJECT_DIR / "archived.csv"
LIKED_FILE = PROJECT_DIR / "liked.csv"

CSV_COLUMNS = [
    "id", "date_found", "title", "price", "location", "address",
    "utilities_included", "details_snippet", "images", "url",
]

HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>CL Scanner</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }

  body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, sans-serif;
    background: #0f0f0f;
    color: #e0e0e0;
    height: 100vh;
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }

  /* --- Top bar with tabs --- */
  .top-bar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0 24px;
    background: #1a1a1a;
    border-bottom: 1px solid #2a2a2a;
    flex-shrink: 0;
    height: 48px;
  }

  .tabs {
    display: flex;
    gap: 0;
    height: 100%;
  }

  .tab {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 0 20px;
    font-size: 13px;
    font-weight: 500;
    color: #666;
    cursor: pointer;
    border-bottom: 2px solid transparent;
    transition: color 0.15s, border-color 0.15s;
    height: 100%;
  }
  .tab:hover { color: #aaa; }
  .tab.active { color: #e0e0e0; border-bottom-color: #e0e0e0; }
  .tab.active.tab-main { color: #60a5fa; border-bottom-color: #60a5fa; }
  .tab.active.tab-liked { color: #4ade80; border-bottom-color: #4ade80; }
  .tab.active.tab-archived { color: #f87171; border-bottom-color: #f87171; }

  .tab-badge {
    font-size: 11px;
    padding: 1px 6px;
    border-radius: 10px;
    background: #2a2a2a;
    color: #888;
    font-weight: 600;
  }
  .tab.active .tab-badge { background: #333; }

  .counter {
    font-size: 14px; color: #666;
    font-variant-numeric: tabular-nums;
  }
  .counter strong { color: #e0e0e0; }

  /* --- Main layout --- */
  .main-area {
    flex: 1;
    display: flex;
    overflow: hidden;
    position: relative;
  }

  /* --- Image gallery (left half) --- */
  .gallery {
    width: 50%;
    background: #111;
    display: flex;
    flex-direction: column;
    position: relative;
    flex-shrink: 0;
  }

  .gallery-main {
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow: hidden;
    position: relative;
  }

  .gallery-main img {
    max-width: 100%;
    max-height: 100%;
    object-fit: contain;
    border-radius: 4px;
  }

  .gallery-no-img { color: #444; font-size: 16px; }

  .gallery-nav {
    position: absolute;
    top: 50%;
    transform: translateY(-50%);
    width: 36px; height: 36px;
    display: flex; align-items: center; justify-content: center;
    border-radius: 50%;
    background: rgba(0,0,0,0.6);
    color: #aaa; font-size: 18px;
    cursor: pointer; border: none; z-index: 2;
  }
  .gallery-nav:hover { background: rgba(0,0,0,0.8); color: #fff; }
  .gallery-nav.prev { left: 8px; }
  .gallery-nav.next { right: 8px; }

  .gallery-counter {
    text-align: center; padding: 6px;
    font-size: 12px; color: #555; background: #111;
  }

  .gallery-thumbs {
    display: flex; gap: 4px; padding: 6px 8px;
    overflow-x: auto; background: #0f0f0f; flex-shrink: 0;
  }

  .gallery-thumbs img {
    width: 48px; height: 48px;
    object-fit: cover; border-radius: 4px;
    cursor: pointer; opacity: 0.5;
    transition: opacity 0.15s; flex-shrink: 0;
  }
  .gallery-thumbs img.active { opacity: 1; outline: 2px solid #60a5fa; }
  .gallery-thumbs img:hover { opacity: 0.8; }

  /* --- Card (right half) --- */
  .card-area {
    width: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 24px;
    position: relative;
  }

  .card {
    background: #1a1a1a;
    border: 1px solid #2a2a2a;
    border-radius: 12px;
    max-width: 560px; width: 100%;
    padding: 28px;
    transition: transform 0.15s ease, opacity 0.15s ease;
    max-height: calc(100vh - 140px);
    overflow-y: auto;
  }

  .card.slide-left { transform: translateX(-60px); opacity: 0; }
  .card.slide-right { transform: translateX(60px); opacity: 0; }
  .card.archive-out { transform: translateY(40px) scale(0.95); opacity: 0; }

  .card-price { font-size: 42px; font-weight: 700; color: #fff; margin-bottom: 8px; line-height: 1; }
  .card-title { font-size: 18px; font-weight: 500; color: #ccc; margin-bottom: 16px; line-height: 1.3; }

  .card-meta {
    display: grid;
    grid-template-columns: auto 1fr;
    gap: 5px 14px; margin-bottom: 16px; font-size: 13px;
  }
  .card-meta .label { color: #666; text-align: right; white-space: nowrap; }
  .card-meta .value { color: #bbb; }
  .card-meta .value.utilities-yes { color: #4ade80; font-weight: 600; }

  .card-snippet {
    font-size: 13px; color: #777; line-height: 1.5;
    border-top: 1px solid #2a2a2a; padding-top: 14px;
    overflow-y: auto; user-select: text; cursor: text;
  }

  .copy-btn {
    display: inline-flex; align-items: center; justify-content: center;
    width: 22px; height: 22px;
    background: #2a2a2a; border: 1px solid #3a3a3a; border-radius: 4px;
    color: #888; font-size: 12px; cursor: pointer;
    margin-left: 6px; vertical-align: middle;
    transition: background 0.15s, color 0.15s;
  }
  .copy-btn:hover { background: #3a3a3a; color: #ccc; }
  .copy-btn.copied { background: #16a34a; color: #fff; border-color: #16a34a; }

  .card-link {
    display: inline-block; margin-top: 14px;
    color: #60a5fa; text-decoration: none; font-size: 13px;
    opacity: 0.7; transition: opacity 0.15s;
  }
  .card-link:hover { opacity: 1; text-decoration: underline; }

  /* --- Bottom bar --- */
  .bottom-bar {
    display: flex; justify-content: center; gap: 28px;
    padding: 12px 24px;
    background: #1a1a1a; border-top: 1px solid #2a2a2a; flex-shrink: 0;
  }
  .key-hint { display: flex; align-items: center; gap: 6px; font-size: 12px; color: #555; }
  kbd {
    display: inline-block; padding: 2px 6px; background: #2a2a2a;
    border: 1px solid #3a3a3a; border-radius: 4px;
    font-family: inherit; font-size: 11px; color: #999; line-height: 1.4;
  }

  .empty-state { text-align: center; color: #555; font-size: 18px; }

  .toast {
    position: fixed; bottom: 70px; left: 50%;
    transform: translateX(-50%) translateY(20px);
    padding: 8px 20px; border-radius: 8px;
    font-size: 14px; font-weight: 500;
    opacity: 0; transition: opacity 0.2s, transform 0.2s;
    pointer-events: none; z-index: 10; color: white;
  }
  .toast.show { opacity: 1; transform: translateX(-50%) translateY(0); }
  .toast.archive { background: #dc2626; }
  .toast.liked { background: #16a34a; }
  .toast.info { background: #2563eb; }

  .listing-nav {
    position: absolute; top: 50%; transform: translateY(-50%);
    width: 44px; height: 44px;
    display: flex; align-items: center; justify-content: center;
    border-radius: 50%; background: #1a1a1a;
    border: 1px solid #2a2a2a; color: #666;
    font-size: 18px; cursor: pointer;
    transition: background 0.15s, color 0.15s;
  }
  .listing-nav:hover { background: #2a2a2a; color: #ccc; }
  .listing-nav.left { left: 8px; }
  .listing-nav.right { right: 8px; }
</style>
</head>
<body>

<div class="top-bar">
  <div class="tabs">
    <div class="tab tab-main active" data-tab="main" onclick="switchTab('main')">
      Main <span class="tab-badge" id="badge-main">0</span>
    </div>
    <div class="tab tab-liked" data-tab="liked" onclick="switchTab('liked')">
      Liked <span class="tab-badge" id="badge-liked">0</span>
    </div>
    <div class="tab tab-archived" data-tab="archived" onclick="switchTab('archived')">
      Archived <span class="tab-badge" id="badge-archived">0</span>
    </div>
  </div>
  <div class="counter" id="counter"></div>
</div>

<div class="main-area">
  <div class="gallery" id="gallery"></div>
  <div class="card-area">
    <div class="listing-nav left" onclick="navigate(-1)">&#8592;</div>
    <div class="card" id="card"></div>
    <div class="listing-nav right" onclick="navigate(1)">&#8594;</div>
  </div>
</div>

<div class="toast" id="toast"></div>

<div class="bottom-bar" id="bottom-bar"></div>

<script>
let listings = [];
let index = 0;
let imgIndex = 0;
let currentTab = 'main';

function showToast(msg, type) {
  const toast = document.getElementById('toast');
  toast.textContent = msg;
  toast.className = 'toast ' + type + ' show';
  setTimeout(() => { toast.className = 'toast'; }, 1200);
}

function parseImgs(rows) {
  rows.forEach(l => {
    if (typeof l.images === 'string' && l.images) {
      l._imgs = l.images.split('|').filter(Boolean);
    } else {
      l._imgs = [];
    }
  });
  return rows;
}

async function fetchTab(tab) {
  const endpoint = tab === 'main' ? '/api/listings' : '/api/' + tab;
  const res = await fetch(endpoint);
  return parseImgs(await res.json());
}

async function updateBadges() {
  const [main, liked, archived] = await Promise.all([
    fetch('/api/listings').then(r => r.json()),
    fetch('/api/liked').then(r => r.json()),
    fetch('/api/archived').then(r => r.json()),
  ]);
  document.getElementById('badge-main').textContent = main.length;
  document.getElementById('badge-liked').textContent = liked.length;
  document.getElementById('badge-archived').textContent = archived.length;
}

async function switchTab(tab) {
  currentTab = tab;
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelector('.tab[data-tab="' + tab + '"]').classList.add('active');
  listings = await fetchTab(tab);
  index = 0;
  imgIndex = 0;
  render();
  renderBottomBar();
}

function renderBottomBar() {
  const bar = document.getElementById('bottom-bar');
  bar.replaceChildren();
  const hints = [
    ['\u2190', 'Prev'],
    ['\u2192', 'Next'],
  ];
  if (currentTab === 'main') {
    hints.push(['Enter', 'Like']);
    hints.push(['Del', 'Archive']);
  } else if (currentTab === 'liked') {
    hints.push(['Del', 'Unlike']);
  } else {
    hints.push(['Del', 'Unarchive']);
  }
  hints.push(['O', 'Open CL']);
  hints.push(['P', 'Copy Addr']);
  hints.push(['W / S', 'Photos']);
  hints.push(['1', 'Main']);
  hints.push(['2', 'Liked']);
  hints.push(['3', 'Archived']);

  hints.forEach(([key, label]) => {
    const hint = document.createElement('div');
    hint.className = 'key-hint';
    key.split(' / ').forEach((k, i) => {
      if (i > 0) hint.appendChild(document.createTextNode(' / '));
      const kbd = document.createElement('kbd');
      kbd.textContent = k;
      hint.appendChild(kbd);
    });
    hint.appendChild(document.createTextNode(' ' + label));
    bar.appendChild(hint);
  });
}

async function load() {
  listings = await fetchTab('main');
  index = 0;
  imgIndex = 0;
  render();
  updateBadges();
  renderBottomBar();
}

function el(tag, attrs, children) {
  const e = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (k === 'className') e.className = v;
      else if (k === 'src' || k === 'href' || k === 'target' || k === 'rel') e.setAttribute(k, v);
      else e[k] = v;
    }
  }
  if (typeof children === 'string') {
    e.textContent = children;
  } else if (Array.isArray(children)) {
    children.forEach(c => { if (c) e.appendChild(c); });
  }
  return e;
}

function renderGallery(imgs) {
  const gallery = document.getElementById('gallery');
  gallery.replaceChildren();

  if (!imgs || imgs.length === 0) {
    const main = el('div', {className: 'gallery-main'});
    main.appendChild(el('div', {className: 'gallery-no-img'}, 'No photos'));
    gallery.appendChild(main);
    return;
  }

  if (imgIndex >= imgs.length) imgIndex = imgs.length - 1;
  if (imgIndex < 0) imgIndex = 0;

  const mainWrap = el('div', {className: 'gallery-main'});
  mainWrap.appendChild(el('img', {src: imgs[imgIndex]}));

  if (imgs.length > 1) {
    const prev = el('button', {className: 'gallery-nav prev'});
    prev.textContent = '\u2039';
    prev.addEventListener('click', (e) => { e.stopPropagation(); imgNav(-1); });
    mainWrap.appendChild(prev);

    const next = el('button', {className: 'gallery-nav next'});
    next.textContent = '\u203A';
    next.addEventListener('click', (e) => { e.stopPropagation(); imgNav(1); });
    mainWrap.appendChild(next);
  }

  gallery.appendChild(mainWrap);
  gallery.appendChild(el('div', {className: 'gallery-counter'}, (imgIndex + 1) + ' / ' + imgs.length));

  if (imgs.length > 1) {
    const thumbs = el('div', {className: 'gallery-thumbs'});
    imgs.forEach((url, i) => {
      const thumbUrl = url.replace('_600x450.jpg', '_50x50c.jpg');
      const img = el('img', {
        src: thumbUrl,
        className: i === imgIndex ? 'active' : '',
      });
      img.addEventListener('click', () => { imgIndex = i; renderGallery(imgs); });
      thumbs.appendChild(img);
    });
    gallery.appendChild(thumbs);
  }
}

function imgNav(dir) {
  if (listings.length === 0) return;
  const imgs = listings[index]._imgs;
  if (!imgs || imgs.length === 0) return;
  imgIndex = Math.max(0, Math.min(imgs.length - 1, imgIndex + dir));
  renderGallery(imgs);
}

function copyText(text, btn) {
  if (!text || text === '\u2014') return;
  navigator.clipboard.writeText(text).then(() => {
    showToast('Copied', 'liked');
    if (btn) {
      btn.classList.add('copied');
      setTimeout(() => btn.classList.remove('copied'), 1000);
    }
  });
}

function makeCopyableValue(text, extraClass) {
  const span = el('span', {className: extraClass || 'value'});
  span.appendChild(document.createTextNode(text || '\u2014'));
  if (text && text !== '\u2014') {
    const btn = el('button', {className: 'copy-btn'});
    btn.textContent = '\u2398';
    btn.title = 'Copy';
    btn.addEventListener('click', (e) => { e.stopPropagation(); copyText(text, btn); });
    span.appendChild(btn);
  }
  return span;
}

function render() {
  const counter = document.getElementById('counter');
  const card = document.getElementById('card');
  card.replaceChildren();

  if (listings.length === 0) {
    counter.textContent = '0 listings';
    const label = currentTab === 'main' ? 'No new listings to review'
      : currentTab === 'liked' ? 'No liked listings yet'
      : 'No archived listings';
    card.appendChild(el('div', {className: 'empty-state'}, label));
    renderGallery([]);
    return;
  }

  if (index < 0) index = 0;
  if (index >= listings.length) index = listings.length - 1;

  const l = listings[index];
  imgIndex = 0;

  counter.replaceChildren();
  counter.appendChild(el('strong', null, String(index + 1)));
  counter.appendChild(document.createTextNode(' of '));
  counter.appendChild(el('strong', null, String(listings.length)));

  const hasUtils = l.utilities_included && l.utilities_included !== 'No';
  const priceStr = l.price ? '$' + Number(l.price).toLocaleString() : '$?';

  // Price with copy
  const priceEl = el('div', {className: 'card-price'});
  priceEl.appendChild(document.createTextNode(priceStr));
  const priceCopy = el('button', {className: 'copy-btn'});
  priceCopy.textContent = '\u2398';
  priceCopy.style.fontSize = '14px';
  priceCopy.style.verticalAlign = 'super';
  priceCopy.addEventListener('click', (e) => { e.stopPropagation(); copyText(priceStr, priceCopy); });
  priceEl.appendChild(priceCopy);

  // Title with copy
  const titleEl = el('div', {className: 'card-title'});
  titleEl.appendChild(document.createTextNode(l.title));
  const titleCopy = el('button', {className: 'copy-btn'});
  titleCopy.textContent = '\u2398';
  titleCopy.addEventListener('click', (e) => { e.stopPropagation(); copyText(l.title, titleCopy); });
  titleEl.appendChild(titleCopy);

  const metaEl = el('div', {className: 'card-meta'});

  const metaRows = [
    ['Address', l.address, ''],
    ['Location', l.location, ''],
    ['Utilities', hasUtils ? l.utilities_included : 'Not mentioned', hasUtils ? 'value utilities-yes' : ''],
    ['Photos', l._imgs.length > 0 ? l._imgs.length + ' photos' : 'None', ''],
    ['Found', l.date_found, ''],
    ['URL', l.url, ''],
  ];

  metaRows.forEach(([label, value, extraClass]) => {
    metaEl.appendChild(el('span', {className: 'label'}, label));
    metaEl.appendChild(makeCopyableValue(value, extraClass || 'value'));
  });

  const link = el('a', {
    className: 'card-link',
    href: l.url,
    target: '_blank',
    rel: 'noopener',
  }, 'Open on Craigslist \u2192');

  card.appendChild(priceEl);
  card.appendChild(titleEl);
  card.appendChild(metaEl);
  if (l.details_snippet) {
    const snippetWrap = el('div', {className: 'card-snippet'});
    snippetWrap.appendChild(document.createTextNode(l.details_snippet));
    const snippetCopy = el('button', {className: 'copy-btn'});
    snippetCopy.textContent = '\u2398';
    snippetCopy.style.float = 'right';
    snippetCopy.addEventListener('click', (e) => { e.stopPropagation(); copyText(l.details_snippet, snippetCopy); });
    snippetWrap.prepend(snippetCopy);
    card.appendChild(snippetWrap);
  }
  card.appendChild(link);
  renderGallery(l._imgs);
}

function navigate(dir) {
  if (listings.length === 0) return;
  const card = document.getElementById('card');
  card.classList.add(dir > 0 ? 'slide-left' : 'slide-right');
  setTimeout(() => {
    index = Math.max(0, Math.min(listings.length - 1, index + dir));
    card.classList.remove('slide-left', 'slide-right');
    render();
  }, 120);
}

async function like() {
  if (listings.length === 0 || currentTab !== 'main') return;
  const l = listings[index];
  const card = document.getElementById('card');
  card.classList.add('archive-out');

  showToast('Liked!', 'liked');

  await fetch('/api/like', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id: l.id }),
  });

  listings.splice(index, 1);
  if (index >= listings.length) index = listings.length - 1;

  setTimeout(() => {
    card.classList.remove('archive-out');
    render();
    updateBadges();
  }, 150);
}

async function archive() {
  if (listings.length === 0) return;
  const l = listings[index];
  const card = document.getElementById('card');
  card.classList.add('archive-out');

  if (currentTab === 'main') {
    showToast('Archived', 'archive');
    await fetch('/api/archive', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: l.id }),
    });
  } else if (currentTab === 'liked') {
    showToast('Unliked \u2192 Main', 'info');
    await fetch('/api/move', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: l.id, from: 'liked', to: 'main' }),
    });
  } else if (currentTab === 'archived') {
    showToast('Unarchived \u2192 Main', 'info');
    await fetch('/api/move', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: l.id, from: 'archived', to: 'main' }),
    });
  }

  listings.splice(index, 1);
  if (index >= listings.length) index = listings.length - 1;

  setTimeout(() => {
    card.classList.remove('archive-out');
    render();
    updateBadges();
  }, 150);
}

function openListing() {
  if (listings.length === 0) return;
  window.open(listings[index].url, '_blank');
}

function copyAddress() {
  if (listings.length === 0) return;
  const addr = listings[index].address;
  if (!addr) { showToast('No address', 'archive'); return; }
  navigator.clipboard.writeText(addr).then(() => { showToast('Address copied', 'liked'); });
}

document.addEventListener('keydown', (e) => {
  if (e.key === 'ArrowLeft') { e.preventDefault(); navigate(-1); }
  else if (e.key === 'ArrowRight') { e.preventDefault(); navigate(1); }
  else if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); archive(); }
  else if (e.key === 'o' || e.key === 'O') { e.preventDefault(); openListing(); }
  else if (e.key === 'p' || e.key === 'P') { e.preventDefault(); copyAddress(); }
  else if (e.key === 'Enter') { e.preventDefault(); like(); }
  else if (e.key === 'w' || e.key === 'W' || e.key === 'ArrowUp') { e.preventDefault(); imgNav(-1); }
  else if (e.key === 's' || e.key === 'S' || e.key === 'ArrowDown') { e.preventDefault(); imgNav(1); }
  else if (e.key === '1') { e.preventDefault(); switchTab('main'); }
  else if (e.key === '2') { e.preventDefault(); switchTab('liked'); }
  else if (e.key === '3') { e.preventDefault(); switchTab('archived'); }
});

load();
</script>
</body>
</html>
"""


def read_csv(path):
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, columns):
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def append_csv(path, row, columns):
    exists = path.exists()
    with open(path, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        if not exists:
            writer.writeheader()
        writer.writerow(row)


FILE_MAP = {
    "main": CSV_FILE,
    "liked": LIKED_FILE,
    "archived": ARCHIVE_FILE,
}


class Handler(BaseHTTPRequestHandler):
    def _json_response(self, data, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/listings":
            self._json_response(read_csv(CSV_FILE))
        elif path == "/api/liked":
            self._json_response(read_csv(LIKED_FILE))
        elif path == "/api/archived":
            self._json_response(read_csv(ARCHIVE_FILE))
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(HTML.encode())

    def do_POST(self):
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length)) if length else {}
        listing_id = body.get("id")

        if path == "/api/like":
            # Move from main to liked
            rows = read_csv(CSV_FILE)
            target = None
            remaining = []
            for r in rows:
                if r["id"] == listing_id and target is None:
                    target = r
                else:
                    remaining.append(r)
            if target:
                write_csv(CSV_FILE, remaining, CSV_COLUMNS)
                append_csv(LIKED_FILE, target, CSV_COLUMNS)
            self._json_response({"ok": True})

        elif path == "/api/archive":
            # Move from main to archived
            rows = read_csv(CSV_FILE)
            target = None
            remaining = []
            for r in rows:
                if r["id"] == listing_id and target is None:
                    target = r
                else:
                    remaining.append(r)
            if target:
                write_csv(CSV_FILE, remaining, CSV_COLUMNS)
                append_csv(ARCHIVE_FILE, target, CSV_COLUMNS)
            self._json_response({"ok": True})

        elif path == "/api/move":
            # Move listing between any two lists
            src = body.get("from")
            dst = body.get("to")
            src_file = FILE_MAP.get(src)
            dst_file = FILE_MAP.get(dst)
            if src_file and dst_file:
                rows = read_csv(src_file)
                target = None
                remaining = []
                for r in rows:
                    if r["id"] == listing_id and target is None:
                        target = r
                    else:
                        remaining.append(r)
                if target:
                    write_csv(src_file, remaining, CSV_COLUMNS)
                    append_csv(dst_file, target, CSV_COLUMNS)
            self._json_response({"ok": True})

        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        pass


def main():
    port = 8111
    import os
    host = "0.0.0.0" if os.environ.get("DOCKER") else "127.0.0.1"
    server = HTTPServer((host, port), Handler)
    print(f"Viewer running at http://localhost:{port}")
    print("Press Ctrl+C to stop\n")
    try:
        webbrowser.open(f"http://localhost:{port}")
    except Exception:
        pass  # no browser in container
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        server.server_close()


if __name__ == "__main__":
    main()
