import { useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Check, ChevronDown, ChevronRight, CornerDownRight, FolderPlus, MoreHorizontal, Pencil, Plus, Trash2, X } from "lucide-react";
import { Button, Modal, Popover } from "../../components/ui";
import { cn } from "../../utils/cn";
import { materialsApi } from "../../api/materialsApi";
import { categoryAndBelow, categoryIndex, categoryPath } from "./cart";

const MAX_DEPTH = 3;
const inputClass = "h-11 w-full rounded-xl border border-slate-200 bg-white px-3 text-[15px] text-slate-950 outline-none focus:border-blue-600 focus:ring-4 focus:ring-blue-600/10";

// ---- picking a category to browse ------------------------------------------

/*
 * Everything inside one top-level category: "All Electrical", then each
 * stage (pickable) with its product families under it. Empty categories are
 * left out unless `showEmpty`.
 */
function CategoryMenu({ index, counts, rootId, selected, onPick, showEmpty, t, columns }) {
  const visible = id => showEmpty || counts[id] || id === selected;
  const root = index.byId[rootId];
  const stages = (index.children[rootId] || []).filter(visible);
  const item = (id, label, strong) => {
    const on = selected === id;
    return <button key={id} type="button" aria-pressed={on} onClick={() => onPick(id)}
      className={cn("flex min-h-10 w-full items-center gap-2 rounded-lg px-2.5 text-left transition",
        strong ? "text-[14px] font-medium text-slate-950" : "text-[13px] text-slate-700",
        on ? "bg-blue-50 text-blue-700" : "hover:bg-slate-100")}>
      <span className="min-w-0 flex-1">{label}</span>{" "}
      <span className={cn("shrink-0 text-[12px] tabular-nums", on ? "text-blue-600" : "text-slate-400")}>{counts[id] || 0}</span>
      {on && <Check size={14} className="shrink-0" aria-hidden="true"/>}
    </button>;
  };
  return <div className="grid gap-2">
    {item(rootId, t("all_in", { name: root.name }), true)}
    <div className={cn("gap-x-4", columns ? "columns-2 xl:columns-3" : "grid gap-2")}>
      {stages.map(stageId => {
        const families = (index.children[stageId] || []).filter(visible);
        return <div key={stageId} className="mb-2 break-inside-avoid rounded-xl border border-line p-1.5">
          {item(stageId, index.byId[stageId].name, true)}
          {families.length > 0 && <div className="ml-2 border-l border-line pl-1.5">{families.map(id => item(id, index.byId[id].name))}</div>}
        </div>;
      })}
    </div>
  </div>;
}

/*
 * The trades as chips (All · Electrical · Plumbing). A trade with
 * sub-categories opens a menu of them - a panel on a desktop, a sheet on a
 * phone. Below, where you are ("Electrical › Containment & routing"), each
 * step clickable to go back up, and ✕ to see everything again.
 */
export function CategoryPicker({ index, counts, selected, onSelect, t, desktop, showEmpty = false, total }) {
  const [openId, setOpenId] = useState(null);
  const anchors = useRef({});
  const path = categoryPath(index, selected);
  const roots = index.roots.filter(id => showEmpty || counts[id] || path[0]?.id === id);
  if (!roots.length) return null;
  const pick = id => { setOpenId(null); onSelect(id); };

  const chip = (id, label, count, active, hasMenu) => <button key={id || "all"} type="button" aria-pressed={active} aria-haspopup={hasMenu ? "menu" : undefined} aria-expanded={hasMenu ? openId === id : undefined}
    onClick={() => (hasMenu ? setOpenId(openId === id ? null : id) : pick(id))}
    className={cn("flex h-10 shrink-0 items-center gap-1.5 rounded-full px-4 text-[13px] transition",
      active ? "bg-slate-950 text-white" : "bg-white text-slate-700 ring-1 ring-slate-200 hover:bg-slate-50 hover:ring-slate-300")}>
    {label}{" "}
    <span className={cn("tabular-nums", active ? "text-white/60" : "text-slate-400")}>{count}</span>
    {hasMenu && <ChevronDown size={14} className={cn("transition", openId === id && "rotate-180")} aria-hidden="true"/>}
  </button>;

  const menu = openId && <CategoryMenu index={index} counts={counts} rootId={openId} selected={selected} onPick={pick} showEmpty={showEmpty} t={t} columns={desktop}/>;

  return <div className="grid gap-2">
    <div role="group" aria-label={t("category")} className={cn("flex gap-1.5", desktop ? "flex-wrap" : "-mx-1 overflow-x-auto px-1 pb-0.5")}>
      {chip("", t("all_categories"), total, !selected, false)}
      {roots.map(id => {
        const hasMenu = (index.children[id] || []).some(kid => showEmpty || counts[kid]);
        return <span key={id} ref={node => { anchors.current[id] = { current: node }; }} className="shrink-0">
          {chip(id, index.byId[id].name, counts[id] || 0, path[0]?.id === id, hasMenu)}
        </span>;
      })}
    </div>
    {desktop && openId && <Popover anchorRef={anchors.current[openId]} open onClose={() => setOpenId(null)} align="start" role="menu"
      className="max-h-[70vh] w-[min(820px,calc(100vw-32px))] overflow-y-auto rounded-2xl border border-line bg-white p-3 shadow-[0_18px_50px_rgba(21,23,26,.16)]">
      {menu}
    </Popover>}
    {!desktop && openId && <Modal title={index.byId[openId].name} onClose={() => setOpenId(null)} className="max-w-lg">{menu}</Modal>}
    {path.length > 0 && <nav aria-label={t("you_are_in")} className="flex flex-wrap items-center gap-1 text-[13px]">
      {path.map((node, at) => <span key={node.id} className="flex items-center gap-1">
        {at > 0 && <ChevronRight size={13} className="text-slate-400" aria-hidden="true"/>}
        {at === path.length - 1
          ? <span className="font-medium text-slate-950">{node.name}</span>
          : <button type="button" onClick={() => pick(node.id)} className="rounded px-0.5 text-slate-600 underline-offset-2 hover:text-slate-950 hover:underline">{node.name}</button>}
      </span>)}
      <button type="button" onClick={() => pick("")} aria-label={t("clear_category")} title={t("clear_category")}
        className="ml-1 grid size-7 place-items-center rounded-full text-slate-500 hover:bg-slate-200 hover:text-slate-950"><X size={14}/></button>
    </nav>}
  </div>;
}

// ---- long lists and shelves -------------------------------------------------

// Draws a long list a batch at a time, so a directory of a thousand
// materials stays quick. `children(visible, more)` draws the rows and puts
// `more` (a "Show N more" button, or null) where it belongs. Give it a `key`
// that changes with the filters to start again from the top.
export function Limited({ items, step = 40, t, children }) {
  const [count, setCount] = useState(step);
  const left = items.length - count;
  const more = left > 0
    ? <button type="button" onClick={() => setCount(current => current + step * 2)}
        className="flex h-11 w-full items-center justify-center gap-1.5 text-[13px] font-medium text-slate-700 hover:bg-slate-50 hover:text-slate-950">
        <ChevronDown size={15} aria-hidden="true"/>{t("show_more", { count: Math.min(left, step * 2), total: left })}
      </button>
    : null;
  return children(left > 0 ? items.slice(0, count) : items, more);
}

// A shelf of materials that opens and closes.
export function Section({ section, open, onToggle, inOrder = 0, t, children, count }) {
  const label = section.label || t("uncategorised");
  return <section className="grid gap-2 rounded-2xl" aria-label={section.group ? `${section.group} › ${label}` : label}>
    <button type="button" onClick={onToggle} aria-expanded={open}
      className="flex min-h-11 w-full items-center gap-2 rounded-xl px-1 text-left hover:bg-slate-100/70">
      {open ? <ChevronDown size={17} className="shrink-0 text-slate-500" aria-hidden="true"/> : <ChevronRight size={17} className="shrink-0 text-slate-500" aria-hidden="true"/>}
      <span className="min-w-0 flex-1 text-[15px] text-slate-950">{label}</span>
      {inOrder > 0 && <span className="shrink-0 rounded-full bg-slate-950 px-2 py-0.5 text-[12px] text-white">{t("in_order_count", { count: inOrder })}</span>}
      <span className="shrink-0 text-[13px] tabular-nums text-slate-500">{count ?? section.materials.length}</span>
    </button>
    {open && children}
  </section>;
}

// ---- choosing a material's category ------------------------------------------

/*
 * A plain select, grouped by trade:
 *   Electrical:  Electrical (general) · Containment & routing · Containment & routing › Conduits & Sleeves …
 * A trade without sub-categories is a plain option.
 */
export function CategorySelect({ categories, value, onChange, t, className, id, label, emptyLabel }) {
  const index = useMemo(() => categoryIndex(categories), [categories]);
  const below = rootId => {
    const out = [];
    const walk = (parentId, names) => (index.children[parentId] || []).forEach(kid => {
      const trail = [...names, index.byId[kid].name];
      out.push({ id: kid, label: trail.join(" › ") });
      walk(kid, trail);
    });
    walk(rootId, []);
    return out;
  };
  return <select id={id} aria-label={label} value={value || ""} onChange={event => onChange(event.target.value || null)} className={cn(inputClass, className, !value && "text-slate-500")}>
    <option value="">{emptyLabel || t("no_category")}</option>
    {index.roots.map(rootId => {
      const kids = below(rootId);
      const root = index.byId[rootId];
      if (!kids.length) return <option key={rootId} value={rootId}>{root.name}</option>;
      return <optgroup key={rootId} label={root.name}>
        <option value={rootId}>{t("general_in", { name: root.name })}</option>
        {kids.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
      </optgroup>;
    })}
  </select>;
}

// ---- managing categories (Admin / PM) -----------------------------------------

function NameForm({ initial = "", placeholder, label, onSave, onCancel, saving }) {
  const [name, setName] = useState(initial);
  return <form className="flex min-w-0 flex-1 items-center gap-1.5" onSubmit={event => { event.preventDefault(); if (name.trim()) onSave(name.trim()); }}>
    <input autoFocus aria-label={label} maxLength={100} value={name} onChange={event => setName(event.target.value)} placeholder={placeholder}
      onKeyDown={event => { if (event.key === "Escape") { event.stopPropagation(); onCancel(); } }}
      className={cn(inputClass, "h-9 text-sm")}/>
    <Button type="submit" size="sm" aria-label={label} disabled={!name.trim()} loading={saving}><Check size={15}/></Button>
    <button type="button" onClick={onCancel} aria-label="Cancel" className="grid size-9 shrink-0 place-items-center rounded-lg text-slate-500 hover:bg-slate-100"><X size={16}/></button>
  </form>;
}

function RowMenu({ name, t, items }) {
  const [open, setOpen] = useState(false);
  const anchor = useRef(null);
  return <span ref={anchor} className="shrink-0">
    <button type="button" onClick={() => setOpen(!open)} aria-haspopup="menu" aria-expanded={open} aria-label={t("category_actions", { name })} title={t("more")}
      className="grid size-9 place-items-center rounded-lg text-slate-500 hover:bg-slate-100 hover:text-slate-950"><MoreHorizontal size={17}/></button>
    <Popover anchorRef={anchor} open={open} onClose={() => setOpen(false)} role="menu" className="w-52 rounded-xl border border-line bg-white p-1.5 shadow-[0_12px_32px_rgba(21,23,26,.14)]">
      {items.filter(Boolean).map(item => <button key={item.label} type="button" role="menuitem" disabled={item.disabled} onClick={() => { setOpen(false); item.onClick(); }}
        className={cn("flex h-9 w-full items-center gap-2.5 rounded-lg px-2.5 text-left text-[13px] disabled:opacity-35",
          item.danger ? "text-rose-700 hover:bg-rose-50" : "text-slate-800 hover:bg-slate-100")}>
        <item.icon size={15} aria-hidden="true"/>{item.label}
      </button>)}
    </Popover>
  </span>;
}

/*
 * Admin / PM: the category tree. Each row opens and closes; "Sub-category"
 * adds one under it, and ⋯ renames, moves up / down, moves under another
 * category, or removes it. Every change is saved at once.
 */
export function ManageCategories({ categories, counts, t, onClose, onChanged }) {
  const index = useMemo(() => categoryIndex(categories), [categories]);
  const [expanded, setExpanded] = useState(() => new Set(index.roots));
  const [editing, setEditing] = useState(null); // { id, mode: "rename" | "add" | "move" | "remove" }, id "" = a new top-level one
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function run(request, open) {
    setSaving(true);
    setError("");
    try {
      const result = await request();
      onChanged(result.categories);
      setEditing(null);
      if (open) setExpanded(current => new Set([...current, open]));
    } catch (caught) {
      setError(caught?.message || "Couldn't save.");
    } finally {
      setSaving(false);
    }
  }

  // Where a category may go: the top, or under a category that keeps it within three levels.
  function parentsFor(category) {
    const below = categoryAndBelow(index, category.id);
    const height = Math.max(...[...below].map(id => categoryPath(index, id).length - categoryPath(index, category.id).length + 1));
    return categories.filter(c => !below.has(c.id) && (c.depth || 1) + height <= MAX_DEPTH);
  }

  const toggle = id => setExpanded(current => { const next = new Set(current); next.has(id) ? next.delete(id) : next.add(id); return next; });

  function row(id) {
    const category = index.byId[id];
    const kids = index.children[id] || [];
    const siblings = index.children[category.parent_id || ""];
    const at = siblings.indexOf(id);
    const mode = editing?.id === id ? editing.mode : null;
    const open = expanded.has(id) || mode === "add";
    const indent = { paddingLeft: `${(category.depth - 1) * 22 + 4}px` };
    return <li key={id} className="grid gap-1">
      <div className={cn("flex min-h-12 items-center gap-1.5 rounded-xl pr-1", category.depth === 1 ? "bg-slate-50" : "hover:bg-slate-50")} style={indent}>
        {kids.length
          ? <button type="button" onClick={() => toggle(id)} aria-expanded={open} aria-label={`${open ? t("collapse") : t("expand")} ${category.name}`}
              className="grid size-8 shrink-0 place-items-center rounded-lg text-slate-500 hover:bg-slate-200">{open ? <ChevronDown size={16}/> : <ChevronRight size={16}/>}</button>
          : <span className="grid size-8 shrink-0 place-items-center text-slate-300" aria-hidden="true">{category.depth > 1 && <CornerDownRight size={14}/>}</span>}
        {mode === "rename"
          ? <NameForm initial={category.name} label={t("rename")} saving={saving} onCancel={() => setEditing(null)}
              onSave={name => run(() => materialsApi.updateCategory(id, { name }))}/>
          : <>
            <span className={cn("min-w-0 flex-1 truncate", category.depth === 1 ? "text-[15px] font-medium text-slate-950" : "text-sm text-slate-800")}>{category.name}</span>
            <span className="shrink-0 rounded-full bg-white px-2 py-0.5 text-[12px] tabular-nums text-slate-500 ring-1 ring-line" title={t("materials_count", { count: counts[id] || 0 })}>{counts[id] || 0}</span>
            {category.depth < MAX_DEPTH && <button type="button" onClick={() => setEditing({ id, mode: "add" })} aria-label={t("new_subcategory", { name: category.name })}
              className="hidden h-9 shrink-0 items-center gap-1 rounded-lg px-2.5 text-[13px] text-slate-600 hover:bg-white hover:text-slate-950 sm:flex"><Plus size={14}/>{t("subcategory")}</button>}
            <RowMenu name={category.name} t={t} items={[
              { label: t("rename"), icon: Pencil, onClick: () => setEditing({ id, mode: "rename" }) },
              category.depth < MAX_DEPTH && { label: t("add_subcategory"), icon: FolderPlus, onClick: () => setEditing({ id, mode: "add" }) },
              { label: t("move_up"), icon: ArrowUp, disabled: saving || at === 0, onClick: () => run(() => materialsApi.updateCategory(id, { move: "up" })) },
              { label: t("move_down"), icon: ArrowDown, disabled: saving || at === siblings.length - 1, onClick: () => run(() => materialsApi.updateCategory(id, { move: "down" })) },
              { label: t("move_under"), icon: CornerDownRight, onClick: () => setEditing({ id, mode: "move" }) },
              { label: t("remove_category"), icon: Trash2, danger: true, disabled: kids.length > 0, onClick: () => setEditing({ id, mode: "remove" }) },
            ]}/>
          </>}
      </div>
      {mode === "move" && <div className="flex flex-wrap items-center gap-2 rounded-xl bg-blue-50/60 px-3 py-2 text-[13px] text-slate-700" style={{ marginLeft: indent.paddingLeft }}>
        <span>{t("move_under")}</span>
        <CategorySelect categories={parentsFor(category)} label={t("move_under")} emptyLabel={t("top_level")} value={category.parent_id} t={t} className="h-9 max-w-xs flex-1 text-sm"
          onChange={parentId => run(() => materialsApi.updateCategory(id, { parent_id: parentId }), parentId)}/>
        <Button size="sm" variant="ghost" onClick={() => setEditing(null)}>{t("cancel")}</Button>
      </div>}
      {mode === "remove" && <div role="alert" className="flex flex-wrap items-center gap-2 rounded-xl bg-rose-50 px-3 py-2 text-[13px] text-rose-800" style={{ marginLeft: indent.paddingLeft }}>
        <span className="min-w-0 flex-1">{t("remove_category_confirm", { name: category.name })}</span>
        <Button size="sm" variant="secondary" onClick={() => setEditing(null)}>{t("cancel")}</Button>
        <Button size="sm" variant="danger" loading={saving} onClick={() => run(() => materialsApi.deleteCategory(id))}>{t("remove_category")}</Button>
      </div>}
      {open && (kids.length > 0 || mode === "add") && <ul className="grid gap-1">
        {kids.map(row)}
        {mode === "add" && <li className="flex items-center gap-1.5 pr-1" style={{ paddingLeft: `${category.depth * 22 + 4}px` }}>
          <span className="grid size-8 shrink-0 place-items-center text-slate-300" aria-hidden="true"><CornerDownRight size={14}/></span>
          <NameForm label={t("new_subcategory", { name: category.name })} placeholder={t("new_subcategory", { name: category.name })} saving={saving}
            onCancel={() => setEditing(null)} onSave={name => run(() => materialsApi.addCategory({ name, parent_id: id }), id)}/>
        </li>}
      </ul>}
    </li>;
  }

  const allOpen = categories.length > 0 && categories.every(c => !(index.children[c.id] || []).length || expanded.has(c.id));
  return <Modal className="max-w-2xl" title={t("categories_title")} subtitle={t("categories_hint")} onClose={onClose}
    footer={<div className="flex items-center justify-between gap-2">
      {editing?.id === "" ? <span/> : <Button variant="secondary" onClick={() => setEditing({ id: "", mode: "add" })}><Plus size={16}/>{t("add_category")}</Button>}
      <Button onClick={onClose}>{t("done")}</Button>
    </div>}>
    <div className="grid gap-3">
      {categories.length > 0 && <div className="flex justify-end">
        <button type="button" onClick={() => setExpanded(allOpen ? new Set() : new Set(categories.map(c => c.id)))}
          className="h-8 rounded-lg px-2.5 text-[13px] text-slate-600 hover:bg-slate-100 hover:text-slate-950">{allOpen ? t("collapse_all") : t("expand_all")}</button>
      </div>}
      {categories.length === 0 && editing?.id !== "" && <p className="rounded-xl bg-slate-50 px-3.5 py-3 text-sm text-slate-600">{t("no_categories")}</p>}
      {categories.length > 0 && <ul className="grid gap-1" aria-label={t("categories_title")}>{index.roots.map(row)}</ul>}
      {editing?.id === "" && <div className="flex items-center gap-1.5">
        <NameForm label={t("new_category")} placeholder={t("new_category_placeholder")} saving={saving} onCancel={() => setEditing(null)}
          onSave={name => run(() => materialsApi.addCategory({ name, parent_id: null }))}/>
      </div>}
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    </div>
  </Modal>;
}

