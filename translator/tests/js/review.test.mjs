import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const R = require("../../templates/translator/review_page.js");

test("csv round trip with quotes, commas and newlines", () => {
  const rows = [["req_id", "notes"], ["A", 'He said "ok",\nthen left'], ["B", ""]];
  assert.deepEqual(R.csvParse(R.csvFormat(rows)), rows);
});

test("csvParse strips BOM and handles CRLF", () => {
  assert.deepEqual(R.csvParse("﻿a,b\r\n1,2\r\n"), [["a", "b"], ["1", "2"]]);
});

test("csvFormat starts with BOM and uses CRLF", () => {
  const out = R.csvFormat([["a"], ["b"]]);
  assert.equal(out, "﻿a\r\nb\r\n");
});

test("statusError", () => {
  assert.equal(R.statusError({ status: "Approved", approved_by: "" }), "Approved by is required");
  assert.equal(R.statusError({ status: "Reviewed", reviewed_by: " " }), "Reviewed by is required");
  assert.equal(R.statusError({ status: "Approved", approved_by: "J. Smith" }), null);
  assert.equal(R.statusError({ status: "Draft" }), null);
});

test("codeLooksValid", () => {
  assert.equal(R.codeLooksValid('rule("a",\n  x = "q\\"")'), true);
  assert.equal(R.codeLooksValid('rule("a"'), false);
  assert.equal(R.codeLooksValid('rule("a)'), false);
  assert.equal(R.codeLooksValid('rule("a", x = [1, 2)'), false);
});

test("mergeLoaded takes editable fields and reports unmatched", () => {
  const current = [
    { req_id: "A", source_text: "orig A", code: "c1", status: "Draft" },
    { req_id: "B", source_text: "orig B", code: "c2", status: "Draft" },
  ];
  const loaded = [
    { req_id: "A", source_text: "orig A", code: "new", status: "Approved", approved_by: "J" },
    { req_id: "Z", code: "zz" },
  ];
  const { records, unmatched } = R.mergeLoaded(current, loaded);
  assert.equal(records[0].code, "new");
  assert.equal(records[0].status, "Approved");
  assert.equal(records[0].source_text, "orig A");
  assert.equal(records[0].approved_by, "J");
  assert.equal(records[1].code, "c2");
  assert.deepEqual(unmatched, ["Z"]);
});

test("mergeLoaded resets sign-off when source text changed", () => {
  const current = [{ req_id: "A", source_text: "1: new", code: "c", status: "Draft", notes: "" }];
  const loaded = [{ req_id: "A", source_text: "1: old", code: "old code", status: "Approved",
                    reviewed_by: "R", reviewed_date: "d", approved_by: "J", approved_date: "d", notes: "n" }];
  const { records, changed } = R.mergeLoaded(current, loaded);
  assert.equal(records[0].status, "Draft");
  assert.equal(records[0].approved_by, "");
  assert.equal(records[0].code, "c");
  assert.equal(records[0].notes, "n");
  assert.deepEqual(changed, ["A"]);
});

test("backupUsable only for the same page data", () => {
  assert.equal(R.backupUsable({ fingerprint: "abc", records: [] }, "abc"), true);
  assert.equal(R.backupUsable({ fingerprint: "old", records: [] }, "abc"), false);
  assert.equal(R.backupUsable({ records: [] }, "abc"), false);
});

test("statusAfterNameChange drops status when its name is cleared", () => {
  assert.equal(R.statusAfterNameChange({ status: "Approved", approved_by: "", reviewed_by: "R" }), "Reviewed");
  assert.equal(R.statusAfterNameChange({ status: "Approved", approved_by: "", reviewed_by: "" }), "Draft");
  assert.equal(R.statusAfterNameChange({ status: "Reviewed", reviewed_by: "" }), "Draft");
  assert.equal(R.statusAfterNameChange({ status: "Approved", approved_by: "J" }), "Approved");
});
