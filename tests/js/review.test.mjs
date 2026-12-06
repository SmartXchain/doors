import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const R = require("../../reqtool/templates/review.js");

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
    { req_id: "A", source_text: "changed", code: "new", status: "Approved", approved_by: "J" },
    { req_id: "Z", code: "zz" },
  ];
  const { records, unmatched } = R.mergeLoaded(current, loaded);
  assert.equal(records[0].code, "new");
  assert.equal(records[0].status, "Approved");
  assert.equal(records[0].source_text, "orig A");
  assert.equal(records[1].code, "c2");
  assert.deepEqual(unmatched, ["Z"]);
});
