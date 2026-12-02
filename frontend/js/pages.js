/* Page renderers for Dashboard, My Products, Individual Product, Feedback, and Monitoring Status */

const PagesModule = (() => {
  function sentimentBadgeClass(sentiment) {
    if (sentiment === "Positive") return "badge-positive";
    if (sentiment === "Negative") return "badge-negative";
    return "badge-neutral";
  }

  function statusBadgeClass(status) {
    return `badge-${String(status || "neutral").toLowerCase()}`;
  }

  function renderFeedbackCard(item, showRetry = true) {
    const safeUrl = safeHttpUrl(item.source_url);
    const analysis = item.analysis;
    const canRetry = showRetry && (item.analysis_status === "failed" || item.analysis_status === "pending");

    return `
      <article class="feedback-item">
        <div class="feedback-meta">
          <strong>${escapeHtml(item.product_name || "Product")}</strong>
          <span class="badge badge-primary">${escapeHtml(formatSourceLabel(item.source))}</span>
          ${analysis
            ? `<span class="badge ${sentimentBadgeClass(analysis.sentiment)}">${escapeHtml(analysis.sentiment)}</span>
               <span class="badge badge-neutral">${escapeHtml(analysis.category)}</span>`
            : `<span class="badge ${statusBadgeClass(item.analysis_status)}">Analysis: ${escapeHtml(item.analysis_status)}</span>`
          }
          <span class="muted-text">${escapeHtml(formatDateTime(item.collected_at))}</span>
          ${item.author_name ? `<span class="muted-text">by ${escapeHtml(item.author_name)}</span>` : ""}
          ${safeUrl ? `<a href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer">Source Link</a>` : ""}
        </div>
        <p class="feedback-content">${escapeHtml(item.content)}</p>
        ${analysis
          ? `<div class="feedback-ai-box"><strong>AI Summary:</strong> ${escapeHtml(analysis.summary)}</div>`
          : (item.analysis_error
              ? `<div class="alert alert-warning" style="margin-bottom:8px;">${escapeHtml(item.analysis_error)}</div>`
              : "")
        }
        ${canRetry
          ? `<div style="margin-top:8px;">
               <button type="button" class="btn btn-secondary btn-sm retry-analysis-btn" data-feedback-id="${item.id}">
                 Retry AI Analysis
               </button>
             </div>`
          : ""
        }
      </article>
    `;
  }

  /* ------------------------------------------------------------------
   * 1. Dashboard Page
   * ------------------------------------------------------------------ */
  async function renderDashboard(container, callbacks) {
    container.innerHTML = `<div class="card">Loading dashboard...</div>`;
    const stats = await apiRequest("/api/dashboard");

    const sentimentChart = ChartsModule.renderDonutChart([
      { label: "Positive", value: stats.positive_count, color: "#10b981" },
      { label: "Negative", value: stats.negative_count, color: "#ef4444" },
      { label: "Neutral", value: stats.neutral_count, color: "#64748b" },
    ], "No analyzed feedback yet.");

    const categoryChart = ChartsModule.renderHorizontalBars([
      { label: "Bug Report", value: stats.category_counts["Bug Report"] || 0, color: "#ef4444" },
      { label: "Feature Request", value: stats.category_counts["Feature Request"] || 0, color: "#2563eb" },
      { label: "General Feedback", value: stats.category_counts["General Feedback"] || 0, color: "#0f766e" },
    ], "No categorized feedback yet.");

    const sourceEntries = Object.entries(stats.source_counts || {}).map(([src, count]) => ({
      label: formatSourceLabel(src),
      value: count,
      color: "#0f4c81",
    }));
    const sourceBars = ChartsModule.renderHorizontalBars(sourceEntries, "No feedback collected from any source yet.");

    const productRows = stats.product_overviews.length
      ? stats.product_overviews.map((p) => `
          <div class="feedback-item" style="display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap;">
            <div>
              <strong>${escapeHtml(p.name)}</strong>
              <span class="badge badge-neutral" style="margin-left:6px;">${escapeHtml(p.product_type)}</span>
              <div class="muted-text" style="font-size:13px; margin-top:4px;">
                ${p.total_feedback} total feedback &middot;
                ${p.positive_count} positive &middot;
                ${p.negative_count} negative &middot;
                ${p.neutral_count} neutral
              </div>
            </div>
            <button type="button" class="btn btn-secondary btn-sm open-product-btn" data-product-id="${p.id}">
              Open Product
            </button>
          </div>
        `).join("")
      : `<div class="empty-state">No products registered yet. Go to <strong>My Products</strong> to register your first product.</div>`;

    const recentHtml = stats.recent_feedback.length
      ? stats.recent_feedback.map((item) => renderFeedbackCard(item, false)).join("")
      : `<div class="empty-state">No feedback activity yet.</div>`;

    container.innerHTML = `
      <div class="page-header">
        <div>
          <h1>FeedbackPulse Dashboard</h1>
          <p class="muted-text">Welcome to FeedbackPulse — AI-Powered Customer Feedback Monitoring Platform.</p>
        </div>
        <div class="header-actions">
          <button type="button" id="dashboard-add-product" class="btn btn-primary">+ Add Product</button>
        </div>
      </div>

      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-label">Total Products</div>
          <div class="stat-value">${stats.total_products}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Total Feedback</div>
          <div class="stat-value">${stats.total_feedback}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Positive</div>
          <div class="stat-value positive">${stats.positive_count}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Negative</div>
          <div class="stat-value negative">${stats.negative_count}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Neutral</div>
          <div class="stat-value neutral">${stats.neutral_count}</div>
        </div>
      </div>

      <section class="card">
        <div class="card-header">
          <h2>Overall Feedback Summary</h2>
          ${(stats.pending_analysis_count || stats.failed_analysis_count)
            ? `<span class="badge badge-warning">${stats.pending_analysis_count} pending &middot; ${stats.failed_analysis_count} failed analysis</span>`
            : ""
          }
        </div>
        <p style="margin:0;">${escapeHtml(stats.overall_summary_text)}</p>
      </section>

      <div class="grid-2">
        <section class="card">
          <div class="card-header"><h2>Sentiment Distribution</h2></div>
          ${sentimentChart}
        </section>
        <section class="card">
          <div class="card-header"><h2>Category Distribution</h2></div>
          ${categoryChart}
        </section>
      </div>

      <section class="card">
        <div class="card-header"><h2>Feedback by Source</h2></div>
        ${sourceBars}
      </section>

      <section class="card">
        <div class="card-header">
          <h2>Products Overview</h2>
        </div>
        <div class="feedback-list">${productRows}</div>
      </section>

      <section class="card">
        <div class="card-header">
          <h2>Recent Feedback Activity</h2>
          <button type="button" id="dashboard-view-all-feedback" class="btn btn-secondary btn-sm">View All Feedback</button>
        </div>
        <div class="feedback-list">${recentHtml}</div>
      </section>
    `;

    document.getElementById("dashboard-add-product")?.addEventListener("click", callbacks.onAddProduct);
    document.getElementById("dashboard-view-all-feedback")?.addEventListener("click", callbacks.onGoFeedback);
    container.querySelectorAll(".open-product-btn").forEach((btn) => {
      btn.addEventListener("click", () => callbacks.onOpenProduct(Number(btn.dataset.productId)));
    });
  }

  /* ------------------------------------------------------------------
   * 2. My Products Page
   * ------------------------------------------------------------------ */
  async function renderProducts(container, callbacks) {
    container.innerHTML = `<div class="card">Loading products...</div>`;
    const products = await apiRequest("/api/products");

    const cardsHtml = products.length
      ? `<div class="grid-3">
          ${products.map((p) => {
            const safeUrl = safeHttpUrl(p.product_url);
            const keywordsHtml = (p.keywords || [])
              .map((kw) => `<span class="tag">${escapeHtml(kw)}</span>`)
              .join("");
            return `
              <article class="card" style="margin-bottom:0; display:flex; flex-direction:column; justify-content:space-between;">
                <div>
                  <div class="card-header" style="margin-bottom:8px;">
                    <h3>${escapeHtml(p.name)}</h3>
                    <span class="badge badge-primary">${escapeHtml(p.product_type)}</span>
                  </div>
                  <p class="muted-text" style="font-size:13.5px; margin-bottom:10px;">${escapeHtml(p.description)}</p>
                  ${safeUrl ? `<p style="font-size:13px; margin:0 0 10px;"><a href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer">${escapeHtml(safeUrl)}</a></p>` : ""}
                  <div class="tag-list" style="margin-bottom:12px;">${keywordsHtml}</div>
                </div>
                <div>
                  <div class="muted-text" style="font-size:12.5px; margin-bottom:10px;">
                    <strong>${p.feedback_count}</strong> feedback items &middot; Token: <code>${escapeHtml(p.integration_token_prefix)}</code>
                  </div>
                  <div class="header-actions">
                    <button type="button" class="btn btn-primary btn-sm view-product-btn" data-id="${p.id}">View Details</button>
                    <button type="button" class="btn btn-secondary btn-sm edit-product-btn" data-id="${p.id}">Edit</button>
                    <button type="button" class="btn btn-danger btn-sm delete-product-btn" data-id="${p.id}" data-name="${escapeHtml(p.name)}">Delete</button>
                  </div>
                </div>
              </article>
            `;
          }).join("")}
        </div>`
      : `<div class="card empty-state">
           <p>You have not added any products yet.</p>
           <button type="button" id="empty-add-product" class="btn btn-primary">Register Your First Product</button>
         </div>`;

    container.innerHTML = `
      <div class="page-header">
        <div>
          <h1>My Products</h1>
          <p class="muted-text">Register websites, mobile apps, or desktop applications to monitor customer feedback.</p>
        </div>
        <div class="header-actions">
          <button type="button" id="products-add-btn" class="btn btn-primary">+ Add Product</button>
        </div>
      </div>
      ${cardsHtml}
    `;

    document.getElementById("products-add-btn")?.addEventListener("click", callbacks.onAddProduct);
    document.getElementById("empty-add-product")?.addEventListener("click", callbacks.onAddProduct);

    const byId = new Map(products.map((p) => [p.id, p]));
    container.querySelectorAll(".view-product-btn").forEach((btn) => {
      btn.addEventListener("click", () => callbacks.onOpenProduct(Number(btn.dataset.id)));
    });
    container.querySelectorAll(".edit-product-btn").forEach((btn) => {
      btn.addEventListener("click", () => callbacks.onEditProduct(byId.get(Number(btn.dataset.id))));
    });
    container.querySelectorAll(".delete-product-btn").forEach((btn) => {
      btn.addEventListener("click", () => callbacks.onDeleteProduct(Number(btn.dataset.id), btn.dataset.name));
    });
  }

  /* ------------------------------------------------------------------
   * 3. Individual Product Page
   * ------------------------------------------------------------------ */
  async function renderProductDetail(container, productId, callbacks) {
    container.innerHTML = `<div class="card">Loading product details...</div>`;
    const detail = await apiRequest(`/api/products/${productId}`);
    const safeUrl = safeHttpUrl(detail.product_url);

    const sentimentChart = ChartsModule.renderDonutChart([
      { label: "Positive", value: detail.sentiment_counts["Positive"] || 0, color: "#10b981" },
      { label: "Negative", value: detail.sentiment_counts["Negative"] || 0, color: "#ef4444" },
      { label: "Neutral", value: detail.sentiment_counts["Neutral"] || 0, color: "#64748b" },
    ]);

    const categoryChart = ChartsModule.renderHorizontalBars([
      { label: "Bug Report", value: detail.category_counts["Bug Report"] || 0, color: "#ef4444" },
      { label: "Feature Request", value: detail.category_counts["Feature Request"] || 0, color: "#2563eb" },
      { label: "General Feedback", value: detail.category_counts["General Feedback"] || 0, color: "#0f766e" },
    ]);

    const sourceItems = Object.entries(detail.source_counts || {}).map(([src, count]) => ({
      label: formatSourceLabel(src),
      value: count,
      color: "#0f4c81",
    }));
    const sourceBars = ChartsModule.renderHorizontalBars(sourceItems, "No feedback collected for this product yet.");

    const summary = detail.summary;
    const renderBulletBox = (title, items) => {
      if (!items || !items.length) {
        return `<div class="summary-list-box"><h4>${escapeHtml(title)}</h4><p class="muted-text" style="font-size:12.5px;">None identified yet.</p></div>`;
      }
      return `
        <div class="summary-list-box">
          <h4>${escapeHtml(title)}</h4>
          <ul>${items.map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
        </div>
      `;
    };

    const recentHtml = detail.recent_feedback.length
      ? detail.recent_feedback.map((item) => renderFeedbackCard(item, true)).join("")
      : `<div class="empty-state">No feedback recorded for this product yet.</div>`;

    container.innerHTML = `
      <div class="page-header">
        <div>
          <button type="button" id="back-to-products" class="btn btn-secondary btn-sm" style="margin-bottom:10px;">&larr; Back to My Products</button>
          <h1>${escapeHtml(detail.name)}</h1>
          <div class="feedback-meta" style="margin-top:6px;">
            <span class="badge badge-primary">${escapeHtml(detail.product_type)}</span>
            <span class="muted-text">Total Feedback: <strong>${detail.feedback_count}</strong></span>
            ${safeUrl ? `<a href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer">${escapeHtml(safeUrl)}</a>` : ""}
          </div>
          <p class="muted-text" style="margin-top:6px;">${escapeHtml(detail.description)}</p>
          <div class="tag-list" style="margin-top:8px;">
            ${(detail.keywords || []).map((k) => `<span class="tag">${escapeHtml(k)}</span>`).join("")}
          </div>
        </div>
        <div class="header-actions">
          <button type="button" id="edit-this-product" class="btn btn-secondary">Edit Product</button>
          <button type="button" id="collect-external-btn" class="btn btn-secondary">Collect External Feedback</button>
          <button type="button" id="analyze-pending-btn" class="btn btn-primary">Analyze Pending Feedback</button>
        </div>
      </div>

      <div id="product-action-result" class="hidden"></div>

      <div class="grid-2">
        <section class="card">
          <div class="card-header"><h2>Sentiment Distribution</h2></div>
          ${sentimentChart}
        </section>
        <section class="card">
          <div class="card-header"><h2>Category Distribution</h2></div>
          ${categoryChart}
        </section>
      </div>

      <section class="card">
        <div class="card-header"><h2>Source-wise Feedback Overview</h2></div>
        ${sourceBars}
      </section>

      <section class="card">
        <div class="card-header">
          <div>
            <h2>AI-Generated Product Summary</h2>
            <span class="badge ${statusBadgeClass(summary ? summary.status : "pending")}">
              Status: ${escapeHtml(summary ? summary.status : "pending")}
            </span>
            ${summary && summary.overall_sentiment
              ? `<span class="badge ${sentimentBadgeClass(summary.overall_sentiment)}" style="margin-left:6px;">Overall: ${escapeHtml(summary.overall_sentiment)}</span>`
              : ""
            }
          </div>
          <button type="button" id="refresh-summary-btn" class="btn btn-primary btn-sm">Generate / Refresh AI Summary</button>
        </div>
        ${summary && summary.error_message
          ? `<div class="alert alert-warning">${escapeHtml(summary.error_message)}</div>`
          : ""
        }
        <p>${escapeHtml(summary ? summary.summary_text : "No summary generated yet.")}</p>
        ${summary && summary.status === "completed"
          ? `<div class="summary-columns">
               ${renderBulletBox("Most Common Complaints", summary.common_complaints)}
               ${renderBulletBox("Frequently Requested Features", summary.requested_features)}
               ${renderBulletBox("Repeated Bugs or Issues", summary.repeated_issues)}
               ${renderBulletBox("Positive Highlights", summary.positive_highlights)}
               ${renderBulletBox("Important Trends", summary.important_trends)}
             </div>
             <p class="help-text" style="margin-top:10px;">
               Generated using ${escapeHtml(summary.model_name || "Gemini")} from ${summary.feedback_count_snapshot} analyzed items at ${escapeHtml(formatDateTime(summary.generated_at))}.
             </p>`
          : ""
        }
      </section>

      <section class="card">
        <div class="card-header">
          <h2>Direct Feedback Integration</h2>
          <button type="button" id="rotate-token-btn" class="btn btn-secondary btn-sm">Regenerate Integration Token</button>
        </div>
        <p class="muted-text" style="font-size:13.5px; margin-bottom:12px;">
          Use this product-specific write-only integration token for your website widget or mobile/desktop apps. Private owner credentials are never exposed.
        </p>

        <h3 style="font-size:14px; margin:0 0 6px;">1. Embeddable Website Feedback Widget</h3>
        <div id="widget-snippet-box" class="code-block">${escapeHtml(detail.widget_snippet)}</div>
        <div style="margin:8px 0 16px;">
          <button type="button" id="copy-widget-btn" class="btn btn-secondary btn-sm">Copy Widget Snippet</button>
        </div>

        <h3 style="font-size:14px; margin:0 0 6px;">2. Mobile &amp; Desktop REST API (<code>POST /api/ingest/app</code>)</h3>
        <div id="api-snippet-box" class="code-block">${escapeHtml(detail.mobile_api_example)}</div>
        <div style="margin-top:8px;">
          <button type="button" id="copy-api-btn" class="btn btn-secondary btn-sm">Copy API Example</button>
        </div>
      </section>

      <section class="card">
        <div class="card-header">
          <h2>Recent Feedback</h2>
          <button type="button" id="view-product-feedback-btn" class="btn btn-secondary btn-sm">Filter in Feedback Page</button>
        </div>
        <div class="feedback-list">${recentHtml}</div>
      </section>
    `;

    document.getElementById("back-to-products")?.addEventListener("click", callbacks.onBackToProducts);
    document.getElementById("edit-this-product")?.addEventListener("click", () => callbacks.onEditProduct(detail));
    document.getElementById("view-product-feedback-btn")?.addEventListener("click", () => callbacks.onViewProductFeedback(detail.id));

    document.getElementById("copy-widget-btn")?.addEventListener("click", async () => {
      await navigator.clipboard.writeText(document.getElementById("widget-snippet-box").textContent);
      showToast("Widget snippet copied.", "success");
    });
    document.getElementById("copy-api-btn")?.addEventListener("click", async () => {
      await navigator.clipboard.writeText(document.getElementById("api-snippet-box").textContent);
      showToast("API example copied.", "success");
    });

    document.getElementById("rotate-token-btn")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      try {
        const rotated = await apiRequest(`/api/products/${productId}/rotate-token`, { method: "POST" });
        document.getElementById("widget-snippet-box").textContent = rotated.widget_snippet;
        document.getElementById("api-snippet-box").textContent = rotated.mobile_api_example;
        showToast("Integration token regenerated. Update deployed snippets.", "success");
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById("collect-external-btn")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.textContent = "Collecting...";
      try {
        const res = await apiRequest(`/api/products/${productId}/collect`, { method: "POST" });
        const resultBox = document.getElementById("product-action-result");
        resultBox.className = "card";
        resultBox.innerHTML = `
          <h3 style="margin:0 0 8px; font-size:15px;">External Collection Results</h3>
          <div class="feedback-list">
            ${res.outcomes.map((o) => `
              <div class="feedback-meta" style="margin-bottom:4px;">
                <strong>${escapeHtml(formatSourceLabel(o.platform_name))}</strong>
                <span class="badge ${statusBadgeClass(o.status)}">${escapeHtml(o.status)}</span>
                <span>Collected: ${o.collected_count} (Duplicates skipped: ${o.skipped_duplicates})</span>
                <span class="muted-text">${escapeHtml(o.message)}</span>
              </div>
            `).join("")}
          </div>
        `;
        showToast("External collection run finished.", "success");
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        btn.disabled = false;
        btn.textContent = "Collect External Feedback";
      }
    });

    document.getElementById("analyze-pending-btn")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.textContent = "Analyzing...";
      try {
        const res = await apiRequest(`/api/products/${productId}/analyze`, { method: "POST" });
        showToast(`Processed ${res.processed} item(s): ${res.succeeded} analyzed, ${res.failed} failed.`, res.failed > 0 && res.succeeded === 0 ? "error" : "success");
        await renderProductDetail(container, productId, callbacks);
      } catch (err) {
        showToast(err.message, "error");
        btn.disabled = false;
        btn.textContent = "Analyze Pending Feedback";
      }
    });

    document.getElementById("refresh-summary-btn")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.textContent = "Generating...";
      try {
        await apiRequest(`/api/products/${productId}/summary`, { method: "POST" });
        showToast("Product summary updated.", "success");
        await renderProductDetail(container, productId, callbacks);
      } catch (err) {
        showToast(err.message, "error");
        btn.disabled = false;
        btn.textContent = "Generate / Refresh AI Summary";
      }
    });

    container.querySelectorAll(".retry-analysis-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        btn.textContent = "Retrying...";
        try {
          const updated = await apiRequest(`/api/feedback/${btn.dataset.feedbackId}/retry-analysis`, { method: "POST" });
          if (updated.analysis_status === "completed") {
            showToast("Feedback analyzed successfully.", "success");
          } else {
            showToast(updated.analysis_error || "Analysis failed.", "error");
          }
          await renderProductDetail(container, productId, callbacks);
        } catch (err) {
          showToast(err.message, "error");
          btn.disabled = false;
          btn.textContent = "Retry AI Analysis";
        }
      });
    });
  }

  /* ------------------------------------------------------------------
   * 4. Unified Feedback Page
   * ------------------------------------------------------------------ */
  async function renderFeedback(container, filterState, onFilterChange) {
    container.innerHTML = `<div class="card">Loading feedback...</div>`;
    const products = await apiRequest("/api/products");

    const params = new URLSearchParams();
    if (filterState.product_id) params.set("product_id", filterState.product_id);
    if (filterState.source) params.set("source", filterState.source);
    if (filterState.sentiment) params.set("sentiment", filterState.sentiment);
    if (filterState.category) params.set("category", filterState.category);
    params.set("page", String(filterState.page || 1));
    params.set("page_size", "10");

    const listData = await apiRequest(`/api/feedback?${params.toString()}`);

    const productOptions = [
      `<option value="">All Products</option>`,
      ...products.map((p) => `<option value="${p.id}" ${String(filterState.product_id) === String(p.id) ? "selected" : ""}>${escapeHtml(p.name)}</option>`),
    ].join("");

    const sources = [
      ["", "All Sources"],
      ["website_widget", "Website Widget"],
      ["mobile_api", "Mobile API"],
      ["desktop_api", "Desktop API"],
      ["reddit", "Reddit"],
      ["youtube", "YouTube"],
      ["instagram", "Instagram"],
      ["facebook", "Facebook"],
    ];

    const sentiments = ["", "Positive", "Negative", "Neutral"];
    const categories = ["", "Bug Report", "Feature Request", "General Feedback"];

    const listHtml = listData.items.length
      ? listData.items.map((item) => renderFeedbackCard(item, true)).join("")
      : `<div class="empty-state">No feedback matches your selected filters.</div>`;

    container.innerHTML = `
      <div class="page-header">
        <div>
          <h1>Feedback</h1>
          <p class="muted-text">Unified customer feedback across direct widgets, app APIs, and supported external platforms.</p>
        </div>
      </div>

      <section class="card">
        <div class="filters-bar">
          <div class="form-group" style="margin-bottom:0;">
            <label for="filter-product">Product</label>
            <select id="filter-product">${productOptions}</select>
          </div>
          <div class="form-group" style="margin-bottom:0;">
            <label for="filter-source">Source</label>
            <select id="filter-source">
              ${sources.map(([val, label]) => `<option value="${val}" ${filterState.source === val ? "selected" : ""}>${escapeHtml(label)}</option>`).join("")}
            </select>
          </div>
          <div class="form-group" style="margin-bottom:0;">
            <label for="filter-sentiment">Sentiment</label>
            <select id="filter-sentiment">
              ${sentiments.map((s) => `<option value="${s}" ${filterState.sentiment === s ? "selected" : ""}>${s || "All Sentiments"}</option>`).join("")}
            </select>
          </div>
          <div class="form-group" style="margin-bottom:0;">
            <label for="filter-category">Category</label>
            <select id="filter-category">
              ${categories.map((c) => `<option value="${c}" ${filterState.category === c ? "selected" : ""}>${c || "All Categories"}</option>`).join("")}
            </select>
          </div>
          <div>
            <button type="button" id="reset-filters-btn" class="btn btn-secondary btn-full">Reset</button>
          </div>
        </div>
      </section>

      <section class="card">
        <div class="card-header">
          <h2>Collected Feedback (${listData.total})</h2>
          <span class="muted-text" style="font-size:13px;">Page ${listData.page} of ${listData.total_pages}</span>
        </div>
        <div class="feedback-list">${listHtml}</div>
        <div class="pagination">
          <span class="muted-text" style="font-size:13px;">Total matching records: ${listData.total}</span>
          <div class="header-actions">
            <button type="button" id="prev-page-btn" class="btn btn-secondary btn-sm" ${listData.page <= 1 ? "disabled" : ""}>Previous</button>
            <button type="button" id="next-page-btn" class="btn btn-secondary btn-sm" ${listData.page >= listData.total_pages ? "disabled" : ""}>Next</button>
          </div>
        </div>
      </section>
    `;

    const applyFilters = (resetPage = true) => {
      onFilterChange({
        product_id: document.getElementById("filter-product").value,
        source: document.getElementById("filter-source").value,
        sentiment: document.getElementById("filter-sentiment").value,
        category: document.getElementById("filter-category").value,
        page: resetPage ? 1 : filterState.page,
      });
    };

    ["filter-product", "filter-source", "filter-sentiment", "filter-category"].forEach((id) => {
      document.getElementById(id)?.addEventListener("change", () => applyFilters(true));
    });

    document.getElementById("reset-filters-btn")?.addEventListener("click", () => {
      onFilterChange({ product_id: "", source: "", sentiment: "", category: "", page: 1 });
    });

    document.getElementById("prev-page-btn")?.addEventListener("click", () => {
      onFilterChange({ ...filterState, page: Math.max(1, listData.page - 1) });
    });
    document.getElementById("next-page-btn")?.addEventListener("click", () => {
      onFilterChange({ ...filterState, page: Math.min(listData.total_pages, listData.page + 1) });
    });

    container.querySelectorAll(".retry-analysis-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        btn.textContent = "Retrying...";
        try {
          const updated = await apiRequest(`/api/feedback/${btn.dataset.feedbackId}/retry-analysis`, { method: "POST" });
          if (updated.analysis_status === "completed") {
            showToast("Feedback analyzed successfully.", "success");
          } else {
            showToast(updated.analysis_error || "Analysis failed.", "error");
          }
          await renderFeedback(container, filterState, onFilterChange);
        } catch (err) {
          showToast(err.message, "error");
          btn.disabled = false;
          btn.textContent = "Retry AI Analysis";
        }
      });
    });
  }

  /* ------------------------------------------------------------------
   * 5. Monitoring Status Page (Informational Only)
   * ------------------------------------------------------------------ */
  async function renderMonitoring(container) {
    container.innerHTML = `<div class="card">Loading monitoring status...</div>`;
    const data = await apiRequest("/api/monitoring");

    const platformCards = data.platforms.map((p) => `
      <article class="card" style="margin-bottom:0;">
        <div class="card-header" style="margin-bottom:10px;">
          <h3>${escapeHtml(p.display_name)}</h3>
          <span class="badge ${statusBadgeClass(p.status)}">${escapeHtml(p.status)}</span>
        </div>
        <p style="font-size:13.5px; margin:0 0 10px;">${escapeHtml(p.status_detail || "No details available.")}</p>
        ${p.error_message && p.error_message !== p.status_detail
          ? `<div class="alert alert-warning" style="margin-bottom:10px;">${escapeHtml(p.error_message)}</div>`
          : ""
        }
        <div class="muted-text" style="font-size:12.5px; display:flex; flex-direction:column; gap:4px;">
          <span>Last attempt: <strong>${escapeHtml(formatDateTime(p.last_checked_at))}</strong></span>
          <span>Last successful collection: <strong>${escapeHtml(formatDateTime(p.last_successful_collection))}</strong></span>
          <span>Collected records: <strong>${p.total_collected}</strong></span>
        </div>
      </article>
    `).join("");

    const logsRows = data.recent_logs.length
      ? data.recent_logs.map((log) => `
          <tr>
            <td>${escapeHtml(formatSourceLabel(log.platform_name))}</td>
            <td>${escapeHtml(log.product_name || "All")}</td>
            <td><span class="badge ${statusBadgeClass(log.status)}">${escapeHtml(log.status)}</span></td>
            <td>${log.collected_count}</td>
            <td>${log.skipped_duplicates}</td>
            <td>${escapeHtml(formatDateTime(log.started_at))}</td>
            <td>${escapeHtml(log.error_message || "—")}</td>
          </tr>
        `).join("")
      : `<tr><td colspan="7" class="muted-text">No external collection attempts recorded yet.</td></tr>`;

    container.innerHTML = `
      <div class="page-header">
        <div>
          <h1>Monitoring Status</h1>
          <p class="muted-text">Availability and collection health of official external platform integrations.</p>
        </div>
        <div class="header-actions">
          <button type="button" id="refresh-monitoring-btn" class="btn btn-secondary">Refresh Status</button>
        </div>
      </div>

      <div class="alert alert-info">
        External platform API credentials are configured centrally by the FeedbackPulse administrator on the backend.
        Product owners do not need to enter external platform keys or connect social media accounts.
      </div>

      <div class="grid-2" style="margin-bottom:20px;">
        ${platformCards}
      </div>

      <section class="card">
        <div class="card-header"><h2>Recent Collection Logs</h2></div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Platform</th>
                <th>Product</th>
                <th>Status</th>
                <th>Collected</th>
                <th>Duplicates</th>
                <th>Attempted At</th>
                <th>Notes / Restriction</th>
              </tr>
            </thead>
            <tbody>${logsRows}</tbody>
          </table>
        </div>
      </section>
    `;

    document.getElementById("refresh-monitoring-btn")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      try {
        await apiRequest("/api/monitoring/refresh", { method: "POST" });
        await renderMonitoring(container);
        showToast("Integration status refreshed.", "success");
      } catch (err) {
        showToast(err.message, "error");
        btn.disabled = false;
      }
    });
  }

  return {
    renderDashboard,
    renderProducts,
    renderProductDetail,
    renderFeedback,
    renderMonitoring,
  };
})();

