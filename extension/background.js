import { fillAnswer, selectionWithLinks } from "./page.js";

const HOME = "http://localhost:8501";
const MOST = 15000; // As many characters as the box takes

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: "check", title: "Check with tueswarm", contexts: ["selection"] });
});

chrome.contextMenus.onClicked.addListener((info, tab) => start(tab, info.frameId ?? 0, info.selectionText));
chrome.action.onClicked.addListener((tab) => start(tab, 0, ""));

async function start(tab, frame, plain) {
  let text = "";
  let hidden = 0;
  try {
    const [found] = await chrome.scripting.executeScript({
      target: { tabId: tab.id, frameIds: [frame] },
      func: selectionWithLinks,
    });
    ({ text = "", hidden = 0 } = found?.result ?? {});
  } catch {
    // Some pages allow no scripts, such as the browser's own PDF viewer. Then the bare words have to do.
  }
  text = (text || plain || "").trim();
  if (!text) return notice(tab.id, "?", "Select the answer first, then try again.");
  if (text.length > MOST) {
    text = text.slice(0, MOST);
    notice(tab.id, "cut", `Only the first ${MOST.toLocaleString("en")} characters were taken.`);
  } else if (hidden) {
    notice(tab.id, "!", `${hidden} source labels hide their address here. Ask the AI to write its links out.`);
  }
  // Only in memory, and only until it is in the box.
  await chrome.storage.session.set({ answer: text });
  if (await running()) await open();
  else await chrome.tabs.create({ url: "waiting.html" });
}

async function running() {
  try {
    return (await fetch(`${HOME}/_stcore/health`, { cache: "no-store" })).ok;
  } catch {
    return false;
  }
}

async function open(tabId) {
  const { answer } = await chrome.storage.session.get("answer");
  if (!answer) return;
  await chrome.storage.session.remove("answer");
  const url = `${HOME}/?view=check`;
  const tab = tabId ? await chrome.tabs.update(tabId, { url }) : await chrome.tabs.create({ url });
  await loaded(tab.id);
  await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: fillAnswer, args: [answer] });
}

function loaded(id) {
  return new Promise((done) => {
    const finish = () => {
      chrome.tabs.onUpdated.removeListener(listen);
      done();
    };
    const listen = (changed, change, tab) => {
      if (changed === id && change.status === "complete" && tab.url?.startsWith(HOME)) finish();
    };
    chrome.tabs.onUpdated.addListener(listen);
    chrome.tabs.get(id).then((tab) => tab.status === "complete" && tab.url?.startsWith(HOME) && finish());
  });
}

// From waiting.html, when tueswarm has been started
chrome.runtime.onMessage.addListener((message, sender) => {
  if (sender.id === chrome.runtime.id && message === "ready" && sender.tab) open(sender.tab.id);
});

async function notice(tabId, badge, title) {
  await chrome.action.setBadgeBackgroundColor({ color: "#AE2233" });
  await chrome.action.setBadgeText({ tabId, text: badge });
  await chrome.action.setTitle({ tabId, title });
}
