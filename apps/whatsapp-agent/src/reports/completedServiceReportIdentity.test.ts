import assert from "node:assert/strict";
import test from "node:test";
import { provenHistoricalWhatsappPhone } from "./completedServiceReport.js";

test("historical contact phone accepts proven national and international phones only", () => {
  assert.equal(provenHistoricalWhatsappPhone("+55 (81) 96379-0089"), "5581963790089");
  assert.equal(provenHistoricalWhatsappPhone("+1 202 555 0199"), "12025550199");
  assert.equal(provenHistoricalWhatsappPhone("1234567890@lid"), null);
  assert.equal(provenHistoricalWhatsappPhone("550e8400-e29b-41d4-a716-446655440000"), null);
  assert.equal(provenHistoricalWhatsappPhone("anon:contact"), null);
});
