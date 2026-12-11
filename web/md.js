// A small, safe Markdown subset for coach replies. The text is HTML-escaped FIRST, then only fixed
// patterns become tags, so nothing a model writes can inject markup or script.
// Handles: # headings, **bold**, *italic*, `code`, - and 1. lists (one nested level), | tables |, --- rules.
(function () {
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function inline(s) {   // s is already escaped
    return s
      .replace(/`([^`\n]+)`/g, "<code>$1</code>")
      .replace(/\*\*(?=\S)([^*\n]+?)\*\*/g, "<strong>$1</strong>")
      .replace(/__(?=\S)([^_\n]+?)__/g, "<strong>$1</strong>")
      .replace(/(^|[^*\w])\*(?=\S)([^*\n]+?)\*(?!\*)/g, "$1<em>$2</em>");
  }

  const LIST = /^(\s*)([-*•+]|\d+[.)])\s+(.*)$/;
  const isRow = (l) => /^\s*\|.*\|\s*$/.test(l);
  const isSep = (l) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(l);

  function render(text) {
    const lines = String(text ?? "").replace(/\r\n?/g, "\n").split("\n");
    const out = [];
    let para = [];
    const flush = () => { if (para.length) { out.push(`<p>${para.map(inline).join("<br>")}</p>`); para = []; } };
    for (let i = 0; i < lines.length; i++) {
      const raw = lines[i], line = esc(raw);
      if (!raw.trim()) { flush(); continue; }
      let m;
      if ((m = /^\s*#{1,6}\s+(.*?)\s*#*\s*$/.exec(line))) { flush(); out.push(`<p class="md-h">${inline(m[1])}</p>`); continue; }
      if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(raw)) { flush(); out.push("<hr>"); continue; }
      if (isRow(raw) && i + 1 < lines.length && isSep(lines[i + 1])) {   // a table: header, separator, rows
        flush();
        const cells = (l) => esc(l).trim().replace(/^\||\|$/g, "").split("|").map((c) => inline(c.trim()));
        const head = cells(raw);
        i += 1;
        const rows = [];
        while (i + 1 < lines.length && isRow(lines[i + 1])) rows.push(cells(lines[++i]));
        out.push(`<div class="md-table"><table><thead><tr>${head.map((c) => `<th>${c}</th>`).join("")}</tr></thead><tbody>` +
          rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("") + "</tbody></table></div>");
        continue;
      }
      if (LIST.test(raw)) {   // a run of list lines (two levels: indented items nest under the one before)
        flush();
        const items = [];
        while (i < lines.length && (LIST.test(lines[i]) || (items.length && /^\s{2,}\S/.test(lines[i])))) {
          const mm = LIST.exec(lines[i]);
          if (mm) items.push({ deep: mm[1].replace(/\t/g, "  ").length >= 2, ol: /\d/.test(mm[2]), n: parseInt(mm[2], 10), text: esc(mm[3]) });
          else items[items.length - 1].text += "<br>" + esc(lines[i].trim());   // a wrapped line continues the item
          i++;
        }
        i--;
        out.push(listHtml(items));
        continue;
      }
      para.push(line.trim());
    }
    flush();
    return out.join("");
  }

  function listHtml(items) {
    const open = (ol, n) => (ol ? `<ol${n > 1 ? ` start="${n}"` : ""}>` : "<ul>");
    let html = "", top = null, sub = null;
    for (const it of items) {
      if (it.deep && top) {
        if (sub === null) { html = html.replace(/<\/li>$/, ""); html += open(it.ol, it.n); sub = it.ol; }
        html += `<li>${inline(it.text)}</li>`;
        continue;
      }
      if (sub !== null) { html += (sub ? "</ol>" : "</ul>") + "</li>"; sub = null; }
      if (top === null || top !== it.ol) {
        if (top !== null) html += top ? "</ol>" : "</ul>";
        html += open(it.ol, it.n); top = it.ol;
      }
      html += `<li>${inline(it.text)}</li>`;
    }
    if (sub !== null) html += (sub ? "</ol>" : "</ul>") + "</li>";
    if (top !== null) html += top ? "</ol>" : "</ul>";
    return html;
  }

  if (typeof module !== "undefined") module.exports = { render };
  else window.mdLite = render;
})();
