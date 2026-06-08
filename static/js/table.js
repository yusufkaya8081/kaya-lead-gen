/* Kaya Prospector — table rendering + interactions */

import { openPanel } from './panel.js';
import { showToast  } from './toasts.js';

// ── State ────────────────────────────────────────────────────────────────────

export let allLeads   = [];
export let sortCol    = null;
export let sortDir    = 'desc';
export let filters    = {
  website: 'no_website',
  minReviews: 0,
  minRating:  0,
  text: '',
};

export function setLeads(leads)      { allLeads = leads; }
export function setSort(col, dir)    { sortCol = col; sortDir = dir; }
export function setFilters(f)        { Object.assign(filters, f); }

// ── Filter + sort ────────────────────────────────────────────────────────────

function passesFilter(lead) {
  if (filters.website === 'no_website'  && lead.has_website !== 0 && lead.website_status !== 'NO_WEBSITE') return false;
  if (filters.website === 'has_website' && lead.has_website !== 1 && lead.website_status !== 'HAS_WEBSITE') return false;
  if (filters.minReviews > 0 && (lead.review_count ?? 0) < filters.minReviews) return false;
  if (filters.minRating  > 0 && (lead.rating       ?? 0) < filters.minRating)  return false;
  if (filters.text) {
    const q = filters.text.toLowerCase();
    const name = (lead.name     || '').toLowerCase();
    const cat  = (lead.category || '').toLowerCase();
    if (!name.includes(q) && !cat.includes(q)) return false;
  }
  return true;
}

function smartSort(a, b) {
  // Default: NO_WEBSITE first → score desc → review_count desc → rating desc
  const aNo = a.has_website === 0 || a.website_status === 'NO_WEBSITE' ? 1 : 0;
  const bNo = b.has_website === 0 || b.website_status === 'NO_WEBSITE' ? 1 : 0;
  if (aNo !== bNo) return bNo - aNo;
  if ((b.score ?? 0) !== (a.score ?? 0)) return (b.score ?? 0) - (a.score ?? 0);
  if ((b.review_count ?? 0) !== (a.review_count ?? 0)) return (b.review_count ?? 0) - (a.review_count ?? 0);
  return (b.rating ?? 0) - (a.rating ?? 0);
}

function colSort(a, b) {
  let av = a[sortCol], bv = b[sortCol];
  if (typeof av === 'string') av = av.toLowerCase();
  if (typeof bv === 'string') bv = bv.toLowerCase();
  if (av === null || av === undefined) av = sortDir === 'asc' ? Infinity : -Infinity;
  if (bv === null || bv === undefined) bv = sortDir === 'asc' ? Infinity : -Infinity;
  if (av < bv) return sortDir === 'asc' ? -1 : 1;
  if (av > bv) return sortDir === 'asc' ? 1 : -1;
  return 0;
}

function sorted(leads) {
  if (!sortCol) return [...leads].sort(smartSort);
  return [...leads].sort(colSort);
}

// ── Score bar ────────────────────────────────────────────────────────────────

function scoreBar(score) {
  if (score === null || score === undefined) {
    return `<div class="score-cell"><div class="score-bar"></div><span class="score-num" style="color:var(--text-muted)">—</span></div>`;
  }
  const cls = score >= 70 ? 'high' : score >= 40 ? 'mid' : 'low';
  const pct = Math.min(100, score);
  return `<div class="score-cell">
    <div class="score-bar"><div class="score-bar__fill score-bar__fill--${cls}" style="width:${pct}%"></div></div>
    <span class="score-num">${score}</span>
  </div>`;
}

// ── Website pill ─────────────────────────────────────────────────────────────

function webPill(lead) {
  const noSite = lead.has_website === 0 || lead.website_status === 'NO_WEBSITE';
  if (noSite) return `<span class="pill-nosite">NO SITE</span>`;
  if (lead.website_url) {
    let domain = lead.website_url;
    try { domain = new URL(lead.website_url).hostname.replace(/^www\./, ''); } catch {}
    return `<a class="pill-hassite" href="${lead.website_url}" target="_blank" title="${lead.website_url}">${domain}</a>`;
  }
  return `<span style="color:var(--text-muted);font-size:11px">—</span>`;
}

// ── Owner cell ────────────────────────────────────────────────────────────────

function ownerCell(lead) {
  if (lead.owner_name) {
    const li = lead.owner_linkedin_url
      ? `<a class="owner-li-link" href="${lead.owner_linkedin_url}" target="_blank" title="LinkedIn">↗</a>`
      : '';
    return `<div class="owner-cell">
      <span class="owner-name">${lead.owner_name}</span>${li}
    </div>`;
  }
  return `<div class="owner-cell">
    <button class="btn-find-owner" data-id="${lead.id}">Find →</button>
  </div>`;
}

// ── Row builder ───────────────────────────────────────────────────────────────

function buildRow(lead) {
  const phone = lead.phone
    ? `<a href="tel:${lead.phone}">${lead.phone}</a>`
    : '—';
  const rating = lead.rating
    ? `<span class="star">★</span> ${parseFloat(lead.rating).toFixed(1)}`
    : '—';

  return `<tr data-id="${lead.id}">
    <td class="col-score">${scoreBar(lead.score)}</td>
    <td class="col-name td-name">${escHtml(lead.name || '—')}</td>
    <td class="col-cat  td-cat">${escHtml(lead.category || '—')}</td>
    <td class="col-web">${webPill(lead)}</td>
    <td class="col-rev">${lead.review_count ?? '—'}</td>
    <td class="col-rat rating-cell">${rating}</td>
    <td class="col-phone phone-cell">${phone}</td>
    <td class="col-owner">${ownerCell(lead)}</td>
    <td class="col-act action-cell">
      <button class="btn-icon enrich" data-id="${lead.id}" title="Enrich">✦</button>
      <a class="btn-icon" href="${lead.maps_url || '#'}" target="_blank" title="Open in Maps">↗</a>
    </td>
  </tr>`;
}

function escHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// ── Render ────────────────────────────────────────────────────────────────────

export function renderTable() {
  const tbody   = document.getElementById('results-body');
  const countEl = document.getElementById('results-count');
  const empty   = document.getElementById('empty-state');
  const noyet   = document.getElementById('no-results-yet');
  const scan    = document.getElementById('scan-state');
  const wrap    = document.getElementById('table-wrap');

  if (noyet) noyet.classList.add('hidden');
  if (scan)  scan.classList.add('hidden');

  const visible = sorted(allLeads.filter(passesFilter));

  if (!allLeads.length) {
    if (empty) empty.classList.add('hidden');
    return;
  }

  if (countEl) countEl.textContent = `${visible.length} lead${visible.length !== 1 ? 's' : ''}`;

  // Update export button count
  const expBtn = document.getElementById('export-csv-btn');
  if (expBtn) expBtn.textContent = `Export CSV (${visible.length})`;

  if (!visible.length) {
    if (tbody) tbody.innerHTML = '';
    if (empty) empty.classList.remove('hidden');
    return;
  }

  if (empty) empty.classList.add('hidden');
  if (tbody) tbody.innerHTML = visible.map(buildRow).join('');

  attachRowEvents(tbody);
}

function attachRowEvents(tbody) {
  if (!tbody) return;

  // Row click → open panel
  tbody.querySelectorAll('tr[data-id]').forEach(tr => {
    tr.addEventListener('click', e => {
      if (e.target.closest('button, a')) return;
      const id   = parseInt(tr.dataset.id, 10);
      const lead = allLeads.find(l => l.id === id);
      if (lead) openPanel(lead);
    });
  });

  // Enrich button
  tbody.querySelectorAll('.btn-icon.enrich').forEach(btn => {
    btn.addEventListener('click', async e => {
      e.stopPropagation();
      const id = parseInt(btn.dataset.id, 10);
      btn.textContent = '…';
      btn.disabled = true;
      try {
        const resp = await fetch(`/api/enrich/${id}`, { method: 'POST' });
        if (!resp.ok) throw new Error();
        const enriched = await resp.json();
        const idx = allLeads.findIndex(l => l.id === id);
        if (idx >= 0) allLeads[idx] = { ...allLeads[idx], ...enriched };
        renderTable();
        showToast(`Enriched: ${enriched.name || 'lead'}`, 'success');
        document.dispatchEvent(new CustomEvent('lead-enriched', { detail: allLeads[idx] }));
      } catch {
        showToast('Enrich failed', 'error');
        btn.textContent = '✦';
        btn.disabled = false;
      }
    });
  });

  // Find owner button
  tbody.querySelectorAll('.btn-find-owner').forEach(btn => {
    btn.addEventListener('click', async e => {
      e.stopPropagation();
      const id = parseInt(btn.dataset.id, 10);
      btn.textContent = 'Searching…';
      btn.disabled = true;
      try {
        const resp = await fetch(`/api/enrich/${id}`, { method: 'POST' });
        if (!resp.ok) throw new Error();
        const enriched = await resp.json();
        const idx = allLeads.findIndex(l => l.id === id);
        if (idx >= 0) allLeads[idx] = { ...allLeads[idx], ...enriched };
        renderTable();
        if (enriched.owner_name) showToast(`Owner found: ${enriched.owner_name}`, 'info');
        else showToast('No owner found on LinkedIn', 'warning');
      } catch {
        showToast('Owner search failed', 'error');
        btn.textContent = 'Find →';
        btn.disabled = false;
      }
    });
  });
}

// ── Sort headers ──────────────────────────────────────────────────────────────

export function initSortHeaders() {
  document.querySelectorAll('.data-table thead th.sortable').forEach(th => {
    th.addEventListener('click', () => {
      const col = th.dataset.col;
      if (sortCol === col) {
        sortDir = sortDir === 'asc' ? 'desc' : 'asc';
      } else {
        sortCol = col;
        sortDir = 'desc';
      }
      document.querySelectorAll('.data-table thead th').forEach(h => {
        h.classList.remove('sort-asc', 'sort-desc');
      });
      th.classList.add(sortDir === 'asc' ? 'sort-asc' : 'sort-desc');
      renderTable();
    });
  });
}

// ── Update single lead in table ───────────────────────────────────────────────

export function updateLead(updatedLead) {
  const idx = allLeads.findIndex(l => l.id === updatedLead.id);
  if (idx >= 0) {
    allLeads[idx] = { ...allLeads[idx], ...updatedLead };
    renderTable();
  }
}

// ── Show scanning state ───────────────────────────────────────────────────────

export function showScanState(query, city) {
  const noyet = document.getElementById('no-results-yet');
  const scan  = document.getElementById('scan-state');
  const empty = document.getElementById('empty-state');
  if (noyet) noyet.classList.add('hidden');
  if (empty) empty.classList.add('hidden');
  if (scan) {
    scan.classList.remove('hidden');
    const msg = scan.querySelector('.scan-state__msg');
    if (msg) msg.textContent = `Scanning Google Maps for ${query} in ${city}…`;
    const count = scan.querySelector('#scan-count');
    if (count) count.textContent = '';
  }
}

export function updateScanCount(n) {
  const el = document.getElementById('scan-count');
  if (el) el.textContent = `${n} businesses found so far…`;
}
