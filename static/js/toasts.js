/* Kaya Prospector — toast notification system */

const ICONS = { success: '✓', info: 'ℹ', warning: '⚠', error: '✕' };

export function showToast(msg, type = 'info', duration = 4000) {
  const container = document.getElementById('toasts');
  if (!container) return;

  const el = document.createElement('div');
  el.className = `toast toast--${type}`;
  el.innerHTML = `<span class="toast__icon">${ICONS[type] || 'ℹ'}</span>
                  <span class="toast__msg">${msg}</span>`;
  container.appendChild(el);

  const dismiss = () => {
    el.classList.add('fade-out');
    el.addEventListener('animationend', () => el.remove(), { once: true });
  };
  setTimeout(dismiss, duration);
}
