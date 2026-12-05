'use strict';
const $ = (id) => document.getElementById(id);
const escapeHTML = (value) => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
const human = value => String(value || '').replaceAll('_', ' ');
const initial = new URLSearchParams(location.search);
const state = Object.fromEntries(['project', 'host', 'agent', 'status', 'kind', 'run', 'q'].map(k => [k, initial.get(k) || '']));
state.type = initial.get('type') === 'checkpoint' ? 'checkpoint' : 'memory';
state.sort = ['created','updated','oldest','title'].includes(initial.get('sort')) ? initial.get('sort') : 'created';
const initialPage = Number(initial.get('page'));
state.page = Number.isSafeInteger(initialPage) && initialPage > 0 ? initialPage : 1;
let overview, records = [], listRequest = 0, refreshRequest = 0, detailRequest = 0, activeDetail, searchTimer;
const fullDate = timestamp => timestamp ? new Date(timestamp * 1000).toLocaleString(undefined, {dateStyle:'medium', timeStyle:'medium'}) : '—';
const dateParts = timestamp => {
  const d = new Date(timestamp * 1000);
  return `<time class="date" datetime="${d.toISOString()}" title="${escapeHTML(fullDate(timestamp))}">${escapeHTML(d.toLocaleDateString(undefined, {month:'short',day:'numeric', year:'numeric'}))}<small>${escapeHTML(d.toLocaleTimeString(undefined, {hour:'numeric', minute:'2-digit'}))}</small></time>`;
};
const badge = status => `<span class="badge ${escapeHTML(status)}">${escapeHTML(human(status))}</span>`;
function query(extra = {}) {
  return new URLSearchParams(Object.entries({...state, ...extra}).filter(([,value]) => value !== '' && value !== undefined));
}
async function api(path, params = new URLSearchParams()) {
  const response = await fetch(`${path}?${params}`, {cache:'no-store', signal:AbortSignal.timeout(15000)});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}
function saveURL() { history.replaceState(null, '', `?${query()}`); }
function connection(ok, message) {
  $('connection-dot').className = `connection-dot ${ok ? 'live' : 'offline'}`;
  $('connection-text').textContent = message;
}
function showError(error) {
  $('error').hidden = !error;
  $('error').textContent = error ? `${error.message} Previously loaded data may be out of date. Use Refresh to retry.` : '';
  if (error) connection(false, 'Connection unavailable');
}
function options(id, values, label, selected) {
  const element = $(id);
  if (document.activeElement === element) return;
  const list = [...new Set([...values, ...(selected ? [selected] : [])])];
  const html = `<option value="">${label}</option>` + list.map(v => `<option value="${escapeHTML(v)}">${escapeHTML(human(v))}</option>`).join('');
  if (element.innerHTML !== html) element.innerHTML = html;
  element.value = selected;
}
function renderView() {
  const isMemory = state.type === 'memory';
  $('crumb').textContent = isMemory ? 'Memories' : 'Checkpoints';
  $('page-title').textContent = isMemory ? 'Every memory. A clear origin.' : 'Pick up where your team left off.';
  $('page-description').textContent = isMemory ? 'Explore what your team remembers, who created it, and where it came from.' : 'Browse saved progress, decisions, and next steps across agents and hosts.';
  $('records-title').textContent = isMemory ? 'Memory library' : 'Recovery checkpoints';
  $('record-column').textContent = isMemory ? 'Memory' : 'Checkpoint';
  $('search').setAttribute('aria-label', isMemory ? 'Search memories' : 'Search checkpoints');
  $('search').placeholder = isMemory ? 'Search content, titles, tags, or agent identities…' : 'Search progress, goals, decisions, or agent identities…';
  $('kind-filter').hidden = !isMemory;
  options('status', isMemory ? ['accepted','candidate','rejected','retired'] : ['active','blocked','complete'], 'All statuses', state.status);
  for (const button of document.querySelectorAll('[data-view]')) {
    const selected = button.dataset.view === state.type;
    button.classList.toggle('selected', selected);
    button.setAttribute('aria-pressed', selected);
  }
  for (const id of ['agent','kind','run','sort','project']) $(id).value = state[id];
  $('search').value = state.q;
  if (overview) renderHosts();
}
function renderHosts() {
  const field = state.type === 'memory' ? 'memories' : 'checkpoints';
  const hosts = [{name:'', label:'All hosts', count:overview.totals[field]}, ...overview.hosts.map(h => ({...h, label:h.name, count:h[field]}))];
  const html = hosts.map(h => `<button class="host-button ${state.host === h.name ? 'selected' : ''}" data-host="${escapeHTML(h.name)}" aria-pressed="${state.host === h.name}"><span class="host-glyph" data-host="${escapeHTML(h.name)}" aria-hidden="true">${h.name ? escapeHTML(h.name.slice(0,1).toUpperCase()) : '⊞'}</span>${escapeHTML(h.label)}<span class="host-count">${h.count}</span></button>`).join('');
  if ($('host-nav').innerHTML !== html) $('host-nav').innerHTML = html;
  $('scope-tag').textContent = state.host || 'All hosts';
}
function renderOverview() {
  for (const key of ['memories','accepted','candidate','agents']) $(`total-${key}`).textContent = overview.totals[key].toLocaleString();
  $('memory-count').textContent = overview.totals.memories;
  $('checkpoint-count').textContent = overview.totals.checkpoints;
  options('project', overview.projects, 'All projects', state.project);
  const agents = state.host ? overview.agents.filter(a => {
    if (a === 'laptop-coordinator') return state.host === 'laptop';
    if (a === 'remote-coordinator') return state.host === (overview.legacy_coordinator_host || 'dell1');
    if (a.startsWith('remote-coordinator:')) return a.split(':')[1] === state.host;
    return (a.includes(':') ? a.split(':')[0] : 'unknown') === state.host;
  }) : overview.agents;
  options('agent', agents, 'All agents', state.agent);
  options('run', overview.runs, 'All runs', state.run);
  $('last-change').textContent = overview.last_change ? `Latest record update · ${fullDate(overview.last_change)}` : 'No records yet';
  renderHosts();
}
async function loadRecords() {
  const request = ++listRequest;
  const result = await api('/api/records', query());
  if (request !== listRequest) return;
  records = result.items;
  state.page = result.page;
  const html = records.map((r, index) => `<tr>
    <td><button class="record-title" data-record="${index}">${escapeHTML(r.title)}</button><div class="record-meta"><span class="kind-label">${escapeHTML(human(r.kind))}</span><span>Revision ${r.revision}</span>${r.tags?.slice(0,2).map(t => `<span>#${escapeHTML(t)}</span>`).join('') || ''}</div></td>
    <td><div class="author">${escapeHTML(r.creator)}</div><span class="host-tag">${escapeHTML(r.host)}</span></td>
    <td>${badge(r.status)}</td><td>${dateParts(r.first_created)}</td>
  </tr>`).join('');
  if ($('records').innerHTML !== html) $('records').innerHTML = html;
  $('empty').hidden = result.total > 0;
  $('result-summary').textContent = `${result.total.toLocaleString()} ${state.type === 'memory' ? (result.total === 1 ? 'memory' : 'memories') : (result.total === 1 ? 'checkpoint' : 'checkpoints')}${state.host ? ` from ${state.host}` : ' across all hosts'}`;
  $('page-info').textContent = `Page ${result.page} of ${result.pages}`;
  $('previous').disabled = result.page <= 1;
  $('next').disabled = result.page >= result.pages;
  $('synced-at').textContent = `Synced ${new Date().toLocaleTimeString(undefined, {hour:'numeric',minute:'2-digit',second:'2-digit'})}`;
  saveURL();
}
async function refresh() {
  const request = ++refreshRequest;
  $('refresh').disabled = true;
  try {
    const result = await api('/api/overview', new URLSearchParams({project:state.project}));
    if (request !== refreshRequest) return;
    overview = result;
    renderOverview();
    await loadRecords();
    if (request !== refreshRequest) return;
    showError(null);
    connection(true, $('auto-refresh').checked ? 'Live · local connection' : 'Local · refresh paused');
  } catch(error) { if (request === refreshRequest) showError(error); }
  finally { if (request === refreshRequest) $('refresh').disabled = false; }
}
async function filterChange() {
  state.page = 1;
  try { await loadRecords(); showError(null); } catch(error) { showError(error); }
}
function resetFilters() {
  for (const key of ['host','agent','status','kind','run','q']) state[key] = '';
  state.sort = 'created'; state.page = 1;
  renderView();
  if (overview) renderOverview();
  filterChange();
}
function definition(label, value) { return `<div><dt>${label}</dt><dd>${escapeHTML(value)}</dd></div>`; }
function section(title, content) { return `<section class="detail-section"><h3>${title}</h3>${content}</section>`; }
function listSection(title, list) { return list?.length ? section(title, `<ul>${list.map(v => `<li>${escapeHTML(v)}</li>`).join('')}</ul>`) : ''; }
function detailParams(record) { return new URLSearchParams({type:record.type, project:record.project, id:record.id, run:record.origin_run}); }
async function openDetail(record) {
  const request = ++detailRequest;
  activeDetail = null;
  $('detail-body').innerHTML = '<h2 id="detail-title" class="loading">Loading record…</h2>';
  $('detail').showModal();
  try {
    const data = await api('/api/record', detailParams(record));
    if (request !== detailRequest || !$('detail').open) return;
    activeDetail = {record, data};
    renderDetail(data.revisions[0].revision);
  } catch(error) { if (request === detailRequest) $('detail-body').innerHTML = `<h2 id="detail-title">Unable to load record</h2><p>${escapeHTML(error.message)}</p>`; }
}
function renderDetail(revision) {
  const {record, data} = activeDetail;
  const r = data.revisions.find(r => r.revision === Number(revision));
  const memory = record.type === 'memory';
  const title = memory ? r.title : (r.goal || 'Participant checkpoint');
  $('detail-body').innerHTML = `<h2 id="detail-title">${escapeHTML(title)}</h2><div class="detail-id">${escapeHTML(record.id)}</div>
    <div class="detail-badges">${badge(r.status)}<span class="kind-label">${escapeHTML(human(r.kind || 'checkpoint'))}</span>${(r.tags || []).map(t => `<span class="scope-tag">${escapeHTML(t)}</span>`).join('')}</div>
    <dl class="detail-grid">${definition('Originally created by', data.creator)}${definition('Creator host · identity-based', data.host)}${definition('First created', fullDate(data.first_created))}${definition('This revision saved', fullDate(r.created))}${definition('Project', r.project)}${definition('Origin run', record.origin_run)}${memory ? definition('Content author · this revision', r.author) : ''}${definition('Revision run', r.run)}</dl>
    <div class="revision-toolbar"><label for="revision">Revision history</label><select id="revision">${data.revisions.map(v => `<option value="${v.revision}" ${v.revision === r.revision ? 'selected' : ''}>Revision ${v.revision} · ${escapeHTML(v.status)}${v === data.revisions[0] ? ' · latest' : ''}</option>`).join('')}</select></div>
    ${section(memory ? 'Memory' : 'Saved progress', `<p class="prose">${escapeHTML(memory ? r.content : r.summary)}</p>`)}
    ${listSection('Next steps', r.next_steps)}${listSection('Decisions', r.decisions)}${listSection('Blockers', r.blockers)}
    ${r.reviewer ? section('Review', `<dl class="detail-grid">${definition('Reviewed by', r.reviewer)}${definition('Reviewer host', r.reviewer_host)}</dl><p class="prose">${escapeHTML(r.review_note)}</p>`) : ''}
    ${section(`Pinned evidence · ${r.sources.length}`, r.sources.length ? r.sources.map((s,i) => `<button class="evidence-button" data-source="${i}" data-revision="${r.revision}">${escapeHTML(s.artifact_id)}<small>Revision ${s.revision} · ${escapeHTML(s.run_id)}</small></button><div id="evidence-${i}"></div>`).join('') : '<p class="detail-note">No evidence is pinned to this checkpoint.</p>')}
    ${section('Content fingerprint', `<p class="hash">SHA-256 ${escapeHTML(r.sha256)}</p>`)}
    <p class="detail-note">Hosts are derived from agent identities supplied by participants. Review status controls memory recall; it does not imply scientific acceptance. Details are a snapshot taken when opened.</p>`;
}
async function showEvidence(button) {
  const target = $(`evidence-${button.dataset.source}`);
  if (target.hasChildNodes()) { target.replaceChildren(); button.setAttribute('aria-expanded', 'false'); return; }
  const params = detailParams(activeDetail.record);
  params.set('source', button.dataset.source); params.set('revision', button.dataset.revision);
  button.disabled = true;
  try {
    const evidence = await api('/api/evidence', params);
    if (!target.isConnected) return;
    target.innerHTML = `<p class="detail-note">${evidence.hash_matches ? '✓ Pinned hash verified' : 'Hash mismatch — evidence differs from the pinned reference'} · ${escapeHTML(evidence.author)}</p><pre class="evidence-content">${escapeHTML(evidence.content)}</pre>`;
    button.setAttribute('aria-expanded', 'true');
  } catch(error) { target.textContent = error.message; }
  finally { button.disabled = false; }
}
for (const id of ['agent','status','kind','run','sort']) $(id).addEventListener('change', event => { state[id] = event.target.value; filterChange(); });
$('project').addEventListener('change', event => { state.project = event.target.value; resetFilters(); refresh(); });
$('search').addEventListener('input', event => { state.q = event.target.value; clearTimeout(searchTimer); searchTimer = setTimeout(filterChange, 180); });
$('host-nav').addEventListener('click', event => { const button = event.target.closest('[data-host].host-button'); if (!button) return; state.host = button.dataset.host; state.agent = ''; renderOverview(); filterChange(); });
for (const button of document.querySelectorAll('[data-view]')) button.addEventListener('click', () => { state.type = button.dataset.view; state.status = ''; state.kind = ''; renderView(); filterChange(); });
$('records').addEventListener('click', event => { const button = event.target.closest('[data-record]'); if (button) openDetail(records[Number(button.dataset.record)]); });
$('detail-body').addEventListener('change', event => { if (event.target.id === 'revision') { renderDetail(event.target.value); $('revision').focus(); } });
$('detail-body').addEventListener('click', event => { const button = event.target.closest('[data-source]'); if (button) showEvidence(button); });
$('close-detail').addEventListener('click', () => $('detail').close());
$('detail').addEventListener('close', () => { detailRequest++; activeDetail = null; });
$('detail').addEventListener('click', event => { if (event.target === $('detail') && event.clientX < $('detail').getBoundingClientRect().left) $('detail').close(); });
$('clear').addEventListener('click', resetFilters);
$('empty-reset').addEventListener('click', resetFilters);
$('refresh').addEventListener('click', refresh);
$('previous').addEventListener('click', async () => { state.page--; try { await loadRecords(); } catch(error) { showError(error); } });
$('next').addEventListener('click', async () => { state.page++; try { await loadRecords(); } catch(error) { showError(error); } });
$('auto-refresh').addEventListener('change', () => { if ($('auto-refresh').checked) refresh(); else if ($('error').hidden) connection(true, 'Local · refresh paused'); });
document.addEventListener('keydown', event => { if (event.key === '/' && !$('detail').open && !['INPUT','SELECT','TEXTAREA'].includes(document.activeElement.tagName)) { event.preventDefault(); $('search').focus(); } });
document.addEventListener('visibilitychange', () => { if (!document.hidden && $('auto-refresh').checked) refresh(); });
setInterval(() => { if (!document.hidden && $('auto-refresh').checked && !$('refresh').disabled) refresh(); }, 10000);
renderView();
refresh();
