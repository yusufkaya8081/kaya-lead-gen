/* Kaya Prospector — lead detail side panel */

import { showToast } from './toasts.js';

let _currentLead = null;

function scoreClass(s) {
  if (s >= 70) return 'high';
  if (s >= 40) return 'mid';
  return 'low';
}

function scoreLabel(s) {
  if (s >= 70) return 'Strong lead';
  if (s >= 40) return 'Moderate';
  return 'Weak lead';
}

export function openPanel(lead) {
  _currentLead = lead;
  const panel    = document.getElementById('lead-panel');
  const backdrop = document.getElementById('panel-backdrop');
  renderPanel(lead);
  panel.classList.add('open');
  backdrop.classList.add('open');
}

export function closePanel() {
  const panel    = document.getElementById('lead-panel');
  const backdrop = document.getElementById('panel-backdrop');
  panel.classList.remove('open');
  backdrop.classList.remove('open');
  _currentLead = null;
}

function renderPanel(lead) {
  const score = lead.score ?? null;
  const sc    = score !== null ? scoreClass(score) : 'mid';
  const pct   = score !== null ? Math.min(100, score) : 0;

  const hasWeb = lead.has_website === 0 || lead.website_status === 'NO_WEBSITE';
  const domain = lead.website_url
    ? new URL(lead.website_url).hostname.replace(/^www\./, '')
    : null;

  const stars = lead.rating
    ? '★ ' + parseFloat(lead.rating).toFixed(1)
    : '—';

  document.getElementById('panel-title').textContent = lead.name || 'Lead Detail';

  document.getElementById('panel-score-fill').style.width = pct + '%';
  document.getElementById('panel-score-fill').className  = `panel-score-fill panel-score-fill--${sc}`;
  document.getElementById('panel-score-num').textContent  = score !== null ? score : '—';
  document.getElementById('panel-score-lbl').textContent  = score !== null ? scoreLabel(score) : '';

  // Signals bar
  const signals = [];
  if (hasWeb) signals.push('<span class="pill-nosite" style="font-size:11px">NO SITE</span>');
  if (lead.rating) signals.push(`<span class="panel-signal-item"><span class="star">★</span> ${parseFloat(lead.rating).toFixed(1)}</span>`);
  if (lead.review_count) signals.push(`<span class="panel-signal-item">${lead.review_count} reviews</span>`);
  document.getElementById('panel-signals').innerHTML = signals.join('<span style="color:var(--text-muted)">·</span>');

  // Fields
  setField('pf-address',  lead.address,          '📍');
  setField('pf-phone',    lead.phone ? `<a href="tel:${lead.phone}">${lead.phone}</a>` : null, '📞');
  setField('pf-website',  domain ? `<a href="${lead.website_url}" target="_blank">${domain}</a>` : null, '🌐');
  setField('pf-owner',
    lead.owner_name
      ? lead.owner_linkedin_url
          ? `${lead.owner_name} <a href="${lead.owner_linkedin_url}" target="_blank" title="LinkedIn">↗</a>`
          : lead.owner_name
      : null,
    '👤');
  setField('pf-email',
    lead.email_found
      ? `${lead.email_found}<span style="color:var(--text-muted);font-size:11px;margin-left:6px">(${lead.email_confidence || ''})</span>`
      : null,
    '✉');

  // Why this lead
  const whyEl = document.getElementById('panel-why-text');
  whyEl.textContent = lead.score_reason || lead.pitch_text || 'Run enrichment to generate insight.';

  // Enrich button
  const enrichBtn = document.getElementById('panel-enrich-btn');
  enrichBtn.onclick = () => enrichCurrentLead();
  enrichBtn.disabled = false;
  enrichBtn.textContent = 'Enrich ✦';

  // Footer links
  document.getElementById('panel-maps-link').href   = lead.maps_url || '#';
  document.getElementById('panel-maps-link').target = '_blank';
  document.getElementById('panel-copy-btn').onclick = () => copyLead(lead);
}

function setField(id, value, icon) {
  const el = document.getElementById(id);
  if (!el) return;
  const valEl = el.querySelector('.panel-field__value');
  if (value) {
    valEl.innerHTML = value;
    valEl.classList.remove('muted');
  } else {
    valEl.textContent = 'Not found';
    valEl.classList.add('muted');
  }
}

async function enrichCurrentLead() {
  if (!_currentLead?.id) return;
  const btn = document.getElementById('panel-enrich-btn');
  btn.disabled = true;
  btn.innerHTML = '<span class="field-spinner"></span> Enriching…';

  // Set fields to loading state
  ['pf-phone', 'pf-website', 'pf-owner', 'pf-email'].forEach(id => {
    const el = document.getElementById(id);
    if (el) {
      const v = el.querySelector('.panel-field__value');
      if (!v.textContent || v.textContent === 'Not found') {
        v.innerHTML = '<span class="field-spinner"></span>';
      }
    }
  });

  try {
    const resp = await fetch(`/api/enrich/${_currentLead.id}`, { method: 'POST' });
    if (!resp.ok) throw new Error('Enrich failed');
    const enriched = await resp.json();
    _currentLead = { ..._currentLead, ...enriched };
    renderPanel(_currentLead);
    showToast('Enrichment complete', 'success');

    // Dispatch event so table row updates
    document.dispatchEvent(new CustomEvent('lead-enriched', { detail: _currentLead }));
  } catch {
    showToast('Enrichment failed — try again', 'error');
    btn.disabled = false;
    btn.textContent = 'Enrich ✦';
  }
}

function copyLead(lead) {
  const lines = [
    lead.name,
    lead.category,
    lead.phone,
    lead.website_url,
    lead.email_found,
    lead.owner_name,
    lead.owner_linkedin_url,
    lead.address,
    lead.maps_url,
  ].filter(Boolean).join('\n');
  navigator.clipboard.writeText(lines).then(() => showToast('Copied to clipboard', 'success'));
}

export function updatePanelLead(updatedLead) {
  if (_currentLead?.id === updatedLead.id) {
    _currentLead = { ..._currentLead, ...updatedLead };
    renderPanel(_currentLead);
  }
}
