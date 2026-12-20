/* Theme switch for the Streamlit app: Light, Dark or System (the default).
   The choice lives in localStorage ("light" or "dark"; nothing saved means System). The html element carries two attributes:
   data-gw-pref is the choice (light, dark or system) and data-gw is the theme actually shown (light or dark). Every colour in
   gw.css reads data-gw, so the switch is instant and needs no Streamlit rerun (a rerun would also drop the session). While the
   choice is System the page follows the operating system live, and gw.css repeats the dark palette under a media query so a
   dark system sees dark from the first paint, before this script has run.
   Streamlit can re-render the top bar on any rerun or page change, so a MutationObserver re-applies the pressed state to
   whatever switch is on the page, and the storage event keeps a second open tab in step. */
(function () {
  var KEY = "growwai-theme", root = document.documentElement;
  var mq = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  function read() { try { var v = localStorage.getItem(KEY); return v === "light" || v === "dark" ? v : "system"; } catch (e) { return "system"; } }
  function shown(pref) { return pref === "system" ? (mq && mq.matches ? "dark" : "light") : pref; }
  function apply(pref) { root.setAttribute("data-gw-pref", pref); root.setAttribute("data-gw", shown(pref)); }
  function sync() {
    var p = root.getAttribute("data-gw-pref") || "system";
    document.querySelectorAll(".gw-seg button").forEach(function (b) {
      var on = String(b.getAttribute("data-mode") === p);
      if (b.getAttribute("aria-pressed") !== on) { b.setAttribute("aria-pressed", on); }
    });
  }
  apply(read());
  if (!window.__gwThemeBound) {
    window.__gwThemeBound = true;
    document.addEventListener("click", function (e) {
      var b = e.target && e.target.closest ? e.target.closest(".gw-seg button") : null;
      if (!b) { return; }
      var m = b.getAttribute("data-mode");
      apply(m);
      try { if (m === "system") { localStorage.removeItem(KEY); } else { localStorage.setItem(KEY, m); } } catch (err) { /* private mode: the choice lasts for this tab only */ }
      sync();
    });
    window.addEventListener("storage", function (e) { if (e.key === KEY || e.key === null) { apply(read()); sync(); } });
    function onSystem() { if ((root.getAttribute("data-gw-pref") || "system") === "system") { apply("system"); } }
    if (mq) { if (mq.addEventListener) { mq.addEventListener("change", onSystem); } else if (mq.addListener) { mq.addListener(onSystem); } }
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
