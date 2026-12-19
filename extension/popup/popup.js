// FakeShield Popup Script — Health check & stats display
document.addEventListener("DOMContentLoaded", () => {
  const dot = document.getElementById("status-dot");
  const text = document.getElementById("status-text");

  // Health check
  chrome.runtime.sendMessage({ type: "FAKESHIELD_HEALTH_CHECK" }, (res) => {
    if (res?.online) {
      dot.classList.add("online");
      text.textContent = "Backend connected";
    } else {
      dot.classList.add("offline");
      text.textContent = "Backend offline";
    }
  });

  // Load stats from history
  chrome.storage.local.get("history", ({ history = [] }) => {
    document.getElementById("stat-total").textContent = history.length;
    const fake = history.filter((h) => h.verdict === "fake" || h.verdict === "suspicious").length;
    const real = history.filter((h) => h.verdict === "real").length;
    document.getElementById("stat-fake").textContent = fake;
    document.getElementById("stat-real").textContent = real;
  });
});
