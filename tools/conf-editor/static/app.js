'use strict';

/** @brief Global UI state. pending[fid] maps key -> {op:'set'|'reset', value}. */
const S = {
  files: [],
  data: {},
  pending: {},
  invalid: new Set(),
  file: null,
  view: { kind: 'essentials' },
  search: '',
  open: new Set(),
  raw: new Set(),
  fam: {},
};

const $ = (sel, root = document) => root.querySelector(sel);
const NUM_RE = /^-?\d+(\.\d+)?$/;
const ITEM_DB = 'https://database.turtle-wow.org/?item=';

/** @brief HTML-escape any value. */
function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

/** @brief Escape a string for use inside a RegExp. */
function escRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }

/** @brief JSON fetch helper; POSTs carry the header the server requires. */
async function api(path, body) {
  const opt = body ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Conf-Editor': '1' }, body: JSON.stringify(body) } : {};
  const r = await fetch(path, opt);
  const j = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
  if (!r.ok) { const err = new Error(j.error || `HTTP ${r.status}`); err.status = r.status; throw err; }
  return j;
}

/* ------------------------------------------------------------------ model */

/** @brief Index a file payload for fast lookups and searching. */
function prepare(p) {
  p.byKey = new Map();
  p.byGroup = new Map();
  p.byFamily = new Map();
  p.groupMap = new Map(p.groups.map(g => [g.id, g]));
  p.famMap = new Map(p.families.map(f => [f.id, f]));
  p.entries.forEach((e, i) => {
    e.order = i;
    e.label = e.curated?.label || humanize(e.short);
    e.desc = describe(p, e);
    e.hay = `${e.key} ${e.label} ${e.desc}`.toLowerCase();
    p.byKey.set(e.key, e);
    const bucket = e.kind === 'family' ? p.byFamily : p.byGroup;
    if (!bucket.has(e.group)) bucket.set(e.group, []);
    bucket.get(e.group).push(e);
  });
  p.docsLower = p.docs.map(d => d.toLowerCase());
  return p;
}

/** @brief Readable label from a key: CamelCase split, generic tail words keep their parent. */
function humanize(short) {
  const segs = short.split('.');
  let name = segs[segs.length - 1];
  if (segs.length > 1 && /^(Enable|Enabled|Chance|Min|Max|Mode|Interval|Prompt|Template|Distance|Threshold)/.test(name)) {
    name = segs.slice(-2).join(' ');
  }
  return name.replace(/_/g, ' ').replace(/([a-z0-9])([A-Z])/g, '$1 $2').replace(/([A-Z]+)([A-Z][a-z])/g, '$1 $2')
    .replace(/^./, c => c.toUpperCase());
}

/** @brief One-paragraph description: curated text, else the cleaned comment above the key. */
function describe(p, e) {
  if (e.curated?.desc) return e.curated.desc;
  let d = p.docs[e.doc] || '';
  d = d.split('\n').filter(l => !/^\s*(Default|Accepted):/.test(l)).join(' ');
  d = d.replace(new RegExp('^\\s*' + escRe(e.key) + '\\.?\\s*'), '').replace(/^\s*Description:\s*/, '').replace(/\s+/g, ' ').trim();
  if (!d) return '';
  return d.length > 260 ? d.slice(0, 250).replace(/\s+\S*$/, '') + ' …' : d;
}

/** @brief Pending-change map for a file. */
function pend(fid) { return S.pending[fid] || (S.pending[fid] = new Map()); }

/** @brief Value currently shown for an entry, including unsaved edits. */
function shown(fid, e) {
  const p = pend(fid).get(e.key);
  if (!p) return e.value;
  return p.op === 'set' ? p.value : (e.default ?? e.value);
}

/** @brief Loose equality that treats 1, 1.0 and " 1" as the same. */
function eqv(a, b) {
  if (a == null || b == null) return a === b;
  a = String(a).trim(); b = String(b).trim();
  if (NUM_RE.test(a) && NUM_RE.test(b)) return parseFloat(a) === parseFloat(b);
  return a === b;
}

/** @brief True when the (possibly edited) value differs from the known default. */
function isMod(fid, e) { return e.default != null && !eqv(shown(fid, e), e.default); }

/** @brief Count of all unsaved changes across files. */
function pendingTotal() { return Object.values(S.pending).reduce((n, m) => n + m.size, 0); }

/** @brief Record a new value; editing back to the on-disk text drops the pending change. */
function setVal(fid, e, v, full = true) {
  const P = pend(fid);
  if (v === e.value) P.delete(e.key);
  else P.set(e.key, { op: 'set', value: v });
  validate(fid, e);
  afterChange(fid, e, full);
}

/** @brief Queue a reset to the default (or drop edits if already at default on disk). */
function resetDefault(fid, e) {
  if (e.default == null) return;
  const P = pend(fid);
  if (e.isDefault) P.delete(e.key);
  else P.set(e.key, { op: 'reset' });
  validate(fid, e);
  afterChange(fid, e, true);
}

/** @brief Drop the unsaved edit of an entry. */
function undo(fid, e) {
  pend(fid).delete(e.key);
  validate(fid, e);
  afterChange(fid, e, true);
}

/** @brief Track entries whose value cannot be saved (non-numbers in number fields). */
function validate(fid, e) {
  const id = `${fid}::${e.key}`;
  const v = shown(fid, e);
  const bad = e.type === 'number' && !S.raw.has(id) && v.trim() !== '' && !NUM_RE.test(v.trim());
  if (bad) S.invalid.add(id); else S.invalid.delete(id);
  return !bad;
}

/** @brief Refresh everything that depends on a change. */
function afterChange(fid, e, full) {
  refreshEntry(fid, e, full);
  renderSidebar();
  renderTabs();
  renderSavebar();
}

/* ------------------------------------------------------------------ routing */

/** @brief Write the current view into the URL hash so a reload lands in the same place. */
function pushHash() {
  const v = S.view;
  const h = v.kind === 'group' || v.kind === 'family' ? `#/${S.file}/${v.kind}/${v.id}` : `#/${S.file}/${v.kind}`;
  if (location.hash !== h) history.replaceState(null, '', h);
}

/** @brief Restore view from the URL hash. */
function readHash() {
  const [, fid, kind, id] = location.hash.split('/');
  if (fid && S.data[fid]) S.file = fid;
  if (kind === 'group' || kind === 'family') {
    const p = S.data[S.file];
    if ((kind === 'group' && p.groupMap.has(id)) || (kind === 'family' && p.famMap.has(id))) S.view = { kind, id };
  } else if (['essentials', 'changed', 'unsaved'].includes(kind)) {
    S.view = { kind };
  }
}

/** @brief Switch view and redraw. */
function go(view, fid) {
  if (fid) S.file = fid;
  S.view = view;
  if (view.kind !== 'search') { S.search = ''; $('#search').value = ''; }
  pushHash();
  renderAll();
  $('#content').scrollTop = 0;
}

/* ------------------------------------------------------------------ rendering: chrome */

/** @brief Re-render all regions. */
function renderAll() {
  renderTabs();
  renderSidebar();
  renderContent();
  renderSavebar();
}

/** @brief File tabs in the top bar. */
function renderTabs() {
  $('#filetabs').innerHTML = S.files.map(f => {
    const n = pend(f.id).size;
    return `<button class="filetab ${f.id === S.file ? 'active' : ''}" data-file="${f.id}">${icon(f.icon)}
      <span>${esc(f.name)}<small>${esc(f.subtitle)}</small></span>${n ? `<span class="pill uns">${n}</span>` : ''}</button>`;
  }).join('');
}

/** @brief Counts of modified and unsaved entries in a list. */
function stats(fid, list) {
  const P = pend(fid);
  let mod = 0, uns = 0;
  for (const e of list) { if (isMod(fid, e)) mod++; if (P.has(e.key)) uns++; }
  return { mod, uns };
}

/** @brief One sidebar navigation button. */
function navItem(active, ico, name, count, st, attrs) {
  return `<button class="navitem ${active ? 'active' : ''}" ${attrs}>${icon(ico)}<span class="name">${esc(name)}</span>
    ${st && st.uns ? `<span class="pill uns" title="unsaved">${st.uns}</span>` : ''}
    ${st && st.mod ? `<span class="pill mod" title="changed from default">${st.mod}</span>` : ''}
    <span class="count">${count}</span></button>`;
}

/** @brief Sidebar: global views, then the current file's groups and data tables. */
function renderSidebar() {
  const p = S.data[S.file];
  const v = S.view;
  let essN = 0, modN = 0;
  for (const f of S.files) {
    const d = S.data[f.id];
    for (const e of d.entries) { if (e.curated) essN++; if (isMod(f.id, e)) modN++; }
  }
  let h = `<div class="side-title">Overview</div>`;
  h += navItem(v.kind === 'essentials', 'star', 'Essentials', essN, null, 'data-view="essentials"');
  h += navItem(v.kind === 'changed', 'diff', 'Changed from default', modN, null, 'data-view="changed"');
  h += navItem(v.kind === 'unsaved', 'save', 'Unsaved edits', pendingTotal(), null, 'data-view="unsaved"');
  h += `<div class="side-title">${esc(p.name)}</div>`;
  for (const g of p.groups) {
    const list = p.byGroup.get(g.id) || [];
    if (!list.length) continue;
    h += navItem(v.kind === 'group' && v.id === g.id, g.icon, g.name, list.length, stats(S.file, list), `data-group="${g.id}"`);
  }
  if (p.families.length) {
    h += `<div class="side-title">Data tables</div>`;
    for (const f of p.families) {
      const list = p.byFamily.get(f.id) || [];
      if (!list.length) continue;
      h += navItem(v.kind === 'family' && v.id === f.id, f.icon, f.name, list.length, stats(S.file, list), `data-family="${f.id}"`);
    }
  }
  $('#sidebar').innerHTML = h;
}

/** @brief Floating save bar with the pending count. */
function renderSavebar() {
  const n = pendingTotal();
  const files = S.files.filter(f => pend(f.id).size).map(f => f.name);
  $('#savebar').classList.toggle('show', n > 0);
  $('#savebarText').innerHTML = n ? `<b>${n}</b> unsaved change${n > 1 ? 's' : ''} in ${esc(files.join(', '))}` : '';
}

/* ------------------------------------------------------------------ rendering: cards */

/** @brief Type glyph shown at the left of a card. */
function typeIcon(e) {
  if (e.curated) return 'star';
  return { bool: 'toggle', number: 'number', list: 'list', enum: 'diff', text: 'text', string: 'text' }[e.type] || 'text';
}

/** @brief Choices for an enum widget: curated, '(Enum A/B)' text, or numbered option lines. */
function enumOptions(e) {
  if (e.curated?.options) return e.curated.options;
  if (e.meta?.enum) return e.meta.enum.map(x => [x, x]);
  if (e.meta?.options) return e.meta.options;
  return [];
}

/** @brief Split a list value into items and remember its separator style. */
function listItems(v) { return v.split(',').map(s => s.trim()).filter(Boolean); }

/** @brief Input widget for an entry's current value. */
function controlHtml(fid, e) {
  const id = `${fid}::${e.key}`;
  const v = shown(fid, e);
  const unit = e.curated?.unit ? `<span class="unit">${esc(e.curated.unit)}</span>` : '';
  if (S.raw.has(id)) {
    return v.length > 70 ? `<textarea class="inp" data-input="raw" rows="${Math.min(10, Math.ceil(v.length / 70) + 1)}">${esc(v)}</textarea>`
      : `<input class="inp" data-input="raw" value="${esc(v)}" spellcheck="false">`;
  }
  switch (e.type) {
    case 'bool': {
      const on = ['1', 'true', 'yes', 'on'].includes(v.trim().toLowerCase());
      return `<span class="togglelabel ${on ? 'on' : ''}">${on ? 'On' : 'Off'}</span>
        <div class="toggle ${on ? 'on' : ''}" data-act="toggle" role="switch" aria-checked="${on}" tabindex="0" title="Click to toggle"></div>`;
    }
    case 'number': {
      const bad = S.invalid.has(id) ? 'bad' : '';
      return `<div class="numwrap"><input class="inp ${bad}" data-input="value" value="${esc(v)}" inputmode="decimal" spellcheck="false">${unit}</div>`;
    }
    case 'enum': {
      const opts = enumOptions(e);
      const known = opts.some(o => o[0] === v);
      return `<select class="inp" data-input="select">
        ${known ? '' : `<option value="${esc(v)}" selected>${esc(v || '(empty)')} (custom)</option>`}
        ${opts.map(o => `<option value="${esc(o[0])}" ${o[0] === v ? 'selected' : ''}>${esc((o[0] === o[1] ? o[0] : `${o[0]} - ${o[1]}`).slice(0, 90))}</option>`).join('')}
        <option value="__custom__">Custom value…</option></select>${unit}`;
    }
    case 'list': {
      const items = listItems(v);
      return `<div class="chips" data-chips>${items.map((it, i) => `<span class="chip">${esc(it)}<button data-act="chipdel" data-i="${i}" title="Remove">×</button></span>`).join('')}
        <input data-input="chipadd" placeholder="${items.length ? 'add…' : 'empty - type and press Enter'}" spellcheck="false"></div>`;
    }
    case 'text':
      return `<textarea class="inp" data-input="value" rows="${Math.min(12, Math.max(3, Math.ceil(v.length / 80) + 1))}" spellcheck="false">${esc(v)}</textarea>`;
    default:
      return `<input class="inp" data-input="value" value="${esc(v)}" spellcheck="false">${unit}`;
  }
}

/** @brief Badge row: essential, default, modified, unsaved, line info, range warnings. */
function badgesHtml(fid, e) {
  const P = pend(fid);
  const p = P.get(e.key);
  const v = shown(fid, e);
  const out = [];
  if (e.curated) out.push(`<span class="badge ess">★ Essential</span>`);
  if (e.default != null) {
    const dv = e.default === '' ? '(empty)' : e.default;
    out.push(`<span class="badge def" title="Default taken from ${esc({ dist: 'the shipped .dist file', comment: 'the Default: comment', 'commented line': 'the commented-out line' }[e.defaultSource] || e.defaultSource)}">default <b>${esc(dv.length > 40 ? dv.slice(0, 38) + '…' : dv)}</b></span>`);
  } else if (e.defaultText) {
    out.push(`<span class="badge def" title="${esc(e.defaultText)}">default: ${esc(e.defaultText.slice(0, 40))}${e.defaultText.length > 40 ? '…' : ''}</span>`);
  }
  if (isMod(fid, e)) out.push(`<span class="badge mod">changed</span>`);
  if (p) out.push(`<span class="badge uns">${p.op === 'reset' ? 'unsaved: reset to default' : 'unsaved'}</span>`);
  if (!e.active && !p) out.push(`<span class="badge off" title="The line is commented out, so the built-in default runs">built-in (commented)</span>`);
  if (e.count > 1) out.push(`<span class="badge off" title="Lines ${e.lines.join(', ')}. The last active one wins.">defined ${e.count}× · editing line ${e.line}</span>`);
  if (e.meta?.range && NUM_RE.test(v.trim())) {
    const n = parseFloat(v), [lo, hi] = e.meta.range;
    if (n < lo || n > hi) out.push(`<span class="badge warn" title="From the comment">outside ${lo}-${hi}?</span>`);
  }
  return out.join('');
}

/** @brief Full card markup for one setting. */
function cardHtml(fid, e) {
  const id = `${fid}::${e.key}`;
  const P = pend(fid);
  const wide = (e.type === 'text' || e.type === 'list') || (S.raw.has(id) && shown(fid, e).length > 70);
  const cls = ['card', e.curated ? 'essential' : '', isMod(fid, e) ? 'modified' : '', P.has(e.key) ? 'unsaved' : '',
    S.invalid.has(id) ? 'invalid' : '', wide ? 'wide' : ''].join(' ');
  const open = S.open.has(id);
  const doc = S.data[fid].docs[e.doc];
  const canReset = e.default != null && (isMod(fid, e) || (P.has(e.key) && !eqv(shown(fid, e), e.value)));
  return `<div class="${cls}" data-fid="${fid}" data-key="${esc(e.key)}">
    <div class="tico">${icon(typeIcon(e))}</div>
    <div class="main">
      <div class="title"><span class="label">${esc(e.label)}</span><span class="keyname" data-act="copy" title="Click to copy">${esc(e.key)}</span></div>
      ${e.desc ? `<div class="desc">${esc(e.desc)}</div>` : ''}
      <div class="badges">${badgesHtml(fid, e)}${doc ? `<button class="morelink" data-act="more">${open ? 'hide details' : 'details'}</button>` : ''}</div>
      ${open ? `<div class="doc">${esc(doc)}</div><div class="docmeta">Line <code>${e.line}</code> in <code>${esc(S.data[fid].subtitle)}</code>${e.defaultSource ? ` · default from <code>${esc(e.defaultSource)}</code>` : ''}${e.note ? ` · note: <code>${esc(e.note)}</code>` : ''}</div>` : ''}
    </div>
    <div class="control ${wide ? 'wide' : ''}">${controlHtml(fid, e)}</div>
    <div class="tools">
      <button class="iconbtn" data-act="reset" title="Reset to default" ${canReset ? '' : 'disabled'}>${icon('reset')}</button>
      <button class="iconbtn" data-act="undo" title="Undo unsaved edit" ${P.has(e.key) ? '' : 'disabled'}>${icon('undo')}</button>
      <button class="iconbtn" data-act="raw" title="${S.raw.has(id) ? 'Back to widget' : 'Edit raw text'}">${icon('edit')}</button>
    </div></div>`;
}

/** @brief Update one entry on screen: full card swap, or just badges/classes while typing. */
function refreshEntry(fid, e, full) {
  const sel = `[data-fid="${fid}"][data-key="${CSS.escape(e.key)}"]`;
  document.querySelectorAll(sel).forEach(el => {
    if (el.tagName === 'TR' || el.tagName === 'TD') { updateRow(el, fid, e, full); return; }
    if (full) { el.outerHTML = cardHtml(fid, e); return; }
    const id = `${fid}::${e.key}`;
    el.classList.toggle('modified', isMod(fid, e));
    el.classList.toggle('unsaved', pend(fid).has(e.key));
    el.classList.toggle('invalid', S.invalid.has(id));
    const b = el.querySelector('.badges');
    const more = b.querySelector('.morelink');
    b.innerHTML = badgesHtml(fid, e);
    if (more) b.appendChild(more);
    const inp = el.querySelector('[data-input="value"]');
    if (inp) inp.classList.toggle('bad', S.invalid.has(id));
    el.querySelector('[data-act="undo"]').disabled = !pend(fid).has(e.key);
    el.querySelector('[data-act="reset"]').disabled = !(e.default != null && (isMod(fid, e) || pend(fid).has(e.key)));
  });
}

/* ------------------------------------------------------------------ rendering: pages */

/** @brief Page header with emblem, title, subtitle and action buttons. */
function headHtml(ico, title, sub, actions = '') {
  return `<div class="page-head"><div class="emblem">${icon(ico)}</div><div><h2>${esc(title)}</h2><div class="sub">${sub}</div></div>
    <div class="actions">${actions}</div></div>`;
}

/** @brief Entries sorted with essentials first, then in file order. */
function sorted(list) { return [...list].sort((a, b) => (!!b.curated - !!a.curated) || a.order - b.order); }

/** @brief Main content for the current view. */
function renderContent() {
  const c = $('#content');
  const v = S.view;
  if (v.kind === 'search') return renderSearch(c);
  if (v.kind === 'essentials') return renderCross(c, 'star', 'Essentials', 'The settings most worth tweaking, hand-described. Everything else lives in the groups on the left.', e => !!e.curated);
  if (v.kind === 'changed') return renderCross(c, 'diff', 'Changed from default', 'Every setting whose value differs from the shipped default (including unsaved edits).', (e, fid) => isMod(fid, e));
  if (v.kind === 'unsaved') return renderCross(c, 'save', 'Unsaved edits', 'Edits waiting to be written to disk.', (e, fid) => pend(fid).has(e.key));
  const p = S.data[S.file];
  if (v.kind === 'family') return renderFamily(c, p, p.famMap.get(v.id));
  const g = p.groupMap.get(v.id);
  const list = sorted(p.byGroup.get(v.id) || []);
  const st = stats(S.file, list);
  c.innerHTML = headHtml(g.icon, g.name, `${list.length} settings · ${esc(p.name)} <span class="hint">(${esc(p.subtitle)})</span>`,
    `<button class="btn" data-act="groupreset" ${st.mod ? '' : 'disabled'}>${icon('reset')} Reset group to defaults</button>
     <button class="btn btn-ghost" data-act="reloadfile">${icon('reload')} Reload from disk</button>`)
    + `<div class="applynote">${icon('info')}<span>${esc(p.apply)}</span></div>`
    + `<div class="cards">${list.map(e => cardHtml(S.file, e)).join('')}</div>`;
}

/** @brief A view spanning all files (essentials, changed, unsaved), sectioned by file and group. */
function renderCross(c, ico, title, sub, pred) {
  let body = '', total = 0;
  for (const f of S.files) {
    const p = S.data[f.id];
    let fileHtml = '';
    const sections = [...p.groups.map(g => ['group', g]), ...p.families.map(fm => ['family', fm])];
    for (const [kind, g] of sections) {
      const src = kind === 'group' ? p.byGroup.get(g.id) : p.byFamily.get(g.id);
      const list = sorted((src || []).filter(e => pred(e, f.id)));
      if (!list.length) continue;
      total += list.length;
      fileHtml += `<div class="section-title">${icon(g.icon)}<a data-${kind}="${g.id}" data-file="${f.id}">${esc(g.name)}</a><span class="hint">${list.length}</span></div>
        <div class="cards">${list.map(e => cardHtml(f.id, e)).join('')}</div>`;
    }
    if (fileHtml) body += `<div class="filehdr" style="margin-top:22px">${icon(f.icon)} ${esc(f.name)} <span class="hint">${esc(f.subtitle)}</span></div>${fileHtml}`;
  }
  c.innerHTML = headHtml(ico, title, `${esc(sub)} <span class="hint">${total} shown</span>`)
    + (body || `<div class="empty">${icon(ico)}<p>Nothing here.</p></div>`);
}

/** @brief Search results across all files. */
function renderSearch(c) {
  const terms = S.search.toLowerCase().split(/\s+/).filter(Boolean);
  let body = '', total = 0;
  const LIMIT = 150;
  for (const f of S.files) {
    const p = S.data[f.id];
    const hits = [];
    for (const e of p.entries) {
      const doc = p.docsLower[e.doc];
      if (terms.every(t => e.hay.includes(t) || doc.includes(t))) hits.push(e);
    }
    hits.sort((a, b) => score(b, terms) - score(a, terms) || a.order - b.order);
    if (!hits.length) continue;
    total += hits.length;
    const shownHits = hits.slice(0, LIMIT);
    body += `<div class="filehdr" style="margin-top:18px">${icon(f.icon)} ${esc(f.name)} <span class="hint">${hits.length} match${hits.length > 1 ? 'es' : ''}${hits.length > LIMIT ? `, first ${LIMIT} shown` : ''}</span></div>
      <div class="cards">${shownHits.map(e => cardHtml(f.id, e)).join('')}</div>`;
  }
  c.innerHTML = headHtml('search', `Search: “${S.search}”`, `${total} settings match <span class="hint">(key, label, description and comments)</span>`)
    + (body || `<div class="empty">${icon('search')}<p>No setting matches.</p></div>`);
}

/** @brief Rank search hits: key and label matches beat comment-only matches. */
function score(e, terms) {
  let s = e.curated ? 2 : 0;
  for (const t of terms) {
    if (e.key.toLowerCase().includes(t)) s += 4;
    if (e.label.toLowerCase().includes(t)) s += 3;
    if (e.desc.toLowerCase().includes(t)) s += 1;
  }
  return s;
}

/* ------------------------------------------------------------------ data tables */

/** @brief Filter/paging state of a family table. */
function famState(fid, famId) {
  const k = `${fid}:${famId}`;
  return S.fam[k] || (S.fam[k] = { filters: {}, q: '', limit: 250 });
}

/** @brief Display text for a key segment (class/race/slot names where known). */
function segLabel(col, val) {
  if (val == null) return '';
  const map = col[2];
  return map && map[val] ? map[val] : val;
}

/** @brief Family page: class/race gets a matrix, everything else a filterable table. */
function renderFamily(c, p, fam) {
  const list = p.byFamily.get(fam.id) || [];
  const st = stats(S.file, list);
  const head = headHtml(fam.icon, fam.name, `${list.length} rows · ${esc(p.name)} <span class="hint">(${esc(p.subtitle)})</span>`,
    `<button class="btn" data-act="famreset" ${st.mod ? '' : 'disabled'}>${icon('reset')} Reset table to defaults</button>
     <button class="btn btn-ghost" data-act="reloadfile">${icon('reload')} Reload from disk</button>`)
    + `<div class="applynote">${icon('info')}<span>${esc(fam.desc)} ${esc(p.apply)}</span></div>`;
  if (fam.id === 'classrace') { c.innerHTML = head + matrixHtml(p, fam, list); return; }
  const fs = famState(S.file, fam.id);
  const cols = fam.cols.filter(col => list.some(e => e.segs[col[0]] != null));
  const filtered = list.filter(e => cols.every(col => !fs.filters[col[0]] || e.segs[col[0]] === fs.filters[col[0]])
    && (!fs.q || `${e.key} ${e.value} ${e.note}`.toLowerCase().includes(fs.q.toLowerCase())));
  const bar = `<div class="tablebar">${cols.map(col => {
    const vals = [...new Set(list.map(e => e.segs[col[0]]).filter(x => x != null))].sort((a, b) => (NUM_RE.test(a) && NUM_RE.test(b)) ? a - b : a.localeCompare(b));
    if (vals.length < 2) return '';
    return `<select class="inp" data-famfilter="${col[0]}"><option value="">All ${esc(col[1])}</option>${vals.map(x => `<option value="${esc(x)}" ${fs.filters[col[0]] === x ? 'selected' : ''}>${esc(segLabel(col, x))}</option>`).join('')}</select>`;
  }).join('')}<input class="inp" data-famq placeholder="Filter value / note…" value="${esc(fs.q)}"><span class="hint">${filtered.length} rows</span></div>`;
  const rows = filtered.slice(0, fs.limit).map(e => rowHtml(S.file, e, cols, fam)).join('');
  c.innerHTML = head + bar + `<div class="tablewrap"><table class="data"><thead><tr>${cols.map(col => `<th>${esc(col[1])}</th>`).join('')}
    <th>Value</th><th>Note</th><th>Default</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`
    + (filtered.length > fs.limit ? `<button class="btn showmore" data-act="showmore">Show ${Math.min(500, filtered.length - fs.limit)} more</button>` : '');
}

/** @brief One editable table row of a family. */
function rowHtml(fid, e, cols, fam) {
  const P = pend(fid);
  const v = shown(fid, e);
  const cls = [P.has(e.key) ? 'unsaved' : '', isMod(fid, e) ? 'modified' : ''].join(' ');
  const isNum = NUM_RE.test(e.value) && NUM_RE.test(e.default ?? '0');
  const link = fam.id === 'gearprog' && e.segs.slot != null && /^\d+$/.test(v) && v !== '0'
    ? `<a class="itemlink" href="${ITEM_DB}${v}" target="_blank" rel="noopener" title="Open item ${esc(v)} in the Turtle WoW database">${icon('link')}</a>` : '';
  return `<tr class="${cls}" data-fid="${fid}" data-key="${esc(e.key)}">
    ${cols.map(col => `<td>${esc(segLabel(col, e.segs[col[0]]))}</td>`).join('')}
    <td class="${isNum ? 'num' : ''}"><input class="inp" data-input="value" value="${esc(v)}" spellcheck="false" ${isNum ? 'inputmode="decimal"' : ''}>${link}</td>
    <td class="note ${e.active ? '' : 'off'}">${esc(e.note)}${e.active ? '' : ' <span title="commented line">(built-in)</span>'}</td>
    <td class="note">${esc(e.default ?? '')}</td>
    <td><button class="iconbtn" data-act="reset" title="Reset to default" ${e.default != null && isMod(fid, e) ? '' : 'disabled'}>${icon('reset')}</button><button class="iconbtn" data-act="undo" title="Undo" ${P.has(e.key) ? '' : 'disabled'}>${icon('undo')}</button></td></tr>`;
}

/** @brief Update a table row or matrix cell in place. */
function updateRow(el, fid, e, full) {
  if (el.tagName === 'TD') {
    el.classList.toggle('unsaved', pend(fid).has(e.key));
    const inp = el.querySelector('input');
    if (full && inp) inp.value = shown(fid, e);
    el.title = cellTitle(fid, e);
    return;
  }
  el.classList.toggle('unsaved', pend(fid).has(e.key));
  el.classList.toggle('modified', isMod(fid, e));
  const inp = el.querySelector('[data-input="value"]');
  if (full && inp) inp.value = shown(fid, e);
  const [r, u] = el.querySelectorAll('.iconbtn');
  r.disabled = !(e.default != null && isMod(fid, e));
  u.disabled = !pend(fid).has(e.key);
}

/** @brief Tooltip for a matrix cell. */
function cellTitle(fid, e) {
  return `${e.key}\n${e.note || ''}\nDefault: ${e.default ?? '?'}${e.active ? '' : '\n(commented line: built-in default runs)'}${pend(fid).has(e.key) ? '\nUNSAVED' : ''}`;
}

/** @brief Class x race weight matrix. */
function matrixHtml(p, fam, list) {
  const C = fam.cols[0][2], R = fam.cols[1][2];
  const clsIds = [...new Set(list.map(e => e.segs.cls))].sort((a, b) => a - b);
  const raceIds = [...new Set(list.filter(e => e.segs.race != null).map(e => e.segs.race))].sort((a, b) => a - b);
  const at = (c, r) => list.find(e => e.segs.cls === c && (r == null ? e.segs.race == null : e.segs.race === r));
  const cell = (e) => e ? `<td class="cell ${e.active ? '' : 'inactive'} ${pend(S.file).has(e.key) ? 'unsaved' : ''}" data-fid="${S.file}" data-key="${esc(e.key)}" title="${esc(cellTitle(S.file, e))}">
      <input class="inp" data-input="value" value="${esc(shown(S.file, e))}" inputmode="numeric"></td>` : '<td class="cell"></td>';
  const rows = clsIds.map(c => `<tr><th class="rowhead">${esc(C[c] || c)}</th>${cell(at(c, null))}${raceIds.map(r => cell(at(c, r))).join('')}</tr>`).join('');
  const other = list.filter(e => !clsIds.includes(e.segs.cls));
  return `<p class="hint">Rows are the key's first number (class id), columns the second (race id). Greyed italic = commented line, i.e. not active. Hover a cell for its note.</p>
    <div class="tablewrap"><table class="data matrix"><thead><tr><th class="rowhead">Class \\ Race</th><th>(class only)</th>${raceIds.map(r => `<th>${esc(R[r] || r)}</th>`).join('')}</tr></thead>
    <tbody>${rows}</tbody></table></div>${other.length ? `<div class="cards" style="margin-top:12px">${other.map(e => cardHtml(S.file, e)).join('')}</div>` : ''}`;
}

/* ------------------------------------------------------------------ review & save */

/** @brief Human-readable before/after of one pending change. */
function changeRow(fid, e, p) {
  const old = `${e.value === '' ? '(empty)' : e.value}${e.active ? '' : ' (commented)'}`;
  const nv = p.op === 'set' ? (p.value === '' ? '(empty)' : p.value) : `${e.default === '' ? '(empty)' : e.default} (default${e.defaultCommented ? ', line commented out' : ''})`;
  const clip = s => s.length > 160 ? s.slice(0, 157) + '…' : s;
  return `<tr><td class="k">${esc(e.label)}<small>${esc(e.key)}</small></td><td class="old">${esc(clip(old))}</td><td class="new">${esc(clip(nv))}</td></tr>`;
}

/** @brief Colourise a unified diff. */
function diffHtml(d) {
  return d.split('\n').map(l => {
    const cls = l.startsWith('+++') || l.startsWith('---') ? 'h' : l.startsWith('+') ? 'a' : l.startsWith('-') ? 'd' : l.startsWith('@@') ? 'h' : '';
    return cls ? `<span class="${cls}">${esc(l)}</span>` : esc(l);
  }).join('\n');
}

/** @brief Show/hide the modal. */
function modal(title, body, foot) {
  $('#modalTitle').textContent = title;
  $('#modalBody').innerHTML = body;
  $('#modalFoot').innerHTML = foot;
  $('#modal').hidden = false;
}
function closeModal() { $('#modal').hidden = true; }

/** @brief Changes of a file in API form. */
function changesOf(fid) { return [...pend(fid)].map(([key, p]) => ({ key, op: p.op, value: p.value })); }

/** @brief Preview every pending change with real diffs from the server. */
async function review() {
  if (!pendingTotal()) return;
  if (S.invalid.size) {
    toast(`<b>Fix invalid values first</b><br>${[...S.invalid].map(x => esc(x.split('::')[1])).join(', ')}`, 'err');
    return;
  }
  modal('Review changes', '<p class="hint">Building diff…</p>', '');
  let body = '';
  for (const f of S.files) {
    const P = pend(f.id);
    if (!P.size) continue;
    const d = S.data[f.id];
    let diff = '';
    try { diff = (await api('/api/preview', { file: f.id, sha: d.sha, changes: changesOf(f.id) })).diff; }
    catch (err) { diff = `! ${err.message}`; }
    body += `<div class="filehdr">${icon(f.icon)} ${esc(f.name)} <span class="hint">${esc(d.path)}</span></div>
      <table class="changelist">${[...P].map(([k, p]) => changeRow(f.id, d.byKey.get(k), p)).join('')}</table>
      <details class="diffbox"><summary>File diff (${diff.split('\n').filter(l => /^[+-][^+-]/.test(l)).length} lines)</summary><pre class="diff">${diffHtml(diff) || '(no textual change)'}</pre></details>
      <p class="hint">${esc(d.apply)}</p>`;
  }
  modal('Review changes', body + `<p class="hint">A backup <code>.bak-YYYYMMDD</code> is made before the first save of each day (an existing one from today is kept).</p>`,
    `<button class="btn btn-ghost" data-act="closemodal">Cancel</button><button class="btn btn-gold" data-act="saveall">${icon('save')} Save to disk</button>`);
}

/** @brief Write every file with pending changes. */
async function saveAll() {
  const btn = $('[data-act="saveall"]');
  if (btn) btn.disabled = true;
  for (const f of S.files) {
    const P = pend(f.id);
    if (!P.size) continue;
    try {
      const r = await api('/api/save', { file: f.id, sha: S.data[f.id].sha, changes: changesOf(f.id) });
      if (r.payload) S.data[f.id] = prepare(r.payload);
      P.clear();
      toast(`<b>${esc(f.name)} saved.</b> ${r.backupMade ? `Backup: <code>${esc(r.backup)}</code>` : `Today's backup already existed: <code>${esc(r.backup)}</code>`}<br>${esc(S.data[f.id].apply)}`, 'ok', 9000);
    } catch (err) {
      if (err.status === 409) {
        S.data[f.id] = prepare(await api(`/api/file/${f.id}`));
        toast(`<b>${esc(f.name)}</b> changed on disk. Reloaded it; your edits are kept - review again.`, 'err', 9000);
      } else {
        toast(`<b>Saving ${esc(f.name)} failed:</b> ${esc(err.message)}`, 'err', 9000);
      }
    }
  }
  S.invalid.clear();
  closeModal();
  renderAll();
}

/** @brief Little notification in the corner. */
function toast(html, kind = '', ms = 4000) {
  const t = document.createElement('div');
  t.className = `toast ${kind}`;
  t.innerHTML = html;
  $('#toasts').appendChild(t);
  setTimeout(() => t.remove(), ms);
}

/** @brief Ask before a bulk reset. */
function confirmReset(fid, list, what) {
  const targets = list.filter(e => e.default != null && isMod(fid, e));
  modal(`Reset ${what}?`, `<p>${targets.length} setting(s) will be queued for reset to their default. Nothing is written until you save.</p>
    <table class="changelist">${targets.slice(0, 60).map(e => `<tr><td class="k">${esc(e.label)}<small>${esc(e.key)}</small></td><td class="old">${esc(shown(fid, e))}</td><td class="new">${esc(e.default)}</td></tr>`).join('')}</table>`,
    `<button class="btn btn-ghost" data-act="closemodal">Cancel</button><button class="btn btn-gold" data-act="doreset">Queue reset</button>`);
  S.resetTargets = { fid, targets };
}

/* ------------------------------------------------------------------ events */

/** @brief Resolve the entry a DOM element belongs to. */
function entryOf(el) {
  const host = el.closest('[data-key]');
  if (!host) return null;
  const fid = host.dataset.fid;
  return { fid, e: S.data[fid].byKey.get(host.dataset.key), host };
}

document.addEventListener('click', async ev => {
  const t = ev.target;
  const tab = t.closest('[data-file]:not(a)');
  if (tab && tab.classList.contains('filetab')) {
    const fid = tab.dataset.file;
    const p = S.data[fid];
    const keep = ['essentials', 'changed', 'unsaved'].includes(S.view.kind);
    go(keep ? S.view : { kind: 'group', id: p.groups.find(g => p.byGroup.has(g.id)).id }, fid);
    return;
  }
  const nav = t.closest('[data-view],[data-group],[data-family]');
  if (nav && !t.closest('.card')) {
    const fid = nav.dataset.file || S.file;
    if (nav.dataset.view) go({ kind: nav.dataset.view });
    else if (nav.dataset.group) go({ kind: 'group', id: nav.dataset.group }, fid);
    else go({ kind: 'family', id: nav.dataset.family }, fid);
    return;
  }
  const actEl = t.closest('[data-act]');
  if (!actEl) return;
  const act = actEl.dataset.act;
  if (act === 'closemodal') return closeModal();
  if (act === 'saveall') return saveAll();
  if (act === 'doreset') {
    const { fid, targets } = S.resetTargets;
    targets.forEach(e => pend(fid).set(e.key, { op: 'reset' }));
    closeModal();
    return renderAll();
  }
  if (act === 'groupreset') return confirmReset(S.file, S.data[S.file].byGroup.get(S.view.id), 'group');
  if (act === 'famreset') return confirmReset(S.file, S.data[S.file].byFamily.get(S.view.id), 'table');
  if (act === 'showmore') { famState(S.file, S.view.id).limit += 500; return renderContent(); }
  if (act === 'reloadfile') {
    S.data[S.file] = prepare(await api(`/api/file/${S.file}`));
    toast(`<b>${esc(S.data[S.file].name)}</b> reloaded from disk. Unsaved edits kept.`);
    return renderAll();
  }
  const r = entryOf(actEl);
  if (!r) return;
  const { fid, e, host } = r;
  const id = `${fid}::${e.key}`;
  if (act === 'toggle') {
    const on = ['1', 'true', 'yes', 'on'].includes(shown(fid, e).trim().toLowerCase());
    setVal(fid, e, on ? '0' : '1');
  } else if (act === 'reset') resetDefault(fid, e);
  else if (act === 'undo') undo(fid, e);
  else if (act === 'raw') { S.raw.has(id) ? S.raw.delete(id) : S.raw.add(id); validate(fid, e); refreshEntry(fid, e, true); }
  else if (act === 'more') { S.open.has(id) ? S.open.delete(id) : S.open.add(id); refreshEntry(fid, e, true); }
  else if (act === 'copy') { navigator.clipboard?.writeText(e.key); toast(`Copied <code>${esc(e.key)}</code>`, '', 1500); }
  else if (act === 'chipdel') {
    const items = listItems(shown(fid, e));
    items.splice(+actEl.dataset.i, 1);
    setVal(fid, e, joinList(e, items));
    host.querySelector('[data-input="chipadd"]')?.focus();
  }
});

/** @brief Join list items using the separator style of the original value. */
function joinList(e, items) { return items.join(/, /.test(e.value) ? ', ' : ','); }

document.addEventListener('keydown', ev => {
  const t = ev.target;
  if (t.classList?.contains('toggle') && (ev.key === ' ' || ev.key === 'Enter')) { ev.preventDefault(); t.click(); return; }
  if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 's') { ev.preventDefault(); review(); return; }
  if (ev.key === 'Escape') {
    if (!$('#modal').hidden) return closeModal();
    if (t.id === 'search' && S.search) { t.value = ''; onSearch(''); }
    return;
  }
  if (ev.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(t.tagName)) { ev.preventDefault(); $('#search').focus(); return; }
  if (t.dataset?.input === 'chipadd') {
    const r = entryOf(t);
    if ((ev.key === 'Enter' || ev.key === ',') && t.value.trim()) {
      ev.preventDefault();
      const items = listItems(shown(r.fid, r.e)).concat(listItems(t.value));
      setVal(r.fid, r.e, joinList(r.e, items));
      r.fid && document.querySelector(`[data-fid="${r.fid}"][data-key="${CSS.escape(r.e.key)}"] [data-input="chipadd"]`)?.focus();
    } else if (ev.key === 'Backspace' && !t.value) {
      const items = listItems(shown(r.fid, r.e));
      if (items.length) {
        items.pop();
        setVal(r.fid, r.e, joinList(r.e, items));
        document.querySelector(`[data-fid="${r.fid}"][data-key="${CSS.escape(r.e.key)}"] [data-input="chipadd"]`)?.focus();
      }
    }
  }
});

document.addEventListener('input', ev => {
  const t = ev.target;
  if (t.id === 'search') return onSearch(t.value);
  if (t.dataset.famq !== undefined) {
    famState(S.file, S.view.id).q = t.value;
    clearTimeout(S.famT);
    S.famT = setTimeout(() => { const pos = t.selectionStart; renderContent(); const n = $('[data-famq]'); n.focus(); n.setSelectionRange(pos, pos); }, 200);
    return;
  }
  const kind = t.dataset.input;
  if (kind === 'value' || kind === 'raw') {
    const r = entryOf(t);
    setVal(r.fid, r.e, t.value.replace(/\r?\n/g, ' '), false);
  }
});

document.addEventListener('change', ev => {
  const t = ev.target;
  if (t.dataset.famfilter) {
    famState(S.file, S.view.id).filters[t.dataset.famfilter] = t.value;
    famState(S.file, S.view.id).limit = 250;
    return renderContent();
  }
  if (t.dataset.input === 'chipadd' && t.value.trim()) {
    const r = entryOf(t);
    setVal(r.fid, r.e, joinList(r.e, listItems(shown(r.fid, r.e)).concat(listItems(t.value))));
    return;
  }
  if (t.dataset.input === 'select') {
    const r = entryOf(t);
    if (t.value === '__custom__') {
      S.raw.add(`${r.fid}::${r.e.key}`);
      refreshEntry(r.fid, r.e, true);
      document.querySelector(`[data-fid="${r.fid}"][data-key="${CSS.escape(r.e.key)}"] [data-input="raw"]`)?.focus();
      return;
    }
    setVal(r.fid, r.e, t.value);
  }
});

/** @brief Debounced global search. */
function onSearch(q) {
  S.search = q.trim();
  clearTimeout(S.searchT);
  S.searchT = setTimeout(() => {
    if (S.search.length >= 2) { S.view = { kind: 'search' }; renderSidebar(); renderContent(); }
    else if (S.view.kind === 'search') { S.view = { kind: 'essentials' }; pushHash(); renderAll(); }
  }, 160);
}

$('#reviewBtn').addEventListener('click', review);
$('#discardAll').addEventListener('click', () => {
  if (!confirm(`Discard ${pendingTotal()} unsaved change(s)?`)) return;
  Object.values(S.pending).forEach(m => m.clear());
  S.invalid.clear();
  renderAll();
});
$('#modalClose').addEventListener('click', closeModal);
$('#modal').addEventListener('click', ev => { if (ev.target.id === 'modal') closeModal(); });
window.addEventListener('beforeunload', ev => { if (pendingTotal()) { ev.preventDefault(); ev.returnValue = ''; } });

/* ------------------------------------------------------------------ boot */

/** @brief Load every managed file and draw the UI. */
async function boot() {
  $('#sigil').innerHTML = icon('crown');
  $('#searchIcon').innerHTML = icon('search');
  $('#modalClose').innerHTML = icon('close');
  $('#content').innerHTML = `<div class="empty">${icon('hourglass')}<p>Unrolling the scrolls…</p></div>`;
  try {
    S.files = (await api('/api/files')).filter(f => f.exists);
    const payloads = await Promise.all(S.files.map(f => api(`/api/file/${f.id}`)));
    payloads.forEach(p => { S.data[p.id] = prepare(p); });
  } catch (err) {
    $('#content').innerHTML = `<div class="empty">${icon('warning')}<p>Could not load configs: ${esc(err.message)}</p></div>`;
    return;
  }
  S.file = S.files[0].id;
  readHash();
  pushHash();
  renderAll();
}

boot();
