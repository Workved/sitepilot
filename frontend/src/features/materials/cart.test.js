import { describe, expect, it } from "vitest";
import { cartProblem, daysUntil, groupByVendor, suggestedVendorId, tooSoon, vendorChoices } from "./cart";
import { HINDI_KEYS, STRING_KEYS, translate } from "./strings";

const vendors = [
  { id: "v-tile", name: "Tile World", blocked: false, has_contact: true },
  { id: "v-cement", name: "Shree Cement", blocked: false, has_contact: true },
  { id: "v-banned", name: "Bad Supplies", blocked: true, has_contact: true },
  { id: "v-quiet", name: "Quiet Traders", blocked: false, has_contact: false },
];
const byId = Object.fromEntries(vendors.map(v => [v.id, v]));

describe("material cart", () => {
  it("suggests the first usual vendor that can take an order", () => {
    expect(suggestedVendorId({ vendor_ids: ["v-banned", "v-quiet", "v-cement"] }, byId)).toBe("v-cement");
    expect(suggestedVendorId({ vendor_ids: [] }, byId)).toBe("");
  });

  it("lists usual vendors first, then the rest by name", () => {
    expect(vendorChoices({ vendor_ids: ["v-tile"] }, vendors).map(v => [v.id, v.usual]))
      .toEqual([["v-tile", true], ["v-banned", false], ["v-quiet", false], ["v-cement", false]]);
  });

  it("splits the cart into one order per vendor", () => {
    const lines = [{ materialId: "m1", vendorId: "v-tile", quantity: "2" }, { materialId: "m2", vendorId: "v-cement", quantity: "5" }, { materialId: "m3", vendorId: "v-tile", quantity: "1" }];
    const groups = groupByVendor(lines, {}, byId);
    expect(groups.map(g => [g.vendor.name, g.lines.length])).toEqual([["Shree Cement", 1], ["Tile World", 2]]);
  });

  it("says why a cart can't be placed", () => {
    expect(cartProblem([], byId)).toBe("empty");
    expect(cartProblem([{ materialId: "m1", vendorId: "", quantity: "1" }], byId)).toBe("vendor");
    expect(cartProblem([{ materialId: "m1", vendorId: "v-quiet", quantity: "1" }], byId)).toBe("vendor");
    expect(cartProblem([{ materialId: "m1", vendorId: "v-tile", quantity: "0" }], byId)).toBe("quantity");
    expect(cartProblem([{ materialId: "m1", vendorId: "v-tile", quantity: "1" }, { materialId: "m1", vendorId: "v-tile", quantity: "2" }], byId)).toBe("duplicate");
    expect(cartProblem([{ materialId: "m1", vendorId: "v-tile", quantity: "1.5" }], byId)).toBe("");
  });

  it("warns when the delivery date is sooner than the vendor's usual notice", () => {
    expect(daysUntil("2026-12-22", "2026-12-24")).toBe(2);
    expect(tooSoon({ lead_time_days: 3 }, "2026-12-22", "2026-12-24")).toBe(true);
    expect(tooSoon({ lead_time_days: 2 }, "2026-12-22", "2026-12-24")).toBe(false);
  });
});

describe("Materials text", () => {
  it("has every English line in Hindi too", () => {
    expect(STRING_KEYS.filter(key => !HINDI_KEYS.includes(key))).toEqual([]);
    expect(translate("hi", "cart_summary", { items: 3, vendors: 2 })).toBe("3 सामान · 2 वेंडर");
  });
});
