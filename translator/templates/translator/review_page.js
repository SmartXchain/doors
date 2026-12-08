/* Requirement review page logic. Runs offline; no network access.
   Pure helpers at the top are exported for Node tests. */
"use strict";

var EDITABLE = ["area", "categories", "code", "status", "reviewed_by", "reviewed_date",
                "approved_by", "approved_date", "notes"];

function csvParse(text) {
  if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
  var rows = [], row = [], field = "", i = 0, inQuotes = false;
  while (i < text.length) {
    var c = text[i];
    if (inQuotes) {
      if (c === '"') {
        if (text[i + 1] === '"') { field += '"'; i += 2; continue; }
        inQuotes = false; i++; continue;
      }
      field += c; i++; continue;
    }
    if (c === '"') { inQuotes = true; i++; continue; }
    if (c === ",") { row.push(field); field = ""; i++; continue; }
    if (c === "\r" || c === "\n") {
      row.push(field); field = "";
      rows.push(row); row = [];
      if (c === "\r" && text[i + 1] === "\n") i++;
      i++; continue;
    }
    field += c; i++;
  }
  if (field !== "" || row.length) { row.push(field); rows.push(row); }
  return rows;
}

function csvFormat(rows) {
  var out = rows.map(function (row) {
    return row.map(function (v) {
      v = v == null ? "" : String(v);
      return /[",\r\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v;
    }).join(",");
  }).join("\r\n");
  return "﻿" + out + "\r\n";
}

function statusError(rec) {
  if (rec.status === "Reviewed" && !(rec.reviewed_by || "").trim()) return "Reviewed by is required";
  if (rec.status === "Approved" && !(rec.approved_by || "").trim()) return "Approved by is required";
  return null;
}

function codeLooksValid(code) {
  var stack = [], pairs = { ")": "(", "]": "[", "}": "{" }, inStr = false;
  for (var i = 0; i < code.length; i++) {
    var c = code[i];
    if (inStr) {
      if (c === "\\") { i++; continue; }
      if (c === '"') inStr = false;
      continue;
    }
    if (c === '"') { inStr = true; continue; }
    if (c === "(" || c === "[" || c === "{") stack.push(c);
    else if (pairs[c]) { if (stack.pop() !== pairs[c]) return false; }
  }
  return !inStr && stack.length === 0;
}

var SIGN_OFF = ["status", "reviewed_by", "reviewed_date", "approved_by", "approved_date"];

/* Take the reviewer's edits from a saved file, matched by req_id.
   If the requirement's source text changed since the file was saved, the old
   code and sign-off do not carry over (they were given against other words):
   only notes and categories are kept, and the id is listed in `changed`. */
function mergeLoaded(current, loaded) {
  var byId = {};
  loaded.forEach(function (r) { byId[r.req_id] = r; });
  var seen = {}, changed = [];
  var records = current.map(function (rec) {
    var src = byId[rec.req_id];
    if (!src) return rec;
    seen[rec.req_id] = true;
    var copy = Object.assign({}, rec);
    var textChanged = src.source_text !== undefined && src.source_text !== rec.source_text;
    if (textChanged) {
      changed.push(rec.req_id);
      ["notes", "categories", "area"].forEach(function (k) { if (src[k] !== undefined) copy[k] = src[k]; });
      SIGN_OFF.forEach(function (k) { copy[k] = k === "status" ? "Draft" : ""; });
      return copy;
    }
    EDITABLE.forEach(function (k) { if (src[k] !== undefined) copy[k] = src[k]; });
    return copy;
  });
  var unmatched = loaded.map(function (r) { return r.req_id; })
    .filter(function (id) { return !seen[id]; });
  return { records: records, unmatched: unmatched, changed: changed };
}

/* A browser backup applies only to the exact page it was made from. */
function backupUsable(backup, fingerprint) {
  return !!backup && backup.fingerprint === fingerprint && Array.isArray(backup.records);
}

/* Status to keep after a sign-off name changes: clearing the name steps it back. */
function statusAfterNameChange(rec) {
  if (rec.status === "Approved" && !(rec.approved_by || "").trim()) {
    return (rec.reviewed_by || "").trim() ? "Reviewed" : "Draft";
  }
  if (rec.status === "Reviewed" && !(rec.reviewed_by || "").trim()) return "Draft";
  return rec.status;
}

function today() {
  var d = new Date();
  var p = function (n) { return (n < 10 ? "0" : "") + n; };
  return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate());
}

if (typeof module !== "undefined") {
  module.exports = { csvParse: csvParse, csvFormat: csvFormat, statusError: statusError,
                     codeLooksValid: codeLooksValid, mergeLoaded: mergeLoaded, EDITABLE: EDITABLE,
                     backupUsable: backupUsable, statusAfterNameChange: statusAfterNameChange };
}

/* ---------------- Browser page ---------------- */

function initPage() {
  var DATA = JSON.parse(document.getElementById("data").textContent);
  var COLUMNS = DATA.columns;
  var KEY = "reqreview:" + DATA.spec;
  var records = DATA.records.map(function (r) { return Object.assign({}, r); });
  var openId = null;
  var dirty = false;
  var $ = function (id) { return document.getElementById(id); };

  function el(tag, attrs, text) {
    var e = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      if (k === "class") e.className = attrs[k]; else e.setAttribute(k, attrs[k]);
    });
    if (text != null) e.textContent = text;
    return e;
  }

  function notice(msg, kind) {
    var box = $("notice");
    box.textContent = "";
    box.className = "notice " + (kind || "info");
    box.appendChild(el("span", null, msg));
    var close = el("button", { type: "button", class: "link" }, "Dismiss");
    close.onclick = function () { box.className = "notice hidden"; };
    box.appendChild(close);
  }

  function backup() {
    try {
      var slim = records.map(function (r) {
        var o = { req_id: r.req_id };
        EDITABLE.forEach(function (k) { o[k] = r[k]; });
        return o;
      });
      localStorage.setItem(KEY, JSON.stringify({ at: new Date().toISOString(), fingerprint: DATA.fingerprint,
                                                 records: slim }));
    } catch (e) { /* storage may be unavailable for file:// pages in some browsers */ }
  }

  function markDirty() { dirty = true; backup(); updateCounts(); }

  function find(id) { for (var i = 0; i < records.length; i++) if (records[i].req_id === id) return records[i]; }

  function fillSelect(sel, values, allLabel) {
    sel.textContent = "";
    if (allLabel) sel.appendChild(el("option", { value: "" }, allLabel));
    values.forEach(function (v) { sel.appendChild(el("option", { value: v }, v)); });
  }

  function primaryPattern(r) { return (r.translated_by || "").split("+")[0]; }

  function setupFilters() {
    fillSelect($("f-area"), DATA.areas, "All areas");
    fillSelect($("f-type"), DATA.types, "All types");
    fillSelect($("f-status"), DATA.statuses, "All statuses");
    var pats = {};
    records.forEach(function (r) { pats[primaryPattern(r)] = true; });
    fillSelect($("f-by"), Object.keys(pats).sort(), "All patterns");
    ["f-area", "f-type", "f-status", "f-by"].forEach(function (id) { $(id).onchange = render; });
    $("search").oninput = render;
  }

  function visible(r) {
    var q = $("search").value.trim().toLowerCase();
    if ($("f-area").value && r.area !== $("f-area").value) return false;
    if ($("f-type").value && r.type !== $("f-type").value) return false;
    if ($("f-status").value && r.status !== $("f-status").value) return false;
    if ($("f-by").value && primaryPattern(r) !== $("f-by").value) return false;
    if (!q) return true;
    return [r.req_id, r.title, r.source_text, r.code].some(function (v) {
      return (v || "").toLowerCase().indexOf(q) !== -1;
    });
  }

  function updateCounts() {
    var counts = {};
    DATA.statuses.forEach(function (s) { counts[s] = 0; });
    records.forEach(function (r) { counts[r.status] = (counts[r.status] || 0) + 1; });
    var shown = records.filter(visible).length;
    $("counts").textContent = DATA.statuses.map(function (s) { return counts[s] + " " + s; }).join(" · ")
      + "   |   showing " + shown + " of " + records.length + (dirty ? "   |   unsaved changes" : "");
  }

  function pill(text, cls) { return el("span", { class: "pill " + cls }, text); }

  function typeClass(t) {
    return t === "Data check" ? "p-data" : t === "Evidence" ? "p-ev" : "p-man";
  }

  function statusSelect(r, rowErr) {
    var sel = el("select", { "aria-label": "Status for " + r.req_id });
    fillSelect(sel, DATA.statuses);
    sel.value = r.status;
    sel.onclick = function (e) { e.stopPropagation(); };
    sel.onchange = function () {
      var trial = Object.assign({}, r, { status: sel.value });
      var err = statusError(trial);
      if (err) { sel.value = r.status; rowErr.textContent = err; return; }
      rowErr.textContent = "";
      r.status = sel.value;
      markDirty();
    };
    return sel;
  }

  function nameInput(r, field, dateField, label, rowErr) {
    var inp = el("input", { type: "text", placeholder: "name", "aria-label": label + " for " + r.req_id });
    inp.value = r[field] || "";
    inp.onclick = function (e) { e.stopPropagation(); };
    inp.oninput = function () {
      r[field] = inp.value;
      if (inp.value.trim() && !r[dateField]) {
        r[dateField] = today();
        var d = document.querySelector('[data-date="' + dateField + '"]');
        if (d && openId === r.req_id) d.value = r[dateField];
      }
      var next = statusAfterNameChange(r);
      if (next !== r.status) {
        rowErr.textContent = "Status set back to " + next + " because " + label + " is empty";
        r.status = next;
        var sel = inp.closest("tr").querySelector("select");
        if (sel) sel.value = next;
      } else {
        rowErr.textContent = statusError(r) || "";
      }
      markDirty();
    };
    return inp;
  }

  function field(label, input) {
    var wrap = el("label", { class: "field" });
    wrap.appendChild(el("span", null, label));
    wrap.appendChild(input);
    return wrap;
  }

  function detailRow(r) {
    var tr = el("tr", { class: "detail" });
    var td = el("td", { colspan: "8" });
    var grid = el("div", { class: "detail-grid" });

    var src = el("div", { class: "source" });
    src.appendChild(el("div", { class: "label" }, "Original text (rows " + r.source_rows + ") — read-only"));
    (r.source_text || "").split("\n").forEach(function (line) {
      var m = /^(\d+): ?(.*)$/.exec(line);
      var div = el("div", { class: "src-line" + (m && /^Rationale:/.test(m[2]) ? " rationale" : "") });
      if (m) { div.appendChild(el("span", { class: "ln" }, m[1])); div.appendChild(document.createTextNode(m[2])); }
      else div.textContent = line;
      src.appendChild(div);
    });
    var inRationale = false;
    Array.prototype.forEach.call(src.querySelectorAll(".src-line"), function (d) {
      if (d.classList.contains("rationale")) inRationale = true;
      if (inRationale) d.classList.add("rationale");
    });

    var right = el("div", { class: "editor" });
    var code = el("textarea", { rows: "9", spellcheck: "false", "aria-label": "Code translation" });
    code.value = r.code;
    var warn = el("div", { class: "warn" });
    var check = function () {
      warn.textContent = codeLooksValid(code.value) ? "" :
        "Brackets or quotes look unbalanced. Run: python manage.py check_review <saved file>.csv";
    };
    code.oninput = function () { r.code = code.value; check(); markDirty(); };
    check();
    right.appendChild(el("div", { class: "label" }, "Translation into code (translated by " + (r.translated_by || "?") + ")"));
    right.appendChild(code);
    right.appendChild(warn);

    var meta = el("div", { class: "meta" });
    var area = el("select");
    fillSelect(area, DATA.areas);
    area.value = r.area;
    area.onchange = function () { r.area = area.value; markDirty(); };
    var cats = el("input", { type: "text" });
    cats.value = r.categories;
    cats.oninput = function () { r.categories = cats.value; markDirty(); };
    var rd = el("input", { type: "date", "data-date": "reviewed_date" });
    rd.value = r.reviewed_date;
    rd.onchange = function () { r.reviewed_date = rd.value; markDirty(); };
    var ad = el("input", { type: "date", "data-date": "approved_date" });
    ad.value = r.approved_date;
    ad.onchange = function () { r.approved_date = ad.value; markDirty(); };
    meta.appendChild(field("Area", area));
    meta.appendChild(field("Applies to equipment categories", cats));
    meta.appendChild(field("Reviewed date", rd));
    meta.appendChild(field("Approved date", ad));
    right.appendChild(meta);

    var notes = el("textarea", { rows: "3", "aria-label": "Reviewer notes" });
    notes.value = r.notes;
    notes.oninput = function () { r.notes = notes.value; markDirty(); };
    right.appendChild(field("Reviewer notes", notes));

    grid.appendChild(src);
    grid.appendChild(right);
    td.appendChild(grid);
    tr.appendChild(td);
    return tr;
  }

  function render() {
    var body = $("rows");
    body.textContent = "";
    records.filter(visible).forEach(function (r) {
      var tr = el("tr", { class: "main" + (openId === r.req_id ? " open" : ""), tabindex: "0" });
      var rowErr = el("div", { class: "row-err" }, statusError(r) || "");
      var reqCell = el("td");
      reqCell.appendChild(el("b", null, r.req_id));
      reqCell.appendChild(document.createTextNode(" " + r.title));
      tr.appendChild(reqCell);
      tr.appendChild(el("td", { class: "rows" }, r.source_rows));
      tr.appendChild(el("td", null, r.area));
      var typeCell = el("td"); typeCell.appendChild(pill(r.type, typeClass(r.type))); tr.appendChild(typeCell);
      tr.appendChild(el("td", { class: "by" }, r.translated_by));
      var st = el("td"); st.appendChild(statusSelect(r, rowErr)); st.appendChild(rowErr); tr.appendChild(st);
      var rb = el("td"); rb.appendChild(nameInput(r, "reviewed_by", "reviewed_date", "Reviewed by", rowErr)); tr.appendChild(rb);
      var ab = el("td"); ab.appendChild(nameInput(r, "approved_by", "approved_date", "Approved by", rowErr)); tr.appendChild(ab);
      var toggle = function () { openId = openId === r.req_id ? null : r.req_id; render(); };
      tr.onclick = toggle;
      tr.onkeydown = function (e) { if (e.key === "Enter" && e.target === tr) toggle(); };
      body.appendChild(tr);
      if (openId === r.req_id) body.appendChild(detailRow(r));
    });
    updateCounts();
  }

  function save() {
    var problems = records.filter(function (r) { return statusError(r); }).map(function (r) { return r.req_id; });
    var rows = [COLUMNS].concat(records.map(function (r) {
      return COLUMNS.map(function (c) { return r[c] == null ? "" : r[c]; });
    }));
    var blob = new Blob([csvFormat(rows)], { type: "text/csv;charset=utf-8" });
    var a = el("a", { href: URL.createObjectURL(blob), download: DATA.spec + "-requirements-review-" + today() + ".csv" });
    document.body.appendChild(a); a.click(); a.remove();
    dirty = false;
    try { localStorage.removeItem(KEY); } catch (e) {}
    updateCounts();
    notice(problems.length ? "Saved. Missing sign-off names on: " + problems.join(", ") : "Saved.",
           problems.length ? "warn" : "info");
  }

  function load(file) {
    var reader = new FileReader();
    reader.onload = function () {
      var rows = csvParse(String(reader.result));
      var header = rows[0] || [];
      if (header.join(",") !== COLUMNS.join(",")) {
        notice("That file is not a saved review: its columns do not match.", "warn");
        return;
      }
      var loaded = rows.slice(1).filter(function (r) { return r.join("") !== ""; }).map(function (cells) {
        var o = {};
        COLUMNS.forEach(function (c, i) { o[c] = cells[i] == null ? "" : cells[i]; });
        return o;
      });
      var res = mergeLoaded(records, loaded);
      records = res.records;
      dirty = false;
      backup();
      render();
      notice("Loaded " + (loaded.length - res.unmatched.length) + " reviewed requirements from " + file.name + "." +
        (res.changed.length ? " Text changed since that file was saved, so code and sign-off were NOT carried over (review again): "
          + res.changed.join(", ") + "." : "") +
        (res.unmatched.length ? " Not found in this page (left out): " + res.unmatched.join(", ") : ""),
        res.unmatched.length || res.changed.length ? "warn" : "info");
    };
    reader.readAsText(file, "utf-8");
  }

  function restoreBackup() {
    var raw = null;
    try { raw = localStorage.getItem(KEY); } catch (e) { return; }
    if (!raw) return;
    var saved = null;
    try { saved = JSON.parse(raw); } catch (e) { saved = null; }
    if (!backupUsable(saved, DATA.fingerprint)) {
      notice("Found unsaved edits in this browser from a different version of this page. They were not applied. "
             + "Use Load with a saved CSV instead.", "warn");
      return;
    }
    var res = mergeLoaded(records, saved.records);
    records = res.records;
    dirty = true;
    notice("Restored your unsaved edits from this browser (" + saved.at + "). Save to keep them in a file.", "warn");
  }

  $("save").onclick = save;
  $("load").onclick = function () { $("file").click(); };
  $("file").onchange = function () { if (this.files[0]) load(this.files[0]); this.value = ""; };
  $("discard").onclick = function () {
    if (!confirm("Discard all edits kept in this browser and go back to the original page?")) return;
    try { localStorage.removeItem(KEY); } catch (e) {}
    records = DATA.records.map(function (r) { return Object.assign({}, r); });
    dirty = false;
    render();
    notice("Browser backup discarded.", "info");
  };
  window.addEventListener("beforeunload", function (e) {
    if (dirty) { e.preventDefault(); e.returnValue = ""; }
  });

  setupFilters();
  restoreBackup();
  render();
}

if (typeof document !== "undefined") {
  document.addEventListener("DOMContentLoaded", initPage);
}
