/* MAEVON front-end core: DOM helpers, API client, router, UI primitives. Created by Mohib Ullah. */
(function () {
  "use strict";
  const M = (window.M = { pages: {}, state: { status: null } });

  // ---------- DOM helper ----------
  M.h = function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    if (tag === "button" && !(attrs && attrs.type)) el.type = "button"; // never submit a form by accident
    if (attrs) for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "dataset") Object.assign(el.dataset, v);
      else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
      else if (k === "text") el.textContent = v;
      else el.setAttribute(k, v === true ? "" : v);
    }
    M.append(el, kids);
    return el;
  };
  M.append = function (el, kids) {
    for (const k of kids.flat(Infinity)) {
      if (k == null || k === false) continue;
      el.append(k instanceof Node ? k : document.createTextNode(String(k)));
    }
    return el;
  };
  const h = M.h;
  M.icon = (name, cls) => {
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    s.setAttribute("class", "ico" + (cls ? " " + cls : ""));
    const u = document.createElementNS("http://www.w3.org/2000/svg", "use");
    u.setAttribute("href", "#i-" + name);
    s.append(u);
    return s;
  };
  M.clear = (el) => { while (el.firstChild) el.removeChild(el.firstChild); return el; };
  M.$ = (s, r) => (r || document).querySelector(s);

  // ---------- formatting ----------
  M.fmtSize = (n) => { if (n < 1024) return n + " B"; if (n < 1048576) return (n / 1024).toFixed(0) + " KB"; return (n / 1048576).toFixed(1) + " MB"; };
  const parse = (iso) => new Date(iso);
  M.fmtDate = (iso) => iso ? parse(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "";
  M.fmtTime = (iso) => iso ? parse(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) : "";
  M.ago = (iso) => {
    if (!iso) return "";
    const s = Math.max(0, (Date.now() - parse(iso)) / 1000);
    if (s < 60) return "just now";
    if (s < 3600) return Math.floor(s / 60) + " min ago";
    if (s < 86400) return Math.floor(s / 3600) + " h ago";
    if (s < 86400 * 7) return Math.floor(s / 86400) + " d ago";
    return M.fmtDate(iso);
  };
  M.plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
  M.debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

  // ---------- API ----------
  M.api = async function (method, url, body) {
    const opt = { method, headers: {} };
    if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
    let res;
    try { res = await fetch("/api" + url, opt); }
    catch (e) { throw new M.ApiError("Can't reach the MAEVON server. Is it still running?", "network"); }
    let data = null;
    try { data = await res.json(); } catch (e) { /* non-json */ }
    if (!res.ok) throw new M.ApiError((data && data.error && data.error.message) || "Something went wrong.", (data && data.error && data.error.code) || "error", res.status, data);
    return data;
  };
  M.ApiError = class extends Error { constructor(m, code, status, data) { super(m); this.code = code; this.status = status; this.data = data; } };
  M.get = (u) => M.api("GET", u); M.post = (u, b) => M.api("POST", u, b || {}); M.put = (u, b) => M.api("PUT", u, b); M.del = (u) => M.api("DELETE", u);

  // ---------- toast / modal ----------
  M.toast = function (msg, kind, ms) {
    kind = kind || "ok";
    const t = h("div", { class: "toast " + kind, role: kind === "err" ? "alert" : "status" }, M.icon(kind === "ok" ? "check" : kind === "warn" ? "alert" : "alert"), h("div", { class: "grow" }, msg));
    M.$("#toasts").append(t);
    setTimeout(() => t.remove(), ms || (kind === "err" ? 7000 : 3800));
  };
  M.err = (e) => M.toast(e && e.message ? e.message : String(e), "err");

  M.modal = function (opts) {
    const prev = document.activeElement;
    const close = (v) => { document.removeEventListener("keydown", onKey); ov.remove(); if (prev && prev.focus) prev.focus(); if (opts.onClose) opts.onClose(v); };
    const onKey = (e) => { if (e.key === "Escape") close(null); };
    const body = h("div", { class: "modal-b" }, opts.body);
    const foot = opts.footer ? h("div", { class: "modal-f" }, opts.footer(close)) : null;
    const box = h("div", { class: "modal" + (opts.wide ? " wide" : ""), role: "dialog", "aria-modal": "true", "aria-label": opts.title },
      h("div", { class: "modal-h" }, h("h2", { text: opts.title }), h("button", { class: "btn ghost icon", "aria-label": "Close", onclick: () => close(null) }, M.icon("x"))), body, foot);
    const ov = h("div", { class: "overlay", onmousedown: (e) => { if (e.target === ov) close(null); } }, box);
    document.body.append(ov);
    document.addEventListener("keydown", onKey);
    const first = box.querySelector("input,textarea,select,.btn.primary");
    if (first) setTimeout(() => first.focus(), 30);
    return { close, body, box };
  };
  M.confirm = (title, message, okLabel, danger) => new Promise((res) => {
    let done = false;
    M.modal({ title, body: h("p", { class: "sec" }, message), onClose: (v) => { if (!done) res(false); },
      footer: (close) => [h("button", { class: "btn", onclick: () => close(false) }, "Cancel"),
        h("button", { class: "btn " + (danger ? "danger" : "primary"), onclick: () => { done = true; res(true); close(true); } }, okLabel || "Confirm")] });
  });
  M.prompt = (title, label, value, placeholder) => new Promise((res) => {
    let done = false;
    const input = h("input", { class: "input", value: value || "", placeholder: placeholder || "", maxlength: 120 });
    const submit = (close) => { const v = input.value.trim(); if (!v) return input.focus(); done = true; res(v); close(v); };
    const m = M.modal({ title, body: h("div", { class: "field", style: "margin:0" }, h("label", {}, label), input), onClose: () => { if (!done) res(null); },
      footer: (close) => [h("button", { class: "btn", onclick: () => close(null) }, "Cancel"), h("button", { class: "btn primary", onclick: () => submit(close) }, "Save")] });
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") submit(m.close); });
    setTimeout(() => input.select(), 40);
  });

  // ---------- shared UI pieces ----------
  M.empty = (icon, title, text, action) => h("div", { class: "empty" }, h("div", { class: "empty-ico" }, M.icon(icon, "lg")), h("h3", { text: title }), h("p", { text }), action || null);
  M.loading = () => h("div", { class: "row", style: "padding:40px;justify-content:center" }, h("div", { class: "spinner" }), h("span", { class: "sec" }, "Loading…"));
  M.errorBox = (e, retry) => h("div", { class: "alert err" }, M.icon("alert"), h("div", { class: "grow" }, e.message || "Something went wrong."), retry ? h("button", { class: "btn sm", onclick: retry }, "Retry") : null);
  M.typeTag = (t) => h("div", { class: "type-tag " + t }, t.toUpperCase());
  M.statusBadge = (d) => {
    if (d.status === "ready") return h("span", { class: "badge ok" }, h("i", { class: "dot" }), "Ready");
    if (d.status === "failed") return h("span", { class: "badge err", title: d.error || "" }, h("i", { class: "dot" }), "Failed");
    return h("span", { class: "badge warn spin" }, h("i", { class: "dot" }), "Processing");
  };
  M.relevance = (score, label) => h("span", { class: "rel", title: "Relevance score " + score }, h("span", { class: "bar" }, h("i", { style: `width:${Math.min(100, Math.round(score * 160))}%` })), label ? label[0].toUpperCase() + label.slice(1) : "");
  M.highlight = (text, query) => {
    const terms = (query || "").toLowerCase().split(/\W+/).filter((t) => t.length > 2);
    if (!terms.length) return [text];
    const re = new RegExp("(" + terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")", "gi");
    return text.split(re).map((p, i) => (i % 2 ? h("mark", { text: p }) : p));
  };
  M.copy = async (text) => {
    try { await navigator.clipboard.writeText(text); M.toast("Copied to clipboard"); }
    catch (e) {
      const ta = h("textarea", { style: "position:fixed;opacity:0" }); ta.value = text; document.body.append(ta); ta.select();
      try { document.execCommand("copy"); M.toast("Copied to clipboard"); } catch (e2) { M.toast("Couldn't copy. Select the text and copy it manually.", "err"); }
      ta.remove();
    }
  };

  // ---------- safe markdown ----------
  M.markdown = function (src, opts) {
    opts = opts || {};
    const root = h("div", { class: "md" });
    const lines = src.replace(/\r/g, "").split("\n");
    let i = 0, para = [];
    const inline = (text) => {
      const frag = document.createDocumentFragment();
      const re = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\*[^*\s][^*]*\*)|(\[S(\d+)\])/g;
      let last = 0, m;
      while ((m = re.exec(text))) {
        if (m.index > last) frag.append(text.slice(last, m.index));
        if (m[1]) frag.append(h("code", { text: m[1].slice(1, -1) }));
        else if (m[2]) frag.append(h("strong", { text: m[2].slice(2, -2) }));
        else if (m[3]) frag.append(h("em", { text: m[3].slice(1, -1) }));
        else if (m[4]) {
          const n = +m[5];
          frag.append(opts.onCite ? h("button", { class: "cite", title: "Show source " + n, onclick: () => opts.onCite(n) }, n) : h("span", { class: "cite" }, n));
        }
        last = re.lastIndex;
      }
      if (last < text.length) frag.append(text.slice(last));
      return frag;
    };
    const flush = () => { if (para.length) { const p = h("p"); para.forEach((l, k) => { if (k) p.append(h("br")); p.append(inline(l)); }); root.append(p); para = []; } };
    while (i < lines.length) {
      const ln = lines[i];
      if (/^```/.test(ln)) {
        flush(); const code = []; i++;
        while (i < lines.length && !/^```/.test(lines[i])) code.push(lines[i++]);
        i++; root.append(h("pre", {}, h("code", { text: code.join("\n") }))); continue;
      }
      let m;
      if ((m = /^(#{1,4})\s+(.*)$/.exec(ln))) { flush(); root.append(h(m[1].length <= 2 ? "h3" : "h4", {}, inline(m[2]))); i++; continue; }
      if (/^\s*([-*•])\s+/.test(ln) || /^\s*\d+[.)]\s+/.test(ln)) {
        flush(); const ordered = /^\s*\d+[.)]/.test(ln); const list = h(ordered ? "ol" : "ul");
        while (i < lines.length && (ordered ? /^\s*\d+[.)]\s+/ : /^\s*([-*•])\s+/).test(lines[i])) {
          list.append(h("li", {}, inline(lines[i].replace(/^\s*([-*•]|\d+[.)])\s+/, "")))); i++;
        }
        root.append(list); continue;
      }
      if (/^>\s?/.test(ln)) { flush(); const q = []; while (i < lines.length && /^>\s?/.test(lines[i])) q.push(lines[i++].replace(/^>\s?/, "")); root.append(h("blockquote", {}, inline(q.join(" ")))); continue; }
      if (!ln.trim()) { flush(); i++; continue; }
      para.push(ln); i++;
    }
    flush();
    return root;
  };

  // ---------- router / shell ----------
  const routes = {
    dashboard: { title: "Dashboard", desc: "An overview of your library and recent activity." },
    assistant: { title: "AI Assistant", desc: "Ask questions and get answers grounded in your documents." },
    library: { title: "Knowledge Library", desc: "Upload, organize and manage the documents MAEVON knows." },
    research: { title: "Research Workspace", desc: "Investigate a question with evidence from your documents." },
    search: { title: "Search", desc: "Find passages by meaning, not just exact wording." },
    collections: { title: "Collections", desc: "Group related documents so you can focus your questions." },
    sources: { title: "Sources", desc: "Every passage MAEVON retrieved, with where it came from." },
    history: { title: "History", desc: "Revisit past conversations and research sessions." },
    settings: { title: "Settings", desc: "Preferences, AI configuration and knowledge options." },
    help: { title: "Help Center", desc: "Get the most out of MAEVON." },
  };
  let cleanup = null, token = 0;
  M.go = (path) => { if (location.hash === "#" + path) M.render(); else location.hash = path; };
  M.setHead = (title, desc, actions) => {
    M.$("#page-title").textContent = title; M.$("#page-desc").textContent = desc || "";
    const a = M.$("#page-actions"); M.clear(a); if (actions) M.append(a, [actions]);
    document.title = title + " · MAEVON";
  };
  M.onCleanup = (fn) => { cleanup = fn; };

  M.render = async function () {
    const [pathPart, queryPart] = location.hash.replace(/^#\/?/, "").split("?");
    const query = new URLSearchParams(queryPart || "");
    const parts = pathPart.split("/");
    let name = parts[0] || "dashboard";
    if (!routes[name] || !M.pages[name]) name = "dashboard";
    const param = parts.slice(1).join("/") || null;
    if (cleanup) { try { cleanup(); } catch (e) { /* ignore */ } cleanup = null; }
    const my = ++token;
    document.querySelectorAll("[data-route]").forEach((a) => a.classList.toggle("active", a.dataset.route === name));
    M.closeDrawer();
    const content = M.$("#content"); M.clear(content); content.scrollTop = 0;
    M.setHead(routes[name].title, routes[name].desc);
    const root = h("div", { class: "page" }); content.append(root);
    M.current = { name, param, query, root, isCurrent: () => my === token };
    try { await M.pages[name](root, param, M.current); }
    catch (e) { console.error(e); if (my === token) { M.clear(root); root.append(M.errorBox(e, M.render)); } }
  };

  M.closeDrawer = () => M.$("#app").classList.remove("drawer");
  M.refreshStatus = async function () {
    try {
      const s = await M.get("/status"); M.state.status = s;
      document.documentElement.dataset.accent = s.settings.accent; document.documentElement.dataset.text = s.settings.text_size;
      const pill = M.$("#ai-pill"); pill.classList.toggle("on", s.ai.configured);
      M.$("#ai-pill-text").textContent = s.ai.configured ? "AI ready · " + s.ai.model : "AI needs a Groq key";
    } catch (e) { M.$("#ai-pill-text").textContent = "Server unreachable"; }
    try {
      const d = await M.get("/documents"); const c = M.$("#cnt-docs");
      c.hidden = !d.count; c.textContent = d.count;
    } catch (e) { /* ignore */ }
  };

  M.start = function () {
    try { if (localStorage.getItem("maevon.collapsed") === "1") M.$("#app").classList.add("collapsed"); } catch (e) { /* ignore */ }
    M.$("#collapse").addEventListener("click", () => {
      const a = M.$("#app"); a.classList.toggle("collapsed");
      try { localStorage.setItem("maevon.collapsed", a.classList.contains("collapsed") ? "1" : "0"); } catch (e) { /* ignore */ }
    });
    const openDrawer = () => M.$("#app").classList.add("drawer");
    M.$("#menu").addEventListener("click", openDrawer); M.$("#more").addEventListener("click", openDrawer);
    M.$("#backdrop").addEventListener("click", M.closeDrawer);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") M.closeDrawer(); });
    window.addEventListener("hashchange", M.render);
    M.refreshStatus(); M.render();
  };
})();
