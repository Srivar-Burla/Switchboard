/* "About & how to use": the page side. Shared by DeckDrop, Clearflow, Switchboard, Sutreum and
 * Tarkis (same file in each; keep the copies identical and put app-specific words in the call).
 *
 *   LwAbout.init({
 *     slot: element,            // where the "About" button goes (usually the top bar); optional
 *     name: "DeckDrop",
 *     version: "3.5" | () => Promise<string>,
 *     tagline: "HTML in, PowerPoint out.",      // one line: what the app is
 *     what: ["...", ...],                       // what it does, 3-5 short lines
 *     steps: [["Title", "detail"], ...],        // how to use it, in order
 *     keys: [["Ctrl+S", "Save"], ...],          // optional shortcuts; "Mod" shows ⌘ on a Mac, Ctrl elsewhere
 *     tips: ["...", ...],                       // optional "good to know"
 *     repo: "Srivar-Burla/DeckDrop",            // optional GitHub owner/name (leave out for a private repo)
 *     license: "MIT",
 *     openLink: url => {},                      // how this app opens a web page (pywebview has no target=_blank)
 *     updates: () => {},                        // optional: opens the app's update check
 *   })
 *
 * Any of tagline, what, steps, keys and tips may be a function, read each time the card opens.
 * Opens from the button, F1, or "?" when no text box has focus. LwAbout.open() opens it from code.
 * Styles use Linework tokens and components (lw-btn, lw-dialog, lw-scrim). */
(function () {
  "use strict";
  let o = null, scrim = null, lastFocus = null, ver = "";
  const isMac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);

  const css = `
.lwa-dialog { max-width: 560px; max-height: calc(100vh - 2 * var(--space-5)); padding: 0; gap: 0; overflow: hidden; }
.lwa-head { padding: var(--space-5) var(--space-5) var(--space-4); border-bottom: var(--stroke-hair) solid var(--line); }
.lwa-name { margin: 0; display: flex; align-items: baseline; gap: var(--space-2); font: 500 20px/28px var(--font-sans); letter-spacing: -0.015em; color: var(--ink); }
.lwa-ver { font: 400 11px/16px var(--font-mono); color: var(--ink-muted); padding: 1px 6px; border-radius: var(--radius-full); background: var(--surface-sunken); }
.lwa-tag { margin: var(--space-1) 0 0; color: var(--ink-muted); font: 400 14px/22px var(--font-sans); }
.lwa-tag em { font-family: var(--font-serif); font-style: italic; color: var(--ink); }
.lwa-body { overflow: auto; padding: var(--space-2) var(--space-5) var(--space-4); }
.lwa-h { margin: var(--space-4) 0 var(--space-2); font: 400 11px/16px var(--font-mono); letter-spacing: .04em; text-transform: uppercase; color: var(--ink-faint); }
.lwa-list { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: var(--space-2); }
.lwa-list li { position: relative; padding-left: var(--space-4); color: var(--ink); font-size: 14px; line-height: 21px; }
.lwa-list li::before { content: ""; position: absolute; left: 2px; top: 9px; width: 5px; height: 5px; border-radius: var(--radius-full); background: var(--ink-faint); }
.lwa-steps { margin: 0; padding: 0; list-style: none; counter-reset: lwa; display: flex; flex-direction: column; gap: var(--space-3); }
.lwa-steps li { counter-increment: lwa; display: grid; grid-template-columns: 24px 1fr; column-gap: var(--space-3); }
.lwa-steps li::before { content: counter(lwa); grid-row: span 2; width: 22px; height: 22px; border-radius: var(--radius-full); box-shadow: inset 0 0 0 var(--stroke-hair) var(--line-control); display: grid; place-items: center; font: 400 11px/22px var(--font-mono); color: var(--ink-muted); text-align: center; }
.lwa-st { color: var(--ink); font: 500 14px/22px var(--font-sans); }
.lwa-sd { color: var(--ink-muted); font-size: 13px; line-height: 20px; }
.lwa-keys { display: grid; grid-template-columns: max-content 1fr; gap: var(--space-2) var(--space-4); align-items: baseline; margin: 0; }
.lwa-keys dt { margin: 0; }
.lwa-keys dd { margin: 0; color: var(--ink-muted); font-size: 13px; line-height: 20px; }
.lwa-kbd { display: inline-block; min-width: 18px; padding: 1px 6px; border-radius: var(--radius-sm); background: var(--surface-sunken); box-shadow: inset 0 0 0 var(--stroke-hair) var(--line); font: 400 12px/18px var(--font-mono); color: var(--ink); text-align: center; }
.lwa-tips li { color: var(--ink-muted); font-size: 13px; line-height: 20px; }
.lwa-foot { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); padding: var(--space-3) var(--space-5); border-top: var(--stroke-hair) solid var(--line); background: var(--surface); }
.lwa-meta { color: var(--ink-faint); font: 400 12px/18px var(--font-sans); }
.lwa-meta button { border: 0; padding: 0; background: none; font: inherit; color: var(--ink-muted); cursor: pointer; text-decoration: underline; text-underline-offset: 2px; text-decoration-color: var(--line-control); }
.lwa-meta button:hover { color: var(--ink); }
.lwa-right { display: flex; gap: var(--space-2); flex: none; }
`;

  function h(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function button(label, kind, onClick) {
    const b = h("button", "lw-btn lw-btn-sm lw-btn-" + kind, label);
    b.type = "button";
    b.addEventListener("click", onClick);
    return b;
  }
  // "Mod+Shift+S" -> ⌘⇧S on a Mac, Ctrl+Shift+S elsewhere. Plain strings pass through.
  function keyLabel(k) {
    if (!/Mod/.test(k)) return k;
    if (!isMac) return k.replace(/Mod/g, "Ctrl");
    return k.replace(/Mod\+?/g, "⌘").replace(/Shift\+?/g, "⇧").replace(/Alt\+?|Option\+?/g, "⌥").replace(/Enter/g, "Return");
  }
  function keyChips(k) {
    const dt = h("dt");
    keyLabel(k).split(/\s+or\s+|\s*\/\s*/).forEach((part, i) => {
      if (i) dt.append(" or ");
      dt.append(h("span", "lwa-kbd", part));
    });
    return dt;
  }
  // The tagline may wrap one word in *stars* for Linework's serif accent.
  function tagline(text) {
    const p = h("p", "lwa-tag");
    String(text || "").split(/(\*[^*]+\*)/).forEach(s => {
      if (/^\*[^*]+\*$/.test(s)) p.append(h("em", null, s.slice(1, -1)));
      else if (s) p.append(s);
    });
    return p;
  }

  function close() {
    if (!scrim) return;
    scrim.remove(); scrim = null;
    document.removeEventListener("keydown", onDialogKey, true);
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }
  function onDialogKey(e) {
    if (e.key === "Escape") { e.stopPropagation(); e.preventDefault(); close(); }
  }

  async function open() {
    if (!o) return;
    if (scrim) return close();
    if (typeof o.version === "function") { try { ver = String(await o.version() || ""); } catch (e) {} }
    else ver = String(o.version || "");
    const v = x => (typeof x === "function" ? x() : x);
    const c = { tagline: v(o.tagline), what: v(o.what), steps: v(o.steps), keys: v(o.keys), tips: v(o.tips) };
    lastFocus = document.activeElement;
    scrim = h("div", "lw-scrim");
    const d = h("div", "lw-dialog lwa-dialog");
    d.setAttribute("role", "dialog");
    d.setAttribute("aria-modal", "true");
    d.setAttribute("aria-label", "About " + o.name);

    const head = h("div", "lwa-head");
    const title = h("h2", "lwa-name", o.name);
    if (ver) title.append(h("span", "lwa-ver", "v" + ver.replace(/^v/, "")));
    head.append(title, tagline(c.tagline));

    const body = h("div", "lwa-body");
    const section = (label, el) => { body.append(h("h3", "lwa-h", label), el); };
    if (c.what && c.what.length) {
      const ul = h("ul", "lwa-list");
      c.what.forEach(t => ul.append(h("li", null, t)));
      section("What it does", ul);
    }
    if (c.steps && c.steps.length) {
      const ol = h("ol", "lwa-steps");
      c.steps.forEach(([t, dsc]) => {
        const li = h("li");
        li.append(h("span", "lwa-st", t));
        if (dsc) li.append(h("span", "lwa-sd", dsc));
        ol.append(li);
      });
      section("How to use it", ol);
    }
    if (c.keys && c.keys.length) {
      const dl = h("dl", "lwa-keys");
      c.keys.forEach(([k, what]) => dl.append(keyChips(k), h("dd", null, what)));
      section("Shortcuts", dl);
    }
    if (c.tips && c.tips.length) {
      const ul = h("ul", "lwa-list lwa-tips");
      c.tips.forEach(t => ul.append(h("li", null, t)));
      section("Good to know", ul);
    }

    const foot = h("div", "lwa-foot");
    const meta = h("span", "lwa-meta");
    meta.append(`${o.license || "MIT"} license`);
    if (o.repo) {
      meta.append(" · Open source on ");
      const gh = h("button", null, "GitHub");
      gh.type = "button";
      gh.addEventListener("click", () => link(`https://github.com/${o.repo}`));
      meta.append(gh);
    }
    const right = h("div", "lwa-right");
    if (o.updates) right.append(button("Check for updates", "ghost", () => { close(); o.updates(); }));
    right.append(button("Close", "secondary", close));
    foot.append(meta, right);

    d.append(head, body, foot);
    scrim.append(d);
    scrim.addEventListener("mousedown", e => { if (e.target === scrim) close(); });
    document.addEventListener("keydown", onDialogKey, true);
    document.body.append(scrim);
    right.lastChild.focus();
  }

  function link(url) {
    if (o.openLink) { try { o.openLink(url); return; } catch (e) {} }
    window.open(url, "_blank", "noopener");
  }

  function typing(t) {
    return t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
  }

  function init(opts) {
    o = opts;
    const style = h("style");
    style.textContent = css;
    document.head.append(style);
    if (o.slot) {
      const b = button("About", "ghost", open);
      b.title = `What ${o.name} does and how to use it (F1)`;
      b.classList.add("lwa-btn");
      o.slot.append(b);
    }
    document.addEventListener("keydown", e => {
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "F1" || (e.key === "?" && !typing(e.target))) {
        if (e.key === "?" && document.querySelector(".lw-scrim") && !scrim) return;  // another dialog is up
        e.preventDefault();
        open();
      }
    });
  }

  window.LwAbout = { init, open, close };
})();
