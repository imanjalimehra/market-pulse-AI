try {
  document.documentElement.dataset.theme = localStorage.getItem('marketpulse-theme') === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.sidebar = localStorage.getItem('marketpulse-sidebar') || 'expanded';
} catch {}
