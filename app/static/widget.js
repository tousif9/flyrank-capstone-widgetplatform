/* Widget bundle. Served minified at /static/widget.<content-hash>.js and cached for a year.
 *
 * The loader (/widget.js?id=...) queues its own <script> element; this bundle mounts a widget
 * right after each one. Everything renders inside a Shadow DOM so the host page's CSS can't
 * break the form and ours can't leak out. Text from the config is only ever set with
 * textContent, never innerHTML, so a widget title can't inject markup into a customer's site.
 */
(function () {
  "use strict";
  if (window.WidgetPlatform && window.WidgetPlatform.mount) return;

  var CSS = [
    ":host{all:initial}",
    ".wp{--c:#0f766e;font:15px/1.45 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;color:#1f2937;",
    "background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:20px;max-width:420px;box-sizing:border-box;",
    "box-shadow:0 6px 24px rgba(0,0,0,.08)}",
    ".wp *{box-sizing:border-box}",
    ".wp h3{margin:0 0 4px;font-size:18px}",
    ".wp p.d{margin:0 0 14px;color:#4b5563}",
    ".wp label{display:block;font-weight:600;font-size:13px;margin:10px 0 4px}",
    ".wp input,.wp textarea{width:100%;padding:9px 11px;border:1px solid #d1d5db;border-radius:8px;font:inherit}",
    ".wp textarea{min-height:90px;resize:vertical}",
    ".wp input:focus,.wp textarea:focus{outline:2px solid var(--c);outline-offset:1px;border-color:transparent}",
    ".wp .err{color:#b91c1c;font-size:13px;margin-top:3px;min-height:0}",
    ".wp button.go{margin-top:14px;width:100%;padding:10px 14px;border:0;border-radius:8px;background:var(--c);",
    "color:#fff;font:inherit;font-weight:600;cursor:pointer}",
    ".wp button.go[disabled]{opacity:.6;cursor:wait}",
    ".wp .msg{margin-top:12px;font-size:14px}",
    ".wp .msg.ok{color:#047857}.wp .msg.bad{color:#b91c1c}",
    ".hp{position:absolute!important;left:-10000px!important;width:1px;height:1px;overflow:hidden}",
    ".fab{position:fixed;right:20px;bottom:20px;z-index:2147483000;padding:12px 18px;border:0;border-radius:999px;",
    "background:var(--c);color:#fff;font:600 15px system-ui,sans-serif;cursor:pointer;box-shadow:0 6px 18px rgba(0,0,0,.2)}",
    ".panel{position:fixed;right:20px;bottom:76px;z-index:2147483000;width:min(380px,calc(100vw - 40px))}",
    ".panel[hidden]{display:none}"
  ].join("");

  function el(tag, attrs, text) {
    var node = document.createElement(tag);
    for (var k in attrs || {}) node.setAttribute(k, attrs[k]);
    if (text != null) node.textContent = text;
    return node;
  }

  function newKey() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return "k" + Date.now().toString(36) + Math.random().toString(36).slice(2, 12);
  }

  function post(url, body, key, retriesLeft) {
    // One Idempotency-Key per submit, reused on a network retry: the server stores it once.
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Idempotency-Key": key },
      body: JSON.stringify(body)
    }).catch(function (e) {
      if (retriesLeft > 0) return post(url, body, key, retriesLeft - 1);
      throw e;
    });
  }

  function render(root, cfg) {
    var card = el("div", { class: "wp", part: "card" });
    card.style.setProperty("--c", cfg.display.theme_color);
    card.appendChild(el("h3", null, cfg.title));
    if (cfg.description) card.appendChild(el("p", { class: "d" }, cfg.description));

    var form = el("form", { novalidate: "" });
    var errors = {};
    cfg.fields.forEach(function (f) {
      var id = "f-" + f.name;
      form.appendChild(el("label", { for: id }, f.label + (f.required ? " *" : "")));
      var input = f.type === "textarea" ? el("textarea", { id: id, name: f.name })
        : el("input", { id: id, name: f.name, type: f.type === "email" ? "email" : f.type === "tel" ? "tel" : "text" });
      input.maxLength = f.max_length;
      if (f.required) input.required = true;
      if (f.placeholder) input.placeholder = f.placeholder;
      if (f.type === "email") input.autocomplete = "email";
      form.appendChild(input);
      errors[f.name] = form.appendChild(el("div", { class: "err", "aria-live": "polite" }));
    });

    // The honeypot: invisible to people (and screen readers), irresistible to form-filling bots.
    var hp = el("div", { class: "hp", "aria-hidden": "true" });
    var trap = el("input", { name: "website", type: "text", tabindex: "-1", autocomplete: "off" });
    hp.appendChild(el("label", null, "Leave this empty"));
    hp.appendChild(trap);
    form.appendChild(hp);

    var button = form.appendChild(el("button", { class: "go", type: "submit" }, cfg.button_text));
    var msg = form.appendChild(el("div", { class: "msg", role: "status" }));
    card.appendChild(form);

    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      Object.keys(errors).forEach(function (k) { errors[k].textContent = ""; });
      msg.className = "msg"; msg.textContent = "";
      var fields = {};
      cfg.fields.forEach(function (f) { fields[f.name] = form.elements[f.name].value; });
      button.disabled = true;
      post(cfg.submit_url, { widget_id: cfg.id, fields: fields, website: trap.value }, newKey(), 1)
        .then(function (r) {
          return r.json().catch(function () { return {}; }).then(function (data) { return { r: r, data: data }; });
        })
        .then(function (res) {
          if (res.r.ok) {
            form.reset();
            msg.className = "msg ok"; msg.textContent = cfg.display.success_message;
          } else if (res.r.status === 422 && res.data.error && res.data.error.details) {
            res.data.error.details.forEach(function (d) { if (errors[d.field]) errors[d.field].textContent = d.message; });
            msg.className = "msg bad"; msg.textContent = "Please check the highlighted fields.";
          } else if (res.r.status === 429) {
            var wait = res.r.headers.get("Retry-After") || "a few";
            msg.className = "msg bad"; msg.textContent = "Too many attempts. Please wait " + wait + " s and try again.";
          } else {
            msg.className = "msg bad";
            msg.textContent = (res.data.error && res.data.error.message) || "Something went wrong. Please try again.";
          }
        })
        .catch(function () { msg.className = "msg bad"; msg.textContent = "Network error. Please try again."; })
        .then(function () { button.disabled = false; });
    });

    if (cfg.display.mode !== "popover") { root.appendChild(card); return; }
    var fab = el("button", { class: "fab", type: "button", "aria-expanded": "false" }, cfg.button_text);
    fab.style.setProperty("--c", cfg.display.theme_color);
    var panel = el("div", { class: "panel", hidden: "" });
    panel.appendChild(card);
    fab.addEventListener("click", function () {
      var open = panel.hasAttribute("hidden");
      if (open) panel.removeAttribute("hidden"); else panel.setAttribute("hidden", "");
      fab.setAttribute("aria-expanded", String(open));
    });
    root.appendChild(panel);
    root.appendChild(fab);
  }

  function mount(script) {
    var src = new URL(script.src, location.href);
    var id = src.searchParams.get("id");
    if (!id) { console.warn("[widget] the script tag needs ?id=<widget id>"); return; }
    var host = el("div", { "data-widget-id": id });
    if (script.parentNode && script.parentNode !== document.head) script.parentNode.insertBefore(host, script.nextSibling);
    else document.body.appendChild(host);
    var root = host.attachShadow({ mode: "open" });
    var style = el("style", null, CSS);
    root.appendChild(style);
    fetch(src.origin + "/widgets/" + encodeURIComponent(id) + "/config")
      .then(function (r) { if (!r.ok) throw new Error("config " + r.status); return r.json(); })
      .then(function (cfg) { render(root, cfg); })
      .catch(function (e) { console.warn("[widget] could not load widget " + id + ": " + e.message); });
  }

  window.WidgetPlatform = { mount: mount };
  var queued = window.__wpQueue || [];
  window.__wpQueue = { push: mount };  // later loaders mount straight away
  for (var i = 0; i < queued.length; i++) mount(queued[i]);
})();
