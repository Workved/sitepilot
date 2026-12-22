import { useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Check, ChevronDown, ChevronRight, FolderPlus, Pencil, Plus, Trash2, X } from "lucide-react";
import { Button, Modal } from "../../components/ui";
import { cn } from "../../utils/cn";
import { materialsApi } from "../../api/materialsApi";
import { categoryAndBelow, categoryIndex, categoryOptions, categoryPath } from "./cart";

const MAX_DEPTH = 3;
const inputClass = "h-11 w-full rounded-xl border border-slate-200 bg-white px-3 text-[15px] text-slate-950 outline-none focus:border-blue-600 focus:ring-4 focus:ring-blue-600/10";

/*
 * Category chips, one row per level along the chosen path:
 *   All · Electrical · Plumbing
 *   All Electrical · Containment & routing · Distribution & protection …
 *   All Containment & routing · Conduits & Sleeves · Conduit Fittings …
 * Categories with nothing in them are left out unless `showEmpty`.
 */
export function CategoryChips({ index, counts, selected, onSelect, t, desktop, showEmpty = false, total }) {
  const path = categoryPath(index, selected);
  const visible = id => showEmpty || counts[id] || id === selected || path.some(c => c.id === id);
  const rows = [{ parent: null, ids: index.roots.filter(visible) }];
  for (const node of path) {
    const ids = (index.children[node.id] || []).filter(visible);
    if (ids.length) rows.push({ parent: node, ids });
  }
  if (!rows[0].ids.length) return null;

  const chip = (id, label, count, active, level) => <button key={id || "all"} type="button" aria-pressed={active} onClick={() => onSelect(id)}
    className={cn("flex h-9 shrink-0 items-center gap-1.5 rounded-full px-3.5 text-[13px] transition",
      active ? (level === 0 ? "bg-slate-950 text-white" : "bg-blue-600 text-white")
        : level === 0 ? "bg-white text-slate-700 ring-1 ring-slate-200 hover:bg-slate-50" : "bg-slate-100 text-slate-700 hover:bg-slate-200")}>
    {label}{" "}
    {count !== undefined && <span className={cn("tabular-nums", active ? "text-white/70" : "text-slate-400")}>{count}</span>}
  </button>;

  return <div className="grid gap-2" role="group" aria-label={t("category")}>
    {rows.map(({ parent, ids }, level) => {
      // The chip that is "on" in this row: the path's category at this level, or "All".
      const on = path[level]?.id || "";
      return <div key={parent?.id || "top"} className={cn("flex gap-1.5", desktop ? "flex-wrap" : "-mx-1 overflow-x-auto px-1 pb-0.5")}>
        {chip(parent?.id || "", parent ? t("all_in", { name: parent.name }) : t("all_categories"), parent ? counts[parent.id] || 0 : total, level === 0 ? !selected : selected === parent.id, level)}
        {ids.map(id => chip(id, index.byId[id].name, counts[id] || 0, on === id, level))}
      </div>;
    })}
  </div>;
}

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

// The category a material sits in: any level, indented by depth.
export function CategorySelect({ categories, value, onChange, t, className, id }) {
  return <select id={id} value={value || ""} onChange={event => onChange(event.target.value || null)} className={cn(inputClass, className, !value && "text-slate-500")}>
    <option value="">{t("no_category")}</option>
    {categoryOptions(categories).map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
  </select>;
}

function NameForm({ initial = "", placeholder, label, onSave, onCancel, saving }) {
  const [name, setName] = useState(initial);
  return <form className="flex min-w-0 flex-1 items-center gap-1.5" onSubmit={event => { event.preventDefault(); if (name.trim()) onSave(name.trim()); }}>
    <input autoFocus aria-label={label} maxLength={100} value={name} onChange={event => setName(event.target.value)} placeholder={placeholder}
      className={cn(inputClass, "h-9 text-sm")}/>
    <button type="submit" disabled={!name.trim() || saving} aria-label={label} className="grid size-9 shrink-0 place-items-center rounded-lg bg-slate-950 text-white disabled:opacity-40"><Check size={16}/></button>
    <button type="button" onClick={onCancel} aria-label="Cancel" className="grid size-9 shrink-0 place-items-center rounded-lg text-slate-500 hover:bg-slate-100"><X size={16}/></button>
  </form>;
}

/*
 * Admin / PM: add, rename, reorder, move and remove categories. Every change
 * is saved at once and returns the whole list.
 */
export function ManageCategories({ categories, counts, t, onClose, onChanged }) {
  const index = useMemo(() => categoryIndex(categories), [categories]);
  const [editing, setEditing] = useState(null); // { id, mode: "rename" | "add" } | { id: "", mode: "add" }
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function run(request) {
    setSaving(true);
    setError("");
    try {
      const result = await request();
      onChanged(result.categories);
      setEditing(null);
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

  const button = "grid size-9 shrink-0 place-items-center rounded-lg text-slate-500 hover:bg-slate-100 hover:text-slate-950 disabled:opacity-30";

  function row(id) {
    const category = index.byId[id];
    const kids = index.children[id] || [];
    const siblings = index.children[category.parent_id || ""];
    const at = siblings.indexOf(id);
    const renaming = editing?.id === id && editing.mode === "rename";
    const adding = editing?.id === id && editing.mode === "add";
    const moving = editing?.id === id && editing.mode === "move";
    return <li key={id} className="grid gap-1">
      <div className="flex min-h-11 items-center gap-1 rounded-xl px-2 hover:bg-slate-50" style={{ paddingLeft: `${(category.depth - 1) * 20 + 8}px` }}>
        {renaming
          ? <NameForm initial={category.name} label={t("rename")} saving={saving} onCancel={() => setEditing(null)}
              onSave={name => run(() => materialsApi.updateCategory(id, { name }))}/>
          : <>
            <span className={cn("min-w-0 flex-1 truncate", category.depth === 1 ? "text-[15px] text-slate-950" : "text-sm text-slate-800")}>{category.name}</span>
            <span className="shrink-0 px-1 text-[12px] tabular-nums text-slate-400">{counts[id] || 0}</span>
            <button type="button" className={button} disabled={saving || at === 0} onClick={() => run(() => materialsApi.updateCategory(id, { move: "up" }))} aria-label={`${t("move_up")} ${category.name}`} title={t("move_up")}><ArrowUp size={15}/></button>
            <button type="button" className={button} disabled={saving || at === siblings.length - 1} onClick={() => run(() => materialsApi.updateCategory(id, { move: "down" }))} aria-label={`${t("move_down")} ${category.name}`} title={t("move_down")}><ArrowDown size={15}/></button>
            <button type="button" className={button} onClick={() => setEditing({ id, mode: "rename" })} aria-label={`${t("rename")} ${category.name}`} title={t("rename")}><Pencil size={15}/></button>
            <button type="button" className={button} onClick={() => setEditing(moving ? null : { id, mode: "move" })} aria-label={`${t("move_under")} - ${category.name}`} title={t("move_under")}><ChevronRight size={15}/></button>
            {category.depth < MAX_DEPTH && <button type="button" className={button} onClick={() => setEditing({ id, mode: "add" })} aria-label={t("new_subcategory", { name: category.name })} title={t("add_subcategory")}><FolderPlus size={15}/></button>}
            <button type="button" className={cn(button, "hover:bg-rose-50 hover:text-rose-700")} disabled={saving || kids.length > 0}
              title={kids.length ? undefined : t("remove_category")} aria-label={`${t("remove_category")} ${category.name}`}
              onClick={() => setEditing({ id, mode: "remove" })}><Trash2 size={15}/></button>
          </>}
      </div>
      {editing?.id === id && editing.mode === "remove" && <div role="alert" className="flex flex-wrap items-center gap-2 rounded-xl bg-rose-50 px-3 py-2 text-[13px] text-rose-800">
        <span className="min-w-0 flex-1">{t("remove_category_confirm", { name: category.name })}</span>
        <Button size="sm" variant="secondary" onClick={() => setEditing(null)}>{t("cancel")}</Button>
        <Button size="sm" variant="danger" loading={saving} onClick={() => run(() => materialsApi.deleteCategory(id))}>{t("remove_category")}</Button>
      </div>}
      {moving && <label className="ml-auto flex w-full max-w-sm items-center gap-2 pr-2 text-[13px] text-slate-600">{t("move_under")}
        <select autoFocus value={category.parent_id || ""} onChange={event => run(() => materialsApi.updateCategory(id, { parent_id: event.target.value || null }))}
          className={cn(inputClass, "h-9 text-sm")}>
          <option value="">{t("top_level")}</option>
          {categoryOptions(parentsFor(category)).map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
        </select>
      </label>}
      {(kids.length > 0 || adding) && <ul className="grid gap-1">
        {kids.map(row)}
        {adding && <li className="flex items-center pr-2" style={{ paddingLeft: `${category.depth * 20 + 8}px` }}>
          <NameForm label={t("new_subcategory", { name: category.name })} placeholder={t("new_subcategory", { name: category.name })} saving={saving}
            onCancel={() => setEditing(null)} onSave={name => run(() => materialsApi.addCategory({ name, parent_id: id }))}/>
        </li>}
      </ul>}
    </li>;
  }

  return <Modal className="max-w-2xl" title={t("categories_title")} onClose={onClose}
    footer={<div className="flex justify-end"><Button variant="secondary" onClick={onClose}>{t("close")}</Button></div>}>
    <div className="grid gap-3">
      <p className="text-[13px] text-slate-500">{t("categories_hint")}</p>
      {categories.length === 0 && <p className="rounded-xl bg-slate-50 px-3.5 py-3 text-sm text-slate-600">{t("no_categories")}</p>}
      {categories.length > 0 && <ul className="grid gap-1" aria-label={t("categories_title")}>{index.roots.map(row)}</ul>}
      {editing?.id === "" && editing.mode === "add"
        ? <NameForm label={t("new_category")} placeholder={t("new_category_placeholder")} saving={saving} onCancel={() => setEditing(null)}
            onSave={name => run(() => materialsApi.addCategory({ name, parent_id: null }))}/>
        : <Button variant="secondary" className="w-fit" onClick={() => setEditing({ id: "", mode: "add" })}><Plus size={16}/>{t("add_category")}</Button>}
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    </div>
  </Modal>;
}
