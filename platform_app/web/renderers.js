(function (global) {
  "use strict";

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatScore(value) {
    const num = Number(value);
    if (!Number.isFinite(num)) return "--";
    return Number.isInteger(num) ? String(num) : String(Number(num.toFixed(2)));
  }

  function formatBytes(bytes) {
    const num = Number(bytes);
    if (!Number.isFinite(num) || num < 0) return "";
    if (num < 1024) return `${num} B`;
    if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`;
    return `${(num / (1024 * 1024)).toFixed(1)} MB`;
  }

  function formatDateTime(iso, compact) {
    if (!iso) return "--";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso);
    const p = (n) => String(n).padStart(2, "0");
    if (compact) {
      return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
    }
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }

  function tierBadgeClass(score) {
    const num = Number(score);
    if (!Number.isFinite(num)) return "badge-muted";
    if (num < 30) return "badge-warn";
    if (num < 90) return "badge-navy";
    return "badge-ok";
  }

  function fileExtension(path) {
    const idx = String(path || "").lastIndexOf(".");
    return idx >= 0 ? String(path).slice(idx).toLowerCase() : "";
  }

  function fileIcon(path) {
    const ext = fileExtension(path);
    if ([".doc", ".docx", ".md", ".txt"].includes(ext)) return "📄";
    if ([".xls", ".xlsx", ".csv"].includes(ext)) return "📊";
    if (ext === ".py") return "🐍";
    if (ext === ".java") return "☕";
    if ([".png", ".jpg", ".jpeg", ".bmp", ".webp", ".svg"].includes(ext)) return "🖼";
    if ([".json", ".jmx", ".c", ".jtl", ".xml"].includes(ext)) return "⚙";
    return "📎";
  }

  function viewKindLabel(viewKind, path) {
    const ext = fileExtension(path);
    if (viewKind === "document") return "Word / 文档左右对照";
    if (viewKind === "spreadsheet") return "表格文档左右对照";
    if (viewKind === "image") return "图片证据左右对照";
    if (viewKind === "code") {
      if (ext === ".py") return "Python 代码左右对照";
      if (ext === ".java") return "Java 代码左右对照";
      if (ext === ".json") return "JSON 数据 / 接口对照";
      if (ext === ".jmx") return "JMeter 脚本对照";
      if (ext === ".c") return "LoadRunner C 脚本对照";
      return "源代码左右对照";
    }
    return "文本左右对照";
  }

  // Single-pass offline syntax highlighter: tokenizes raw source before HTML escaping.
  const LANG_RULES = {
    ".py": {
      regex: /(#.*$)|("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|\b(def|class|import|from|as|return|if|elif|else|for|while|with|try|except|finally|raise|pass|break|continue|in|is|not|and|or|None|True|False|lambda|yield|assert)\b|\b(\d+(?:\.\d+)?)\b/gm,
      types: [null, "tok-cm", "tok-str", "tok-kw", "tok-num"],
    },
    ".java": {
      regex: /(\/\/.*$)|("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|(@[A-Za-z_]\w*)|\b(public|private|protected|class|interface|extends|implements|static|final|void|return|if|else|for|while|new|try|catch|finally|throw|throws|import|package|boolean|int|long|double|float|char|true|false|null)\b|\b(\d+(?:\.\d+)?[LlFfDd]?)\b/gm,
      types: [null, "tok-cm", "tok-str", "tok-fn", "tok-kw", "tok-num"],
    },
    ".c": {
      regex: /(\/\/.*$|\/\*.*?\*\/)|("(?:\\.|[^"\\])*")|\b(int|char|void|return|if|else|for|while|const|static|struct|sizeof|NULL)\b|\b(\d+(?:\.\d+)?)\b/gm,
      types: [null, "tok-cm", "tok-str", "tok-kw", "tok-num"],
    },
    ".json": {
      regex: /("(?:\\.|[^"\\])*")(\s*:)|("(?:\\.|[^"\\])*")|\b(true|false|null)\b|\b(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\b/gm,
      types: [null, "tok-cls", null, "tok-str", "tok-kw", "tok-num"],
    },
    ".jmx": {
      regex: /(<!--.*?-->)|(<\/?[\w:.-]+|\/?>)|("(?:\\.|[^"\\])*")/gm,
      types: [null, "tok-cm", "tok-kw", "tok-str"],
    },
  };

  function highlightCodeLine(lineText, ext) {
    const text = String(lineText ?? "");
    const rule = LANG_RULES[ext];
    if (!rule) return escapeHtml(text);

    rule.regex.lastIndex = 0;
    let out = "";
    let last = 0;
    let match;
    while ((match = rule.regex.exec(text)) !== null) {
      if (match.index > last) {
        out += escapeHtml(text.slice(last, match.index));
      }
      if (ext === ".json" && match[1] && match[2]) {
        out += `<span class="tok-cls">${escapeHtml(match[1])}</span>${escapeHtml(match[2])}`;
      } else {
        let cls = null;
        for (let i = 1; i < match.length; i++) {
          if (match[i] !== undefined && rule.types[i]) {
            cls = rule.types[i];
            break;
          }
        }
        out += cls ? `<span class="${cls}">${escapeHtml(match[0])}</span>` : escapeHtml(match[0]);
      }
      last = match.index + match[0].length;
      if (match[0].length === 0) {
        rule.regex.lastIndex += 1;
      }
    }
    if (last < text.length) {
      out += escapeHtml(text.slice(last));
    }
    return out;
  }

  function renderAnnotationHtml(ann, mode) {
    const pts = `-${formatScore(ann.deducted_points)} 分`;
    const title = escapeHtml(`${ann.section_code} · ${ann.criterion_name}（${formatScore(ann.score)}/${formatScore(ann.max_score)}）`);
    const reason = escapeHtml(ann.reason || "");
    const loc = ann.location_hint ? `<div class="deduct-meta">检查位置：${escapeHtml(ann.location_hint)}</div>` : "";
    const ref = ann.reference_hint ? `<div class="deduct-meta">参考要点：${escapeHtml(ann.reference_hint)}</div>` : "";
    if (mode === "code") {
      return `
        <div class="code-annot is-deduct">
          <span class="deduct-pts">${pts}</span>
          <div>
            <div><strong>${title}</strong>：${reason}</div>
            ${loc}${ref}
          </div>
        </div>`;
    }
    return `
      <div class="doc-deduct-block">
        <div class="deduct-callout">
          <span class="deduct-pts">${pts}</span>
          <div>
            <div><strong>${title}</strong>：${reason}</div>
            ${loc}${ref}
          </div>
        </div>
      </div>`;
  }

  function renderTableHtml(rows) {
    if (!Array.isArray(rows) || rows.length === 0) return "";
    const header = rows[0] || [];
    const body = rows.slice(1);
    const thead = `<thead><tr>${header.map((c) => `<th>${escapeHtml(c)}</th>`).join("")}</tr></thead>`;
    const tbody = body.length
      ? `<tbody>${body.map((row) => `<tr>${row.map((c) => `<td>${escapeHtml(c)}</td>`).join("")}</tr>`).join("")}</tbody>`
      : "";
    return `<div class="doc-table-wrap"><table class="doc-table">${thead}${tbody}</table></div>`;
  }

  function formatInlineCode(rawText) {
    return escapeHtml(rawText).replace(/`([^`\n]+)`/g, "<code>$1</code>");
  }

  function renderDocumentBlocks(fileData) {
    const blocks = Array.isArray(fileData.blocks) ? fileData.blocks : [];
    if (blocks.length > 0) {
      return blocks.map((block) => {
        if (block.type === "heading") {
          return `<div class="doc-h">${formatInlineCode(block.text)}</div>`;
        }
        if (block.type === "table") {
          return renderTableHtml(block.rows);
        }
        return `<p class="doc-p">${formatInlineCode(block.text)}</p>`;
      }).join("");
    }
    const tables = Array.isArray(fileData.tables) ? fileData.tables : [];
    if (tables.length > 0) {
      return tables.map((t) => renderTableHtml(t)).join("");
    }
    const text = String(fileData.text || "").trim();
    if (!text) {
      return `<div class="pane-empty">文档暂无可展示文本内容。</div>`;
    }
    return text.split(/\n{2,}/).map((p) => `<p class="doc-p">${formatInlineCode(p)}</p>`).join("");
  }

  function renderPaneContent(fileData, options) {
    const opts = options || {};
    const side = opts.side || "submission";
    const annotations = side === "submission" && Array.isArray(fileData.annotations) ? fileData.annotations : [];
    const kind = fileData.view_kind || "text";
    const ext = fileExtension(fileData.path);

    if (kind === "code" || kind === "text") {
      const lines = Array.isArray(fileData.lines) && fileData.lines.length > 0
        ? fileData.lines
        : String(fileData.text || "").split("\n").map((t, i) => ({ line: i + 1, text: t }));
      const padWidth = Math.max(2, String(lines.length).length);
      const annotHeader = annotations.length
        ? `<div class="code-annotations-header">${annotations.map((a) => renderAnnotationHtml(a, "code")).join("")}</div>`
        : "";
      const codeBody = lines.map((item) => {
        const ln = String(item.line).padStart(padWidth, "0");
        const rendered = highlightCodeLine(item.text, kind === "code" ? ext : "");
        return `<div class="code-line"><span class="ln">${ln}</span><span class="lc">${rendered || " "}</span></div>`;
      }).join("");
      return {
        isCode: true,
        html: `${annotHeader}<div class="code-lines">${codeBody}</div>`,
      };
    }

    const subtitle = opts.subtitle || fileData.mime_type || "";
    const header = `
      <div class="doc-title-block">
        <h4>${escapeHtml(fileData.path)}</h4>
        <span>${escapeHtml(subtitle)}</span>
      </div>`;
    const annotHtml = annotations.map((a) => renderAnnotationHtml(a, "doc")).join("");

    if (kind === "image") {
      const endpoint = side === "submission" ? "submission-file" : "reference-file";
      const src = `/api/rounds/${encodeURIComponent(opts.roundId)}/${endpoint}?path=${encodeURIComponent(fileData.path)}&raw=1`;
      return {
        isCode: false,
        html: `
          <div class="doc-sheet">
            ${header}
            ${annotHtml}
            <div class="image-preview-wrap">
              <img src="${src}" alt="${escapeHtml(fileData.path)}">
            </div>
          </div>`,
      };
    }

    return {
      isCode: false,
      html: `
        <div class="doc-sheet">
          ${header}
          ${annotHtml}
          ${renderDocumentBlocks(fileData)}
        </div>`,
    };
  }

  function fileDeductionTotal(relativePath, grade) {
    if (!grade || !Array.isArray(grade.deduction_annotations)) return 0;
    let total = 0;
    for (const ann of grade.deduction_annotations) {
      if (Array.isArray(ann.deliverable_paths) && ann.deliverable_paths.includes(relativePath)) {
        total += Number(ann.deducted_points) || 0;
      }
    }
    return Number(total.toFixed(2));
  }

  function extraStatusMeta(defect) {
    if (defect.status === "verified" && defect.verification_source === "auto") {
      return { cardClass: "is-verified", badgeClass: "badge-ok", label: "自动核验 · +1 分" };
    }
    if (defect.status === "verified") {
      return { cardClass: "is-verified", badgeClass: "badge-navy", label: "复盘核验 · +1 分" };
    }
    if (defect.status === "rejected") {
      return { cardClass: "is-rejected", badgeClass: "badge-muted", label: "复盘已驳回 · 0 分" };
    }
    return { cardClass: "is-pending", badgeClass: "badge-warn", label: "待核验" };
  }

  function sortTreeEntries(entries) {
    const root = { dirs: new Map(), files: [] };
    for (const entry of entries || []) {
      const parts = String(entry.path || "").split("/").filter(Boolean);
      if (parts.length === 0) continue;
      let node = root;
      for (let i = 0; i < parts.length - 1; i++) {
        const part = parts[i];
        if (!node.dirs.has(part)) {
          node.dirs.set(part, {
            entry: { path: parts.slice(0, i + 1).join("/"), name: part, type: "directory" },
            dirs: new Map(),
            files: [],
          });
        }
        node = node.dirs.get(part);
      }
      const leaf = parts[parts.length - 1];
      if (entry.type === "directory") {
        if (!node.dirs.has(leaf)) {
          node.dirs.set(leaf, { entry, dirs: new Map(), files: [] });
        } else {
          node.dirs.get(leaf).entry = entry;
        }
      } else {
        node.files.push(entry);
      }
    }
    const ordered = [];
    function walk(node, depth) {
      const dirKeys = Array.from(node.dirs.keys()).sort((a, b) => a.localeCompare(b, "zh-CN"));
      for (const k of dirKeys) {
        const child = node.dirs.get(k);
        ordered.push({ ...child.entry, depth });
        walk(child, depth + 1);
      }
      const files = node.files.slice().sort((a, b) => a.name.localeCompare(b.name, "zh-CN"));
      for (const f of files) {
        ordered.push({ ...f, depth });
      }
    }
    walk(root, 0);
    return ordered;
  }

  global.STTP_RENDER = {
    escapeHtml,
    formatScore,
    formatBytes,
    formatDateTime,
    tierBadgeClass,
    fileExtension,
    fileIcon,
    viewKindLabel,
    renderPaneContent,
    fileDeductionTotal,
    extraStatusMeta,
    sortTreeEntries,
  };
})(window);
