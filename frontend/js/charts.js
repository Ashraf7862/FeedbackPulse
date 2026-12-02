/* Pure Vanilla JS + SVG charts (no external charting frameworks) */

const ChartsModule = (() => {
  function renderDonutChart(segments, emptyText = "No analyzed feedback yet.") {
    const total = segments.reduce((sum, s) => sum + (s.value || 0), 0);
    if (total === 0) {
      return `<p class="muted-text">${escapeHtml(emptyText)}</p>`;
    }

    const size = 126;
    const strokeWidth = 18;
    const radius = (size - strokeWidth) / 2;
    const circumference = 2 * Math.PI * radius;

    let cumulative = 0;
    const circles = segments
      .filter((s) => s.value > 0)
      .map((s) => {
        const fraction = s.value / total;
        const dashLength = fraction * circumference;
        const dashOffset = -cumulative * circumference;
        cumulative += fraction;
        return `<circle cx="${size / 2}" cy="${size / 2}" r="${radius}" fill="none" stroke="${escapeHtml(s.color)}" stroke-width="${strokeWidth}" stroke-dasharray="${dashLength.toFixed(2)} ${circumference.toFixed(2)}" stroke-dashoffset="${dashOffset.toFixed(2)}" />`;
      })
      .join("");

    const legendRows = segments
      .map((s) => {
        const pct = total ? Math.round((s.value / total) * 100) : 0;
        return `
          <div class="legend-row">
            <span class="legend-label">
              <span class="legend-dot" style="background:${escapeHtml(s.color)}"></span>
              <span>${escapeHtml(s.label)}</span>
            </span>
            <strong>${s.value} (${pct}%)</strong>
          </div>
        `;
      })
      .join("");

    return `
      <div class="chart-container">
        <svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img" aria-label="Distribution chart">
          <g transform="rotate(-90 ${size / 2} ${size / 2})">
            <circle cx="${size / 2}" cy="${size / 2}" r="${radius}" fill="none" stroke="#e2e8f0" stroke-width="${strokeWidth}" />
            ${circles}
          </g>
          <text x="50%" y="50%" text-anchor="middle" dy="0.35em" font-size="18" font-weight="700" fill="#0f172a">${total}</text>
        </svg>
        <div class="chart-legend">${legendRows}</div>
      </div>
    `;
  }

  function renderHorizontalBars(items, emptyText = "No data available yet.") {
    const entries = items.filter((item) => item.value > 0);
    const total = entries.reduce((sum, item) => sum + item.value, 0);
    if (total === 0) {
      return `<p class="muted-text">${escapeHtml(emptyText)}</p>`;
    }

    return items
      .map((item) => {
        const pct = total ? Math.round((item.value / total) * 100) : 0;
        return `
          <div class="bar-row">
            <div class="bar-row-head">
              <span>${escapeHtml(item.label)}</span>
              <strong>${item.value} (${pct}%)</strong>
            </div>
            <div class="bar-track">
              <div class="bar-fill" style="width:${pct}%; background:${escapeHtml(item.color)}"></div>
            </div>
          </div>
        `;
      })
      .join("");
  }

  return {
    renderDonutChart,
    renderHorizontalBars,
  };
})();

