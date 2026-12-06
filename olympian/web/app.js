'use strict';
/* Olympian NMS Save Editor – interfaz (vanilla JS, sin dependencias) */
const TOKEN = new URLSearchParams(location.hash.slice(1)).get('t') || '';
const S = {
  state: null, dict: {}, terms: {}, galaxies: [], glyphNames: [],
  slots: [], points: [],
  sess: null,            // sesión de edición abierta: {slot, files, dirty, changes}
  view: 'summary',
  travel: { galaxy: null, mode: 'current', glyphs: '', galactic: '', x: 0, y: 0, z: 0, system: 1, planet: 0, spawn: 'ship', q: '' },
  order: null,           // orden de naves en edición (arrastrar)
};

const $ = (sel, el = document) => el.querySelector(sel);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fill = (tpl, p = {}) => tpl.replace(/\{(\w+)\}/g, (_, k) => esc(Array.isArray(p[k]) ? p[k].join(', ') : p[k]));
const t = (key, p) => fill(S.dict[key] ?? key, p);
const tt = (key, p) => fill(S.terms[key] ?? S.dict[key] ?? key, p);   // términos del juego (idioma del contenido)
const baseId = id => String(id || '').replace(/^\^/, '').split('#')[0];
const isBinaryId = id => /[^\x20-\x7e]/.test(baseId(id));
/* rid = ID real que manda el servidor (los módulos guardados tienen ID binario); null = no se pudo descifrar */
const realId = (id, rid) => rid !== undefined ? rid : (isBinaryId(id) ? null : baseId(id));
const itemName = (id, rid) => { const r = realId(id, rid); return r ? ((S.names && S.names[r]) || r) : t('item.procedural'); };
const catText = (grp, kind) => grp ? `${rawT('inv.category')}: ${rawT('inv.grp.' + grp)}`
  : (kind === 'Technology' || kind === true || kind === false) ? `${rawT('inv.category')}: ${rawT('inv.grp.installed')}` : '';
const itemIcon = (id, rid, extra = '') => { const r = realId(id, rid);
  return r ? `<img src="/icons/${encodeURIComponent(r)}" alt="" draggable="false" onerror="this.replaceWith(Object.assign(document.createElement('span'),{className:'noico',textContent:'${esc(r).slice(0, 3)}'}))">${extra}`
    : `<span class="noico">✦</span>${extra}`; };
const LANG_NAMES = { es: 'Español (Latinoamérica)', 'es-ES': 'Español (España)', en: 'English', ru: 'Русский' };
const UI_LANGS = { es: 'Español', en: 'English', ru: 'Русский' };
const NUM_LOCALE = { es: 'es-ES', en: 'en-US', ru: 'ru-RU' };

let busyN = 0, busyT = null;
function busy(on) {
  busyN += on ? 1 : -1;
  clearTimeout(busyT);
  if (busyN > 0) busyT = setTimeout(() => { $('#busy').hidden = false; }, 150);
  else $('#busy').hidden = true;
}
async function api(path, body, opts = {}) {
  const quiet = opts.quiet || path === '/api/ping' || path === '/api/state' || path === '/api/bye';
  if (!quiet) busy(true);
  try { return await apiRaw(path, body); } finally { if (!quiet) busy(false); }
}
async function apiRaw(path, body) {
  const r = await fetch(path, { method: body ? 'POST' : 'GET', headers: { 'X-Olympian-Token': TOKEN, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined });
  const j = await r.json().catch(() => ({ error: 'generic' }));
  if (!r.ok) throw new Error(j.error || 'generic');
  return j;
}
/* botón que abre la ventana del sistema para elegir una carpeta (o un .zip) y llena el campo */
const browseBtn = (input, kind = 'folder') => `<button type="button" class="btn small" data-browse="${input}" data-kind="${kind}">${t(kind === 'zip' ? 'pick.zip' : 'pick.folder')}</button>`;
document.addEventListener('click', async e => {
  const b = e.target.closest('[data-browse]');
  if (!b) return;
  e.preventDefault();
  const inp = document.getElementById(b.dataset.browse), v = inp.value.trim();
  b.disabled = true;
  try {
    const r = await api('/api/pick', { kind: b.dataset.kind, start: b.dataset.kind === 'zip' ? v.replace(/[\\/][^\\/]*\.zip$/i, '') : v });
    if (r.unavailable) toast(rawT('pick.unavailable'), true);
    else if (r.path) { inp.value = r.path; inp.dispatchEvent(new Event('input')); }
  } catch (err) { toast(errText(err), true); } finally { b.disabled = false; }
});
function errText(e) { const k = 'err.' + String(e.message).split(':')[0]; return S.dict[k] ? t(k) : `${t('err.generic')}: ${esc(e.message)}`; }
function toast(text, err = false) {
  const d = document.createElement('div'); d.className = 'toast' + (err ? ' err' : ''); d.innerHTML = text;
  document.body.appendChild(d); setTimeout(() => d.remove(), err ? 7000 : 4500);
}
async function loadLang(ui, term) {
  S.dict = await fetch(`i18n/${ui}.json`).then(r => r.json());
  const tf = String(term).startsWith('es') ? 'es' : term === 'ru' ? 'ru' : 'en';
  S.terms = tf === ui ? S.dict : await fetch(`i18n/${tf}.json`).then(r => r.json());
  try { const g = await api('/api/gamedata'); S.names = g.names || {}; S.namesAlt = g.names_alt || {}; S.tips = g.tips || {}; S.statNames = g.stats || {}; S.gd = g.status; } catch (_) { S.names = {}; S.namesAlt = {}; S.tips = {}; S.statNames = {}; S.gd = null; }
  document.documentElement.lang = ui;
  document.querySelectorAll('[data-i18n]').forEach(el => { el.textContent = t(el.dataset.i18n); });
}
const fmtDate = ts => ts ? new Date(ts * 1000).toLocaleString(S.state?.settings?.ui_lang || 'es', { dateStyle: 'short', timeStyle: 'short' }) : t('common.none');
const fmtHours = s => s == null ? t('common.none') : `${Math.floor(s / 3600)} h`;
const galLabel = ri => { const g = S.galaxies[ri]; return g ? `${g.n}. ${g.name}` : `#${ri + 1}`; };
const newest = d => d && (d.files.find(f => f.newest) || d.files[0]);
const slotName = d => { const f = newest(d); return f && f.name ? f.name : t('common.unnamed'); };

/* ------------------------------------------------------------------ modal */
function showModal(title, bodyHtml, actions, wide = false) {
  $('#modal-title').textContent = title; $('#modal-body').innerHTML = bodyHtml;
  $('.modal-card').classList.toggle('wide', wide);
  const box = $('#modal-actions'); box.innerHTML = '';
  for (const a of actions) { const b = document.createElement('button'); b.className = 'btn' + (a.primary ? ' primary' : '') + (a.danger ? ' danger' : '');
    b.textContent = a.label; b.disabled = !!a.disabled; b.onclick = a.onClick; box.appendChild(b); }
  $('#modal').hidden = false;
}
const closeModal = () => { $('#modal').hidden = true; };
function lockModal() {
  document.querySelectorAll('#modal-actions button').forEach(b => { b.disabled = true; });
  $('#modal-body').insertAdjacentHTML('beforeend', `<p class="muted">${t('common.working')}</p>`);
}
function messagesHtml(msgs) {
  const order = { block: 0, danger: 1, warn: 2, info: 3, ok: 4 };
  return [...msgs].sort((a, b) => order[a.level] - order[b.level]).map(m =>
    `<div class="msg ${m.level}"><span class="lv">${t('level.' + m.level)}</span><span>${m.code === 'revert_item' ? '↶ ' + t('msg.' + m.p.code_, shapeParams(m.p)) : t('msg.' + m.code, shapeParams(m.p))}</span></div>`).join('');
}
function shapeParams(p = {}) {
  const o = { ...p };
  for (const k of Object.keys(o)) {
    if (k.startsWith('shape_')) o[k] = t('sc.' + o[k]);
    else if (k === 'when' && typeof o[k] === 'number') o[k] = fmtDate(o[k]);
    else if ((k === 'item' || k === 'other') && typeof o[k] === 'string') o[k] = itemName(o[k]);
    else if (k === 'grid') o[k] = t('grid.' + ({ Inventory: 'cargo', Inventory_TechOnly: 'tech' }[o[k]] || o[k]));
    else if (k === 'charges' && Array.isArray(o[k])) o[k] = o[k].map(([id, cell, a, m]) => `${itemName(id)} (${cell}: ${a}/${m} → ${m})`).join(', ');
    else if (o[k] && typeof o[k] === 'object' && 'inv' in o[k]) o[k] = invLabel(o[k]);
    else if (k === 'pairs' && Array.isArray(o[k])) o[k] = o[k].map(([a, b]) => `${itemName(a)} → ${itemName(b)}`).join(', ');
    else if (k === 'ids' && Array.isArray(o[k])) o[k] = o[k].map(x => itemName(x)).join(', ');
    else if (k === 'invs' && Array.isArray(o[k])) o[k] = o[k].map(x => invLabel(x)).join(', ');
    else if (k === 'level') o[k] = t('inv.level.' + o[k]);
    else if (k === 'group' && typeof o[k] === 'string') o[k] = t('inv.grp.' + o[k]);
    else if (k === 'key' && typeof o[k] === 'string') o[k] = t('inv.sort.' + o[k]);
    else if (k === 'dir' && typeof o[k] === 'string') o[k] = t('inv.dir.' + o[k]);
    else if (k === 'stat' && typeof o[k] === 'string') o[k] = t('set.stat.' + o[k]);
    else if (k === 'note' && typeof o[k] === 'string') o[k] = t('jv.n.' + o[k]);
  }
  return o;
}
function scName(sh) {
  if (!sh || sh.code === 'none') return t('sc.none');
  return sh.code === 'split' ? t('sc.split', { parts: sh.parts.join('+') }) : t('sc.' + sh.code);
}
function freighterHtml(fr) {
  if (!fr) return t('slots.no_freighter');
  return `<b>${esc(fr.name || t('common.unnamed'))}</b><br><span class="muted">${esc(tt('term.freighter.' + fr.type))} · ${t('ship.class')} ${esc(fr.cls)} · ${t('slots.freighter_cells', { n: fr.cells, t: fr.tech_cells })}${fr.galaxy != null ? ' · ' + esc(galLabel(fr.galaxy)) : ''}</span>`;
}
function backupChanges(p) {
  if (p.kind === 'point') return '';
  const ch = (p.changes || []).map(c => t('msg.' + c.code, shapeParams(c.p)));
  if (!p.changes) return `<div class="muted small">${t('start.changes_unknown')}</div>`;
  if (!ch.length) return '';
  return `<details class="bchanges"><summary>${t('start.changes_n', { n: ch.length })}</summary>
    <ul>${ch.map(x => `<li>${x}</li>`).join('')}</ul><div class="muted small">${t('start.changes_undo')}</div></details>`;
}
function statsHtml(st) {                      // class bonuses, compact (ship list)
  if (!st || !Object.keys(st).length) return '';
  const order = ['damage', 'shield', 'hyperdrive', 'agile'];
  return `<span class="stats small">${order.filter(k => k in st).map(k => `<span title="${t('stat.' + k)}">${STAT_ICON[k]} ${st[k]}</span>`).join('')}</span>`;
}
function realHtml(r) {
  if (!r || !Object.keys(r).length) return '';
  const f = v => (+v).toFixed(1);                // as the ship screen shows it: 1647.0
  return `<div class="statbox real"><b>${t('real.title')}</b>${['damage', 'shield', 'hyperdrive', 'agile'].filter(k => k in r).map(k => `
    <div class="stat" tabindex="0" title="${esc(realTip(k, r.bonus))}"><span>${STAT_ICON[k]} ${t('real.' + k)}</span><b>${f(r[k])}</b></div>`).join('')}
    <span class="muted small">${t('real.note')} ${t('real.hint')}</span></div>`;
}
/* tooltip of each real value: what the installed technology behind it adds up to (upgrades + adjacency + supercharged) */
const REAL_FAM = { damage: f => f.startsWith('Ship_Weapons'), shield: f => f.startsWith('Ship_Armour'),
  hyperdrive: f => f.startsWith('Ship_Hyperdrive'), agile: f => f === 'Ship_PulseDrive' || f === 'Ship_Launcher' };
const AGILE_STATS = new Set(['Ship_Maneuverability', 'Ship_BoostManeuverability', 'Ship_Boost']);
function realTip(key, b) {
  const secs = [];
  for (const [fam, rows, base] of b || []) {
    const mine = REAL_FAM[key](fam) ? rows : key === 'agile' ? rows.filter(x => AGILE_STATS.has(x[0])) : [];
    if (mine.length) secs.push([base ? itemName(base) : statName(fam), ...mine.map(([st, k, v]) => `• ${statName(st)}: ${fmtVal(k, v)}`)].join('\n'));
  }
  return [rawT('real.' + key), ...(secs.length ? secs : [rawT('bonus.none')]), rawT('bonus.note')].join('\n\n');
}
const STAT_ICON = { damage: '⚔', shield: '🛡', hyperdrive: '⇢', agile: '↻' };
function historyHtml(h) {
  if (!h || !h.length) return `<p class="muted small">${t('start.no_history')}</p>`;
  return `<ul class="history">${h.map(e => `<li><span class="muted">${fmtDate(e.time)}</span> ${e.changes.map(c => t('msg.' + c.code, shapeParams(c.p))).join(' · ') || t('start.saved_generic')}</li>`).join('')}</ul>`;
}
function resultHtml(rep) {
  const ok = (rep.verified || []).length && rep.verified.every(v => v.ok);
  return `${ok ? `<div class="msg ok"><span class="lv">${t('level.ok')}</span><span>${t('result.verified')}</span></div>` : ''}
    <p class="muted">${t('result.backup')}:<br><code>${esc(rep.backup || '')}</code></p>
    ${rep.xbox ? `<div class="msg ok"><span class="lv">Xbox</span><span>${t('xbox.written', { n: rep.xbox.written.length })}<br><span class="muted small">${t('xbox.backup')}: <code>${esc(rep.xbox.backup)}</code></span></span></div>`
      : rep.xbox_error ? `<div class="msg block"><span class="lv">Xbox</span><span>${t('xbox.write_failed', { why: errText({ message: rep.xbox_error }) })}</span></div>`
      : `<div class="msg info"><span class="lv">Steam</span><span>${t('result.cloud')}</span></div>`}`;
}

/* Cambios pequeños (mover en la cuadrícula): directo a pendientes, sin ventana; se escriben al Guardar */
async function quickStage(action, params) {
  try {
    const q = { quiet: true };
    const plan = await api('/api/plan', { action, params }, q);
    if (plan.blocked) {
      const m = plan.messages.find(x => x.level === 'block');
      toast(m ? t('msg.' + m.code, shapeParams(m.p)) : t('preview.blocked'), true);
    } else {
      await api('/api/apply', { id: plan.id }, q);
    }
    S.sess = await api('/api/session', null, q); S.order = null;   // only notes the change; nothing is written
    renderEditor();
  } catch (e) { toast(errText(e), true); S.sess = await api('/api/session', null, { quiet: true }); renderEditor(); }
}
/* mueve los iconos en pantalla al instante (luego el servidor lo confirma) */
function swapCells(grid, a, b) {
  const ca = grid.querySelector(`[data-cell="${a}"]`), cb = grid.querySelector(`[data-cell="${b}"]`);
  if (!ca || !cb) return;
  const [ia, ib] = [ca.innerHTML, cb.innerHTML], [ta, tb] = [ca.title, cb.title];
  ca.innerHTML = ib; cb.innerHTML = ia;
  ca.title = ta.split(' — ')[0] + (tb.includes(' — ') ? ' — ' + tb.split(' — ').slice(1).join(' — ') : '');
  cb.title = tb.split(' — ')[0] + (ta.includes(' — ') ? ' — ' + ta.split(' — ').slice(1).join(' — ') : '');
  const hasA = ca.classList.contains('has'), hasB = cb.classList.contains('has');
  ca.classList.toggle('has', hasB); cb.classList.toggle('has', hasA);
}

/* Vista previa → aplicar. Los cambios "staged" van a la copia de trabajo (se escriben al Guardar). */
async function previewAndApply(action, params, after) {
  let plan;
  try { plan = await api('/api/plan', { action, params }); } catch (e) { return toast(errText(e), true); }
  const files = !plan.staged && plan.files.length ? `<p class="muted">${t(plan.action === 'delete_slot' ? 'preview.files_deleted' : 'preview.files')}: <code>${plan.files.map(esc).join(', ')}</code></p>` : '';
  const note = plan.staged ? `<div class="msg info"><span class="lv">${t('level.info')}</span><span>${t('preview.staged_note')}</span></div>` : '';
  const blocked = plan.blocked ? `<p class="msg block"><span>${t('preview.blocked')}</span></p>` : '';
  const code = plan.needs_code && !plan.blocked ? `<label class="codeask">🔐 ${t('lock.code_again')}<input id="pv-code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="000000"></label>` : '';
  showModal(t('preview.title'), messagesHtml(plan.messages) + note + files + blocked + code, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: plan.staged ? t('preview.add') : t('common.apply'), primary: true, disabled: plan.blocked, onClick: async () => {
      const typed = plan.needs_code ? ($('#pv-code').value || '').trim() : undefined;
      if (plan.needs_code && typed.length !== 6) return toast(t('err.lock_bad_code'), true);
      if (plan.needs_code) {
        try { const rep = await api('/api/apply', { id: plan.id, code: typed });
          closeModal();
          if (rep.staged) { toast(t('editor.staged_toast')); after && await after(); return; }
          showModal(t('result.title'), resultHtml(rep), [{ label: t('common.close'), primary: true, onClick: async () => { closeModal(); after && await after(); } }]);
        } catch (e) { toast(errText(e), true); if (String(e.message) !== 'lock_bad_code') closeModal(); else $('#pv-code').select(); }
        return;
      }
      lockModal();
      try {
        const rep = await api('/api/apply', { id: plan.id });
        if (rep.staged) { closeModal(); toast(t('editor.staged_toast')); after && await after(); return; }
        showModal(t('result.title'), resultHtml(rep), [{ label: t('common.close'), primary: true, onClick: async () => { closeModal(); after && await after(); } }]);
      } catch (e) { closeModal(); toast(errText(e), true); }
    } }]);
}

/* ------------------------------------------------------------------ idioma (centrado, dos listas) */
function langModal(first) {
  const st = S.state.settings;
  const opts = sel => Object.entries(UI_LANGS).map(([k, v]) => `<option value="${k}" ${sel === k ? 'selected' : ''}>${v}</option>`).join('');
  const topts = sel => Object.entries(LANG_NAMES).map(([k, v]) => `<option value="${k}" ${sel === k ? 'selected' : ''}>${v}</option>`).join('');
  return new Promise(resolve => {
    showModal('Idioma · Language · Язык', `<div class="stack">
      <label>${t('settings.ui_lang')} · App language<select id="l-ui">${opts(st.ui_lang || 'es')}</select></label>
      <label>${t('settings.term_lang')} · Game content language<select id="l-term">${topts(st.term_lang || 'es')}</select></label>
      <p class="muted" style="margin:0">${t('settings.term_note')}</p></div>`, [
      ...(first ? [] : [{ label: t('common.cancel'), onClick: () => { closeModal(); resolve(false); } }]),
      { label: t('common.continue'), primary: true, onClick: async () => {
        const ui = $('#l-ui').value, term = $('#l-term').value;
        await api('/api/settings', { ui_lang: ui, term_lang: term, lang_chosen: true });
        await refreshState(); await loadLang(ui, term); closeModal(); resolve(true);
      } }]);
  });
}

/* ------------------------------------------------------------------ estado */
async function refreshState() {
  S.state = await api('/api/state');
  const run = S.state.game_running;
  const pill = `<span class="pill ${run ? 'bad' : run === false ? 'ok' : 'warn'}">● ${t(run ? 'status.game_running' : run === false ? 'status.game_closed' : 'status.game_unknown')}</span>`;
  $('#status').innerHTML = `${pill}<span>${t('status.folder')}:<br><code>${esc(S.state.folder || t('status.no_folder'))}</code></span><span>v${esc(S.state.version)}</span>`;
  const alone = S.state.settings && S.state.settings.allow_unprotected && !(S.state.lock || {}).enabled
    ? `<span class="pill bad alonebadge" title="${esc(rawT('lock.alone_badge_tip'))}">⚠ ${t('lock.alone_badge')}</span>` : '';
  $('#start-status').innerHTML = alone + pill;
  $('#alone-badge').innerHTML = alone;
}
setInterval(() => api('/api/ping').catch(() => {}), 5000);
setInterval(() => refreshState().catch(() => {}), 20000);
window.addEventListener('beforeunload', e => { if (S.sess?.dirty && !S.quitting) { e.preventDefault(); e.returnValue = ''; } });
window.addEventListener('pagehide', () => { try { navigator.sendBeacon(`/api/bye?t=${encodeURIComponent(TOKEN)}`, '{}'); } catch (_) {} });
try { new EventSource(`/api/live?t=${encodeURIComponent(TOKEN)}`); } catch (_) {}   // el servidor sabe si la ventana sigue abierta

/* ================================================================== PANTALLA DE INICIO */
async function showStart() {
  $('#editor').hidden = true; $('#start').hidden = false;
  const main = $('#start-main');
  main.innerHTML = `<p class="muted">${t('common.loading')}</p>`;
  try { S.slots = (await api('/api/slots')).slots; } catch (e) {
    main.innerHTML = `<div class="card stack" style="max-width:640px"><p>${errText(e)}</p>${folderForm()}</div>`; bindFolderForm(); return;
  }
  try { S.points = (await api('/api/points')).points; } catch (e) { S.points = []; }
  const cards = S.slots.filter(s => s.files).map(s => {
    const f = newest(s), ships = f.ships.filter(x => x.model).length;
    return `<div class="card slotcard" data-slot="${s.slot}">
      <div class="row between"><h2>${t('common.slot')} ${s.slot} · ${esc(slotName(s))}</h2></div>
      ${f.name_ok === false ? `<p class="msg warn"><span>${t('slots.name_lost', { name: esc(f.name) })}</span></p>` : ''}
      <div class="kv">
        <span>${t('slots.location')}</span><span>${esc(galLabel(f.galaxy))} · ${t('common.system')} ${f.address.system}${f.summary ? `<br><span class="muted">${esc(f.summary)}</span>` : ''}</span>
        <span>${t('slots.state')}</span><span>${esc(t('state.' + f.state))}</span>
        <span>${t('slots.ships')}</span><span>${ships}</span>
        <span>${t('slots.playtime')}</span><span>${fmtHours(f.playtime)}</span>
        <span>${t('slots.saved')}</span><span>${fmtDate(f.mtime)}</span>
        <span>${t('slots.freighter')}</span><span>${freighterHtml(f.freighter)}</span>
      </div>
      <div class="row">
        <button class="btn primary" data-act="edit">${t('start.edit')}</button>
        <button class="btn" data-act="backup">${t('start.backup')}</button>
        <button class="btn" data-act="copy">${t('slots.copy')}</button>
        <button class="btn" data-act="toxbox" title="${esc(rawT('toxbox.tip'))}">${t('toxbox.btn')}</button>
        <button class="btn danger" data-act="delete" ${protectedOk() ? '' : `disabled title="${esc(rawT('start.delete_needs_lock'))}"`}>${t('start.delete')}</button>
      </div></div>`;
  }).join('');
  const kind = p => p.kind === 'point' ? t('points.kind.point') : t('points.kind.auto');
  const rows = S.points.map(p => `<tr>
      <td><b>${esc(p.save_name || t('common.unnamed'))}</b>${p.label ? `<br><span class="muted">${esc(p.label)}</span>` : p.action ? `<br><span class="muted">${esc(t('action.' + p.action))}</span>` : ''}
        ${backupChanges(p)}</td>
      <td>${p.from_slot ?? p.slot ?? '—'}</td>
      <td>${esc(p.summary || '—')}</td>
      <td>${fmtHours(p.playtime)}</td>
      <td>${fmtDate(p.created)}</td>
      <td><span class="tag ${p.kind === 'point' ? 'new' : ''}">${kind(p)}</span>${p.extra ? `<br><span class="muted small">💾 ${t('points.extra')}</span>` : ''}</td>
      <td class="right"><button class="btn" data-restore="${esc(p.id)}">${t('start.restore_to')}</button></td></tr>`).join('');
  // Steam and Xbox / Game Pass side by side, with the same weight (v0.11.0)
  let xb = { accounts: [] };
  try { xb = await api('/api/xbox', null, { quiet: true }); } catch (e) { /* older server or no access: Steam only */ }
  S.xbox = xb;
  const xslots = xb.accounts.reduce((n, a) => n + (a.slots || []).length, 0);
  const nSteam = S.slots.filter(x => x.files).length;
  if (!S.platform && nSteam && xslots) {                  // both platforms on this PC: ask which one first
    platformPick(main, nSteam, xslots, xb);
    return;
  }
  if (!S.platform) S.platform = xslots && !nSteam ? 'xbox' : 'steam';     // only one platform: straight to it
  const plat = !(nSteam && xslots) ? '' : `<div class="frtabs plat">${[['steam', 'Steam', S.slots.filter(x => x.files).length], ['xbox', 'Xbox / Game Pass', xslots]]
    .map(([id, label, n]) => `<button class="frtab ${S.platform === id ? 'active' : ''}" data-plat="${id}"><span>${label}</span><b class="frn">${n}</b></button>`).join('')}</div>`;
  const xcards = xb.accounts.map(a => a.error ? `<div class="card"><p class="msg warn"><span>${esc(a.account)}: ${esc(a.error)}</span></p></div>`
    : (a.slots || []).map(d => {
      const f = newest(d) || {}, ships = (f.ships || []).filter(x => x.model).length;
      return `<div class="card slotcard" data-xroot="${esc(a.root)}" data-xslot="${d.slot}">
        <div class="row between"><h2>${t('common.slot')} ${d.slot} · ${esc(f.name || t('common.unnamed'))}</h2><span class="tag">Xbox · ${esc(a.account)}</span></div>
        <div class="kv">
          ${f.address ? `<span>${t('slots.location')}</span><span>${esc(galLabel(f.galaxy))} · ${t('common.system')} ${f.address.system}${f.summary ? `<br><span class="muted">${esc(f.summary)}</span>` : ''}</span>` : ''}
          <span>${t('slots.ships')}</span><span>${ships}</span>
          <span>${t('slots.playtime')}</span><span>${fmtHours(f.playtime)}</span>
          ${f.freighter ? `<span>${t('slots.freighter')}</span><span>${freighterHtml(f.freighter)}</span>` : ''}
        </div>
        <div class="row"><button class="btn primary" data-xedit>${t('start.edit')}</button>
          <button class="btn" data-xact="copy" title="${esc(rawT('xbox.copy_tip'))}">${t('xbox.copy')}</button>
          <button class="btn" data-xact="restore" title="${esc(rawT('xbox.restore_tip'))}">${t('xbox.restore')}</button>
          <button class="btn" data-xact="tosteam" title="${esc(rawT('xbox.tosteam_tip'))}">${t('xbox.tosteam')}</button>
          <button class="btn danger" data-xact="delete" ${protectedOk() ? '' : `disabled title="${esc(rawT('start.delete_needs_lock'))}"`}>${t('start.delete')}</button></div></div>`;
    }).join('') + (a.deleted || []).map(n => `<div class="card slotcard" data-xroot="${esc(a.root)}" data-xslot="${n}">
        <div class="row between"><h2>${t('common.slot')} ${n} · ${t('xbox.deleted')}</h2><span class="tag">Xbox · ${esc(a.account)}</span></div>
        <div class="row"><button class="btn" data-xact="restore" title="${esc(rawT('xbox.restore_tip'))}">${t('xbox.restore')}</button></div></div>`).join('')).join('');
  const xhelp = `<p class="help">${t('xbox.help')}</p>`;
  main.innerHTML = `
    ${S.gd && S.gd.up_to_date === false ? `<p class="msg warn"><span>${t('gd.old_help')}</span></p>` : ''}
    <h1>${t('start.title')}</h1>${plat}
    ${S.platform === 'xbox' ? `${xhelp}<div class="row">${xb.accounts.filter(a => !a.error).map(a => `<button class="btn" data-xbackup="${esc(a.root)}" title="${esc(rawT('xbox.backup_tip'))}">💾 ${t('xbox.backup_now', { a: esc(a.account) })}</button>`).join(' ')}</div>
      <div class="grid">${xcards || `<p class="muted">${t('xbox.none')}</p>`}</div><p class="muted small">${t('xbox.slots_note')}</p>` : `<p class="help">${t('start.help')}</p>
    <div class="grid">${cards || `<p class="muted">${t('status.no_folder')}</p>`}</div>`}
    ${S.platform === 'xbox' ? '' : `<h2 style="margin-top:34px">${t('start.backups')}</h2><p class="help">${t('start.backups_help')}</p>
    <div id="bk-usage"></div>
    ${rows ? `<div class="card tablewrap"><table class="table"><thead><tr>
      <th>${t('start.col_save')}</th><th>${t('common.slot')}</th><th>${t('slots.location')}</th><th>${t('slots.playtime')}</th>
      <th>${t('start.col_date')}</th><th>${t('start.col_kind')}</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`
      : `<p class="muted">${t('points.empty')}</p>`}`}`;
  main.querySelectorAll('[data-plat]').forEach(b => b.onclick = () => { S.platform = b.dataset.plat; showStart(); });
  main.querySelectorAll('[data-xedit]').forEach(b => b.onclick = () => { const c = b.closest('[data-xroot]'); openXbox(c.dataset.xroot, +c.dataset.xslot); });
  main.querySelectorAll('[data-xact]').forEach(b => b.onclick = () => { const c = b.closest('[data-xroot]'); xboxSlotDialog(c.dataset.xroot, +c.dataset.xslot, b.dataset.xact, xb); });
  main.querySelectorAll('[data-xbackup]').forEach(b => b.onclick = async () => {
    let r; try { r = await api('/api/xbox/backup', { root: b.dataset.xbackup }); } catch (e) { return toast(errText(e), true); }
    toast(rawT('xbox.backup_done', { id: r.id })); });
  main.querySelectorAll('[data-act]').forEach(b => b.onclick = () => startAction(+b.closest('[data-slot]').dataset.slot, b.dataset.act));
  main.querySelectorAll('[data-restore]').forEach(b => b.onclick = () => restoreTo(b.dataset.restore));
  if ($('#bk-usage')) backupUsage($('#bk-usage'), showStart);
  main.insertAdjacentHTML('beforeend', `<div id="imp-space"></div>`);
  importedSection($('#imp-space'));
}

/* Xbox / Game Pass desde Inicio: copiar un slot sobre otro o devolverlo como estaba en un respaldo.
   Antes de escribir se respalda toda la carpeta de esa cuenta; con el juego abierto no se escribe nada. */
async function xboxSlotDialog(root, slot, op, xb) {
  const acct = xb.accounts.find(a => a.root === root) || { slots: [] };
  if (op === 'tosteam') return toSteamDialog({ kind: 'xbox', root, slot });
  if (op === 'delete') {
    const lock = !!(S.state.lock && S.state.lock.enabled);
    return showModal(t('xbox.delete_title', { n: slot }), `<p>${t('xbox.delete_ask', { n: slot })}</p>
      <p class="msg warn"><span>${t('xbox.delete_warn')}</span></p><p class="muted small">${t('xbox.write_rules')}</p>
      ${lock ? `<label class="codeask">🔐 ${t('lock.code_again')}<input id="xd-code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="000000"></label>` : ''}`, [
      { label: t('common.cancel'), onClick: closeModal },
      { label: t('start.delete'), primary: true, danger: true, onClick: () => xboxSlotRun(root, { op: 'delete', slot, code: lock ? $('#xd-code').value.trim() : '' }) }]);
  }
  if (op === 'copy') {
    const others = acct.slots.filter(d => d.slot !== slot);
    if (!others.length) return toast(rawT('xbox.copy_none'), true);
    return showModal(t('xbox.copy_title', { n: slot }), `<p>${t('xbox.copy_ask', { n: slot })}</p>
      <label>${t('xbox.copy_to')} <select id="xc-dst">${others.map(d => `<option value="${d.slot}">${t('common.slot')} ${d.slot} · ${esc((newest(d) || {}).name || t('common.unnamed'))}</option>`).join('')}</select></label>
      <p class="msg warn"><span>${t('xbox.copy_warn')}</span></p><p class="muted small">${t('xbox.write_rules')}</p>`, [
      { label: t('common.cancel'), onClick: closeModal },
      { label: t('xbox.copy_ok'), primary: true, onClick: () => xboxSlotRun(root, { op: 'copy', src: slot, dst: +$('#xc-dst').value }) }]);
  }
  let r; try { r = await api('/api/xbox/backups', { root }); } catch (e) { return toast(errText(e), true); }
  const list = r.backups.filter(b => b.slots.includes(slot));
  if (!list.length) return showModal(t('xbox.restore_title', { n: slot }), `<p>${t('xbox.restore_none')}</p>`, [{ label: t('common.close'), primary: true, onClick: closeModal }]);
  showModal(t('xbox.restore_title', { n: slot }), `<p>${t('xbox.restore_ask', { n: slot })}</p>
    <label>${t('xbox.restore_from')} <select id="xr-b">${list.map(b => `<option value="${esc(b.id)}">${fmtDate(b.time)}${b.note ? ' · ' + esc(b.note) : ''}</option>`).join('')}</select></label>
    <p class="msg warn"><span>${t('xbox.restore_warn')}</span></p><p class="muted small">${t('xbox.write_rules')}</p>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('xbox.restore_ok'), primary: true, onClick: () => xboxSlotRun(root, { op: 'restore', backup: $('#xr-b').value, slot }) }]);
}
async function xboxSlotRun(root, body) {
  lockModal();
  let r; try { r = await api('/api/xbox/slot', { root, ...body }); } catch (e) { closeModal(); return toast(errText(e), true); }
  closeModal();
  showModal(t('xbox.slot_done_title'), `<p>${r.deleted ? t('xbox.delete_done', { n: body.slot }) : t('xbox.slot_done', { n: r.written.length })}</p>${r.removed ? `<p>${t('msg.bases_removed', r.removed)}</p><p>${r.removed.owner ? t('msg.owner_changed', { name: esc(r.removed.owner.USN || r.removed.owner.UID) }) : t('msg.owner_unknown')}</p>` : ''}<p class="muted small">${t('xbox.slot_done_backup', { id: esc(r.backup) })}</p>`,
    [{ label: t('common.close'), primary: true, onClick: () => { closeModal(); showStart(); } }]);
}

/* A Xbox / Game Pass: en esta PC (si hay una cuenta de Xbox con el juego) o como carpeta para llevarla a otra PC,
   donde se importa y se escribe con «A Xbox…» desde su tarjeta. src: { slot } de Steam o { imp } importada. */
function toXboxDialog(src, name) {
  const accts = (S.xbox && S.xbox.accounts || []).filter(a => !a.error);
  const free = a => Array.from({ length: 15 }, (_, i) => i + 1).filter(n => !(a.slots || []).some(d => d.slot === n));
  const opts = accts.flatMap(a => free(a).map(n => `<option value="${esc(a.root)}|${n}">${esc(a.account)} · ${t('common.slot')} ${n}${(a.deleted || []).includes(n) ? ' · ' + t('xbox.deleted') : ''}</option>`));
  if (src.imp && !opts.length) return toast(rawT('toxbox.none'), true);
  const here = opts.length ? `<h3>${t('toxbox.here')}</h3><label>${t('toxbox.dest')} <select id="tx-dst">${opts.join('')}</select></label>
    <p class="msg warn"><span>${t('toxbox.warn')}</span></p><p class="msg info"><span>${t('toxbox.no_bases')}</span></p><p class="muted small">${t('xbox.write_rules')}</p>
    <div class="row"><button class="btn primary" id="tx-write">${t('toxbox.ok')}</button></div>` : '';
  const away = src.imp ? '' : `<h3>${t('toxbox.away')}</h3><p class="help">${t('toxbox.away_help')}</p>
    <label>${t('imp.export_dest')}<span class="pathrow"><input id="tx-out" placeholder="E:\\Descargas">${browseBtn('tx-out')}</span></label><p class="muted small">${t('imp.export_note')}</p>
    <div class="row"><button class="btn" id="tx-share">${t('toxbox.share')}</button></div>`;
  showModal(t('toxbox.title'), `<p>${t('toxbox.ask', { name: esc(name) })}</p>${here}${away}`, [{ label: t('common.cancel'), onClick: closeModal }], true);
  if ($('#tx-write')) $('#tx-write').onclick = () => { const [root, n] = $('#tx-dst').value.split('|'); xboxSlotRun(root, { op: 'from_steam', ...src, src: src.slot, dst: +n }); };
  if ($('#tx-share')) $('#tx-share').onclick = async () => {
    let r; try { r = await api('/api/xbox/share', { slot: src.slot, dest: $('#tx-out').value }); } catch (e) { return toast(errText(e), true); }
    closeModal();
    showModal(t('imp.exported'), `<p>${t('imp.exported_where', { folder: esc(r.folder) })}</p><p class="muted small">${esc(r.files.join(', '))}</p>
      <p>${t('toxbox.shared_send')}</p>`, [{ label: t('common.close'), primary: true, onClick: closeModal }]);
  };
}

/* Una partida de Xbox o importada a un slot de Steam libre (nunca encima de otra partida) */
function toSteamDialog(src) {
  const used = new Set((S.slots || []).filter(s => s.files).map(s => s.slot));
  const free = Array.from({ length: 15 }, (_, i) => i + 1).filter(n => !used.has(n));
  const steamHere = used.size || ((S.state && S.state.roots) || []).length;     // a Game Pass-only PC has no Steam folder
  const go = () => previewAndApply('to_steam', { ...src, dest_slot: +$('#ts-dst').value }, showStart);
  if (src.kind !== 'xbox') {
    if (!free.length) return toast(rawT('tosteam.none'), true);
    return showModal(t('tosteam.title'), `<p>${t('tosteam.ask')}</p>
      <label>${t('tosteam.dest')} <select id="ts-dst">${free.map(n => `<option value="${n}">${t('common.slot')} ${n} · ${t('start.empty_slot')}</option>`).join('')}</select></label>`, [
      { label: t('common.cancel'), onClick: closeModal }, { label: t('common.preview'), primary: true, onClick: go }]);
  }
  const here = steamHere && free.length ? `<h3>${t('toxbox.here')}</h3><p>${t('tosteam.ask')}</p>
    <label>${t('tosteam.dest')} <select id="ts-dst">${free.map(n => `<option value="${n}">${t('common.slot')} ${n} · ${t('start.empty_slot')}</option>`).join('')}</select></label>
    <div class="row"><button class="btn primary" id="ts-write">${t('common.preview')}</button></div>` : '';
  const away = `<h3>${t('toxbox.away')}</h3><p class="help">${t('tosteam.away_help')}</p>
    <label>${t('imp.export_dest')}<span class="pathrow"><input id="ts-out" placeholder="E:\\Descargas">${browseBtn('ts-out')}</span></label><p class="muted small">${t('imp.export_note')}</p>
    <div class="row"><button class="btn" id="ts-share">${t('tosteam.share')}</button></div>`;
  showModal(t('tosteam.title2'), here + away, [{ label: t('common.cancel'), onClick: closeModal }], true);
  if ($('#ts-write')) $('#ts-write').onclick = go;
  $('#ts-share').onclick = async () => {
    let r; try { r = await api('/api/xbox/share', { root: src.root, slot: src.slot, dest: $('#ts-out').value }); } catch (e) { return toast(errText(e), true); }
    closeModal();
    showModal(t('imp.exported'), `<p>${t('imp.exported_where', { folder: esc(r.folder) })}</p><p class="muted small">${esc(r.files.join(', '))}</p>
      <p>${t('tosteam.shared_send')}</p>`, [{ label: t('common.close'), primary: true, onClick: closeModal }]);
  };
}

/* ---- other players' saves: a separate space (import, view or edit, export back in the owner's format) ---- */
async function importedSection(box) {
  let d;
  try { d = await api('/api/imported'); } catch (e) { box.innerHTML = ''; return; }
  S.imported = d;
  const card = i => {
    if (i.error) return `<div class="card impcard"><p class="msg warn"><span>${esc(i.id)}: ${esc(i.error)}</span></p></div>`;
    const f = (i.summary && i.summary.files || [])[0] || {};
    const ships = (f.ships || []).filter(x => x.model).length;
    return `<div class="card impcard" data-imp="${esc(i.id)}">
      <div class="row between"><h2>📥 ${esc(i.label || f.name || i.id)}</h2>
        <span class="tag">${i.kind === 'xbox' ? 'Xbox / Game Pass' : 'Steam'} · ${t('common.slot')} ${i.slot}</span></div>
      ${i.readonly ? `<p class="small"><span class="pill">🔒 ${t('imp.readonly')}</span></p>` : ''}
      <div class="kv">
        <span>${t('imp.save_name')}</span><span>${esc(f.name || '—')}</span>
        ${f.address ? `<span>${t('slots.location')}</span><span>${esc(galLabel(f.galaxy))} · ${t('common.system')} ${f.address.system}</span>` : ''}
        <span>${t('slots.ships')}</span><span>${ships}</span>
        <span>${t('slots.playtime')}</span><span>${fmtHours(f.playtime)}</span>
        <span>${t('imp.imported_at')}</span><span>${fmtDate(i.imported)}</span>
      </div>
      <div class="row">
        <button class="btn primary" data-impact="open">${i.readonly ? t('imp.view') : t('imp.edit')}</button>
        <button class="btn" data-impact="export">${t('imp.export')}</button>
        <button class="btn" data-impact="tosteam" title="${esc(rawT('xbox.tosteam_tip'))}">${t('xbox.tosteam')}</button>
        <button class="btn" data-impact="toxbox" title="${esc(rawT('toxbox.tip_imp'))}">${t('toxbox.btn')}</button>
        <button class="btn" data-impact="ro">${i.readonly ? t('imp.allow_edit') : t('imp.make_ro')}</button>
        <button class="btn danger" data-impact="remove">${t('imp.remove')}</button>
      </div></div>`;
  };
  box.innerHTML = `<h2 style="margin-top:34px">${t('imp.title')}</h2><p class="help">${t('imp.help')}</p>
    <div class="row"><button class="btn primary" id="imp-add">📥 ${t('imp.add')}</button></div>
    <div class="grid" style="margin-top:12px">${d.items.map(card).join('') || `<p class="muted">${t('imp.none')}</p>`}</div>`;
  $('#imp-add').onclick = importDialog;
  box.querySelectorAll('[data-impact]').forEach(b => b.onclick = () => {
    const id = b.closest('[data-imp]').dataset.imp, it = d.items.find(x => x.id === id);
    ({ open: () => openImported(id), export: () => exportDialog(it), tosteam: () => toSteamDialog({ kind: 'imported', id }), toxbox: () => toXboxDialog({ imp: id }, it.label || id), ro: () => toggleReadonly(it), remove: () => removeImported(it) })[b.dataset.impact]();
  });
}
function importDialog() {
  showModal(t('imp.add'), `<p class="help">${t('imp.add_help')}</p>
    <label>${t('imp.path')}<input id="imp-path" placeholder="E:\\Descargas\\partida_de_mi_amigo"></label>
    <div id="imp-found"></div>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('imp.scan'), primary: true, onClick: importStep }], true);
  const go = $('#modal-actions .primary');
  $('#imp-path').oninput = () => { go.textContent = t($('#imp-path').value.trim() ? 'imp.import_now' : 'imp.scan'); };
}
/* sin ruta: abre el explorador para elegir el .zip; con ruta: importa (si trae varias partidas, se elige cuál) */
async function importStep() {
  const inp = $('#imp-path'), go = $('#modal-actions .primary');
  if (inp.value.trim()) return scanImport(true);
  go.disabled = true;
  try {
    const r = await api('/api/pick', { kind: 'zip' });
    if (r.unavailable) toast(rawT('pick.unavailable'), true);
    else if (r.path) { inp.value = r.path; inp.oninput(); }
  } catch (e) { toast(errText(e), true); } finally { go.disabled = false; }
}
async function scanImport(direct = false) {
  const path = $('#imp-path').value.trim(), box = $('#imp-found');
  if (!path) return;
  box.innerHTML = `<p class="muted">${t('common.working')}</p>`;
  let r;
  try { r = await api('/api/imported/scan', { path }); } catch (e) { box.innerHTML = `<p class="msg block"><span>${errText(e)}</span></p>`; return; }
  if (direct && r.slots.length === 1) {               // one save in it: nothing to choose, import it now
    try { await api('/api/imported/add', { path, slot: r.slots[0].slot, label: '', readonly: false }); }
    catch (e) { box.innerHTML = `<p class="msg block"><span>${errText(e)}</span></p>`; return; }
    closeModal(); toast(t('imp.done')); return showStart();
  }
  const opts = r.slots.map((sl, n) => { const f = (sl.files || [])[0] || {};
    return `<label class="chk"><input type="radio" name="imp-slot" value="${sl.slot}" ${n ? '' : 'checked'}>
      ${t('common.slot')} ${sl.slot} · ${esc(f.name || t('common.unnamed'))} · ${fmtHours(f.playtime)}</label>`; }).join('');
  box.innerHTML = `<p class="msg info"><span>${t(r.kind === 'xbox' ? 'imp.found_xbox' : 'imp.found_steam', { n: r.slots.length })}</span></p>
    <div class="stack">${opts}</div>
    <label>${t('imp.label')}<input id="imp-label" maxlength="60" placeholder="${esc(rawT('imp.label_ph'))}"></label>
    <label class="chk"><input type="checkbox" id="imp-ro"> ${t('imp.ro_check')}</label>
    <p class="muted small">${t('imp.note')}</p>`;
  $('#modal-actions').innerHTML = '';
  const add = (label, cls, fn) => { const b = document.createElement('button'); b.className = 'btn ' + cls; b.textContent = label; b.onclick = fn; $('#modal-actions').appendChild(b); };
  add(t('common.cancel'), '', closeModal);
  add(t('imp.do_import'), 'primary', async () => {
    const slot = +(document.querySelector('[name=imp-slot]:checked') || {}).value || 1;
    try { await api('/api/imported/add', { path, slot, label: $('#imp-label').value, readonly: $('#imp-ro').checked }); }
    catch (e) { return toast(errText(e), true); }
    closeModal(); toast(t('imp.done')); showStart();
  });
}
/* First screen when this PC has saves on both platforms: the app's own welcome, then the choice */
const PLAT_ART = {
  steam: `<svg viewBox="0 0 120 90" aria-hidden="true"><defs><linearGradient id="pgS" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7cc4ff"/><stop offset="1" stop-color="#2d6fb3"/></linearGradient></defs>
    <rect x="12" y="8" width="96" height="58" rx="6" fill="none" stroke="url(#pgS)" stroke-width="4"/><rect x="20" y="16" width="80" height="42" rx="3" fill="url(#pgS)" opacity=".18"/>
    <path d="M50 66v10M70 66v10M38 80h44" stroke="url(#pgS)" stroke-width="4" stroke-linecap="round"/><circle cx="60" cy="37" r="9" fill="none" stroke="url(#pgS)" stroke-width="3"/><circle cx="60" cy="37" r="3" fill="url(#pgS)"/></svg>`,
  xbox: `<svg viewBox="0 0 120 90" aria-hidden="true"><defs><linearGradient id="pgX" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#6ff0b0"/><stop offset="1" stop-color="#1f9a62"/></linearGradient></defs>
    <path d="M30 30c6-8 54-8 60 0l12 30c3 9-6 14-12 8l-10-10H40L30 68c-6 6-15 1-12-8z" fill="none" stroke="url(#pgX)" stroke-width="4" stroke-linejoin="round"/>
    <path d="M38 40v12M32 46h12" stroke="url(#pgX)" stroke-width="4" stroke-linecap="round"/><circle cx="78" cy="42" r="3.5" fill="url(#pgX)"/><circle cx="86" cy="50" r="3.5" fill="url(#pgX)"/></svg>`,
};
function platformPick(main, nSteam, nXbox, xb) {
  const latest = list => list.map(newest).filter(Boolean).sort((a, b) => (b.mtime || 0) - (a.mtime || 0))[0];
  const st = latest(S.slots.filter(x => x.files));
  const xs = latest(xb.accounts.flatMap(a => a.slots || []));
  const card = (id, label, n, f, note) => `<button class="platcard ${id}" data-pick="${id}">
      <div class="platart">${PLAT_ART[id]}</div>
      <div class="plattx"><span class="platname">${label}</span>
        <span class="platn">${t(n === 1 ? 'plat.count1' : 'plat.count', { n })}</span>
        ${f ? `<span class="platlast">${t('plat.latest')}: <b>${esc(f.name || t('common.unnamed'))}</b></span>
          <span class="muted small">${f.galaxy != null ? esc(galLabel(f.galaxy)) + ' · ' : ''}${fmtHours(f.playtime)}${f.mtime ? ' · ' + fmtDate(f.mtime) : ''}</span>` : ''}
        <span class="muted small">${note}</span></div>
      <span class="platgo">${t('plat.enter')} →</span></button>`;
  main.innerHTML = `<section class="welcome">
      <div class="wlogo"><img src="logo.png" alt="Olympian"></div>
      <h1 class="wtitle">Olympian</h1><p class="wsub">NMS Save Editor</p>
      <p class="wask">${t('plat.ask')}</p>
      <div class="platpick">${card('steam', 'Steam', nSteam, st, t('plat.steam_note'))}${card('xbox', 'Xbox / Game Pass', nXbox, xs, t('plat.xbox_note'))}</div>
      <p class="muted small">${t('plat.switch')}</p></section>`;
  main.querySelectorAll('[data-pick]').forEach(b => b.onclick = () => { S.platform = b.dataset.pick; showStart(); });
}
async function openXbox(root, slot) {
  try { S.sess = await api('/api/xbox/open', { root, slot }); } catch (e) { return toast(errText(e), true); }
  S.order = null; S.travel.galaxy = null; S.view = 'summary';
  $('#start').hidden = true; $('#editor').hidden = false;
  renderEditor();
}
async function openImported(id) {
  try { S.sess = await api('/api/imported/open', { id }); } catch (e) { return toast(errText(e), true); }
  S.order = null; S.travel.galaxy = null; S.view = 'summary';
  $('#start').hidden = true; $('#editor').hidden = false;
  renderEditor();
}
async function toggleReadonly(it) {
  try { await api('/api/imported/readonly', { id: it.id, readonly: !it.readonly }); } catch (e) { return toast(errText(e), true); }
  showStart();
}
function removeImported(it) {
  showModal(t('imp.remove'), `<p>${t('imp.remove_q', { name: esc(it.label || it.id) })}</p>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('imp.remove'), danger: true, onClick: async () => {
      try { await api('/api/imported/remove', { id: it.id }); } catch (e) { return toast(errText(e), true); }
      closeModal(); showStart(); } }]);
}
function exportDialog(it) {
  const canX = it.kind === 'xbox' && !!it.xbox;
  showModal(t('imp.export'), `<p class="help">${t('imp.export_help')}</p>
    <div class="stack">
      <label class="chk"><input type="radio" name="imp-fmt" value="steam" checked> ${t('imp.fmt_steam')}</label>
      <label class="chk"><input type="radio" name="imp-fmt" value="xbox" ${canX ? '' : 'disabled'}> ${t('imp.fmt_xbox')}</label>
      <p class="muted small">${t(canX ? 'imp.xbox_help' : it.kind === 'xbox' ? 'imp.xbox_reimport' : 'imp.xbox_only')}</p>
    </div>
    <div id="exp-steam"><label>${t('imp.export_slot')}<input id="exp-slot" type="number" min="1" max="15" value="${it.kind === 'steam' ? it.slot : 1}"></label>
    <label>${t('imp.export_dest')}<span class="pathrow"><input id="exp-dest" placeholder="E:\\Descargas">${browseBtn('exp-dest')}</span></label>
    <p class="muted small">${t('imp.export_note')}</p></div>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('imp.export'), primary: true, onClick: async () => {
      if ((document.querySelector('[name=imp-fmt]:checked') || {}).value === 'xbox') return xboxExport(it);
      let r;
      try { r = await api('/api/imported/export', { id: it.id, format: 'steam', slot: +$('#exp-slot').value, dest: $('#exp-dest').value }); }
      catch (e) { return toast(errText(e), true); }
      closeModal();
      showModal(t('imp.exported'), `<p>${t('imp.exported_where', { folder: esc(r.folder) })}</p>
        <p class="muted small">${esc(r.files.join(', '))}</p><p>${t('imp.exported_send')}</p>`, [{ label: t('common.close'), primary: true, onClick: closeModal }]);
    } }], true);
  document.querySelectorAll('[name=imp-fmt]').forEach(r => r.addEventListener('change', () => {
    $('#exp-steam').hidden = r.value === 'xbox' && r.checked; }));
}
/* devolver la partida a la carpeta de Game Pass de la que vino: vista previa, luego escribir */
async function xboxExport(it) {
  let p;
  try { p = await api('/api/imported/export', { id: it.id, format: 'xbox', mode: 'preview' }); }
  catch (e) { return toast(errText(e), true); }
  closeModal();
  const probs = p.problems.map(c => `<p class="msg block"><span class="lv">${t('level.block')}</span><span>${t('err.' + c)}</span></p>`).join('');
  const rows = p.writes.map(w => `<li><b>${esc(w.container)}</b> · ${fmtBytes(w.bytes)}</li>`).join('');
  showModal(t('imp.xbox_title'), `<p>${t('imp.xbox_where', { folder: esc(p.root), slot: p.slot })}</p>
    ${rows ? `<ul>${rows}</ul>` : ''}${probs}
    ${p.game_unknown ? `<p class="msg warn"><span>${t('imp.xbox_game_unknown')}</span></p>` : ''}
    <p class="muted small">${t('imp.xbox_steps')}</p>`, [
    { label: t('common.cancel'), onClick: closeModal },
    ...(p.problems.length ? [] : [{ label: t('imp.xbox_write'), primary: true, onClick: async () => {
      let r;
      try { r = await api('/api/imported/export', { id: it.id, format: 'xbox', mode: 'apply' }); }
      catch (e) { return toast(errText(e), true); }
      closeModal();
      showModal(t('imp.xbox_done_title'), `<p>${t('imp.xbox_done', { folder: esc(r.root) })}</p>
        <p class="muted small">${t('imp.xbox_backup', { folder: esc(r.backup) })}</p><p>${t('imp.xbox_after')}</p>`,
        [{ label: t('common.close'), primary: true, onClick: closeModal }]);
    } }])], true);
}

/* espacio que ocupan los respaldos y purga (se conservan siempre los más recientes) */
const fmtBytes = n => n >= 1073741824 ? `${(n / 1073741824).toFixed(2)} GB` : n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(0, Math.round(n / 1024))} KB`;
async function backupUsage(box, after) {
  if (!box) return;
  let d;
  try { d = await api('/api/backups', null, { quiet: true }); } catch (e) { box.innerHTML = ''; return; }
  const line = (k, u) => `<span>${t('bk.' + k)}: <b>${fmtBytes(u.backups + u.points)}</b> <span class="muted small">(${t('bk.detail', { a: u.n_backups, ab: fmtBytes(u.backups), p: u.n_points, pb: fmtBytes(u.points) })})</span></span>`;
  const rm = Object.values(d.purge).reduce((n, x) => n + x.remove.length, 0), free = Object.values(d.purge).reduce((n, x) => n + x.bytes, 0);
  box.innerHTML = `<div class="card row bkusage">${Object.entries(d.usage).map(([k, u]) => line(k, u)).join('')}
    <button class="btn small" id="bk-purge" ${rm ? '' : 'disabled'} title="${esc(rawT('bk.purge_tip', { keep: d.keep }))}">🧹 ${t('bk.purge', { n: rm, size: fmtBytes(free) })}</button></div>`;
  $('#bk-purge').onclick = () => {
    const code = d.needs_code ? `<label class="codeask">🔐 ${t('lock.code_again')}<input id="bk-code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="000000"></label>` : '';
    showModal(t('bk.purge_title'), `<div class="stack"><p>${t('bk.purge_help', { n: rm, size: fmtBytes(free), keep: d.keep })}</p>
      <div class="msg ok"><span class="lv">${t('level.ok')}</span><span>${t('bk.purge_safe', { keep: d.keep })}</span></div>${code}</div>`, [
      { label: t('common.cancel'), onClick: closeModal },
      { label: t('bk.purge_ok'), primary: true, danger: true, onClick: async () => {
        try {
          const r = await api('/api/backups/purge', { code: d.needs_code ? $('#bk-code').value.trim() : '' });
          closeModal();
          const n = Object.values(r.done).reduce((a, x) => a + x.removed, 0), f = Object.values(r.done).reduce((a, x) => a + x.freed, 0);
          toast(t('bk.purged', { n, size: fmtBytes(f) }));
          after ? after() : backupUsage(box);
        } catch (e) { toast(errText(e), true); }
      } }]);
  };
}

function slotOptions(exclude) {
  const used = Object.fromEntries(S.slots.filter(s => s.files).map(s => [s.slot, slotName(s)]));
  return Array.from({ length: 15 }, (_, i) => i + 1).filter(n => n !== exclude)
    .map(n => `<option value="${n}">${t('common.slot')} ${n} · ${used[n] ? esc(used[n]) : t('start.empty_slot')}</option>`).join('');
}

function startAction(slot, act) {
  const s = S.slots.find(x => x.slot === slot);
  if (act === 'edit') return openEditor(slot);
  if (act === 'toxbox') return toXboxDialog({ slot }, slotName(s));
  if (act === 'backup') {
    showModal(t('start.backup'), `<p>${t('start.backup_help', { slot, name: slotName(s) })}</p>
      <label>${t('slots.point_label')}<input id="f-label" maxlength="60"></label>`, [
      { label: t('common.cancel'), onClick: closeModal },
      { label: t('start.backup'), primary: true, onClick: async () => {
        try { await api('/api/points/create', { slot, label: $('#f-label').value || slotName(s) }); closeModal(); toast(t('slots.point_done')); showStart(); }
        catch (e) { toast(errText(e), true); } } }]);
  } else if (act === 'delete') {
    previewAndApply('delete_slot', { slot }, showStart);
  } else if (act === 'copy') {
    const srcs = s.files.map(f => `<option value="${f.file_index}" ${f.newest ? 'selected' : ''}>${esc(f.file)} · ${fmtDate(f.mtime)}</option>`).join('');
    showModal(t('slots.copy'), `<div class="stack">
      <label>${t('slots.copy_src')}<select id="f-src">${srcs}</select></label>
      <label>${t('slots.copy_dest')}<select id="f-dest">${slotOptions(slot)}</select></label>
      <label>${t('slots.copy_name')}<input id="f-name" maxlength="60"></label></div>`, [
      { label: t('common.cancel'), onClick: closeModal },
      { label: t('common.preview'), primary: true, onClick: () => previewAndApply('copy_slot',
        { src_file: +$('#f-src').value, dest_slot: +$('#f-dest').value, name: $('#f-name').value }, showStart) }]);
  }
}

function restoreTo(pointId) {
  const p = S.points.find(x => x.id === pointId);
  showModal(t('start.restore_to'), `<p>${t('start.restore_help', { name: p.save_name || t('common.unnamed'), date: fmtDate(p.created) })}</p>
    <label>${t('start.restore_dest')}<select id="f-dest">${slotOptions(null)}</select></label>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('common.preview'), primary: true, onClick: () => previewAndApply('restore_to', { point: pointId, dest_slot: +$('#f-dest').value }, showStart) }]);
  const from = p.from_slot ?? p.slot; if (from) $('#f-dest').value = String(from);
}

function folderForm() {
  return `<label>${t('settings.folder')}<span class="pathrow"><input id="s-folder" value="${esc(S.state.folder || (S.state.roots || [])[0] || '')}">${browseBtn('s-folder')}</span></label>
    <div class="row end"><button class="btn" id="s-folder-save">${t('settings.folder_save')}</button></div>`;
}
function bindFolderForm(after) {
  $('#s-folder-save').onclick = async () => {
    try { await api('/api/folder', { path: $('#s-folder').value }); await refreshState(); toast(t('settings.folder_ok')); (after || showStart)(); }
    catch (e) { toast(errText(e), true); }
  };
}

/* ================================================================== EDITOR */
async function openEditor(slot) {
  try { S.sess = await api('/api/session/open', { slot }); } catch (e) { return toast(errText(e), true); }
  S.order = null; S.travel.galaxy = null; S.view = 'summary';
  $('#start').hidden = true; $('#editor').hidden = false;
  renderEditor();
}
async function reloadSession() { S.sess = await api('/api/session'); S.order = null; renderEditor(); }

function renderTopbar() {
  const s = S.sess;
  const imp = s.imported;
  const nat = imp && imp.native;
  $('#editing-name').textContent = nat ? `Xbox · ${t('common.slot')} ${imp.slot} · ${slotName(s)}`
    : imp ? `📥 ${rawT('imp.badge')}: ${imp.label || slotName(s)}` : `${t('common.slot')} ${s.slot} · ${slotName(s)}`;
  $('#imp-badge').innerHTML = nat ? `<span class="pill blue" title="${esc(rawT('xbox.badge_tip'))}">Xbox / Game Pass</span>`
    : imp ? `<span class="pill ${imp.readonly ? '' : 'warn'}">${imp.readonly ? '🔒 ' + t('imp.readonly') : t('imp.editing_other')}</span>` : '';
  $('#btn-home').title = rawT('editor.home_tip'); $('#btn-home').setAttribute('aria-label', rawT('editor.home_tip'));
  const save = $('#btn-save');
  save.textContent = s.dirty ? t('editor.save_n', { n: s.changes.length }) : t('editor.save');
  save.disabled = !s.dirty; $('#btn-discard').disabled = !s.dirty;
  const last = s.changes.length && s.changes[s.changes.length - 1].summary;
  $('#btn-undo').disabled = !s.can_undo; $('#btn-redo').disabled = !s.can_redo;
  $('#btn-undo').title = rawT('editor.undo') + (s.can_undo && last ? ': ' + rawT('msg.' + last.code, shapeParams(last.p)) : '');
  $('#btn-redo').title = rawT('editor.redo');
  $('#btn-undo').setAttribute('aria-label', rawT('editor.undo')); $('#btn-redo').setAttribute('aria-label', rawT('editor.redo'));
  const xroot = nat && (imp.xbox || {}).root, xacc = xroot && ((S.xbox && S.xbox.accounts) || []).find(a => a.root === xroot);
  const xothers = xacc ? (xacc.slots || []).filter(d => d.slot !== imp.slot)     // the other slots of the same Xbox account
    .map(d => `<option value="x${d.slot}">Xbox · ${t('editor.switch_to', { slot: d.slot, name: esc((newest(d) || {}).name || '') })}</option>`).join('') : '';
  const others = xothers + S.slots.filter(x => x.files && (imp || x.slot !== s.slot))
    .map(x => `<option value="${x.slot}">${t('editor.switch_to', { slot: x.slot, name: esc(slotName(x)) })}</option>`).join('');
  $('#slot-switch').innerHTML = `<option value="${imp ? 'imp' : s.slot}" selected>${nat ? `Xbox · ${t('common.slot')} ${imp.slot} · ${esc(slotName(s))}` : imp ? '📥 ' + esc(imp.label || slotName(s)) : `${t('common.slot')} ${s.slot} · ${esc(slotName(s))}`}</option>${others}
    <option value="home">${t('editor.home')}</option>`;
  document.querySelectorAll('#nav button').forEach(b => b.classList.toggle('active', b.dataset.view === S.view));
}

function renderEditor() {
  renderTopbar();
  try {
    ({ summary: viewSummary, travel: viewTravel, ships: viewShips, freighter: viewFreighter, inventories: viewInventories, missions: viewMissions, settlements: viewSettlements, json: viewJson, settings: viewSettings })[S.view]();
  } catch (e) { console.error(e); $('#main').innerHTML = `<p class="msg block"><span>${esc(e.message)}</span></p>`; }
}
document.getElementById('nav').addEventListener('click', e => {
  const b = e.target.closest('button[data-view]'); if (!b) return;
  S.view = b.dataset.view; renderEditor();
});

function changesHtml() {
  const c = S.sess.changes;
  if (!c.length) return `<p class="muted">${t('editor.no_changes')}</p>`;
  return `<ol class="changes">${c.map(x => `<li>${x.summary ? t('msg.' + x.summary.code, shapeParams(x.summary.p)) : esc(x.action)}</li>`).join('')}</ol>`;
}

/* cambiar de partida / volver al inicio, con lista de cambios pendientes */
$('#slot-switch').onchange = e => {
  const target = e.target.value;
  e.target.value = S.sess.imported ? 'imp' : String(S.sess.slot);
  switchTo(target);
};
$('#btn-home').onclick = () => switchTo('home');
function switchTo(target) {
  const cur = S.sess.imported ? 'imp' : S.sess.slot;
  if (target === String(cur)) return;
  const go = async () => {
    if (target === 'home') { await api('/api/session/close', {}); S.sess = null; return showStart(); }
    if (target[0] === 'x') return openXbox(S.sess.imported.xbox.root, +target.slice(1));
    return openEditor(+target);
  };
  if (!S.sess.dirty) return go();
  const dest = target === 'home' ? t('editor.home') : target[0] === 'x' ? `Xbox · ${t('common.slot')} ${target.slice(1)}` : `${t('common.slot')} ${target}`;
  showModal(t('editor.unsaved_title'), `<p>${t('editor.unsaved_switch', { dest: esc(dest) })}</p>${changesHtml()}`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('editor.discard_go'), danger: true, onClick: async () => { await api('/api/session/discard', {}); closeModal(); go(); } },
    { label: t('editor.save_go'), primary: true, onClick: () => doSave(go) }]);
}

async function doSave(after) {
  let plan;
  try { plan = await api('/api/session/save_plan', {}); } catch (e) { return toast(errText(e), true); }
  showModal(t('editor.save_title'), `${changesHtml()}${messagesHtml(plan.messages)}
    ${plan.blocked ? `<p class="msg block"><span>${t('preview.blocked')}</span></p>` : ''}`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('editor.save_now'), primary: true, disabled: plan.blocked, onClick: async () => {
      lockModal();
      try {
        const rep = await api('/api/apply', { id: plan.id });
        S.sess = await api('/api/session'); S.order = null;
        S.slots = (await api('/api/slots')).slots;
        showModal(t('result.title'), resultHtml(rep), [{ label: t('common.close'), primary: true,
          onClick: () => { closeModal(); after ? after() : renderEditor(); } }]);
      } catch (e) { closeModal(); toast(errText(e), true); }
    } }]);
}
$('#btn-save').onclick = () => doSave();
async function stepChange(which) {
  try { await api('/api/session/' + which, {}); await reloadSession(); toast(t(which === 'undo' ? 'editor.undone' : 'editor.redone')); }
  catch (e) { toast(errText(e), true); }
}
$('#btn-undo').onclick = () => stepChange('undo');
$('#btn-redo').onclick = () => stepChange('redo');
document.addEventListener('keydown', e => {
  if (!(e.ctrlKey || e.metaKey) || !S.sess || /^(INPUT|TEXTAREA|SELECT)$/.test((e.target.tagName || ''))) return;
  const k = e.key.toLowerCase();
  if (k === 'z' && !e.shiftKey && S.sess.can_undo) { e.preventDefault(); stepChange('undo'); }
  else if ((k === 'y' || (k === 'z' && e.shiftKey)) && S.sess.can_redo) { e.preventDefault(); stepChange('redo'); }
});
$('#btn-discard').onclick = () => showModal(t('editor.discard'), `<p>${t('editor.discard_q')}</p>${changesHtml()}`, [
  { label: t('common.cancel'), onClick: closeModal },
  { label: t('editor.discard'), danger: true, onClick: async () => { await api('/api/session/discard', {}); closeModal(); await reloadSession(); toast(t('editor.discarded')); } }]);

/* -- Salir: pregunta si guardar o descartar -- */
function quitApp() {
  S.quitting = true;
  api('/api/bye', {}).catch(() => {});
  window.close();
  setTimeout(() => { document.body.innerHTML = `<div class="bye"><h1>Olympian NMS Save Editor</h1><p>${t('editor.closed')}</p></div>`; }, 400);
}
function exitApp() {
  if (!S.sess?.dirty) return quitApp();
  showModal(t('editor.unsaved_title'), `<p>${t('editor.exit_q')}</p>${changesHtml()}`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('editor.exit_discard'), danger: true, onClick: async () => { await api('/api/session/discard', {}); S.sess.dirty = false; closeModal(); quitApp(); } },
    { label: t('editor.exit_save'), primary: true, onClick: () => doSave(quitApp) }]);
}
$('#btn-exit').onclick = exitApp;
$('#btn-exit2').onclick = exitApp;

function changelogHtml() {
  const log = S.sess.changelog || [];
  if (!log.length) return `<p class="muted small">${t('log.empty')}</p>`;
  return `<p class="muted small">${t('log.help')}</p><ul class="changelog">${log.map(e => `<li>
    <div><span class="muted small">${fmtDate(e.time)}</span><br>${t('msg.' + e.change.code, shapeParams(e.change.p))}
      ${e.session_size > 1 ? `<br><span class="muted small">${t('log.same_session', { n: e.session_size - 1 })}</span>` : ''}</div>
    <button class="btn small" data-revert="${esc(e.point)}">${t('log.revert')}</button></li>`).join('')}</ul>`;
}

/* -- Resumen -- */
function viewSummary() {
  const f = newest(S.sess);
  const row = (img, label, value) => `<div class="ovli"><span class="ovlimg">${img}</span><span class="ovlab">${label}</span><span class="ovval">${value}</span></div>`;
  const emo = e => `<span class="ovemo">${e}</span>`;
  $('#main').innerHTML = `<h1>${t('summary.title')}</h1><p class="help">${t('summary.help')}</p>
    <div class="grid sumgrid">
      <div class="card"><h2 class="ovhead">${esc(slotName(S.sess))}<button class="ibtn pencil" id="b-rename" title="${esc(rawT('slots.rename_tip'))}">✎</button></h2>
        <div class="ovlist" id="ov-list">
          ${row(emo('📍'), t('slots.location'), `${esc(galLabel(f.galaxy))} · ${t('common.system')} ${f.address.system}`)}
          ${row(emo('🧍'), t('slots.state'), esc(t('state.' + f.state)))}
          ${row(emo('🚀'), t('slots.ships'), f.ships.filter(x => x.model).length)}
          ${row(emo('⏱'), t('slots.playtime'), fmtHours(f.playtime))}
          <div id="ov-more"></div>
        </div>
        ${f.name_ok === false ? `<p class="msg warn"><span>${t('slots.name_lost', { name: esc(f.name) })}</span></p>` : ''}
        <div id="ov-fleet"></div></div>
      <div class="card"><div id="ov-journey"></div></div></div>
    <div class="card sumlog"><div><h2>${t('editor.pending')}</h2>${changesHtml()}</div>
      <div><h2>${t('log.title')}</h2>${changelogHtml()}</div></div>
    <div id="ov"></div>
    <div id="bk-usage-sum" style="margin-top:18px"></div>`;
  overviewCards(row);
  backupUsage($('#bk-usage-sum'));
  document.querySelectorAll('[data-revert]').forEach(b => b.onclick = () => previewAndApply('revert', { point: b.dataset.revert }, reloadSession));
  $('#b-rename').onclick = () => showModal(t('slots.rename'), `<label>${t('common.name')}<input id="f-name" maxlength="60" value="${esc(f.name || '')}"></label>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('common.preview'), primary: true, onClick: () => previewAndApply('rename', { name: $('#f-name').value }, reloadSession) }]);
}

/* -- Viaje -- */
/* medallas e hitos como en la página del viaje del juego: ícono del juego dentro de un anillo de 10 estrellas
   (5 arriba, 5 abajo; doradas las alcanzadas), nombre del nivel en dorado, total y meta del siguiente nivel */
function medalStars(level, max) {
  const n = Math.min(10, Math.max(1, max)), pos = [];
  for (let i = 0; i < n; i++) {
    const top = i < Math.ceil(n / 2), k = top ? i : i - Math.ceil(n / 2), cnt = top ? Math.ceil(n / 2) : Math.floor(n / 2);
    const ang = (top ? 200 : 20) + (cnt > 1 ? k * 140 / (cnt - 1) : 70);   // grados: arco superior e inferior
    const rad = ang * Math.PI / 180, x = 50 + 46 * Math.cos(rad), y = 50 + 46 * Math.sin(rad);
    pos.push(`<span class="mstar ${i < level ? 'on' : ''}" style="left:${x.toFixed(1)}%;top:${y.toFixed(1)}%">★</span>`);
  }
  return pos.join('');
}
function medalHtml(m, ui) {
  const amt = x => fmtN(m.float ? Math.round(x * 10) / 10 : x);
  const done = m.level >= m.max;
  const prog = done ? esc(ui.UI_MAX_RANK || rawT('jr.max'))
    : esc((ui.UI_JOURNEY_NEXT_RANK_ALT || '%CURRENT%/%TOTAL% %ITEMS%').replace('%CURRENT%', amt(m.value)).replace('%TOTAL%', amt(m.next)).replace('%ITEMS%', m.items || ''));
  return `<div class="medal${done ? ' done' : ''}" title="${esc(m.guide || m.title)}">
    <div class="mring">${medalStars(m.level, m.max)}<img class="mico" src="/rankicon/${esc(m.icon)}" alt="" draggable="false" onerror="this.style.visibility='hidden'"></div>
    <div class="mtx"><b class="mtitle">${esc(m.title)}</b><span class="mtotal">${esc((ui.UI_TOTAL_COUNTER || 'Total: %AMOUNT%').replace('%AMOUNT%', amt(m.value)))}</span>
      <span class="mlevel">${esc(m.level_name)}</span><span class="mprog">${prog}</span></div></div>`;
}
function journeyHtml(j, ui = {}) {
  if (!j || !j.length) return '';
  const cats = j.map(c => {
    const top = c.medals.reduce((a, m) => (m.level / Math.max(1, m.max) > a.level / Math.max(1, a.max) ? m : a), c.medals[0]);
    return `<div class="jcat"><div class="jhead"><img class="jico" src="/rankicon/${esc(c.icon)}" alt="" draggable="false" onerror="this.remove()">
      <h3>${esc(c.name)} <span class="mlevel">(${esc(top.level_name)})</span></h3></div><div class="medals">${c.medals.map(m => medalHtml(m, ui)).join('')}</div></div>`;
  }).join('');
  return `<h2>${t('jr.title')}</h2><p class="muted small">${t('jr.note')}</p>${cats}`;
}

/* reputación: emblema del juego, nombre, título (a la vista) y el valor; el tooltip lleva las medallas de esa facción */
function repBanner(r, icon) {
  const m = r.medals || [], st = m[0], rest = m.slice(r.standing ? 1 : 0, 4);
  const val = x => fmtN(x.float ? Math.round(x.value) : x.value);
  const short = x => { const v = x.float ? Math.round(x.value) : x.value;   // [..] corto; el tooltip lleva el valor completo
    return Math.abs(v) >= 100000 ? new Intl.NumberFormat(NUM_LOCALE[S.state && S.state.settings.ui_lang] || 'es-ES', { notation: 'compact', maximumFractionDigits: 1 }).format(v) : fmtN(v); };
  const tip = [r.name || rawT('ov.rep.' + r.id), st ? rawT('rep.tip_standing', { v: val(st), lv: st.level, max: st.max, name: st.level_name }) : fmtN(r.value)]
    .concat(m.slice(1).map(x => `${x.title}: ${val(x)} · ${rawT('jr.level', { n: x.level, max: x.max })} · ${x.level_name}`)).join('\n');
  const src = r.icon ? `/rankicon/${esc(r.icon)}` : `/uiicon/${icon}`;
  return `<div class="repban f-${icon || 'x'}" title="${esc(tip)}"><span class="repcorner"><img class="repico" src="${src}" alt="" draggable="false" onerror="this.remove()"></span>
    <img class="repwm" src="${src}" alt="" draggable="false" onerror="this.remove()">
    <span class="repname">${esc(r.name || rawT('ov.rep.' + r.id))}</span>
    <span class="reptitle">${esc(r.title || '')}</span>
    <span class="repval"><b>${fmtN(r.value)}</b>${rest.length ? `<span class="repx">[${rest.map(short).join(', ')}]</span>` : ''}</span></div>`;
}

/* resumen ampliado: economía, reputación, naves y multiherramienta; cada dato abre su ventana si existe */
async function overviewCards(row) {
  const box = $('#ov'); if (!box) return;
  let o; try { o = await api('/api/session/overview', null, { quiet: true }); } catch (e) { box.innerHTML = `<p class="muted small">${t('ov.unavailable')}</p>`; return; }
  if (S.view !== 'summary' || !$('#ov')) return;
  const f = newest(S.sess), num = v => v == null ? '—' : fmtN(v);
  const ui = n => `<img class="ovi" src="/uiicon/${n}" alt="" draggable="false" onerror="this.style.visibility='hidden'">`;
  const tile = (img, label, value, sub, attrs, cls = '') => `<${attrs ? 'a href="#"' : 'div'} class="ovt ${cls} ${attrs ? 'link' : ''}" ${attrs || ''}>
      <div class="ovimg">${img}</div><div class="ovtx"><span class="ovl">${label}</span><b class="ovv">${value}</b>${sub ? `<span class="ovs">${sub}</span>` : ''}</div>${attrs ? '<span class="ovgo">›</span>' : ''}</${attrs ? 'a' : 'div'}>`;
  const cls = c => c ? `<span class="ovclass c${esc(c)}">${esc(c)}</span>` : '';
  const RACEICON = { gek: 'gek', korvax: 'korvax', vykeen: 'vykeen', autophage: 'builder' };
  const raceImg = o.race && RACEICON[o.race.id] ? ui(RACEICON[o.race.id]) : '<span class="ovemo">👤</span>';
  const raceName = o.race ? (o.race.id ? t('ov.race.' + o.race.id) : esc(o.race.raw)) : '—';
  const REP = { TRA_STANDING: 'gek', EXP_STANDING: 'korvax', WAR_STANDING: 'vykeen', BUI_STANDING: 'builder',
                TGUILD_STAND: 'tradeguild', EGUILD_STAND: 'explorerguild', WGUILD_STAND: 'warriorguild', PIRATE_STAND: 'pirate', PB_BOSS_WINS: 'petbattler' };
  const more = $('#ov-more');
  if (more) more.innerHTML = row(raceImg, t('ov.race'), raceName)
    + row(ui('units'), t('ov.units'), num(o.units)) + row(ui('nanites'), t('ov.nanites'), num(o.nanites))
    + row(ui('quicksilver'), t('ov.quicksilver'), num(o.quicksilver))
    + `<div class="ovsub">${t('ov.reputation')}</div><div class="repbans">${o.reputation.map(r => repBanner(r, REP[r.id] || '')).join('')}</div>`;
  const shipImg = sh => `<img class="ovi ship" src="/shipicon/${sh.type}" alt="" draggable="false" onerror="this.outerHTML=svgIcon('${sh.type}')">`;
  const shipTile = (label, sh) => tile(shipImg(sh), label, `${esc(sh.name || tt('term.unnamed_ship', { type: tt('term.shiptype.' + sh.type) }))} ${cls(sh.class)}`,
    esc(tt('term.shiptype.' + sh.type)), `data-goship="${sh.index}"`);
  const fleet = $('#ov-fleet') || box;
  fleet.innerHTML = `
    <div class="ovsub">${t('ov.fleet')}</div>
    <div class="ovrow incard">
      ${o.primary_ship ? shipTile(t('ov.primary_ship'), o.primary_ship) : ''}
      ${f.freighter ? tile(ui('freighter'), t('slots.freighter'), esc(f.freighter.name || t('slots.freighter')), '', 'data-goinv="freighter"') : ''}
      ${o.vehicle ? tile(ui('exocraft'), t('ov.vehicle'), esc(o.vehicle.name || o.vehicle.type), o.vehicle.name ? esc(o.vehicle.type) : '', `data-goinv="vehicle${o.vehicle.index}"`) : ''}
      ${o.corvettes.map(c => shipTile(t('ov.corvette'), c)).join('')}
      ${o.multitool ? tile(ui('weapon'), t('ov.weapon'), `${esc(o.multitool.name || t('inv.mt', { n: o.multitool.index + 1 }))} ${cls(o.multitool.class)}`, t('ov.no_view_yet'), null) : ''}
    </div>`;
  const jb = $('#ov-journey'); if (jb) jb.innerHTML = journeyHtml(o.journey, o.ui || {});
  fleet.querySelectorAll('[data-goship]').forEach(a => a.onclick = e => { e.preventDefault(); S.openShip = +a.dataset.goship; S.view = 'ships'; renderEditor(); });
  fleet.querySelectorAll('[data-goinv]').forEach(a => a.onclick = async e => {
    e.preventDefault(); const id = a.dataset.goinv;
    S.invOpen = S.invOpen || new Set(['suit', 'freighter']); S.invOpen.add(id); S.view = 'inventories'; renderTopbar(); await viewInventories();
    const el = document.querySelector(`.invbox[data-inv="${id}"]`); el && el.scrollIntoView({ block: 'start', behavior: 'smooth' });
  });
}
function viewTravel() {
  const T = S.travel, cur = newest(S.sess);
  if (T.galaxy == null) T.galaxy = cur.galaxy;
  const q = T.q.toLowerCase(), visited = new Set(cur.visited_galaxies || []);
  const list = S.galaxies.filter(g => !q || g.name.toLowerCase().includes(q) || String(g.n) === q)
    .map(g => `<div data-ri="${g.ri}" class="${g.ri === T.galaxy ? 'sel' : ''}"><span>${g.n}. ${esc(g.name)}${visited.has(g.ri) ? ` <span class="gvis" title="${esc(rawT('travel.visited'))}">✔</span>` : ''}</span><span class="t-${g.type}">${t('travel.type.' + g.type)}</span></div>`).join('');
  const modes = ['current', 'glyphs', 'galactic', 'manual'].map(m => `<button data-mode="${m}" class="${T.mode === m ? 'on' : ''}">${t('travel.mode_' + m)}</button>`).join('');
  let modeHtml = '';
  if (T.mode === 'glyphs') {
    const gi = c => `<img class="gly" src="/uiicon/glyph${c.toLowerCase()}" alt="${c}" draggable="false" onerror="this.replaceWith('${c}')">`;
    const pad = S.glyphNames.map((n, i) => { const c = i.toString(16).toUpperCase();
      return `<button data-g="${c}" title="${c} · ${esc(n)}">${gi(c)}<small>${c} · ${esc(n)}</small></button>`; }).join('');
    const line = [...T.glyphs.padEnd(12, '·')].map(c => c === '·' ? '<span class="gslot"></span>' : `<span class="gslot on">${gi(c)}</span>`).join('');
    modeHtml = `<div class="glyphline" title="${esc(T.glyphs)}">${line}</div><div class="glyphpad">${pad}</div>
      <div class="row"><button class="btn" id="g-back">${t('travel.glyph_back')}</button><button class="btn" id="g-clear">${t('travel.glyph_clear')}</button></div>`;
  } else if (T.mode === 'galactic') {
    modeHtml = `<label>${t('travel.mode_galactic')}<input id="f-gal" placeholder="${t('travel.galactic_ph')}" value="${esc(T.galactic)}"></label>`;
  } else if (T.mode === 'manual') {
    modeHtml = `<div class="row">${['x', 'y', 'z'].map(a => `<label>Voxel ${a.toUpperCase()}<input type="number" data-ax="${a}" value="${T[a]}" style="width:110px"></label>`).join('')}</div>`;
  } else {
    modeHtml = `<p class="muted">X ${cur.address.x} · Y ${cur.address.y} · Z ${cur.address.z}</p>`;
  }
  const sysHtml = T.mode === 'glyphs' ? '' : `<div class="row"><label>${t('travel.system')}<input type="number" id="f-sys" min="0" max="4095" value="${T.system}" style="width:120px"></label>
      <label>${t('travel.planet')}<input type="number" id="f-planet" min="0" max="15" value="${T.planet}" style="width:90px"></label></div>
      <p class="muted" style="margin:0">${t('travel.system_hint')}</p>`;
  $('#main').innerHTML = `<h1>${t('travel.title')}</h1><p class="help">${t('travel.help')}</p>
    <p class="muted">${t('travel.now')}: <b>${esc(galLabel(cur.galaxy))}</b> · ${t('common.system')} ${cur.address.system}</p>
    <div class="grid" style="grid-template-columns:minmax(300px,1fr) minmax(360px,1.3fr)">
      <div class="card stack">
        <label>${t('travel.galaxy')}<input id="f-q" placeholder="${t('travel.search')}" value="${esc(T.q)}"></label>
        <div class="galaxies" id="gal-list">${list}</div></div>
      <div class="card stack"><div class="seg" id="modes">${modes}</div>${modeHtml}${sysHtml}
        <label>${t('travel.spawn')}</label>
        <label class="radio"><input type="radio" name="spawn" value="ship" ${T.spawn === 'ship' ? 'checked' : ''}>${t('travel.spawn_ship')}</label>
        <label class="radio"><input type="radio" name="spawn" value="keep" ${T.spawn === 'keep' ? 'checked' : ''}>${t('travel.spawn_keep')}</label>
        <p><b>${t('travel.summary')}:</b> ${esc(galLabel(T.galaxy))}</p>
        <div class="row end"><button class="btn primary" id="go">${t('common.preview')}</button></div></div></div>`;
  $('#f-q').oninput = e => { T.q = e.target.value; const pos = e.target.selectionStart; viewTravel(); const i = $('#f-q'); i.focus(); i.setSelectionRange(pos, pos); };
  $('#gal-list').onclick = e => { const d = e.target.closest('[data-ri]'); if (d) { T.galaxy = +d.dataset.ri; viewTravel(); } };
  $('#modes').onclick = e => { const b = e.target.closest('[data-mode]'); if (b) { T.mode = b.dataset.mode;
    if (T.mode === 'manual') Object.assign(T, { x: cur.address.x, y: cur.address.y, z: cur.address.z }); viewTravel(); } };
  document.querySelectorAll('[data-g]').forEach(b => b.onclick = () => { if (T.glyphs.length < 12) { T.glyphs += b.dataset.g; viewTravel(); } });
  $('#g-back') && ($('#g-back').onclick = () => { T.glyphs = T.glyphs.slice(0, -1); viewTravel(); });
  $('#g-clear') && ($('#g-clear').onclick = () => { T.glyphs = ''; viewTravel(); });
  $('#f-gal') && ($('#f-gal').oninput = e => { T.galactic = e.target.value; });
  document.querySelectorAll('[data-ax]').forEach(i => i.oninput = () => { T[i.dataset.ax] = +i.value; });
  $('#f-sys') && ($('#f-sys').oninput = e => { T.system = +e.target.value; });
  $('#f-planet') && ($('#f-planet').oninput = e => { T.planet = +e.target.value; });
  document.querySelectorAll('input[name=spawn]').forEach(r => r.onchange = () => { T.spawn = r.value; });
  $('#go').onclick = goTravel;
}
async function goTravel() {
  const T = S.travel, cur = newest(S.sess);
  let a;
  try {
    if (T.mode === 'glyphs') a = (await api('/api/convert', { glyphs: T.glyphs, galaxy: T.galaxy })).address;
    else if (T.mode === 'galactic') a = (await api('/api/convert', { galactic: T.galactic, galaxy: T.galaxy, planet: T.planet })).address;
    else if (T.mode === 'manual') a = { galaxy: T.galaxy, x: T.x, y: T.y, z: T.z, system: T.system, planet: T.planet };
    else a = { galaxy: T.galaxy, x: cur.address.x, y: cur.address.y, z: cur.address.z, system: T.system, planet: T.planet };
  } catch (e) { return toast(errText(e), true); }
  previewAndApply('travel', { ...a, spawn: T.spawn }, reloadSession);
}

/* -- Naves: iconos arrastrables -- */
const ICONS = {
  interceptor: '<path d="M32 4 L40 22 L60 30 L40 32 L36 40 L28 40 L24 32 L4 30 L24 22 Z"/><path d="M32 12 L32 30"/>',
  living: '<path d="M10 22 C14 8 50 8 54 22 C50 34 14 34 10 22 Z"/><path d="M14 28 C8 36 4 36 2 34 M50 28 C56 36 60 36 62 34 M24 31 C22 38 20 40 18 40 M40 31 C42 38 44 40 46 40"/><circle cx="40" cy="20" r="3"/>',
  corvette: '<rect x="8" y="12" width="40" height="18" rx="3"/><path d="M48 14 L60 18 L60 24 L48 28 M14 30 L14 36 M42 30 L42 36 M14 12 L20 6 L36 6 L42 12"/>',
  exotic: '<circle cx="32" cy="16" r="10"/><path d="M24 24 C22 32 18 36 14 38 M29 26 C29 33 27 38 25 40 M35 26 C35 33 37 38 39 40 M40 24 C42 32 46 36 50 38"/>',
  fighter: '<path d="M32 4 L38 20 L60 34 L38 30 L34 40 L30 40 L26 30 L4 34 L26 20 Z"/>',
  hauler: '<path d="M14 10 L50 10 L58 20 L50 32 L14 32 L6 20 Z"/><path d="M20 10 L20 32 M44 10 L44 32"/>',
  explorer: '<path d="M6 22 L40 18 L58 22 L40 26 Z"/><path d="M40 18 L44 6 M40 26 L44 38 M14 21 L10 12 M14 23 L10 32"/>',
  shuttle: '<path d="M12 26 C12 12 52 12 52 26 L46 32 L18 32 Z"/><path d="M24 16 L40 16"/>',
  solar: '<path d="M22 24 L42 24 L46 30 L18 30 Z"/><path d="M32 24 L12 6 M32 24 L22 4 M32 24 L32 2 M32 24 L42 4 M32 24 L52 6"/>',
  ship: '<path d="M32 6 L54 34 L32 28 L10 34 Z"/>',
};
const svgIcon = type => `<svg viewBox="0 0 64 44" class="shipicon" aria-hidden="true">${ICONS[type] || ICONS.ship}</svg>`;
/* emblema oficial del juego para el tipo de nave; si no está, el dibujo genérico */
const icon = type => `<img class="shipemblem" src="/shipicon/${type}" alt="" draggable="false" onerror="this.outerHTML=svgIcon('${type}')">`;
const shipLabel = sh => sh.name || tt('term.unnamed_ship', { type: tt('term.shiptype.' + sh.type) });

/* adjacency frames: technologies with the same BaseStat (it[9]) that touch get a frame, as in the game; each
   BaseStat starts from its own colour (the same in every grid) and moves to the next free one only when another
   family of the grid, or a group touching it (even at a corner), already has it, so two groups never blend */
const ADJ_COLORS = ['#3fd0ff', '#4ee08a', '#e05cff', '#5b8cff', '#ff6fae', '#2fe0c8', '#b8f03a', '#9b7bff', '#ff9f43', '#f5f5f5'];
function adjFrames(items) {
  const fam = {};
  items.forEach(it => { if (it[9]) fam[`${it[0]},${it[1]}`] = it[9]; });
  const comp = {}, comps = [];
  for (const k0 of Object.keys(fam)) {
    if (comp[k0] != null) continue;
    const id = comps.length, cells = [], stack = [k0]; comp[k0] = id;
    while (stack.length) {
      const k = stack.pop(); cells.push(k);
      const [x, y] = k.split(',').map(Number);
      for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const n = `${x + dx},${y + dy}`;
        if (fam[n] === fam[k0] && comp[n] == null) { comp[n] = id; stack.push(n); }
      }
    }
    comps.push(cells);
  }
  const color = {}, famColor = {};
  comps.forEach((cells, id) => {
    if (cells.length < 2) return;
    const near = new Set();
    for (const k of cells) {
      const [x, y] = k.split(',').map(Number);
      for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
        const c = comp[`${x + dx},${y + dy}`];
        if (c != null && c !== id && color[c] != null) near.add(color[c]);
      }
    }
    const f = fam[cells[0]], n = ADJ_COLORS.length;
    if (famColor[f] != null && !near.has(famColor[f])) { color[id] = famColor[f]; return; }
    // other families of this grid keep theirs too, while the palette lasts
    const taken = new Set(Object.entries(famColor).filter(([g]) => g !== f).map(([, c]) => c));
    let i = [...f].reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) >>> 0, 0) % n;
    for (let j = 0; j < n && (near.has(i) || taken.has(i)); j++) i = (i + 1) % n;
    for (let j = 0; j < n && near.has(i); j++) i = (i + 1) % n;
    color[id] = famColor[f] = i;
  });
  const out = {};
  for (const [k, id] of Object.entries(comp)) {
    if (color[id] == null) continue;
    const [x, y] = k.split(',').map(Number), same = (dx, dy) => comp[`${x + dx},${y + dy}`] === id;
    out[k] = { c: ADJ_COLORS[color[id]], n: comps[id].length, e: (same(0, -1) ? '' : 't') + (same(1, 0) ? '' : 'r') + (same(0, 1) ? '' : 'b') + (same(-1, 0) ? '' : 'l') };
  }
  return out;
}
/* tooltip of a technology, from the game's own data: subtitle, class, description and, for upgrades, the
   range of each stat (the exact roll depends on each module and is not stored in the save) */
function fmtRange(stat, a, b) {
  const one = v => (v > 0 ? '+' : '') + (+v.toFixed(2)).toLocaleString();
  let f;
  if (stat === 'Ship_Cargo_Slots' || a > 2 || b > 2) f = v => one(v);
  else if (a >= 0.5) f = v => one((v - 1) * 100) + '%';
  else f = v => one(v * 100) + '%';
  if (a === 1 && b === 1 && stat !== 'Ship_Cargo_Slots') return '';
  return a === b ? f(a) : `${f(a)} … ${f(b)}`;
}
/* one value as the game's tooltip shows it: kind 'pct' (+29 %), 'ly' (250 ly), 'num' or 'on' (Enabled) */
/* the game's own label for a stat; our own text only when the game data has none */
function statName(st) {
  const x = rawT('statx.' + st);                      // own label where the game uses the same one twice
  if (x !== 'statx.' + st) return x;
  const g = S.statNames && S.statNames[st];
  if (g) return g;
  const own = rawT('statn.' + st);
  return own === 'statn.' + st ? st.replace(/_/g, ' ') : own;
}
function fmtVal(kind, txt) {
  if (kind === 'on') return rawT('tip.on');
  if (kind === 'ly') return rawT('tip.ly', { v: txt });
  return kind === 'pct' ? txt + ' %' : txt;
}
function techTip(id, rid, vals) {
  const r = realId(id, rid), tp = r && S.tips && S.tips[r];
  if (!tp) return '';
  let out = '';
  if (tp.s) out += '\n' + tp.s;
  if (tp.c) out += '\n' + rawT('tip.class', { c: tp.c });
  if (tp.d) out += '\n\n' + tp.d;
  if (vals && vals.length) out += '\n\n' + rawT('tip.values') + vals.map(([st, k, v]) => `\n• ${statName(st)}: ${fmtVal(k, v)}`).join('');
  else if (tp.r && tp.r.length) out += '\n\n' + rawT('tip.ranges') + tp.r.map(([st, a, b]) => {
    const v = fmtRange(st, a, b); return `\n• ${statName(st)}${v ? ': ' + v : ''}`; }).join('');
  return out;
}
/* class of an upgrade module (C/B/A/S/X... as the game data gives it) and its badge in the cell's corner */
const techCls = (id, rid) => ((S.tips && S.tips[realId(id, rid)]) || {}).c || '';
const clsBadge = (id, rid) => { const c = techCls(id, rid); return c ? `<b class="tcls cls${esc(c)}" aria-hidden="true">${esc(c)}</b>` : ''; };
function invGrid(ship, grid, inv, items, withSc, vals) {
  const adj = grid === 'tech' ? adjFrames(items) : {};
  const sc = new Set((withSc ? inv.sc : []).map(c => c.join(','))), valid = new Set(inv.valid_cells.map(c => c.join(',')));
  const at = Object.fromEntries(items.map(it => [`${it[0]},${it[1]}`, it]));
  let h = `<div class="igrid fluid" data-ship="${ship}" data-grid="${grid}" style="grid-template-columns:repeat(${inv.w},minmax(0,1fr))">`;
  for (let y = 0; y < inv.h; y++) for (let x = 0; x < inv.w; x++) {
    const k = `${x},${y}`, it = at[k];
    const grp = it && grid === 'cargo' ? it[7] : undefined, dmg = !!(it && (grid === 'tech' ? it[7] : it[8]));
    const low = !!(it && grid === 'tech' && it[8]);
    const a = adj[k];
    const cls = `c ${sc.has(k) ? 'sc' : ''} ${valid.has(k) ? '' : 'locked'} ${it ? 'has' : ''} ${dmg ? 'dmg' : ''} ${low ? 'low' : ''} ${a ? 'adj ' + [...a.e].map(e => 'a' + e).join(' ') : ''}`;
    let inner = '', chg = '';
    if (it) {
      const [, , id, am, m, kind, rid] = it;
      const qty = grid === 'cargo' && kind !== 'Technology' && am > 1 ? `<b class="qty">${am}</b>` : '';
      const pct = grid === 'tech' && kind === true && m > 0 ? Math.max(0, Math.min(100, Math.round(am / m * 100))) : null;
      const bar = pct != null ? `<i class="chg" style="width:${pct}%"></i>${pct < 100 ? `<b class="pct">${pct}%</b>` : ''}` : '';
      if (pct != null) chg = '\n' + rawT('grid.charge', { a: Math.max(0, am), m, p: pct });
      inner = itemIcon(id, rid, qty + bar + (dmg ? '<b class="dmgi">!</b>' : '') + (grid === 'tech' ? clsBadge(id, rid) : ''));
      if (a) chg += '\n' + rawT('grid.adj', { n: a.n });
    }
    const cat = it ? catText(grp, grid === 'tech' ? 'Technology' : it[5]) : '';
    const tcls = it && grid === 'tech' ? techCls(it[2], it[6]) : '';
    h += `<span class="${cls}" data-cell="${k}" ${tcls ? `data-tipcls="${esc(tcls)}"` : ''} ${a ? `style="--adj:${a.c}"` : ''} ${it ? 'draggable="true"' : ''} title="${x + 1}·${y + 1}${it ? ' — ' + esc(itemName(it[2], it[6])) + (grid === 'cargo' && it[3] > 1 ? ' ×' + it[3] : '') + (sc.has(k) ? ' ★' : '') + (dmg ? '\n' + esc(rawT('grid.damaged')) : '') + esc(chg) + (low ? '\n' + esc(rawT('grid.low')) : '') + (cat ? '\n' + esc(cat) : '') + (grid === 'tech' ? esc(techTip(it[2], it[6], vals && vals[k])) : '') : (sc.has(k) ? ' ★' : '')}">${inner}</span>`;
  }
  return h + '</div>';
}
function scGrid(inv, editable, techItems) {
  const names = Object.fromEntries((techItems || []).map(([x, y, id, , , , rid]) => [`${x},${y}`, itemName(id, rid)]));
  const sc = new Set(inv.sc.map(c => c.join(','))), used = new Set(inv.cells.map(c => c.join(','))),
    valid = new Set(inv.valid_cells.map(c => c.join(',')));
  let h = `<div class="scgrid ${editable ? 'edit' : ''}" style="grid-template-columns:repeat(${inv.w},1fr)">`;
  for (let y = 0; y < inv.h; y++) for (let x = 0; x < inv.w; x++) {
    const k = `${x},${y}`;
    h += `<span class="c ${sc.has(k) ? 'sc' : ''} ${used.has(k) ? 'used' : ''} ${valid.has(k) ? '' : 'locked'}" data-cell="${k}" title="${x + 1}·${y + 1}${names[k] ? ' — ' + esc(names[k]) : ''}"></span>`;
  }
  return h + '</div>';
}
function gameDataHtml() {
  const g = S.gd;
  if (!g || !g.available) return `<p class="msg warn"><span>${t('gd.none')}</span></p>`;
  const state = g.up_to_date === true ? `<span class="pill ok">${t('gd.ok')}</span>` : g.up_to_date === false
    ? `<span class="pill bad">${t('gd.old')}</span>` : `<span class="pill warn">${t('gd.unknown')}</span>`;
  return `<div class="kv small"><span>${t('gd.title')}</span><span>${state}<br>${t('gd.detail', { n: g.items, date: fmtDate(g.built), compiler: esc(g.compiler || '') })}</span></div>
    ${g.up_to_date === false ? `<p class="msg warn"><span>${t('gd.old_help')}</span></p>` : ''}
    <p class="muted small">${esc(g.source || '')}</p>`;
}
function modulesHtml(I) {
  const items = [...I.tech_items].sort((a, b) => a[1] - b[1] || a[0] - b[0]);
  return `<details class="mods"><summary>${t('ship.modules', { n: items.length })}</summary><ul>${items.map(([x, y, id, a, m, ch, rid]) =>
    `<li><span>${esc(itemName(id, rid))}</span>${ch ? `<span class="muted small">${a < 0 ? 0 : a}/${m}</span>` : ''}</li>`).join('')}</ul></details>`;
}
/* ⚠ junto a ⇅: la nave tiene tecnología que su tipo no admite; el tooltip dice qué pasará con cada una */
function badTechBtn(I, can) {
  const bad = I.bad_tech || [];
  if (!bad.length || !can('fix_tech')) return '';
  const tip = [rawT('ship.bad_tech_tip', { n: bad.length })].concat(bad.map(([a, b]) => b
    ? rawT('ship.bad_tech_swap', { a: itemName(a), b: itemName(b) }) : rawT('ship.bad_tech_drop', { a: itemName(a) }))).concat([rawT('ship.bad_tech_click')]).join('\n');
  return `<button class="ibtn warnbtn" data-op="fix_tech" title="${esc(tip)}" aria-label="${esc(rawT('ship.fix_tech'))}">⚠</button>`;
}
function shipPanel(sh, f) {
  const I = sh.info, can = op => I && I.allowed.includes(op);
  const lowNames = x => x === I.Inventory_TechOnly ? I.tech_items.filter(it => it[8]).map(it => itemName(it[2], it[6])).join(', ') : '';
  const cellsInfo = x => `<span>${t('ship.cells', { used: x.used, valid: x.valid, total: x.w * x.h })}</span>${x.damaged ? `<span class="bad">${t('ship.damaged', { n: x.damaged })}</span>` : ''}${x.low ? `<span class="warnc">${t('ship.low', { n: x.low })}</span>` : ''}`;
  const g = (x, lbl, note = '') => `<div class="gridstat"><b>${lbl}</b><span>${t('ship.cells', { used: x.used, valid: x.valid, total: x.w * x.h })}</span>${note}
    ${x.damaged ? `<span class="bad">${t('ship.damaged', { n: x.damaged })}</span>` : ''}${x.low ? `<span class="warnc" title="${esc(lowNames(x))}">${t('ship.low', { n: x.low })}: ${esc(lowNames(x))}</span>` : ''}
    </div>`;
  const others = f.ships.filter(o => o.model && o.index !== sh.index && o.info && o.info.kind === 'regular')
    .map(o => `<option value="${o.index}">${o.index + 1}. ${esc(shipLabel(o))} (${o.info.modules.length})</option>`).join('');
  const act = (op, label, extra = '', cls = '', off = false) => can(op)
    ? `<div class="act ${cls} ${op === 'expand' ? 'below' : ''}"><button class="btn small ${cls === 'danger' ? 'danger' : ''}" data-op="${op}" ${off ? 'disabled' : ''}>${label}</button>${extra}</div>` : '';
  const prim = sh.index === f.primary_ship;
  const sameModel = f.ships.filter(o => o.model && o.model === sh.model && o.index !== sh.index && o.seed && o.seed !== I.seed)
    .map(o => `<option value="${esc(o.seed)}">${o.index + 1}. ${esc(shipLabel(o))} · ${esc(o.seed)}</option>`).join('');
  const nDmg = (I.Inventory.damaged || 0) + (I.Inventory_TechOnly.damaged || 0);
  const nClosed = [I.Inventory, I.Inventory_TechOnly].reduce((n, x) => n + Math.max(0, x.w * x.h - x.valid), 0);
  const why = I.kind === 'corvette' ? t('ship.protect_corvette') : I.kind === 'living' ? t('ship.protect_living') : '';
  const full = I.Inventory.valid >= 120 && I.Inventory.w * I.Inventory.h >= 120 && (!I.sc_fixed || (I.Inventory_TechOnly.valid >= 60 && I.Inventory_TechOnly.w * I.Inventory_TechOnly.h >= 60));
  const ib = (op, icon, tip, off = false) => can(op)
    ? `<button class="ibtn" data-op="${op}" title="${esc(tip)}" aria-label="${esc(tip)}" ${off ? 'disabled' : ''}>${icon}</button>` : '';
  const head = `<div class="shiphead">${icon(sh.type)}<div class="shipttl"><span class="shipline"><b class="shipname ${sh.name ? '' : 'muted'}">${esc(shipLabel(sh))}</b>
      ${can('rename') ? `<button class="pencil" data-renameship title="${esc(rawT('ship.rename'))}" aria-label="${esc(rawT('ship.rename'))}">✎</button>` : ''}
      ${ib('repair', '🔧', rawT('ship.repair', { n: nDmg }), !nDmg)}
      ${ib('unlock', '🔓', rawT('ship.unlock', { n: nClosed }), !nClosed)}
      ${ib('recharge', '⚡', rawT('ship.recharge') + (I.Inventory_TechOnly.low ? ` (${I.Inventory_TechOnly.low})` : ''), !(I.Inventory.low || I.Inventory_TechOnly.low))}
      ${ib('expand', '⤢', rawT('ship.expand') + ' — ' + (full ? rawT('ship.expand_max') : I.class === 'S' ? rawT(I.sc_fixed ? 'ship.expand_note_both' : 'ship.expand_note') : rawT('ship.expand_needs_s')), full)}</span>
      <span class="muted small">${esc(tt('term.shiptype.' + sh.type))} · ${t('ship.class')} ${esc(I.class)}${nDmg ? ` · <span class="bad">⚠ ${nDmg}</span>` : ''}</span></div>
    </div>
    <div class="renamebar" data-shiprenamebar hidden><input data-in="name" maxlength="60" value="${esc(sh.name)}" placeholder="${esc(shipLabel(sh))}">
      <button class="btn small primary" data-op="rename">${t('inv.rename_ok')}</button><button class="btn small" data-renamecancel>${t('common.cancel')}</button></div>`;
  return `<div class="panel" data-panel="${sh.index}" data-scmax="${I.sc_max}">
    ${head}
    <div class="kv small">
      <span>${t('ship.type')}</span><span>${esc(tt('term.shiptype.' + sh.type))}</span>
      <span>${t('ship.class')}</span><span>${esc(I.class)}</span>
      <span>Seed</span><span><code>${esc(I.seed || '—')}</code></span>
      <span>${t('ship.model')}</span><span><code>${esc(sh.model)}</code></span></div>
    ${realHtml(I.real)}
    <div class="grids" style="--tw:${I.Inventory_TechOnly.w}fr;--cw:${I.Inventory.w}fr"><div class="scbox"><div class="schead"><b>${t('ship.sc_title')}</b>${I.Inventory_TechOnly.used > 1 ? `<button class="ibtn" data-autosort title="${esc(rawT('autosort.btn'))}" aria-label="${esc(rawT('autosort.btn'))}">⇅</button>` : ''}${badTechBtn(I, can)}</div>
      <span>${t('ship.sc_desc', { n: I.Inventory_TechOnly.super, max: I.sc_max, cls: esc(I.Inventory_TechOnly.cls), shape: scName(I.sc_shape) })}</span>
      ${invGrid(sh.index, 'tech', I.Inventory_TechOnly, I.tech_items, true, I.tech_vals)}
      ${g(I.Inventory_TechOnly, t('ship.tech'), `<span class="muted small">${t('ship.class_note')}</span>${modulesHtml(I)}`)}</div>
    <div class="scbox"><div class="schead"><b>${t('grid.cargo_title')}</b><button class="ibtn" data-cargosort title="${esc(rawT('inv.sort'))}" aria-label="${esc(rawT('inv.sort'))}" ${I.cargo_items.length ? '' : 'disabled'}>⇅</button></div>${cellsInfo(I.Inventory)}<span class="muted small">${t('grid.drag_hint')}</span>
      ${invGrid(sh.index, 'cargo', I.Inventory, I.cargo_items, false)}</div></div>
    ${why ? `<p class="muted small">🛡 ${why}</p>` : ''}
    <div class="acts">
      ${prim ? '' : `<div class="act"><button class="btn small" data-op="primary">★ ${t('ships.set_primary')}</button></div>`}
      ${act('seed', t('ship.seed'), `<div class="seedbox"><input data-in="seed" value="${esc(I.seed || '')}" placeholder="0x…" spellcheck="false">${sameModel ? `<select data-seedfrom title="${esc(rawT('ship.seed_from_tip'))}"><option value="">${t('ship.seed_from')}</option>${sameModel}</select>` : ''}<div class="seedhist" data-sh="${sh.index}"></div><span class="muted small">${t('ship.seed_note')}</span></div>`, 'wide')}
      ${act('copy_tech', t('ship.copy_tech'), others ? `<select data-in="from">${others}</select>` : `<span class="muted small">${t('ship.copy_none')}</span>`)}
      ${act('duplicate', t('ship.duplicate'))}
      ${I.kind !== 'corvette' ? `<div class="act wide xfer" data-xfer><span class="xlabel">📦 ${t('ship.transfer')}</span>
        <select data-xferdest><option value="">${t('common.loading')}</option></select>
        <span class="xmode"><label class="chk"><input type="radio" name="xm${sh.index}" value="copy" checked> ${t('ship.transfer_copy_short')}</label>
        <label class="chk"><input type="radio" name="xm${sh.index}" value="move"> ${t('ship.transfer_move_short')}</label></span>
        <button class="btn small" data-xfergo disabled>${t('common.preview')}</button>
        <span class="muted small">${t('ship.transfer_note')}</span></div>` : ''}
      ${act('delete', t('ship.delete'), '', 'danger')}
    </div></div>`;
}

/* auto-ordenar la tecnología: 1 o 2 estadísticas. Con dos y 3 o más supercargadas, el usuario reparte esas
   celdas (25–75 %); después las dos elegidas tienen preferencia en la adyacencia y al final se acomoda el resto */
const AUTOSORT_KEYS = ['damage', 'hyperdrive', 'shield', 'pulse'];
const AS = { sel: [], info: null, idx: -1, label: k => k };
async function openAutosort(ship) {
  let info = null;
  try { info = await api('/api/session/autosort', { ship, families: true }, { quiet: true }); } catch (_) { info = null; }
  asOpen(info, AUTOSORT_KEYS, k => t('autosort.p.' + k), t('autosort.ask'), t('autosort.note'), () => runAutosort(ship));
}
/* ventana común del auto-ordenar (naves y demás cuadrículas): recuadros con ✔, hasta dos; con dos, un clic en otro
   cambia la última elegida y, con 3 o más supercargadas, una barra reparte esas celdas entre las dos */
function asOpen(info, keys, label, ask, note, onCalc) {
  Object.assign(AS, { sel: [], idx: -1, info, label });
  const tiles = keys.map(k => `<button type="button" class="ptile" data-ptile="${esc(k)}"><span>${label(k)}</span><span class="pok">✔</span></button>`).join('');
  showModal(t('autosort.title'), `<p>${ask}</p><div class="ptiles">${tiles}</div><div id="as-split"></div>
    <p class="muted small">${note}</p>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('autosort.calc'), primary: true, onClick: onCalc }]);
  document.querySelectorAll('[data-ptile]').forEach(b => b.onclick = () => {
    const k = b.dataset.ptile, i = AS.sel.indexOf(k);
    if (i >= 0) AS.sel.splice(i, 1);
    else if (AS.sel.length < 2) AS.sel.push(k);
    else AS.sel[1] = k;                         // ya hay dos: cambia la última elegida
    autosortSync();
  });
  autosortSync();
}
function autosortSplit() {
  const ch = AS.info?.choices || [];
  return AS.sel.length === 2 && ch.length && AS.idx >= 0 ? ch[Math.min(AS.idx, ch.length - 1)] : null;
}
function autosortSync() {
  const full = AS.sel.length >= 2;
  document.querySelectorAll('[data-ptile]').forEach(b => {
    const on = AS.sel.includes(b.dataset.ptile);
    b.classList.toggle('on', on); b.classList.toggle('off', full && !on);
    b.title = full && !on ? rawT('autosort.swap_hint') : '';
  });
  const btn = document.querySelector('#modal-actions .primary'); if (btn) btn.disabled = !AS.sel.length;
  const box = document.getElementById('as-split'); if (!box) return;
  const n = AS.info?.supercharged ?? 0, ch = AS.info?.choices || [];
  if (AS.sel.length < 2) { box.innerHTML = ''; return; }
  const [a, b] = AS.sel.map(k => AS.label(k));
  if (!ch.length) { box.innerHTML = `<p class="msg info"><span>${t('autosort.split_auto', { n })}</span></p>`; return; }
  if (AS.idx < 0 || AS.idx >= ch.length) AS.idx = ch.reduce((bi, v, i) => Math.abs(v / n - .5) < Math.abs(ch[bi] / n - .5) ? i : bi, 0);
  const cells = x => x === 1 ? t('autosort.cell1') : t('autosort.cells', { n: x });
  const draw = () => {
    const x = autosortSplit(), pa = Math.round(x / n * 100);
    box.querySelector('.splitv').innerHTML = `<span><b>${a}</b> ${pa} % · ${cells(x)}</span><span>${cells(n - x)} · ${100 - pa} % <b>${b}</b></span>`;
  };
  box.innerHTML = `<div class="splitbox"><div class="muted small">${t('autosort.split', { n })}</div>
    <input type="range" min="0" max="${ch.length - 1}" step="1" value="${AS.idx}" data-split>
    <div class="splitv"></div><p class="muted small">${t('autosort.split_note')}</p></div>`;
  box.querySelector('[data-split]').oninput = e => { AS.idx = +e.target.value; draw(); };
  draw();
}
async function runAutosort(ship) {
  const prios = [...AS.sel], split = autosortSplit();
  lockModal();
  let r; try { r = await api('/api/session/autosort', { ship, priorities: prios, ...(split != null ? { split } : {}) }); } catch (e) { closeModal(); return toast(errText(e), true); }
  const nm = b => esc(r.names[b] ? itemName(r.names[b]) : b);
  const fmt = v => (Math.round(v * 10) / 10).toLocaleString(S.state?.settings?.ui_lang || 'es');
  const row = (label, a, b) => { const d = b - a, cls = Math.abs(d) < 0.05 ? '' : d > 0 ? 'good' : 'bad';
    return `<tr><td>${label}</td><td>${fmt(a)}</td><td>→</td><td class="${cls}">${fmt(b)}</td></tr>`; };
  const rows = [];
  if (r.before.hyperdrive != null) rows.push(row(t('autosort.v.hyperdrive'), r.before.hyperdrive, r.after.hyperdrive));
  if (r.before.shield != null) rows.push(row(t('autosort.v.shield'), r.before.shield, r.after.shield));
  // weapons: only the ones that change, plus the recommended one
  Object.keys(r.before).filter(k => k.startsWith('dps:') && (Math.abs(r.after[k] - r.before[k]) >= 0.05 || k.slice(4) === r.recommend))
    .forEach(k => rows.push(row(t('autosort.v.dps', { w: nm(k.slice(4)) }), r.before[k], r.after[k])));
  const rec = (r.recommend ? `<p class="msg info"><span>${t('autosort.recommend', { w: nm(r.recommend) })}</span></p>` : '')
    + (r.split ? `<p class="muted small">${t('autosort.split_done', { a: t('autosort.p.' + r.priorities[0]), x: r.split[0], b: t('autosort.p.' + r.priorities[1]), y: r.split[1] })}${
      split != null && r.split[0] !== split ? ' ' + t('autosort.split_capped') : ''}</p>` : '');
  const body = r.moves.length
    ? `${rec}<table class="astable">${rows.join('')}</table><p class="muted small">${t('autosort.moves', { n: r.moves.length })}</p><p class="muted small">${t('autosort.how')}</p>`
    : `${rec}<p>${t('autosort.already')}</p>`;
  showModal(t('autosort.title'), body, [
    { label: t('common.cancel'), onClick: closeModal },
    ...(r.moves.length ? [{ label: t('common.preview'), primary: true, onClick: () => { closeModal(); previewAndApply('inv', { op: 'arrange', inv: r.inv, moves: r.moves }, reloadSession); } }] : [])]);
}

/* historial de seeds aplicados a cada nave: volver al original o rotar con un clic */
async function fillSeedHistory() {
  const boxes = document.querySelectorAll('.seedhist[data-sh]'); if (!boxes.length) return;
  let h; try { h = (await api('/api/session/seeds', null, { quiet: true })).history; } catch (_) { return; }
  const f = newest(S.sess);
  boxes.forEach(box => {
    const idx = +box.dataset.sh, list = h[idx], sh = f.ships.find(x => x.index === idx);
    if (!list || !sh || !sh.info) { box.innerHTML = ''; return; }
    const cur = sh.info.seed, pos = list.findIndex(x => x.seed === cur);
    const go = d => list[((pos < 0 ? 0 : pos) + d + list.length) % list.length].seed;
    box.innerHTML = `<div class="sh-head"><b>${t('ship.seed_hist')}</b>
        <button class="btn small" data-seedgo="${esc(go(-1))}" title="${esc(rawT('ship.seed_prev'))}">◀</button>
        <button class="btn small" data-seedgo="${esc(go(1))}" title="${esc(rawT('ship.seed_next'))}">▶</button></div>
      <div class="sh-list">${list.map(x => `<button class="sh-chip ${x.seed === cur ? 'cur' : ''}" data-seedgo="${esc(x.seed)}" ${x.seed === cur ? 'disabled' : ''}>
        ${x.original ? `<span class="sh-orig">${t('ship.seed_original')}</span>` : ''}<code>${esc(x.seed)}</code></button>`).join('')}</div>`;
    box.querySelectorAll('[data-seedgo]').forEach(b => b.onclick = async () => {
      if (b.dataset.seedgo === cur) return;
      await quickStage('ship', { ship: idx, op: 'seed', seed: b.dataset.seedgo });
    });
  });
}
/* copiar o mover una nave, con todo lo que lleva, a otras partidas */
async function transferBox(box, ship) {
  const sel = box.querySelector('[data-xferdest]'), go = box.querySelector('[data-xfergo]');
  const imp = S.sess.imported, nat = imp && imp.native;
  let dest;
  try {
    if (nat) {                      // an own Xbox save: the other slots of the same Xbox account
      const acc = ((await api('/api/xbox', null, { quiet: true })).accounts || []).find(a => a.root === (imp.xbox || {}).root);
      dest = ((acc && acc.slots) || []).filter(d => d.slot !== imp.slot).map(d => ({ slot: d.slot, label: `Xbox · Slot ${d.slot} · ${(newest(d) || {}).name || ''}` }));
    } else {
      dest = (await api('/api/slots', null, { quiet: true })).slots.filter(s => s.files && s.slot !== S.sess.slot)
        .map(s => ({ slot: s.slot, label: `Slot ${s.slot} · ${slotName(s)}` }));
    }
  } catch (e) { sel.innerHTML = `<option value="">${esc(errText(e))}</option>`; return; }
  if (!dest.length) { sel.innerHTML = `<option value="">${t('ship.transfer_none')}</option>`; sel.disabled = true; return; }
  sel.innerHTML = `<option value="">${t('ship.transfer_pick_dest')}</option>`
    + dest.map(s => `<option value="${s.slot}">${esc(s.label)}</option>`).join('')
    + (dest.length > 1 ? `<option value="${dest.map(s => s.slot).join(',')}">${t('ship.transfer_all')}</option>` : '');
  sel.onchange = () => { go.disabled = !sel.value; };
  go.onclick = () => {
    if (!sel.value) return;
    const move = box.querySelector('input[type=radio]:checked').value === 'move';
    previewAndApply('ship_transfer', { ship, dest_slots: sel.value.split(',').map(Number), move }, reloadSession);
  };
}
function viewShips() {
  const f = newest(S.sess);
  const filled = f.ships.filter(x => x.model);
  if (!S.order) S.order = filled.map(x => x.index);
  const byIndex = Object.fromEntries(f.ships.map(x => [x.index, x]));
  const moved = S.order.join() !== filled.map(x => x.index).join();
  const tiles = S.order.map((idx, pos) => {
    const sh = byIndex[idx], prim = idx === f.primary_ship, open = S.openShip === idx && sh.info;
    const I = sh.info, alert = I && (I.Inventory.damaged + I.Inventory_TechOnly.damaged);
    return `<div class="tile ${prim ? 'primary' : ''} ${open ? 'open' : ''}" draggable="${open ? 'false' : 'true'}" data-idx="${idx}">
      <span class="pos">${pos + 1}</span>${prim ? `<span class="tag new star">★ ${t('ships.primary')}</span>` : ''}
      ${open ? '' : `<div class="tilehead">${icon(sh.type)}<div>
        <b class="${sh.name ? '' : 'muted'}">${esc(shipLabel(sh))}</b>
        <span class="muted small">${esc(tt('term.shiptype.' + sh.type))}${I ? ` · ${t('ship.class')} ${esc(I.class)}` : ''}${alert ? ` · <span class="bad">⚠ ${alert}</span>` : ''}</span>
        ${I ? statsHtml(I.stats) : ''}</div></div>`}
      ${I ? `<button class="btn small" data-toggle="${idx}">${open ? t('ship.close') : t('ship.options')}</button>` : ''}
      ${open ? shipPanel(sh, f) : ''}</div>`;
  }).join('');
  $('#main').innerHTML = `<h1>${t('ships.title')}</h1><p class="help">${t('ships.help')}</p>
    <div class="row end shipsel"><span class="muted small">${t('ships.sel_hint')}</span><button class="btn small danger" id="ship-delsel" title="${esc(rawT('inv.delsel_hint'))}"></button></div>
    ${moved ? `<div class="card orderbar row between"><span>${t('ships.order_changed')}</span>
      <span class="row"><button class="btn" id="o-undo">${t('ships.order_undo')}</button><button class="btn primary" id="o-apply">${t('ships.order_apply')}</button></span></div>` : ''}
    <div class="tiles" id="tiles">${tiles}</div>
    <p class="muted">${t('ships.icons_note')}</p>`;
  let dragIdx = null;
  document.querySelectorAll('.tile[draggable=true]').forEach(el => {
    el.addEventListener('dragstart', e => { dragIdx = +el.dataset.idx; el.classList.add('dragging'); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', el.dataset.idx); });
    el.addEventListener('dragend', () => el.classList.remove('dragging'));
  });
  document.querySelectorAll('.tile').forEach(el => {
    el.addEventListener('dragover', e => { e.preventDefault(); el.classList.add('over'); });
    el.addEventListener('dragleave', () => el.classList.remove('over'));
    el.addEventListener('drop', e => {
      e.preventDefault(); el.classList.remove('over');
      const target = +el.dataset.idx; if (dragIdx == null || dragIdx === target) return;
      const o = S.order.filter(x => x !== dragIdx); o.splice(o.indexOf(target) + (S.order.indexOf(dragIdx) < S.order.indexOf(target) ? 1 : 0), 0, dragIdx);
      S.order = o; viewShips();
    });
  });
  let dragFrom = null;
  document.querySelectorAll('.igrid .c[draggable=true]').forEach(c => {
    c.addEventListener('dragstart', e => { e.stopPropagation(); const g = c.closest('.igrid');
      dragFrom = { ship: +g.dataset.ship, grid: g.dataset.grid, cell: c.dataset.cell }; c.classList.add('dragging');
      e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', 'cell'); });
    c.addEventListener('dragend', () => c.classList.remove('dragging'));
  });
  document.querySelectorAll('.igrid .c:not(.locked)').forEach(c => {
    c.addEventListener('dragover', e => { const g = c.closest('.igrid');
      if (dragFrom && dragFrom.grid === g.dataset.grid && dragFrom.ship === +g.dataset.ship) { e.preventDefault(); e.stopPropagation(); c.classList.add('over'); } });
    c.addEventListener('dragleave', () => c.classList.remove('over'));
    c.addEventListener('drop', async e => {
      e.preventDefault(); e.stopPropagation(); c.classList.remove('over');
      const g = c.closest('.igrid'), from = dragFrom; dragFrom = null;
      if (!from || from.cell === c.dataset.cell) return;
      swapCells(g, from.cell, c.dataset.cell);
      await quickStage('ship', { ship: from.ship, op: 'move', grid: from.grid, from: from.cell.split(',').map(Number), to: c.dataset.cell.split(',').map(Number) });
    });
  });
  document.querySelectorAll('.igrid[data-ship] .c.has').forEach(c => c.addEventListener('contextmenu', e => itemMenu(e, c)));
  // clic: seleccionar objetos de la nave abierta para «Borrar seleccionados» (se guarda por inventario: ship3, shiptech3)
  const selKey = `${S.sess.slot}:${S.sess.changes.length}:${S.sess.dirty}`;
  if (S.shipSelKey !== selKey) { S.shipSel = {}; S.shipSelKey = selKey; }     // cells change with every edit
  const shipCid = g => (g.dataset.grid === 'tech' ? 'shiptech' : 'ship') + g.dataset.ship;
  const shipDel = $('#ship-delsel');
  const validShips = new Set(f.ships.filter(x => x.model).map(x => x.index));
  for (const cid of Object.keys(S.shipSel)) if (!validShips.has(+cid.replace(/\D/g, ''))) delete S.shipSel[cid];
  document.querySelectorAll('.igrid[data-ship]').forEach(g => {
    const set = S.shipSel[shipCid(g)];
    if (set) g.querySelectorAll('.c.has').forEach(c => c.classList.toggle('sel', set.has(c.dataset.cell)));
  });
  document.querySelectorAll('.igrid[data-ship] .c.has').forEach(c => c.addEventListener('click', () => {
    const cid = shipCid(c.closest('.igrid')), set = (S.shipSel[cid] = S.shipSel[cid] || new Set());
    if (set.has(c.dataset.cell)) set.delete(c.dataset.cell); else set.add(c.dataset.cell);
    c.classList.toggle('sel', set.has(c.dataset.cell)); delSelButton(shipDel, S.shipSel);
  }));
  delSelButton(shipDel, S.shipSel);
  shipDel.onclick = () => deleteSelected(S.shipSel);
  document.querySelectorAll('[data-toggle]').forEach(b => b.onclick = () => { const i = +b.dataset.toggle; S.openShip = S.openShip === i ? null : i; viewShips(); });
  document.querySelectorAll('[data-panel] [data-seedfrom]').forEach(sel => sel.onchange = () => {
    const inp = sel.closest('.act').querySelector('[data-in="seed"]'); if (sel.value && inp) inp.value = sel.value; });
  document.querySelectorAll('[data-panel] [data-op]').forEach(b => b.onclick = () => {
    const panel = b.closest('[data-panel]'), ship = +panel.dataset.panel, op = b.dataset.op;
    const val = name => { const el = panel.querySelector(`[data-in="${name}"]`); return el ? el.value : undefined; };
    if (op === 'primary') return previewAndApply('set_primary', { ship }, reloadSession);
    previewAndApply('ship', { ship, op, name: val('name'), cls: val('cls'), seed: val('seed'), from: val('from') != null ? +val('from') : undefined }, reloadSession);
  });
  document.querySelectorAll('[data-panel] [data-autosort]').forEach(b => b.onclick = () => openAutosort(+b.closest('[data-panel]').dataset.panel));
  document.querySelectorAll('[data-panel] [data-cargosort]').forEach(b => b.onclick = () => {
    const i = +b.closest('[data-panel]').dataset.panel, sh = newest(S.sess).ships.find(x => x.index === i);
    sortDialog('ship' + i, shipLabel(sh), 'ship'); });
  document.querySelectorAll('[data-panel] [data-renameship]').forEach(b => b.onclick = () => {
    const bar = b.closest('[data-panel]').querySelector('[data-shiprenamebar]'); bar.hidden = !bar.hidden;
    if (!bar.hidden) { const i = bar.querySelector('input'); i.focus(); i.select(); } });
  document.querySelectorAll('[data-panel] [data-renamecancel]').forEach(b => b.onclick = () => { b.closest('[data-shiprenamebar]').hidden = true; });
  document.querySelectorAll('[data-shiprenamebar] input').forEach(i => i.addEventListener('keydown', e => {
    if (e.key === 'Enter') i.closest('[data-shiprenamebar]').querySelector('[data-op="rename"]').click();
    if (e.key === 'Escape') i.closest('[data-shiprenamebar]').hidden = true; }));
  document.querySelectorAll('[data-panel] [data-xfer]').forEach(box => transferBox(box, +box.closest('[data-panel]').dataset.panel));
  fillSeedHistory();
  $('#o-undo') && ($('#o-undo').onclick = () => { S.order = null; viewShips(); });
  $('#o-apply') && ($('#o-apply').onclick = () => {
    const empties = f.ships.filter(x => !x.model).map(x => x.index);
    previewAndApply('reorder', { order: [...S.order, ...empties] }, reloadSession);
  });
}

/* -- Inventarios (fase 2c): exotraje, carguero, contenedores, almacén de corbeta y carga de naves -- */
const rawT = (key, p = {}) => (S.dict[key] ?? key).replace(/\{(\w+)\}/g, (_, k) => p[k] ?? '');   // texto plano (sin escapar)
const INV_GROUPS = ['gases', 'minerals', 'fuel', 'metal', 'catalyst', 'stellar', 'precious', 'flora', 'special',
  'components', 'trade', 'consumables', 'curiosities', 'building', 'salvage', 'treasure', 'creatures', 'custom',
  'tech_items', 'mods_cb', 'mods_a', 'mods_sx', 'other'];
const INV_SCOPES = { chests: ['chest'], storage: ['chest', 'freighter', 'corvette'], all: ['chest', 'freighter', 'corvette', 'suit', 'ship', 'vehicle'] };
const TECH_KINDS = new Set(['shiptech', 'suittech', 'freightertech', 'mttech']);
function invLabel(c) {
  const id = c.inv ?? c.id;
  if (c.kind === 'suit') return rawT('inv.suit');
  if (c.kind === 'freighter') return rawT('inv.freighter');
  if (c.kind === 'corvette') return rawT('inv.corvette');
  if (c.kind === 'suittech') return rawT('inv.suittech');
  if (c.kind === 'freightertech') return rawT('inv.freightertech');
  if (c.kind === 'vehicle') { const v = c.vehicle ?? +String(id).slice(7);
    return rawT('inv.vehicle', { name: c.vname || tt('term.vehicle.' + v) }); }
  if (c.kind === 'mttech') { const n = c.n ?? (c.mt ?? 0) + 1;
    return c.name ? rawT('inv.mt_named', { n, name: c.name }) : rawT('inv.mt', { n }); }
  if (c.kind === 'chest') {
    const n = +String(id).slice(5), named = c.name && c.name !== 'BLD_STORAGE_NAME';
    return named ? rawT('inv.chest_named', { n, name: c.name }) : rawT('inv.chest', { n });
  }
  const n = c.n ?? (c.ship ?? 0) + 1;
  return c.name ? rawT('inv.ship', { n, name: c.name }) : rawT('inv.ship_unnamed', { n });
}
const fold = v => String(v ?? '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
const fmtN = n => Number(n).toLocaleString(NUM_LOCALE[S.state && S.state.settings.ui_lang] || 'es-ES');
const fmt1 = n => Number(n).toLocaleString(NUM_LOCALE[S.state && S.state.settings.ui_lang] || 'es-ES', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
function itemKeys(id, rid) {
  const r = realId(id, rid);
  if (!r) return fold(t('item.procedural'));
  return fold(`${(S.names || {})[r] || ''} ${(S.namesAlt || {})[r] || ''} ${r}`);
}

/* los inventarios de la partida abierta (se vuelven a pedir solo si la sesión cambió); null + mensaje si falla */
async function loadInv(onErr) {
  const key = `${S.sess.slot}:${S.sess.changes.length}:${S.sess.dirty}`;
  if (!S.inv || S.inv.key !== key) {
    try { S.inv = { key, data: await api('/api/session/inventories', null, { quiet: true }) }; S.invSel = {}; }   // celdas nuevas: selección limpia
    catch (e) { S.inv = null; onErr(e); return null; }
  }
  S.invOpen = S.invOpen || new Set(['suit', 'freighter']);
  return S.inv.data;
}
async function viewInventories() {
  if (!S.inv) $('#main').innerHTML = `<h1>${t('inv.title')}</h1><p class="muted">${t('inv.loading')}</p>`;
  const d = await loadInv(e => { $('#main').innerHTML = `<p class="msg block"><span>${esc(errText(e))}</span></p>`; });
  if (!d || S.view !== 'inventories') return;
  const main = $('#main'), top = main.scrollTop;
  const fixed = d.containers.filter(c => ['suit', 'freighter', 'chest', 'corvette'].includes(c.kind)),
    shipsC = d.containers.filter(c => c.kind === 'ship'), vehC = d.containers.filter(c => c.kind === 'vehicle'),
    techC = d.containers.filter(c => TECH_KINDS.has(c.kind));
  const box = invBox;
  const level = d.level ? t('inv.level', { level: rawT('inv.level.' + d.level) }) : t('inv.no_level');
  main.innerHTML = `<h1>${t('inv.title')}</h1><p class="help">${t('inv.help')}</p>
    <p class="muted small">${level}</p>
    <div class="invsearch"><div class="invq"><input id="inv-q" type="search" autocomplete="off" placeholder="${esc(rawT('inv.search'))}" value="${esc(S.invQ || '')}">
      <button class="btn small" id="inv-all"></button></div><div id="inv-found"></div></div>
    <div class="invlist">${fixed.map(box).join('')}</div>
    ${vehC.length ? `<h2>${t('inv.group_vehicles')}</h2><div class="invlist">${vehC.map(box).join('')}</div>` : ''}
    ${shipsC.length ? `<h2>${t('inv.group_ships')}</h2><div class="invlist">${shipsC.map(box).join('')}</div>` : ''}
    ${techC.length ? `<h2>${t('inv.group_tech')}</h2><p class="muted small">${t('inv.group_tech_help')}</p><div class="invlist">${techC.map(box).join('')}</div>` : ''}`;
  main.scrollTop = top;
  bindInventories();
  applyInvSearch();
}
/* la ventana de un inventario (la misma en Inventarios y en la ficha del carguero) */
function invBox(c) {
    const label = invLabel(c), used = c.items.length, chest = c.kind === 'chest', gatherable = ['chest', 'corvette', 'freighter', 'vehicle'].includes(c.kind);
    const tech = TECH_KINDS.has(c.kind);
    const emb = c.kind === 'ship' ? icon(c.ship_type || 'ship') : '';
    const flag = c.kind === 'mttech' && c.active ? ` <span class="pill blue small">${t('inv.mt_active')}</span>` : '';
    if (tech) return `<details class="card invbox tech" data-inv="${c.id}" ${S.invOpen.has(c.id) ? 'open' : ''}>
      <summary><span class="ttl"><span>${esc(label)}</span>${flag}</span>
        <span class="muted small">${t('inv.cells', { used, valid: c.valid.length })}</span></summary>
      ${c.blocked ? `<p class="msg warn"><span>${t('msg.' + c.blocked)}</span></p>` : `<p class="muted small">${t('inv.tech_hint')}</p>`}
      ${c.blocked ? '' : gridTools(c)}
      ${c.blocked ? '' : `<div class="row end invbar">${selButtons(c)}</div>`}
      ${boxGrid(c)}</details>`;
    return `<details class="card invbox" data-inv="${c.id}" ${S.invOpen.has(c.id) ? 'open' : ''}>
      <summary><span class="ttl">${emb}<span>${esc(label)}</span>${chest ? `<button class="pencil" data-rename="${c.id}" title="${esc(rawT('inv.rename'))}" aria-label="${esc(rawT('inv.rename'))}">✎</button>` : ''}</span>
        <span class="muted small">${t('inv.cells', { used, valid: c.valid.length })}</span></summary>
      <div class="renamebar" data-renamebar="${c.id}" hidden><input maxlength="40" placeholder="${esc(rawT('inv.chest', { n: +c.id.slice(5) }))}">
        <button class="btn small primary" data-rename-ok="${c.id}">${t('inv.rename_ok')}</button><button class="btn small" data-rename-cancel="${c.id}">${t('common.cancel')}</button></div>
      <div class="row end invbar">
        ${gatherable ? `<button class="btn small" data-gather="${c.id}" title="${esc(rawT('inv.gather_hint'))}">${t('inv.gather')}</button>` : ''}
        <button class="btn small" data-sort="${c.id}" title="${esc(rawT('inv.sort_hint'))}" ${used ? '' : 'disabled'}>${t('inv.sort')}</button>
        <button class="btn small" data-movesel="${c.id}" title="${esc(rawT('inv.movesel_hint'))}" ${selCount(c.id) ? '' : 'disabled'}>${t('inv.movesel')}${selCount(c.id) ? ` (${selCount(c.id)})` : ''}</button>
        ${selButtons(c)}
        ${['suit', 'freighter'].includes(c.kind) ? gridTools(c, true) : ''}</div>
      ${boxGrid(c)}</details>`;
}
/* herramientas de cada cuadrícula (exotraje, carguero, multiherramientas): auto-ordenar la tecnología,
   reparar todo, recargar, habilitar celdas y ampliar al máximo; todo pasa por la vista previa */
const GRID_MAXS = { suit: [10, 12], suittech: [10, 6], mttech: [10, 6], freighter: [10, 12], freightertech: [10, 6] };
function gridTools(c, inline = false) {
  const tech = TECH_KINDS.has(c.kind), closed = c.w * c.h - c.valid.length, mx = GRID_MAXS[c.kind];
  const full = mx && c.w === mx[0] && c.h === mx[1] && !closed;
  const dmg = c.items.some(it => it[8]), b = (attr, icon, tip, off) =>
    `<button class="ibtn" ${attr} title="${esc(tip)}" aria-label="${esc(tip)}" ${off ? 'disabled' : ''}>${icon}</button>`;
  const fr = c.kind === 'freighter' || c.kind === 'freightertech';
  const out = [
    tech ? b(`data-gsort="${c.id}"`, '⇅', rawT('inv.g_autosort'), c.items.length < 2) : '',
    tech ? b(`data-gop="repair_all" data-ginv="${c.id}"`, '🔧', dmg ? rawT('inv.g_repair') : rawT('inv.g_repair_none'), !dmg) : '',
    tech ? b(`data-gop="recharge" data-ginv="${c.id}"`, '⚡', rawT('inv.g_recharge'), false) : '',
    c.kind === 'mttech' ? b(`data-mtcopy="${c.id}"`, '⧉', rawT('inv.g_mtcopy'), !(S.inv && S.inv.data.containers.some(o => o.kind === 'mttech' && o.id !== c.id && o.items.length))) : '',
    b(fr ? `data-frop="unlock"` : `data-ggrid="unlock" data-ginv="${c.id}"`, '🔓', closed ? rawT('inv.g_unlock', { n: closed }) : rawT('inv.g_unlock_none'), !closed),
    mx ? b(fr ? `data-frop="expand"` : `data-ggrid="expand" data-ginv="${c.id}"`, '⤢', full ? rawT('inv.g_expand_max') : rawT('inv.g_expand', { w: mx[0], h: mx[1] }), full) : ''];
  return inline ? out.join('') : `<div class="row end invbar gtools">${out.join('')}</div>`;
}
/* copiar la tecnología de otra multiherramienta: la tecnología base de cada una (láser centinela, lente rúnica…) no se mueve */
function mtCopyDialog(dst) {
  const mts = S.inv.data.containers.filter(o => o.kind === 'mttech' && o.id !== dst && o.items.length);
  const label = o => esc(o.name || rawT('inv.mt', { n: o.mt + 1 }));
  showModal(t('mtcopy.title'), `<p>${t('mtcopy.ask')}</p><label>${t('mtcopy.from')} <select id="mtc-src">${mts.map(o => `<option value="${o.id}">${label(o)}</option>`).join('')}</select></label>
    <p class="muted small">${t('mtcopy.rules')}</p>`, [{ label: t('common.cancel'), onClick: closeModal },
    { label: t('mtcopy.ok'), primary: true, onClick: () => { const src = $('#mtc-src').value; closeModal(); previewAndApply('inv', { op: 'mt_copy', src, dst }, reloadSession); } }]);
}
async function openGridSort(cid) {
  let r; try { r = await api('/api/session/autosort', { inv: cid, families: true }); } catch (e) { return toast(errText(e), true); }
  const names = r.names;
  asOpen(r, Object.keys(names), f => esc(itemName(names[f])), t('autosort.ask_grid'), t('autosort.note_grid'), () => runGridSort(cid, names));
}
async function runGridSort(cid, names) {
  const prios = AS.sel.map(f => 'fam:' + f), split = autosortSplit();
  lockModal();
  let r; try { r = await api('/api/session/autosort', { inv: cid, priorities: prios, ...(split != null ? { split } : {}) }); } catch (e) { closeModal(); return toast(errText(e), true); }
  const pct = (a, b) => a > 0 ? Math.round((b / a - 1) * 1000) / 10 : 0;
  const rows = Object.keys(r.before).filter(k => k.startsWith('score:') && Math.abs(r.after[k] - r.before[k]) > 1e-6).map(k => {
    const d = pct(r.before[k], r.after[k]);
    return `<tr><td>${esc(itemName(names[k.slice(6)] || k.slice(6)))}</td><td class="${d > 0 ? 'good' : d < 0 ? 'bad' : ''}">${d > 0 ? '+' : ''}${d}%</td></tr>`; });
  const nm = p => esc(itemName(names[p.slice(4)] || p.slice(4)));
  const rec = r.split ? `<p class="muted small">${t('autosort.split_done', { a: nm(r.priorities[0]), x: r.split[0], b: nm(r.priorities[1]), y: r.split[1] })}${
    split != null && r.split[0] !== split ? ' ' + t('autosort.split_capped') : ''}</p>` : '';
  const body = r.moves.length ? `${rec}<table class="astable">${rows.join('')}</table><p class="muted small">${t('autosort.moves', { n: r.moves.length })}</p><p class="muted small">${t('autosort.how_grid')}</p>`
    : `${rec}<p>${t('autosort.already')}</p>`;
  showModal(t('autosort.title'), body, [
    { label: t('common.cancel'), onClick: closeModal },
    ...(r.moves.length ? [{ label: t('common.preview'), primary: true, onClick: () => { closeModal(); previewAndApply('inv', { op: 'arrange', inv: r.inv, moves: r.moves }, reloadSession); } }] : [])]);
}
function boxGrid(c) {
  const valid = new Set(c.valid.map(v => v.join(','))), at = Object.fromEntries(c.items.map(it => [`${it[0]},${it[1]}`, it]));
  const adj = adjFrames(c.items), sc = new Set((c.sc || []).map(v => v.join(',')));   // supercharged cells, as in Ships
  let h = `<div class="igrid fluid" data-inv="${c.id}" style="grid-template-columns:repeat(${c.w},minmax(0,1fr))">`;
  const rows = c.kind === 'chest' ? Math.max(0, ...c.valid.map(v => v[1] + 1), ...c.items.map(it => it[1] + 1)) : c.h;
  for (let y = 0; y < rows; y++) for (let x = 0; x < c.w; x++) {
    const k = `${x},${y}`, it = at[k], f = adj[k];
    let inner = '', title = `${x + 1}·${y + 1}`, tipText = '', tipCls = '';
    if (it) {
      const [, , id, a, m, kind, rid, grp, dmg, , chargeable] = it;
      if (kind === 'Technology') {
        const pct = chargeable && m > 0 && a >= 0 ? Math.max(0, Math.min(100, Math.round(a / m * 100))) : null;
        const bar = pct != null ? `<i class="chg" style="width:${pct}%"></i>${pct < 100 ? `<b class="pct">${pct}%</b>` : ''}` : '';
        inner = itemIcon(id, rid, bar + (dmg ? '<b class="dmgi">!</b>' : '') + clsBadge(id, rid));
        title += ` — ${itemName(id, rid)}${pct != null ? ` (${fmtN(a)}/${fmtN(m)})` : ''}${dmg ? '\n' + rawT('grid.damaged') : ''}${f ? '\n' + rawT('grid.adj', { n: f.n }) : ''}`;
        tipText = techTip(id, rid, c.vals && c.vals[k]); tipCls = techCls(id, rid);
      } else {
        inner = itemIcon(id, rid, a > 1 ? `<b class="qty">${a > 9999 ? fmtN(a) : a}</b>` : '');
        const pr = (S.inv && S.inv.data.procs || {})[id];      // tesoros, fósiles, muestras: lo que el juego genera de la seed
        title += ` — ${pr ? pr.name : itemName(id, rid)} ×${fmtN(a)} (${rawT('inv.limit_tip', { mx: fmtN(m) })})`;
        if (pr) title += `\n${rawT('inv.proc_line', { rar: rawT('inv.rarity.' + pr.rarity), v: fmtN(pr.value), age: fmtN(pr.age) })}\n${pr.desc}`;
      }
      const cat = catText(grp, kind);
      if (cat) title += `\n${cat}`;
      title += tipText;
    }
    h += `<span ${tipCls ? `data-tipcls="${esc(tipCls)}"` : ''} ${f ? `style="--adj:${f.c}"` : ''} class="c ${sc.has(k) ? 'sc' : ''} ${valid.has(k) ? '' : 'locked'} ${it ? 'has' : ''} ${it && it[8] ? 'dmg' : ''} ${it && S.invSel?.[c.id]?.has(k) ? 'sel' : ''} ${f ? 'adj ' + [...f.e].map(e => 'a' + e).join(' ') : ''}" data-cell="${k}" ${it ? `draggable="true" data-k="${esc(itemKeys(it[2], it[6]))}" data-id="${esc(it[2])}"` : ''} title="${esc(title)}">${inner}</span>`;
  }
  return h + '</div>';
}
function applyInvSearch() {
  const q = fold(S.invQ || '').trim(), out = $('#inv-found');
  document.querySelectorAll('.invbox .c.has').forEach(c => { const hit = q && c.dataset.k.includes(q);
    c.classList.toggle('hit', !!hit); c.classList.toggle('dim', !!q && !hit); });
  if (!out) return;
  if (!q) { out.innerHTML = ''; return; }
  const tot = new Map();
  for (const c of S.inv.data.containers) for (const it of c.items) {
    if (!itemKeys(it[2], it[6]).includes(q)) continue;
    const b = realId(it[2], it[6]) || '✦';
    const e = tot.get(b) || { id: it[2], rid: it[6], total: 0, where: new Map() };
    e.total += it[3]; e.where.set(c.id, (e.where.get(c.id) || 0) + it[3]); tot.set(b, e);
  }
  if (!tot.size) { out.innerHTML = `<p class="muted small">${t('inv.found_none', { q: S.invQ })}</p>`; return; }
  const byId = Object.fromEntries(S.inv.data.containers.map(c => [c.id, c]));
  const rows = [...tot.values()].sort((a, b) => b.total - a.total);
  out.innerHTML = `<ul class="found">${rows.slice(0, 12).map(e => `<li>${t('inv.found', { name: itemName(e.id, e.rid), total: fmtN(e.total),
    where: [...e.where].map(([cid, n]) => `${invLabel(byId[cid])} ×${fmtN(n)}`).join(' · ') })}</li>`).join('')}</ul>
    ${rows.length > 12 ? `<p class="muted small">${t('inv.found_more', { n: rows.length - 12 })}</p>` : ''}`;
  document.querySelectorAll('.invbox').forEach(b => { if (b.querySelector('.c.hit')) b.open = true; });
}

/* «Ordenar por…»: criterio y sentido; se recuerda la última elección */
function sortDialog(cid, label, kind) {
  const p = S.sortPref || (S.sortPref = { key: 'name', dir: 'asc' });
  if (label == null) { const c = S.inv.data.containers.find(x => x.id === cid); label = invLabel(c); kind = c.kind; }
  const shieldNote = kind === 'ship' && !S.state.settings.shield_sort_seen;    // explained once; the rule always applies
  showModal(t('inv.sort_title', { inv: label }), `<div class="stack">
      <label>${t('inv.sort_by')}<select id="s-key">${['name', 'rarity', 'value'].map(k => `<option value="${k}" ${p.key === k ? 'selected' : ''}>${t('inv.sort.' + k)}</option>`).join('')}</select></label>
      <label>${t('inv.sort_dir')}<select id="s-dir">${['asc', 'desc'].map(k => `<option value="${k}" ${p.dir === k ? 'selected' : ''}>${t('inv.dir.' + k)}</option>`).join('')}</select></label>
      <p class="muted small" id="s-help"></p>
      ${shieldNote ? `<p class="msg info"><span>🛡 ${t('inv.sort_shield_note')}</span></p>` : ''}</div>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('common.preview'), primary: true, onClick: () => {
      S.sortPref = { key: $('#s-key').value, dir: $('#s-dir').value };
      if (shieldNote) { S.state.settings.shield_sort_seen = true; api('/api/settings', { shield_sort_seen: true }, { quiet: true }).catch(() => {}); }
      previewAndApply('inv', { op: 'sort', inv: cid, ...S.sortPref }, reloadSession); } }]);
  const help = () => { $('#s-help').textContent = rawT('inv.sort_help.' + $('#s-key').value + '.' + $('#s-dir').value); };
  $('#s-key').onchange = help; $('#s-dir').onchange = help; help();
}

/* «Mover aquí todos los…» (contenedores, almacén de la corbeta, carguero y exovehículos): por tipo y, si se quiere, objeto por objeto */
function gatherItems(cid, scope, grp) {
  const kinds = INV_SCOPES[scope], rows = new Map();
  for (const c of S.inv.data.containers) {
    if (c.id === cid || !kinds.includes(c.kind)) continue;
    for (const it of c.items) {
      const [, , id, a, , , rid, g] = it;
      if (!g || !rid || (grp !== 'any' && g !== grp)) continue;
      const r = rows.get(rid) || { rid, id, g, units: 0, stacks: 0, value: (S.inv.data.meta[rid] || [0])[0] };
      r.units += a; r.stacks += 1; rows.set(rid, r);
    }
  }
  return [...rows.values()].sort((a, b) => b.value - a.value || itemName(a.id, a.rid).localeCompare(itemName(b.id, b.rid)));
}
function gatherCounts(cid, scope) {
  const n = {};
  for (const r of gatherItems(cid, scope, 'any')) n[r.g] = (n[r.g] || 0) + 1;     // objetos distintos, como la lista
  return n;
}
function gatherDialog(cid) {
  const c = S.inv.data.containers.find(x => x.id === cid);
  const p = S.gatherPref || (S.gatherPref = { group: 'gases', from: 'storage' });
  let rows = [], sel = new Set();
  showModal(t('inv.gather_title', { inv: invLabel(c) }), `<div class="stack gather">
      <label>${t('inv.gather_what')}<select id="g-grp"></select></label>
      <label>${t('inv.gather_from')}<select id="g-from">${Object.keys(INV_SCOPES).map(k => `<option value="${k}" ${p.from === k ? 'selected' : ''}>${t('inv.scope.' + k)}</option>`).join('')}</select></label>
      <div class="gpick"><div class="row between"><input id="g-q" type="search" autocomplete="off" placeholder="${esc(rawT('inv.gather_search'))}">
        <span class="row"><button class="btn small" id="g-all">${t('inv.pick_all')}</button><button class="btn small" id="g-none">${t('inv.pick_none')}</button></span></div>
        <div id="g-list" class="glist"></div><p class="muted small" id="g-count"></p></div>
      <p class="muted small">${t('inv.gather_note')}</p></div>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('common.preview'), primary: true, onClick: () => {
      if (!sel.size) return;
      S.gatherPref = { group: $('#g-grp').value, from: $('#g-from').value };
      const all = rows.length === sel.size && $('#g-grp').value !== 'any';
      previewAndApply('inv', { op: 'gather', inv: cid, ...S.gatherPref, ...(all ? {} : { ids: [...sel] }) }, reloadSession); } }], true);
  const okBtn = () => document.querySelector('#modal-actions button.primary');
  const visible = () => { const q = fold($('#g-q').value).trim();
    return rows.filter(r => !q || itemKeys(r.id, r.rid).includes(q)); };
  const drawList = () => {
    const vis = visible();
    $('#g-list').innerHTML = vis.length ? vis.map(r => `<label class="grow"><input type="checkbox" data-rid="${esc(r.rid)}" ${sel.has(r.rid) ? 'checked' : ''}>
        <span class="gico">${itemIcon(r.id, r.rid)}</span><span class="gname">${esc(itemName(r.id, r.rid))}</span>
        <span class="muted small">${t('inv.pick_line', { units: fmtN(r.units), stacks: r.stacks, value: fmtN(Math.round(r.value)) })}</span></label>`).join('')
      : `<p class="muted small">${t('inv.pick_empty')}</p>`;
    $('#g-list').querySelectorAll('input[data-rid]').forEach(cb => cb.onchange = () => {
      if (cb.checked) sel.add(cb.dataset.rid); else sel.delete(cb.dataset.rid); count(); });
    count();
  };
  const count = () => {
    $('#g-count').textContent = rawT('inv.pick_count', { n: sel.size, of: rows.length });
    if (okBtn()) okBtn().disabled = !sel.size;
  };
  const load = () => {
    const grp = $('#g-grp').value;
    rows = gatherItems(cid, $('#g-from').value, grp);
    sel = new Set(grp === 'any' ? [] : rows.map(r => r.rid));     // por tipo: todo marcado; «cualquier objeto»: lo eliges tú
    drawList();
  };
  const fill = () => {
    const n = gatherCounts(cid, $('#g-from').value), cur = $('#g-grp').value || p.group;
    $('#g-grp').innerHTML = `<option value="any" ${cur === 'any' ? 'selected' : ''}>${t('inv.grp.any')}</option>` +
      INV_GROUPS.map(g => `<option value="${g}" ${g === cur ? 'selected' : ''} ${n[g] ? '' : 'disabled'}>${t('inv.grp.' + g)} (${n[g] || 0})</option>`).join('');
    if ($('#g-grp').selectedOptions[0]?.disabled) { const first = INV_GROUPS.find(g => n[g]); $('#g-grp').value = first || 'any'; }
    load();
  };
  $('#g-from').onchange = fill; $('#g-grp').onchange = load;
  $('#g-q').oninput = drawList;
  $('#g-all').onclick = () => { visible().forEach(r => sel.add(r.rid)); drawList(); };
  $('#g-none').onclick = () => { visible().forEach(r => sel.delete(r.rid)); drawList(); };
  fill();
}

/* selección (clic) y menú del objeto (clic derecho) */
const selCount = cid => (S.invSel && S.invSel[cid] ? S.invSel[cid].size : 0);
const selTotal = sel => Object.values(sel || {}).reduce((n, x) => n + x.size, 0);
/* «Seleccionar todo» y «Borrar seleccionados» de cada ventana: solo actúan sobre su propio inventario */
const selButtons = c => `<button class="btn small" data-selall="${c.id}" ${c.items.length ? '' : 'disabled'}></button>
  <button class="btn small danger" data-delsel="${c.id}" title="${esc(rawT('inv.delsel_hint'))}"></button>`;
function refreshSelUi(cid) {
  const b = document.querySelector(`[data-movesel="${cid}"]`), n = selCount(cid);
  if (b) { b.disabled = !n; b.textContent = t('inv.movesel') + (n ? ` (${n})` : ''); }
  delSelButton(document.querySelector(`[data-delsel="${cid}"]`), { [cid]: S.invSel[cid] || new Set() });
  const a = document.querySelector(`[data-selall="${cid}"]`);
  if (a) { const all = document.querySelectorAll(`.invbox .igrid[data-inv="${cid}"] .c.has`).length;
    a.textContent = all && n >= all ? rawT('inv.selnone') : rawT('inv.selall'); }
}
function delSelButton(b, sel) {
  if (!b) return;
  const n = selTotal(sel);
  b.disabled = !n; b.textContent = '🗑 ' + rawT('inv.delsel') + (n ? ` (${n})` : '');
}
/* «Borrar seleccionados»: one change for every inventory with picked cells; the preview is the confirmation */
function deleteSelected(sel) {
  const p = Object.fromEntries(Object.entries(sel || {}).filter(([, x]) => x.size).map(([cid, x]) => [cid, [...x].map(c => c.split(',').map(Number))]));
  if (!Object.keys(p).length) return;
  previewAndApply('inv', { op: 'delete_many', sel: p }, () => {        // only what was deleted; other windows keep theirs
    for (const k of Object.keys(p)) { if (S.invSel) delete S.invSel[k]; if (S.shipSel) delete S.shipSel[k]; }
    return reloadSession(); });
}
function clearSelection() {
  S.invSel = {};
  document.querySelectorAll('.invbox .c.sel').forEach(c => c.classList.remove('sel'));
  document.querySelectorAll('[data-delsel]').forEach(b => refreshSelUi(b.dataset.delsel));
}
function moveSelDialog(cid) {
  const src = S.inv.data.containers.find(x => x.id === cid), cells = [...(S.invSel[cid] || [])].map(k => k.split(',').map(Number));
  const opts = S.inv.data.containers.filter(c => c.id !== cid && !TECH_KINDS.has(c.kind)).map(c => {
    const free = c.valid.length - c.items.length;
    return `<option value="${c.id}" ${S.moveSelPref === c.id ? 'selected' : ''}>${esc(invLabel(c))} — ${t('inv.free_cells', { n: free })}</option>`; }).join('');
  showModal(t('inv.movesel_title', { n: cells.length, inv: invLabel(src) }), `<div class="stack">
      <label>${t('inv.movesel_to')}<select id="ms-dst">${opts}</select></label>
      <p class="muted small">${t('inv.movesel_note')}</p></div>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('common.preview'), primary: true, onClick: () => {
      S.moveSelPref = $('#ms-dst').value;
      previewAndApply('inv', { op: 'move_many', src: cid, cells, dst: $('#ms-dst').value }, reloadSession); } }]);
}
function closeCtx() { const m = $('#ctxmenu'); if (m) m.remove(); }
function shipContainer(g) {
  const i = +g.dataset.ship, sh = newest(S.sess).ships.find(s => s.index === i), I = sh && sh.info;
  if (!I) return null;
  if (g.dataset.grid === 'tech')
    return { id: 'shiptech' + i, kind: 'shiptech', blocked: I.kind === 'corvette', valid: I.Inventory_TechOnly.valid_cells,
             items: I.tech_items.map(([x, y, id, a, m, , rid, dmg]) => [x, y, id, a, m, 'Technology', rid, null, dmg]) };
  return { id: 'ship' + i, kind: 'ship', blocked: false, valid: I.Inventory.valid_cells, items: I.cargo_items };
}
function itemMenu(ev, cell) {
  ev.preventDefault(); closeCtx();
  const g = cell.closest('.igrid'), cid = cellTarget(g);
  const c = g.dataset.inv ? S.inv.data.containers.find(x => x.id === cid) : shipContainer(g);
  if (!c) return;
  const [x, y] = cell.dataset.cell.split(',').map(Number), it = c.items.find(i => i[0] === x && i[1] === y);
  if (!it) return;
  const [, , id, a, m, kind, rid] = it, movable = kind === 'Substance' || kind === 'Product';
  const free = c.valid.length - c.items.length;
  if (TECH_KINDS.has(c.kind) && !movable) {                       // installed technology: only uninstall
    const menu = document.createElement('div');
    menu.id = 'ctxmenu'; menu.className = 'ctxmenu';
    const dmg = !!it[8];
    menu.innerHTML = `<div class="ctxhead">${esc(itemName(id, rid))}${dmg ? ` <b class="dmgtag">${t('grid.damaged_short')}</b>` : ''}</div>
      ${dmg ? `<button data-op="repair">🔧 ${t('inv.op.repair')}</button>` : ''}
      <button data-op="delete" class="danger" ${c.blocked ? 'disabled' : ''}>${t('inv.op.uninstall')}</button>
      <div class="muted small ctxnote">${t('inv.op.uninstall_note')}</div>`;
    document.body.appendChild(menu);
    const r = menu.getBoundingClientRect();
    menu.style.left = Math.min(ev.clientX, innerWidth - r.width - 8) + 'px';
    menu.style.top = Math.min(ev.clientY, innerHeight - r.height - 8) + 'px';
    menu.querySelectorAll('[data-op]').forEach(b => b.onclick = () => { closeCtx();
      const op = b.dataset.op;
      previewAndApply('inv', { op, inv: cid, cell: [x, y] }, reloadSession); });
    return;
  }
  const opts = [
    ['split', t('inv.op.split'), movable && a > 1 && free > 0],
    ['fill', t('inv.op.fill', { mx: fmtN(m) }), movable && a < m],
    ['dup', t('inv.op.dup'), movable && free > 0],
    ['gather_id', '📥 ' + t('inv.op.gather_id'), movable],
    ['delete', t('inv.op.delete'), movable]];
  const menu = document.createElement('div');
  menu.id = 'ctxmenu'; menu.className = 'ctxmenu';
  menu.innerHTML = `<div class="ctxhead">${esc(itemName(id, rid))} ×${fmtN(a)}</div>` +
    opts.map(([op, label, ok]) => `<button data-op="${op}" ${ok ? '' : 'disabled'} class="${op === 'delete' ? 'danger' : ''}">${label}</button>`).join('') +
    (movable ? '' : `<div class="muted small ctxnote">${t('inv.op.tech_note')}</div>`);
  document.body.appendChild(menu);
  const r = menu.getBoundingClientRect();
  menu.style.left = Math.min(ev.clientX, innerWidth - r.width - 8) + 'px';
  menu.style.top = Math.min(ev.clientY, innerHeight - r.height - 8) + 'px';
  const base = { inv: cid, cell: [x, y] };
  menu.querySelectorAll('button[data-op]').forEach(b => b.onclick = () => {
    closeCtx();
    const op = b.dataset.op, name = itemName(id, rid);
    if (op === 'fill' || op === 'dup') return quickStage('inv', { op, ...base });
    if (op === 'delete') return previewAndApply('inv', { op: 'delete', ...base }, reloadSession);
    if (op === 'gather_id') return previewAndApply('inv', { op: 'gather_id', ...base }, reloadSession);
    showModal(t('inv.split_title', { item: name }), `<div class="stack">
        <label>${t('inv.split_n', { a: fmtN(a) })}<input id="sp-n" type="number" min="1" max="${a - 1}" value="${Math.floor(a / 2)}"></label>
        <p class="muted small" id="sp-help"></p></div>`, [
      { label: t('common.cancel'), onClick: closeModal },
      { label: t('inv.split_ok'), primary: true, onClick: () => { const n = +$('#sp-n').value;
        if (!(n >= 1 && n < a)) return; closeModal(); quickStage('inv', { op: 'split', ...base, n }); } }]);
    const help = () => { const n = +$('#sp-n').value;
      $('#sp-help').textContent = n >= 1 && n < a ? rawT('inv.split_help', { n: fmtN(n), left: fmtN(a - n) }) : rawT('inv.split_range', { mx: fmtN(a - 1) }); };
    $('#sp-n').oninput = help; help(); $('#sp-n').select();
  });
}
/* clic derecho en una celda vacía (Inventarios y panel de naves): agregar un objeto nuevo */
function cellTarget(g) {
  if (g.dataset.inv) return g.dataset.inv;
  return (g.dataset.grid === 'tech' ? 'shiptech' : 'ship') + g.dataset.ship;
}
function emptyMenu(ev, cell) {
  ev.preventDefault(); closeCtx();
  const g = cell.closest('.igrid'), cid = cellTarget(g), [x, y] = cell.dataset.cell.split(',').map(Number);
  const menu = document.createElement('div');
  menu.id = 'ctxmenu'; menu.className = 'ctxmenu';
  menu.innerHTML = `<div class="ctxhead">${t('inv.cell_at', { at: `${x + 1}·${y + 1}` })}</div><button data-op="add">${t('inv.op.add')}</button>`;
  document.body.appendChild(menu);
  const r = menu.getBoundingClientRect();
  menu.style.left = Math.min(ev.clientX, innerWidth - r.width - 8) + 'px';
  menu.style.top = Math.min(ev.clientY, innerHeight - r.height - 8) + 'px';
  const kindOf = (S.inv && S.inv.data.containers.find(c => c.id === cid) || {}).kind;
  menu.querySelector('[data-op="add"]').onclick = () => { closeCtx(); addDialog(cid, [x, y], g.dataset.grid === 'tech' || TECH_KINDS.has(kindOf)); };
}
async function addDialog(cid, cell, tech) {
  const key = `${cid}:${S.sess.changes.length}:${S.sess.dirty}`;
  S.addCache = S.addCache || {};
  if (!S.addCache[key]) {
    try { S.addCache[key] = await api('/api/session/addable', { inv: cid }); } catch (e) { return toast(errText(e), true); }
  }
  const data = S.addCache[key], KIND = { substance: 'Substance', product: 'Product', tech: 'Technology', proc: 'Technology' };
  const rows = data.items.map(([rid, kind, mx]) => ({ rid, kind, mx, name: itemName(rid, rid), keys: itemKeys(rid, rid) }))
    .sort((a, b) => a.name.localeCompare(b.name));
  let pick = null;
  showModal(t(tech ? 'inv.add_title_tech' : 'inv.add_title', { at: `${cell[0] + 1}·${cell[1] + 1}` }), `<div class="stack gather">
      <p class="muted small">${t(data.kind === 'shiptech' ? 'inv.add_rules_tech' : TECH_KINDS.has(data.kind) ? 'inv.add_rules_grid.' + data.kind : 'inv.add_rules_cargo')}</p>
      ${rows.length ? `<div class="gpick"><input id="a-q" type="search" autocomplete="off" placeholder="${esc(rawT('inv.gather_search'))}">
        <div id="a-list" class="glist"></div><p class="muted small" id="a-count"></p></div>
      <label id="a-nwrap" hidden>${t('inv.add_amount')}<input id="a-n" type="number" min="1" value="1"></label>
      <p class="msg warn"><span>${t('inv.add_note')}</span></p>` : `<p class="msg block"><span>${t('inv.add_none')}</span></p>`}</div>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('inv.add_ok'), primary: true, disabled: true, onClick: () => {
      if (!pick) return;
      const n = +($('#a-n') ? $('#a-n').value : 1);
      if (!tech && !(n >= 1 && n <= pick.mx)) return;
      closeModal(); quickStage('inv', { op: 'add', inv: cid, cell, id: pick.rid, ...(tech ? {} : { n }) }); } }], true);
  if (!rows.length) return;
  const ok = () => document.querySelector('#modal-actions button.primary');
  const draw = () => {
    const q = fold($('#a-q').value).trim(), vis = rows.filter(r => !q || r.keys.includes(q)), shown = vis.slice(0, 80);
    $('#a-list').innerHTML = shown.map(r => `<label class="grow"><input type="radio" name="a-pick" value="${esc(r.rid)}" ${pick && pick.rid === r.rid ? 'checked' : ''}>
        <span class="gico">${itemIcon(r.rid, r.rid)}</span><span class="gname">${esc(r.name)}</span>
        <span class="muted small">${t('inv.kind.' + KIND[r.kind])}${tech ? '' : ' · ' + t('inv.limit_tip', { mx: fmtN(r.mx) })}</span></label>`).join('')
      || `<p class="muted small">${t('inv.pick_empty')}</p>`;
    $('#a-count').textContent = rawT(vis.length > shown.length ? 'inv.add_count_more' : 'inv.add_count', { n: vis.length, shown: shown.length });
    $('#a-list').querySelectorAll('input[name="a-pick"]').forEach(rb => rb.onchange = () => {
      pick = rows.find(r => r.rid === rb.value); ok().disabled = false;
      if (!tech) { $('#a-nwrap').hidden = false; $('#a-n').max = pick.mx; $('#a-n').value = pick.mx; }
    });
  };
  $('#a-q').oninput = draw; draw(); $('#a-q').focus();
}
document.addEventListener('contextmenu', e => {
  const c = e.target.closest('.igrid .c');
  if (!c || c.classList.contains('has') || c.classList.contains('locked') || !S.sess) return;
  emptyMenu(e, c);
});
document.addEventListener('click', e => { if (!e.target.closest('#ctxmenu')) closeCtx(); });
document.addEventListener('keydown', e => { if (e.key === 'Escape') { closeCtx(); if (S.view === 'inventories' && $('#modal').hidden) clearSelection(); } });
window.addEventListener('scroll', closeCtx, true);

function bindInventories() {
  document.querySelectorAll('[data-gsort]').forEach(b => b.onclick = e => { e.preventDefault(); openGridSort(b.dataset.gsort); });
  document.querySelectorAll('[data-gop]').forEach(b => b.onclick = e => { e.preventDefault(); previewAndApply('inv', { op: b.dataset.gop, inv: b.dataset.ginv }, reloadSession); });
  document.querySelectorAll('[data-ggrid]').forEach(b => b.onclick = e => { e.preventDefault(); previewAndApply('grid', { op: b.dataset.ggrid, inv: b.dataset.ginv }, reloadSession); });
  document.querySelectorAll('[data-mtcopy]').forEach(b => b.onclick = e => { e.preventDefault(); mtCopyDialog(b.dataset.mtcopy); });
  document.querySelectorAll('.invbox [data-frop]').forEach(b => b.onclick = e => { e.preventDefault(); previewAndApply('fr', { op: b.dataset.frop }, reloadSession); });
  const q = $('#inv-q');
  if (q) q.oninput = () => { S.invQ = q.value; applyInvSearch(); };
  const allBtn = $('#inv-all');            // only in Inventarios (the freighter card shows two windows)
  const syncAll = () => { if (!allBtn) return; const boxes = [...document.querySelectorAll('.invbox')], open = boxes.length && boxes.every(b => b.open);
    allBtn.textContent = open ? '⊟ ' + rawT('inv.collapse_all') : '⊞ ' + rawT('inv.expand_all'); allBtn.dataset.open = open ? '1' : ''; };
  document.querySelectorAll('.invbox').forEach(b => b.addEventListener('toggle', () => {
    if (b.open) S.invOpen.add(b.dataset.inv); else S.invOpen.delete(b.dataset.inv); syncAll(); }));
  if (allBtn) allBtn.onclick = () => { const open = !allBtn.dataset.open;
    document.querySelectorAll('.invbox').forEach(b => { b.open = open; }); syncAll(); };
  syncAll();
  document.querySelectorAll('[data-delsel]').forEach(b => {
    refreshSelUi(b.dataset.delsel);
    b.onclick = () => deleteSelected({ [b.dataset.delsel]: S.invSel[b.dataset.delsel] || new Set() });
  });
  document.querySelectorAll('[data-selall]').forEach(b => b.onclick = () => {
    const cid = b.dataset.selall, cells = [...document.querySelectorAll(`.invbox .igrid[data-inv="${cid}"] .c.has`)];
    const set = (S.invSel[cid] = S.invSel[cid] || new Set()), all = cells.every(c => set.has(c.dataset.cell));
    cells.forEach(c => { if (all) set.delete(c.dataset.cell); else set.add(c.dataset.cell); c.classList.toggle('sel', !all); });
    refreshSelUi(cid);
  });
  document.querySelectorAll('[data-sort]').forEach(b => b.onclick = () => sortDialog(b.dataset.sort));
  document.querySelectorAll('[data-gather]').forEach(b => b.onclick = () => gatherDialog(b.dataset.gather));
  document.querySelectorAll('[data-movesel]').forEach(b => b.onclick = () => moveSelDialog(b.dataset.movesel));
  document.querySelectorAll('.invbox .igrid .c.has').forEach(c => {
    c.addEventListener('click', () => {
      const cid = c.closest('.igrid').dataset.inv, set = (S.invSel[cid] = S.invSel[cid] || new Set());
      if (set.has(c.dataset.cell)) set.delete(c.dataset.cell); else set.add(c.dataset.cell);
      c.classList.toggle('sel', set.has(c.dataset.cell)); refreshSelUi(cid);
    });
    c.addEventListener('contextmenu', e => itemMenu(e, c));
  });
  // lápiz: abre la barra para escribir el nombre (fuera del <summary> para que las teclas no plieguen la caja)
  document.querySelectorAll('[data-rename]').forEach(b => b.onclick = e => {
    e.preventDefault(); e.stopPropagation();
    const cid = b.dataset.rename, box = b.closest('.invbox'), bar = box.querySelector('[data-renamebar]'), inp = bar.querySelector('input');
    const c = S.inv.data.containers.find(x => x.id === cid);
    box.open = true; bar.hidden = false; inp.value = c.name && c.name !== 'BLD_STORAGE_NAME' ? c.name : ''; inp.focus(); inp.select();
  });
  const doRename = async cid => {
    const bar = document.querySelector(`[data-renamebar="${cid}"]`), name = bar.querySelector('input').value;
    bar.hidden = true;
    await quickStage('inv', { op: 'rename', inv: cid, name });
  };
  document.querySelectorAll('[data-rename-ok]').forEach(b => b.onclick = () => doRename(b.dataset.renameOk));
  document.querySelectorAll('[data-rename-cancel]').forEach(b => b.onclick = () => { b.closest('[data-renamebar]').hidden = true; });
  document.querySelectorAll('[data-renamebar] input').forEach(inp => inp.addEventListener('keydown', e => {
    const cid = inp.closest('[data-renamebar]').dataset.renamebar;
    if (e.key === 'Enter') { e.preventDefault(); doRename(cid); }
    else if (e.key === 'Escape') { e.preventDefault(); inp.closest('[data-renamebar]').hidden = true; }
  }));
  let from = null;
  document.querySelectorAll('.invbox .igrid .c[draggable=true]').forEach(c => {
    c.addEventListener('dragstart', e => { const inv = c.closest('.igrid').dataset.inv, sel = S.invSel[inv];
      // dragging one of several selected cells carries the whole selection (to another inventory)
      const multi = sel && sel.size > 1 && sel.has(c.dataset.cell) ? [...sel].map(k => k.split(',').map(Number)) : null;
      from = { inv, cell: c.dataset.cell, id: c.dataset.id, multi };
      if (multi) document.querySelectorAll(`.igrid[data-inv="${inv}"] .c.sel`).forEach(x => x.classList.add('dragging'));
      c.classList.add('dragging'); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', 'cell'); });
    c.addEventListener('dragend', () => { document.querySelectorAll('.invbox .c.dragging').forEach(x => x.classList.remove('dragging')); });
  });
  document.querySelectorAll('.invbox .igrid .c:not(.locked)').forEach(c => {
    c.addEventListener('dragover', e => { if (from) { e.preventDefault(); c.classList.add('over'); } });
    c.addEventListener('dragleave', () => c.classList.remove('over'));
    c.addEventListener('drop', async e => {
      e.preventDefault(); c.classList.remove('over');
      const g = c.closest('.igrid'), f = from; from = null;
      if (!f || (f.inv === g.dataset.inv && f.cell === c.dataset.cell)) return;
      if (f.multi) {     // varios seleccionados: caen donde se sueltan, con su misma forma (la vista previa avisa si no caben)
        return previewAndApply('inv', { op: 'move_shape', src: f.inv, cells: f.multi, dst: g.dataset.inv,
          anchor: f.cell.split(',').map(Number), to: c.dataset.cell.split(',').map(Number) }, reloadSession);
      }
      // vista inmediata solo para mover/intercambiar en el mismo inventario; juntar pilas o pasar a otro lo confirma el servidor
      if (f.inv === g.dataset.inv && c.dataset.id !== f.id) swapCells(g, f.cell, c.dataset.cell);
      else c.classList.add('pending');
      await quickStage('inv', { op: 'move', src: f.inv, from: f.cell.split(',').map(Number), dst: g.dataset.inv, to: c.dataset.cell.split(',').map(Number) });
    });
  });
}

/* -- Misiones (fase 4): listar, reiniciar, borrar; cambiar etapa (experimental) -- */
const MIS_GROUPS = ['story', 'atlas', 'tutorial', 'base', 'base_npc', 'water', 'expedition', 'nexus', 'settlement',
  'procedural', 'fleet', 'pirate', 'corvette', 'multiplayer', 'stats', 'swarm', 'items', 'catalogue', 'other', 'old', 'unknown'];
async function viewMissions() {
  const key = `${S.sess.slot}:${S.sess.changes.length}:${S.sess.dirty}`;
  if (!S.mis || S.mis.key !== key) {
    const prev = S.mis || {};
    if (!S.mis) $('#main').innerHTML = `<h1>${t('mis.title')}</h1><p class="muted">${t('inv.loading')}</p>`;
    let data;
    try { data = await api('/api/session/missions', null, { quiet: true }); }
    catch (e) { $('#main').innerHTML = `<p class="msg block"><span>${esc(errText(e))}</span></p>`; return; }
    S.mis = { key, data, sel: new Set(), q: prev.q || '', group: prev.group || '', st: prev.st || '', dup: !!prev.dup,
      focus: prev.focus ?? null };
    if (S.view !== 'missions') return;
  }
  const d = S.mis.data, main = $('#main'), top = main.scrollTop;
  const cur = d.missions.find(m => m.current), prev = d.missions.find(m => m.previous);
  const counts = {}; d.missions.forEach(m => { counts[m.group] = (counts[m.group] || 0) + 1; });
  main.innerHTML = `<h1>${t('mis.title')}</h1><p class="help">${t('mis.help')}</p>
    <div class="row misinfo">
      <span>${t('mis.current')}: <b>${esc(cur ? (cur.title || cur.id) : (d.current || '—'))}</b> <code>${esc(d.current || '')}</code></span>
      <span class="muted">${t('mis.previous')}: ${esc(prev ? (prev.title || prev.id) : (d.previous || '—'))}</span>
      <span class="muted">${t('mis.total', { n: d.missions.length })}</span></div>
    <div class="row misbar">
      <input id="mis-q" type="search" placeholder="${esc(rawT('mis.search'))}" value="${esc(S.mis.q)}">
      <select id="mis-g"><option value="">${t('mis.all_groups')}</option>${MIS_GROUPS.filter(g => counts[g]).map(g =>
        `<option value="${g}" ${S.mis.group === g ? 'selected' : ''}>${t('mis.g.' + g)} (${counts[g]})</option>`).join('')}</select>
      <select id="mis-s"><option value="">${t('mis.all_states')}</option>${['stage', 'inactive', 'mark'].map(x =>
        `<option value="${x}" ${S.mis.st === x ? 'selected' : ''}>${t('mis.state.' + x)}</option>`).join('')}</select>
      <label class="inline"><input type="checkbox" id="mis-dup" ${S.mis.dup ? 'checked' : ''}> ${t('mis.only_dup')}</label>
    </div>
    <div class="row misacts"><span id="mis-count" class="muted small"></span>
      <button class="btn small" id="mis-reset">${t('mis.reset')}</button>
      <button class="btn small" id="mis-del">${t('mis.delete')}</button>
      <button class="btn small" id="mis-stage">${t('mis.stage')}</button>
      <button class="btn small" id="mis-clear">${t('mis.clear')}</button></div>
    <div class="miswrap"><div class="card mistable"><table><thead><tr><th><input type="checkbox" id="mis-all"></th><th>${t('mis.col.mission')}</th><th>${t('mis.col.group')}</th><th>${t('mis.col.state')}</th><th>${t('mis.col.flags')}</th></tr></thead>
      <tbody id="mis-body"></tbody></table></div><div class="card misside" id="mis-side"></div></div>`;
  main.scrollTop = top;
  misDraw();
  misSide();
  const re = () => { S.mis.q = $('#mis-q').value; S.mis.group = $('#mis-g').value; S.mis.st = $('#mis-s').value; S.mis.dup = $('#mis-dup').checked; misDraw(); };
  $('#mis-q').oninput = re; $('#mis-g').onchange = re; $('#mis-s').onchange = re; $('#mis-dup').onchange = re;
  $('#mis-all').onchange = () => { misVisible().forEach(m => $('#mis-all').checked ? S.mis.sel.add(m.i) : S.mis.sel.delete(m.i)); misDraw(); };
  $('#mis-clear').onclick = () => { S.mis.sel.clear(); misDraw(); };
  $('#mis-reset').onclick = misResetDialog;
  $('#mis-del').onclick = () => previewAndApply('mis', { op: 'delete', sel: misSel() }, reloadSession);
  $('#mis-stage').onclick = misStageDialog;
}
function misVisible() {
  const q = fold(S.mis.q).trim();
  return S.mis.data.missions.filter(m => (!S.mis.group || m.group === S.mis.group) && (!S.mis.st || m.state === S.mis.st)
    && (!S.mis.dup || m.dup) && (!q || fold(`${m.title} ${m.sub} ${m.id}`).includes(q)));
}
const misSel = () => S.mis.data.missions.filter(m => S.mis.sel.has(m.i)).map(m => [m.id, m.copy]);
function misStateText(m) {
  if (m.state === 'inactive') return `<span class="pill gray">${t('mis.state.inactive')}</span>`;
  if (m.state === 'mark') return `<span class="pill violet" title="${esc(rawT('mis.mark_tip'))}">${t('mis.state.mark')}</span>`;
  // the game leaves a finished mission at the step where its branch ended, so "X of N" is not progress
  return `<span class="pill blue" title="${esc(rawT('mis.stage_tip', { p: m.progress }))}">${t('mis.stage_saved', { p: m.progress })}</span>`;
}
/* misiones distintas con el mismo título (p. ej. las etapas de un capítulo): juntas, bajo un encabezado */
function misGrouped(list) {
  const by = new Map();
  list.forEach(m => { const k = m.title ? fold(m.title) : '#' + m.i; if (!by.has(k)) by.set(k, []); by.get(k).push(m); });
  const out = [];
  by.forEach(ms => {
    const ids = new Set(ms.map(m => m.id));
    if (ids.size > 1) out.push({ head: ms[0].title, n: ids.size });
    const order = [...ids];
    ms.forEach(m => out.push(ids.size > 1 ? { ...m, part: order.indexOf(m.id) + 1, parts: ids.size } : m));
  });
  return out;
}
function misRow(m) {
  return `<tr class="${S.mis.sel.has(m.i) ? 'sel' : ''} ${m.part ? 'msub' : ''}" data-i="${m.i}">
      <td><input type="checkbox" ${S.mis.sel.has(m.i) ? 'checked' : ''}></td>
      <td><div class="mname">${m.part ? `<span class="muted">↳ ${t('mis.part', { k: m.part, n: m.parts })}</span>` : m.title ? esc(m.title) : `<code class="mid">${esc(m.id)}</code>`}</div>${m.title ? `<div class="muted small">${m.sub ? esc(m.sub) + ' · ' : ''}<code>${esc(m.id)}</code></div>` : ''}</td>
      <td class="small">${t('mis.g.' + m.group)}</td><td>${misStateText(m)}</td>
      <td class="small">${[m.current ? `<span class="pill orange">${t('mis.f.current')}</span>` : '', m.previous ? `<span class="pill gray">${t('mis.f.previous')}</span>` : '',
        m.crit ? `<span class="pill red" title="${esc(rawT('mis.crit_tip'))}">${t('mis.f.crit')}</span>` : '', m.dup ? `<span class="pill gray" title="${esc(rawT('mis.copy_tip'))}">${t('mis.f.copy', { n: m.copy })}</span>` : ''].join(' ')}</td></tr>`;
}
function misDraw() {
  const vis = misVisible(), shown = misGrouped(vis.slice(0, 400));
  $('#mis-body').innerHTML = shown.map(m => m.head
      ? `<tr class="mgroup"><td></td><td colspan="4"><b>${esc(m.head)}</b> <span class="muted small">· ${t('mis.same_title', { n: m.n })}</span></td></tr>`
      : misRow(m)).join('')
    + (vis.length > 400 ? `<tr><td colspan="5" class="muted small">${t('mis.more', { n: vis.length - 400 })}</td></tr>` : '')
    + (vis.length ? '' : `<tr><td colspan="5" class="muted small">${t('mis.none')}</td></tr>`);
  $('#mis-body').querySelectorAll('tr[data-i]').forEach(tr => tr.onclick = e => {
    const i = +tr.dataset.i; if (S.mis.sel.has(i)) S.mis.sel.delete(i); else S.mis.sel.add(i);
    tr.classList.toggle('sel', S.mis.sel.has(i)); tr.querySelector('input').checked = S.mis.sel.has(i); misCount();
    S.mis.focus = i; misSide(); });
  misCount();
}
async function misSide() {
  const box = $('#mis-side');
  if (!box) return;
  const m = S.mis.focus == null ? null : S.mis.data.missions.find(x => x.i === S.mis.focus);
  if (!m) { box.innerHTML = `<p class="muted">${t('mis.side_pick')}</p>`; return; }
  const head = `<h3 class="mside-t">${esc(m.title || m.id)}</h3>${m.sub ? `<p class="muted small">${esc(m.sub)}</p>` : ''}
    <p class="small"><code>${esc(m.id)}</code> · ${t('mis.g.' + m.group)}</p><p>${misStateText(m)}</p>`;
  box.innerHTML = head + `<p class="muted small">${t('inv.loading')}</p>`;
  let st;
  try { st = await api('/api/session/missions/steps', { id: m.id, progress: m.progress }, { quiet: true }); }
  catch (e) { box.innerHTML = head + `<p class="msg block"><span>${esc(errText(e))}</span></p>`; return; }
  if (S.mis.focus !== m.i) return;
  const block = (label, o) => o ? `<div class="mstep"><div class="mstep-l">${label}</div><div class="mstep-m">${esc(o.main)}</div>
      ${o.more.length ? `<ul>${o.more.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}</div>` : '';
  let body;
  if (m.state === 'mark') body = `<p class="muted small">${t('mis.side_mark')}</p>`;
  else if (!st.now && !st.next) body = `<p class="muted small">${t('mis.side_none')}</p>`;
  else body = block(m.state === 'inactive' ? t('mis.side_start') : t('mis.side_now'), m.state === 'inactive' ? st.next : st.now)
    + (m.state === 'inactive' ? '' : block(t('mis.side_next'), st.next));
  const hasSteps = body.includes('class="mstep"');
  box.innerHTML = head + body + (hasSteps ? `<p class="muted small mside-note">${t('mis.side_note')}</p>` : '');
}
function misCount() {
  const n = S.mis.sel.size;
  $('#mis-count').textContent = rawT('mis.selected', { n });
  $('#mis-reset').disabled = $('#mis-del').disabled = $('#mis-clear').disabled = !n;
  $('#mis-stage').disabled = n !== 1;
}
function misResetDialog() {
  showModal(t('mis.reset_title', { n: S.mis.sel.size }), `<div class="stack"><p>${t('mis.reset_explain')}</p>
      <label class="inline"><input type="checkbox" id="mr-chain" checked> ${t('mis.reset_chain')}</label>
      <p class="muted small">${t('mis.reset_chain_help')}</p></div>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('common.preview'), primary: true, onClick: () => previewAndApply('mis', { op: 'reset', sel: misSel(), chain: $('#mr-chain').checked }, reloadSession) }]);
}
function misStageDialog() {
  const m = S.mis.data.missions.find(x => S.mis.sel.has(x.i));
  if (!m) return;
  showModal(t('mis.stage_title', { name: m.title || m.id }), `<div class="stack">
      <div class="msg warn"><span>${t('mis.stage_warn')}</span></div>
      <p>${t('mis.stage_now', { p: m.progress, n: m.n ?? '?' })}</p>
      <label>${t('mis.stage_to', { n: m.n ?? 0 })}<input id="ms-to" type="number" min="0" max="${m.n ?? 0}" value="${Math.max(0, m.progress)}"></label></div>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('common.preview'), primary: true, disabled: m.n == null, onClick: () => previewAndApply('mis', { op: 'stage', sel: [[m.id, m.copy]], to: +$('#ms-to').value }, reloadSession) }]);
}

/* -- Asentamientos (fase 5): ver, renombrar, quitar perks, descartar la decisión pendiente; asesor -- */
const SET_STATS = ['Happiness', 'Production', 'Upkeep', 'Sentinels', 'Debt', 'Alert', 'BugAttack'];
const fmtSigned = n => (n > 0 ? '+' : '') + fmtN(n);
/* ---------- Carguero (v0.11.0): ficha, escuadrón, almacén, fragatas, personal, refinadores, extractor, incursiones ---------- */
const FR_TABS = [['card', 'freighter'], ['squadron', 'room_vehicle'], ['archive', 'archive'], ['frigates', 'frigate'],
  ['staff', 'crew'], ['refiners', 'room_refiner'], ['extractor', 'room_extr'], ['expeditions', 'room_fleet']];
const FR_CLASSICON = { Pirate: 'fleet_combat', Balanced: 'fleet_speed', Combat: 'fleet_combat', Exploration: 'fleet_exploration', Mining: 'fleet_mining', Diplomacy: 'fleet_trade', Support: 'fleet_fuel' };
const FR_STAFFICON = { weapons: 'mis_npcwea', farmer: 'mis_npcfar', builder: 'mis_npcbui', vehicles: 'mis_npcveh', scientist: 'mis_npcsci' };   // el marcador del juego cuando el especialista tiene una misión
const FR_RACEICON = { gek: 'gek', korvax: 'korvax', vykeen: 'vykeen', autophage: 'builder' };
const FR_FRIGATE_RACE = { Traders: 'gek', Warriors: 'vykeen', Explorers: 'korvax', Robots: 'builder' };
const frIco = (n, c = 'ovi') => n ? `<img class="${c}" src="/uiicon/${n}" alt="" draggable="false" onerror="this.style.visibility='hidden'">` : '';
const frCls = c => c ? `<span class="ovclass c${esc(c)}">${esc(c)}</span>` : '';
const frRace = r => r ? t('ov.race.' + r) : '—';
async function viewFreighter() {
  const key = `${S.sess.slot}:${S.sess.changes.length}:${S.sess.dirty}`;
  if (!S.fr || S.fr.key !== key) {
    if (!S.fr) $('#main').innerHTML = `<h1>${t('fr.title')}</h1><p class="muted">${t('inv.loading')}</p>`;
    let data;
    try { data = await api('/api/session/freighter', null, { quiet: true }); }
    catch (e) { $('#main').innerHTML = `<p class="msg block"><span>${esc(errText(e))}</span></p>`; return; }
    S.fr = { key, data };
    if (S.view !== 'freighter') return;
  }
  const d = S.fr.data, tab = S.frTab || 'card';
  if (!d.freighter) { $('#main').innerHTML = `<h1>${t('fr.title')}</h1><p class="msg info"><span>${t('fr.none')}</span></p>`; return; }
  const count = { squadron: d.squadron.filter(p => !p.empty).length, archive: d.archive.filter(a => !a.empty).length,
    frigates: d.frigates.length, staff: d.staff.length, expeditions: d.expeditions.length,
    refiners: d.refiners.filter(r => r.state !== 'idle').length || null };
  const tabs = FR_TABS.map(([id, ic]) => `<button class="frtab ${id === tab ? 'active' : ''}" data-frtab="${id}">${frIco(ic, 'frti')}
      <span>${t('fr.tab.' + id)}</span>${count[id] != null ? `<b class="frn">${count[id]}</b>` : ''}</button>`).join('');
  const body = { card: frCard, squadron: frSquadron, archive: frArchive, frigates: frFrigates, staff: frStaff,
    refiners: frRefiners, extractor: frExtractor, expeditions: frExpeditions }[tab](d, tab);
  $('#main').innerHTML = `<h1>${t('fr.title')}</h1><p class="help">${t('fr.help')}</p><div class="frtabs">${tabs}</div><div id="frbody">${body}</div>`;
  if (tab === 'card') frInvs();
  document.querySelectorAll('[data-frtab]').forEach(b => b.onclick = () => { S.frTab = b.dataset.frtab; viewFreighter(); });
  const rb = $('[data-frrenamebar]');
  if (rb) {
    $('[data-frrename]').onclick = () => { rb.hidden = !rb.hidden; if (!rb.hidden) { const i = rb.querySelector('input'); i.focus(); i.select(); } };
    $('[data-frrenamecancel]').onclick = () => { rb.hidden = true; };
    const ok = () => { rb.hidden = true; quickStage('fr', { op: 'rename', name: rb.querySelector('input').value }); };
    $('[data-frrenameok]').onclick = ok;
    rb.querySelector('input').onkeydown = e => { if (e.key === 'Enter') ok(); if (e.key === 'Escape') rb.hidden = true; };
  }
  document.querySelectorAll('[data-frop]').forEach(b => b.onclick = () => previewAndApply('fr', { op: b.dataset.frop }, reloadSession));
  document.querySelectorAll('[data-sq]').forEach(b => b.onclick = () => {
    const i = +b.dataset.sqi, to = document.querySelector(`[data-sqto="${i}"]`);
    previewAndApply('fl', { op: b.dataset.sq, i, to: to ? +to.value : undefined }, reloadSession); });
  document.querySelectorAll('[data-sqimp]').forEach(b => b.onclick = () => sqImportDialog(+b.dataset.sqimp));
  document.querySelectorAll('[data-artake]').forEach(b => b.onclick = () => previewAndApply('fl', { op: 'ar_take', i: +b.dataset.artake }, reloadSession));
  const st = $('#ar-store');
  if (st) st.onclick = () => previewAndApply('fl', { op: 'ar_store', ship: +$('#ar-ship').value, cargo_to: $('#ar-cargo').value }, reloadSession);
  document.querySelectorAll('[data-fgrename]').forEach(b => b.onclick = () => {
    const bar = document.querySelector(`[data-fgrenamebar="${b.dataset.fgrename}"]`); bar.hidden = false; bar.querySelector('input').focus(); });
  document.querySelectorAll('[data-fgrenamecancel]').forEach(b => b.onclick = () => { document.querySelector(`[data-fgrenamebar="${b.dataset.fgrenamecancel}"]`).hidden = true; });
  document.querySelectorAll('[data-fgrenameok]').forEach(b => b.onclick = () => {
    const i = +b.dataset.fgrenameok, v = document.querySelector(`[data-fgrenamebar="${i}"] input`).value;
    previewAndApply('fl', { op: 'fg_rename', i, name: v }, reloadSession); });
  document.querySelectorAll('[data-frinv]').forEach(a => a.onclick = async e => {
    e.preventDefault(); const id = a.dataset.frinv;
    S.invOpen = S.invOpen || new Set(['suit', 'freighter']); S.invOpen.add(id); S.view = 'inventories'; renderTopbar(); await viewInventories();
    const el = document.querySelector(`.invbox[data-inv="${id}"]`); el && el.scrollIntoView({ block: 'start', behavior: 'smooth' });
  });
}
/* ficha del carguero, columna 2: su tecnología y su carga, las mismas ventanas (y funciones) que en Inventarios */
async function frInvs() {
  const box = $('#fr-invs');
  const d = await loadInv(e => { if (box) box.innerHTML = `<p class="msg block"><span>${esc(errText(e))}</span></p>`; });
  const el = $('#fr-invs');
  if (!d || !el || S.view !== 'freighter') return;
  const cs = ['freightertech', 'freighter'].map(id => d.containers.find(c => c.id === id)).filter(Boolean);
  cs.forEach(c => S.invOpen.add(c.id));
  el.innerHTML = `<div class="invlist one">${cs.map(invBox).join('')}</div>`;
  bindInventories();
}
const frOp = (op, icon, tip, off) => `<button class="ibtn" data-frop="${op}" title="${esc(tip)}" aria-label="${esc(tip)}" ${off ? 'disabled' : ''}>${icon}</button>`;
function frCard(d) {
  const f = d.freighter, a = f.address || {};
  // salas como cuadrícula de íconos; los almacenes van aparte (cada uno abre su contenedor en Inventarios)
  const rooms = Object.entries(f.rooms).filter(([r]) => r.startsWith('FRE_ROOM_') && !r.startsWith('FRE_ROOM_STORE'))
    .sort((x, y) => itemName(x[0]).localeCompare(itemName(y[0])))
    .map(([r, n]) => `<div class="frroom" title="${esc(itemName(r))}"><div class="frri">${itemIcon(r)}${n > 1 ? `<b class="qty">×${n}</b>` : ''}</div><span>${esc(itemName(r))}</span></div>`).join('');
  const stores = (f.storage || []).map(x => `<a href="#" class="frroom link" data-frinv="${x.cid}" title="${esc(rawT('fr.store_open'))}">
      <div class="frri">${itemIcon('CONTAINER' + x.n)}</div><span>${esc(x.name || tt('term.storage_n', { n: x.n }))}</span>
      ${x.w ? `<span class="muted small">${t('fr.store_used', { used: x.used, total: x.open })}</span>` : ''}</a>`).join('');
  const head = `<div class="card frhead"><div class="frhero">${frIco('freighter', 'frbig')}<div>
      <h2>${esc(f.name || t('fr.unnamed'))} ${frCls(f.cls)} <button class="pencil" data-frrename title="${esc(rawT('fr.rename'))}" aria-label="${esc(rawT('fr.rename'))}">✎</button></h2>
      <div class="renamebar" data-frrenamebar hidden><input maxlength="42" value="${esc(f.name || '')}">
        <button class="btn small primary" data-frrenameok>${t('inv.rename_ok')}</button><button class="btn small" data-frrenamecancel>${t('common.cancel')}</button></div>
      <p class="muted">${t('fr.kind.' + f.kind)} · ${t('fr.captain')}: ${frIco(FR_RACEICON[f.captain.race], 'frsi')} ${frRace(f.captain.race)}</p>
      <p class="muted small">${t('fr.where', { g: a.galaxy_name ? esc(a.galaxy_name) : a.galaxy != null ? a.galaxy + 1 : '—', x: a.x, y: a.y, z: a.z, s: a.system })}${f.dismissed ? ' · ' + t('fr.dismissed') : ''}</p>
      <p class="muted small">${t('fr.seed')}: <code>${esc(f.seed || '—')}</code></p></div></div></div>`;
  const st = f.stats, stRow = (k, v) => `<div class="frsb"><span>${t('fr.stat.' + k)}</span><b>${v}</b></div>`;
  const statCard = st ? `<div class="card"><h3>${t('fr.stats')}</h3><div class="frsheet">${stRow('hyper', fmt1(st.hyperdrive))}${stRow('warp', fmt1(st.warp))}
    ${stRow('storage', fmtN(st.storage))}${stRow('fleet', fmt1(st.fleet))}</div><p class="muted small">${t('fr.stats_hint')}</p></div>` : '';
  const storeCard = stores ? `<div class="card"><h3>${t('fr.stores', { n: f.storage.length })}</h3><div class="frrooms">${stores}</div>
    <p class="muted small">${t('fr.stores_hint')}</p></div>` : '';
  // columna 1: el carguero, estadísticas, almacenes y salas; columna 2: su tecnología y su carga, como en Inventarios
  return `<div class="frcols"><div>${head}${statCard}${storeCard}
    <div class="card"><h3>${t('fr.rooms', { n: f.base_parts })}</h3><div class="frrooms">${rooms || t('common.none')}</div></div></div>
    <div id="fr-invs"><p class="muted">${t('inv.loading')}</p></div></div>`;
}
/* ícono de cada nave según su modelo (los mismos del juego que usa Naves) */
const frShip = (type, cls = 'frship') => type ? `<img class="${cls}" src="/shipicon/${type}" alt="" draggable="false" onerror="this.outerHTML=svgIcon('${type}')">` : '';
/* barra con nivel: 0–100 % */
const frBar = (label, val, pct, tip, cls = '') => `<div class="frsb ${cls}" ${tip ? `title="${esc(tip)}"` : ''}><span>${label}</span><b>${val}</b><span class="frbar"><i style="width:${Math.max(2, Math.min(100, pct))}%"></i></span></div>`;
const RANKS = ['C', 'B', 'A', 'S'];
function frSquadron(d) {
  const filled = d.squadron.filter(p => !p.empty), opts = (skip) => d.squadron.filter(p => p.i !== skip && p.unlocked)
    .map(p => `<option value="${p.i}">${t('fr.pilot', { n: p.i + 1 })}${p.empty ? ' — ' + rawT('fr.empty') : ' — ' + rawT('ov.race.' + p.race)}</option>`).join('');
  const grade = g => frBar(esc(g.label), esc(g.grade.text), (11 - g.grade.n) * 10, rawT('fr.grade_tip', { n: g.grade.n }), g.cls || '');
  const card = p => {
    const imp = `<button class="btn small" data-sqimp="${p.i}" title="${esc(rawT('fr.sq_import_tip'))}">${t('fr.sq_import')}</button>`;
    if (p.empty) return `<div class="card frg frpilot empty"><div class="frgh"><span class="ovemo">—</span><div><b>${t('fr.pilot', { n: p.i + 1 })}</b>
      <div class="muted small">${p.unlocked ? t('fr.empty') : t('fr.locked')}</div></div></div>${p.unlocked ? `<div class="row frpops">${imp}</div>` : ''}</div>`;
    const sh = p.sheet;
    const rows = sh ? [...sh.skills.map(x => ({ label: x.text, grade: x.grade })), { label: sh.virtue.text, grade: sh.virtue.grade, cls: 'good' },
      { label: sh.quirk.text, grade: sh.quirk.grade, cls: 'quirk' }].map(grade).join('') : '';
    return `<div class="card frg frpilot"><div class="frgh">${frIco(FR_RACEICON[p.race])}<div>
        <b>${t('fr.pilot', { n: p.i + 1 })}</b> ${frCls(RANKS[p.rank] || p.rank)}
        <div class="muted small">${frRace(p.race)}</div></div><div class="frshipbox" title="${esc(tt('term.shiptype.' + p.ship_type))}">${frShip(p.ship_type)}</div></div>
      ${sh ? `<div class="frsheet">${rows}</div><div class="small">${esc(sh.kills_label)}: <b>${fmtN(sh.kills)}</b></div>
        <div class="muted small">${t('fr.ship_note')}: ${esc(sh.ship_note)}</div>` : ''}
      <div class="row frpops">
        <select data-sqto="${p.i}" aria-label="${esc(rawT('fr.sq_target'))}">${opts(p.i)}</select>
        <button class="btn small" data-sq="sq_swap" data-sqi="${p.i}" title="${esc(rawT('fr.sq_swap_tip'))}">${t('fr.sq_swap')}</button>
        <button class="btn small" data-sq="sq_copy" data-sqi="${p.i}" title="${esc(rawT('fr.sq_copy_tip'))}">${t('fr.sq_copy')}</button>
        <button class="btn small danger" data-sq="sq_dismiss" data-sqi="${p.i}" title="${esc(rawT('fr.sq_dismiss_tip'))}">${t('fr.sq_dismiss')}</button>${imp}</div></div>`;
  };
  return `<p class="muted">${t('fr.sq_help2', { n: filled.length })}</p><div class="frlist">${d.squadron.map(card).join('')}</div>
    <p class="muted small">${t('fr.sq_note')}</p>`;
}
/* traer un piloto de otra partida (otro slot, una importada o un slot de Xbox) tal como el juego lo guardó */
function sqImportDialog(to) {
  const imp = S.sess.imported, here = imp ? null : S.sess.slot;
  const srcs = [
    ...(S.slots || []).filter(s => s.files && s.slot !== here).map(s => [{ kind: 'steam', slot: s.slot }, `Steam · ${t('common.slot')} ${s.slot} · ${slotName(s)}`]),
    ...((S.imported || {}).items || []).filter(i => !i.error && !(imp && imp.id === i.id)).map(i => [{ kind: 'imported', id: i.id }, `📥 ${i.label || i.id}`]),
    ...((S.xbox || {}).accounts || []).flatMap(a => (a.slots || []).filter(d => !(imp && imp.native && (imp.xbox || {}).root === a.root && imp.slot === d.slot))
      .map(d => [{ kind: 'xbox', root: a.root, slot: d.slot }, `Xbox · ${t('common.slot')} ${d.slot} · ${(newest(d) || {}).name || rawT('common.unnamed')}`]))];
  if (!srcs.length) return toast(rawT('fr.sq_import_nosrc'), true);
  showModal(t('fr.sq_import_title', { n: to + 1 }), `<p>${t('fr.sq_import_ask', { n: to + 1 })}</p>
    <label>${t('fr.sq_import_src')} <select id="sqi-src">${srcs.map(([v, l], n) => `<option value="${n}">${esc(l)}</option>`).join('')}</select></label>
    <div id="sqi-list"></div><p class="muted small">${t('fr.sq_import_note')}</p>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('fr.sq_import_load'), primary: true, onClick: async () => {
      const src = srcs[+$('#sqi-src').value][0], box = $('#sqi-list');
      box.innerHTML = `<p class="muted">${t('common.working')}</p>`;
      let r; try { r = await api('/api/squadron/pilots', { src }); } catch (e) { box.innerHTML = `<p class="msg block"><span>${errText(e)}</span></p>`; return; }
      const ps = r.pilots.filter(p => !p.empty);
      box.innerHTML = ps.length ? `<div class="stack">${ps.map((p, n) => `<label class="chk"><input type="radio" name="sqi-p" value="${p.i}" ${n ? '' : 'checked'}>
        ${t('fr.pilot', { n: p.i + 1 })} · ${frRace(p.race)} · ${esc(RANKS[p.rank] || p.rank)} · ${tt('term.shiptype.' + p.ship_type)}</label>`).join('')}</div>` : `<p class="muted">${t('fr.sq_import_empty')}</p>`;
      $('#modal-actions').innerHTML = '';
      const add = (label, cls, fn) => { const b = document.createElement('button'); b.className = 'btn ' + cls; b.textContent = label; b.onclick = fn; $('#modal-actions').appendChild(b); };
      add(rawT('common.cancel'), '', closeModal);
      if (ps.length) add(rawT('common.preview'), 'primary', () => previewAndApply('fl', { op: 'sq_import', src, to,
        i: +(document.querySelector('[name=sqi-p]:checked') || {}).value }, reloadSession));
    } }]);
}
const frStatBars = (real, max) => ['damage', 'shield', 'hyperdrive', 'agile'].filter(k => real[k] != null)
  .map(k => frBar(`${STAT_ICON[k]} ${t('real.' + k)}`, (+real[k]).toFixed(1), 100 * real[k] / Math.max(1, max[k] || real[k]), rawT('fr.bar_rel'))).join('');
function frArchive(d) {
  const used = d.archive.filter(a => !a.empty), max = {};
  used.forEach(a => Object.entries(a.real || {}).forEach(([k, v]) => { max[k] = Math.max(max[k] || 0, v); }));
  const ships = (newest(S.sess).ships || []).filter(x => x.model && x.type !== 'corvette');
  const others = (newest(S.sess).ships || []).filter(x => x.model);
  const storeBox = `<div class="card frstore"><h3>${t('fr.ar_store')}</h3>
    <div class="row wrap"><label>${t('fr.ar_which')} <select id="ar-ship">${ships.map(x => `<option value="${x.index}">${esc(x.name || tt('term.shiptype.' + x.type))} (${tt('term.shiptype.' + x.type)})</option>`).join('')}</select></label>
      <label>${t('fr.ar_cargo')} <select id="ar-cargo"><option value="lose">${t('fr.ar_cargo_lose')}</option>${others.map(x => `<option value="${x.index}">${t('fr.ar_cargo_to', { name: esc(x.name || tt('term.shiptype.' + x.type)) })}</option>`).join('')}</select></label>
      <button class="btn small primary" id="ar-store" ${ships.length > 1 && used.length < d.archive.length ? '' : 'disabled'}>${t('fr.ar_store_btn')}</button></div>
    <p class="muted small">${t('fr.ar_rules')}</p></div>`;
  return `<p class="muted">${t('fr.ar_help', { n: used.length, max: d.archive.length })}</p>${storeBox}
    ${used.length ? `<div class="frlist">${used.map(a => `<div class="card frg"><div class="frgh"><div class="frshipbox">${frShip(a.type)}</div><div>
      <b>${esc(a.name || t('fr.unnamed'))}</b> ${frCls(a.cls)}
      <div class="muted small">${t('fr.slot', { n: a.i + 1 })} · ${tt('term.shiptype.' + a.type)} · ${t('fr.tech_n', { n: a.tech })}</div></div></div>
      ${Object.keys(a.real || {}).length ? `<div class="frsheet">${frStatBars(a.real, max)}</div>` : `<p class="muted small">${t('fr.ar_nostats')}</p>`}
      <div class="row"><button class="btn small" data-artake="${a.i}">${t('fr.ar_take')}</button></div></div>`).join('')}</div>`
      : `<p class="msg info"><span>${t('fr.ar_empty')}</span></p>`}`;
}
const FR_STATKEY = { Combat: 'combat', Exploration: 'exploration', Mining: 'mining', Diplomacy: 'diplomacy', FuelBurnRate: 'fuel_burn',
  FuelCapacity: 'fuel_capacity', Speed: 'speed', ExtraLoot: 'extra_loot', Repair: 'repair', Invulnerable: 'invulnerable', Stealth: 'stealth' };
const FR_STATS = ['combat', 'exploration', 'mining', 'diplomacy', 'speed', 'fuel_burn'];
/* anillo de desempeño (opción C): % de eventos con éxito en el centro; verde ≥80, naranja 50–79, rojo <50 */
function frRing(ok, bad) {
  const tot = ok + bad, pct = tot ? Math.round(100 * ok / tot) : null, r = 15, C = 2 * Math.PI * r;
  const col = pct == null ? '#5a6478' : pct >= 80 ? '#2ecc71' : pct >= 50 ? '#ff9f1a' : '#ff1f3d';
  const good = tot ? C * ok / tot : 0;
  return `<svg class="frring" viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="${r}" fill="none" stroke="${tot ? '#ff1f3d' : '#2a3247'}" stroke-width="5"/>
    ${tot ? `<circle cx="20" cy="20" r="${r}" fill="none" stroke="${col}" stroke-width="5" stroke-dasharray="${good} ${C}" transform="rotate(-90 20 20)" stroke-linecap="${good >= C - 0.01 ? 'butt' : 'round'}"/>` : ''}
    <text x="20" y="24" text-anchor="middle" font-size="11" font-weight="700" fill="${col}">${pct == null ? '—' : pct}</text></svg>`;
}
function frFrigates(d) {
  const max = {};
  d.frigates.forEach(g => FR_STATS.forEach(s => { max[s] = Math.max(max[s] || 0, Math.abs(g.stats[s] || 0)); }));
  return `<p class="muted">${t('fr.fg_help')}</p><div class="frlist">${d.frigates.map(g => {
    const tot = g.ok + g.failed, rate = tot ? Math.round(100 * g.ok / tot) : null;
    const stats = FR_STATS.map(s => frBar(t('fr.stat.' + s), g.stats[s] ?? '—', 100 * Math.abs(g.stats[s] || 0) / Math.max(1, max[s]), rawT('fr.bar_rel'))).join('');
    const traits = g.traits.map(x => `<span class="pill ${x.bad ? 'red' : x.primary ? 'orange' : 'green'}" title="${esc(x.stat ? rawT('fr.trait_tip', { stat: rawT('fr.stat.' + (FR_STATKEY[x.stat] || x.stat)), s: rawT('fr.str.' + x.strength) }) : x.id)}">${esc(x.name)}</span>`).join(' ');
    const tip = rawT('fr.ring_tip', { ok: g.ok, bad: g.failed, rate: rate ?? '—', e: g.expeditions, dmg: g.damaged_times });
    // la especialidad va como ícono (con su nombre al pasar el mouse); el nombre se puede cambiar con ✎
    return `<div class="card frg"><div class="frgh"><span title="${esc(rawT('fr.fclass.' + g.cls))}">${frIco(FR_CLASSICON[g.cls] || 'frigate')}</span><div class="frgname">
      <b>${esc(g.name || t('fr.frigate', { n: g.i + 1 }))}</b> ${frCls(g.grade)}
      <button class="pencil" data-fgrename="${g.i}" title="${esc(rawT('fr.fg_rename'))}" aria-label="${esc(rawT('fr.fg_rename'))}">✎</button>
      <div class="renamebar" data-fgrenamebar="${g.i}" hidden><input maxlength="42" value="${esc(g.name || '')}" placeholder="${esc(rawT('fr.fg_rename_ph'))}">
        <button class="btn small primary" data-fgrenameok="${g.i}">${t('inv.rename_ok')}</button><button class="btn small" data-fgrenamecancel="${g.i}">${t('common.cancel')}</button></div>
      <div class="muted small">#${g.i + 1} · ${frIco(FR_RACEICON[FR_FRIGATE_RACE[g.race]], 'frsi')} ${t('fr.frace.' + g.race)}
      ${g.expedition != null ? ` · <span class="pill blue">${t('fr.on_exp', { n: g.expedition + 1 })}</span>` : ''}</div></div>
      <span class="frringbox" title="${esc(tip)}">${frRing(g.ok, g.failed)}</span></div>
      <div class="frsheet">${stats}</div>
      <div class="small">${traits}</div></div>`;
  }).join('')}</div>`;
}
function frExpeditions(d) {
  if (!d.expeditions.length) return `<p class="msg info"><span>${t('fr.ex_none')}</span></p>`;
  const name = i => { const g = d.frigates[i]; return g ? esc(g.name || t('fr.frigate', { n: i + 1 })) : '?'; };
  // cada fragata: ícono de su especialidad y su número; nombre, clase y estado al pasar el mouse
  const badge = (e, i) => { const g = d.frigates[i] || {}, st = e.destroyed.includes(i) ? 'red' : e.damaged.includes(i) ? 'warn' : '';
    const tip = `${name(i)} · ${rawT('fr.fclass.' + g.cls)} ${g.grade || ''}${st ? ' · ' + rawT(st === 'red' ? 'fr.fg_destroyed' : 'fr.fg_damaged') : ''}`;
    return `<span class="frfg ${st}" title="${esc(tip)}">${frIco(FR_CLASSICON[g.cls] || 'frigate', 'frsi')}<b>${i + 1}</b>${g.grade ? frCls(g.grade) : ''}</span>`; };
  const ev = x => !x.done ? `<span class="frev wait" title="${esc(rawT('fr.ev_wait'))}">•</span>`
    : `<span class="frev ${x.ok ? 'ok' : 'bad'}" title="${esc(rawT(x.ok ? 'fr.ev_ok' : 'fr.ev_bad', { k: rawT('fr.evk.' + x.id.replace(/_\d+$/, '')) }) + (x.intervention ? '\n' + rawT('fr.ev_int') : '') + (x.reward ? '\n' + x.reward : ''))}">${x.ok ? '✔' : '✖'}</span>`;
  return `<p class="muted">${t('fr.ex_help')}</p><div class="frxgrid">${d.expeditions.map(e => {
    const pct = e.events ? Math.round(100 * Math.min(e.next || 0, e.events) / e.events) : 0;
    return `<div class="card frx"><div class="frgh">${frIco(FR_CLASSICON[e.cat] || 'room_fleet')}<div>
      <b>${esc(e.name || t('fr.expedition', { n: e.i + 1 }))}</b>
      <div class="muted small">${t('fr.fclass.' + e.cat)} · ${t('fr.dur.' + e.dur)} · ${t('fr.ex_start', { when: fmtDate(e.start) })}${e.pause ? ' · ' + t('fr.paused') : ''}</div></div></div>
      <div class="frbar"><i style="width:${pct}%"></i></div>
      <div class="small">${t('fr.ex_events', { n: Math.min(e.next || 0, e.events), total: e.events, ok: e.ok, bad: e.failed })}</div>
      <div class="frevs">${(e.log || []).map(ev).join('')}</div>
      <div class="small">${t('fr.ex_frigates')}:</div><div class="frfgs">${e.frigates.map(i => badge(e, i)).join('')}</div>
      ${e.powerups.length ? `<div class="small">${t('fr.ex_powerups')}: ${e.powerups.map(p => esc(itemName(p))).join(', ')}</div>` : ''}</div>`;
  }).join('')}</div><p class="muted small">${t('fr.ex_note')}</p>`;
}
/* personal: como Misiones (nombre del juego o el id cuando no tiene, etapa guardada, desenlaces juntos) */
function frStaff(d) {
  if (!d.staff.length) return `<p class="msg info"><span>${t('fr.st_none')}</span></p>`;
  return `<div class="frlist wide">${d.staff.map(s => {
    const rows = s.missions.map((m, i) => ({ ...m, i, progress: m.step, state: m.state }));
    const open = rows.filter(m => m.state === 'stage' && !m.loop);
    const grouped = misGrouped(rows);
    const body = grouped.map(m => m.head ? `<tr class="mgroup"><td colspan="2"><b>${esc(m.head)}</b> <span class="muted small">· ${t('mis.same_title', { n: m.n })}</span></td></tr>`
      : `<tr class="${m.part ? 'msub' : ''}"><td><div class="mname">${m.part ? `<span class="muted">↳ ${t('mis.part', { k: m.part, n: m.parts })}</span>` : m.title ? esc(m.title) : `<code class="mid">${esc(m.id)}</code>`}</div>${m.title ? `<div class="muted small">${m.sub ? esc(m.sub) + ' · ' : ''}<code>${esc(m.id)}</code></div>` : ''}</td>
        <td>${m.loop ? `<span class="pill green">${t('fr.st_loop')}</span>` : misStateText(m)}</td></tr>`).join('');
    return `<div class="card frg"><div class="frgh">${frIco(FR_STAFFICON[s.role])}<div><b>${t('fr.role.' + s.role)}</b>
      <div class="muted small">${frIco(FR_RACEICON[s.race], 'frsi')} ${frRace(s.race)} · ${t('fr.st_open', { n: open.length, total: s.missions.length })}</div></div></div>
      ${s.missions.length ? `<div class="mistable"><table><tbody>${body}</tbody></table></div>` : `<p class="muted small">${t('fr.st_nomis')}</p>`}</div>`;
  }).join('')}</div>`;
}
/* refinadores: inactivo / trabajando / terminado, con lo que tienen dentro (comprobado en el juego, 29/nov) */
const FR_RSTATE = { idle: ['⏸', 'gray'], working: ['⚙', 'orange'], done: ['✔', 'green'] };
const frItem = x => `<span class="fritem" title="${esc(itemName(x.id))} ×${fmtN(x.amount)}">${itemIcon(x.id, x.id, `<b class="qty">${fmtN(x.amount)}</b>`)}</span>`;
function frRefiners(d) {
  if (!d.refiners.length) return `<p class="msg info"><span>${t('fr.rf_none')}</span></p>`;
  return `<p class="muted">${t('fr.rf_help')}</p><div class="frlist">${d.refiners.map(r => {
    const [ic, col] = FR_RSTATE[r.state];
    return `<div class="card frg frref ${r.state}"><div class="frgh"><span class="frstate ${col}" title="${esc(rawT('fr.rf_' + r.state))}">${ic}</span><div>
      <b>${t('fr.rf_n', { n: r.n })}</b> <span class="pill ${col}">${t('fr.rf_' + r.state)}</span>
      ${r.last_done ? `<div class="muted small">${t('fr.rf_last', { when: fmtDate(r.last_done) })}</div>` : ''}</div></div>
      <div class="frrefrow"><div><span class="muted small">${t('fr.rf_in')}</span><div class="fritems">${r.input.length ? r.input.map(frItem).join('') : '<span class="muted">—</span>'}</div></div>
        <span class="frarrow">→</span><div><span class="muted small">${t('fr.rf_out')}</span><div class="fritems">${r.output ? frItem(r.output) : '<span class="muted">—</span>'}</div></div></div></div>`;
  }).join('')}</div>`;
}
function frExtractor(d) {
  const e = d.extractor;
  if (!e) return `<p class="msg info"><span>${t('fr.ex2_none')}</span></p>`;
  return `<p class="muted">${t('fr.ex2_help')}</p><div class="card frg">${e.items.map(x => frBar(`${itemIcon(x.id, x.id)} ${esc(itemName(x.id))}`,
      `${fmtN(x.amount)} / ${fmtN(x.max)}`, 100 * x.amount / Math.max(1, x.max), '', x.amount > 0 ? 'good' : 'off')).join('')}
    ${e.updated ? `<p class="muted small">${t('fr.ex2_updated', { when: fmtDate(e.updated) })}</p>` : ''}${frExtractorEstimate(e)}</div>
    <p class="muted small">${t('fr.ex2_note')}</p>`;
}
/* estimación: los datos del juego dicen que cada casilla llega de 0 a 350 en 79200 s (22 h); la que se llena es la
   del tipo de estrella del sistema actual, que la partida no guarda, así que se estima el aumento sin decir cuál */
const EXTRACTOR_FILL_S = 79200;
function frExtractorEstimate(e) {
  if (!e.updated) return '';
  const max = (e.items[0] || {}).max || 350, hours = Math.max(0, (Date.now() / 1000 - e.updated) / 3600);
  const gain = Math.min(max, Math.round(hours * 3600 * max / EXTRACTOR_FILL_S)), rate = Math.round(max * 3600 / EXTRACTOR_FILL_S * 10) / 10;
  return `<p class="msg info small"><span>${t('fr.ex2_est', { rate: fmtN(rate), h: fmtN(Math.round(hours * 10) / 10), gain: fmtN(gain), max: fmtN(max) })}</span></p>`;
}
async function viewSettlements() {
  const key = `${S.sess.slot}:${S.sess.changes.length}:${S.sess.dirty}`;
  if (!S.set || S.set.key !== key) {
    if (!S.set) $('#main').innerHTML = `<h1>${t('set.title')}</h1><p class="muted">${t('inv.loading')}</p>`;
    let data;
    try { data = await api('/api/session/settlements', null, { quiet: true }); }
    catch (e) { $('#main').innerHTML = `<p class="msg block"><span>${esc(errText(e))}</span></p>`; return; }
    S.set = { key, data, sel: {} };
    if (S.view !== 'settlements') return;
  }
  const d = S.set.data, main = $('#main'), top = main.scrollTop;
  let body;
  if (!d.available) body = `<p class="msg warn"><span>${t('set.no_data')}</span></p>`;
  else if (!d.owner_found) body = `<p class="msg warn"><span>${t('set.no_owner')}</span></p>`;
  else if (!d.settlements.length) body = `<p class="msg info"><span>${t('set.none')}</span></p>`;
  else body = readyPanel(d.settlements) + d.settlements.map(setCard).join('');
  main.innerHTML = `<h1>${t('set.title')}</h1><p class="help">${t('set.help')}</p>${body}${d.available ? setRoute(d.route) : ''}`;
  main.scrollTop = top;
  setBind();
  document.querySelectorAll('.lot.teach').forEach(el => { const go = () => teachLot(el.dataset.lotuid, +el.dataset.lot);
    el.onclick = go; el.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } }; });
  document.querySelectorAll('[data-teachname]').forEach(b => b.onclick = () => teachLot(b.dataset.lotuid, +b.dataset.teachname));
  document.querySelectorAll('[data-gotoset]').forEach(a => a.onclick = e => { e.preventDefault();
    const el = document.querySelector(`.setcard[data-uid="${a.dataset.gotoset}"]`); el && el.scrollIntoView({ behavior: 'smooth', block: 'start' }); });
}
/* listo para recoger: mejoras y etapas cuyo temporizador del juego ya terminó, en todos los asentamientos */
function readyPanel(list) {
  const rows = [];
  list.forEach(st => (st.lots || []).forEach(l => {
    const name = lotName(l);
    if (l.built && l.up && (l.ready || lotTimerDone(l))) rows.push([st, l, rawT('ready.upgrade', { lot: l.i + 1, name, to: l.up })]);
    else if (l.building && l.stage_running && lotTimerDone(l)) rows.push([st, l, rawT('ready.stage', { lot: l.i + 1, name })]);
  }));
  const soon = [];
  list.forEach(st => (st.lots || []).forEach(l => { if (l.ends && !lotTimerDone(l) && ((l.up && !l.ready) || l.stage_running)) soon.push([st, l]); }));
  soon.sort((a, b) => a[1].ends - b[1].ends);
  return `<div class="card readyp"><h2>✔ ${t('ready.title')}</h2>
    ${rows.length ? `<ul class="readyl">${rows.map(([st, l, txt]) => `<li><a href="#" data-gotoset="${esc(st.uid)}"><b>${esc(st.name)}</b></a> · ${esc(txt)}</li>`).join('')}</ul>`
      : `<p class="muted small">${t('ready.none')}</p>`}
    ${soon.length ? `<p class="muted small">${t('ready.next')}</p><ul class="readyl soon">${soon.slice(0, 6).map(([st, l]) => `<li><a href="#" data-gotoset="${esc(st.uid)}">${esc(st.name)}</a> · ${esc(rawT('lot.n', { n: l.i + 1 }))} · ${esc(lotName(l))} · ${esc(rawT('lot.ends', { when: fmtDate(l.ends) }))}</li>`).join('')}</ul>` : ''}
    <p class="muted small">${t('ready.note')}</p></div>`;
}
/* el jugador dice qué edificio hay en un lote (cuando el juego aún no lo nombró): así se calcula cuándo termina */
/* nombre de un lote: el que el juego le da (calculado con la semilla del asentamiento) o el que eligió el jugador; si no, el tipo */
const lotName = l => {        // a type with a single name in the game (fishing pond…) needs no teaching
  const only = l.type && ((S.set && S.set.data.names) || {})[l.type], tl = { en: 1, es: 2, ru: 3 }[S.state && S.state.settings.term_lang] || 1;
  return l.name || (only && only.length === 1 ? only[0][tl] : l.type ? rawT('bld.' + l.type) : rawT('lot.unknown_type')); };
function teachLot(uid, lot) {
  const types = (S.set.data.types || []).slice().sort((a, b) => rawT('bld.' + a).localeCompare(rawT('bld.' + b)));
  const st = S.set.data.settlements.find(x => x.uid === uid), l = st && st.lots[lot];
  const names = S.set.data.names || {};
  const opts = ty => `<option value="">${t('lot.teach_name_any')}</option>` + (names[ty] || []).map(([id, txt, up]) =>
    `<option value="${esc(id)}" ${l && l.name_id === id ? 'selected' : ''}>${esc(txt)}${up ? ' ' + esc(rawT('lot.teach_upgraded')) : ''}</option>`).join('');
  showModal(t('lot.teach_title', { n: lot + 1 }), `<p>${t('lot.teach_ask')}</p>
    <label>${t('lot.teach_type')} <select id="lt-type"><option value="">${t('lot.teach_unknown')}</option>${types.map(x => `<option value="${esc(x)}" ${l && l.type === x ? 'selected' : ''}>${esc(rawT('bld.' + x))}</option>`).join('')}</select></label>
    <label id="lt-namebox">${t('lot.teach_name')} <select id="lt-name"></select></label>
    <p class="muted small">${t('lot.teach_note')}</p><p class="muted small">${t('lot.teach_name_note')}</p>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('lot.teach_ok'), primary: true, onClick: async () => {
      try { await api('/api/settlement/lot_type', { uid, lot, type: $('#lt-type').value || null, name: $('#lt-name').value || null }); } catch (e) { return toast(errText(e), true); }
      closeModal(); S.set = null; viewSettlements(); } }]);
  const sync = () => { const ty = $('#lt-type').value; $('#lt-name').innerHTML = opts(ty); $('#lt-namebox').hidden = !(names[ty] || []).length; };
  $('#lt-type').onchange = sync; sync();
}
function setStat(x) {
  const pct = Math.round(x.norm * 100), cls = x.state === 'bad' ? 'bad' : x.state === 'good' ? 'good' : 'mid';
  const val = x.key === 'Debt' ? t('set.units', { n: fmtN(x.v) }) : fmtN(x.v);
  return `<div class="sstat"><span>${t('set.stat.' + x.key)}</span><span class="bar ${cls}" title="${esc(rawT('set.bar_tip', { min: fmtN(x.min), max: fmtN(x.max) }))}"><i style="width:${Math.max(2, pct)}%"></i></span>
    <b>${val}</b><span class="pill ${cls === 'bad' ? 'red' : cls === 'good' ? 'green' : 'gray'} small">${t('set.state.' + x.state)}</span></div>`;
}
function setPerkFx(fx) {
  return fx.map(([stat, strength, lo, hi]) => {
    const good = strength.startsWith('Positive'), range = lo == null ? '' : ` ${fmtSigned(lo)}…${fmtSigned(hi)}`;
    return `<span class="fx ${good ? 'pos' : 'neg'}">${good ? '▲' : '▼'} ${t('set.stat.' + stat)}${range}</span>`;
  }).join(' ');
}
/* los 48 lotes del asentamiento: edificio presente, mejora en curso (engranaje dorado) o aún no activado */
const LOT_ICON = { Settlement_Hub: '🏛', Settlement_LandingZone: '🛬', Settlement_Bar: '🍸', Settlement_Tower: '🗼', Settlement_Market: '🏪',
  Settlement_Small: '🏠', Settlement_SmallIndustrial: '🛠', Settlement_Medium: '🏘', Settlement_Large: '🏬', Settlement_Monument: '🗿',
  Settlement_SheriffsOffice: '🛡', Settlement_Double: '🏢', Settlement_Farm: '🌾', Settlement_Factory: '🏭', Settlement_Clump: '🏚',
  Settlement_Hub_Builders: '🛸', Settlement_Builders_RoboArm: '🦾' };
/* insignia de clase al estilo del juego: escudo del color de la clase con la letra y una corona de laurel */
const CLASS_FILL = { C: ['#6fdc8c', '#1f8a4c'], B: ['#6cbcff', '#1d5cb0'], A: ['#c99bff', '#6232b5'], S: ['#ffd25a', '#d77d06'] };
function classBadge(c, extra = '') {
  const [a, b] = CLASS_FILL[c] || CLASS_FILL.C, id = 'cb' + c;
  return `<svg class="clsbadge ${extra}" viewBox="24 7 52 82" aria-label="${c}"><defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs>
    <path d="M27 10 H73 V50 Q73 73 50 86 Q27 73 27 50 Z" fill="url(#${id})" stroke="#fff" stroke-opacity=".55" stroke-width="2.5"/>
    <text x="50" y="62" text-anchor="middle" font-family="Bahnschrift,'Segoe UI',sans-serif" font-weight="800" font-size="40"
      fill="#fff" stroke="rgba(0,0,0,.45)" stroke-width="2" paint-order="stroke">${c}</text></svg>`;
}

/* el temporizador del juego para la etapa o la mejora ya terminó (según la duración de ese tipo de edificio) */
const lotTimerDone = l => !!(l.ends && Date.now() / 1000 >= l.ends);
const lotEnds = l => l.ends ? ' · ' + rawT('lot.ends', { when: fmtDate(l.ends) }) : '';
/* advisor plan: the next class upgrades of the lots Olympian knows, in order (debt first, then happiness) */
function planHtml(st) {
  const P = st.plan;
  if (!P) return '';
  const secs = v => { const h = Math.floor(v / 3600), m = Math.round((v % 3600) / 60); return h ? (m ? `${h} h ${m} min` : `${h} h`) : `${m} min`; };
  const fx = d => Object.entries(d).filter(([k]) => k !== 'MaxPopulation').map(([k, [a, b]]) => {
    const mid = (a + b) / 2, up = (k === 'Upkeep' || k === 'Sentinels') ? mid < 0 : mid > 0;
    const v = a === b ? fmtN(a) : `${fmtN(a)}–${fmtN(b)}`;
    return `<span class="${up ? 'good' : 'bad'}">${mid > 0 ? '+' : ''}${v} ${rawT('set.stat.' + k)}</span>`; }).join(' · ');
  const nm = x => { const l = (st.lots || [])[x.lot] || { type: x.type };    // the game's full name once taught
    return l.name || lotName(l) !== rawT('bld.' + l.type) ? esc(lotName(l)) : `${esc(lotName(l))} <button class="ibtn pencil" data-teachname="${x.lot}" data-lotuid="${esc(st.uid)}" title="${esc(rawT('lot.teach_name_tip'))}">✎</button>`; };
  const rows = P.steps.map((x, n) => `<li><b>${n + 1}.</b> ${esc(rawT('lot.n', { n: x.lot + 1 }))} · ${nm(x)}:
      ${classBadge(x.from, 'mini')} → ${classBadge(x.to, 'mini')}
      <div class="small">${fx(x.fx)}</div>
      <div class="muted small">${x.cost ? `${t('plan.needs')} ${fmtN(x.cost.n)} × ${esc(itemName(x.cost.id, x.cost.id))} · ` : ''}${t('plan.takes', { t: secs(x.secs) })}${P.phase === 'debt' ? ` · ${t('plan.net', { n: fmtN(x.net) })}` : ''}</div></li>`).join('');
  return `<div class="setplan"><h3>${t('plan.title.' + P.phase)}</h3>
    <p class="muted small">${t('plan.how.' + P.phase)}</p>
    ${rows ? `<ol class="planlist">${rows}</ol>` : `<p class="small">${t(P.known ? 'plan.none' : 'plan.none_known')}</p>`}
    ${P.busy.length ? `<p class="muted small">${t('plan.busy', { lots: P.busy.map(i => i + 1).join(', ') })}</p>` : ''}
    <p class="msg info small"><span>🔬 ${t('plan.mapping', { known: P.known, built: P.built })}</span></p></div>`;
}
function lotGrid(st) {
  if (!st.lots) return '';
  const cells = st.lots.map(l => {
    const name = lotName(l);
    let tip, cls = 'lot', inner;
    if (l.built) {
      tip = `${rawT('lot.n', { n: l.i + 1 })} · ${name} · ${rawT('lot.class', { c: l.cls })}`;
      const done = l.ready || lotTimerDone(l);
      if (l.up) tip += l.ready ? ` · ${rawT('lot.ready', { to: l.up })}`
        : done ? ` · ${rawT('lot.timer_done', { to: l.up })}`
        : ` · ${rawT('lot.in_progress', { to: l.up })}${l.since ? ' ' + rawT('lot.since', { when: fmtDate(l.since) }) : ''}${lotEnds(l)}`;
      cls += ' on' + (l.up ? (done ? ' ready' : ' up') : '') + (l.type ? '' : ' unk');
      inner = `<span class="li">${LOT_ICON[l.type] || '🏢'}</span><span class="lc">${classBadge(l.cls)}</span>${l.up ? (done ? '<span class="rdy">✔</span>' : '<span class="cog">⚙</span>') : ''}`;
    } else if (l.building) {
      const done = l.stage_running && lotTimerDone(l);
      tip = `${rawT('lot.n', { n: l.i + 1 })} · ${name} · ${rawT('lot.building')}${done ? ' · ' + rawT('lot.stage_done') : l.stage_running ? (l.since ? ' ' + rawT('lot.since', { when: fmtDate(l.since) }) : '') + lotEnds(l) : ' · ' + rawT('lot.next_stage')}`;
      cls += ' on build' + (done ? ' ready' : ' up') + (l.type ? '' : ' unk');
      inner = `<span class="li">${LOT_ICON[l.type] || '🏗'}</span><span class="lc" title="${esc(rawT('lot.class_after'))}">${classBadge('C', 'pending')}</span>${done ? '<span class="rdy">✔</span>' : l.stage_running ? '<span class="cog">⚙</span>' : '<span class="nxt">▶</span>'}`;
    } else {
      tip = `${rawT('lot.n', { n: l.i + 1 })} · ${rawT('lot.not_active')}${l.offered && l.type ? ' · ' + rawT('lot.offered', { name }) : ''}`;
      cls += ' off'; inner = '<span class="li">⬚</span>';
    }
    const teachable = l.built || l.building;
    if (teachable) tip += '\n' + rawT(l.type ? 'lot.teach_change' : 'lot.teach_hint');
    return `<div class="${cls}${teachable ? ' teach' : ''}" title="${esc(tip)}" ${teachable ? `data-lotuid="${esc(st.uid)}" data-lot="${l.i}" tabindex="0" role="button"` : ''}>${inner}</div>`;
  }).join('');
  const n = st.lots.filter(l => l.built).length, rdy = st.lots.filter(l => l.ready || lotTimerDone(l)).length, up = st.lots.filter(l => (l.up && !l.ready) || l.building).length - st.lots.filter(l => !l.ready && lotTimerDone(l)).length, known = st.lots.filter(l => l.built && l.type).length;
  return `<div class="lotgrid">${cells}</div><p class="muted small">${t('lot.legend', { n, up, rdy, known })}</p>`;
}
/* la decisión pendiente: la solicitud con sus opciones, lo que hace cada una y cuál conviene (la que más ayuda
   a las estadísticas en mal estado). Si la partida no dice cuál es, se muestran las posibles de ese tipo */
function judgementHtml(p) {
  if (!p.cases || !p.cases.length) return '';
  const one = c => `<div class="jcase"><b>${esc(c.title)}</b>${c.question ? `<div>${esc(c.question)}</div>` : ''}${c.text ? `<div class="muted small">${esc(c.text)}</div>` : ''}
    <ul class="jopts">${c.options.map((o, n) => `<li class="${c.best === n ? 'best' : ''}"><b>${esc(o.text)}</b>${c.best === n ? ` <span class="pill green small" title="${esc(rawT('set.j_best_tip'))}">★ ${t('set.j_best')}</span>` : ''}
      <div class="small">${setPerkFx(o.fx)} ${o.perks.map(x => `<span class="fx ${x.neg ? 'neg' : 'pos'}" title="${esc(x.fx.length ? x.fx.map(f => rawT('set.stat.' + f[0])).join(', ') : '')}">${t(x.chance < 100 ? 'set.j_perk_chance' : 'set.j_perk', { name: esc(x.name), c: x.chance })}</span>`).join(' ')}
      ${o.reward ? `<span class="fx pos">${t('set.j_reward')}</span>` : ''}${o.policy ? `<span class="fx">${t('set.j_policy')}</span>` : ''}${o.chained ? `<span class="fx">${t('set.j_chained')}</span>` : ''}
      ${!o.fx.length && !o.perks.length && !o.reward && !o.policy && !o.chained ? `<span class="muted">${t('set.j_nothing')}</span>` : ''}</div></li>`).join('')}</ul></div>`;
  return p.exact ? one(p.cases[0])
    : `<details class="jmany"><summary>${t('set.j_maybe', { n: p.cases.length })}</summary>${p.cases.map(one).join('')}</details>`;
}
function setCard(st) {
  const sel = S.set.sel[st.uid] || new Set();
  const stats = st.stats.filter(x => SET_STATS.includes(x.key));
  const pend = st.pending ? `<div class="msg warn setpend"><span><b>${esc(st.pending.title || st.pending.type)}</b>
      ${st.pending.sub ? `<br>${esc(st.pending.sub)}` : ''}${st.pending.objective ? `<br><span class="muted small">${esc(st.pending.objective)}</span>` : ''}
      ${judgementHtml(st.pending)}
      <br><span class="small">${t('set.pending_help')}</span>
      <br><button class="btn small" data-skip="${esc(st.uid)}">${t('set.skip')}</button></span></div>`
    : `<p class="muted small">${t('set.no_pending')}</p>`;
  const build = st.building ? `<p class="small">🏗 ${t('set.building', { name: esc(st.building.name || st.building.cls) })}</p>` : '';
  const prod = st.production.length ? `<ul class="setprod">${st.production.map(p => `<li><span class="gico">${itemIcon(p.id, p.id)}</span>
      <span>${esc(itemName(p.id, p.id))}</span><span class="muted small">${t('set.cap', { n: fmtN(p.cap || 0) })}</span></li>`).join('')}</ul>
      <p class="muted small">${t('set.prod_note')}</p>` : `<p class="muted small">${t('set.no_prod')}</p>`;
  const perks = st.perks.map(p => `<tr class="${sel.has(p.i) ? 'sel' : ''}" data-perk="${p.i}">
      <td><input type="checkbox" ${sel.has(p.i) ? 'checked' : ''}></td>
      <td><div>${p.name ? esc(p.name) : `<span class="muted">${t('set.perk_generated')}</span>`}</div>${p.desc ? `<div class="muted small">${esc(p.desc)}</div>` : ''}</td>
      <td><span class="pill ${p.neg ? 'red' : p.neg === false ? 'green' : 'gray'} small">${t(p.neg ? 'set.neg' : p.neg === false ? 'set.pos' : 'set.unknown')}</span>
        <span class="muted small">${t('set.kind.' + p.kind)}</span></td><td class="small">${setPerkFx(p.fx)}</td></tr>`).join('');
  const adv = st.advice.map(a => `<li class="${a.level}">${t('adv.' + a.code.slice(4), shapeParams({ ...a.p,
    ...(a.p.debt != null ? { debt: fmtN(a.p.debt) } : {}), ...(a.p.prod != null ? { prod: fmtN(a.p.prod) } : {}),
    ...(a.p.cost != null ? { cost: fmtN(a.p.cost) } : {}), ...(a.p.v != null ? { v: fmtN(a.p.v) } : {}),
    ...(a.p.max != null ? { max: fmtN(a.p.max) } : {}) }))}</li>`).join('');
  return `<div class="card setcard" data-uid="${esc(st.uid)}">
    <div class="row between sethead"><span class="ttl"><b>${esc(st.name || t('set.unnamed'))}</b>
        <button class="pencil" data-setrename="${esc(st.uid)}" title="${esc(rawT('set.rename'))}" aria-label="${esc(rawT('set.rename'))}">✎</button></span>
      <span class="row small"><span class="pill blue">${t('set.race.' + st.race)}</span>
        <span>${t('set.population', { n: st.population ?? '—', max: S.set.data.max_population ?? '—' })}</span>
        ${st.claimed ? `<span class="muted">${t('set.claimed', { when: fmtDate(st.claimed) })}</span>` : ''}
        ${st.judgements_settled != null ? `<span class="muted">${t('set.settled', { n: st.judgements_settled })}</span>` : ''}</span></div>
    <div class="renamebar" data-setrenamebar="${esc(st.uid)}" hidden><input maxlength="40" value="${esc(st.name)}">
      <button class="btn small primary" data-setrename-ok="${esc(st.uid)}">${t('inv.rename_ok')}</button><button class="btn small" data-setrename-cancel="${esc(st.uid)}">${t('common.cancel')}</button></div>
    <div class="setgrid">
      <div><h3>${t('set.stats')}</h3>${stats.map(setStat).join('')}<p class="muted small">${t('set.stats_note')}</p>
        <h3>${t('set.pending')}</h3>${pend}${build}<h3>${t('set.production')}</h3>${prod}</div>
      <div><h3>${t('lot.title')}</h3>${lotGrid(st)}<h3>${t('set.advisor')}</h3><ul class="advice">${adv}</ul>${planHtml(st)}</div>
    </div>
    <details class="setperks" ${sel.size ? 'open' : ''}><summary>${t('set.perks', { n: st.perks.length, max: S.set.data.max_perks ?? '—' })}</summary>
      <table><thead><tr><th></th><th>${t('set.perk')}</th><th>${t('set.perk_kind')}</th><th>${t('set.perk_fx')}</th></tr></thead><tbody>${perks}</tbody></table>
      <div class="row end"><span class="muted small">${t('set.perks_help')}</span>
        <button class="btn small danger" data-perkdel="${esc(st.uid)}" ${sel.size ? '' : 'disabled'}>${t('set.perks_remove', { n: sel.size })}</button></div></details>
  </div>`;
}
function setRoute(route) {
  const pill = r => r.state === 'stage' ? `<span class="pill blue" title="${esc(rawT('mis.stage_tip', { p: r.progress }))}">${t('mis.stage_saved', { p: r.progress })}</span>`
    : `<span class="pill ${r.state === 'end' ? 'green' : 'gray'}">${t('set.route.' + r.state)}</span>`;
  const step = o => o ? `<div class="small">${esc(o.main)}</div>` : '';
  return `<h2>${t('set.routes')}</h2><p class="help">${t('set.routes_help')}</p><div class="card"><table class="setroute"><tbody>
    ${route.map(r => `<tr><td><div>${esc(r.title)}${r.current ? ` <span class="pill orange small">${t('mis.f.current')}</span>` : ''}</div>
        <div class="muted small">${r.sub ? esc(r.sub) + ' · ' : ''}<code>${esc(r.id)}</code></div>
        ${r.reward ? `<div class="small">🎁 ${t('set.reward.' + r.reward)}</div>` : ''}</td>
      <td>${pill(r)}</td><td>${r.steps ? (r.steps.now ? `<div class="muted small">${t('mis.side_now')}</div>${step(r.steps.now)}` : '')
        + (r.steps.next ? `<div class="muted small">${t('mis.side_next')}</div>${step(r.steps.next)}` : '') : ''}</td></tr>`).join('')}
    </tbody></table><p class="muted small">${t('set.routes_note')}</p></div>`;
}
function setBind() {
  document.querySelectorAll('tr[data-perk]').forEach(tr => tr.onclick = () => {
    const uid = tr.closest('[data-uid]').dataset.uid, i = +tr.dataset.perk, set = (S.set.sel[uid] = S.set.sel[uid] || new Set());
    if (set.has(i)) set.delete(i); else set.add(i);
    tr.classList.toggle('sel', set.has(i)); tr.querySelector('input').checked = set.has(i);
    const b = document.querySelector(`[data-perkdel="${CSS.escape(uid)}"]`);
    b.disabled = !set.size; b.textContent = rawT('set.perks_remove', { n: set.size });
  });
  document.querySelectorAll('[data-perkdel]').forEach(b => b.onclick = () => {
    const uid = b.dataset.perkdel, st = S.set.data.settlements.find(x => x.uid === uid), sel = [...(S.set.sel[uid] || [])].sort((a, c) => a - c);
    if (!sel.length) return;
    previewAndApply('settle', { op: 'perk_remove', uid, perks: sel, ids: sel.map(i => st.perks[i].id) }, reloadSession);
  });
  document.querySelectorAll('[data-skip]').forEach(b => b.onclick = () => previewAndApply('settle', { op: 'skip_decision', uid: b.dataset.skip }, reloadSession));
  document.querySelectorAll('[data-setrename]').forEach(b => b.onclick = () => {
    const bar = document.querySelector(`[data-setrenamebar="${CSS.escape(b.dataset.setrename)}"]`);
    bar.hidden = false; const inp = bar.querySelector('input'); inp.focus(); inp.select(); });
  const doRename = uid => { const bar = document.querySelector(`[data-setrenamebar="${CSS.escape(uid)}"]`);
    bar.hidden = true; quickStage('settle', { op: 'rename', uid, name: bar.querySelector('input').value }); };
  document.querySelectorAll('[data-setrename-ok]').forEach(b => b.onclick = () => doRename(b.dataset.setrenameOk));
  document.querySelectorAll('[data-setrename-cancel]').forEach(b => b.onclick = () => { b.closest('[data-setrenamebar]').hidden = true; });
  document.querySelectorAll('[data-setrenamebar] input').forEach(inp => inp.addEventListener('keydown', e => {
    const uid = inp.closest('[data-setrenamebar]').dataset.setrenamebar;
    if (e.key === 'Enter') { e.preventDefault(); doRename(uid); }
    else if (e.key === 'Escape') { e.preventDefault(); inp.closest('[data-setrenamebar]').hidden = true; }
  }));
}

/* -- Visor JSON (fase 3; modo experto: fase 5): nombres legibles, notas, dependencias -- */
const pkey = p => JSON.stringify(p);
async function jvFetch(path, offset = 0) {
  return api('/api/session/json', { path, offset, file: S.jv.file }, { quiet: true });
}
async function jvEnsure(path) {          // carga el nodo (y páginas siguientes si hace falta)
  const k = pkey(path);
  if (!S.jv.nodes[k]) S.jv.nodes[k] = await jvFetch(path);
  return S.jv.nodes[k];
}
async function jvMore(path) {
  const n = S.jv.nodes[pkey(path)], more = await jvFetch(path, n.children.length);
  n.children = n.children.concat(more.children);
}
async function viewJson() {
  const key = `${S.sess.slot}:${S.sess.changes.length}:${S.sess.dirty}`;
  if (!S.jv || S.jv.key !== key) {
    const prev = S.jv || {};
    S.jv = { key, file: prev.file || 0, nodes: {}, open: prev.open || new Set([pkey([])]), sel: prev.sel || null,
      raw: !!prev.raw, q: prev.q || '', results: null, expert: !!prev.expert };
    try {
      await jvEnsure([]);
      for (const k of [...S.jv.open].sort((a, b) => a.length - b.length)) {      // vuelve a abrir lo que estaba abierto
        try { await jvEnsure(JSON.parse(k)); } catch (_) { S.jv.open.delete(k); }
      }
    } catch (e) { $('#main').innerHTML = `<p class="msg block"><span>${esc(errText(e))}</span></p>`; return; }
    if (S.view !== 'json') return;
  }
  const root = S.jv.nodes[pkey([])], files = root.files || [];
  const main = $('#main'), top = main.scrollTop;
  main.innerHTML = `<h1>${t('jv.title')}</h1><p class="help">${t('jv.help')}</p>
    <div class="row jvbar">
      ${files.length > 1 ? `<label class="inline">${t('jv.file')} <select id="jv-file">${files.map((f, i) => `<option value="${i}" ${i === S.jv.file ? 'selected' : ''}>${esc(f)}</option>`).join('')}</select></label>` : ''}
      <label class="inline"><input type="checkbox" id="jv-raw" ${S.jv.raw ? 'checked' : ''}> ${t('jv.raw_keys')}</label>
      <label class="inline expert"><input type="checkbox" id="jv-expert" ${S.jv.expert ? 'checked' : ''}> ${t('jv.expert')}</label>
      <input id="jv-q" type="search" placeholder="${esc(rawT('jv.search'))}" value="${esc(S.jv.q)}"><button class="btn small" id="jv-go">${t('jv.search_go')}</button>
    </div>
    <div id="jv-results"></div>
    <div class="jvwrap"><div class="jvtree card" id="jv-tree">${jvRender([], root, 0)}</div><div class="jvside card" id="jv-side"></div></div>`;
  main.scrollTop = top;
  jvBind();
  jvRenderResults();
  if (S.jv.sel) jvSelect(JSON.parse(S.jv.sel), false);
  else $('#jv-side').innerHTML = `<p class="muted">${t('jv.pick')}</p>`;
}
function jvLabel(c) {
  const nm = S.jv.raw || typeof c.k === 'number' ? (typeof c.k === 'number' ? `[${c.k}]` : c.k) : c.name;
  const alt = !S.jv.raw && typeof c.k === 'string' && c.name !== c.k ? ` <span class="jvobf">${esc(c.k)}</span>` : '';
  return `<span class="jvk">${esc(nm)}</span>${alt}`;
}
function jvValue(c) {
  if (c.type === 'object') return `<span class="jvt">{${c.len}}</span>`;
  if (c.type === 'array') return `<span class="jvt">[${c.len}]</span>`;
  const v = c.type === 'string' ? `"${esc(c.value)}"` : esc(String(c.value));
  return `<span class="jvv jv-${c.type}">${v}</span>${c.hint ? ` <span class="jvhint">${esc(c.hint)}</span>` : ''}`;
}
function jvRender(path, node, depth) {
  if (!node || !node.children) return '';
  let h = '<ul class="jvlist">';
  for (const c of node.children) {
    const p = path.concat([c.k]), k = pkey(p), box = c.type === 'object' || c.type === 'array', open = box && S.jv.open.has(k);
    h += `<li><div class="jvrow ${S.jv.sel === k ? 'sel' : ''}" data-p="${esc(k)}">
      <span class="jvcaret">${box ? (open ? '▾' : '▸') : ''}</span>${jvLabel(c)} ${jvValue(c)}</div>`;
    if (open && S.jv.nodes[k]) h += jvRender(p, S.jv.nodes[k], depth + 1);
    h += '</li>';
  }
  if (node.total > node.children.length)
    h += `<li><button class="btn small jvmore" data-more="${esc(pkey(path))}">${t('jv.more', { n: node.total - node.children.length })}</button></li>`;
  return h + '</ul>';
}
function jvRerenderTree() {
  const tree = $('#jv-tree'), top = tree.scrollTop;
  tree.innerHTML = jvRender([], S.jv.nodes[pkey([])], 0); tree.scrollTop = top; jvBindTree();
}
async function jvToggle(path) {
  const k = pkey(path);
  if (S.jv.open.has(k)) S.jv.open.delete(k);
  else { try { await jvEnsure(path); } catch (e) { return toast(errText(e), true); } S.jv.open.add(k); }
  jvRerenderTree();
}
async function jvSelect(path, rerender = true) {
  S.jv.sel = pkey(path);
  if (rerender) jvRerenderTree();
  let n;
  try { n = await jvFetch(path); } catch (e) { $('#jv-side').innerHTML = `<p class="msg block"><span>${esc(errText(e))}</span></p>`; return; }
  const rawPath = path.map(p => typeof p === 'number' ? `[${p}]` : p).join(' › ') || '—';
  const box = n.type === 'object' || n.type === 'array';
  const val = box ? `<p class="muted">${t('jv.children', { n: n.total })}</p>`
    : `<pre class="jvval">${esc(n.type === 'string' ? JSON.stringify(n.value) : String(n.value))}</pre>${n.hint ? `<p class="jvhint">${esc(n.hint)}</p>` : ''}`;
  const notes = (n.notes || []).map(x => `<div class="msg ${x.level}"><span>${t('jv.n.' + x.code, shapeParams(x.p || {}))}</span></div>`).join('');
  const editable = S.jv.expert && ['string', 'number', 'bool'].includes(n.type) && !n.binary;
  const editor = !S.jv.expert ? '' : !editable ? `<p class="muted small">${t('jv.ed_not_here')}</p>` : `<div class="jvedit card">
      <b>${t('jv.ed_title')}</b>
      ${n.type === 'bool' ? `<label class="inline"><input type="checkbox" id="jv-ed" ${n.value ? 'checked' : ''}> ${t('jv.ed_true')}</label>`
        : n.type === 'number' ? `<input id="jv-ed" type="text" inputmode="decimal" value="${esc(String(n.value))}" spellcheck="false">`
        : `<input id="jv-ed" type="text" maxlength="500" value="${esc(n.value)}" spellcheck="false">`}
      <p class="muted small">${t(n.type === 'number' ? (n.float ? 'jv.ed_float' : 'jv.ed_int') : n.type === 'bool' ? 'jv.ed_bool' : 'jv.ed_text')}</p>
      <div class="row end"><button class="btn small primary" id="jv-ed-go">${t('common.preview')}</button></div></div>`;
  $('#jv-side').innerHTML = `<h3 class="jvpath">${esc(n.rpath)}</h3><p class="muted small jvraw">${esc(rawPath)}</p>
    <p class="small">${t('jv.type.' + n.type)}</p>${val}${notes || `<p class="muted small">${t('jv.no_notes')}</p>`}${editor}
    <div class="row jvacts"><button class="btn small" id="jv-cp-path">${t('jv.copy_path')}</button>
      <button class="btn small" id="jv-cp-val">${t('jv.copy_value')}</button>
      <button class="btn small" id="jv-dl">${t('jv.download')}</button>
      <button class="btn small" id="jv-dl-names">${t('jv.download_names')}</button></div>`;
  const copy = async txt => { try { await navigator.clipboard.writeText(txt); toast(t('jv.copied')); } catch (_) { toast(t('jv.copy_fail'), true); } };
  const exp = async names => (await api('/api/session/json/export', { path, names, file: S.jv.file }, { quiet: true })).text;
  $('#jv-cp-path').onclick = () => copy(n.rpath);
  $('#jv-cp-val').onclick = async () => copy(box ? await exp(false) : (n.type === 'string' ? n.value : String(n.value)));
  const dl = async names => {
    const txt = await exp(names), a = document.createElement('a');
    const name = (n.rpath.split(/[.\[\]]/).filter(Boolean).pop() || 'save') + (names ? '_readable' : '') + '.json';
    a.href = URL.createObjectURL(new Blob([txt], { type: 'application/json' })); a.download = name; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
  $('#jv-dl').onclick = () => dl(false);
  $('#jv-dl-names').onclick = () => dl(true);
  if ($('#jv-ed-go')) $('#jv-ed-go').onclick = () => {
    const el = $('#jv-ed');
    let value;
    if (n.type === 'bool') value = el.checked;
    else if (n.type === 'number') {
      const txt = el.value.trim().replace(',', '.');
      if (!/^-?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(txt)) return toast(t('jv.ed_bad_number'), true);
      value = Number(txt);
    } else value = el.value;
    previewAndApply('json', { file: S.jv.file, path, value }, reloadSession);
  };
}
function jvRenderResults() {
  const box = $('#jv-results'), r = S.jv.results;
  if (!box) return;
  if (!r) { box.innerHTML = ''; return; }
  if (!r.results.length) { box.innerHTML = `<p class="muted small">${t('jv.found_none', { q: r.q })}</p>`; return; }
  box.innerHTML = `<div class="card jvres"><p class="small">${t(r.more ? 'jv.found_more' : 'jv.found', { n: r.results.length })}</p><ul>${r.results.map((x, i) =>
    `<li><a href="#" data-res="${i}">${esc(x.rpath)}</a> ${x.type === 'object' || x.type === 'array' ? '' : jvValue(x)}</li>`).join('')}</ul></div>`;
  box.querySelectorAll('[data-res]').forEach(a => a.onclick = async e => { e.preventDefault(); await jvReveal(r.results[+a.dataset.res].path); });
}
async function jvReveal(path) {       // abre todos los padres (cargando páginas si el índice queda lejos) y selecciona
  try {
    for (let i = 0; i < path.length; i++) {
      const parent = path.slice(0, i), n = await jvEnsure(parent);
      S.jv.open.add(pkey(parent));
      const child = path[i];
      if (typeof child === 'number') { while (n.children.length <= child - (n.offset || 0) && n.children.length < n.total) await jvMore(parent); }
      else { while (!n.children.some(c => c.k === child) && n.children.length < n.total) await jvMore(parent); }
    }
  } catch (e) { return toast(errText(e), true); }
  jvRerenderTree();
  await jvSelect(path, true);
  const row = document.querySelector(`.jvrow[data-p="${CSS.escape(pkey(path))}"]`);
  if (row) row.scrollIntoView({ block: 'center' });
}
function jvBindTree() {
  document.querySelectorAll('#jv-tree .jvrow').forEach(r => r.onclick = e => {
    const path = JSON.parse(r.dataset.p);
    if (e.target.classList.contains('jvcaret') && e.target.textContent) jvToggle(path);
    else { jvSelect(path); if (r.querySelector('.jvcaret').textContent && !S.jv.open.has(r.dataset.p)) jvToggle(path); }
  });
  document.querySelectorAll('#jv-tree .jvmore').forEach(b => b.onclick = async () => {
    try { await jvMore(JSON.parse(b.dataset.more)); } catch (e) { return toast(errText(e), true); } jvRerenderTree(); });
}
function jvBind() {
  jvBindTree();
  const f = $('#jv-file');
  if (f) f.onchange = () => { S.jv.file = +f.value; S.jv.key = null; S.jv.results = null; viewJson(); };
  $('#jv-raw').onchange = () => { S.jv.raw = $('#jv-raw').checked; jvRerenderTree(); };
  $('#jv-expert').onchange = () => {
    const box = $('#jv-expert');
    if (!box.checked) { S.jv.expert = false; if (S.jv.sel) jvSelect(JSON.parse(S.jv.sel), false); return; }
    box.checked = false;
    showModal(t('jv.expert_title'), `<div class="stack"><div class="msg warn"><span>${t('jv.expert_warn')}</span></div>
        <ul class="small">${['1', '2', '3', '4'].map(i => `<li>${t('jv.expert_rule' + i)}</li>`).join('')}</ul></div>`, [
      { label: t('common.cancel'), onClick: closeModal },
      { label: t('jv.expert_on'), primary: true, onClick: () => { closeModal(); S.jv.expert = true; box.checked = true;
        if (S.jv.sel) jvSelect(JSON.parse(S.jv.sel), false); } }]);
  };
  const go = async () => {
    S.jv.q = $('#jv-q').value;
    if (S.jv.q.trim().length < 2) { S.jv.results = null; return jvRenderResults(); }
    $('#jv-results').innerHTML = `<p class="muted small">${t('jv.searching')}</p>`;
    try { S.jv.results = await api('/api/session/json/search', { q: S.jv.q, file: S.jv.file }, { quiet: true }); }
    catch (e) { return toast(errText(e), true); }
    jvRenderResults();
  };
  $('#jv-go').onclick = go;
  $('#jv-q').onkeydown = e => { if (e.key === 'Enter') go(); };
}

/* -- Acerca de (estándar MightyZeus 1.3: créditos completos) -- */
function aboutHtml() {
  return `<div class="about"><h3>${t('about.title')}</h3>
    <p class="muted">Olympian NMS Save Editor — Copyright © 2026 MightyZeus · GPL-3.0</p>
    <p><b>${t('about.ack')}</b></p>${rawT('about.lines').split('\n').map(l => `<p>${esc(l)}</p>`).join('')}</div>`;
}
/* -- Ajustes -- */
function viewSettings() {
  const st = S.state.settings, L = { ...UI_LANGS, 'es-ES': LANG_NAMES['es-ES'] }, LT = LANG_NAMES;
  $('#main').innerHTML = `<h1>${t('settings.title')}</h1>
    <div class="card stack" style="max-width:640px">
      <div class="kv"><span>${t('settings.ui_lang')}</span><span>${L[st.ui_lang]}</span>
        <span>${t('settings.term_lang')}</span><span>${LT[st.term_lang] || st.term_lang}</span></div>
      ${gameDataHtml()}
      <div class="row"><button class="btn" id="s-lang">${t('settings.change_lang')}</button></div>
      ${folderForm()}
      ${securityHtml()}
      <p class="muted">${t('settings.version')}: ${esc(S.state.version)} · © 2026 MightyZeus · GPL-3.0 · <a href="https://paypal.me/ImMightyZeus" target="_blank" rel="noopener">${t('settings.donate')}</a> · <a href="https://github.com/ImMightyZeus/Olympian-NMS-Save-Editor" target="_blank" rel="noopener">GitHub</a></p>
      ${aboutHtml()}
      ${S.state.lz4 ? '' : `<p class="msg warn"><span>${t('settings.lz4_missing')}</span></p>`}
    </div>`;
  $('#s-lang').onclick = async () => { if (await langModal(false)) renderEditor(); };
  bindFolderForm(async () => { S.sess = null; showStart(); });
  bindSecurity(viewSettings);
}
$('#btn-settings').onclick = async function openStartSettings() {
  showModal(t('settings.title'), `<div class="stack"><div class="row"><button class="btn" id="s-lang2">${t('settings.change_lang')}</button></div>${folderForm()}${securityHtml()}
    <p class="muted">${t('settings.version')}: ${esc(S.state.version)} · © 2026 MightyZeus · GPL-3.0 · <a href="https://paypal.me/ImMightyZeus" target="_blank" rel="noopener">${t('settings.donate')}</a> · <a href="https://github.com/ImMightyZeus/Olympian-NMS-Save-Editor" target="_blank" rel="noopener">GitHub</a></p>${aboutHtml()}</div>`, [{ label: t('common.close'), onClick: closeModal }]);
  $('#s-lang2').onclick = async () => { if (await langModal(false)) showStart(); };
  bindFolderForm(() => { closeModal(); showStart(); });
  bindSecurity(() => { openStartSettings(); showStart(); });
};


/* ================================================================== PROTECCIÓN (PIN + código 2FA) */
const codeInput = (id, ph = '000000') => `<input id="${id}" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="${ph}">`;
function lockScreen() {
  return new Promise(resolve => {
    let rec = false;
    const draw = () => {
      showModal(t('lock.title'), `<div class="stack lockbox">
        <p class="muted">${t(rec ? 'lock.recover_help' : 'lock.help')}</p>
        ${rec ? `<label>${t('lock.recovery_code')}<input id="lk-rec" maxlength="11" placeholder="XXXXX-XXXXX" autocomplete="off"></label>`
              : `<label>${t('lock.pin')}<input id="lk-pin" type="password" inputmode="numeric" maxlength="12" autocomplete="off"></label>
                 <label>${t('lock.code')}${codeInput('lk-code')}</label>`}
        <p class="small"><a href="#" id="lk-alt">${t(rec ? 'lock.use_code' : 'lock.use_recovery')}</a></p></div>`, [
        { label: t('lock.unlock'), primary: true, onClick: go }]);
      $('#lk-alt').onclick = e => { e.preventDefault(); rec = !rec; draw(); };
      const first = $(rec ? '#lk-rec' : '#lk-pin'); first && first.focus();
      $('#modal-body').onkeydown = e => { if (e.key === 'Enter') go(); };
    };
    const go = async () => {
      try {
        if (rec) await api('/api/lock/recover', { code: $('#lk-rec').value });
        else await api('/api/lock/unlock', { pin: $('#lk-pin').value, code: $('#lk-code').value });
        $('#modal-body').onkeydown = null; closeModal(); await refreshState(); resolve();
      } catch (e) { toast(errText(e), true); }
    };
    draw();
  });
}
const protectedOk = () => !!((S.state.lock && S.state.lock.enabled) || S.state.settings.allow_unprotected);
/* primera vez: ofrecer la protección y decir qué queda deshabilitado sin ella */
function protectionOffer() {
  const done = async () => {
    try { await api('/api/settings', { lock_offered: true }); await refreshState(); } catch (_) {}
    showModal(t('lock.offer_after_title'), `<p>${t('lock.offer_after')}</p>`, [{ label: t('common.close'), primary: true, onClick: () => { closeModal(); showStart(); } }]);
  };
  showModal(t('lock.offer_title'), `<div class="stack"><p>${t('lock.offer_help')}</p>
    <p><b>${t('lock.offer_disabled')}</b></p><ul class="small"><li>${t('lock.offer_d1')}</li><li>${t('lock.offer_d2')}</li></ul>
    <p class="muted small">${t('lock.offer_alone')}</p><p class="muted small">${t('lock.limits')}</p></div>`, [
    { label: t('lock.offer_later'), onClick: () => { closeModal(); done(); } },
    { label: t('lock.offer_alone_btn'), onClick: async () => {
      closeModal();
      try { await api('/api/settings', { allow_unprotected: true }); } catch (_) {}
      done(); } },
    { label: '🔐 ' + t('lock.setup'), primary: true, onClick: () => lockSetup(() => done()) }]);
}
function securityHtml() {
  const L = S.state.lock || {}, ex = S.state.settings.backup_extra || '';
  const lock = L.enabled
    ? `<p><span class="pill ok">● ${t('lock.on')}</span> <span class="muted small">${t('lock.left', { n: L.recovery_left })}</span></p>
       ${L.recovered ? `<p class="msg warn"><span>${t('lock.recovered_note')}</span></p><div class="row"><button class="btn" id="lk-setup">${t('lock.setup_again')}</button><button class="btn danger" id="lk-off">${t('lock.disable')}</button></div>`
                     : `<div class="row"><button class="btn danger" id="lk-off">${t('lock.disable')}</button></div>`}`
    : `<p class="muted small">${t('lock.off_help')}</p><div class="row"><button class="btn" id="lk-setup">🔐 ${t('lock.setup')}</button></div>`;
  const on = !!S.state.settings.allow_unprotected;
  const alone = L.enabled ? '' : `<div class="alonecard ${on ? 'on' : ''}"><div class="ah"><span class="ai">⚠</span><b>${t('lock.alone_card')}</b>${on ? `<span class="pill bad">${t('lock.alone_active')}</span>` : ''}</div>
    <label class="chk"><input type="checkbox" id="lk-alone" ${on ? 'checked' : ''}> ${t('lock.alone')}</label>
    <p class="small">${t('lock.alone_loses')}</p><p class="muted small">${t('lock.alone_help')}</p></div>`;
  return `<h3>${t('lock.section')}</h3>${lock}${alone}<p class="muted small">${t('lock.limits')}</p>
    <h3>${t('bk.extra_title')}</h3><p class="muted small">${t('bk.extra_help')}</p>
    <label>${t('bk.extra')}<input id="bk-extra" value="${esc(ex)}" placeholder="D:\\OlympianNMS_Backups"></label>
    <div class="row end">${ex ? `<button class="btn" id="bk-extra-off">${t('bk.extra_off')}</button>` : ''}<button class="btn" id="bk-extra-save">${t('settings.folder_save')}</button></div>`;
}
function bindSecurity(redraw) {
  const save = async v => { try { await api('/api/settings', { backup_extra: v }); await refreshState(); toast(t(v ? 'bk.extra_ok' : 'bk.extra_removed')); redraw(); } catch (e) { toast(errText(e), true); } };
  $('#bk-extra-save') && ($('#bk-extra-save').onclick = () => save($('#bk-extra').value.trim()));
  $('#bk-extra-off') && ($('#bk-extra-off').onclick = () => save(''));
  $('#lk-setup') && ($('#lk-setup').onclick = () => lockSetup(redraw));
  $('#lk-alone') && ($('#lk-alone').onchange = e => {
    const on = e.target.checked, set = async v => {
      try { await api('/api/settings', { allow_unprotected: v }); await refreshState(); toast(t(v ? 'lock.alone_on' : 'lock.alone_off')); } catch (er) { toast(errText(er), true); }
      redraw(); };
    if (!on) return set(false);
    e.target.checked = false;
    showModal(t('lock.alone_title'), `<div class="stack"><p>${t('lock.alone_confirm')}</p>
      <div class="msg ok"><span class="lv">${t('level.ok')}</span><span>${t('lock.alone_safe')}</span></div></div>`, [
      { label: t('common.cancel'), onClick: closeModal },
      { label: t('lock.alone_ok'), primary: true, onClick: () => { closeModal(); set(true); } }]);
  });
  $('#lk-off') && ($('#lk-off').onclick = () => {
    const L = S.state.lock || {};
    showModal(t('lock.disable'), `<div class="stack"><p>${t('lock.disable_help')}</p>
      ${L.recovered ? '' : `<label>${t('lock.pin')}<input id="lo-pin" type="password" inputmode="numeric" maxlength="12"></label><label>${t('lock.code')}${codeInput('lo-code')}</label>`}</div>`, [
      { label: t('common.cancel'), onClick: closeModal },
      { label: t('lock.disable'), danger: true, primary: true, onClick: async () => {
        try { await api('/api/lock/disable', L.recovered ? {} : { pin: $('#lo-pin').value, code: $('#lo-code').value });
          closeModal(); await refreshState(); toast(t('lock.disabled')); redraw(); } catch (e) { toast(errText(e), true); } } }]);
  });
}
function lockSetup(redraw) {
  showModal(t('lock.setup'), `<div class="stack"><p>${t('lock.setup_help')}</p>
    <label>${t('lock.new_pin')}<input id="ls-pin" type="password" inputmode="numeric" maxlength="12" autocomplete="new-password"></label>
    <label>${t('lock.new_pin2')}<input id="ls-pin2" type="password" inputmode="numeric" maxlength="12" autocomplete="new-password"></label></div>`, [
    { label: t('common.cancel'), onClick: closeModal },
    { label: t('lock.next'), primary: true, onClick: async () => {
      const a = $('#ls-pin').value, b = $('#ls-pin2').value;
      if (!/^\d{4,12}$/.test(a)) return toast(t('err.lock_pin_format'), true);
      if (a !== b) return toast(t('lock.pin_mismatch'), true);
      let r; try { r = await api('/api/lock/begin', { pin: a }); } catch (e) { return toast(errText(e), true); }
      let qr = '';
      try { const q = qrcode(0, 'M'); q.addData(r.uri); q.make(); qr = q.createSvgTag(5, 4); } catch (_) {}
      showModal(t('lock.setup'), `<div class="stack"><p>${t('lock.scan_help')}</p>
        <div class="qrbox">${qr}</div>
        <p class="small">${t('lock.key_help')}<br><code class="lockkey">${esc(r.key)}</code></p>
        <label>${t('lock.code_first')}${codeInput('ls-code')}</label></div>`, [
        { label: t('common.cancel'), onClick: closeModal },
        { label: t('lock.activate'), primary: true, onClick: async () => {
          let c; try { c = await api('/api/lock/confirm', { code: $('#ls-code').value }); } catch (e) { return toast(errText(e), true); }
          await refreshState();
          showModal(t('lock.recovery_title'), `<div class="stack"><p>${t('lock.recovery_help')}</p>
            <pre class="reccodes">${c.recovery.map(esc).join('\n')}</pre></div>`, [
            { label: t('lock.recovery_copy'), onClick: () => { navigator.clipboard && navigator.clipboard.writeText(c.recovery.join('\n')).then(() => toast(t('lock.copied'))).catch(() => {}); } },
            { label: t('lock.recovery_done'), primary: true, onClick: () => { closeModal(); redraw(); } }]);
        } }]);
      $('#ls-code').focus();
    } }]);
}
/* ------------------------------------------------------------------ arranque */
(async function init() {
  try {
    await refreshState();
    const st = S.state.settings;
    await loadLang(st.ui_lang || 'es', st.term_lang || st.ui_lang || 'es');
    await refreshState();                       // the sidebar was drawn before the texts were loaded
    if (S.state.lock && S.state.lock.enabled && !S.state.lock.unlocked) await lockScreen();
    const g = await api('/api/galaxies'); S.galaxies = g.galaxies; S.glyphNames = g.glyphs;
    if (!st.lang_chosen) await langModal(true);
    try { S.slots = (await api('/api/slots')).slots; } catch (_) { S.slots = []; }
    if (S.state.session) { await openEditor(S.state.session); } else { await showStart(); }
    if (!S.state.settings.lock_offered && !(S.state.lock && S.state.lock.enabled)) protectionOffer();
  } catch (e) { document.body.insertAdjacentHTML('beforeend', `<p class="msg block"><span>${esc(e.message)}</span></p>`); }
})();

/* -- tooltips with the game's look, for the whole app: every title="" becomes this panel (mouse and keyboard) -- */
(() => {
  const tip = document.createElement('div');
  tip.id = 'gtip'; tip.setAttribute('role', 'tooltip'); tip.hidden = true;
  document.body.appendChild(tip);
  let cur = null;
  const take = el => {
    const t0 = el.getAttribute('title');
    if (t0 != null) {
      if (t0.trim()) {
        el.dataset.tip = t0;
        if (!el.getAttribute('aria-label') && !el.textContent.trim()) el.setAttribute('aria-label', t0.split('\n')[0]);
      }
      el.removeAttribute('title');
    }
    return el.dataset.tip;
  };
  const render = (text, el) => {
    const parts = text.split('\n\n');
    const lines = parts[0].split('\n');
    const head = lines.shift();
    const img = el.querySelector && el.querySelector('img');
    let h = `<div class="gt-head">${img ? `<img src="${img.getAttribute('src')}" alt="">` : ''}<b>${esc(head)}</b></div>`;
    if (lines.length) h += `<div class="gt-sub">${lines.map(esc).join('<br>')}</div>`;
    for (const p of parts.slice(1)) {
      const ls = p.split('\n');
      const items = ls.filter(l => l.startsWith('• ')), rest = ls.filter(l => !l.startsWith('• '));
      h += `<div class="gt-sec">${rest.map(l => `<p>${esc(l)}</p>`).join('')}${items.length ? `<ul>${items.map(l => {
        const m = l.slice(2).match(/^(.*?):\s(.+)$/);
        return m ? `<li><span>${esc(m[1])}</span><b>${esc(m[2])}</b></li>` : `<li><span>${esc(l.slice(2))}</span></li>`; }).join('')}</ul>` : ''}</div>`;
    }
    return h;
  };
  const place = el => {
    const r = el.getBoundingClientRect(), w = tip.offsetWidth, hh = tip.offsetHeight, m = 8;
    let x = r.left + r.width / 2 - w / 2, y = r.bottom + m;
    if (y + hh > innerHeight - m) y = r.top - hh - m;
    x = Math.max(m, Math.min(x, innerWidth - w - m)); y = Math.max(m, Math.min(y, innerHeight - hh - m));
    tip.style.left = x + 'px'; tip.style.top = y + 'px';
  };
  const show = el => {
    const text = take(el);
    if (!text) return;
    cur = el;
    tip.className = el.dataset.tipcls ? 'cls' + el.dataset.tipcls : '';
    tip.innerHTML = render(text, el);
    tip.hidden = false;
    place(el);
  };
  const hide = () => { tip.hidden = true; cur = null; };
  const target = e => e.target.closest && e.target.closest('[title],[data-tip]');
  document.addEventListener('mouseover', e => { const el = target(e); if (el && el !== cur) show(el); else if (!el && cur) hide(); });
  document.addEventListener('focusin', e => { const el = target(e); if (el) show(el); });
  document.addEventListener('focusout', hide);
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && cur) hide(); });
  document.addEventListener('scroll', hide, true);
  document.addEventListener('mousedown', hide);
})();
