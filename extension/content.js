// FakeShield — Content Script
// Injects a non-intrusive modal overlay into the DOM to display verification results.

(() => {
  "use strict";

  const OVERLAY_ID = "fakeshield-overlay";
  const AUTO_DISMISS_MS = 15000;
  let dismissTimer = null;

  // ── Message Listener ────────────────────────────────────────────────
  chrome.runtime.onMessage.addListener((msg) => {
    switch (msg.type) {
      case "FAKESHIELD_LOADING":
        showLoading();
        break;
      case "FAKESHIELD_RESULT":
        showResult(msg.payload);
        break;
      case "FAKESHIELD_ERROR":
        showError(msg.payload.message);
        break;
    }
  });

  // ── Remove Existing Overlay ─────────────────────────────────────────
  function removeOverlay() {
    clearTimeout(dismissTimer);
    const existing = document.getElementById(OVERLAY_ID);
    if (existing) {
      existing.classList.add("fakeshield-slide-out");
      setTimeout(() => existing.remove(), 350);
    }
  }

  // ── Create Base Overlay Container ───────────────────────────────────
  function createOverlay() {
    removeOverlay();
    // Wait for slide-out animation if previous overlay exists
    const overlay = document.createElement("div");
    overlay.id = OVERLAY_ID;
    overlay.className = "fakeshield-overlay fakeshield-slide-in";
    return overlay;
  }

  // ── Loading State ───────────────────────────────────────────────────
  function showLoading() {
    const overlay = createOverlay();
    overlay.innerHTML = `
      <div class="fakeshield-card">
        <div class="fakeshield-header">
          <div class="fakeshield-logo">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none">
              <path d="M12 2L3 7v6c0 5.55 3.84 10.74 9 12 5.16-1.26 9-6.45 9-12V7l-9-5z" 
                    fill="url(#shield-grad)" opacity="0.9"/>
              <defs>
                <linearGradient id="shield-grad" x1="3" y1="2" x2="21" y2="22">
                  <stop offset="0%" stop-color="#6366f1"/>
                  <stop offset="100%" stop-color="#06b6d4"/>
                </linearGradient>
              </defs>
            </svg>
            <span>FakeShield</span>
          </div>
          <button class="fakeshield-close" aria-label="Close">&times;</button>
        </div>
        <div class="fakeshield-body fakeshield-loading">
          <div class="fakeshield-spinner"></div>
          <p>Analyzing content…</p>
        </div>
      </div>
    `;
    attachCloseHandler(overlay);
    document.body.appendChild(overlay);
  }

  // ── Result Display ──────────────────────────────────────────────────
  function showResult(data) {
    const overlay = createOverlay();
    const verdict = getVerdict(data.verdict, data.confidence);
    const cachedBadge = data.cached
      ? `<span class="fakeshield-badge fakeshield-badge-cached">⚡ Cached</span>`
      : "";

    overlay.innerHTML = `
      <div class="fakeshield-card">
        <div class="fakeshield-header">
          <div class="fakeshield-logo">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none">
              <path d="M12 2L3 7v6c0 5.55 3.84 10.74 9 12 5.16-1.26 9-6.45 9-12V7l-9-5z" 
                    fill="url(#shield-grad2)" opacity="0.9"/>
              <defs>
                <linearGradient id="shield-grad2" x1="3" y1="2" x2="21" y2="22">
                  <stop offset="0%" stop-color="#6366f1"/>
                  <stop offset="100%" stop-color="#06b6d4"/>
                </linearGradient>
              </defs>
            </svg>
            <span>FakeShield</span>
          </div>
          <button class="fakeshield-close" aria-label="Close">&times;</button>
        </div>
        <div class="fakeshield-body">
          <div class="fakeshield-verdict ${verdict.class}">
            <span class="fakeshield-verdict-icon">${verdict.icon}</span>
            <span class="fakeshield-verdict-label">${verdict.label}</span>
            ${cachedBadge}
          </div>
          <div class="fakeshield-confidence">
            <div class="fakeshield-confidence-bar">
              <div class="fakeshield-confidence-fill ${verdict.class}" 
                   style="width: ${Math.round(data.confidence * 100)}%"></div>
            </div>
            <span class="fakeshield-confidence-value">${Math.round(data.confidence * 100)}% authenticity score</span>
          </div>
          <div class="fakeshield-reasons">
            <p class="fakeshield-reasons-title">Analysis</p>
            <ul>
              ${data.reasons.map((r) => `<li>${escapeHtml(r)}</li>`).join("")}
            </ul>
          </div>
          <div class="fakeshield-meta">
            <span>⏱ ${Number(data.processing_time_ms) || 0}ms</span>
            <span>Verdict: ${escapeHtml(String(data.verdict))}</span>
          </div>
        </div>
      </div>
    `;

    attachCloseHandler(overlay);
    document.body.appendChild(overlay);

    // Auto-dismiss
    dismissTimer = setTimeout(removeOverlay, AUTO_DISMISS_MS);
  }

  // ── Error Display ───────────────────────────────────────────────────
  function showError(message) {
    const overlay = createOverlay();
    overlay.innerHTML = `
      <div class="fakeshield-card fakeshield-error-card">
        <div class="fakeshield-header">
          <div class="fakeshield-logo">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none">
              <path d="M12 2L3 7v6c0 5.55 3.84 10.74 9 12 5.16-1.26 9-6.45 9-12V7l-9-5z" 
                    fill="#ef4444" opacity="0.9"/>
            </svg>
            <span>FakeShield</span>
          </div>
          <button class="fakeshield-close" aria-label="Close">&times;</button>
        </div>
        <div class="fakeshield-body">
          <p class="fakeshield-error-msg">⚠️ ${escapeHtml(message)}</p>
        </div>
      </div>
    `;
    attachCloseHandler(overlay);
    document.body.appendChild(overlay);
    dismissTimer = setTimeout(removeOverlay, 8000);
  }

  // ── Verdict Classification ──────────────────────────────────────────
  function getVerdict(verdict, confidence) {
    const key = verdict || (confidence >= 0.7 ? "real" : confidence >= 0.5 ? "inconclusive" : confidence >= 0.3 ? "suspicious" : "fake");
    const map = {
      real: { label: "Likely Genuine", icon: "✅", class: "fakeshield-real" },
      inconclusive: { label: "No Clear Signs Either Way", icon: "🔍", class: "fakeshield-suspicious" },
      suspicious: { label: "Suspicious", icon: "⚠️", class: "fakeshield-suspicious" },
      fake: { label: "Likely Fake", icon: "🚨", class: "fakeshield-fake" },
    };
    return map[key] || map.inconclusive;
  }

  // ── Utilities ───────────────────────────────────────────────────────
  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
  }

  function attachCloseHandler(overlay) {
    setTimeout(() => {
      const btn = overlay.querySelector(".fakeshield-close");
      if (btn) btn.addEventListener("click", removeOverlay);
    }, 0);
  }
})();
