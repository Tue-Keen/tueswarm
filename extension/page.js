// These functions run inside a page, so each one must stand alone.

/** The selected text of a page as {text, hidden}. Links are written as [words](address), tables as Markdown.
 *  `hidden` counts the source labels that show their address only after a click, as ChatGPT has them. */
export function selectionWithLinks() {
  const field = document.activeElement;
  if (field && typeof field.selectionStart === "number" && field.selectionEnd > field.selectionStart) {
    const text = field.type === "password" ? "" : field.value.slice(field.selectionStart, field.selectionEnd);
    return { text, hidden: 0 };
  }
  const selection = window.getSelection();
  if (!selection || !selection.rangeCount || selection.isCollapsed) return { text: "", hidden: 0 };
  let hidden = 0;

  const SKIP = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "SVG", "BUTTON"]);
  const BLOCK = new Set(
    "ADDRESS ARTICLE ASIDE BLOCKQUOTE DIV DL DT DD FIGURE FOOTER H1 H2 H3 H4 H5 H6 HEADER HR LI MAIN OL P PRE SECTION TABLE TR UL".split(" "),
  );
  const PARAGRAPH = new Set("BLOCKQUOTE H1 H2 H3 H4 H5 H6 OL P PRE TABLE UL".split(" "));

  function address(link) {
    try {
      const url = new URL(link.getAttribute("href"), document.baseURI);
      // Google wraps the addresses in its answers.
      const inner = /(^|\.)google\.[a-z.]+$/.test(url.hostname) && url.pathname === "/url" && url.searchParams.get("q");
      const real = inner ? new URL(inner) : url;
      return /^https?:$/.test(real.protocol) ? real.href : "";
    } catch {
      return "";
    }
  }

  function write(node) {
    if (node.nodeType === Node.TEXT_NODE) return node.data.replace(/\s+/g, " ");
    if (node.nodeType !== Node.ELEMENT_NODE && node.nodeType !== Node.DOCUMENT_FRAGMENT_NODE) return "";
    const name = (node.tagName || "").toUpperCase();
    if (SKIP.has(name) || node.hidden) return "";
    if (name !== "A" && node.getAttribute?.("role") === "button") {
      if (node.getAttribute("aria-haspopup") === "dialog" && node.textContent.trim()) hidden += 1;
      return "";
    }
    if (name === "TABLE") return table(node);
    if (name === "BR") return "\n";
    const text = [...node.childNodes].map(write).join("");
    if (name === "A") {
      const url = address(node);
      const words = text.replace(/[[\]\n]/g, " ").trim();
      return url ? `[${words || "link"}](${url})` : text;
    }
    if (name === "TD" || name === "TH") return `${text.trim()} `;
    if (name === "LI") return `\n- ${text.trim()}\n`;
    if (PARAGRAPH.has(name)) return `\n\n${text.trim()}\n\n`;
    return BLOCK.has(name) ? `\n${text.trim()}\n` : text;
  }

  function table(node) {
    const rows = [...node.querySelectorAll("tr")].map((row) =>
      [...row.children].map((cell) => write(cell).replace(/\s+/g, " ").replace(/\|/g, "/").trim()),
    );
    if (!rows.length) return "";
    const lines = rows.map((cells) => `| ${cells.join(" | ")} |`);
    lines.splice(1, 0, `|${" --- |".repeat(rows[0].length)}`);
    return `\n\n${lines.join("\n")}\n\n`;
  }

  const parts = [];
  for (let n = 0; n < selection.rangeCount; n++) {
    const range = selection.getRangeAt(n);
    const within = range.commonAncestorContainer;
    const link = (within.nodeType === Node.ELEMENT_NODE ? within : within.parentElement)?.closest("a[href]");
    let part = range.cloneContents();
    if (link) {
      const copy = link.cloneNode(false);
      copy.append(part);
      part = copy;
    }
    parts.push(write(part));
  }
  const text = parts
    .join("\n")
    .replace(/[ \t]*\n[ \t]*/g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .replace(/ {2,}/g, " ")
    .trim();
  return { text, hidden };
}

/** Put a text in tueswarm's box, as if it had been pasted. Waits while the page loads or asks for a password. */
export async function fillAnswer(text) {
  const until = Date.now() + 10 * 60 * 1000;
  let box;
  while (!(box = document.querySelector('textarea[aria-label="The answer"]'))) {
    if (Date.now() > until) return false;
    await new Promise((done) => setTimeout(done, 200));
  }
  box.focus();
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(box, text);
  box.dispatchEvent(new Event("input", { bubbles: true }));
  box.scrollIntoView({ block: "center" });
  return true;
}
