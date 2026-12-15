/* In-app updates: the page side. Shared by DeckDrop, Clearflow and Switchboard (same file in each).
 *
 *   LwUpdates.init({
 *     call: (name, arg) => Promise,  // name: state | check | install | set_auto | open_page
 *     slot: element,                 // where the "Updates" button goes (usually the top bar)
 *     banner: element,               // optional: where the "new version" card goes on the main page
 *   })
 *
 * The app's Python side (updater.py) talks to GitHub and installs; this file decides when to look
 * (4 s after opening, then every 6 hours, and again when the window comes back after an hour),
 * tells the person about a new version (a toast, the card on the page and a dot on the button),
 * and shows the update card: what's new, then Update now / Later.
 * Styles use Linework tokens and components (lw-btn, lw-switch, lw-dialog, lw-scrim). */
(function () {
  "use strict";
  const HOUR = 3600 * 1000;
  let opts = null, st = null, btn = null, card = null, toastEl = null;
  let announcedVersion = "", announcedAt = 0, checking = false, timer = null;

  const css = `
.lwu-btn { position: relative; }
.lwu-dot { position: absolute; top: 5px; right: 5px; width: 7px; height: 7px; border-radius: var(--radius-full); background: var(--info); box-shadow: 0 0 0 2px var(--surface); }
.lwu-ver { font-family: var(--font-mono); font-size: 11px; color: var(--ink-muted); }
.lwu-dialog { max-width: 480px; }
.lwu-head { display: flex; gap: var(--space-3); align-items: flex-start; }
.lwu-title { margin: 0; font: 500 17px/24px var(--font-sans); letter-spacing: -0.01em; color: var(--ink); }
.lwu-sub { margin: 2px 0 0; color: var(--ink-muted); font-size: 13px; line-height: 20px; }
.lwu-label { margin: var(--space-2) 0 0; font: 400 11px/16px var(--font-mono); letter-spacing: .04em; text-transform: uppercase; color: var(--ink-faint); }
.lwu-notes { margin: 0; max-height: 180px; overflow: auto; padding: var(--space-3) var(--space-4); border-radius: var(--radius-md); background: var(--surface-sunken); color: var(--ink); font: 400 13px/20px var(--font-sans); white-space: pre-wrap; overflow-wrap: anywhere; }
.lwu-status { margin: 0; min-height: 20px; color: var(--ink-muted); font-size: 13px; line-height: 20px; }
.lwu-status[data-tone="error"] { color: var(--danger); }
.lwu-rowline { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); padding: var(--space-3) 0; border-top: var(--stroke-hair) solid var(--line); }
.lwu-rowline:first-of-type { border-top: 0; }
.lwu-k { color: var(--ink); font-size: 13px; line-height: 20px; }
.lwu-v { color: var(--ink-muted); font-size: 13px; line-height: 20px; text-align: right; }
.lwu-actions { justify-content: space-between; align-items: center; }
.lwu-actions .lwu-right { display: flex; gap: var(--space-2); }
.lwu-spin { display: inline-block; width: 12px; height: 12px; margin-right: 6px; vertical-align: -2px; border-radius: 50%; border: 1.5px solid var(--line); border-top-color: var(--ink-muted); animation: lwu-spin .8s linear infinite; }
@keyframes lwu-spin { to { transform: rotate(360deg); } }
.lwu-toast { position: fixed; right: var(--space-5); bottom: var(--space-5); z-index: 60; width: 320px; box-sizing: border-box; display: flex; gap: var(--space-3); align-items: flex-start; padding: var(--space-3) var(--space-4); border-radius: var(--radius-lg); background: var(--surface); box-shadow: var(--shadow-overlay); cursor: pointer; text-align: left; border: 0; font: inherit; color: inherit; animation: lw-fade var(--dur-base) var(--ease-sheet) both, lwu-rise var(--dur-slow) var(--ease-sheet) both; }
.lwu-toast[data-tone="error"] .lwu-toast-title { color: var(--danger); }
.lwu-toast-title { display: block; color: var(--ink); font: 500 13px/20px var(--font-sans); }
.lwu-toast-body { display: block; color: var(--ink-muted); font-size: 13px; line-height: 20px; }
.lwu-toast-x { margin-left: auto; flex: none; width: 22px; height: 22px; border: 0; padding: 0; background: none; color: var(--ink-faint); border-radius: var(--radius-sm); cursor: pointer; font-size: 16px; line-height: 22px; }
.lwu-toast-x:hover { color: var(--ink); background: var(--surface-hover); }
@keyframes lwu-rise { from { transform: translateY(8px); } }
.lwu-banner { display: flex; align-items: center; gap: var(--space-4); padding: var(--space-3) var(--space-4); margin: 0 0 var(--space-4); border-radius: var(--radius-lg); background: var(--surface); box-shadow: var(--shadow-card); animation: lw-fade var(--dur-base) var(--ease-out) both; }
.lwu-banner-text { flex: 1; min-width: 0; color: var(--ink-muted); font-size: 13px; line-height: 20px; }
.lwu-banner-text b { color: var(--ink); font-weight: 500; }
@media (prefers-reduced-motion: reduce) { .lwu-toast, .lwu-banner { animation: lw-fade var(--dur-fast) linear both; } .lwu-spin { animation: none; } }
`;

  function h(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function button(label, kind, onClick) {
    const b = h("button", "lw-btn lw-btn-" + kind, label);
    b.type = "button";
    b.addEventListener("click", onClick);
    return b;
  }
  const name = () => (st && st.name) || "The app";
  const ago = t => {
    if (!t) return "Not yet";
    const m = Math.round((Date.now() / 1000 - t) / 60);
    if (m < 1) return "Just now";
    if (m < 60) return m + (m === 1 ? " minute ago" : " minutes ago");
    const hrs = Math.round(m / 60);
    return hrs + (hrs === 1 ? " hour ago" : " hours ago");
  };

  // ---------- toast ----------
  function toast(title, body, { tone = "", ms = 6000, onClick = null } = {}) {
    if (toastEl) toastEl.remove();
    const t = h("div", "lwu-toast");
    t.setAttribute("role", "status");
    if (tone) t.dataset.tone = tone;
    const text = h("span");
    text.append(h("span", "lwu-toast-title", title), h("span", "lwu-toast-body", body));
    const x = h("button", "lwu-toast-x", "×");
    x.type = "button";
    x.setAttribute("aria-label", "Dismiss");
    x.addEventListener("click", e => { e.stopPropagation(); t.remove(); });
    t.append(text, x);
    t.addEventListener("click", () => { t.remove(); if (onClick) onClick(); });
    document.body.append(t);
    toastEl = t;
    if (ms) setTimeout(() => { if (toastEl === t) t.remove(); }, ms);
  }

  // ---------- the button in the top bar ----------
  function paintButton() {
    if (!btn) return;
    btn.querySelector(".lwu-dot").hidden = !(st && st.available);
    btn.title = st && st.available ? `${name()} ${st.available.version} is ready` : "Updates";
  }

  // ---------- the card on the main page ----------
  function paintBanner() {
    if (!opts.banner) return;
    const show = st && st.available && opts.banner.dataset.dismissed !== st.available.version;
    if (!show) { if (card) { card.remove(); card = null; } return; }
    if (card && card.dataset.version === st.available.version) return;
    if (card) card.remove();
    card = h("div", "lwu-banner");
    card.dataset.version = st.available.version;
    card.setAttribute("role", "status");
    const text = h("span", "lwu-banner-text");
    text.append(h("b", null, `${name()} ${st.available.version} is ready. `), "See what's new and update in about a minute.");
    card.append(text,
      button("Later", "ghost lw-btn-sm", () => { opts.banner.dataset.dismissed = st.available.version; paintBanner(); }),
      button("See what's new", "secondary lw-btn-sm", openCard));
    opts.banner.prepend(card);
  }

  // ---------- the dialog: settings, or the update card ----------
  let scrim = null;
  function close() {
    if (!scrim || scrim.dataset.busy) return;
    scrim.remove(); scrim = null;
    document.removeEventListener("keydown", onKey);
  }
  function onKey(e) { if (e.key === "Escape") close(); }
  function dialog(build) {
    if (scrim) scrim.remove();
    if (toastEl) { toastEl.remove(); toastEl = null; }
    scrim = h("div", "lw-scrim");
    const d = h("div", "lw-dialog lwu-dialog");
    d.setAttribute("role", "dialog");
    d.setAttribute("aria-modal", "true");
    scrim.append(d);
    scrim.addEventListener("mousedown", e => { if (e.target === scrim) close(); });
    document.addEventListener("keydown", onKey);
    build(d);
    document.body.append(scrim);
    const first = d.querySelector(".lw-btn-primary") || d.querySelector("button");
    if (first) first.focus();
  }

  function openCard() {
    if (!st) return;
    if (!st.available) return openSettings();
    const r = st.available;
    dialog(d => {
      const head = h("div", "lwu-head");
      const words = h("div");
      words.append(h("h2", "lwu-title", `${name()} ${r.version} is ready`),
                   h("p", "lwu-sub", `You have ${st.version}. Updating takes about a minute, then ${name()} opens again.`));
      head.append(words);
      const notes = h("pre", "lwu-notes", (r.notes || "").trim() || "No notes for this release.");
      const status = h("p", "lwu-status",
        st.can_install ? "Your settings and files stay as they are." : st.why_not);
      if (!st.can_install) status.dataset.tone = "error";
      const actions = h("div", "lw-dialog-actions lwu-actions");
      const right = h("div", "lwu-right");
      const later = button("Later", "secondary", close);
      const go = button("Update now", "primary", async () => {
        scrim.dataset.busy = "1";
        go.disabled = later.disabled = true;
        status.removeAttribute("data-tone");
        status.innerHTML = "";
        status.append(h("span", "lwu-spin"), `Downloading ${name()} ${r.version} …`);
        let res;
        try { res = await opts.call("install"); } catch (e) { res = { error: String(e && e.message || e) }; }
        if (res && res.ok) {
          status.innerHTML = "";
          status.append(h("span", "lwu-spin"), `Installing. ${name()} closes now and opens again in about a minute.`);
          return;
        }
        delete scrim.dataset.busy;
        go.disabled = later.disabled = false;
        go.textContent = "Try again";
        status.dataset.tone = "error";
        status.textContent = (res && res.error) || "The update didn't start. Try again later.";
      });
      go.disabled = !st.can_install;
      right.append(later, go);
      actions.append(button("Release page", "ghost", () => opts.call("open_page", r.page)), right);
      d.append(head, h("p", "lwu-label", "What's new"), notes, status, actions);
    });
  }

  function openSettings() {
    dialog(d => {
      d.append(h("h2", "lwu-title", "Updates"));
      const rows = h("div");
      const line = (k, v) => { const r = h("div", "lwu-rowline"); r.append(h("span", "lwu-k", k), v); rows.append(r); return r; };
      line("Version", h("span", "lwu-v lwu-ver", st ? st.version : ""));
      const when = h("span", "lwu-v", st && st.error ? "Couldn't reach GitHub" : ago(st && st.last_checked));
      line("Last checked", when);
      const sw = h("button", "lw-switch");
      sw.type = "button";
      sw.setAttribute("role", "switch");
      sw.setAttribute("aria-checked", st && st.auto ? "true" : "false");
      sw.innerHTML = '<span class="lw-switch-track"><span class="lw-switch-thumb"></span></span>';
      sw.addEventListener("click", async () => {
        const on = sw.getAttribute("aria-checked") !== "true";
        sw.setAttribute("aria-checked", on ? "true" : "false");
        st = await opts.call("set_auto", on);
        schedule();
      });
      line("Check for updates automatically", sw);
      const status = h("p", "lwu-status", "New versions come from GitHub Releases. Nothing else is sent.");
      const actions = h("div", "lw-dialog-actions lwu-actions");
      const right = h("div", "lwu-right");
      const now = button("Check now", "primary", async () => {
        now.disabled = true;
        status.removeAttribute("data-tone");
        status.innerHTML = "";
        status.append(h("span", "lwu-spin"), "Checking …");
        const res = await check(true);
        now.disabled = false;
        if (!res) return;
        when.textContent = res.result === "error" ? "Couldn't reach GitHub" : ago(res.last_checked);
        if (res.result === "newer") { close(); openCard(); return; }
        if (res.result === "error") { status.dataset.tone = "error"; status.textContent = "GitHub didn't answer. Check your internet connection and try again."; }
        else status.textContent = `${name()} is up to date (${res.version}).`;
      });
      right.append(button("Close", "secondary", close), now);
      actions.append(button("Releases", "ghost", () => opts.call("open_page", `https://github.com/${st.repo}/releases`)), right);
      d.append(rows, status, actions);
    });
  }

  // ---------- checking ----------
  function apply(next) {
    st = next;
    paintButton();
    paintBanner();
  }

  async function check(manual) {
    if (checking) return null;
    checking = true;
    let res;
    try { res = await opts.call("check"); } catch (e) { res = null; }
    checking = false;
    if (!res) return null;
    apply(res);
    if (res.result === "newer" && !manual) {
      const v = res.available.version;
      if (v !== announcedVersion || Date.now() - announcedAt > 20 * HOUR) {
        announcedVersion = v; announcedAt = Date.now();
        if (!scrim) toast(`${name()} ${v} is ready`, "Click here to see what's new and update. It takes about a minute.",
                          { ms: 20000, onClick: openCard });
      }
    }
    return res;
  }

  function schedule() {
    clearInterval(timer);
    timer = null;
    if (st && st.auto) timer = setInterval(() => check(false), 6 * HOUR);
  }

  function stale() {
    if (!st || !st.auto || document.hidden) return;
    if (Date.now() / 1000 - (st.last_checked || 0) > 3600) check(false);
  }

  async function init(o) {
    opts = o;
    const style = h("style");
    style.textContent = css;
    document.head.append(style);
    try { st = await opts.call("state"); } catch (e) { return; }
    if (!st) return;
    if (opts.slot) {
      btn = h("button", "lw-btn lw-btn-ghost lw-btn-sm lwu-btn", "Updates");
      btn.type = "button";
      const dot = h("span", "lwu-dot");
      dot.hidden = true;
      btn.append(dot);
      btn.addEventListener("click", () => (st && st.available ? openCard() : openSettings()));
      opts.slot.append(btn);
    }
    apply(st);
    const rep = st.report;
    if (rep && rep.ok) toast(`Updated to ${name()} ${st.version}`, "Your settings and files are unchanged.", { ms: 7000 });
    else if (rep) toast("The update didn't finish", `${name()} ${st.version} is still installed. update.log in the ${name()} folder says why.`, { tone: "error", ms: 12000 });
    if (st.auto) setTimeout(() => check(false), 4000);
    schedule();
    document.addEventListener("visibilitychange", stale);
    window.addEventListener("focus", stale);
  }

  window.LwUpdates = { init, open: () => (st && st.available ? openCard() : openSettings()), check: () => check(true) };
})();
