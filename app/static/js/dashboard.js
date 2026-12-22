
/* Dashboard. All numbers come from /api/dashboard; nothing is invented. */
(function () {
  "use strict";
  const { h, icon } = M;
  const NS = "http://www.w3.org/2000/svg";
  const s = (tag, attrs) => {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  };

  function sparkline(values, id) {
    const W = 200, H = 44, max = Math.max(1, ...values), step = W / (values.length - 1);
    const pts = values.map((v, i) => [i * step, H - 6 - (v / max) * (H - 14)]);
    const line = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
    const svg = s("svg", { class: "spark", viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", "aria-hidden": "true" });
    const defs = s("defs", {});
    const g = s("linearGradient", { id: "sg" + id, x1: 0, y1: 0, x2: 0, y2: 1 });
    g.append(
      s("stop", { offset: "0", "stop-color": "#8B5CF6", "stop-opacity": ".35" }),
      s("stop", { offset: "1", "stop-color": "#8B5CF6", "stop-opacity": "0" })
    );
    defs.append(g);
    svg.append(defs);
    svg.append(s("path", { d: line + ` L${W} ${H} L0 ${H} Z`, fill: `url(#sg${id})` }));
    svg.append(s("path", { d: line, fill: "none", stroke: "#A78BFA", "stroke-width": "1.8", "stroke-linejoin": "round", "vector-effect": "non-scaling-stroke" }));
    return svg;
  }

  function areaChart(act) {
    const W = 640, H = 220, P = { l: 34, r: 10, t: 12, b: 26 };
    const series = [
      { key: "messages", name: "Questions asked", color: "#8B5CF6" },
      { key: "searches", name: "Searches", color: "#C4B5FD" },
      { key: "documents", name: "Documents added", color: "#5E4AB0" },
    ];
    const n = act.labels.length;
    const max = Math.max(3, ...series.flatMap((x) => act[x.key]));
    const nice = Math.max(4, Math.ceil(max / 4) * 4);
    const X = (i) => P.l + (i * (W - P.l - P.r)) / (n - 1);
    const Y = (v) => P.t + (1 - v / nice) * (H - P.t - P.b);
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", role: "img", "aria-label": "Activity over the last 14 days" });

    for (let k = 0; k <= 4; k++) {
      const v = (nice * k) / 4, y = Y(v);
      svg.append(s("line", { x1: P.l, x2: W - P.r, y1: y, y2: y, stroke: "#2A253B", "stroke-width": 1, "stroke-dasharray": k ? "3 4" : "" }));
      const t = s("text", { x: P.l - 8, y: y + 4, "text-anchor": "end", fill: "#777186", "font-size": 11 });
      t.textContent = Number.isInteger(v) ? v : v.toFixed(1);
      svg.append(t);
    }

    act.labels.forEach((d, i) => {
      if ((i % 3 !== 1 || i >= n - 2) && i !== n - 1) return;
      const t = s("text", { x: X(i), y: H - 6, "text-anchor": i === n - 1 ? "end" : "middle", fill: "#777186", "font-size": 11 });
      t.textContent = new Date(d + "T12:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });
      svg.append(t);
    });

    series.forEach((ser, si) => {
      const vals = act[ser.key];
      if (!vals.some((v) => v > 0)) return;
      const line = vals.map((v, i) => (i ? "L" : "M") + X(i).toFixed(1) + " " + Y(v).toFixed(1)).join(" ");

      if (si === 0) {
        const d = s("defs", {});
        const g = s("linearGradient", { id: "ag", x1: 0, y1: 0, x2: 0, y2: 1 });
        g.append(
          s("stop", { offset: "0", "stop-color": ser.color, "stop-opacity": ".32" }),
          s("stop", { offset: "1", "stop-color": ser.color, "stop-opacity": "0" })
        );
        d.append(g);
        svg.append(d);
        svg.append(s("path", { d: line + ` L${X(n - 1)} ${Y(0)} L${X(0)} ${Y(0)} Z`, fill: "url(#ag)" }));
      }

      svg.append(s("path", { d: line, fill: "none", stroke: ser.color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }));
      vals.forEach((v, i) => {
        if (v > 0) {
          const c = s("circle", { cx: X(i), cy: Y(v), r: 3.5, fill: "#171426", stroke: ser.color, "stroke-width": 2 });
          const t = s("title", {});
          t.textContent = `${ser.name}: ${v} · ${act.labels[i]}`;
          c.append(t);
          svg.append(c);
        }
      });
    });

    const empty = !series.some((x) => act[x.key].some((v) => v > 0));
    return { svg, series, empty };
  }

  function donut(types, total) {
    const entries = [["pdf", "PDF", "#8B5CF6"], ["docx", "Word", "#C4B5FD"], ["txt", "Text", "#5E4AB0"]]
      .map(([k, l, c]) => ({ l, c, v: types[k] || 0 }))
      .filter((e) => e.v);

    const R = 52, C = 2 * Math.PI * R;
    const svg = s("svg", { viewBox: "0 0 140 140", width: 140, height: 140, role: "img", "aria-label": "Documents by file type" });
    svg.append(s("circle", { cx: 70, cy: 70, r: R, fill: "none", stroke: "#221D38", "stroke-width": 16 }));

    let off = 0;
    entries.forEach((e) => {
      const len = (e.v / total) * C;
      const c = s("circle", { cx: 70, cy: 70, r: R, fill: "none", stroke: e.c, "stroke-width": 16, "stroke-dasharray": `${Math.max(len - 2, 0.1)} ${C}`, "stroke-dashoffset": -off, transform: "rotate(-90 70 70)" });
      const t = s("title", {});
      t.textContent = `${e.l}: ${e.v}`;
      c.append(t);
      svg.append(c);
      off += len;
    });

    const a = s("text", { x: 70, y: 74, "text-anchor": "middle", fill: "#F5F3FF", "font-size": 26, "font-weight": 600 });
    a.textContent = total;
    svg.append(a);

    const b = s("text", { x: 70, y: 92, "text-anchor": "middle", fill: "#777186", "font-size": 11 });
    b.textContent = total === 1 ? "document" : "documents";
    svg.append(b);
    return { svg, entries };
  }

  function statCard(label, value, sub, ico, series, href, id) {
    return h("a", { class: "card stat", href },
      h("div", { class: "stat-top" }, h("div", { class: "stat-ico" }, icon(ico)), label),
      h("div", { class: "stat-val", text: value }),
      h("div", { class: "stat-sub", text: sub }),
      sparkline(series, id)
    );
  }

  const tot = (a) => a.reduce((x, y) => x + y, 0);

  M.pages.dashboard = async function (root, _p, ctx) {
    root.append(M.loading());
    const d = await M.get("/dashboard");
    if (!ctx.isCurrent()) return;
    M.clear(root);

    const st = d.stats, rc = d.recent;
    const name = d.user_name ? `, ${d.user_name}` : "";

    // Display Groq as the provider; remove the OpenAI-compatible model prefix.
    const modelName = String(d.ai.model || "GPT-OSS 120B")
      .replace(/^openai\//i, "")
      .replace(/^gpt-oss-120b$/i, "GPT-OSS 120B");

    const aiLabel = "Groq / " + modelName;

    root.append(h("div", { class: "welcome" },
      h("div", {},
        h("h2", { text: "Welcome to MAEVON" + name }),
        h("p", { text: "Your personal knowledge workspace." })
      ),
      d.ai.configured
        ? h("span", { class: "badge ok" },
            h("i", { class: "dot" }),
            "AI connected · " + aiLabel
          )
        : h("a", { class: "badge warn", href: "#/settings/ai" },
            h("i", { class: "dot" }),
            "Add a Groq API key to enable AI answers"
          )
    ));

    if (st.documents_failed) {
      root.append(h("div", { class: "alert warn", style: "margin-bottom:16px" },
        icon("alert"),
        h("div", { class: "grow" },
          `${M.plural(st.documents_failed, "document")} couldn't be processed. `,
          h("a", { href: "#/library" }, "Review in Knowledge Library")
        )
      ));
    }

    root.append(h("div", { class: "grid g4" },
      statCard("Total documents", st.documents, st.documents_processing ? `${st.documents_processing} processing` : `${st.documents_ready} ready · ${M.fmtSize(st.storage_bytes)}`, "book", d.activity.documents, "#/library", "a"),
      statCard("Collections", st.collections, st.collections ? "Organized groups" : "None yet", "folder", d.activity.collections, "#/collections", "b"),
      statCard("Conversations", st.conversations, `${st.research_sessions} research ${st.research_sessions === 1 ? "session" : "sessions"}`, "chat", d.activity.conversations, "#/history", "c"),
      statCard("Recent searches", st.searches_7d, `last 7 days · ${st.searches_total} all time`, "search", d.activity.searches, "#/search", "d")
    ));

    const go = (p) => () => M.go(p);

    root.append(h("div", { class: "quick" },
      qa("spark", "Ask MAEVON", "Chat with your documents", go("/assistant")),
      qa("upload", "Upload documents", "PDF, DOCX or TXT", go("/library?upload=1")),
      qa("search", "Search knowledge", "Find passages by meaning", go("/search")),
      qa("flask", "Start research", "Evidence-based analysis", go("/research"))
    ));

    if (!st.documents) {
      root.append(h("div", { class: "card" },
        M.empty("upload", "Upload your first document", "MAEVON answers from your own files. Add a PDF, Word document or text file and it will be read, split into passages and indexed so you can search and chat with it.",
          h("button", { class: "btn primary", onclick: go("/library?upload=1") }, icon("upload"), "Upload a document")
        )
      ));
      return;
    }

    const a = areaChart(d.activity);
    const chartCard = h("div", { class: "card card-pad" },
      h("div", { class: "card-title" },
        "Activity",
        h("span", { class: "muted small", style: "font-weight:400" }, "last 14 days"),
        h("div", { class: "legend", style: "margin-left:auto" },
          a.series.map((x) => h("span", {}, h("i", { style: `background:${x.color}` }), x.name))
        )
      ),
      a.empty
        ? h("div", { class: "empty", style: "padding:34px 10px" },
            h("p", { style: "margin:0" }, "No activity in the last 14 days yet. Ask a question or run a search to see it here.")
          )
        : h("div", { class: "chart-wrap" }, a.svg)
    );

    const dn = donut(d.types, st.documents);
    const typeCard = h("div", { class: "card card-pad" },
      h("div", { class: "card-title" }, "Library by file type"),
      h("div", { class: "donut-wrap" },
        dn.svg,
        h("div", { class: "donut-legend" },
          dn.entries.map((e) => h("div", {}, h("i", { style: `background:${e.c}` }), e.l, h("b", {}, e.v)))
        )
      )
    );

    root.append(h("div", { class: "grid", style: "grid-template-columns:minmax(0,2fr) minmax(0,1fr);margin-bottom:16px" }, chartCard, typeCard));

    const tabs = { documents: "Documents", conversations: "Conversations", collections: "Collections", research: "Research" };
    const body = h("div", { class: "list" });

    const lists = {
      documents: () => rc.documents.length
        ? rc.documents.map((x) => h("a", { class: "list-item", href: "#/library/" + x.id },
            M.typeTag(x.file_type),
            h("div", { class: "grow" },
              h("div", { class: "li-t trunc", text: x.filename }),
              h("div", { class: "li-s" }, `${M.fmtSize(x.size_bytes)} · ${M.ago(x.created_at)}`)
            ),
            M.statusBadge(x)
          ))
        : none("No documents yet."),

      conversations: () => rc.conversations.length
        ? rc.conversations.map((x) => h("a", { class: "list-item", href: "#/assistant/" + x.id },
            h("div", { class: "stat-ico" }, icon("chat")),
            h("div", { class: "grow" },
              h("div", { class: "li-t trunc", text: x.title }),
              h("div", { class: "li-s" }, M.ago(x.updated_at))
            )
          ))
        : none("No conversations yet. Ask MAEVON something."),

      collections: () => rc.collections.length
        ? rc.collections.map((x) => h("a", { class: "list-item", href: "#/collections/" + x.id },
            h("div", { class: "stat-ico" }, icon("folder")),
            h("div", { class: "grow" },
              h("div", { class: "li-t trunc", text: x.name }),
              h("div", { class: "li-s" }, `${M.plural(x.document_count, "document")} · ${M.ago(x.at)}`)
            )
          ))
        : none("No collections yet."),

      research: () => rc.research.length
        ? rc.research.map((x) => h("a", { class: "list-item", href: "#/research/" + x.id },
            h("div", { class: "stat-ico" }, icon("flask")),
            h("div", { class: "grow" },
              h("div", { class: "li-t trunc", text: x.question }),
              h("div", { class: "li-s" }, M.ago(x.created_at))
            )
          ))
        : none("No research sessions yet."),
    };

    const none = (t) => h("div", { class: "muted small", style: "padding:22px 4px" }, t);
    let cur = "documents";
    const tabBar = h("div", { class: "tabs-sm", role: "tablist" });

    const draw = () => {
      M.clear(body);
      M.append(body, lists[cur]());
      [...tabBar.children].forEach((b) => b.classList.toggle("on", b.dataset.k === cur));
    };

    Object.entries(tabs).forEach(([k, l]) =>
      tabBar.append(h("button", {
        role: "tab",
        dataset: { k },
        onclick: () => { cur = k; draw(); }
      }, l))
    );

    draw();

    const idx = h("div", { class: "card card-pad" },
      h("div", { class: "card-title" }, "Knowledge index"),
      h("dl", { class: "kv", style: "grid-template-columns:110px 1fr" },
        h("dt", {}, "Passages"),
        h("dd", {}, st.chunks.toLocaleString()),
        h("dt", {}, "Storage"),
        h("dd", {}, M.fmtSize(st.storage_bytes)),
        h("dt", {}, "Ready"),
        h("dd", {}, `${st.documents_ready} of ${st.documents}`),
        h("dt", {}, "Language model"),
        h("dd", {}, d.ai.configured ? aiLabel : "Not connected"),
        h("dt", {}, "Searches"),
        h("dd", {}, st.searches_total)
      ),
      h("div", { class: "row", style: "margin-top:16px" },
        h("a", { class: "btn sm", href: "#/settings/knowledge" }, "Tune retrieval")
      )
    );

    root.append(h("div", { class: "grid", style: "grid-template-columns:minmax(0,2fr) minmax(0,1fr)" },
      h("div", { class: "card card-pad" },
        h("div", { class: "card-title" }, "Recent activity"),
        tabBar,
        body
      ),
      idx
    ));

    if (st.documents_processing) {
      const t = setTimeout(() => ctx.isCurrent() && M.render(), 2500);
      M.onCleanup(() => clearTimeout(t));
    }
  };

  function qa(ico, t, sub, fn) {
    return h("button", { class: "qa", onclick: fn },
      h("div", { class: "ico-wrap" }, icon(ico)),
      h("div", {},
        h("b", { text: t }),
        h("span", { text: sub })
      )
    );
  }
})();
