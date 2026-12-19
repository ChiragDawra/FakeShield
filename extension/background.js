// FakeShield — Background Service Worker (MV3)
// Handles context menu creation and API dispatch to FastAPI backend.

const API_BASE = "https://fakeshield-6m5j.onrender.com";

// ── Context Menu Setup ──────────────────────────────────────────────
chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: "fakeshield-verify-image",
    title: "🛡️ Verify Image with FakeShield",
    contexts: ["image"],
  });

  chrome.contextMenus.create({
    id: "fakeshield-verify-text",
    title: "🛡️ Verify Text with FakeShield",
    contexts: ["selection"],
  });

  // Store default settings
  chrome.storage.local.set({
    apiBase: API_BASE,
    enabled: true,
    history: [],
  });
});

// ── Context Menu Click Handler ──────────────────────────────────────
chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (!tab?.id) return;

  // Notify content script: show loading state
  chrome.tabs.sendMessage(tab.id, {
    type: "FAKESHIELD_LOADING",
  });

  try {
    let result;

    if (info.menuItemId === "fakeshield-verify-image" && info.srcUrl) {
      result = await verifyImage(info.srcUrl);
    } else if (info.menuItemId === "fakeshield-verify-text" && info.selectionText) {
      result = await verifyText(info.selectionText);
    } else {
      throw new Error("Invalid context or missing data.");
    }

    // Send result to content script for overlay display
    chrome.tabs.sendMessage(tab.id, {
      type: "FAKESHIELD_RESULT",
      payload: result,
    });

    // Persist to history
    saveToHistory(result);
  } catch (err) {
    chrome.tabs.sendMessage(tab.id, {
      type: "FAKESHIELD_ERROR",
      payload: { message: err.message || "Verification failed." },
    });
  }
});

// ── API Dispatch: Image ─────────────────────────────────────────────
async function verifyImage(imageUrl) {
  // data: URLs are sent inline; blob: URLs only exist inside the page,
  // so the backend could never download them.
  if (imageUrl.startsWith("blob:")) {
    throw new Error("This image only exists inside the page and can't be checked. Try saving it first.");
  }
  const body = imageUrl.startsWith("data:")
    ? { image_base64: imageUrl }
    : { image_url: imageUrl };
  const response = await fetch(`${API_BASE}/v1/verify/image`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new Error(err.detail || `Server error: ${response.status}`);
  }

  return await response.json();
}

// ── API Dispatch: Text ──────────────────────────────────────────────
async function verifyText(text) {
  const response = await fetch(`${API_BASE}/v1/verify/text`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });

  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new Error(err.detail || `Server error: ${response.status}`);
  }

  return await response.json();
}

// ── History Persistence ─────────────────────────────────────────────
async function saveToHistory(result) {
  const { history = [] } = await chrome.storage.local.get("history");
  history.unshift({
    ...result,
    timestamp: Date.now(),
  });
  // Keep last 50 entries
  chrome.storage.local.set({ history: history.slice(0, 50) });
}

// ── Health Check (used by popup) ────────────────────────────────────
chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.type === "FAKESHIELD_HEALTH_CHECK") {
    fetch(`${API_BASE}/health`)
      .then((res) => res.json())
      .then((data) => sendResponse({ online: true, data }))
      .catch(() => sendResponse({ online: false }));
    return true; // Keep message channel open for async response
  }
});
