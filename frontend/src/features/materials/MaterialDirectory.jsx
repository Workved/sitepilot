import { useMemo, useState } from "react";
import { Eye, EyeOff, Package, Pencil, Plus, Search } from "lucide-react";
import { Button, EmptyState, Modal, Pill } from "../../components/ui";
import { cn } from "../../utils/cn";
import { materialsApi } from "../../api/materialsApi";
import { matchesSearch } from "./cart";
import { MaterialThumb, PhotoPicker, PhotoViewer, savePhotos } from "./MaterialPhotos";

const inputClass = "h-11 w-full rounded-xl border border-slate-200 bg-white px-3 text-[15px] text-slate-950 outline-none focus:border-blue-600 focus:ring-4 focus:ring-blue-600/10";

function MaterialForm({ material, directory, t, onClose, onSaved }) {
  const [form, setForm] = useState(() => ({
    name: material?.name || "", category: material?.category || "", unit: material?.unit || directory.units[0],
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
    const payload = { ...form, name: form.name.trim(), category: form.category.trim() || null, specification: form.specification.trim() || null, lead_time_days: Number(form.lead_time_days) || 0 };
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
          <input list="material-categories" maxLength={100} value={form.category} onChange={event => set({ category: event.target.value })} placeholder={t("category_placeholder")} className={inputClass}/>
          <datalist id="material-categories">{directory.categories.map(name => <option key={name} value={name}/>)}</datalist>
        </label>
        <label className="grid gap-1.5 text-sm text-slate-700">{t("lead_time")}
          <input type="number" min={0} max={365} inputMode="numeric" value={form.lead_time_days} onChange={event => set({ lead_time_days: event.target.value })} className={inputClass}/>
        </label>
      </div>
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

export function MaterialDirectory({ directory, t, desktop, onChanged }) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [editing, setEditing] = useState(null); // null | "new" | material
  const [viewing, setViewing] = useState(null);
  const [error, setError] = useState("");
  const vendorsById = useMemo(() => Object.fromEntries(directory.vendors.map(v => [v.id, v])), [directory.vendors]);
  const shown = directory.materials.filter(material => (!category || material.category === category) && matchesSearch(material, query));
  const vendorNames = material => material.vendor_ids.map(id => vendorsById[id]?.name).filter(Boolean).join(", ");
  const manage = directory.can_manage;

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
    {material.specification && <p className="truncate text-[13px] text-slate-500">{material.specification}</p>}
  </div>;

  return <section className="grid gap-4" aria-label={t("tab_directory")}>
    <div className="flex flex-wrap items-center gap-2">
      <label className="relative min-w-[200px] flex-1 lg:max-w-sm">
        <span className="sr-only">{t("search_materials")}</span>
        <Search size={16} className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-500"/>
        <input value={query} onChange={event => setQuery(event.target.value)} placeholder={t("search_materials")} autoComplete="off" className={cn(inputClass, "pl-10 lg:h-10 lg:text-sm")}/>
      </label>
      {desktop && directory.categories.length > 0 && <select aria-label={t("category")} value={category} onChange={event => setCategory(event.target.value)} className="h-10 rounded-xl border border-slate-200 bg-white px-3 text-sm text-slate-800">
        <option value="">{t("all_categories")}</option>{directory.categories.map(item => <option key={item} value={item}>{item}</option>)}
      </select>}
      {desktop && <span className="text-[13px] text-slate-500">{t("materials_count", { count: shown.length })}</span>}
      <Button className="ml-auto" onClick={() => setEditing("new")}><Plus size={17}/>{t("add_material")}</Button>
    </div>
    {!desktop && <p className="-mt-2 text-[13px] text-slate-500">{t("materials_count", { count: directory.materials.length })}</p>}
    {error && <p role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-700">{error}</p>}

    {directory.materials.length === 0
      ? <EmptyState icon={<Package size={20} aria-hidden="true"/>} title={t("no_materials")} description={t("no_materials_hint")} action={<Button onClick={() => setEditing("new")}><Plus size={17}/>{t("add_material")}</Button>}/>
      : desktop
        ? <div className="overflow-hidden rounded-2xl border border-line bg-white">
            <table className="w-full text-sm">
              <thead className="border-b border-line bg-slate-50/70 text-left text-[12px] uppercase tracking-[0.04em] text-slate-500">
                <tr>
                  <th className="px-4 py-3 font-medium">{t("col_material")}</th>
                  <th className="px-3 py-3 font-medium">{t("col_unit")}</th>
                  <th className="px-3 py-3 font-medium">{t("col_category")}</th>
                  <th className="px-3 py-3 font-medium">{t("col_notice")}</th>
                  <th className="px-3 py-3 font-medium">{t("col_vendors")}</th>
                  {manage && <th className="w-24 px-4 py-3"><span className="sr-only">{t("edit")}</span></th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {shown.map(material => <tr key={material.id} className={cn("align-middle hover:bg-slate-50/60", !material.active && "bg-slate-50/80")}>
                  <td className="px-4 py-3"><div className="flex items-center gap-3"><Thumb material={material} t={t} onView={setViewing} className="size-12"/>{name(material)}</div></td>
                  <td className="px-3 py-3 text-slate-700">{material.unit}</td>
                  <td className="px-3 py-3 text-slate-700">{material.category || <span className="text-slate-400">—</span>}</td>
                  <td className="px-3 py-3 tabular-nums text-slate-700">{t(material.lead_time_days === 1 ? "days_notice_short_one" : "days_notice_short", { days: material.lead_time_days })}</td>
                  <td className="max-w-[260px] px-3 py-3 text-slate-700">{vendorNames(material) || <span className="text-slate-400">{t("vendors_none")}</span>}</td>
                  {manage && <td className="px-4 py-3"><Actions material={material} t={t} onEdit={setEditing} onToggle={toggleHidden}/></td>}
                </tr>)}
                {shown.length === 0 && <tr><td colSpan={manage ? 6 : 5} className="px-4 py-10 text-center text-slate-500">{t("no_match")}</td></tr>}
              </tbody>
            </table>
          </div>
        : <ul className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-white">
            {shown.map(material => <li key={material.id} className={cn("flex items-start gap-3 px-4 py-3", !material.active && "bg-slate-50")}>
              <Thumb material={material} t={t} onView={setViewing} className="size-14"/>
              <div className="min-w-0 flex-1">
                {name(material)}
                <p className="text-[13px] text-slate-500">{[material.unit, material.category, t(material.lead_time_days === 1 ? "lead_days_one" : "lead_days", { days: material.lead_time_days })].filter(Boolean).join(" · ")}</p>
                <p className="mt-0.5 text-[13px] text-slate-600">{vendorNames(material) || t("vendors_none")}</p>
              </div>
              {manage && <Actions material={material} t={t} onEdit={setEditing} onToggle={toggleHidden}/>}
            </li>)}
            {shown.length === 0 && <li className="px-4 py-6 text-center text-sm text-slate-500">{t("no_match")}</li>}
          </ul>}

    {editing && <MaterialForm material={editing === "new" ? null : editing} directory={directory} t={t} onClose={() => setEditing(null)}
      onSaved={(saved, photoError) => { setEditing(null); setError(photoError); onChanged(saved); }}/>}
    {viewing && <PhotoViewer material={viewing} t={t} onClose={() => setViewing(null)}/>}
  </section>;
}
