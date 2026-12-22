import { describe, expect, it } from "vitest";
import { addSizes, cartProblem, categoryIndex, daysUntil, groupByVendor, matchesSearch, sectionsFor, specWithoutSizes, splitSizes, suggestedVendorId, tooSoon, vendorChoices } from "./cart";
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

describe("categories and sizes", () => {
  const categories = [
    { id: "e", name: "Electrical", parent_id: null, depth: 1 },
    { id: "r", name: "Routing", parent_id: "e", depth: 2 },
    { id: "c", name: "Conduits", parent_id: "r", depth: 3 },
    { id: "f", name: "Fittings", parent_id: "r", depth: 3 },
    { id: "p", name: "Plumbing", parent_id: null, depth: 1 },
  ];
  const index = categoryIndex(categories);

  it("names each shelf by the part of its path below the chosen category", () => {
    const materials = [{ id: "1", category_id: "f" }, { id: "2", category_id: "c" }, { id: "3", category_id: null }, { id: "4", category_id: "r" }];
    // Every shelf is under Electrical, so that is left out; Routing heads the group.
    expect(sectionsFor(index, materials).map(s => [s.group, s.label])).toEqual([["Routing", "Routing"], ["Routing", "Conduits"], ["Routing", "Fittings"], ["", ""]]);
    // Two trades: the trade is kept, and the level below it heads each group.
    const plumbing = [...materials, { id: "5", category_id: "p" }];
    expect(sectionsFor(index, plumbing).map(s => [s.group, s.label])).toEqual([
      ["Electrical", "Routing"], ["Electrical", "Routing › Conduits"], ["Electrical", "Routing › Fittings"], ["", "Plumbing"], ["", ""],
    ]);
    const deeper = [{ id: "1", category_id: "f" }, { id: "2", category_id: "c" }];
    expect(sectionsFor(index, deeper, "e").map(s => [s.group, s.label])).toEqual([["", "Conduits"], ["", "Fittings"]]);
  });

  it("splits pasted sizes on ' / ', commas and new lines, not inside 1/2", () => {
    expect(splitSizes("20 mm / 25 mm, 32  mm\n1/2 inch")).toEqual(["20 mm", "25 mm", "32 mm", "1/2 inch"]);
    expect(addSizes(["20 mm"], "20 MM / 25 mm")).toEqual(["20 mm", "25 mm"]);
  });

  it("finds a material by every word, in its sizes and category too", () => {
    const conduit = { name: "Conduit", variants: ["25 mm"] };
    expect(matchesSearch(conduit, "conduit 25")).toBe(true);
    expect(matchesSearch(conduit, "routing", "Electrical › Routing")).toBe(true);
    expect(matchesSearch(conduit, "conduit 40")).toBe(false);
  });

  it("leaves the sizes out of the specification line", () => {
    expect(specWithoutSizes({ specification: "GI / 1 inch / 1.5 inch", variants: ["1 inch", "1.5  inch"] })).toBe("GI");
    expect(specWithoutSizes({ specification: "20 mm / 25 mm", variants: ["20 mm", "25 mm"] })).toBe("");
    expect(specWithoutSizes({ specification: "OPC 53, UltraTech", variants: [] })).toBe("OPC 53, UltraTech");
  });

  it("allows the same material twice in a cart only in different sizes", () => {
    const line = { materialId: "m1", vendorId: "v-tile", quantity: "1" };
    expect(cartProblem([{ ...line, variant: "20 mm" }, { ...line, variant: "25 mm" }], byId)).toBe("");
    expect(cartProblem([{ ...line, variant: "20 mm" }, { ...line, variant: "20 MM" }], byId)).toBe("duplicate");
  });
});

describe("Materials text", () => {
  it("has every English line in Hindi too", () => {
    expect(STRING_KEYS.filter(key => !HINDI_KEYS.includes(key))).toEqual([]);
    expect(translate("hi", "cart_summary", { items: 3, vendors: 2 })).toBe("3 सामान · 2 वेंडर");
  });
});
