/* Theme switch for the Streamlit app. Light is the default.
   The choice lives in localStorage and on the html element as data-gw (light or dark); every colour in gw.css reads that
   attribute, so the switch is instant and needs no Streamlit rerun (a rerun would also drop the session).
   Streamlit can re-render the sidebar on any rerun or page change, so a MutationObserver re-applies the pressed state to
   whatever switch is on the page, and the storage event keeps a second open tab in step. */
(function () {
  var KEY = "growwai-theme", root = document.documentElement;
  function read() { try { var v = localStorage.getItem(KEY); return v === "light" || v === "dark" ? v : null; } catch (e) { return null; } }
  function apply(mode) { root.setAttribute("data-gw", mode); }
  function sync() {
    var m = root.getAttribute("data-gw") || "light";
    document.querySelectorAll(".gw-seg button").forEach(function (b) {
      var on = String(b.getAttribute("data-mode") === m);
      if (b.getAttribute("aria-pressed") !== on) { b.setAttribute("aria-pressed", on); }
    });
  }
  apply(read() || root.getAttribute("data-gw") || "light");
  if (!window.__gwThemeBound) {
    window.__gwThemeBound = true;
    document.addEventListener("click", function (e) {
      var b = e.target && e.target.closest ? e.target.closest(".gw-seg button") : null;
      if (!b) { return; }
      var m = b.getAttribute("data-mode");
      apply(m);
      try { localStorage.setItem(KEY, m); } catch (err) { /* private mode: the choice lasts for this tab only */ }
      sync();
    });
    window.addEventListener("storage", function (e) { if (e.key === KEY && (e.newValue === "light" || e.newValue === "dark")) { apply(e.newValue); sync(); } });
    var pending = false;
    new MutationObserver(function () {
      if (pending) { return; }
      pending = true;
      window.requestAnimationFrame(function () { pending = false; sync(); });
    }).observe(document.body, { childList: true, subtree: true });
  }
  sync();
  setTimeout(sync, 400);
})();
