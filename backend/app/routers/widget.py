"""Serve the embeddable vanilla JavaScript website feedback widget."""

from fastapi import APIRouter, Response

router = APIRouter(tags=["Website Widget"])

WIDGET_JS = """(function () {
  "use strict";

  var scriptEl = document.currentScript;
  if (!scriptEl) {
    var scripts = document.getElementsByTagName("script");
    for (var i = scripts.length - 1; i >= 0; i--) {
      if ((scripts[i].getAttribute("src") || "").indexOf("widget.js") !== -1) {
        scriptEl = scripts[i];
        break;
      }
    }
  }
  if (!scriptEl) return;

  var token = scriptEl.getAttribute("data-product-token");
  if (!token) {
    console.warn("[FeedbackPulse Widget] Missing data-product-token attribute.");
    return;
  }

  var apiBase = scriptEl.getAttribute("data-api-base");
  if (!apiBase) {
    try {
      apiBase = new URL(scriptEl.src, window.location.href).origin;
    } catch (_) {
      apiBase = window.location.origin;
    }
  }
  apiBase = apiBase.replace(/\\/$/, "");

  var position = scriptEl.getAttribute("data-position") === "bottom-left" ? "left" : "right";
  var titleText = scriptEl.getAttribute("data-title") || "Share Feedback";

  var host = document.createElement("div");
  host.setAttribute("data-pm-widget-host", "true");
  document.body.appendChild(host);

  var shadow = host.attachShadow({ mode: "open" });

  var style = document.createElement("style");
  style.textContent = [
    ":host { all: initial; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }",
    ".pm-wrap { position: fixed; bottom: 20px; " + position + ": 20px; z-index: 2147483000; }",
    ".pm-btn { background: #0f4c81; color: #fff; border: none; border-radius: 999px; padding: 11px 18px; font-size: 14px; font-weight: 600; cursor: pointer; box-shadow: 0 8px 24px rgba(15, 76, 129, 0.28); transition: transform 0.15s ease, background 0.15s ease; }",
    ".pm-btn:hover { background: #0c3d68; transform: translateY(-1px); }",
    ".pm-panel { display: none; width: 320px; max-width: calc(100vw - 32px); background: #ffffff; color: #1e293b; border: 1px solid #e2e8f0; border-radius: 12px; box-shadow: 0 18px 40px rgba(15, 23, 42, 0.18); margin-bottom: 12px; overflow: hidden; }",
    ".pm-panel.open { display: block; }",
    ".pm-head { display: flex; justify-content: space-between; align-items: center; padding: 12px 14px; background: #f8fafc; border-bottom: 1px solid #e2e8f0; }",
    ".pm-title { font-size: 14px; font-weight: 700; margin: 0; color: #0f172a; }",
    ".pm-close { background: transparent; border: none; font-size: 18px; line-height: 1; color: #64748b; cursor: pointer; padding: 2px 6px; }",
    ".pm-body { padding: 14px; display: flex; flex-direction: column; gap: 10px; }",
    ".pm-label { font-size: 12px; font-weight: 600; color: #475569; display: block; margin-bottom: 4px; }",
    ".pm-input, .pm-textarea { width: 100%; box-sizing: border-box; font-family: inherit; font-size: 13px; border: 1px solid #cbd5e1; border-radius: 8px; padding: 8px 10px; color: #0f172a; background: #fff; }",
    ".pm-textarea { min-height: 88px; resize: vertical; }",
    ".pm-input:focus, .pm-textarea:focus { outline: 2px solid #93c5fd; border-color: #0f4c81; }",
    ".pm-submit { background: #0f4c81; color: #fff; border: none; border-radius: 8px; padding: 9px 12px; font-size: 13px; font-weight: 600; cursor: pointer; }",
    ".pm-submit:disabled { opacity: 0.6; cursor: not-allowed; }",
    ".pm-status { font-size: 12px; padding: 8px 10px; border-radius: 6px; display: none; }",
    ".pm-status.ok { display: block; background: #ecfdf5; color: #065f46; border: 1px solid #a7f3d0; }",
    ".pm-status.err { display: block; background: #fef2f2; color: #991b1b; border: 1px solid #fecaca; }"
  ].join("\\n");

  var wrap = document.createElement("div");
  wrap.className = "pm-wrap";
  wrap.innerHTML = [
    '<div class="pm-panel" role="dialog" aria-label="Product Feedback">',
    '  <div class="pm-head">',
    '    <h3 class="pm-title"></h3>',
    '    <button type="button" class="pm-close" aria-label="Close">&times;</button>',
    '  </div>',
    '  <form class="pm-body">',
    '    <div>',
    '      <label class="pm-label">Your Name (optional)</label>',
    '      <input type="text" class="pm-input" name="author_name" maxlength="100" placeholder="Jane Doe" />',
    '    </div>',
    '    <div>',
    '      <label class="pm-label">Feedback *</label>',
    '      <textarea class="pm-textarea" name="content" required minlength="3" maxlength="2500" placeholder="Tell us what you like, bugs you found, or features you want..."></textarea>',
    '    </div>',
    '    <div class="pm-status" aria-live="polite"></div>',
    '    <button type="submit" class="pm-submit">Send Feedback</button>',
    '  </form>',
    '</div>',
    '<button type="button" class="pm-btn">Feedback</button>'
  ].join("");

  shadow.appendChild(style);
  shadow.appendChild(wrap);

  var titleEl = shadow.querySelector(".pm-title");
  titleEl.textContent = titleText;

  var panel = shadow.querySelector(".pm-panel");
  var toggleBtn = shadow.querySelector(".pm-btn");
  var closeBtn = shadow.querySelector(".pm-close");
  var form = shadow.querySelector("form");
  var authorInput = shadow.querySelector("input[name='author_name']");
  var contentInput = shadow.querySelector("textarea[name='content']");
  var submitBtn = shadow.querySelector(".pm-submit");
  var statusBox = shadow.querySelector(".pm-status");

  function setStatus(kind, message) {
    statusBox.className = "pm-status" + (kind ? " " + kind : "");
    statusBox.textContent = message || "";
  }

  toggleBtn.addEventListener("click", function () {
    panel.classList.toggle("open");
  });
  closeBtn.addEventListener("click", function () {
    panel.classList.remove("open");
  });

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var text = (contentInput.value || "").trim();
    if (text.length < 3) {
      setStatus("err", "Please enter at least 3 characters.");
      return;
    }

    submitBtn.disabled = true;
    setStatus("", "");

    fetch(apiBase + "/api/ingest/widget", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Product-Token": token
      },
      body: JSON.stringify({
        content: text,
        author_name: (authorInput.value || "").trim() || null,
        page_url: window.location.href
      })
    })
      .then(function (resp) {
        return resp.json().then(function (data) {
          return { ok: resp.ok, data: data };
        });
      })
      .then(function (result) {
        if (!result.ok) {
          setStatus("err", (result.data && result.data.detail) || "Could not submit feedback.");
          return;
        }
        setStatus("ok", (result.data && result.data.message) || "Thank you for your feedback!");
        contentInput.value = "";
        authorInput.value = "";
      })
      .catch(function () {
        setStatus("err", "Network error sending feedback. Please try again.");
      })
      .finally(function () {
        submitBtn.disabled = false;
      });
  });
})();
"""


@router.get("/widget.js")
def serve_widget_js() -> Response:
    """Serve the embeddable website feedback widget script."""
    return Response(
        content=WIDGET_JS,
        media_type="application/javascript",
        headers={"Cache-Control": "public, max-age=300"},
    )

