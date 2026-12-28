// Theme before the first paint (classic script, no flash): what the user chose
// with the button, else what the system asks for. js/theme.js changes it.
(() => {
  let theme = null;
  try { theme = localStorage.getItem("ams.theme"); } catch { /* private window */ }
  if (theme !== "light" && theme !== "dark") theme = matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  document.documentElement.dataset.theme = theme;
})();
