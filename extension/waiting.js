const HEALTH = "http://localhost:8501/_stcore/health";

async function look() {
  try {
    if ((await fetch(HEALTH, { cache: "no-store" })).ok) {
      const { answer } = await chrome.storage.session.get("answer");
      if (answer) return chrome.runtime.sendMessage("ready");
      document.getElementById("status").textContent = "The text is no longer here. Select it again on its page.";
      return;
    }
  } catch {
    // Not started yet
  }
  setTimeout(look, 1500);
}
look();
