import { Fragment, useMemo, useState } from "react";
import { AlertTriangle, ArrowLeft, Check, CheckCircle2, MapPin, Minus, Plus, Search, ShoppingCart, Trash2 } from "lucide-react";
import { Button, EmptyState } from "../../components/ui";
import { cn } from "../../utils/cn";
import { materialsApi } from "../../api/materialsApi";
import { formatDate } from "./OrdersList";
import { MaterialThumb, PhotoViewer } from "./MaterialPhotos";
import { CategoryPicker, Limited, Section } from "./Categories";
import { cartProblem, categoryAndBelow, categoryCounts, categoryIndex, categoryLabel, groupByVendor, lineKey, lineName, matchesSearch, orderableVendor, sectionsFor, specWithoutSizes, suggestedVendorId, tooSoon, validQuantity, vendorChoices } from "./cart";

const controlClass = "h-11 w-full rounded-xl border border-slate-200 bg-white px-3 text-[15px] text-slate-950 outline-none focus:border-blue-600 focus:ring-4 focus:ring-blue-600/10";
const compactClass = "h-10 text-sm";

function VendorSelect({ material, vendors, value, onChange, t, label, compact }) {
  const choices = vendorChoices(material, vendors);
  return <select aria-label={label} value={value} onChange={event => onChange(event.target.value)} className={cn(controlClass, compact && compactClass, !value && "text-slate-500")}>
    <option value="">{t("pick_vendor")}</option>
    {choices.map(vendor => {
      const why = vendor.blocked ? t("vendor_blocked") : !vendor.has_contact ? t("vendor_no_contact") : vendor.usual ? t("usual_vendor") : "";
      return <option key={vendor.id} value={vendor.id} disabled={!orderableVendor(vendor)}>{vendor.name}{why ? ` (${why})` : ""}</option>;
    })}
  </select>;
}

function QuantityInput({ value, unit, onChange, label, compact }) {
  const step = delta => {
    const next = Math.max(0, (Number(value) || 0) + delta);
    onChange(next ? String(next) : "");
  };
  const stepClass = cn("grid shrink-0 place-items-center rounded-xl border border-slate-200 bg-white text-slate-700 hover:bg-slate-50 active:bg-slate-100", compact ? "size-10" : "size-11");
  // Desktop: just the box - people type the number, and the panel is narrow.
  if (compact) {
    return <span className="relative block min-w-0">
      <input aria-label={label} inputMode="decimal" value={value} onChange={event => onChange(event.target.value.replace(/[^\d.]/g, ""))} placeholder="0"
        className={cn(controlClass, compactClass, "pl-3 pr-14 text-right font-medium tabular-nums", value !== "" && !validQuantity(value) && "border-rose-300")}/>
      <span aria-hidden="true" className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-[13px] text-slate-500">{unit}</span>
    </span>;
  }
  return <div className="flex items-center gap-1.5">
    <button type="button" aria-label={`${label} −1`} onClick={() => step(-1)} className={stepClass}><Minus size={compact ? 16 : 18}/></button>
    <span className="relative min-w-0 flex-1">
      <input aria-label={label} inputMode="decimal" value={value} onChange={event => onChange(event.target.value.replace(/[^\d.]/g, ""))} placeholder="0"
        className={cn(controlClass, compact && compactClass, "pr-14 text-center font-medium tabular-nums", !compact && "text-base", value !== "" && !validQuantity(value) && "border-rose-300")}/>
      <span aria-hidden="true" className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-[13px] text-slate-500">{unit}</span>
    </span>
    <button type="button" aria-label={`${label} +1`} onClick={() => step(1)} className={stepClass}><Plus size={compact ? 16 : 18}/></button>
  </div>;
}

function LeadWarning({ material, t }) {
  return <p className="mt-1 flex items-center gap-1 text-[13px] text-orange-700"><AlertTriangle size={13} className="shrink-0" aria-hidden="true"/>{t(material.lead_time_days === 1 ? "lead_time_warning_one" : "lead_time_warning", { days: material.lead_time_days })}</p>;
}

function meta(material) {
  return [specWithoutSizes(material), material.unit].filter(Boolean).join(" · ");
}

// The sizes a material comes in; tapping one puts that size in the order
// (or takes it out).
function SizeChips({ material, lines, onToggle, t, compact }) {
  const chosen = new Set(lines.map(line => (line.variant || "").toLowerCase()));
  return <div className="flex flex-wrap gap-1.5" role="group" aria-label={`${t("sizes")} - ${material.name}`}>
      {material.variants.map(size => {
        const on = chosen.has(size.toLowerCase());
        return <button key={size} type="button" aria-pressed={on} onClick={() => onToggle(material, size)} aria-label={t("size_of", { size, name: material.name })}
          className={cn("flex items-center gap-1 rounded-lg px-2.5 tabular-nums transition", compact ? "h-8 text-[13px]" : "h-10 text-sm",
            on ? "bg-slate-950 text-white" : "bg-white text-slate-800 ring-1 ring-slate-200 hover:bg-slate-50 hover:ring-slate-300")}>
          {on && <Check size={13} aria-hidden="true"/>}{size}
        </button>;
      })}
  </div>;
}

const hasSizes = material => (material.variants || []).length > 0;

// ---- phone ----------------------------------------------------------------

function MaterialRow({ material, lines, vendors, vendorsById, warn, onAdd, onToggleSize, onChange, onVendor, onRemove, onView, t }) {
  const photos = material.image_ids?.length || 0;
  const thumb = <MaterialThumb material={material} className="size-12 rounded-xl"/>;
  const line = lines[0];
  if (hasSizes(material)) {
    const vendorId = line?.vendorId || "";
    return <li className={cn("rounded-2xl border bg-white p-3.5", line ? "border-slate-950" : "border-line")}>
      <div className="flex items-start gap-3">
        {photos ? <button type="button" onClick={() => onView(material)} aria-label={t("see_photos", { name: material.name })} className="shrink-0">{thumb}</button> : thumb}
        <div className="min-w-0 flex-1">
          <h3 className="text-[15px] text-slate-950">{material.name}</h3>
          <p className="text-[13px] text-slate-500">{meta(material)}</p>
          {warn && <LeadWarning material={material} t={t}/>}
        </div>
      </div>
      <div className="mt-3"><SizeChips material={material} lines={lines} onToggle={onToggleSize} t={t}/></div>
      {line && <div className="mt-3 grid gap-2 border-t border-line pt-3">
        {lines.map(item => <div key={item.key} className="grid grid-cols-[5.5rem_minmax(0,1fr)] items-center gap-2">
          <span className="truncate text-sm text-slate-950">{item.variant}</span>
          <QuantityInput value={item.quantity} unit={material.unit} onChange={quantity => onChange(item.key, { quantity })} label={`${t("quantity")} - ${lineName(material.name, item.variant)}`}/>
        </div>)}
        <VendorSelect material={material} vendors={vendors} value={vendorId} onChange={next => onVendor(material.id, next)} t={t} label={`${t("vendor")} - ${material.name}`}/>
        {vendorId && !orderableVendor(vendorsById[vendorId]) && <p className="text-[13px] text-rose-700">{t("problem_vendor")}</p>}
      </div>}
    </li>;
  }
  return <li className={cn("rounded-2xl border bg-white p-3.5", line ? "border-slate-950" : "border-line")}>
    <div className="flex items-start gap-3">
      {photos ? <button type="button" onClick={() => onView(material)} aria-label={t("see_photos", { name: material.name })} className="shrink-0">{thumb}</button> : thumb}
      <div className="min-w-0 flex-1">
        <h3 className="text-[15px] text-slate-950">{material.name}</h3>
        <p className="text-[13px] text-slate-500">{meta(material)}</p>
        {warn && <LeadWarning material={material} t={t}/>}
      </div>
      {line
        ? <button type="button" onClick={() => onRemove(line.key)} aria-label={`${t("remove")} ${material.name}`} className="grid size-10 shrink-0 place-items-center rounded-xl text-slate-500 hover:bg-rose-50 hover:text-rose-700"><Trash2 size={18}/></button>
        : <Button variant="secondary" onClick={() => onAdd(material)} aria-label={`${t("add")} ${material.name}`}><Plus size={16}/>{t("add")}</Button>}
    </div>
    {line && <div className="mt-3 grid gap-2 sm:grid-cols-2">
      <QuantityInput value={line.quantity} unit={material.unit} onChange={quantity => onChange(line.key, { quantity })} label={`${t("quantity")} - ${material.name}`}/>
      <VendorSelect material={material} vendors={vendors} value={line.vendorId} onChange={vendorId => onVendor(material.id, vendorId)} t={t} label={`${t("vendor")} - ${material.name}`}/>
      {line.vendorId && !orderableVendor(vendorsById[line.vendorId]) && <p className="text-[13px] text-rose-700 sm:col-span-2">{t("problem_vendor")}</p>}
    </div>}
  </li>;
}

// ---- desktop --------------------------------------------------------------

// One row of the desktop catalogue: the material on the left, its sizes in
// the middle (tap to add), and Add / In order on the right. Every row has the
// same shape, so a long list stays even and easy to scan.
function MaterialListRow({ material, lines, warn, onAdd, onToggleSize, onRemove, onView, t }) {
  const photos = material.image_ids?.length || 0;
  const inOrder = lines.length > 0;
  const sized = hasSizes(material);
  const thumb = <MaterialThumb material={material} className="size-10 rounded-lg" iconSize={16}/>;
  return <li className={cn("grid grid-cols-[minmax(0,16rem)_minmax(0,1fr)_7.5rem] items-center gap-4 px-4 py-2.5 xl:grid-cols-[minmax(0,19rem)_minmax(0,1fr)_8rem]",
    inOrder ? "bg-slate-50 shadow-[inset_3px_0_0_#15171a]" : "hover:bg-slate-50/60")}>
    <div className="flex min-w-0 items-center gap-3">
      {photos ? <button type="button" onClick={() => onView(material)} aria-label={t("see_photos", { name: material.name })} className="relative shrink-0 rounded-lg">
        {thumb}{photos > 1 && <span className="absolute -bottom-1 -right-1 rounded bg-slate-950/80 px-1 text-[10px] text-white">{photos}</span>}
      </button> : thumb}
      <div className="min-w-0">
        <h3 className="truncate text-sm text-slate-950" title={material.name}>{material.name}</h3>
        <p className="truncate text-[12px] text-slate-500" title={meta(material)}>{meta(material)}</p>
        {warn && <LeadWarning material={material} t={t}/>}
      </div>
    </div>
    <div className="min-w-0">
      {sized ? <SizeChips compact material={material} lines={lines} onToggle={onToggleSize} t={t}/> : <span className="text-[13px] text-slate-300" aria-hidden="true">—</span>}
    </div>
    <div className="justify-self-end">
      {sized
        ? inOrder && <span className="flex items-center gap-1 rounded-full bg-slate-950 px-2.5 py-1 text-[12px] text-white"><Check size={12} aria-hidden="true"/>{t("in_order_count", { count: lines.length })}</span>
        : inOrder
          ? <Button size="sm" variant="secondary" onClick={() => onRemove(lines[0].key)} aria-label={`${t("remove")} ${material.name}`}><Check size={14}/>{t("in_order")}</Button>
          : <Button size="sm" onClick={() => onAdd(material)} aria-label={`${t("add")} ${material.name}`}><Plus size={15}/>{t("add")}</Button>}
    </div>
  </li>;
}

function CartLine({ line, vendors, vendorsById, onChange, onRemove, t }) {
  const material = line.material;
  const name = lineName(material.name, line.variant);
  return <li className="grid gap-2 py-3">
    <div className="flex items-start gap-2.5">
      <MaterialThumb material={material} className="size-10 rounded-lg" iconSize={15}/>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm text-slate-950">{material.name}{line.variant && <span className="ml-1.5 rounded-md bg-slate-100 px-1.5 py-0.5 text-[12px] text-slate-700">{line.variant}</span>}</p>
        {specWithoutSizes(material) && <p className="truncate text-[12px] text-slate-500">{specWithoutSizes(material)}</p>}
      </div>
      <button type="button" onClick={onRemove} aria-label={`${t("remove")} ${name} - ${t("your_order")}`} className="grid size-8 shrink-0 place-items-center rounded-lg text-slate-400 hover:bg-rose-50 hover:text-rose-700"><Trash2 size={15}/></button>
    </div>
    <div className="grid grid-cols-[8.5rem_minmax(0,1fr)] gap-2">
      <QuantityInput compact value={line.quantity} unit={material.unit} onChange={quantity => onChange({ quantity })} label={`${t("quantity")} - ${name}`}/>
      <VendorSelect compact material={material} vendors={vendors} value={line.vendorId} onChange={vendorId => onChange({ vendorId })} t={t} label={`${t("vendor")} - ${name}`}/>
    </div>
    {line.vendorId && !orderableVendor(vendorsById[line.vendorId]) && <p className="text-[12px] text-rose-700">{t("problem_vendor")}</p>}
  </li>;
}

function Placed({ placed, directory, t, onNew, onSeeOrders, inPanel }) {
  return <section className={cn("grid justify-items-center gap-3 text-center", inPanel ? "px-5 py-10" : "rounded-[20px] border border-line bg-white px-5 py-10")} aria-live="polite">
    <CheckCircle2 size={40} className="text-emerald-600" aria-hidden="true"/>
    <h2 className="text-lg text-slate-950">{placed.length > 1 ? t("placed_title_many", { count: placed.length }) : t("placed_title")}</h2>
    <ul className="grid gap-1 text-sm text-slate-700">{placed.map(order => <li key={order.id}><strong className="font-medium">{order.code}</strong> · {order.vendor.name}</li>)}</ul>
    <p className="max-w-sm text-sm text-slate-500">{directory.whatsapp_enabled ? t("placed_whatsapp") : t("placed_no_whatsapp")}</p>
    <div className="mt-2 flex flex-wrap justify-center gap-2">
      <Button variant="secondary" onClick={onNew}>{t("new_order")}</Button>
      <Button onClick={onSeeOrders}>{t("see_orders")}</Button>
    </div>
  </section>;
}

export function OrderMaterial({ directory, t, language = "en", desktop = false, onPlaced, onSeeOrders, onGoToDirectory }) {
  const projects = directory.order_projects;
  const [projectId, setProjectId] = useState(projects.length === 1 ? projects[0].id : "");
  const [deliveryDate, setDeliveryDate] = useState("");
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [lines, setLines] = useState([]);
  const [notes, setNotes] = useState("");
  const [step, setStep] = useState("pick"); // pick | review | done (review: phone only)
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [placed, setPlaced] = useState([]);
  const [viewing, setViewing] = useState(null);

  const [toggled, setToggled] = useState({}); // section id -> open / closed, once someone taps it

  const materials = useMemo(() => directory.materials.filter(material => material.active), [directory.materials]);
  const materialsById = useMemo(() => Object.fromEntries(directory.materials.map(m => [m.id, m])), [directory.materials]);
  const vendorsById = useMemo(() => Object.fromEntries(directory.vendors.map(v => [v.id, v])), [directory.vendors]);
  const index = useMemo(() => categoryIndex(directory.categories || []), [directory.categories]);
  const counts = useMemo(() => categoryCounts(index, materials), [index, materials]);
  const linesOf = materialId => lines.filter(line => line.materialId === materialId);
  const inCategory = category ? categoryAndBelow(index, category) : null;
  const shown = materials.filter(material => (!inCategory || inCategory.has(material.category_id)) && matchesSearch(material, query, categoryLabel(index, material.category_id)));
  const sections = sectionsFor(index, shown, category);
  // Headings only when there is more than one shelf (the breadcrumb names a single one); a short list stays open.
  const sectioned = sections.length > 1;
  const openByDefault = Boolean(query.trim()) || sections.length <= 6;
  const isOpen = id => toggled[`${category}:${id}`] ?? openByDefault;
  const toggle = id => setToggled(current => ({ ...current, [`${category}:${id}`]: !isOpen(id) }));
  const groups = groupByVendor(lines, materialsById, vendorsById);
  const vendorCount = groups.filter(group => group.vendorId).length;
  const problem = lines.length && !projectId ? "project" : lines.length && !deliveryDate ? "date" : cartProblem(lines, vendorsById);
  const problemText = { project: t("problem_project"), date: t("problem_date"), vendor: t("problem_vendor"), quantity: t("problem_quantity"), duplicate: t("problem_duplicate") }[problem];
  const project = projects.find(item => item.id === projectId);
  const warnFor = material => Boolean(deliveryDate) && tooSoon(material, directory.today, deliveryDate);
  const cartText = lines.length === 1 ? t("cart_summary_one", { vendors: vendorCount }) : t("cart_summary", { items: lines.length, vendors: vendorCount });

  // Another size of a material already in the order goes to the same vendor.
  const add = (material, variant = null) => setLines(current => [...current, {
    key: lineKey(material.id, variant), materialId: material.id, variant, quantity: "", note: "",
    vendorId: current.find(line => line.materialId === material.id)?.vendorId ?? suggestedVendorId(material, vendorsById),
  }]);
  const toggleSize = (material, variant) => {
    const key = lineKey(material.id, variant);
    if (lines.some(line => line.key === key)) setLines(current => current.filter(line => line.key !== key));
    else add(material, variant);
  };
  const change = (key, changes) => setLines(current => current.map(line => line.key === key ? { ...line, ...changes } : line));
  const changeVendor = (materialId, vendorId) => setLines(current => current.map(line => line.materialId === materialId ? { ...line, vendorId } : line));
  const remove = key => setLines(current => current.filter(line => line.key !== key));
  const placeLabel = vendorCount > 1 ? t("place_orders", { count: vendorCount }) : t("place_order");

  async function place() {
    setSaving(true);
    setError("");
    try {
      const result = await materialsApi.placeOrder({
        project_id: projectId, delivery_date: deliveryDate, notes: notes.trim() || null,
        items: lines.map(line => ({ material_id: line.materialId, ...(line.variant ? { variant: line.variant } : {}), vendor_id: line.vendorId, quantity: line.quantity, note: line.note || null })),
      });
      setPlaced(result.orders);
      setStep("done");
      setLines([]);
      setNotes("");
      onPlaced?.(result.orders);
    } catch (caught) {
      setError(caught?.message || "The order couldn't be placed.");
    } finally {
      setSaving(false);
    }
  }

  if (!projects.length) {
    return <EmptyState title={t("no_order_projects")} description=""/>;
  }

  const orderFields = <div className={cn("grid gap-3", !desktop && "rounded-2xl border border-line bg-white p-4 sm:grid-cols-2")}>
    <label className="grid gap-1.5 text-sm text-slate-700">{t("project")}
      <select value={projectId} onChange={event => setProjectId(event.target.value)} className={cn(controlClass, desktop && compactClass, !projectId && "text-slate-500")}>
        <option value="">{t("project")}…</option>
        {projects.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
    </label>
    <label className="grid gap-1.5 text-sm text-slate-700">{t("delivery_date")}
      <input type="date" value={deliveryDate} min={directory.today} onChange={event => setDeliveryDate(event.target.value)} className={cn(controlClass, desktop && compactClass)}/>
    </label>
    {project?.site_address && <p className={cn("flex items-start gap-1.5 text-[13px] text-slate-500", !desktop && "sm:col-span-2")}><MapPin size={14} className="mt-0.5 shrink-0" aria-hidden="true"/>{project.site_address}</p>}
  </div>;

  const filters = <div className={cn("gap-2", desktop ? "flex flex-wrap items-center gap-3" : "grid")}>
    <label className={cn("relative", desktop && "w-full max-w-xs")}>
      <span className="sr-only">{t("search_materials")}</span>
      <Search size={16} className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-500"/>
      <input value={query} onChange={event => setQuery(event.target.value)} placeholder={t("search_materials")} autoComplete="off" className={cn(controlClass, desktop && compactClass, "pl-10")}/>
    </label>
    {sectioned && sections.length > 1 && <div className="ml-auto flex gap-1">
      <button type="button" onClick={() => setToggled(Object.fromEntries(sections.map(section => [`${category}:${section.id}`, true])))} className="h-9 rounded-lg px-2.5 text-[13px] text-slate-600 hover:bg-slate-100 hover:text-slate-950">{t("expand_all")}</button>
      <button type="button" onClick={() => setToggled(Object.fromEntries(sections.map(section => [`${category}:${section.id}`, false])))} className="h-9 rounded-lg px-2.5 text-[13px] text-slate-600 hover:bg-slate-100 hover:text-slate-950">{t("collapse_all")}</button>
    </div>}
  </div>;
  const chips = <CategoryPicker index={index} counts={counts} selected={category} onSelect={setCategory} t={t} desktop={desktop} total={materials.length}/>;

  // The catalogue, shelf by shelf. `render` draws one shelf's materials.
  const shelves = render => sectioned
    ? <div className="grid gap-2">{sections.map((section, at) => <Fragment key={section.id || "other"}>
        {section.group && section.group !== sections[at - 1]?.group && <h2 className={cn("px-1 text-[12px] font-medium uppercase tracking-[0.06em] text-slate-500", at > 0 && "mt-4")}>{section.group}</h2>}
        <Section section={section} t={t} open={isOpen(section.id)} onToggle={() => toggle(section.id)}
          inOrder={lines.filter(line => section.materials.some(material => material.id === line.materialId)).length}>
          <Limited key={`${category}|${query}`} items={section.materials} t={t}>{(visible, more) => render(visible, more)}</Limited>
        </Section>
      </Fragment>)}</div>
    : <Limited key={`${category}|${query}`} items={shown} t={t}>{(visible, more) => render(visible, more)}</Limited>;
  const anySizes = shown.some(hasSizes);

  const noMaterials = <EmptyState title={t("no_materials")} description={t("no_materials_hint")} action={<Button variant="secondary" onClick={onGoToDirectory}>{t("tab_directory")}</Button>}/>;
  const notListed = <button type="button" onClick={onGoToDirectory} className="text-[13px] text-slate-500 underline underline-offset-2 hover:text-slate-800">{t("not_listed")}</button>;
  const viewer = viewing && <PhotoViewer material={viewing} t={t} onClose={() => setViewing(null)}/>;

  // ---- desktop: catalogue on the left, the order on the right ------------
  if (desktop) {
    const cartLines = lines.map(line => ({ ...line, material: materialsById[line.materialId] })).filter(line => line.material);
    return <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_360px] xl:grid-cols-[minmax(0,1fr)_400px]">
      <section className="grid min-w-0 gap-4" aria-label={t("tab_order")}>
        {filters}
        {chips}
        {materials.length === 0 ? noMaterials : <>
          {shown.length > 0 && <div className="grid grid-cols-[minmax(0,16rem)_minmax(0,1fr)_7.5rem] gap-4 px-4 text-[12px] uppercase tracking-[0.04em] text-slate-500 xl:grid-cols-[minmax(0,19rem)_minmax(0,1fr)_8rem]" aria-hidden="true">
            <span>{t("col_material")}</span><span>{anySizes ? t("col_sizes") : ""}</span><span/>
          </div>}
          {shelves((list, more) => <div className="overflow-hidden rounded-2xl border border-line bg-white">
            <ul className="divide-y divide-line" aria-label={t("title")}>
              {list.map(material => <MaterialListRow key={material.id} material={material} lines={linesOf(material.id)} warn={warnFor(material)} t={t}
                onAdd={add} onToggleSize={toggleSize} onRemove={remove} onView={setViewing}/>)}
            </ul>
            {more && <div className="border-t border-line">{more}</div>}
          </div>)}
          {shown.length === 0 && <p className="py-10 text-center text-sm text-slate-500">{t("no_match")}</p>}
          <div className="text-center">{notListed}</div>
        </>}
      </section>

      <aside className="sticky top-[96px] flex max-h-[calc(100vh-190px)] flex-col overflow-hidden rounded-2xl border border-line bg-white shadow-[0_10px_30px_rgba(21,23,26,.05)]" aria-label={t("your_order")}>
        {step === "done"
          ? <Placed inPanel placed={placed} directory={directory} t={t} onNew={() => setStep("pick")} onSeeOrders={onSeeOrders}/>
          : <>
            <header className="flex items-center gap-2 border-b border-line px-5 py-4">
              <ShoppingCart size={18} className="text-slate-700" aria-hidden="true"/>
              <h2 className="text-base text-slate-950">{t("your_order")}</h2>
              {lines.length > 0 && <span className="ml-auto text-[13px] text-slate-500">{cartText}</span>}
            </header>
            <div className="min-h-0 flex-1 overflow-y-auto px-5">
              <div className="border-b border-line py-4">{orderFields}</div>
              {cartLines.length === 0
                ? <p className="py-10 text-center text-sm text-slate-500">{t("cart_empty")}</p>
                : <ul className="divide-y divide-line">{cartLines.map(line => <CartLine key={line.key} line={line} vendors={directory.vendors} vendorsById={vendorsById} t={t}
                    onChange={changes => change(line.key, changes)} onRemove={() => remove(line.key)}/>)}</ul>}
              {cartLines.length > 0 && <label className="grid gap-1.5 border-t border-line py-4 text-sm text-slate-700">{t("order_note")}
                <textarea value={notes} onChange={event => setNotes(event.target.value)} maxLength={1000} rows={2} placeholder={t("order_note_placeholder")}
                  className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-blue-600 focus:ring-4 focus:ring-blue-600/10"/>
              </label>}
            </div>
            {cartLines.length > 0 && <footer className="grid gap-2 border-t border-line bg-slate-50/70 px-5 py-4">
              {vendorCount > 0 && <p className="text-[13px] text-slate-500">{vendorCount > 1 ? t("becomes_orders", { count: vendorCount }) : t("becomes_order")}{directory.whatsapp_enabled ? "" : ` ${t("review_hint_off")}`}</p>}
              {problemText && <p role="alert" className="text-[13px] text-rose-700">{problemText}</p>}
              {error && <p role="alert" className="text-[13px] text-rose-700">{error}</p>}
              <Button size="lg" loading={saving} disabled={Boolean(problem)} onClick={place} className="w-full">{placeLabel}</Button>
            </footer>}
          </>}
      </aside>
      {viewer}
    </div>;
  }

  // ---- phone: pick, then review -------------------------------------------
  if (step === "done") {
    return <Placed placed={placed} directory={directory} t={t} onNew={() => setStep("pick")} onSeeOrders={onSeeOrders}/>;
  }

  if (step === "review") {
    return <section className="grid gap-4" aria-label={t("review_title")}>
      <button type="button" onClick={() => setStep("pick")} className="flex w-fit items-center gap-1.5 text-sm text-slate-600 hover:text-slate-950"><ArrowLeft size={16}/>{t("back")}</button>
      <div>
        <h2 className="text-lg text-slate-950">{t("review_title")}</h2>
        {project && deliveryDate && <p className="mt-0.5 text-sm text-slate-500">{project.name} · {t("deliver_on", { date: formatDate(deliveryDate, language) })}</p>}
        <p className="mt-1 text-sm text-slate-500">{directory.whatsapp_enabled ? t("review_hint") : t("review_hint_off")}</p>
      </div>
      {groups.map(group => <article key={group.vendorId || "none"} className="rounded-2xl border border-line bg-white">
        <header className="border-b border-line px-4 py-3 text-[15px] text-slate-950">{group.vendor?.name || <span className="text-rose-700">{t("no_vendor_yet")}</span>}</header>
        <ul className="divide-y divide-line">{group.lines.map(line => <li key={line.key} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm">
          <span className="min-w-0 text-slate-800">{lineName(line.material?.name, line.variant)}{line.material && specWithoutSizes(line.material) ? <span className="text-slate-500"> · {specWithoutSizes(line.material)}</span> : null}</span>
          <span className="shrink-0 tabular-nums text-slate-950">{line.quantity || 0} {line.material?.unit}</span>
        </li>)}</ul>
      </article>)}
      <label className="grid gap-1.5 text-sm text-slate-700">{t("order_note")}
        <textarea value={notes} onChange={event => setNotes(event.target.value)} maxLength={1000} placeholder={t("order_note_placeholder")}
          className="min-h-20 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-[15px] outline-none focus:border-blue-600"/>
      </label>
      {problemText && <p role="alert" className="text-sm text-rose-700">{problemText}</p>}
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
      <Button size="lg" loading={saving} disabled={Boolean(problem)} onClick={place} className="w-full">{placeLabel}</Button>
    </section>;
  }

  return <section className="grid gap-4" aria-label={t("tab_order")}>
    {orderFields}
    {filters}
    {chips}
    {materials.length === 0
      ? noMaterials
      : <>
        {anySizes && <p className="-mb-1 px-1 text-[13px] text-slate-500">{t("pick_size")}</p>}
        {shelves((list, more) => <><ul className="grid gap-2" aria-label={t("title")}>
          {list.map(material => <MaterialRow key={material.id} material={material} lines={linesOf(material.id)} vendors={directory.vendors} vendorsById={vendorsById}
            warn={warnFor(material)} onAdd={add} onToggleSize={toggleSize} onChange={change} onVendor={changeVendor} onRemove={remove} onView={setViewing} t={t}/>)}
        </ul>{more && <div className="overflow-hidden rounded-2xl border border-line bg-white">{more}</div>}</>)}
        {shown.length === 0 && <p className="py-6 text-center text-sm text-slate-500">{t("no_match")}</p>}
        <p className="py-2 text-center">{notListed}</p>
      </>}

    {/* Sits above the phone's bottom navigation bar (AppLayout), which is fixed below lg. */}
    {lines.length > 0 && <div className="sticky bottom-[calc(5.5rem+env(safe-area-inset-bottom))] z-20 rounded-2xl border border-line bg-white/95 p-3 shadow-[0_10px_30px_rgba(21,23,26,.12)] backdrop-blur">
      <div className="flex items-center gap-3">
        <ShoppingCart size={20} className="shrink-0 text-slate-700" aria-hidden="true"/>
        <div className="min-w-0 flex-1">
          <p className="text-[15px] text-slate-950">{t("cart")}</p>
          <p className="text-[13px] text-slate-500">{cartText}</p>
        </div>
        <Button size="lg" onClick={() => setStep("review")}>{t("review")}</Button>
      </div>
    </div>}
    {viewer}
  </section>;
}
