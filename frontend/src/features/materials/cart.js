// Cart and category helpers for the Material Directory, kept free of React
// so they are easy to test. A cart line is
// { key, materialId, variant, quantity, vendorId, note }: a material that
// comes in sizes has one line per size ordered.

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
    const key = `${line.vendorId}:${lineKey(line.materialId, line.variant)}`;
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

// Every word of the query appears in the material's name, specification,
// sizes or category names ("conduit 25" finds Conduit, 25 mm).
export function matchesSearch(material, query, categoryText = "") {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const text = [material.name, material.specification, ...(material.variants || []), categoryText].filter(Boolean).join(" ").toLowerCase();
  return words.every(word => text.includes(word));
}

// The specification without the sizes already shown as chips: "GI / 1 inch /
// 1.5 inch" with sizes 1 inch and 1.5 inch reads "GI".
export function specWithoutSizes(material) {
  const spec = (material.specification || "").trim();
  const sizes = new Set((material.variants || []).map(size => size.toLowerCase().replace(/\s+/g, " ")));
  if (!spec || !sizes.size) return spec;
  return spec.split(/\s+\/\s+|\s*,\s*/).filter(part => part && !sizes.has(part.toLowerCase().replace(/\s+/g, " "))).join(" / ");
}

export const lineKey = (materialId, variant) => `${materialId}|${(variant || "").toLowerCase()}`;

// "Conduit · 25 mm": what a cart line or an order item is called.
export const lineName = (name, variant) => (variant ? `${name} · ${variant}` : name);
export const itemName = item => lineName(item.material_name, item.variant);

// ---- categories -----------------------------------------------------------
// The directory sends categories parents-first, siblings in order:
// [{ id, name, parent_id, position, depth }].

export function categoryIndex(categories = []) {
  const byId = {};
  const children = { "": [] };
  categories.forEach((category, order) => {
    byId[category.id] = { ...category, order };
    children[category.id] ||= [];
    (children[category.parent_id || ""] ||= []).push(category.id);
  });
  return { byId, children, roots: children[""] };
}

// Root first: [Electrical, Containment & routing, Conduits & Sleeves].
export function categoryPath(index, categoryId) {
  const path = [];
  let current = categoryId ? index.byId[categoryId] : null;
  while (current && path.length < 5) {
    path.unshift(current);
    current = current.parent_id ? index.byId[current.parent_id] : null;
  }
  return path;
}

export const categoryLabel = (index, categoryId, from = 0) => categoryPath(index, categoryId).slice(from).map(c => c.name).join(" › ");

// The category and everything under it.
export function categoryAndBelow(index, categoryId) {
  const ids = new Set();
  const walk = id => { ids.add(id); (index.children[id] || []).forEach(walk); };
  if (categoryId) walk(categoryId);
  return ids;
}

// How many materials sit in each category, counting everything under it.
export function categoryCounts(index, materials) {
  const counts = {};
  for (const material of materials) {
    for (const category of categoryPath(index, material.category_id)) counts[category.id] = (counts[category.id] || 0) + 1;
  }
  return counts;
}

// Materials as shelves for the screen: one section per category the
// materials sit in, in category order. Names start below `selectedId`, and
// a level every shelf shares (one trade, say) is left out. With levels left,
// the first becomes the shelf's `group` (a heading over several shelves)
// and the rest its `label`. Materials without a category go last ("" id).
export function sectionsFor(index, materials, selectedId = "") {
  const selectedDepth = selectedId ? categoryPath(index, selectedId).length : 0;
  const sections = new Map();
  for (const material of materials) {
    const known = material.category_id && index.byId[material.category_id] ? material.category_id : "";
    if (!sections.has(known)) {
      const path = categoryPath(index, known);
      sections.set(known, {
        id: known,
        path: path.map(c => c.name),
        trail: path.slice(selectedDepth).map(c => c.name),
        order: known ? index.byId[known].order : Number.MAX_SAFE_INTEGER,
        materials: [],
      });
    }
    sections.get(known).materials.push(material);
  }
  const list = [...sections.values()].sort((a, b) => a.order - b.order);
  const named = list.filter(section => section.id);
  // Leading names every shelf shares, keeping at least one name each.
  let shared = 0;
  while (named.length > 1 && named.every(section => section.trail.length > shared + 1 && section.trail[shared] === named[0].trail[shared])) shared += 1;
  const groups = new Set(named.filter(section => section.trail.length - shared >= 2).map(section => section.trail[shared]));
  for (const section of list) {
    const rest = section.trail.slice(shared);
    if (!section.id) { section.group = ""; section.label = ""; }
    else if (!rest.length) { section.group = ""; section.label = section.path[section.path.length - 1]; }
    else if (rest.length >= 2) { section.group = rest[0]; section.label = rest.slice(1).join(" › "); }
    else { section.group = groups.has(rest[0]) ? rest[0] : ""; section.label = rest[0]; }
  }
  return list;
}

// Indented choices for a category <select>: "Electrical", "— Containment & routing", ...
export const categoryOptions = categories => categories.map(c => ({ id: c.id, label: `${"\u2014 ".repeat(Math.max(0, (c.depth || 1) - 1))}${c.name}`, depth: c.depth || 1 }));

// Sizes typed or pasted into the material form: "20 mm / 25 mm, 32 mm".
// Only " / " with spaces splits, so "1/2 inch" stays one size.
export function splitSizes(text) {
  return text.split(/\s+\/\s+|[,;\n]/).map(part => part.trim().replace(/\s+/g, " ")).filter(Boolean);
}

export function addSizes(current, text) {
  const next = [...current];
  for (const size of splitSizes(text)) {
    if (!next.some(existing => existing.toLowerCase() === size.toLowerCase())) next.push(size);
  }
  return next;
}
