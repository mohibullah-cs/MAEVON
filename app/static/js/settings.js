/* MAEVON Settings: General, Appearance, AI and Knowledge. */
(function () {
  "use strict";

  const { h, icon } = M;

  M.pages.settings = async function (root, param, ctx) {
    root.append(M.loading());

    let data = await M.get("/settings");
    if (!ctx.isCurrent()) return;

    M.clear(root);

    let tab = ["general", "appearance", "ai", "knowledge"].includes(param)
      ? param
      : "general";

    const pane = h("div", {});
    const nav = h("div", { class: "set-nav" });

    const tabs = [
      ["general", "General", "user"],
      ["appearance", "Appearance", "palette"],
      ["ai", "AI configuration", "spark"],
      ["knowledge", "Knowledge", "db"]
    ];

    tabs.forEach(([key, label, image]) => {
      nav.append(
        h("button", {
          dataset: { k: key },
          onclick: () => {
            tab = key;
            history.replaceState(null, "", "#/settings/" + key);
            draw();
          }
        }, icon(image, "sm"), label)
      );
    });

    root.append(
      h("div", { class: "set-layout" }, nav, pane)
    );

    const save = async (patch, message) => {
      try {
        data = await M.put("/settings", patch);
        await M.refreshStatus();
        M.toast(message || "Settings saved");
        return true;
      } catch (error) {
        M.err(error);
        return false;
      }
    };

    const section = (title, description, ...children) =>
      h(
        "div",
        { class: "card set-sec" },
        h("h3", { text: title }),
        h("p", { class: "desc", text: description }),
        children
      );

    const field = (label, control, hint) =>
      h(
        "div",
        { class: "field" },
        h("label", {}, label),
        control,
        hint ? h("span", { class: "hint", text: hint }) : null
      );

    const slider = (label, key, min, max, step, format, hint) => {
      const output = h("output", {}, format(data.settings[key]));

      const input = h("input", {
        type: "range",
        min,
        max,
        step,
        value: data.settings[key],
        "aria-label": label,
        oninput: () => {
          output.textContent = format(+input.value);
        }
      });

      return {
        el: field(
          label,
          h("div", { class: "range-row" }, input, output),
          hint
        ),
        get: () => +input.value
      };
    };

    function draw() {
      [...nav.children].forEach(button => {
        button.classList.toggle("on", button.dataset.k === tab);
      });

      M.clear(pane);

      ({
        general,
        appearance,
        ai,
        knowledge
      })[tab]();
    }

    // ---------- GENERAL ----------

    function general() {
      const name = h("input", {
        class: "input",
        value: data.settings.user_name,
        maxlength: 60,
        placeholder: "Your name",
        "aria-label": "Display name"
      });

      pane.append(
        section(
          "Profile",
          "Your name is used in the dashboard greeting and stays on this computer.",
          field("Display name", name),
          h("button", {
            class: "btn primary",
            onclick: () => save({
              user_name: name.value.trim()
            })
          }, "Save profile")
        ),

        section(
          "Application",
          "How MAEVON stores your information.",
          h(
            "dl",
            { class: "kv" },
            h("dt", {}, "Version"),
            h("dd", {}, "1.0.0"),
            h("dt", {}, "Upload limit"),
            h("dd", {}, data.limits.max_upload_mb + " MB per file"),
            h("dt", {}, "Supported files"),
            h("dd", {}, data.limits.supported_types.map(t => t.toUpperCase()).join(", ")),
            h("dt", {}, "Search engine"),
            h("dd", {}, "Local hashed n-gram embeddings (" + data.embedder + ")"),
            h("dt", {}, "Data location"),
            h("dd", {}, "The data folder beside the application")
          )
        ),

        section(
          "About",
          "MAEVON is a professional AI knowledge assistant.",
          h(
            "dl",
            { class: "kv" },
            h("dt", {}, "Created by"),
            h("dd", {}, data.creator),
            h("dt", {}, "Language model"),
            h("dd", {}, "Groq API")
          )
        )
      );
    }

    // ---------- APPEARANCE ----------

    function appearance() {
      const accents = {
        violet: ["Violet", "linear-gradient(135deg,#8B5CF6,#A78BFA)"],
        orchid: ["Orchid", "linear-gradient(135deg,#B26BF2,#C792F7)"],
        indigo: ["Indigo", "linear-gradient(135deg,#6D7BFA,#97A1FB)"]
      };

      const swatches = h(
        "div",
        { class: "swatches" },
        data.options.accents.map(key =>
          h(
            "button",
            {
              class: "swatch" + (data.settings.accent === key ? " on" : ""),
              onclick: async () => {
                if (await save({ accent: key }, "Accent updated")) draw();
              }
            },
            h("i", { style: "background:" + accents[key][1] }),
            h("span", {}, accents[key][0])
          )
        )
      );

      const sizes = h(
        "div",
        { class: "seg" },
        data.options.text_sizes.map(key =>
          h(
            "button",
            {
              class: data.settings.text_size === key ? "on" : "",
              onclick: async () => {
                if (await save({ text_size: key }, "Text size updated")) draw();
              }
            },
            key[0].toUpperCase() + key.slice(1)
          )
        )
      );

      pane.append(
        section(
          "Theme",
          "MAEVON uses a dark purple theme designed for long reading sessions.",
          h(
            "div",
            { class: "row" },
            h("span", { class: "badge pri" }, "Dark purple"),
            h("span", { class: "muted small" }, "Light mode isn't available.")
          )
        ),

        section(
          "Accent colour",
          "Choose the purple tone used for buttons, highlights and charts.",
          swatches
        ),

        section(
          "Text size",
          "Adjust the base interface font size.",
          sizes
        )
      );
    }

    // ---------- AI CONFIGURATION ----------

    function ai() {
      const aiStatus = data.ai || {};
      const modelName = aiStatus.model || "Default model";

      const model = h("input", {
        class: "input",
        value: data.settings.model || "",
        placeholder: modelName + " (default)",
        list: "maevon-models",
        "aria-label": "Model",
        maxlength: 100
      });

      const modelList = h("datalist", {
        id: "maevon-models"
      });

      const result = h("div", {
        style: "margin-top:12px"
      });

      const expand = h("input", {
        type: "checkbox",
        checked: data.settings.expand_queries ? true : null,
        style: "accent-color:var(--primary);width:16px;height:16px"
      });

      const loadModels = async button => {
        button.disabled = true;

        try {
          const response = await M.get("/settings/models");

          M.clear(modelList);

          response.models.forEach(item => {
            modelList.append(
              h("option", { value: item })
            );
          });

          M.toast(response.models.length + " models available");
          model.focus();
        } catch (error) {
          M.err(error);
        } finally {
          button.disabled = false;
        }
      };

      const providerStatus = aiStatus.configured
        ? "AI service connected"
        : "AI service unavailable";

      pane.append(
        section(
          "AI provider",
          "MAEVON uses Groq to power its artificial intelligence features.",

          field(
            "Provider",
            h(
              "select",
              {
                class: "select",
                disabled: true,
                "aria-label": "Provider"
              },
              h("option", {}, "Groq")
            )
          ),

          h(
            "div",
            { class: "row wrap" },
            h(
              "span",
              {
                class: "badge " + (aiStatus.configured ? "ok" : "warn")
              },
              h("i", { class: "dot" }),
              providerStatus
            )
          ),

          h(
            "p",
            { class: "hint" },
            "The AI connection is managed securely by the MAEVON administrator."
          )
        ),

        section(
          "AI model",
          "Choose the language model used to generate AI responses.",

          field(
            "Model name",
            h(
              "div",
              { class: "key-row" },
              model,
              h(
                "button",
                {
                  class: "btn",
                  onclick: event => loadModels(event.currentTarget)
                },
                "Load models"
              )
            ),
            "Leave empty to use " + modelName
          ),

          modelList,

          h(
            "label",
            {
              class: "row",
              style: "margin:4px 0 16px;cursor:pointer"
            },
            expand,
            h("span", {}, "Expand searches with AI-suggested synonyms"),
            h("span", { class: "muted xs" }, "(uses one small request per question)")
          ),

          h(
            "div",
            { class: "row wrap" },

            h(
              "button",
              {
                class: "btn primary",
                onclick: () => save({
                  model: model.value.trim(),
                  expand_queries: expand.checked
                }, "AI settings saved")
              },
              "Save AI settings"
            ),

            h(
              "button",
              {
                class: "btn",
                onclick: async event => {
                  const button = event.currentTarget;

                  button.disabled = true;
                  M.clear(result);

                  result.append(
                    h(
                      "div",
                      { class: "row" },
                      h("div", { class: "spinner" }),
                      h("span", { class: "sec" }, "Testing connection…")
                    )
                  );

                  try {
                    const response = await M.post(
                      "/settings/test-connection",
                      { model: model.value.trim() || modelName }
                    );

                    M.clear(result);

                    result.append(
                      h(
                        "div",
                        {
                          class: "alert",
                          style: "border-color:rgba(95,185,138,.3);background:var(--ok-bg)"
                        },
                        icon("check"),
                        h(
                          "div",
                          {},
                          `Connected. "${response.model}" responded in ${response.latency_ms} ms.`
                        )
                      )
                    );
                  } catch (error) {
                    M.clear(result);
                    result.append(M.errorBox(error));
                  } finally {
                    button.disabled = false;
                  }
                }
              },
              icon("bolt", "sm"),
              "Test connection"
            )
          ),

          result
        ),

        section(
          "Security",
          "Your Groq API key is stored on the server and is not available through this user interface.",

          h(
            "div",
            { class: "row wrap" },
            h("span", { class: "badge ok" }, icon("shield", "sm"), "Server-managed credentials"),
            h("span", { class: "muted small" }, "Contact your administrator for configuration changes.")
          )
        )
      );
    }

    // ---------- KNOWLEDGE ----------

    function knowledge() {
      const size = slider(
        "Chunk size",
        "chunk_size",
        300,
        3000,
        50,
        value => value + " chars",
        "Larger chunks keep more context together; smaller chunks give more precise matches."
      );

      const overlap = slider(
        "Chunk overlap",
        "chunk_overlap",
        0,
        1000,
        25,
        value => value + " chars",
        "Shared text between neighbouring chunks."
      );

      const topk = slider(
        "Retrieval limit",
        "top_k",
        1,
        15,
        1,
        value => value + " passages",
        "How many passages are given to the AI for each question."
      );

      const threshold = slider(
        "Similarity threshold",
        "similarity_threshold",
        0,
        0.6,
        0.02,
        value => value.toFixed(2),
        "Higher values return fewer, more relevant passages."
      );

      pane.append(
        section(
          "Indexing",
          "Applied to documents when they are processed.",

          size.el,
          overlap.el,

          h(
            "div",
            { class: "row wrap" },

            h(
              "button",
              {
                class: "btn primary",
                onclick: async () => {
                  if (overlap.get() > size.get() / 2) {
                    return M.toast(
                      "Overlap can be at most half the chunk size.",
                      "warn"
                    );
                  }

                  await save({
                    chunk_size: size.get(),
                    chunk_overlap: overlap.get()
                  }, "Indexing settings saved");
                }
              },
              "Save indexing"
            ),

            h(
              "button",
              {
                class: "btn",
                onclick: async () => {
                  const confirmed = await M.confirm(
                    "Re-index all documents?",
                    "Every document will be re-read and re-indexed. Your files will not be changed.",
                    "Re-index all"
                  );

                  if (!confirmed) return;

                  try {
                    const response = await M.post("/documents/reindex-all");
                    M.toast(
                      "Re-indexing " + M.plural(response.count, "document") + "…"
                    );
                  } catch (error) {
                    M.err(error);
                  }
                }
              },
              icon("refresh", "sm"),
              "Re-index all"
            )
          )
        ),

        section(
          "Retrieval",
          "Controls which passages are considered relevant.",

          topk.el,
          threshold.el,

          h(
            "button",
            {
              class: "btn primary",
              onclick: () => save({
                top_k: topk.get(),
                similarity_threshold: threshold.get()
              }, "Retrieval settings saved")
            },
            "Save retrieval"
          )
        ),

        section(
          "Supported documents",
          "File types MAEVON can read.",

          h(
            "div",
            { class: "row wrap" },
            data.limits.supported_types.map(type =>
              h("span", { class: "badge pri" }, type.toUpperCase())
            ),
            h(
              "span",
              { class: "muted small" },
              `Up to ${data.limits.max_upload_mb} MB each. Scanned PDFs without text are not supported.`
            )
          )
        )
      );
    }

    draw();
  };
})();