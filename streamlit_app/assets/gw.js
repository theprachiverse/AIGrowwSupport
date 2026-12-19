/* Theme switch for the Streamlit app. Runs once per page load (Streamlit re-inserts this on reruns; the guard keeps one listener).
   The choice lives in localStorage and on the html element as data-gw (light or dark); every colour in gw.css reads that
   attribute, so the switch is instant and needs no Streamlit rerun (which would also drop the session). */
(function () {
  var KEY = "growwai-theme", root = document.documentElement;
  function read() { try { var v = localStorage.getItem(KEY); return v === "light" || v === "dark" ? v : null; } catch (e) { return null; } }
  function sync() {
    var m = root.getAttribute("data-gw") || "dark";
    document.querySelectorAll(".gw-seg button").forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-mode") === m)); });
  }
  root.setAttribute("data-gw", read() || "dark");
  if (!window.__gwThemeBound) {
    window.__gwThemeBound = true;
    document.addEventListener("click", function (e) {
      var b = e.target && e.target.closest ? e.target.closest(".gw-seg button") : null;
      if (!b) return;
      var m = b.getAttribute("data-mode");
      root.setAttribute("data-gw", m);
      try { localStorage.setItem(KEY, m); } catch (err) { /* private mode: the choice lasts for this tab only */ }
      sync();
    });
  }
  sync();
  setTimeout(sync, 400);
})();
