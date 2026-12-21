// Applies the theme before the first paint, so that dark mode does not flash light. A file and not an inline script,
// because the content security policy allows no inline scripts.
(function () {
  var theme = null;
  try { theme = localStorage.getItem('theme'); } catch (e) {}
  if (theme !== 'light' && theme !== 'dark') {
    theme = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
  document.documentElement.setAttribute('data-theme', theme);

  // Starts loading the code and the data of this page now, and not only once the app runs. The build writes the list
  // (build/split-snapshot.mjs); without it, the app loads the same files a little later.
  var early = document.currentScript && document.currentScript.getAttribute('data-early');
  var files = early ? JSON.parse(early)[location.pathname.replace(/(.)\/$/, '$1')] || [] : [];
  files.forEach(function (file) {
    var link = document.createElement('link');
    var isCode = /\.js$/.test(file);
    link.rel = isCode ? 'modulepreload' : 'preload';
    if (!isCode) link.as = 'fetch';
    link.crossOrigin = 'anonymous';
    link.href = file;
    document.head.appendChild(link);
  });
})();
