// Applies the theme before the first paint, so that a chosen dark mode does not flash light. A file and not an inline script,
// because the content security policy allows no inline scripts.
(function () {
  var theme = null;
  try { theme = localStorage.getItem('theme'); } catch (e) {}
  if (theme !== 'light' && theme !== 'dark') {
    theme = 'light';                                                  // the site is light; dark is a choice the visitor makes
  }
  document.documentElement.setAttribute('data-theme', theme);

  // Starts loading the code and the data of this page now, and not only once the app runs. The build writes the list
  // (build/split-snapshot.mjs); without it, the app loads the same files a little later.
  var early = document.currentScript && document.currentScript.getAttribute('data-early');
  var files = early ? JSON.parse(early)[location.pathname.replace(/(.)\/$/, '$1')] || [] : [];
  var data = window.__earlyData = {};                                 // address -> answer; src/lib/data.ts takes it from here
  files.forEach(function (file) {
    if (!/\.js$/.test(file)) {                                        // not <link rel="preload">: Safari then loads it twice
      data[file] = fetch(file);
      data[file].catch(function () {});                               // the app shows the error
      return;
    }
    var link = document.createElement('link');
    link.rel = 'modulepreload';
    link.crossOrigin = 'anonymous';
    link.href = file;
    document.head.appendChild(link);
  });
})();
