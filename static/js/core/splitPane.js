/**
 * AEROTEST OPS — Zero-Dependency Smooth Split-Pane Resizer
 * Supports horizontal (col-resize) and vertical (row-resize) dragging + double-click reset.
 */

export function attachVerticalSplitter(handleEl, containerEl, { minPct = 18, maxPct = 52, defaultPct = 31, onChange }) {
  if (!handleEl || !containerEl) return;
  let dragging = false;

  handleEl.addEventListener('mousedown', (e) => {
    e.preventDefault();
    dragging = true;
    handleEl.classList.add('is-dragging');
    document.body.style.cursor = 'col-resize';
  });

  handleEl.addEventListener('dblclick', () => onChange(defaultPct));

  const onMove = (e) => {
    if (!dragging) return;
    const rect = containerEl.getBoundingClientRect();
    const pct = ((e.clientX - rect.left) / Math.max(1, rect.width)) * 100;
    onChange(Math.round(Math.max(minPct, Math.min(maxPct, pct))));
  };

  const onUp = () => {
    if (!dragging) return;
    dragging = false;
    handleEl.classList.remove('is-dragging');
    document.body.style.cursor = '';
  };

  window.addEventListener('mousemove', onMove);
  window.addEventListener('mouseup', onUp);
}

export function attachHorizontalSplitter(handleEl, containerEl, { minPx = 155, maxPx = 460, defaultPx = 245, onChange }) {
  if (!handleEl || !containerEl) return;
  let dragging = false;

  handleEl.addEventListener('mousedown', (e) => {
    e.preventDefault();
    dragging = true;
    handleEl.classList.add('is-dragging');
    document.body.style.cursor = 'row-resize';
  });

  handleEl.addEventListener('dblclick', () => onChange(defaultPx));

  const onMove = (e) => {
    if (!dragging) return;
    const rect = containerEl.getBoundingClientRect();
    const bottomPx = rect.bottom - e.clientY;
    onChange(Math.round(Math.max(minPx, Math.min(maxPx, bottomPx))));
  };

  const onUp = () => {
    if (!dragging) return;
    dragging = false;
    handleEl.classList.remove('is-dragging');
    document.body.style.cursor = '';
  };

  window.addEventListener('mousemove', onMove);
  window.addEventListener('mouseup', onUp);
}
