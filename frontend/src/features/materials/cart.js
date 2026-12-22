// Cart helpers for the Material Directory, kept free of React so they are
// easy to test. A cart line is { materialId, quantity, vendorId, note }.

// Vendors that can take an order now: marked as selling material, not
// blacklisted and with a contact to send it to.
export const orderableVendor = vendor => Boolean(vendor && !vendor.blocked && vendor.has_contact);

// The vendor suggested when a material goes into the cart: its first usual
// vendor that can take an order, or none.
export function suggestedVendorId(material, vendorsById) {
  return (material?.vendor_ids || []).find(id => orderableVendor(vendorsById[id])) || "";
}

// Usual vendors first (in their order), then every other material supplier.
export function vendorChoices(material, vendors) {
  const usual = material?.vendor_ids || [];
  const rank = id => { const index = usual.indexOf(id); return index === -1 ? usual.length : index; };
  return [...vendors].sort((a, b) => rank(a.id) - rank(b.id) || a.name.localeCompare(b.name))
    .map(vendor => ({ ...vendor, usual: usual.includes(vendor.id) }));
}

export const validQuantity = value => Number.isFinite(Number(value)) && Number(value) > 0;

// One group per vendor, as the orders the cart will become. Lines without a
// vendor are collected under vendorId "" so the review can point them out.
export function groupByVendor(lines, materialsById, vendorsById) {
  const groups = new Map();
  for (const line of lines) {
    const key = line.vendorId || "";
    if (!groups.has(key)) groups.set(key, { vendorId: key, vendor: vendorsById[key] || null, lines: [] });
    groups.get(key).lines.push({ ...line, material: materialsById[line.materialId] });
  }
  return [...groups.values()].sort((a, b) => (a.vendorId === "") - (b.vendorId === "") || (a.vendor?.name || "").localeCompare(b.vendor?.name || ""));
}

// Why the cart can't be placed yet, or "" when it can.
export function cartProblem(lines, vendorsById) {
  if (!lines.length) return "empty";
  if (lines.some(line => !line.vendorId)) return "vendor";
  if (lines.some(line => !orderableVendor(vendorsById[line.vendorId]))) return "vendor";
  if (lines.some(line => !validQuantity(line.quantity))) return "quantity";
  const seen = new Set();
  for (const line of lines) {
    const key = `${line.vendorId}:${line.materialId}`;
    if (seen.has(key)) return "duplicate";
    seen.add(key);
  }
  return "";
}

// Days from `today` to `deliveryDate` (both yyyy-mm-dd).
export function daysUntil(today, deliveryDate) {
  if (!today || !deliveryDate) return null;
  return Math.round((Date.parse(`${deliveryDate}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`)) / 86400000);
}

// True when the material's usual lead time doesn't fit before delivery.
export const tooSoon = (material, today, deliveryDate) => {
  const days = daysUntil(today, deliveryDate);
  return days !== null && (material?.lead_time_days || 0) > days;
};

export function matchesSearch(material, query) {
  const text = `${material.name} ${material.specification || ""} ${material.category || ""}`.toLowerCase();
  return text.includes(query.trim().toLowerCase());
}
