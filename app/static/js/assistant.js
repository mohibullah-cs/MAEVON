
/* AI Assistant: General, Knowledge, and Research modes. */
(function () {
  "use strict";
  const { h, icon } = M;

  function groupConvs(list) {
    const groups = {
      Today: [],
      Yesterday: [],
      "Previous 7 days": [],
      Earlier: [],
    };

    const now = new Date();
    const sod = new Date(
      now.getFullYear(),
      now.getMonth(),
      now.getDate()
    ).getTime();

    list.forEach((c) => {
      const t = new Date(c.updated_at).getTime();

      (
        t >= sod
          ? groups.Today
          : t >= sod - 864e5
          ? groups.Yesterday
          : t >= sod - 6 * 864e5
          ? groups["Previous 7 days"]
          : groups.Earlier
      ).push(c);
    });

    return Object.entries(groups).filter(([, v]) => v.length);
  }

  function modeFromHistory(mode) {
    if (
      [
        "grounded",
        "no_support",
        "empty_library",
        "retrieval_only",
      ].includes(mode)
    ) {
      return "knowledge";
    }

    if (mode === "research") {
      return "research";
    }

    return "general";
  }

  M.pages.assistant = async function (root, param, ctx) {
    root.classList.add("fill");
    root.append(M.loading());

    const [convs, sug, cols, convData] = await Promise.all([
      M.get("/conversations"),
      M.get("/suggestions"),
      M.get("/collections"),
      param && /^\d+$/.test(param)
        ? M.get("/conversations/" + param).catch((e) =>
            e.status === 404 ? null : Promise.reject(e)
          )
        : Promise.resolve(null),
    ]);

    if (!ctx.isCurrent()) return;

    M.clear(root);

    let convId = convData ? convData.conversation.id : null;
    let title = convData
      ? convData.conversation.title
      : "New conversation";

    let convList = convs.conversations;
    let busy = false;
    let abort = null;

    const status = M.state.status;

    // --------------------------------------------------
    // Conversation sidebar
    // --------------------------------------------------

    const listEl = h("div", { class: "conv-list" });

    const drawList = () => {
      M.clear(listEl);

      if (!convList.length) {
        listEl.append(
          h(
            "div",
            {
              class: "muted small",
              style: "padding:18px 10px",
            },
            "Your conversations will appear here."
          )
        );
        return;
      }

      groupConvs(convList).forEach(([g, items]) => {
        listEl.append(
          h("div", {
            class: "conv-group",
            text: g,
          })
        );

        items.forEach((c) => {
          listEl.append(
            h(
              "div",
              {
                class:
                  "conv-item" +
                  (c.id === convId ? " on" : ""),
                tabindex: 0,
                role: "button",

                onclick: () => {
                  layout.classList.remove("conv-open");
                  M.go("/assistant/" + c.id);
                },

                onkeydown: (e) => {
                  if (e.key === "Enter") {
                    M.go("/assistant/" + c.id);
                  }
                },
              },

              icon("chat", "sm"),

              h("span", {
                class: "t",
                title: c.title,
                text: c.title,
              }),

              h(
                "button",
                {
                  class: "x",
                  "aria-label": "Delete conversation",

                  onclick: async (e) => {
                    e.stopPropagation();

                    if (
                      !(await M.confirm(
                        "Delete conversation?",
                        `“${c.title}” and its messages will be permanently deleted.`,
                        "Delete",
                        true
                      ))
                    ) {
                      return;
                    }

                    try {
                      await M.del("/conversations/" + c.id);

                      convList = convList.filter(
                        (x) => x.id !== c.id
                      );

                      if (c.id === convId) {
                        M.go("/assistant");
                      } else {
                        drawList();
                      }

                      M.toast("Conversation deleted");
                    } catch (er) {
                      M.err(er);
                    }
                  },
                },
                icon("trash", "sm")
              )
            )
          );
        });
      });
    };

    const refreshList = async () => {
      try {
        convList = (
          await M.get("/conversations")
        ).conversations;

        drawList();
      } catch (e) {
        // Ignore sidebar refresh errors.
      }
    };

    const panel = h(
      "aside",
      { class: "conv-panel" },

      h(
        "button",
        {
          class: "btn primary",
          onclick: () => {
            layout.classList.remove("conv-open");
            M.go("/assistant");
          },
        },
        icon("plus"),
        "New chat"
      ),

      listEl
    );

    // --------------------------------------------------
    // Header and conversation title
    // --------------------------------------------------

    const titleEl = h(
      "div",
      {
        class: "chat-title trunc",
        title: "Click to rename",
        tabindex: 0,
        role: "button",
        onclick: rename,

        onkeydown: (e) => {
          if (e.key === "Enter") rename();
        },
      },
      title
    );

    async function rename() {
      if (!convId) {
        return M.toast(
          "Send a message first, then you can rename the conversation.",
          "warn"
        );
      }

      const input = h("input", {
        class: "title-input",
        value: title,
        maxlength: 120,
      });

      titleEl.replaceWith(input);
      input.focus();
      input.select();

      let finished = false;

      const finish = async (save) => {
        if (finished) return;
        finished = true;

        const v = input.value.trim();

        if (save && v && v !== title) {
          try {
            await M.put("/conversations/" + convId, {
              title: v,
            });

            title = v;
            M.toast("Conversation renamed");
            refreshList();
          } catch (e) {
            M.err(e);
          }
        }

        titleEl.textContent = title;
        input.replaceWith(titleEl);
      };

      input.addEventListener("blur", () => finish(true));

      input.addEventListener("keydown", (e) => {
        if (e.key === "Enter") finish(true);
        if (e.key === "Escape") finish(false);
      });
    }

    // --------------------------------------------------
    // Collection selector
    // --------------------------------------------------

    const scope = h(
      "select",
      {
        class: "select scope",
        "aria-label": "Search scope",
        title: "Limit answers to one collection",
      },

      h(
        "option",
        { value: "" },
        "All documents"
      ),

      cols.collections.map((c) =>
        h(
          "option",
          { value: c.id },
          c.name
        )
      )
    );

    try {
      const pre = sessionStorage.getItem("maevon.scope");

      if (pre) {
        scope.value = pre;
        sessionStorage.removeItem("maevon.scope");
      }
    } catch (e) {
      // Ignore storage errors.
    }

    // --------------------------------------------------
    // Three assistant modes
    // --------------------------------------------------

    const modeSelect = h(
      "select",
      {
        class: "select scope",
        "aria-label": "Assistant mode",
        title: "Choose how MAEVON answers",
      },

      h(
        "option",
        { value: "general" },
        "General"
      ),

      h(
        "option",
        { value: "knowledge" },
        "Knowledge"
      ),

      h(
        "option",
        { value: "research" },
        "Research"
      )
    );

    modeSelect.value = "general";

    const head = h(
      "div",
      { class: "chat-head" },

      h(
        "button",
        {
          class: "btn ghost icon conv-toggle",
          "aria-label": "Conversations",
          onclick: () =>
            layout.classList.toggle("conv-open"),
        },
        icon("chat")
      ),

      titleEl,
      modeSelect,
      scope,

      h(
        "button",
        {
          class: "btn ghost icon",
          title: "Clear conversation",
          "aria-label": "Clear conversation",
          onclick: clearConv,
        },
        icon("refresh")
      ),

      h(
        "button",
        {
          class: "btn ghost icon",
          title: "New chat",
          "aria-label": "New chat",
          onclick: () => M.go("/assistant"),
        },
        icon("plus")
      )
    );

    // --------------------------------------------------
    // Messages
    // --------------------------------------------------

    const msgsIn = h("div", {
      class: "msgs-in",
    });

    const messages = h(
      "div",
      {
        class: "messages",
        "aria-live": "polite",
      },
      msgsIn
    );

    const toBottom = () => {
      messages.scrollTop = messages.scrollHeight;
    };

    // --------------------------------------------------
    // Mode descriptions
    // --------------------------------------------------

    function showWelcome() {
      M.clear(msgsIn);

      const selectedMode = modeSelect.value;

      let heading = "How can I help you think today?";
      let description =
        "Ask general questions, get explanations, write, code, and explore ideas.";

      if (selectedMode === "knowledge") {
        heading = "Ask your knowledge library";

        description =
          "Ask questions about your uploaded documents. MAEVON will search your library and use relevant document evidence alongside general knowledge when appropriate.";
      }

      if (selectedMode === "research") {
        heading = "Start your research";

        description =
          "Investigate questions in depth using evidence, sources, analysis, and clearly stated limitations. Ask about a topic or research your uploaded documents.";
      }

      const w = h(
        "div",
        { class: "welcome-chat" },

        h("img", {
          src: "/static/img/brand/maevon-mark.svg",
          alt: "",
        }),

        h("h2", {}, heading),

        h("p", {}, description)
      );

      if (
        selectedMode === "knowledge" &&
        sug.has_documents
      ) {
        w.append(
          h(
            "div",
            { class: "suggest" },

            sug.suggestions.map((q) =>
              h(
                "button",
                {
                  onclick: () => send(q),
                },
                q
              )
            )
          )
        );
      } else if (
        selectedMode === "knowledge" &&
        !sug.has_documents
      ) {
        w.append(
          h(
            "a",
            {
              class: "btn primary",
              href: "#/library?upload=1",
            },
            icon("upload"),
            "Upload your first document"
          )
        );
      }

      msgsIn.append(w);
    }

    // --------------------------------------------------
    // Sources
    // Display one card per document, even if multiple
    // passages from that document were cited.
    // --------------------------------------------------

    function sourcesBlock(sources, mode) {
      if (!sources || !sources.length) {
        return null;
      }

      const cited = sources.filter((x) => x.cited);

      if (!cited.length) {
        return null;
      }

      const grouped = new Map();

      cited.forEach((x) => {
        const filename = (x.filename || "Untitled document").trim();

        const key = x.document_id
          ? "document:" + x.document_id
          : "filename:" + filename.toLowerCase().replace(/\s+/g, " ");

        if (!grouped.has(key)) {
          grouped.set(key, {
            filename,
            document_id: x.document_id,
            refs: [],
            pages: [],
            texts: [],
          });
        }

        const group = grouped.get(key);

        const ref = String(x.ref);

        if (!group.refs.includes(ref)) {
          group.refs.push(ref);
        }

        if (
          x.page != null &&
          !group.pages.includes(String(x.page))
        ) {
          group.pages.push(String(x.page));
        }

        if (x.text && !group.texts.includes(x.text)) {
          group.texts.push(x.text);
        }
      });

      const wrap = h("div", {
        class: "sources",
      });

      wrap.append(
        h(
          "div",
          { class: "sources-h" },
          icon("quote", "sm"),
          "Sources"
        )
      );

      grouped.forEach((x) => {
        const ex = h("div", {
          class: "ex",
          hidden: true,
        });

        x.texts.forEach((text) => {
          ex.append(h("p", { text }));
        });

        const pageLabel = x.pages.length
          ? " · page " + x.pages.join(", ")
          : "";

        const sourceCard = h(
          "div",
          {
            class: "src",
            dataset: {
              refs: x.refs.join(" "),
            },
          },

          h(
            "button",
            {
              type: "button",
              "aria-expanded": "false",

              onclick: (e) => {
                ex.hidden = !ex.hidden;

                e.currentTarget.setAttribute(
                  "aria-expanded",
                  String(!ex.hidden)
                );
              },
            },

            h(
              "span",
              { class: "ref" },
              x.refs.map((ref) => "S" + ref).join(", ")
            ),

            h("span", {
              class: "trunc grow",
              text: x.filename + pageLabel,
            })
          ),

          x.document_id
            ? h(
                "a",
                {
                  href: "#/library/" + x.document_id,
                  class: "btn ghost sm",
                  title: "Open document",
                },
                icon("eye", "sm")
              )
            : null,

          ex
        );

        wrap.append(sourceCard);
      });

      return wrap;
    }

    function cite(bubble, n) {
      const el = bubble.querySelector(
        `.src[data-refs~="${n}"]`
      );

      if (!el) return;

      const ex = el.querySelector(".ex");

      if (ex) {
        ex.hidden = false;
      }

      const button = el.querySelector("button");

      if (button) {
        button.setAttribute("aria-expanded", "true");
      }

      el.scrollIntoView({
        block: "nearest",
        behavior: "smooth",
      });

      el.classList.add("flash");

      setTimeout(() => {
        el.classList.remove("flash");
      }, 1400);
    }

    // --------------------------------------------------
    // Message renderer
    // --------------------------------------------------

    function addMsg(role, content, o) {
      o = o || {};

      const isAI = role === "assistant";

      const bubble = h("div", {
        class: "bubble",
      });

      const body = h("div", {
        class: "b-body" + (o.error ? " err" : ""),
      });

      bubble.append(body);

      const setContent = (text, streaming) => {
        M.clear(body);

        if (isAI) {
          body.append(
            M.markdown(text, {
              onCite: (n) => cite(bubble, n),
            })
          );

          if (streaming) {
            if (
              body.lastElementChild &&
              body.lastElementChild.lastElementChild
            ) {
              body.lastElementChild.append(
                h("span", { class: "cursor" })
              );
            } else {
              body.append(
                h("span", { class: "cursor" })
              );
            }
          }
        } else {
          body.textContent = text;
        }
      };

      if (o.typing) {
        body.append(
          h(
            "div",
            {
              class: "typing",
              "aria-label": "MAEVON is thinking",
            },
            h("i"),
            h("i"),
            h("i")
          )
        );
      } else {
        setContent(content);
      }

      const el = h(
        "div",
        {
          class: "msg " + (isAI ? "ai" : "user"),
        },

        isAI
          ? h(
              "div",
              { class: "avatar ai" },
              h("img", {
                src: "/static/img/brand/maevon-mark.svg",
                alt: "",
              })
            )
          : h(
              "div",
              { class: "avatar me" },
              (
                status &&
                status.settings.user_name
                  ? status.settings.user_name[0]
                  : "Y"
              ).toUpperCase()
            ),

        bubble
      );

      msgsIn.append(el);

      const api = {
        el,
        bubble,
        body,
        text: content || "",

        set(text, streaming) {
          api.text = text;
          setContent(text, streaming);
        },

        finish(createdAt, sources, mode) {
          api.text = api.text.trim();

          const sb = sourcesBlock(sources, mode);

          if (sb) {
            bubble.append(sb);
          }

          const meta = h(
            "div",
            { class: "b-meta" },
            createdAt ? M.fmtTime(createdAt) : ""
          );

          if (isAI && !o.error) {
            meta.append(
              h(
                "button",
                {
                  class: "btn ghost",
                  onclick: () => M.copy(api.text),
                },
                icon("copy", "sm"),
                "Copy"
              )
            );
          }

          if (isAI && mode === "general") {
            meta.append(
              h(
                "span",
                { class: "badge" },
                "General"
              )
            );
          }

          if (
            isAI &&
            [
              "grounded",
              "no_support",
              "empty_library",
              "retrieval_only",
            ].includes(mode)
          ) {
            meta.append(
              h(
                "span",
                {
                  class:
                    mode === "grounded"
                      ? "badge pri"
                      : "badge",
                },
                mode === "grounded"
                  ? "Knowledge"
                  : "Knowledge mode"
              )
            );
          }

          if (isAI && mode === "research") {
            meta.append(
              h(
                "span",
                { class: "badge pri" },
                "Research"
              )
            );
          }

          bubble.append(meta);
        },
      };

      return api;
    }

    // --------------------------------------------------
    // Conversation history
    // --------------------------------------------------

    function renderHistory(data) {
      M.clear(msgsIn);

      if (!data.messages.length) {
        return showWelcome();
      }

      const lastAssistant = [...data.messages]
        .reverse()
        .find((m) => m.role === "assistant");

      if (lastAssistant) {
        modeSelect.value = modeFromHistory(
          lastAssistant.mode
        );

        updateModeUI();
      }

      data.messages.forEach((m) => {
        const a = addMsg(m.role, m.content);

        a.finish(
          m.created_at,
          m.sources,
          m.mode
        );
      });

      setTimeout(toBottom, 0);
    }

    // --------------------------------------------------
    // Composer
    // --------------------------------------------------

    const ta = h("textarea", {
      rows: 1,
      placeholder: "Ask MAEVON anything…",
      maxlength: 8000,
      "aria-label": "Message",
    });

    function updateModeUI() {
      const selectedMode = modeSelect.value;

      if (selectedMode === "knowledge") {
        ta.placeholder =
          "Ask about your uploaded documents…";
      } else if (selectedMode === "research") {
        ta.placeholder =
          "What would you like to research?";
      } else {
        ta.placeholder =
          "Ask MAEVON anything…";
      }

      scope.disabled =
        busy || selectedMode === "general";
    }

    modeSelect.addEventListener("change", () => {
      updateModeUI();

      if (!msgsIn.querySelector(".msg")) {
        showWelcome();
      }
    });

    scope.disabled = true;

    const sendBtn = h(
      "button",
      {
        class: "send",
        "aria-label": "Send message",
        title: "Send (Enter)",

        onclick: () =>
          busy ? stop() : send(),
      },
      icon("send")
    );

    const grow = () => {
      ta.style.height = "auto";

      ta.style.height =
        Math.min(ta.scrollHeight, 180) + "px";
    };

    ta.addEventListener("input", grow);

    ta.addEventListener("keydown", (e) => {
      if (
        e.key === "Enter" &&
        !e.shiftKey &&
        !e.isComposing
      ) {
        e.preventDefault();

        if (!busy) {
          send();
        }
      }
    });

    const composer = h(
      "div",
      { class: "composer-wrap" },

      h(
        "div",
        { class: "composer" },
        ta,
        sendBtn
      ),

      h(
        "div",
        { class: "composer-note" },
        "MAEVON can make mistakes. Check important details against the cited sources."
      )
    );

    // --------------------------------------------------
    // Busy state
    // --------------------------------------------------

    function setBusy(v) {
      busy = v;

      modeSelect.disabled = v;

      scope.disabled =
        v || modeSelect.value === "general";

      M.clear(sendBtn);

      sendBtn.append(
        icon(v ? "stop" : "send")
      );

      sendBtn.classList.toggle("stop", v);

      sendBtn.setAttribute(
        "aria-label",
        v ? "Stop generating" : "Send message"
      );

      sendBtn.title = v
        ? "Stop generating"
        : "Send (Enter)";
    }

    function stop() {
      if (abort) {
        abort.abort();
      }
    }

    // --------------------------------------------------
    // Clear conversation
    // --------------------------------------------------

    async function clearConv() {

      if (!convId) {
        return M.toast(
          "This conversation is already empty.",
          "warn"
        );
      }

      if (
        !(await M.confirm(
          "Clear conversation?",
          "All messages in this conversation will be deleted. The conversation itself is kept.",
          "Clear",
          true
        ))
      ) {
        return;
      }

      try {
        await M.del(
          `/conversations/${convId}/messages`
        );

        showWelcome();
        refreshList();

        M.toast("Conversation cleared");
      } catch (e) {
        M.err(e);
      }
    }

    // --------------------------------------------------
    // Send message
    // --------------------------------------------------

    async function send(text) {
      text = (text || ta.value).trim();

      if (!text || busy) {
        return;
      }

      const selectedMode = modeSelect.value;

      ta.value = "";
      grow();

      if (msgsIn.querySelector(".welcome-chat")) {
        M.clear(msgsIn);
      }

      addMsg("user", text).finish(
        new Date().toISOString()
      );

      const ai = addMsg(
        "assistant",
        "",
        { typing: true }
      );

      toBottom();
      setBusy(true);

      abort = new AbortController();

      let acc = "";
      let sources = [];
      let mode = null;
      let finished = false;
      let errored = false;
      let raf = 0;

      const paint = () => {
        raf = 0;
        ai.set(acc, true);
        toBottom();
      };

      try {
        const res = await fetch(
          "/api/chat/stream",
          {
            method: "POST",

            headers: {
              "Content-Type": "application/json",
            },

            signal: abort.signal,

            body: JSON.stringify({
              message: text,
              mode: selectedMode,
              conversation_id: convId,

              collection_id:
                selectedMode !== "general" &&
                scope.value
                  ? +scope.value
                  : null,
            }),
          }
        );

        if (!res.ok) {
          let m = "Something went wrong.";

          try {
            m = (await res.json()).error.message;
          } catch (e) {
            // Ignore invalid error response.
          }

          throw new M.ApiError(
            m,
            "http",
            res.status
          );
        }

        const reader = res.body.getReader();
        const dec = new TextDecoder();

        let buf = "";

        for (;;) {
          const { value, done } = await reader.read();

          if (done) break;

          buf += dec.decode(value, {
            stream: true,
          });

          let idx;

          while (
            (idx = buf.indexOf("\n\n")) >= 0
          ) {
            const chunk = buf.slice(0, idx);

            buf = buf.slice(idx + 2);

            if (!chunk.startsWith("data: ")) {
              continue;
            }

            const ev = JSON.parse(
              chunk.slice(6)
            );

            if (ev.type === "start") {
              if (!convId) {
                convId = ev.conversation_id;

                history.replaceState(
                  null,
                  "",
                  "#/assistant/" + convId
                );
              }

              if (ev.title) {
                title = ev.title;
                titleEl.textContent = title;
              }

              refreshList();
            } else if (ev.type === "meta") {
              mode = ev.mode;
              sources = ev.sources || sources;
            } else if (ev.type === "delta") {
              acc += ev.text;

              if (!raf) {
                raf = requestAnimationFrame(paint);
              }
            } else if (ev.type === "done") {
              finished = true;

              sources = ev.sources || sources;

              if (ev.content) {
                acc = ev.content;
              }

              if (raf) {
                cancelAnimationFrame(raf);
              }

              ai.set(acc, false);

              ai.finish(
                ev.created_at,
                sources,
                mode
              );
            } else if (ev.type === "error") {
              errored = true;

              if (raf) {
                cancelAnimationFrame(raf);
              }

              ai.el
                .querySelector(".b-body")
                .classList.add("err");

              M.clear(ai.body);

              if (acc) {
                ai.body.append(
                  M.markdown(acc),

                  h(
                    "p",
                    {
                      class: "xs muted",
                      style: "margin-top:8px",
                    },
                    "Response interrupted."
                  )
                );
              }

              ai.body.append(
                h(
                  "div",
                  {
                    class: "row",
                    style: "align-items:flex-start",
                  },

                  icon("alert"),

                  h(
                    "div",
                    { class: "grow" },

                    ev.message,

                    ev.code === "missing_key" ||
                    ev.code === "auth_failed" ||
                    ev.code === "model_unavailable"
                      ? h(
                          "div",
                          { style: "margin-top:8px" },

                          h(
                            "a",
                            {
                              class: "btn sm",
                              href: "#/settings/ai",
                            },
                            "Open AI settings"
                          )
                        )
                      : h(
                          "div",
                          { style: "margin-top:8px" },

                          h(
                            "button",
                            {
                              class: "btn sm",

                              onclick: () => {
                                ai.el.remove();
                                send(text);
                              },
                            },
                            "Try again"
                          )
                        )
                  )
                )
              );

              ai.finish(
                new Date().toISOString(),
                sources,
                null
              );
            }
          }
        }

        if (!finished && !errored) {
          ai.set(
            acc || "No response was received.",
            false
          );

          ai.finish(
            new Date().toISOString(),
            sources,
            mode
          );
        }
      } catch (e) {
        if (raf) {
          cancelAnimationFrame(raf);
        }

        if (e.name === "AbortError") {
          if (acc) {
            ai.set(
              acc + "\n\n*(stopped)*",
              false
            );

            ai.finish(
              new Date().toISOString(),
              sources,
              mode
            );
          } else {
            ai.el.remove();
          }
        } else {
          M.clear(ai.body);

          ai.body.classList.add("err");

          ai.body.append(
            h(
              "div",
              {
                class: "row",
                style: "align-items:flex-start",
              },

              icon("alert"),

              h(
                "div",
                { class: "grow" },

                e.code === "network" ||
                e.name === "TypeError"
                  ? "Lost connection to the MAEVON server. Check that it's still running, then try again."
                  : e.message,

                h(
                  "div",
                  { style: "margin-top:8px" },

                  h(
                    "button",
                    {
                      class: "btn sm",

                      onclick: () => {
                        ai.el.remove();
                        send(text);
                      },
                    },
                    "Try again"
                  )
                )
              )
            )
          );
        }
      } finally {
        setBusy(false);

        abort = null;

        toBottom();
        refreshList();
        ta.focus();
      }
    }

    // --------------------------------------------------
    // Final layout
    // --------------------------------------------------

    const chat = h(
      "section",
      { class: "chat" },
      head,
      messages,
      composer
    );

    const layout = h(
      "div",
      { class: "chat-layout" },
      panel,
      chat
    );

    root.append(layout);

    drawList();

    if (param && !convData) {
      M.toast(
        "That conversation no longer exists.",
        "warn"
      );

      showWelcome();

      history.replaceState(
        null,
        "",
        "#/assistant"
      );
    } else if (convData) {
      renderHistory(convData);
    } else {
      showWelcome();
    }

    if (!status || !status.ai.configured) {
      msgsIn.prepend(
        h(
          "div",
          { class: "alert info" },

          icon("info"),

          h(
            "div",
            { class: "grow" },

            "AI answers need a Groq API key. You can still search your documents. ",

            h(
              "a",
              { href: "#/settings/ai" },
              "Add a key in Settings"
            ),

            "."
          )
        )
      );
    }

    M.onCleanup(() => {
      if (abort) {
        abort.abort();
      }
    });

    if (matchMedia("(min-width:901px)").matches) {
      ta.focus();
    }
  };
})();
