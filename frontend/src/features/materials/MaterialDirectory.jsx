import { useMemo, useState } from "react";
import { Eye, EyeOff, FolderTree, Package, Pencil, Plus, Search, X } from "lucide-react";
import { Button, EmptyState, Modal, Pill } from "../../components/ui";
import { cn } from "../../utils/cn";
import { materialsApi } from "../../api/materialsApi";
import { addSizes, categoryAndBelow, categoryCounts, categoryIndex, categoryLabel, matchesSearch, sectionsFor, specWithoutSizes } from "./cart";
import { CategoryPicker, CategorySelect, Limited, ManageCategories } from "./Categories";
import { MaterialThumb, PhotoPicker, PhotoViewer, savePhotos } from "./MaterialPhotos";

const inputClass = "h-11 w-full rounded-xl border border-slate-200 bg-white px-3 text-[15px] text-slate-950 outline-none focus:border-blue-600 focus:ring-4 focus:ring-blue-600/10";

// Sizes as chips. Enter (or a comma) adds what was typed; pasting
// "20 mm / 25 mm / 32 mm" adds all three.
function SizesInput({ value, onChange, t }) {
  const [text, setText] = useState("");
  const commit = () => { if (text.trim()) { onChange(addSizes(value, text)); setText(""); } };
  return <div className="grid gap-1.5 text-sm text-slate-700">
    <label htmlFor="material-sizes">{t("sizes")}</label>
    <p className="text-[13px] text-slate-500">{t("sizes_hint")}</p>
    <div className="flex min-h-11 flex-wrap items-center gap-1.5 rounded-xl border border-slate-200 bg-white p-1.5 focus-within:border-blue-600 focus-within:ring-4 focus-within:ring-blue-600/10">
      {value.map(size => <span key={size} className="flex h-8 items-center gap-1 rounded-lg bg-slate-100 pl-2.5 pr-1 text-[13px] text-slate-800">
        {size}
        <button type="button" onClick={() => onChange(value.filter(item => item !== size))} aria-label={t("remove_size", { size })} className="grid size-6 place-items-center rounded-md text-slate-500 hover:bg-white hover:text-rose-700"><X size={13}/></button>
      </span>)}
      <input id="material-sizes" value={text} maxLength={400} placeholder={value.length ? "" : t("sizes_placeholder")}
        onChange={event => setText(event.target.value)} onBlur={commit}
        onKeyDown={event => { if (event.key === "Enter" || event.key === ",") { event.preventDefault(); commit(); } else if (event.key === "Backspace" && !text && value.length) onChange(value.slice(0, -1)); }}
        onPaste={event => { const pasted = event.clipboardData?.getData("text") || ""; if (/\s\/\s|[,;\n]/.test(pasted)) { event.preventDefault(); onChange(addSizes(value, `${text}${pasted}`)); setText(""); } }}
        className="h-8 min-w-[10rem] flex-1 bg-transparent px-1.5 text-[15px] text-slate-950 outline-none"/>
    </div>
  </div>;
}

function MaterialForm({ material, directory, t, onClose, onSaved }) {
  const [form, setForm] = useState(() => ({
    name: material?.name || "", category_id: material?.category_id || null, variants: material?.variants || [], unit: material?.unit || directory.units[0],
    specification: material?.specification || "", lead_time_days: material?.lead_time_days ?? 1, vendor_ids: material?.vendor_ids || [],
  }));
  const [photos, setPhotos] = useState(() => ({ keep: material?.image_ids || [], add: [] }));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const set = changes => setForm(current => ({ ...current, ...changes }));
  const suppliers = directory.vendors.filter(vendor => !vendor.blocked || form.vendor_ids.includes(vendor.id));

  function toggleVendor(vendorId) {
    set({ vendor_ids: form.vendor_ids.includes(vendorId) ? form.vendor_ids.filter(id => id !== vendorId) : [...form.vendor_ids, vendorId] });
  }

  async function save(event) {
    event.preventDefault();
    setSaving(true);
    setError("");
    const payload = { ...form, name: form.name.trim(), specification: form.specification.trim() || null, lead_time_days: Number(form.lead_time_days) || 0 };
    let saved;
    try {
      saved = material ? await materialsApi.updateMaterial(material.id, payload) : await materialsApi.addMaterial(payload);
    } catch (caught) {
      setError(caught?.message || "Couldn't save.");
      setSaving(false);
      return;
    }
    // The material is saved; a photo that fails is reported but doesn't undo it.
    try {
      onSaved(await savePhotos(saved, photos), "");
    } catch (caught) {
      onSaved(await materialsApi.directory().then(data => data.materials.find(item => item.id === saved.id) || saved).catch(() => saved), caught?.message || t("photo_error"));
    }
  }

  return <Modal className="max-w-2xl" title={material ? t("edit_material") : t("add_material")} onClose={onClose}
    footer={<div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>{t("cancel")}</Button><Button type="submit" form="material-form" loading={saving} disabled={!form.name.trim()}>{t("save")}</Button></div>}>
    <form id="material-form" onSubmit={save} className="grid gap-4">
      <div className="grid gap-3.5 sm:grid-cols-2">
        <label className="grid gap-1.5 text-sm text-slate-700 sm:col-span-2">{t("name")}
          <input autoFocus required maxLength={200} value={form.name} onChange={event => set({ name: event.target.value })} placeholder={t("name_placeholder")} className={inputClass}/>
        </label>
        <label className="grid gap-1.5 text-sm text-slate-700 sm:col-span-2">{t("specification")}
          <input maxLength={200} value={form.specification} onChange={event => set({ specification: event.target.value })} placeholder={t("specification_placeholder")} className={inputClass}/>
        </label>
        <label className="grid gap-1.5 text-sm text-slate-700">{t("unit")}
          <select value={form.unit} onChange={event => set({ unit: event.target.value })} className={inputClass}>{directory.units.map(unit => <option key={unit} value={unit}>{unit}</option>)}</select>
        </label>
        <label className="grid gap-1.5 text-sm text-slate-700">{t("category")}
          <CategorySelect categories={directory.categories} value={form.category_id} onChange={category_id => set({ category_id })} t={t}/>
          {!directory.can_manage && <span className="text-[12px] text-slate-500">{t("category_hint_staff")}</span>}
        </label>
        <label className="grid gap-1.5 text-sm text-slate-700">{t("lead_time")}
          <input type="number" min={0} max={365} inputMode="numeric" value={form.lead_time_days} onChange={event => set({ lead_time_days: event.target.value })} className={inputClass}/>
        </label>
      </div>
      <SizesInput value={form.variants} onChange={variants => set({ variants })} t={t}/>
      <PhotoPicker materialId={material?.id} value={photos} onChange={setPhotos} t={t}/>
      <fieldset className="grid gap-2">
        <legend className="text-sm text-slate-700">{t("usual_vendors")}</legend>
        <p className="text-[13px] text-slate-500">{suppliers.length ? t("usual_vendors_hint") : t("no_suppliers")}</p>
        {suppliers.length > 0 && <div className="flex flex-wrap gap-1.5">{suppliers.map(vendor => {
          const position = form.vendor_ids.indexOf(vendor.id);
          return <button key={vendor.id} type="button" aria-pressed={position !== -1} onClick={() => toggleVendor(vendor.id)}
            className={cn("flex h-10 items-center gap-1.5 rounded-full px-3.5 text-[13px]", position !== -1 ? "bg-slate-950 text-white" : "bg-white text-slate-700 ring-1 ring-slate-200 hover:bg-slate-50")}>
            {position !== -1 && <span className="grid size-5 place-items-center rounded-full bg-white/20 text-[11px]">{position + 1}</span>}{vendor.name}
          </button>;
        })}</div>}
      </fieldset>
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    </form>
  </Modal>;
}

function Thumb({ material, t, onView, className }) {
  const photos = material.image_ids?.length || 0;
  const thumb = <MaterialThumb material={material} className={cn("rounded-xl", className)}/>;
  return photos ? <button type="button" onClick={() => onView(material)} aria-label={t("see_photos", { name: material.name })} className="relative shrink-0 rounded-xl focus-visible:ring-4 focus-visible:ring-blue-600/20">
    {thumb}
    {photos > 1 && <span className="absolute bottom-1 right-1 rounded-md bg-slate-950/70 px-1.5 text-[11px] text-white">{photos}</span>}
  </button> : thumb;
}

function Actions({ material, t, onEdit, onToggle }) {
  const button = "grid size-9 place-items-center rounded-lg text-slate-600 hover:bg-slate-100 hover:text-slate-950";
  return <div className="flex shrink-0 justify-end gap-1">
    <button type="button" onClick={() => onEdit(material)} aria-label={`${t("edit")} ${material.name}`} title={t("edit")} className={button}><Pencil size={16}/></button>
    <button type="button" onClick={() => onToggle(material)} aria-label={`${material.active ? t("hide") : t("show")} ${material.name}`} title={material.active ? t("hide") : t("show")} className={button}>
      {material.active ? <EyeOff size={16}/> : <Eye size={16}/>}
    </button>
  </div>;
}

function Tick({ checked, onChange, label, indeterminate }) {
  return <input type="checkbox" aria-label={label} checked={checked} ref={node => { if (node) node.indeterminate = Boolean(indeterminate); }}
    onChange={event => onChange(event.target.checked)} className="size-[18px] shrink-0 cursor-pointer rounded accent-slate-950"/>;
}

export function MaterialDirectory({ directory, t, desktop, onChanged, onCategoriesChanged, onMoved }) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [editing, setEditing] = useState(null); // null | "new" | material
  const [viewing, setViewing] = useState(null);
  const [managing, setManaging] = useState(false);
  // Admin / PM: materials ticked to move into a category together.
  const [picked, setPicked] = useState(() => new Set());
  const [target, setTarget] = useState(null);
  const [moving, setMoving] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const vendorsById = useMemo(() => Object.fromEntries(directory.vendors.map(v => [v.id, v])), [directory.vendors]);
  const index = useMemo(() => categoryIndex(directory.categories), [directory.categories]);
  const counts = useMemo(() => categoryCounts(index, directory.materials), [index, directory.materials]);
  // A category that was just removed falls back to "All".
  const selected = category && index.byId[category] ? category : "";
  const inCategory = selected ? categoryAndBelow(index, selected) : null;
  const shown = directory.materials.filter(material => (!inCategory || inCategory.has(material.category_id)) && matchesSearch(material, query, categoryLabel(index, material.category_id)));
  const sections = sectionsFor(index, shown, selected);
  // Headings only when there is more than one shelf; the breadcrumb names a single one.
  const sectioned = sections.length > 1;
  const vendorNames = material => material.vendor_ids.map(id => vendorsById[id]?.name).filter(Boolean).join(", ");
  const manage = directory.can_manage;
  const cols = manage ? 7 : 5;
  const pick = (id, on) => setPicked(current => { const next = new Set(current); on ? next.add(id) : next.delete(id); return next; });
  const pickedShown = shown.filter(material => picked.has(material.id)).length;
  const pickAll = on => setPicked(current => { const next = new Set(current); shown.forEach(material => (on ? next.add(material.id) : next.delete(material.id))); return next; });

  async function moveSelected() {
    const ids = [...picked];
    setMoving(true);
    setError("");
    try {
      await materialsApi.moveMaterials(ids, target);
      onMoved(ids, target);
      setNotice(t("moved_count", { count: ids.length, name: target ? categoryLabel(index, target) : t("no_category") }));
      setPicked(new Set());
    } catch (caught) {
      setError(caught?.message || "Couldn't move.");
    } finally {
      setMoving(false);
    }
  }

  async function toggleHidden(material) {
    setError("");
    try { onChanged(await materialsApi.updateMaterial(material.id, { active: !material.active })); }
    catch (caught) { setError(caught?.message || "Couldn't save."); }
  }

  const name = material => <div className="min-w-0">
    <div className="flex flex-wrap items-center gap-2">
      <span className={cn("text-[15px]", material.active ? "text-slate-950" : "text-slate-500")}>{material.name}</span>
      {!material.active && <Pill tone="gray" className="normal-case">{t("hidden")}</Pill>}
    </div>
    {specWithoutSizes(material) && <p className="truncate text-[13px] text-slate-500">{specWithoutSizes(material)}</p>}
    {material.variants?.length > 0 && <p className="mt-0.5 line-clamp-2 text-[12px] text-slate-500"><span className="text-slate-700">{t("sizes_count", { count: material.variants.length })}:</span> {material.variants.join(" · ")}</p>}
  </div>;
  const sectionHeading = section => (section.id ? [section.group, section.label].filter(Boolean).join(" › ") : t("uncategorised"));

  return <section className="grid gap-4" aria-label={t("tab_directory")}>
    <div className="flex flex-wrap items-center gap-2">
      <label className="relative min-w-[200px] flex-1 lg:max-w-sm">
        <span className="sr-only">{t("search_materials")}</span>
        <Search size={16} className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-500"/>
        <input value={query} onChange={event => setQuery(event.target.value)} placeholder={t("search_materials")} autoComplete="off" className={cn(inputClass, "pl-10 lg:h-10 lg:text-sm")}/>
      </label>
      {desktop && <span className="text-[13px] text-slate-500">{t("materials_count", { count: shown.length })}</span>}
      <div className="ml-auto flex gap-2">
        {manage && <Button variant="secondary" onClick={() => setManaging(true)}><FolderTree size={16}/>{t("manage_categories")}</Button>}
        <Button onClick={() => setEditing("new")}><Plus size={17}/>{t("add_material")}</Button>
      </div>
    </div>
    <CategoryPicker index={index} counts={counts} selected={selected} onSelect={setCategory} t={t} desktop={desktop} showEmpty={manage} total={directory.materials.length}/>
    {!desktop && <p className="-mt-2 text-[13px] text-slate-500">{t("materials_count", { count: directory.materials.length })}</p>}
    {error && <p role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-700">{error}</p>}
    {notice && <p role="status" className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-sm text-emerald-800">
      <span className="flex-1">{notice}</span><button type="button" onClick={() => setNotice("")} aria-label={t("close")} className="text-emerald-700 hover:text-emerald-950"><X size={15}/></button>
    </p>}

    {directory.materials.length === 0
      ? <EmptyState icon={<Package size={20} aria-hidden="true"/>} title={t("no_materials")} description={t("no_materials_hint")} action={<Button onClick={() => setEditing("new")}><Plus size={17}/>{t("add_material")}</Button>}/>
      : desktop
        ? <div className="overflow-hidden rounded-2xl border border-line bg-white">
            <table className="w-full text-sm">
              <thead className="border-b border-line bg-slate-50/70 text-left text-[12px] uppercase tracking-[0.04em] text-slate-500">
                <tr>
                  {manage && <th className="w-10 py-3 pl-4"><Tick label={t("select_all_shown", { count: shown.length })} checked={shown.length > 0 && pickedShown === shown.length}
                    indeterminate={pickedShown > 0 && pickedShown < shown.length} onChange={pickAll}/></th>}
                  <th className="px-4 py-3 font-medium">{t("col_material")}</th>
                  <th className="px-3 py-3 font-medium">{t("col_unit")}</th>
                  <th className="px-3 py-3 font-medium">{t("col_category")}</th>
                  <th className="px-3 py-3 font-medium">{t("col_notice")}</th>
                  <th className="px-3 py-3 font-medium">{t("col_vendors")}</th>
                  {manage && <th className="w-24 px-4 py-3"><span className="sr-only">{t("edit")}</span></th>}
                </tr>
              </thead>
              {sections.map(section => <tbody key={section.id || "other"} className="divide-y divide-line border-b border-line last:border-b-0">
                {sectioned && <tr className="bg-slate-50/70"><th colSpan={cols} scope="colgroup" className="px-4 py-2 text-left text-[13px] font-medium text-slate-700">{sectionHeading(section)} <span className="font-normal text-slate-400">{section.materials.length}</span></th></tr>}
                <Limited key={`${selected}|${query}`} items={section.materials} t={t}>{(visible, more) => <>
                {visible.map(material => <tr key={material.id} className={cn("align-middle hover:bg-slate-50/60", !material.active && "bg-slate-50/80", picked.has(material.id) && "bg-blue-50/60 hover:bg-blue-50/60")}>
                  {manage && <td className="py-3 pl-4"><Tick label={t("select_material", { name: material.name })} checked={picked.has(material.id)} onChange={on => pick(material.id, on)}/></td>}
                  <td className="px-4 py-3"><div className="flex items-center gap-3"><Thumb material={material} t={t} onView={setViewing} className="size-12"/>{name(material)}</div></td>
                  <td className="px-3 py-3 text-slate-700">{material.unit}</td>
                  <td className="px-3 py-3 text-slate-700">{material.category_id && index.byId[material.category_id] ? categoryLabel(index, material.category_id) : <span className="text-slate-400">—</span>}</td>
                  <td className="px-3 py-3 tabular-nums text-slate-700">{t(material.lead_time_days === 1 ? "days_notice_short_one" : "days_notice_short", { days: material.lead_time_days })}</td>
                  <td className="max-w-[260px] px-3 py-3 text-slate-700">{vendorNames(material) || <span className="text-slate-400">{t("vendors_none")}</span>}</td>
                  {manage && <td className="px-4 py-3"><Actions material={material} t={t} onEdit={setEditing} onToggle={toggleHidden}/></td>}
                </tr>)}
                {more && <tr><td colSpan={cols} className="p-0">{more}</td></tr>}
                </>}</Limited>
              </tbody>)}
              {shown.length === 0 && <tbody><tr><td colSpan={cols} className="px-4 py-10 text-center text-slate-500">{t("no_match")}</td></tr></tbody>}
            </table>
          </div>
        : <div className="grid gap-4">
            {sections.map(section => <section key={section.id || "other"} className="grid gap-1.5" aria-label={sectioned ? sectionHeading(section) : undefined}>
              {sectioned && <h3 className="px-1 text-[13px] text-slate-700">{sectionHeading(section)} <span className="text-slate-400">{section.materials.length}</span></h3>}
              <Limited key={`${selected}|${query}`} items={section.materials} t={t}>{(visible, more) => <ul className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-white">
                {visible.map(material => <li key={material.id} className={cn("flex items-start gap-3 px-4 py-3", !material.active && "bg-slate-50", picked.has(material.id) && "bg-blue-50/60")}>
                  {manage && <span className="pt-4"><Tick label={t("select_material", { name: material.name })} checked={picked.has(material.id)} onChange={on => pick(material.id, on)}/></span>}
                  <Thumb material={material} t={t} onView={setViewing} className="size-14"/>
                  <div className="min-w-0 flex-1">
                    {name(material)}
                    <p className="text-[13px] text-slate-500">{[material.unit, t(material.lead_time_days === 1 ? "lead_days_one" : "lead_days", { days: material.lead_time_days })].filter(Boolean).join(" · ")}</p>
                    <p className="mt-0.5 text-[13px] text-slate-600">{vendorNames(material) || t("vendors_none")}</p>
                  </div>
                  {manage && <Actions material={material} t={t} onEdit={setEditing} onToggle={toggleHidden}/>}
                </li>)}
                {more && <li>{more}</li>}
              </ul>}</Limited>
            </section>)}
            {shown.length === 0 && <p className="rounded-2xl border border-line bg-white px-4 py-6 text-center text-sm text-slate-500">{t("no_match")}</p>}
          </div>}

    {manage && picked.size > 0 && <div className={cn("sticky z-20 flex flex-wrap items-center gap-2 rounded-2xl border border-line bg-white/95 p-3 shadow-[0_10px_30px_rgba(21,23,26,.14)] backdrop-blur",
      desktop ? "bottom-4" : "bottom-[calc(5.5rem+env(safe-area-inset-bottom))]")} role="region" aria-label={t("selected_count", { count: picked.size })}>
      <span className="rounded-full bg-slate-950 px-2.5 py-1 text-[13px] text-white">{t("selected_count", { count: picked.size })}</span>
      <span className="text-[13px] text-slate-600">{t("move_to")}</span>
      <CategorySelect categories={directory.categories} value={target} onChange={setTarget} t={t} label={t("move_to")} className="h-10 min-w-[220px] flex-1 text-sm sm:max-w-sm"/>
      <Button onClick={moveSelected} loading={moving}>{t("move_selected")}</Button>
      <Button variant="ghost" onClick={() => setPicked(new Set())}>{t("clear_selection")}</Button>
    </div>}

    {editing && <MaterialForm material={editing === "new" ? null : editing} directory={directory} t={t} onClose={() => setEditing(null)}
      onSaved={(saved, photoError) => { setEditing(null); setError(photoError); onChanged(saved); }}/>}
    {viewing && <PhotoViewer material={viewing} t={t} onClose={() => setViewing(null)}/>}
    {managing && <ManageCategories categories={directory.categories} counts={counts} t={t} onClose={() => setManaging(false)} onChanged={onCategoriesChanged}/>}
  </section>;
}
