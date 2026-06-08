/* Kaya Prospector — main app: search, polling, filters, export */

import { showToast  } from './toasts.js';
import { openPanel, closePanel, updatePanelLead } from './panel.js';
import {
  setLeads, renderTable, initSortHeaders, updateLead,
  showScanState, updateScanCount, setFilters, filters,
} from './table.js';

// ── State ─────────────────────────────────────────────────────────────────────

let currentJobId   = null;
let pollInterval   = null;
let recentSearches = JSON.parse(localStorage.getItem('kaya_recent') || '[]');

// ── Init ──────────────────────────────────────────────────────────────────────

document.addEventListener('DOMContentLoaded', () => {
  initSortHeaders();
  bindFilterBar();
  bindExport();
  bindPanel();
  bindSuggestions();
  bindHamburger();
  loadStats();
  renderRecent();
  document.addEventListener('lead-enriched', e => updatePanelLead(e.detail));
});

// ── Search (top bar form) ─────────────────────────────────────────────────────

document.getElementById('search-form').addEventListener('submit', async e => {
  e.preventDefault();
  const query = document.getElementById('f-niche').value.trim();
  const city  = document.getElementById('f-city').value.trim();
  if (!query || !city) return;
  await beginSearch(query, city);
});

async function beginSearch(query, city) {
  stopPolling();
  setLeads([]);
  renderTable();
  setSearchLoading(true);
  showScanState(query, city);
  showStatsBar(false);

  try {
    const resp = await fetch('/api/search', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query, city, max_results: 40 }),
    });
    if (!resp.ok) throw new Error('Search failed');
    const { job_id } = await resp.json();
    currentJobId = job_id;
    saveRecent(query, city);
    startPolling(job_id, query, city);
  } catch {
    setSearchLoading(false);
    showToast('Search failed — make sure Flask is running', 'error');
  }
}

// ── Polling ───────────────────────────────────────────────────────────────────

function startPolling(jobId, query, city) {
  pollInterval = setInterval(() => pollJob(jobId, query, city), 1500);
  pollJob(jobId, query, city);
}

function stopPolling() {
  if (pollInterval) { clearInterval(pollInterval); pollInterval = null; }
}

async function pollJob(jobId, query, city) {
  try {
    const resp = await fetch(`/api/jobs/${jobId}/results`);
    if (!resp.ok) return;
    const { status, results } = await resp.json();

    setLeads(results || []);
    renderTable();
    updateScanCount((results || []).length);

    if (status === 'done' || status === 'error') {
      stopPolling();
      setSearchLoading(false);
      setProgressBar(false);

      if (status === 'done') {
        const n    = (results || []).length;
        const noWb = (results || []).filter(r => r.has_website === 0 || r.website_status === 'NO_WEBSITE').length;
        showStatsBar(true, n, noWb, results || []);
        showToast(`${n} leads found for ${query} in ${city}`, 'success');
        loadStats();
      } else {
        showToast('Search encountered an error — check Flask logs', 'error');
      }
    } else {
      setProgressBar(true);
    }
  } catch {
    // network hiccup — keep polling
  }
}

// ── Search UI state ───────────────────────────────────────────────────────────

function setSearchLoading(on) {
  const btn   = document.getElementById('search-btn');
  const sbtn  = document.getElementById('sidebar-search-btn');
  const prog  = document.getElementById('search-progress');
  if (on) {
    btn.disabled  = true;
    btn.innerHTML = '<span class="spinner"></span> Searching…';
    if (sbtn) { sbtn.disabled = true; sbtn.innerHTML = '<span class="spinner"></span>'; }
    if (prog) prog.classList.add('active');
  } else {
    btn.disabled  = false;
    btn.innerHTML = 'Search';
    if (sbtn) { sbtn.disabled = false; sbtn.innerHTML = 'Search'; }
    if (prog) prog.classList.remove('active');
  }
}

function setProgressBar(on) {
  const prog = document.getElementById('search-progress');
  if (prog) prog.classList.toggle('active', on);
}

function showStatsBar(visible, total, noWeb, results) {
  const pills = document.getElementById('stats-pills');
  if (!pills) return;
  if (!visible) { pills.classList.remove('visible'); return; }

  const enriched = results.filter(r => r.enriched_at).length;
  const scored   = results.filter(r => r.score != null);
  const avgScore = scored.length
    ? Math.round(scored.reduce((s, r) => s + r.score, 0) / scored.length)
    : null;

  pills.innerHTML = `
    <span class="stats-pill"><span class="stats-pill__dot stats-pill__dot--primary"></span>${total} results</span>
    <span class="stats-pill"><span class="stats-pill__dot stats-pill__dot--danger"></span>${noWeb} no website</span>
    <span class="stats-pill"><span class="stats-pill__dot stats-pill__dot--success"></span>${enriched} enriched</span>
    ${avgScore !== null ? `<span class="stats-pill"><span class="stats-pill__dot stats-pill__dot--muted"></span>Score avg: ${avgScore}</span>` : ''}
  `;
  pills.classList.add('visible');
}

// ── Filter bar ────────────────────────────────────────────────────────────────

function bindFilterBar() {
  document.querySelectorAll('.filter-toggle[data-web]').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.filter-toggle[data-web]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      setFilters({ website: btn.dataset.web });
      renderTable();
    });
  });

  const defaultBtn = document.querySelector('.filter-toggle[data-web="no_website"]');
  if (defaultBtn) defaultBtn.classList.add('active');

  document.getElementById('filter-reviews').addEventListener('input', e => {
    setFilters({ minReviews: parseFloat(e.target.value) || 0 });
    renderTable();
  });

  document.getElementById('filter-rating').addEventListener('input', e => {
    setFilters({ minRating: parseFloat(e.target.value) || 0 });
    renderTable();
  });

  document.getElementById('filter-text').addEventListener('input', e => {
    setFilters({ text: e.target.value.trim() });
    renderTable();
  });
}

// ── Export ────────────────────────────────────────────────────────────────────

function bindExport() {
  document.getElementById('export-csv-btn').addEventListener('click', async () => {
    if (!currentJobId) { showToast('Run a search first', 'warning'); return; }
    const noWeb = filters.website === 'no_website';
    const url   = `/export/${currentJobId}?fmt=csv${noWeb ? '&no_website=true' : ''}`;
    const btn   = document.getElementById('export-csv-btn');
    triggerDownload(url);
    const orig = btn.textContent;
    btn.textContent = '✓ Exporting…';
    btn.classList.add('done');
    setTimeout(() => { btn.textContent = orig; btn.classList.remove('done'); }, 1500);
    showToast('CSV export ready', 'success');
  });
}

function triggerDownload(url) {
  const a = document.createElement('a');
  a.href = url;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
}

// ── Panel ─────────────────────────────────────────────────────────────────────

function bindPanel() {
  document.getElementById('panel-backdrop').addEventListener('click', closePanel);
  document.getElementById('panel-back-btn').addEventListener('click', closePanel);
}

// ── Suggestions ───────────────────────────────────────────────────────────────

function bindSuggestions() {
  document.querySelectorAll('.suggestion-chip').forEach(chip => {
    chip.addEventListener('click', () => {
      const [q, c] = chip.dataset.search.split('|');
      document.getElementById('f-niche').value  = q;
      document.getElementById('f-city').value   = c;
      document.getElementById('sb-niche').value = q;
      document.getElementById('sb-city').value  = c;
      beginSearch(q, c);
    });
  });
}

// ── Recent searches ───────────────────────────────────────────────────────────

function saveRecent(query, city) {
  recentSearches = recentSearches.filter(r => !(r.query === query && r.city === city));
  recentSearches.unshift({ query, city });
  recentSearches = recentSearches.slice(0, 5);
  localStorage.setItem('kaya_recent', JSON.stringify(recentSearches));
  renderRecent();
}

function renderRecent() {
  const list = document.getElementById('recent-list');
  if (!list) return;
  if (!recentSearches.length) {
    list.innerHTML = '<span style="font-size:12px;color:var(--text-muted);padding:4px 8px">No searches yet</span>';
    return;
  }
  list.innerHTML = recentSearches.map(r =>
    `<button class="recent-item" data-q="${escAttr(r.query)}" data-c="${escAttr(r.city)}">
       <span class="recent-item__dot"></span>
       ${escHtml(r.query)} · ${escHtml(r.city)}
     </button>`
  ).join('');

  list.querySelectorAll('.recent-item').forEach(btn => {
    btn.addEventListener('click', () => beginSearch(btn.dataset.q, btn.dataset.c));
  });
}

// ── Sidebar stats ─────────────────────────────────────────────────────────────

async function loadStats() {
  try {
    const resp = await fetch('/api/stats');
    if (!resp.ok) return;
    const s = await resp.json();
    const el = id => document.getElementById(id);
    if (el('stat-leads-today')) el('stat-leads-today').textContent = s.total_leads ?? '—';
    if (el('stat-no-website'))  el('stat-no-website').textContent  = s.no_website  ?? '—';
    if (el('stat-conversions')) el('stat-conversions').textContent = s.conversions ?? '—';
  } catch {}
}

// ── Hamburger ─────────────────────────────────────────────────────────────────

function bindHamburger() {
  const btn  = document.getElementById('hamburger-btn');
  const side = document.getElementById('sidebar');
  if (!btn || !side) return;
  btn.addEventListener('click', e => { e.stopPropagation(); side.classList.toggle('open'); });
  document.addEventListener('click', e => {
    if (!side.contains(e.target) && !btn.contains(e.target)) side.classList.remove('open');
  });
}

// ── Sidebar search btn ────────────────────────────────────────────────────────

document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('sidebar-search-btn').addEventListener('click', () => {
    const q = document.getElementById('sb-niche').value.trim();
    const c = document.getElementById('sb-city').value.trim();
    if (q && c) {
      document.getElementById('f-niche').value = q;
      document.getElementById('f-city').value  = c;
      beginSearch(q, c);
    }
  });
});

// ── Utils ──────────────────────────────────────────────────────────────────────

function escHtml(s)  { return String(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
function escAttr(s)  { return String(s||'').replace(/"/g,'&quot;'); }
