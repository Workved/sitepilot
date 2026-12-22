import { useEffect, useRef, useState } from "react";
import { CalendarClock, Camera, CheckCircle2, ChevronDown, ClipboardList, Image as ImageIcon, MapPin, MessageCircle, PackageCheck, Send, ThumbsDown, ThumbsUp, Trash2, XCircle } from "lucide-react";
import { validQuantity } from "./cart";
import { Button, EmptyState, Modal, Pill } from "../../components/ui";
import { cn } from "../../utils/cn";
import { materialsApi } from "../../api/materialsApi";

const STATUS_TONES = { draft: "yellow", sent: "blue", accepted: "violet", declined: "red", partly_delivered: "orange", delivered: "green", cancelled: "gray" };
const inputClass = "h-11 w-full rounded-xl border border-slate-200 bg-white px-3 text-[15px] outline-none focus:border-blue-600 focus:ring-4 focus:ring-blue-600/10";

export function formatDate(iso, language = "en") {
  if (!iso) return "";
  const value = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  return value.toLocaleDateString(language === "hi" ? "hi-IN" : "en-IN", { day: "numeric", month: "short", year: "numeric" });
}

const vendorName = (order, t) => order.vendor?.name || t("no_vendor_yet");

function TaskLine({ order, t }) {
  return order.task ? <p className="flex items-center gap-1.5 text-[13px] text-slate-600"><ClipboardList size={14} className="shrink-0" aria-hidden="true"/>{t("for_task", { code: order.task.code, title: order.task.title })}</p> : null;
}

// A draft made from a task's materials: check it, then send it (or throw it away).
function DraftDetails({ order, t, vendors, today, onChange }) {
  const [form, setForm] = useState(() => ({
    delivery_date: order.delivery_date, vendor_id: order.vendor?.id || "", notes: order.notes || "",
    quantities: Object.fromEntries(order.items.map(item => [item.id, item.quantity])),
  }));
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const set = changes => setForm(current => ({ ...current, ...changes }));
  const quantities = order.items.map(item => form.quantities[item.id]);
  const dirty = form.delivery_date !== order.delivery_date || (form.vendor_id || "") !== (order.vendor?.id || "") || form.notes !== (order.notes || "")
    || order.items.some(item => String(form.quantities[item.id]) !== String(item.quantity));
  const kept = quantities.filter(value => Number(value) > 0).length;
  const problem = !kept ? t("draft_problem_empty") : quantities.some(value => value !== "0" && value !== "" && !validQuantity(value)) || quantities.some(value => value === "") ? t("problem_quantity")
    : !form.vendor_id ? t("draft_problem_vendor") : form.delivery_date < today ? t("draft_problem_date") : "";
  const choices = vendors.filter(vendor => !vendor.blocked || vendor.id === form.vendor_id);

  async function save() {
    const changes = {};
    if (form.delivery_date !== order.delivery_date) changes.delivery_date = form.delivery_date;
    if ((form.vendor_id || "") !== (order.vendor?.id || "")) changes.vendor_id = form.vendor_id || null;
    if (form.notes !== (order.notes || "")) changes.notes = form.notes;
    const items = order.items.filter(item => String(form.quantities[item.id]) !== String(item.quantity)).map(item => ({ item_id: item.id, quantity: form.quantities[item.id] || "0" }));
    if (items.length) changes.items = items;
    return materialsApi.updateDraft(order.id, changes);
  }

  async function run(kind) {
    setBusy(kind);
    setError("");
    try {
      let latest = dirty ? await save() : order;
      if (kind === "send") latest = await materialsApi.sendDraft(order.id);
      if (kind === "discard") latest = await materialsApi.discardDraft(order.id);
      onChange(latest);
      if (kind === "save") setForm(current => ({ ...current, quantities: Object.fromEntries(latest.items.map(item => [item.id, item.quantity])) }));
    } catch (caught) {
      setError(caught?.message || "Couldn't save.");
    } finally {
      setBusy("");
      setConfirmDiscard(false);
    }
  }

  const input = "h-10 w-full rounded-xl border border-slate-200 bg-white px-3 text-sm outline-none focus:border-blue-600 focus:ring-4 focus:ring-blue-600/10";
  return <div className="grid gap-4">
    <p className="rounded-xl bg-amber-50 px-3.5 py-2.5 text-[13px] text-amber-900">{t("draft_hint")}</p>
    <TaskLine order={order} t={t}/>
    <p className="flex items-start gap-1.5 text-[13px] text-slate-500"><MapPin size={14} className="mt-0.5 shrink-0" aria-hidden="true"/>{order.project.site_address}</p>
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="grid gap-1.5 text-sm text-slate-700">{t("vendor")}
        <select value={form.vendor_id} onChange={event => set({ vendor_id: event.target.value })} disabled={!order.can_edit_draft} className={cn(input, !form.vendor_id && "border-rose-300 text-slate-500")}>
          <option value="">{t("pick_vendor")}</option>
          {choices.map(vendor => <option key={vendor.id} value={vendor.id} disabled={vendor.blocked || !vendor.has_contact}>{vendor.name}{vendor.blocked ? ` (${t("vendor_blocked")})` : !vendor.has_contact ? ` (${t("vendor_no_contact")})` : ""}</option>)}
        </select>
      </label>
      <label className="grid gap-1.5 text-sm text-slate-700">{t("delivery_date")}
        <input type="date" min={today} value={form.delivery_date} onChange={event => set({ delivery_date: event.target.value })} disabled={!order.can_edit_draft} className={input}/>
      </label>
    </div>
    <div className="grid gap-1.5">
      <ul className="divide-y divide-line rounded-xl border border-line">
        {order.items.map(item => <li key={item.id} className={cn("flex items-center gap-3 px-3 py-2", Number(form.quantities[item.id]) === 0 && form.quantities[item.id] !== "" && "opacity-50")}>
          <span className="min-w-0 flex-1 text-sm text-slate-950">{item.material_name}{item.specification && <span className="block text-[12px] text-slate-500">{item.specification}</span>}</span>
          <span className="relative w-32 shrink-0">
            <input aria-label={`${t("quantity")} - ${item.material_name}`} inputMode="decimal" value={form.quantities[item.id]} disabled={!order.can_edit_draft}
              onChange={event => set({ quantities: { ...form.quantities, [item.id]: event.target.value.replace(/[^\d.]/g, "") } })}
              className={cn(input, "pr-14 text-right tabular-nums")}/>
            <span aria-hidden="true" className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-[12px] text-slate-500">{item.unit}</span>
          </span>
        </li>)}
      </ul>
      <p className="text-[12px] text-slate-500">{t("draft_zero_hint")}</p>
    </div>
    <label className="grid gap-1.5 text-sm text-slate-700">{t("order_note")}
      <textarea value={form.notes} onChange={event => set({ notes: event.target.value })} maxLength={1000} rows={2} disabled={!order.can_edit_draft} placeholder={t("order_note_placeholder")}
        className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-blue-600 focus:ring-4 focus:ring-blue-600/10"/>
    </label>
    {(problem || error) && <p role="alert" className="text-sm text-rose-700">{error || problem}</p>}
    {order.can_edit_draft && <div className="flex flex-wrap gap-2">
      <Button loading={busy === "send"} disabled={Boolean(problem) || Boolean(busy)} onClick={() => run("send")}><Send size={16}/>{t("send_to_vendor")}</Button>
      {dirty && <Button variant="secondary" loading={busy === "save"} disabled={Boolean(busy) || !kept} onClick={() => run("save")}>{t("save_changes")}</Button>}
      <Button variant="ghost" className="text-rose-700" disabled={Boolean(busy)} onClick={() => setConfirmDiscard(true)}><Trash2 size={16}/>{t("discard_draft")}</Button>
    </div>}
    {confirmDiscard && <Modal className="max-w-md" title={t("discard_title", { code: order.code })} onClose={() => setConfirmDiscard(false)}
      footer={<div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setConfirmDiscard(false)}>{t("cancel")}</Button><Button variant="danger" loading={busy === "discard"} onClick={() => run("discard")}>{t("discard_draft")}</Button></div>}>
      <p className="text-sm text-slate-600">{t("discard_hint")}</p>
    </Modal>}
  </div>;
}

export function StatusPill({ status, t }) {
  return <Pill tone={STATUS_TONES[status] || "gray"} className="whitespace-nowrap normal-case">{t(`status_${status}`)}</Pill>;
}

function DeliveryModal({ order, t, onClose, onSaved }) {
  const [amounts, setAmounts] = useState(() => Object.fromEntries(order.items.map(item => [item.id, item.received_quantity ?? item.quantity])));
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  async function save() {
    setSaving(true);
    setError("");
    try {
      onSaved(await materialsApi.recordDelivery(order.id, order.items.map(item => ({ item_id: item.id, received_quantity: amounts[item.id] === "" ? 0 : amounts[item.id] })), note));
    } catch (caught) {
      setError(caught?.message || "Couldn't save.");
      setSaving(false);
    }
  }
  return <Modal className="max-w-lg" title={t("delivery_title")} subtitle={`${order.code} · ${order.vendor.name}`} onClose={onClose}
    footer={<div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>{t("cancel")}</Button><Button loading={saving} onClick={save}>{t("save")}</Button></div>}>
    <div className="grid gap-3">
      <p className="text-sm text-slate-500">{t("delivery_hint")}</p>
      {order.items.map(item => <label key={item.id} className="grid grid-cols-[minmax(0,1fr)_8rem] items-center gap-3 text-sm">
        <span className="min-w-0"><span className="block text-slate-950">{item.material_name}</span><span className="text-[13px] text-slate-500">{t("ordered")}: {item.quantity} {item.unit}</span></span>
        <span className="relative">
          <input aria-label={`${t("received")} - ${item.material_name}`} inputMode="decimal" value={amounts[item.id]} onChange={event => setAmounts(current => ({ ...current, [item.id]: event.target.value.replace(/[^\d.]/g, "") }))}
            className={cn(inputClass, "pr-12 text-right tabular-nums")}/>
          <span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-[13px] text-slate-500">{item.unit}</span>
        </span>
      </label>)}
      <label className="grid gap-1.5 text-sm text-slate-700">{t("note_optional")}
        <textarea value={note} onChange={event => setNote(event.target.value)} maxLength={1000} className="min-h-20 rounded-xl border border-slate-200 px-3.5 py-2.5 text-[15px] outline-none focus:border-blue-600"/>
      </label>
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    </div>
  </Modal>;
}

function ReasonModal({ title, hint, label, placeholder, confirmLabel, danger, minLength = 0, t, onClose, onConfirm }) {
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  async function confirm() {
    setSaving(true);
    setError("");
    try { await onConfirm(text.trim()); } catch (caught) { setError(caught?.message || "Couldn't save."); setSaving(false); }
  }
  return <Modal className="max-w-md" title={title} onClose={onClose}
    footer={<div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>{t("cancel")}</Button>
      <Button variant={danger ? "danger" : "primary"} loading={saving} disabled={text.trim().length < minLength} onClick={confirm}>{confirmLabel}</Button></div>}>
    <div className="grid gap-3">
      {hint && <p className="text-sm text-slate-500">{hint}</p>}
      <label className="grid gap-1.5 text-sm text-slate-700">{label}
        <textarea autoFocus value={text} onChange={event => setText(event.target.value)} maxLength={1000} placeholder={placeholder} className="min-h-20 rounded-xl border border-slate-200 px-3.5 py-2.5 text-[15px] outline-none focus:border-blue-600"/>
      </label>
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    </div>
  </Modal>;
}

// Everything about one order and what can be done with it. Used inside a
// phone card and in the desktop side panel.
function OrderDetails({ order, t, language, onChange, wide, vendors = [], today = "" }) {
  if (order.status === "draft") return <DraftDetails order={order} t={t} vendors={vendors} today={today} onChange={onChange}/>;
  return <SentOrderDetails order={order} t={t} language={language} onChange={onChange} wide={wide} today={today}/>;
}

// Move a sent order to another day: the vendor gets the change on WhatsApp and accepts again.
function DateModal({ order, t, today, onClose, onSaved }) {
  const [value, setValue] = useState(order.delivery_date);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const problem = !value || value < today ? t("draft_problem_date") : value === order.delivery_date ? t("date_same") : "";
  async function save() {
    setBusy(true);
    setError("");
    try {
      onSaved(await materialsApi.changeDeliveryDate(order.id, value, reason));
    } catch (caught) {
      setError(caught?.message || "Couldn't save.");
      setBusy(false);
    }
  }
  const input = "h-10 w-full rounded-xl border border-slate-200 bg-white px-3 text-sm outline-none focus:border-blue-600 focus:ring-4 focus:ring-blue-600/10";
  return <Modal className="max-w-md" title={t("change_date_title", { code: order.code })} onClose={onClose}
    footer={<div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>{t("cancel")}</Button><Button loading={busy} disabled={Boolean(problem)} onClick={save}>{t("change_date_save")}</Button></div>}>
    <div className="grid gap-3">
      <p className="text-sm text-slate-600">{t("change_date_hint")}</p>
      <label className="grid gap-1.5 text-sm text-slate-700">{t("delivery_date")}
        <input type="date" min={today} value={value} onChange={event => setValue(event.target.value)} className={input}/>
      </label>
      <label className="grid gap-1.5 text-sm text-slate-700">{t("note_optional")}
        <input value={reason} maxLength={300} onChange={event => setReason(event.target.value)} placeholder={t("change_date_placeholder")} className={input}/>
      </label>
      {(problem && value !== order.delivery_date || error) && <p role="alert" className="text-sm text-rose-700">{error || problem}</p>}
    </div>
  </Modal>;
}

function SentOrderDetails({ order, t, language, onChange, wide, today }) {
  const [dialog, setDialog] = useState(null); // delivery | cancel | accepted | declined
  const [error, setError] = useState("");
  const [uploading, setUploading] = useState(false);
  const fileInput = useRef(null);
  const actions = order.can_record_delivery || order.can_record_response || order.can_cancel || order.can_attach || order.can_change_date;
  const anyReceived = order.items.some(item => item.received_quantity !== null);

  async function upload(files) {
    setUploading(true);
    setError("");
    let latest = order;
    try {
      for (const file of files) latest = await materialsApi.addFile(order.id, file);
      onChange(latest);
    } catch (caught) {
      setError(caught?.message || "The photo couldn't be added.");
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  async function openFile(file) {
    try {
      const { blob } = await materialsApi.downloadFile(order.id, file.id);
      window.open(URL.createObjectURL(blob), "_blank", "noopener");
    } catch (caught) {
      setError(caught?.message || "The photo couldn't be opened.");
    }
  }

  return <div className="grid gap-4">
    <TaskLine order={order} t={t}/>
    <p className="flex items-start gap-1.5 text-[13px] text-slate-500"><MapPin size={14} className="mt-0.5 shrink-0" aria-hidden="true"/>{order.project.site_address}</p>
    <table className="w-full text-sm">
      <thead><tr className="text-left text-[12px] text-slate-500"><th className="pb-1.5 font-normal"> </th><th className="pb-1.5 text-right font-normal">{t("ordered")}</th>{anyReceived && <th className="pb-1.5 text-right font-normal">{t("received")}</th>}</tr></thead>
      <tbody className="divide-y divide-line border-t border-line">{order.items.map(item => <tr key={item.id}>
        <td className="py-2.5 pr-2 text-slate-950">{item.material_name}{item.specification && <span className="block text-[12px] text-slate-500">{item.specification}</span>}{item.note && <span className="block text-[12px] text-slate-500">{item.note}</span>}</td>
        <td className="whitespace-nowrap py-2.5 text-right tabular-nums text-slate-800">{item.quantity} {item.unit}</td>
        {anyReceived && <td className={cn("whitespace-nowrap py-2.5 pl-3 text-right tabular-nums", item.received_quantity !== null && Number(item.received_quantity) < Number(item.quantity) ? "text-orange-700" : "text-slate-800")}>{item.received_quantity ?? "—"}</td>}
      </tr>)}</tbody>
    </table>
    <dl className="grid gap-1.5 text-[13px]">
      {order.notes && <div><dt className="inline text-slate-500">{t("order_notes")}: </dt><dd className="inline text-slate-800">{order.notes}</dd></div>}
      {order.placed_by_name && <div className="text-slate-500">{t("placed_by", { name: order.placed_by_name })} · {formatDate(order.placed_at, language)}</div>}
      {order.response_channel === "whatsapp" && <div className="flex items-center gap-1 text-emerald-700"><MessageCircle size={13} aria-hidden="true"/>{t("accepted_on_whatsapp")}</div>}
      {order.delivery_reply === "confirmed" && <div className="flex items-center gap-1 text-emerald-700"><CheckCircle2 size={13} aria-hidden="true"/>{t("delivery_confirmed")}</div>}
      {order.delivery_reply === "delayed" && <div className="flex items-center gap-1 text-rose-700"><CalendarClock size={13} aria-hidden="true"/>{t("delivery_delayed")}</div>}
      {order.response_note && <div><dt className="inline text-slate-500">{t("vendor_note")}: </dt><dd className="inline text-slate-800">{order.response_note}</dd></div>}
      {order.delivery_note && <div><dt className="inline text-slate-500">{t("delivery_note")}: </dt><dd className="inline text-slate-800">{order.delivery_note}</dd></div>}
      {order.cancel_reason && <div><dt className="inline text-slate-500">{t("cancel_reason")}: </dt><dd className="inline text-slate-800">{order.cancel_reason}</dd></div>}
    </dl>
    {order.files.length > 0 && <div className="flex flex-wrap gap-1.5" aria-label={t("photos")}>
      {order.files.map(file => <button key={file.id} type="button" onClick={() => openFile(file)} className="flex h-9 items-center gap-1.5 rounded-lg bg-slate-100 px-2.5 text-[13px] text-slate-700 hover:bg-slate-200"><ImageIcon size={14} aria-hidden="true"/>{file.filename}</button>)}
    </div>}
    {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    {actions && <div className={cn("grid gap-2", wide ? "grid-cols-2" : "sm:flex sm:flex-wrap")}>
      {order.can_record_delivery && <Button className={cn(wide && "col-span-2")} onClick={() => setDialog("delivery")}><PackageCheck size={17}/>{t("mark_delivered")}</Button>}
      {order.can_record_response && <Button variant="secondary" onClick={() => setDialog("accepted")}><ThumbsUp size={16}/>{t("vendor_accepted")}</Button>}
      {order.can_record_response && <Button variant="secondary" onClick={() => setDialog("declined")}><ThumbsDown size={16}/>{t("vendor_declined")}</Button>}
      {order.can_attach && <>
        <input ref={fileInput} type="file" accept="image/*,application/pdf" capture="environment" multiple className="sr-only" tabIndex={-1} aria-label={t("add_photo")} onChange={event => event.target.files?.length && upload([...event.target.files])}/>
        <Button variant="secondary" loading={uploading} onClick={() => fileInput.current?.click()}><Camera size={16}/>{t("add_photo")}</Button>
      </>}
      {order.can_change_date && <Button variant="secondary" onClick={() => setDialog("date")}><CalendarClock size={16}/>{t("change_date")}</Button>}
      {order.can_cancel && <Button variant="ghost" className="text-rose-700" onClick={() => setDialog("cancel")}><XCircle size={16}/>{t("cancel_order")}</Button>}
    </div>}
    {dialog === "date" && <DateModal order={order} t={t} today={today} onClose={() => setDialog(null)} onSaved={updated => { setDialog(null); onChange(updated); }}/>}
    {dialog === "delivery" && <DeliveryModal order={order} t={t} onClose={() => setDialog(null)} onSaved={updated => { setDialog(null); onChange(updated); }}/>}
    {dialog === "cancel" && <ReasonModal title={t("cancel_title", { code: order.code })} hint={t("cancel_hint")} label={t("reason")} placeholder={t("reason_placeholder")} confirmLabel={t("cancel_order")} danger minLength={4} t={t}
      onClose={() => setDialog(null)} onConfirm={async reason => { const updated = await materialsApi.cancelOrder(order.id, reason); setDialog(null); onChange(updated); }}/>}
    {(dialog === "accepted" || dialog === "declined") && <ReasonModal title={t("response_title")} hint={t("response_hint")} label={t("note_optional")} confirmLabel={t(dialog === "accepted" ? "vendor_accepted" : "vendor_declined")} danger={dialog === "declined"} t={t}
      onClose={() => setDialog(null)} onConfirm={async note => { const updated = await materialsApi.recordResponse(order.id, dialog, note); setDialog(null); onChange(updated); }}/>}
  </div>;
}

const itemsCount = (order, t) => order.items.length === 1 ? t("items_count_one") : t("items_count", { count: order.items.length });

function OrderCard({ order, t, language, onChange, vendors, today }) {
  const [open, setOpen] = useState(false);
  return <li className="rounded-2xl border border-line bg-white">
    <button type="button" aria-expanded={open} onClick={() => setOpen(value => !value)} className="flex w-full items-start gap-3 p-4 text-left">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2"><strong className="text-[15px] font-medium text-slate-950">{order.code}</strong><StatusPill status={order.status} t={t}/></div>
        <p className={cn("mt-1 truncate text-sm", order.vendor?.name ? "text-slate-800" : "text-rose-700")}>{vendorName(order, t)}</p>
        <p className="truncate text-[13px] text-slate-500">{order.project.name} · {t("deliver_on", { date: formatDate(order.delivery_date, language) })} · {itemsCount(order, t)}</p>
      </div>
      <ChevronDown size={18} className={cn("mt-1 shrink-0 text-slate-400 transition", open && "rotate-180")} aria-hidden="true"/>
    </button>
    {open && <div className="border-t border-line p-4"><OrderDetails order={order} t={t} language={language} onChange={onChange} vendors={vendors} today={today}/></div>}
  </li>;
}

function OrdersTable({ orders, selectedId, onSelect, t, language }) {
  return <div className="overflow-hidden rounded-2xl border border-line bg-white">
    <table className="w-full text-sm">
      <thead className="border-b border-line bg-slate-50/70 text-left text-[12px] uppercase tracking-[0.04em] text-slate-500">
        <tr>
          <th className="px-4 py-3 font-medium">{t("col_order")}</th>
          <th className="px-3 py-3 font-medium">{t("col_vendor")}</th>
          <th className="px-3 py-3 font-medium">{t("col_project")}</th>
          <th className="px-3 py-3 font-medium">{t("col_delivery")}</th>
          <th className="px-3 py-3 text-right font-medium">{t("col_items")}</th>
          <th className="px-4 py-3 font-medium">{t("col_status")}</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-line">
        {orders.map(order => {
          const selected = order.id === selectedId;
          return <tr key={order.id} onClick={() => onSelect(order.id)} aria-selected={selected} className={cn("cursor-pointer", selected ? "bg-blue-50/60" : "hover:bg-slate-50")}>
            <td className={cn("border-l-2 px-4 py-3", selected ? "border-blue-600" : "border-transparent")}>
              <button type="button" onClick={event => { event.stopPropagation(); onSelect(order.id); }} className="font-medium text-slate-950 outline-none focus-visible:underline">{order.code}</button>
            </td>
            <td className={cn("max-w-[200px] truncate px-3 py-3", order.vendor?.name ? "text-slate-800" : "text-rose-700")}>{vendorName(order, t)}</td>
            <td className="max-w-[200px] truncate px-3 py-3 text-slate-600">{order.project.name}</td>
            <td className="whitespace-nowrap px-3 py-3 tabular-nums text-slate-700">{formatDate(order.delivery_date, language)}</td>
            <td className="px-3 py-3 text-right tabular-nums text-slate-700">{order.items.length}</td>
            <td className="px-4 py-3"><StatusPill status={order.status} t={t}/></td>
          </tr>;
        })}
      </tbody>
    </table>
  </div>;
}

export function OrdersList({ t, language, projects, refreshKey, desktop = false, vendors = [], today = "" }) {
  const [filter, setFilter] = useState("open");
  const [draftCount, setDraftCount] = useState(0);
  const [projectId, setProjectId] = useState("");
  const [state, setState] = useState({ loading: true, error: "", orders: [] });
  const [selectedId, setSelectedId] = useState("");

  useEffect(() => {
    let alive = true;
    setState(current => ({ ...current, loading: true, error: "" }));
    materialsApi.orders({ status: filter === "all" ? "" : filter, project_id: projectId })
      .then(data => {
        if (!alive) return;
        setState({ loading: false, error: "", orders: data.orders || [] });
        setDraftCount(data.draft_count || 0);
      })
      .catch(error => alive && setState({ loading: false, error: error?.message || "Orders couldn't be loaded.", orders: [] }));
    return () => { alive = false; };
  }, [filter, projectId, refreshKey]);

  // A draft that is sent or discarded leaves the Drafts list.
  const replace = updated => {
    const before = state.orders.find(order => order.id === updated.id);
    if (before?.status === "draft" && updated.status !== "draft") setDraftCount(count => Math.max(0, count - 1));
    setState(current => ({
      ...current,
      orders: filter === "drafts" && updated.status !== "draft"
        ? current.orders.filter(order => order.id !== updated.id)
        : current.orders.map(order => order.id === updated.id ? updated : order),
    }));
  };
  const selected = state.orders.find(order => order.id === selectedId) || (desktop ? state.orders[0] : null);

  const toolbar = <div className="flex flex-wrap items-center gap-2">
    <div role="group" aria-label={t("tab_orders")} className="flex gap-0.5 rounded-[10px] bg-slate-100 p-[3px]">
      {[["drafts", t("filter_drafts")], ["open", t("filter_open")], ["all", t("filter_all")]].filter(([value]) => value !== "drafts" || draftCount > 0 || filter === "drafts").map(([value, label]) => <button key={value} type="button" aria-pressed={filter === value} onClick={() => setFilter(value)}
        className={cn("flex h-9 items-center gap-1.5 rounded-lg px-3.5 text-[13px]", filter === value ? "bg-white text-slate-950 shadow-[0_1px_3px_rgba(21,23,26,.12)]" : "text-slate-500")}>
        {label}{value === "drafts" && draftCount > 0 && <span className="grid min-w-5 place-items-center rounded-full bg-amber-400 px-1.5 text-[11px] font-medium text-amber-950">{draftCount}</span>}
      </button>)}
    </div>
    {projects.length > 1 && <select aria-label={t("project")} value={projectId} onChange={event => setProjectId(event.target.value)} className="h-10 max-w-[240px] rounded-lg border border-slate-200 bg-white px-2.5 text-sm">
      <option value="">{t("all_projects")}</option>{projects.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}
    </select>}
  </div>;

  const body = state.loading ? <p className="p-6 text-center text-sm text-slate-500">…</p>
    : state.error ? <p role="alert" className="rounded-2xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">{state.error}</p>
    : state.orders.length === 0 ? <EmptyState icon={<CheckCircle2 size={20} aria-hidden="true"/>} title={t("no_orders")} description={t("no_orders_hint")}/>
    : null;

  if (desktop) {
    return <section className="grid gap-4" aria-label={t("tab_orders")}>
      {toolbar}
      {body || <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_380px] xl:grid-cols-[minmax(0,1fr)_420px]">
        <OrdersTable orders={state.orders} selectedId={selected?.id} onSelect={setSelectedId} t={t} language={language}/>
        <aside className="sticky top-[96px] max-h-[calc(100vh-120px)] overflow-y-auto rounded-2xl border border-line bg-white shadow-[0_10px_30px_rgba(21,23,26,.05)]" aria-label={selected ? selected.code : t("tab_orders")}>
          {selected ? <>
            <header className="border-b border-line px-5 py-4">
              <div className="flex flex-wrap items-center gap-2"><h2 className="text-lg font-medium text-slate-950">{selected.code}</h2><StatusPill status={selected.status} t={t}/></div>
              <p className={cn("mt-0.5 text-sm", selected.vendor?.name ? "text-slate-800" : "text-rose-700")}>{vendorName(selected, t)}</p>
              <p className="text-[13px] text-slate-500">{selected.project.name} · {t("deliver_on", { date: formatDate(selected.delivery_date, language) })} · {itemsCount(selected, t)}</p>
            </header>
            <div className="px-5 py-4"><OrderDetails key={selected.id} wide order={selected} t={t} language={language} onChange={replace} vendors={vendors} today={today}/></div>
          </> : <p className="p-8 text-center text-sm text-slate-500">{t("pick_an_order")}</p>}
        </aside>
      </div>}
    </section>;
  }

  return <section className="grid gap-3" aria-label={t("tab_orders")}>
    {toolbar}
    {body || <ul className="grid gap-2">{state.orders.map(order => <OrderCard key={order.id} order={order} t={t} language={language} onChange={replace} vendors={vendors} today={today}/>)}</ul>}
  </section>;
}
