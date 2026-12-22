/* Knowledge Library: upload, browse, inspect, organize, delete documents. */
(function () {
  "use strict";
  const { h, icon } = M;
  const OK_EXT = ["pdf", "docx", "txt"];

  function xhrUpload(file, collectionId, onProgress) {
    return new Promise((resolve) => {
      const fd = new FormData(); fd.append("files", file); if (collectionId) fd.append("collection_id", collectionId);
      const x = new XMLHttpRequest(); x.open("POST", "/api/documents");
      x.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded / e.total); };
      x.onload = () => {
        let data = null; try { data = JSON.parse(x.responseText); } catch (e) { /* */ }
        if (data && data.results) return resolve(data.results[0]);
        resolve({ ok: false, error: (data && data.error && data.error.message) || (x.status === 413 ? "File is too large." : "Upload failed.") });
      };
      x.onerror = () => resolve({ ok: false, error: "Couldn't reach the server. Check that MAEVON is still running." });
      x.send(fd);
    });
  }

  M.pages.library = async function (root, param, ctx) {
    root.append(M.loading());
    const [settings, cols] = await Promise.all([M.get("/settings"), M.get("/collections")]);
    if (!ctx.isCurrent()) return;
    M.clear(root);
    const limits = settings.limits;
    let docs = [], poll = null;
    const f = { q: "", status: "", type: "", collection: "" };

    // ----- upload -----
    const fileInput = h("input", { type: "file", multiple: true, accept: ".pdf,.docx,.txt", class: "sr", "aria-label": "Choose files to upload" });
    const target = h("select", { class: "select", style: "width:auto;min-height:32px;padding:4px 30px 4px 10px;font-size:13px", "aria-label": "Add to collection" },
      h("option", { value: "" }, "No collection"), cols.collections.map((c) => h("option", { value: c.id }, c.name)));
    const uploads = h("div", { class: "uploads" });
    const drop = h("div", { class: "drop", tabindex: 0, role: "button", "aria-label": "Upload documents", onclick: () => fileInput.click(), onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.click(); } } },
      h("div", { class: "empty-ico" }, icon("upload", "lg")), h("b", {}, "Drag and drop files here, or click to browse"),
      h("span", {}, `PDF, DOCX or TXT · up to ${limits.max_upload_mb} MB each`));
    ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
    ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
    drop.addEventListener("drop", (e) => handle([...e.dataTransfer.files]));
    fileInput.addEventListener("change", () => { handle([...fileInput.files]); fileInput.value = ""; });
    // Dropping a file outside the zone shouldn't navigate the browser away.
    const stopNav = (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes("Files")) e.preventDefault(); };
    window.addEventListener("dragover", stopNav); window.addEventListener("drop", stopNav);

    async function handle(files) {
      if (!files.length) return;
      for (const file of files) {
        const ext = file.name.split(".").pop().toLowerCase();
        const bar = h("i", { style: "width:0%" });
        const status = h("div", { class: "xs sec" }, "Uploading…");
        const row = h("div", { class: "upl" }, M.typeTag(OK_EXT.includes(ext) ? ext : "txt"), h("div", { class: "grow" }, h("div", { class: "trunc", style: "font-weight:500", text: file.name }), status, h("div", { class: "progress" }, bar)));
        uploads.prepend(row);
        const bad = !OK_EXT.includes(ext) ? "Unsupported type. Use PDF, DOCX or TXT." : file.size > limits.max_upload_mb * 1048576 ? `Larger than the ${limits.max_upload_mb} MB limit.` : file.size === 0 ? "This file is empty." : null;
        if (bad) { fail(row, status, bad); continue; }
        const r = await xhrUpload(file, target.value, (p) => { bar.style.width = Math.round(p * 100) + "%"; if (p >= 1) status.textContent = "Reading and indexing…"; });
        if (r.ok) { bar.style.width = "100%"; status.textContent = "Uploaded. Processing…"; setTimeout(() => row.remove(), 3500); M.toast(`“${file.name}” uploaded. Processing…`); }
        else fail(row, status, r.error);
      }
      await load();
      M.refreshStatus();
    }
    function fail(row, status, msg) {
      row.querySelector(".progress").remove(); status.className = "xs"; status.style.color = "var(--err)"; status.textContent = msg;
      row.append(h("button", { class: "btn ghost icon", "aria-label": "Dismiss", onclick: () => row.remove() }, icon("x")));
      M.toast(msg, "err");
    }

    // ----- filters + list -----
    const count = h("span", { class: "muted small" });
    const grid = h("div", { class: "docs" });
    const search = h("input", { class: "input", placeholder: "Search documents by name…", "aria-label": "Search documents", oninput: M.debounce((e) => { f.q = e.target.value.trim(); load(); }, 250) });
    const sel = (key, label, opts) => h("select", { class: "select", style: "width:auto;min-width:130px", "aria-label": label, onchange: (e) => { f[key] = e.target.value; load(); } }, opts.map(([v, t]) => h("option", { value: v }, t)));
    const toolbar = h("div", { class: "toolbar" }, h("div", { class: "searchbox" }, icon("search", "sm"), search),
      sel("status", "Status", [["", "All statuses"], ["ready", "Ready"], ["processing", "Processing"], ["failed", "Failed"]]),
      sel("type", "Type", [["", "All types"], ["pdf", "PDF"], ["docx", "Word"], ["txt", "Text"]]),
      sel("collection", "Collection", [["", "All collections"], ...cols.collections.map((c) => [String(c.id), c.name])]));

    async function load() {
      const qs = new URLSearchParams(); if (f.q) qs.set("q", f.q); if (f.status) qs.set("status", f.status); if (f.type) qs.set("type", f.type); if (f.collection) qs.set("collection_id", f.collection);
      let data;
      try { data = await M.get("/documents?" + qs); } catch (e) { M.clear(grid); grid.append(M.errorBox(e, load)); return; }
      if (!ctx.isCurrent()) return;
      docs = data.documents; draw();
      clearTimeout(poll);
      if (data.processing) poll = setTimeout(() => ctx.isCurrent() && load().then(M.refreshStatus), 1800);
    }
    function draw() {
      M.clear(grid);
      const filtered = f.q || f.status || f.type || f.collection;
      count.textContent = M.plural(docs.length, "document");
      if (!docs.length) {
        grid.style.display = "block";
        grid.append(h("div", { class: "card" }, filtered ? M.empty("search", "No matching documents", "Try a different search or clear the filters.") : M.empty("book", "Your library is empty", "Drop a PDF, Word document or text file above. MAEVON will extract the text, split it into passages and index it for search and chat.")));
        return;
      }
      grid.style.display = "";
      docs.forEach((d) => grid.append(h("div", { class: "card doc", tabindex: 0, role: "button", onclick: () => M.go("/library/" + d.id), onkeydown: (e) => { if (e.key === "Enter") M.go("/library/" + d.id); } },
        h("div", { class: "doc-top" }, M.typeTag(d.file_type), h("div", { class: "grow" }, h("div", { class: "doc-name trunc", title: d.filename, text: d.filename }), h("div", { class: "li-s" }, `${M.fmtSize(d.size_bytes)} · ${M.fmtDate(d.created_at)}`))),
        d.status === "failed" ? h("div", { class: "err-line" }, icon("alert", "sm"), d.error || "Processing failed.") : null,
        h("div", { class: "doc-foot" }, M.statusBadge(d),
          d.status === "ready" ? h("span", { class: "badge" }, M.plural(d.chunk_count, "passage")) : null,
          d.page_count ? h("span", { class: "badge" }, M.plural(d.page_count, "page")) : null,
          d.collections.slice(0, 2).map((c) => h("span", { class: "badge pri" }, icon("folder", "sm"), c.name)), d.collections.length > 2 ? h("span", { class: "badge" }, "+" + (d.collections.length - 2)) : null))));
    }

    root.append(drop, fileInput, h("div", { class: "row wrap", style: "margin:-6px 0 14px;font-size:13px;color:var(--text2)" }, "Add new uploads to:", target), uploads, toolbar, h("div", { style: "margin-bottom:10px" }, count), grid);
    M.setHead("Knowledge Library", "Upload, organize and manage the documents MAEVON knows.",
      h("button", { class: "btn primary", onclick: () => fileInput.click() }, icon("upload"), h("span", {}, "Upload")));
    await load();
    if (ctx.query.get("upload")) { drop.scrollIntoView({ block: "center" }); drop.classList.add("over"); setTimeout(() => drop.classList.remove("over"), 1600); drop.focus(); }
    if (param && /^\d+$/.test(param)) openDetail(+param, cols.collections, load);
    M.onCleanup(() => { clearTimeout(poll); window.removeEventListener("dragover", stopNav); window.removeEventListener("drop", stopNav); });
  };

  async function openDetail(id, allCols, reload) {
    let d;
    try { d = (await M.get("/documents/" + id)).document; } catch (e) { M.toast(e.message, "err"); history.replaceState(null, "", "#/library"); return; }
    const back = () => history.replaceState(null, "", "#/library");
    const colBoxes = allCols.map((c) => { const cb = h("input", { type: "checkbox", value: c.id, checked: d.collection_ids.includes(c.id) ? true : null }); return { cb, el: h("label", { class: "check" }, cb, h("span", { class: "trunc", text: c.name })) }; });
    const rows = [["File name", d.filename], ["Type", d.file_type.toUpperCase()], ["Size", M.fmtSize(d.size_bytes)], ["Uploaded", `${M.fmtDate(d.created_at)} ${M.fmtTime(d.created_at)}`],
      ["Passages", d.status === "ready" ? String(d.chunk_count) : "—"], ["Pages", d.page_count ? String(d.page_count) : "Not applicable"]];
    const body = h("div", {},
      h("div", { class: "row wrap", style: "margin-bottom:14px" }, M.statusBadge(d)),
      d.status === "failed" ? h("div", { class: "alert err", style: "margin-bottom:14px" }, icon("alert"), h("div", {}, d.error)) : null,
      h("dl", { class: "kv" }, rows.map(([k, v]) => [h("dt", { text: k }), h("dd", { text: v })])),
      allCols.length ? h("div", { style: "margin-top:20px" }, h("div", { class: "sect" }, h("h3", {}, "Collections")), h("div", { class: "check-list" }, colBoxes.map((c) => c.el))) : h("p", { class: "muted small", style: "margin-top:16px" }, "Create a collection to organize documents."),
      d.preview_chunks.length ? h("div", { style: "margin-top:20px" }, h("div", { class: "sect" }, h("h3", {}, "Extracted text preview")), d.preview_chunks.slice(0, 2).map((c) => h("div", { class: "chunkbox" }, c.page ? h("div", { class: "xs muted", style: "margin-bottom:4px" }, "Page " + c.page) : null, c.text.length > 420 ? c.text.slice(0, 420) + "…" : c.text))) : null);
    const m = M.modal({ title: d.filename, wide: true, body, onClose: back,
      footer: (close) => [
        h("button", { class: "btn danger", style: "margin-right:auto", onclick: async () => {
          if (!(await M.confirm("Delete document?", `“${d.filename}” will be removed from your library along with its indexed passages and the stored file. This can't be undone.`, "Delete", true))) return;
          try { await M.del("/documents/" + id); close(); M.toast("Document deleted"); reload(); M.refreshStatus(); } catch (e) { M.err(e); }
        } }, icon("trash", "sm"), "Delete"),
        h("a", { class: "btn", href: `/api/documents/${id}/file`, target: "_blank", rel: "noopener" }, icon("eye", "sm"), "Open original"),
        h("button", { class: "btn", onclick: async () => { try { await M.post(`/documents/${id}/reindex`); close(); M.toast("Re-indexing started"); reload(); } catch (e) { M.err(e); } } }, icon("refresh", "sm"), "Re-index"),
        d.status === "ready" ? h("a", { class: "btn", href: "#/search?doc=" + id, onclick: () => close() }, icon("search", "sm"), "Search inside") : null,
        allCols.length ? h("button", { class: "btn primary", onclick: async () => {
          try { await M.put(`/documents/${id}/collections`, { collection_ids: colBoxes.filter((c) => c.cb.checked).map((c) => +c.cb.value) }); M.toast("Collections updated"); close(); reload(); } catch (e) { M.err(e); }
        } }, "Save collections") : h("button", { class: "btn primary", onclick: () => close() }, "Done"),
      ] });
    return m;
  }
  M.openDocument = openDetail;
})();
