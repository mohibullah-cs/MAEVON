
/* Research, Search, Collections, Sources, History and Help pages. */
(function () {
  "use strict";
  const { h, icon } = M;

  const collectionSelect = (cols, value, cls) => h("select", { class: "select " + (cls || ""), "aria-label": "Collection" },
    h("option", { value: "" }, "All documents"), cols.map((c) => h("option", { value: c.id, selected: String(value) === String(c.id) ? true : null }, c.name)));

  function noKeyAlert() {
    const s = M.state.status;
    if (s && !s.ai.configured && s.ai.key_locked) return h("div", { class: "alert info", style: "margin-bottom:16px" }, icon("info"), h("div", { class: "grow" }, "AI analysis is unavailable right now. Retrieval and search still work."));
    return s && s.ai.configured ? null : h("div", { class: "alert info", style: "margin-bottom:16px" }, icon("info"), h("div", { class: "grow" }, "AI analysis needs a Groq API key. Retrieval and search work without one. ", h("a", { href: "#/settings/ai" }, "Add a key")));
  }

  // ======================= RESEARCH =======================
  M.pages.research = async function (root, param, ctx) {
    root.append(M.loading());
    const [cols, sessions] = await Promise.all([M.get("/collections"), M.get("/research")]);
    if (!ctx.isCurrent()) return;
    M.clear(root);
    let list = sessions.sessions;

    const q = h("textarea", { class: "textarea", rows: 3, maxlength: 1000, placeholder: "e.g. What are the main risks identified across my documents, and how are they mitigated?", "aria-label": "Research question" });
    const scope = collectionSelect(cols.collections, "", "");
    scope.style.maxWidth = "240px";
    const out = h("div", { style: "margin-top:20px" });
    const run = h("button", { class: "btn primary", onclick: () => start() }, icon("flask"), "Run research");
    q.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") start();
    });

    const side = h("div", { class: "card card-pad" });
    const drawSide = () => {
      M.clear(side);
      side.append(h("div", { class: "card-title" }, "Saved sessions"));
      if (!list.length) return side.append(h("p", { class: "muted small" }, "Research sessions you run are saved here automatically."));
      list.slice(0, 15).forEach((s) => side.append(
        h("a", { class: "list-item", href: "#/research/" + s.id },
          h("div", { class: "grow" },
            h("div", { class: "li-t", style: "display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden", text: s.question }),
            h("div", { class: "li-s" }, `${M.ago(s.created_at)} · ${M.plural(s.evidence_count, "passage")}`)
          )
        )
      ));
    };

    async function start(question) {
      question = (question || q.value).trim();
      if (question.length < 5) return M.toast("Describe your research question in a few words.", "warn");
      q.value = question;
      run.disabled = true;
      M.clear(out);
      out.append(h("div", { class: "card card-pad row" },
        h("div", { class: "spinner" }),
        h("span", { class: "sec" }, "Retrieving evidence and analysing…")
      ));

      try {
        const r = await M.post("/research", {
          question,
          collection_id: scope.value ? +scope.value : null
        });
        if (!ctx.isCurrent()) return;
        if (r.saved) {
          list = (await M.get("/research")).sessions;
          drawSide();
          history.replaceState(null, "", "#/research/" + r.session.id);
        }
        show(question, r.result, r.session);
      } catch (e) {
        M.clear(out);
        out.append(M.errorBox(e, () => start(question)));
      } finally {
        run.disabled = false;
      }
    }

    function show(question, result, session) {
      M.clear(out);

      if (result.notice) {
        out.append(h("div", {
          class: "alert " + (result.analysis ? "warn" : "info"),
          style: "margin-bottom:16px"
        },
          icon("info"),
          h("div", { class: "grow" }, result.notice)
        ));
      }

      // Show only evidence explicitly marked as cited by the backend.
      const ev = (result.evidence || []).filter((x) => x.cited === true);

      const jump = (n) => {
        const el = out.querySelector(`[data-ev="${n}"]`);
        if (el) {
          el.scrollIntoView({ behavior: "smooth", block: "center" });
          el.classList.add("flash");
          setTimeout(() => el.classList.remove("flash"), 1400);
        }
      };

      const refs = (ns) => ns.map((n) =>
        h("button", {
          class: "cite",
          title: ev[n - 1] ? ev[n - 1].filename : "",
          onclick: () => jump(n)
        }, n)
      );

      const a = result.analysis;

      if (a) {
        const card = h("div", {
          class: "card card-pad",
          style: "margin-bottom:16px"
        },
          h("div", { class: "sect" },
            h("h3", { class: "tag-gen" },
              icon("spark", "sm"),
              "Generated analysis",
              h("span", {
                class: "badge pri",
                style: "text-transform:none;letter-spacing:0"
              }, result.model || "")
            ),
            M.markdown(a.summary || "No summary was produced.", { onCite: jump })
          )
        );

        if (a.key_findings.length) {
          card.append(h("div", { class: "sect" },
            h("h3", {}, "Key findings"),
            a.key_findings.map((f) =>
              h("div", { class: "finding" },
                icon("check", "sm"),
                h("div", { class: "grow" },
                  f.finding,
                  " ",
                  refs(f.sources)
                )
              )
            )
          ));
        }

        if (a.quotations.length) {
          card.append(h("div", { class: "sect" },
            h("h3", {},
              "Important quotations",
              h("span", {
                class: "badge ok",
                style: "text-transform:none;letter-spacing:0"
              }, "Verified verbatim")
            ),
            a.quotations.map((x) =>
              h("div", { class: "quote" },
                "“" + x.quote + "”",
                h("small", {},
                  ev[x.source - 1]
                    ? `${ev[x.source - 1].filename}${ev[x.source - 1].page ? " · page " + ev[x.source - 1].page : ""} `
                    : "",
                  refs([x.source])
                )
              )
            )
          ));
        }

        if (a.limitations) {
          card.append(h("div", { class: "sect" },
            h("h3", {}, "Limitations"),
            h("p", { class: "sec", text: a.limitations })
          ));
        }

        if (a.follow_up_questions.length) {
          card.append(h("div", {
            class: "sect",
            style: "margin-bottom:0"
          },
            h("h3", {}, "Follow-up questions"),
            h("div", { class: "row wrap" },
              a.follow_up_questions.map((f) =>
                h("button", {
                  class: "chip",
                  onclick: () => start(f)
                }, icon("spark", "sm"), f)
              )
            )
          ));
        }

        if (a.unverified_items_removed) {
          card.append(h("p", {
            class: "xs muted",
            style: "margin-top:14px"
          },
            a.unverified_items_removed === 1
              ? "1 item the model generated was removed because it couldn't be verified against your documents."
              : `${a.unverified_items_removed} items the model generated were removed because they couldn't be verified against your documents.`
          ));
        }

        out.append(card);
      }

      // Short excerpts only. No expandable full-passage content.
      if (ev.length) {
        const excerpt = (value, limit = 180) => {
          const text = String(value || "").trim();

          if (text.length <= limit) return text;

          const cut = text.slice(0, limit);
          const boundary = Math.max(
            cut.lastIndexOf(". "),
            cut.lastIndexOf("\n"),
            cut.lastIndexOf(" ")
          );

          return cut.slice(
            0,
            boundary > limit * 0.65 ? boundary + 1 : limit
          ).trimEnd() + "…";
        };

        out.append(h("div", { class: "sect" },
          h("h3", { class: "tag-evidence" },
            icon("db", "sm"),
            `Evidence used in this analysis · ${ev.length} passages`,
            h("span", {
              class: "muted",
              style: "text-transform:none;letter-spacing:0;font-weight:400"
            }, "Relevant excerpts from your documents")
          ),

          ev.map((x) => {
            const shortText = excerpt(x.text);

            return h("div", {
              class: "card result src",
              dataset: { ev: x.ref }
            },
              h("div", { class: "result-h" },
                h("span", { class: "ref cite" }, "S" + x.ref),
                h("a", {
                  class: "trunc grow",
                  style: "font-weight:500",
                  href: "#/library/" + x.document_id,
                  text: x.filename + (x.page ? ` · page ${x.page}` : "")
                }),
                h("span", { class: "badge ok" }, "Cited")
              ),
              h("div", { class: "ex", text: shortText })
            );
          })
        ));
      }

      if (session) {
        out.append(h("div", {
          class: "row",
          style: "justify-content:flex-end"
        },
          h("button", {
            class: "btn danger sm",
            onclick: async () => {
              if (!(await M.confirm(
                "Delete research session?",
                "This saved session will be permanently deleted.",
                "Delete",
                true
              ))) return;

              try {
                await M.del("/research/" + session.id);
                M.toast("Session deleted");
                M.go("/research");
              } catch (e) {
                M.err(e);
              }
            }
          }, icon("trash", "sm"), "Delete session")
        ));
      }
    }

    const main = h("div", {},
      noKeyAlert(),
      h("div", { class: "card card-pad" },
        h("div", {
          class: "field",
          style: "margin-bottom:12px"
        },
          h("label", {}, "Research question"),
          q
        ),
        h("div", { class: "row wrap" },
          h("span", { class: "sec small" }, "Search in"),
          scope,
          h("span", { class: "grow" }),
          h("span", { class: "xs muted" }, "Ctrl+Enter to run"),
          run
        )
      ),
      out
    );

    root.append(h("div", { class: "split" }, main, side));
    drawSide();

    if (param && /^\d+$/.test(param)) {
      try {
        const s = (await M.get("/research/" + param)).session;
        q.value = s.question;
        if (s.collection_id) scope.value = s.collection_id;
        show(s.question, s.result, s);
      } catch (e) {
        out.append(M.errorBox(e));
      }
    } else if (!list.length) {
      out.append(h("div", { class: "card", style: "margin-top:20px" },
        M.empty(
          "flask",
          "Ask a research question",
          "MAEVON retrieves the most relevant passages from your documents, then writes a structured summary with key findings and verbatim quotations. Retrieved evidence is always shown separately from generated analysis."
        )
      ));
    }
  };

  // ======================= SEARCH =======================
  M.pages.search = async function (root, param, ctx) {
    root.append(M.loading());
    const [cols, recent] = await Promise.all([
      M.get("/collections"),
      M.get("/search/recent")
    ]);
    if (!ctx.isCurrent()) return;
    M.clear(root);

    const docFilter = ctx.query.get("doc") ? +ctx.query.get("doc") : null;
    const types = new Set();

    const input = h("input", {
      class: "input",
      placeholder: "Search your knowledge by meaning, e.g. “how do we handle refunds?”",
      maxlength: 500,
      "aria-label": "Search query",
      style: "padding-left:40px;min-height:44px"
    });

    const scope = collectionSelect(cols.collections, ctx.query.get("collection") || "", "");
    scope.style.maxWidth = "220px";

    const sens = h("select", {
      class: "select",
      "aria-label": "Minimum relevance",
      style: "max-width:190px"
    },
      [["0.18", "Balanced"], ["0.1", "Broad (more results)"], ["0.3", "Strict (best matches)"]]
        .map(([v, t]) => h("option", { value: v }, t))
    );

    const typeChips = h("div", { class: "row wrap" },
      [["pdf", "PDF"], ["docx", "Word"], ["txt", "Text"]].map(([k, l]) =>
        h("button", {
          class: "chip",
          "aria-pressed": "false",
          onclick: (e) => {
            types.has(k) ? types.delete(k) : types.add(k);
            e.currentTarget.setAttribute("aria-pressed", types.has(k));
            e.currentTarget.style.cssText = types.has(k)
              ? "border-color:var(--primary);background:var(--tint);color:var(--text)"
              : "";
            if (input.value.trim()) go();
          }
        }, l)
      )
    );

    const out = h("div", { style: "margin-top:18px" });

    const docNote = h("div", {
      class: "alert info",
      style: "margin-bottom:14px",
      hidden: !docFilter
    },
      icon("filter", "sm"),
      h("div", { class: "grow", id: "docnote" }, "Searching inside one document."),
      h("a", { class: "btn sm", href: "#/search" }, "Clear")
    );

    const form = h("form", {
      onsubmit: (e) => {
        e.preventDefault();
        go();
      }
    },
      h("div", { class: "searchbox", style: "margin-bottom:12px" },
        icon("search"),
        input
      ),
      h("div", { class: "row wrap" },
        scope,
        sens,
        h("div", { class: "grow" }),
        typeChips,
        h("button", { class: "btn primary", type: "submit" }, "Search")
      )
    );

    root.append(h("div", { class: "card card-pad" }, docNote, form), out);

    if (docFilter) {
      M.get("/documents/" + docFilter)
        .then((r) => {
          M.$("#docnote").textContent = "Searching inside “" + r.document.filename + "”";
        })
        .catch(() => {});
    }

    const showRecent = () => {
      M.clear(out);

      if (recent.searches.length) {
        out.append(h("div", { class: "sect" },
          h("h3", {}, "Recent searches"),
          h("div", { class: "row wrap" },
            recent.searches.map((s) =>
              h("button", {
                class: "chip",
                onclick: () => {
                  input.value = s.query;
                  go();
                }
              }, icon("clock", "sm"), s.query)
            )
          )
        ));
      } else {
        out.append(h("div", { class: "card" },
          M.empty(
            "search",
            "Search by meaning",
            "Type a question or topic. MAEVON finds the most relevant passages across your documents, even when the wording differs."
          )
        ));
      }
    };

    showRecent();

    async function go() {
      const query = input.value.trim();
      if (!query) return input.focus();

      M.clear(out);
      out.append(M.loading());

      try {
        const r = await M.post("/search", {
          query,
          collection_id: scope.value ? +scope.value : null,
          document_id: docFilter,
          file_types: [...types],
          min_score: +sens.value
        });

        if (!ctx.isCurrent()) return;
        M.clear(out);

        const cm = cols.collections.filter((c) =>
          (c.name + " " + c.description).toLowerCase().includes(query.toLowerCase())
        );

        if (cm.length) {
          out.append(h("div", { class: "sect" },
            h("h3", {}, "Matching collections"),
            h("div", { class: "row wrap" },
              cm.map((c) =>
                h("a", {
                  class: "chip",
                  href: "#/collections/" + c.id
                }, icon("folder", "sm"), `${c.name} · ${M.plural(c.document_count, "document")}`)
              )
            )
          ));
        }

        if (!r.count) {
          out.append(h("div", { class: "card" },
            r.library_empty
              ? M.empty(
                  "book",
                  "Nothing to search yet",
                  "Your library has no processed documents in this scope.",
                  h("a", { class: "btn primary", href: "#/library?upload=1" }, "Upload documents")
                )
              : M.empty(
                  "search",
                  "No results found",
                  "Nothing in your documents was relevant enough. Try different words, switch to Broad matching, or remove filters."
                )
          ));
          return;
        }

        out.append(h("div", {
          class: "row",
          style: "margin-bottom:12px"
        },
          h("span", { class: "sec small" }, `${M.plural(r.count, "result")} · ${r.took_ms} ms`),
          r.expanded_terms
            ? h("span", { class: "badge pri" }, "Also searched: " + r.expanded_terms)
            : null
        ));

        r.results.forEach((x) => out.append(h("div", { class: "card result" },
          h("div", { class: "result-h" },
            M.typeTag(x.file_type),
            h("div", { class: "grow" },
              h("div", { class: "li-t trunc", text: x.filename }),
              h("div", { class: "li-s" }, x.page ? "Page " + x.page : `Passage ${x.chunk_index + 1}`)
            ),
            M.relevance(x.score, x.relevance),
            h("a", {
              class: "btn sm",
              href: "#/library/" + x.document_id
            }, icon("eye", "sm"), "Open")
          ),
          h("div", { class: "ex" },
            M.highlight(x.text.length > 520 ? x.text.slice(0, 520) + "…" : x.text, query)
          )
        )));
      } catch (e) {
        M.clear(out);
        out.append(M.errorBox(e, go));
      }
    }

    const pre = ctx.query.get("q");
    if (pre) {
      input.value = pre;
      go();
    } else {
      input.focus();
    }
  };

  // ======================= COLLECTIONS =======================
  M.pages.collections = async function (root, param, ctx) {
    if (param && /^\d+$/.test(param)) return collectionDetail(root, +param, ctx);

    root.append(M.loading());
    const data = await M.get("/collections");
    if (!ctx.isCurrent()) return;
    M.clear(root);

    const create = async () => {
      const name = await M.prompt("New collection", "Collection name", "", "e.g. Project Phoenix");
      if (!name) return;

      try {
        const r = await M.post("/collections", { name });
        M.toast("Collection created");
        M.go("/collections/" + r.collection.id);
      } catch (e) {
        M.err(e);
      }
    };

    M.setHead(
      "Collections",
      "Group related documents so you can focus your questions.",
      h("button", { class: "btn primary", onclick: create },
        icon("plus"),
        h("span", {}, "New collection")
      )
    );

    if (!data.collections.length) {
      return root.append(h("div", { class: "card" },
        M.empty(
          "folder",
          "No collections yet",
          "Collections group related documents (for example, a project or a course). Then you can ask questions or search within just that group.",
          h("button", {
            class: "btn primary",
            onclick: create
          }, icon("plus"), "Create your first collection")
        )
      ));
    }

    root.append(h("div", { class: "grid g3" },
      data.collections.map((c) =>
        h("div", {
          class: "card col-card",
          tabindex: 0,
          role: "button",
          onclick: () => M.go("/collections/" + c.id),
          onkeydown: (e) => {
            if (e.key === "Enter") M.go("/collections/" + c.id);
          }
        },
          h("div", { class: "col-ico" }, icon("folder")),
          h("div", {},
            h("div", { class: "li-t", style: "font-size:15px", text: c.name }),
            h("div", { class: "li-s", text: c.description || "No description" })
          ),
          h("div", { class: "row" },
            h("span", { class: "badge" }, M.plural(c.document_count, "document")),
            h("span", {
              class: "li-s",
              style: "margin-left:auto"
            }, "Created " + M.fmtDate(c.created_at))
          )
        )
      )
    ));
  };

  async function collectionDetail(root, id, ctx) {
    root.append(M.loading());

    let data;
    try {
      data = await M.get("/collections/" + id);
    } catch (e) {
      M.clear(root);
      root.append(M.errorBox(e));
      return;
    }

    if (!ctx.isCurrent()) return;
    M.clear(root);

    const c = data.collection;
    M.setHead(c.name, c.description || "Collection", null);

    const refresh = () => M.render();
    const results = h("div", {});
    const input = h("input", {
      class: "input",
      placeholder: `Search within “${c.name}”…`,
      "aria-label": "Search within collection"
    });

    const doSearch = async () => {
      const query = input.value.trim();
      M.clear(results);
      if (!query) return;

      results.append(M.loading());

      try {
        const r = await M.post("/search", { query, collection_id: id });
        M.clear(results);

        if (!r.count) {
          return results.append(h("div", {
            class: "muted small",
            style: "padding:10px 2px 18px"
          }, "No relevant passages found in this collection."));
        }

        results.append(h("div", { class: "sect" },
          h("h3", {}, M.plural(r.count, "result")),
          r.results.map((x) =>
            h("div", { class: "card result" },
              h("div", { class: "result-h" },
                h("a", {
                  class: "trunc grow",
                  style: "font-weight:500",
                  href: "#/library/" + x.document_id,
                  text: x.filename + (x.page ? " · page " + x.page : "")
                }),
                M.relevance(x.score, x.relevance)
              ),
              h("div", { class: "ex" },
                M.highlight(x.text.length > 420 ? x.text.slice(0, 420) + "…" : x.text, query)
              )
            )
          )
        ));
      } catch (e) {
        M.clear(results);
        results.append(M.errorBox(e));
      }
    };

    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") doSearch();
    });

    root.append(
      h("div", { class: "crumb" },
        h("a", { href: "#/collections" }, "Collections"),
        "/",
        h("span", { class: "li-t", text: c.name })
      ),
      h("div", { class: "toolbar" },
        h("div", { class: "searchbox" }, icon("search", "sm"), input),
        h("button", { class: "btn", onclick: doSearch }, "Search"),

        h("button", {
          class: "btn",
          onclick: async () => {
            const all = (await M.get("/documents")).documents.filter((d) => !d.collection_ids.includes(id));
            if (!all.length) return M.toast("Every document is already in this collection.", "warn");

            const boxes = all.map((d) => {
              const cb = h("input", { type: "checkbox", value: d.id });
              return {
                cb,
                el: h("label", { class: "check" },
                  cb,
                  M.typeTag(d.file_type),
                  h("span", { class: "trunc", text: d.filename })
                )
              };
            });

            M.modal({
              title: "Add documents to " + c.name,
              body: h("div", {
                class: "check-list",
                style: "max-height:380px"
              }, boxes.map((b) => b.el)),
              footer: (close) => [
                h("button", {
                  class: "btn",
                  onclick: () => close()
                }, "Cancel"),
                h("button", {
                  class: "btn primary",
                  onclick: async () => {
                    const ids = boxes.filter((b) => b.cb.checked).map((b) => +b.cb.value);
                    if (!ids.length) return M.toast("Select at least one document.", "warn");

                    try {
                      await M.post(`/collections/${id}/documents`, { document_ids: ids });
                      close();
                      M.toast(`Added ${M.plural(ids.length, "document")}`);
                      refresh();
                    } catch (e) {
                      M.err(e);
                    }
                  }
                }, "Add selected")
              ]
            });
          }
        }, icon("plus", "sm"), "Add documents"),

        h("button", {
          class: "btn",
          onclick: async () => {
            const name = await M.prompt("Rename collection", "Collection name", c.name);
            if (!name || name === c.name) return;

            try {
              await M.put("/collections/" + id, { name });
              M.toast("Collection renamed");
              refresh();
            } catch (e) {
              M.err(e);
            }
          }
        }, icon("edit", "sm"), "Rename"),

        h("a", {
          class: "btn",
          href: "#/assistant",
          onclick: () => {
            try {
              sessionStorage.setItem("maevon.scope", String(id));
            } catch (e) {
              /* Ignore unavailable session storage. */
            }
          }
        }, icon("spark", "sm"), "Ask AI"),

        h("button", {
          class: "btn danger",
          onclick: async () => {
            if (!(await M.confirm(
              "Delete collection?",
              `“${c.name}” will be deleted. The ${M.plural(data.documents.length, "document")} inside it stay in your library.`,
              "Delete",
              true
            ))) return;

            try {
              await M.del("/collections/" + id);
              M.toast("Collection deleted");
              M.go("/collections");
            } catch (e) {
              M.err(e);
            }
          }
        }, icon("trash", "sm"))
      ),

      results,

      data.documents.length
        ? h("div", { class: "docs" },
            data.documents.map((d) =>
              h("div", {
                class: "card doc",
                onclick: () => M.go("/library/" + d.id),
                tabindex: 0,
                role: "button",
                onkeydown: (e) => {
                  if (e.key === "Enter") M.go("/library/" + d.id);
                }
              },
                h("div", { class: "doc-top" },
                  M.typeTag(d.file_type),
                  h("div", { class: "grow" },
                    h("div", { class: "doc-name trunc", text: d.filename }),
                    h("div", { class: "li-s" }, `${M.fmtSize(d.size_bytes)} · ${M.fmtDate(d.created_at)}`)
                  ),
                  h("button", {
                    class: "btn ghost icon",
                    title: "Remove from collection",
                    "aria-label": "Remove from collection",
                    onclick: async (e) => {
                      e.stopPropagation();
                      try {
                        await M.del(`/collections/${id}/documents/${d.id}`);
                        M.toast("Removed from collection");
                        refresh();
                      } catch (er) {
                        M.err(er);
                      }
                    }
                  }, icon("x"))
                ),
                h("div", { class: "doc-foot" }, M.statusBadge(d))
              )
            )
          )
        : h("div", { class: "card" },
            M.empty("folder", "This collection is empty", "Add documents from your library to start using it.")
          )
    );
  }

  // ======================= SOURCES =======================
  M.pages.sources = async function (root, _p, ctx) {
    root.append(M.loading());

    const filters = { q: "", origin: "" };
    const list = h("div", {});
    const count = h("span", { class: "muted small" });

    M.clear(root);

    const input = h("input", {
      class: "input",
      placeholder: "Filter by document, excerpt or conversation…",
      "aria-label": "Filter sources",
      oninput: M.debounce((e) => {
        filters.q = e.target.value.trim();
        load();
      }, 250)
    });

    const origin = h("select", {
      class: "select",
      style: "width:auto;min-width:170px",
      "aria-label": "Origin",
      onchange: (e) => {
        filters.origin = e.target.value;
        load();
      }
    },
      [["", "Conversations & research"], ["conversation", "Conversations only"], ["research", "Research only"]]
        .map(([v, t]) => h("option", { value: v }, t))
    );

    root.append(
      h("div", { class: "toolbar" },
        h("div", { class: "searchbox" }, icon("search", "sm"), input),
        origin
      ),
      h("div", { style: "margin-bottom:10px" }, count),
      list
    );

    async function load() {
      const qs = new URLSearchParams();
      if (filters.q) qs.set("q", filters.q);
      if (filters.origin) qs.set("origin", filters.origin);

      M.clear(list);
      list.append(M.loading());

      try {
        const r = await M.get("/sources?" + qs);
        if (!ctx.isCurrent()) return;

        M.clear(list);
        count.textContent = M.plural(r.total, "source");

        if (!r.sources.length) {
          return list.append(h("div", { class: "card" },
            M.empty(
              "quote",
              filters.q ? "No matching sources" : "No sources yet",
              filters.q
                ? "Try a different filter."
                : "When MAEVON answers from your documents or you run research, the passages it used are recorded here with their origin.",
              filters.q ? null : h("a", { class: "btn primary", href: "#/assistant" }, "Ask a question")
            )
          ));
        }

        r.sources.forEach((s) => list.append(h("div", { class: "card result" },
          h("div", { class: "result-h" },
            icon("file", "sm"),
            s.document_exists
              ? h("a", {
                  class: "trunc",
                  style: "font-weight:500",
                  href: "#/library/" + s.document_id,
                  text: s.filename
                })
              : h("span", {
                  class: "trunc",
                  style: "font-weight:500",
                  text: s.filename
                }),
            s.page ? h("span", { class: "badge" }, "Page " + s.page) : null,
            s.cited ? h("span", { class: "badge ok" }, "Cited") : null,
            !s.document_exists ? h("span", { class: "badge err" }, "Document deleted") : null,
            h("span", { class: "grow" }),
            s.score != null ? M.relevance(s.score, s.relevance) : null
          ),
          h("div", { class: "ex", text: s.excerpt }),
          h("div", { class: "row xs muted", style: "margin-top:10px" },
            h("span", {}, "From " + (s.origin.type === "research" ? "research" : "conversation") + ":"),
            h("a", {
              href: (s.origin.type === "research" ? "#/research/" : "#/assistant/") + s.origin.id,
              class: "trunc",
              text: s.origin.title
            }),
            h("span", {
              style: "margin-left:auto;white-space:nowrap"
            }, M.ago(s.created_at))
          )
        )));
      } catch (e) {
        M.clear(list);
        list.append(M.errorBox(e, load));
      }
    }

    load();
  };

  // ======================= HISTORY =======================
  M.pages.history = async function (root, _p, ctx) {
    root.append(M.loading());

    const [convs, research, recent] = await Promise.all([
      M.get("/conversations"),
      M.get("/research"),
      M.get("/search/recent")
    ]);

    if (!ctx.isCurrent()) return;
    M.clear(root);

    let tab = "conversations";
    const body = h("div", { class: "card card-pad" });

    const q = h("input", {
      class: "input",
      placeholder: "Search conversations…",
      "aria-label": "Search conversations",
      oninput: M.debounce(async (e) => {
        try {
          convs.conversations = (await M.get("/conversations?q=" + encodeURIComponent(e.target.value.trim()))).conversations;
          draw();
        } catch (er) {
          M.err(er);
        }
      }, 250)
    });

    const tabs = h("div", { class: "seg", style: "margin-bottom:16px" });

    const draw = () => {
      [...tabs.children].forEach((b) => b.classList.toggle("on", b.dataset.k === tab));
      M.clear(body);

      if (tab === "conversations") {
        body.append(h("div", {
          class: "searchbox",
          style: "margin-bottom:12px"
        }, icon("search", "sm"), q));

        if (!convs.conversations.length) {
          return body.append(M.empty(
            "chat",
            q.value ? "No matching conversations" : "No conversations yet",
            q.value
              ? "Try different words."
              : "Your chats with MAEVON are saved automatically and show up here.",
            q.value ? null : h("a", { class: "btn primary", href: "#/assistant" }, "Start a conversation")
          ));
        }

        convs.conversations.forEach((c) => body.append(h("div", { class: "list-item" },
          h("div", { class: "stat-ico" }, icon("chat")),
          h("a", {
            class: "grow",
            href: "#/assistant/" + c.id,
            style: "color:inherit;min-width:0"
          },
            h("div", { class: "li-t trunc", text: c.title }),
            h("div", { class: "li-s" }, `${M.plural(c.message_count, "message")} · ${M.ago(c.updated_at)}`)
          ),
          h("button", {
            class: "btn ghost icon",
            title: "Rename",
            "aria-label": "Rename",
            onclick: async () => {
              const t = await M.prompt("Rename conversation", "Title", c.title);
              if (!t) return;

              try {
                await M.put("/conversations/" + c.id, { title: t });
                c.title = t;
                draw();
                M.toast("Renamed");
              } catch (e) {
                M.err(e);
              }
            }
          }, icon("edit", "sm")),
          h("button", {
            class: "btn ghost icon danger",
            title: "Delete",
            "aria-label": "Delete",
            onclick: async () => {
              if (!(await M.confirm(
                "Delete conversation?",
                `“${c.title}” will be permanently deleted.`,
                "Delete",
                true
              ))) return;

              try {
                await M.del("/conversations/" + c.id);
                convs.conversations = convs.conversations.filter((x) => x.id !== c.id);
                draw();
                M.toast("Deleted");
              } catch (e) {
                M.err(e);
              }
            }
          }, icon("trash", "sm"))
        )));
      } else if (tab === "research") {
        if (!research.sessions.length) {
          return body.append(M.empty(
            "flask",
            "No research sessions",
            "Sessions you run in the Research Workspace are saved here.",
            h("a", { class: "btn primary", href: "#/research" }, "Start research")
          ));
        }

        research.sessions.forEach((s) => body.append(h("a", {
          class: "list-item",
          href: "#/research/" + s.id
        },
          h("div", { class: "stat-ico" }, icon("flask")),
          h("div", { class: "grow" },
            h("div", { class: "li-t trunc", text: s.question }),
            h("div", { class: "li-s" }, `${M.plural(s.evidence_count, "passage")} · ${M.ago(s.created_at)}`)
          ),
          s.has_analysis
            ? h("span", { class: "badge pri" }, "Analysed")
            : h("span", { class: "badge" }, "Evidence only")
        )));
      } else {
        if (!recent.searches.length) {
          return body.append(M.empty(
            "search",
            "No searches yet",
            "Your recent searches appear here.",
            h("a", { class: "btn primary", href: "#/search" }, "Search your knowledge")
          ));
        }

        recent.searches.forEach((s) => body.append(h("a", {
          class: "list-item",
          href: "#/search?q=" + encodeURIComponent(s.query)
        },
          h("div", { class: "stat-ico" }, icon("search")),
          h("div", { class: "grow" },
            h("div", { class: "li-t trunc", text: s.query }),
            h("div", { class: "li-s" }, M.ago(s.created_at))
          )
        )));
      }
    };

    [["conversations", "Conversations"], ["research", "Research"], ["searches", "Searches"]]
      .forEach(([k, l]) => tabs.append(h("button", {
        dataset: { k },
        onclick: () => {
          tab = k;
          draw();
        }
      }, l)));

    root.append(tabs, body);
    draw();
  };

  // ======================= HELP =======================
  M.pages.help = async function (root) {
    const step = (n, t, d) => h("div", { class: "card card-pad" },
      h("div", {
        class: "badge pri",
        style: "margin-bottom:10px"
      }, "Step " + n),
      h("div", {
        class: "li-t",
        style: "font-size:15px;margin-bottom:4px",
        text: t
      }),
      h("p", { class: "sec small", text: d })
    );

    const faq = (q, a) => h("details", { class: "faq" },
      h("summary", {}, q),
      h("div", { class: "a" }, a)
    );

    root.append(
      h("div", { class: "help-grid" },
        step(1, "Add documents", "Open the Knowledge Library and drop in PDF, Word or text files. MAEVON extracts the text and indexes it."),
        ...(M.state.status && M.state.status.ai.key_locked
          ? [
              step(2, "Ask and verify", "Ask in AI Assistant. Click a citation like S1 to see the exact passage the answer relied on."),
              step(3, "Organize", "Group related documents into Collections so you can focus your questions on one project.")
            ]
          : [
              step(2, "Connect Groq", "Paste a free Groq API key in Settings → AI configuration to enable written answers. Search works without one."),
              step(3, "Ask and verify", "Ask in AI Assistant. Click a citation like S1 to see the exact passage the answer relied on.")
            ])
      ),

      h("div", { class: "sect" },
        h("h3", {}, "Frequently asked questions"),
        faq("Where is my data stored?", "Everything stays on your computer in the data folder next to MAEVON: the database, uploaded files and logs. Only your question and the few retrieved passages are sent to Groq when you chat."),
        faq("Why does a document show “Failed”?", "Common causes are scanned PDFs without selectable text (OCR isn't supported), password-protected files or damaged files. The reason is shown on the document. Use Re-index to retry."),
        faq("How does search work without AI?", "MAEVON converts text into numeric fingerprints using a local, offline method that matches words, word forms and phrases. It's fast and private but not a deep language model, so very different wording may be missed. With a Groq key, MAEVON also expands your query with synonyms."),
        faq("Will it make things up?", "Answers are built only from retrieved passages and cite them. If nothing relevant is found, MAEVON says so instead of guessing. Always check important details against the cited source."),
        faq("I changed the chunk size. What now?", "Open Settings → Knowledge and use Re-index all so existing documents use the new settings."),
        faq("Which file types are supported?", "PDF (with selectable text), DOCX and TXT, up to the size limit shown in Settings.")
      ),

      h("div", { class: "sect" },
        h("h3", {}, "Tips"),
        h("div", { class: "card card-pad" },
          h("ul", {
            class: "sec",
            style: "margin-left:18px;display:flex;flex-direction:column;gap:6px"
          },
            h("li", {},
              "Press ",
              h("span", { class: "kbd" }, "Enter"),
              " to send a chat message and ",
              h("span", { class: "kbd" }, "Shift"),
              "+",
              h("span", { class: "kbd" }, "Enter"),
              " for a new line."
            ),
            h("li", {}, "Use a collection scope in the assistant to restrict answers to one project."),
            h("li", {}, "Click the conversation title to rename it."),
            h("li", {}, "Use the Stop button to interrupt a long answer; what was written is kept.")
          )
        )
      ),

      h("p", {
        class: "muted small",
        style: "margin-top:24px"
      }, "MAEVON · Created by Mohib Ullah")
    );
  };
})();
