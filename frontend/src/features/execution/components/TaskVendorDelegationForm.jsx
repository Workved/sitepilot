import { Pencil, Plus, Truck, UserMinus, UserRound } from "lucide-react";
import { useEffect, useState } from "react";
import { vendorAssignmentApi } from "../../../api/vendorAssignmentApi";
import { Button, Field, Pill, Select, Textarea } from "../../../components/ui";
import { ContactLinks, PEOPLE_MANAGER_ROLES } from "../../projects/components/VendorProjectPeople";
import { VendorAcknowledgementForm } from "./VendorAcknowledgementForm";

// A vendor's people as options for a task's point person: those assigned
// to this project first (with their trades), matching the task's phase
// first of all; the primary contact is marked.
export function pointPersonOptions(contacts = [], taskPhase = "") {
  const phase = (taskPhase || "").trim().toLowerCase();
  const rank = contact => {
    const names = (contact.attachments || []).map(a => (a.category_name || "").toLowerCase());
    if (phase && names.includes(phase)) return 0;
    if ((contact.attachments || []).length) return 1;
    return 2;
  };
  return [...contacts].sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name)).map(contact => {
    const trades = (contact.attachments || []).map(a => a.category_name || "All work");
    const parts = [contact.name, contact.designation, contact.is_primary ? "primary" : null].filter(Boolean);
    return { id: contact.id, label: `${parts.join(" · ")}${trades.length ? ` - on this project (${trades.join(", ")})` : ""}` };
  });
}

// Shows a task's point person (with call/WhatsApp) and lets an Admin, or a
// PM/Supervisor, change it. Messages go to this person and the primary contact.
function PointPerson({ projectId, task, assignment, contacts, canChange, onChanged }) {
  const [editing, setEditing] = useState(false);
  const [contactId, setContactId] = useState(assignment.contact_id || "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function save() {
    setSaving(true);
    setError("");
    try {
      await vendorAssignmentApi.setTaskPointPerson(projectId, task.id, assignment.id, contactId || null);
      setEditing(false);
      await onChanged();
    } catch (caught) {
      setError(caught?.message || "The point person could not be changed.");
    } finally {
      setSaving(false);
    }
  }

  if (editing) {
    return <div className="mt-2 grid gap-2 rounded-lg border border-blue-200 bg-blue-50/60 p-2">
      <Select aria-label="Point person" value={contactId} onChange={event => setContactId(event.target.value)}>
        <option value="">Primary contact only</option>
        {pointPersonOptions(contacts, task.phase).map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
      </Select>
      {error && <p className="text-xs font-bold text-rose-700">{error}</p>}
      <div className="flex gap-2">
        <Button size="sm" loading={saving} onClick={save}>Save</Button>
        <Button size="sm" variant="secondary" disabled={saving} onClick={() => { setEditing(false); setContactId(assignment.contact_id || ""); setError(""); }}>Cancel</Button>
      </div>
    </div>;
  }

  return <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
    <span className="flex items-center gap-1 font-bold text-slate-500"><UserRound size={12}/> Point person:</span>
    {assignment.contact_id
      ? <><strong className="text-slate-900">{assignment.contact_name}</strong><ContactLinks name={assignment.contact_name} phone={assignment.contact_phone} whatsapp={assignment.contact_whatsapp}/></>
      : <span className="text-slate-500">primary contact</span>}
    {canChange && !assignment.ends_at && <button type="button" onClick={() => setEditing(true)} className="inline-flex items-center gap-1 font-bold text-blue-700 hover:underline"><Pencil size={11}/> Change</button>}
  </div>;
}

const STATUS_TONE = { pending_ack: "orange", acknowledged: "green", declined: "red" };
const STATUS_LABEL = { pending_ack: "waiting for reply", acknowledged: "accepted", declined: "declined" };

// Unassign a vendor from this one task (soft removal - ends_at on the
// TaskVendorAssignment). The vendor stays mapped to the project.
function UnassignVendorControl({ projectId, task, assignment, onChanged }) {
  const [confirming, setConfirming] = useState(false);
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  async function unassign() {
    setSubmitting(true);
    setError("");
    try {
      await vendorAssignmentApi.unassignTask(projectId, task.id, assignment.id, { reason: reason.trim() });
      setConfirming(false);
      setReason("");
      await onChanged();
    } catch (caught) {
      setError(caught?.message || "This vendor could not be unassigned from the task.");
    } finally {
      setSubmitting(false);
    }
  }

  if (!confirming) {
    return <button type="button" className="inline-flex items-center gap-1 text-xs font-bold text-rose-700 hover:underline" onClick={() => setConfirming(true)}><UserMinus size={12}/> Unassign</button>;
  }

  return <div className="mt-2 rounded-lg border border-rose-200 bg-rose-50/60 p-2">
    <Textarea className="min-h-14" value={reason} onChange={event => setReason(event.target.value)} placeholder="Reason for unassigning (required)"/>
    {error && <p className="mt-1 text-xs font-bold text-rose-700">{error}</p>}
    <div className="mt-2 flex gap-2">
      <Button size="sm" variant="danger" loading={submitting} disabled={reason.trim().length < 4} onClick={unassign}>Confirm</Button>
      <Button size="sm" variant="secondary" disabled={submitting} onClick={() => { setConfirming(false); setReason(""); setError(""); }}>Cancel</Button>
    </div>
  </div>;
}

// Does this vendor do the task's trade? Task phases are matched against a
// vendor's trades (capability categories), as the server does. A task with
// no phase, or a list without trade data, takes any vendor.
export function vendorFitsTask(vendor, task) {
  const phase = (task?.phase || "").trim().toLowerCase();
  if (!phase || !Array.isArray(vendor.capability_categories)) return true;
  return vendor.capability_categories.some(name => name.toLowerCase() === phase);
}

const isAdmin = user => ["admin", "super_admin"].includes(user?.role);
export const canAssignVendors = (user, roles = []) =>
  isAdmin(user) || roles.includes("project_manager") || roles.includes("site_supervisor") || ["project_manager", "supervisor"].includes(user?.role);

// The vendors doing this task. A project can have several vendors of the
// same trade (say five flooring vendors); this picks the ones doing THIS
// task - one or several - and only they get the task's WhatsApp messages
// (the assignment and a reminder the day before), never the project's other
// vendors. Admins, the PM and the Supervisor add and unassign vendors; an
// unassigned vendor stays on the project. Delegation never touches
// Task.lifecycle_status or accountability.
export function TaskVendorDelegationForm({ projectId, task, user, roles = [], onChanged }) {
  const [mappedVendors, setMappedVendors] = useState([]);
  const [assignments, setAssignments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState([]);
  const [contactId, setContactId] = useState("");
  const [picking, setPicking] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const finished = ["completed", "cancelled"].includes(task.lifecycle_status);
  const canManage = canAssignVendors(user, roles) && !finished;
  const canChangePointPerson = PEOPLE_MANAGER_ROLES.includes(user?.role) || canAssignVendors(user, roles);
  const contactsByVendor = new Map(mappedVendors.map(v => [v.vendor_id, v.contacts || []]));
  const nameByVendor = new Map(mappedVendors.map(v => [v.vendor_id, v.vendor_name]));

  async function load() {
    setLoading(true);
    setError("");
    try {
      const [vendors, taskAssignments] = await Promise.all([
        vendorAssignmentApi.listProjectVendors(projectId),
        vendorAssignmentApi.listTaskVendorAssignments(projectId, task.id),
      ]);
      setMappedVendors(vendors || []);
      setAssignments(taskAssignments || []);
    } catch (caught) {
      setError(caught?.message || "This task's vendors could not be loaded.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { load(); }, [projectId, task.id]); // eslint-disable-line react-hooks/exhaustive-deps

  async function refresh() {
    await load();
    await onChanged?.();
  }

  const live = assignments.filter(a => a.status !== "declined" && !a.ends_at);
  const past = assignments.filter(a => a.status === "declined" || a.ends_at);
  const liveVendorIds = new Set(live.map(a => a.vendor_id));
  const offered = mappedVendors.filter(v => !liveVendorIds.has(v.vendor_id));
  const fitting = offered.filter(v => vendorFitsTask(v, task));
  const otherTrades = offered.length - fitting.length;
  const phase = (task.phase || "").trim();
  const hasVendors = live.length > 0;
  const formOpen = canManage && (picking || !hasVendors);
  // The point person is picked here only when adding a single vendor; with
  // several, each one's is set on its card afterwards.
  const singleVendorId = selected.length === 1 ? selected[0] : "";

  function toggle(vendorId) {
    setSelected(current => current.includes(vendorId) ? current.filter(id => id !== vendorId) : [...current, vendorId]);
    setContactId("");
  }

  function closeForm() {
    setPicking(false);
    setSelected([]);
    setContactId("");
  }

  async function assign(event) {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    const failedIds = [];
    const messages = [];
    // One request per vendor, so one refusal (say, a vendor blacklisted a
    // moment ago) doesn't stop the others from being added.
    for (const vendorId of selected) {
      try {
        await vendorAssignmentApi.delegateTask(projectId, task.id, { vendor_id: vendorId, contact_id: (vendorId === singleVendorId && contactId) || null });
      } catch (caught) {
        failedIds.push(vendorId);
        messages.push(`${nameByVendor.get(vendorId) || "A vendor"}: ${caught?.message || "could not be assigned."}`);
      }
    }
    // Reload first: loading clears the error, which must outlast it.
    await refresh();
    setSubmitting(false);
    if (failedIds.length) {
      setError(messages.join(" "));
      setSelected(failedIds);
    } else {
      closeForm();
    }
  }

  const card = assignment => <article key={assignment.id} className={`rounded-lg border border-slate-100 bg-slate-50 p-3 ${assignment.ends_at ? "opacity-70" : ""}`}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex items-center gap-2"><strong className="text-sm text-slate-900">{assignment.vendor_name}</strong><Pill tone={assignment.ends_at ? "gray" : (STATUS_TONE[assignment.status] || "gray")}>{assignment.ends_at ? "unassigned" : STATUS_LABEL[assignment.status] || assignment.status.replaceAll("_", " ")}</Pill></div>
      {canManage && !assignment.ends_at && <UnassignVendorControl projectId={projectId} task={task} assignment={assignment} onChanged={refresh}/>}
    </div>
    <PointPerson projectId={projectId} task={task} assignment={assignment} contacts={contactsByVendor.get(assignment.vendor_id)} canChange={canChangePointPerson && !finished} onChanged={refresh}/>
    {assignment.ends_at && <p className="mt-1 text-xs text-slate-400">Unassigned {new Date(assignment.ends_at).toLocaleDateString("en-GB")}</p>}
    <VendorAcknowledgementForm projectId={projectId} task={task} assignment={assignment} canManage={canManage} onChanged={refresh}/>
  </article>;

  if (loading) return <section className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-500">Loading the vendors…</section>;

  return <section className="rounded-xl border border-slate-200 bg-white p-4" aria-label="Vendors for this task">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h4 className="flex items-center gap-2 text-[15px] font-medium text-slate-950"><Truck size={16} className="text-slate-500" aria-hidden="true"/>Vendors for this task</h4>
      {canManage && hasVendors && !picking && <Button size="sm" variant="secondary" onClick={() => setPicking(true)}><Plus size={14}/> Add vendor</Button>}
    </div>
    <p className="mt-1 text-[13px] text-slate-500">Only the vendors assigned here get this task's WhatsApp messages - the assignment, and a reminder the day before{task.planned_start_date ? ` (${new Date(`${task.planned_start_date}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" })})` : ""}. Other vendors on the project don't.</p>

    {error && <p className="mt-2 text-xs font-bold text-rose-700">{error}</p>}

    {live.length > 0
      ? <div className="mt-3 grid gap-3">{live.map(card)}</div>
      : <p className="mt-3 text-sm text-slate-500">No vendor assigned yet.</p>}

    {formOpen && <form className="mt-3 grid gap-3 border-t border-slate-100 pt-3" onSubmit={assign}>
      <fieldset className="grid gap-1.5">
        <legend className="mb-1 text-sm font-medium text-slate-700">{hasVendors ? "Add more vendors" : "Assign vendors"}{phase ? <span className="font-normal text-slate-500"> · {phase} vendors on this project - pick one or more</span> : <span className="font-normal text-slate-500"> · pick one or more</span>}</legend>
        {fitting.length === 0 && <p className="rounded-lg bg-amber-50 p-3 text-[13px] text-amber-900">
          {phase ? `No ${hasVendors ? "other " : ""}${phase} vendor is on this project.` : `No ${hasVendors ? "other " : ""}vendor is on this project.`} Add one from the project's Vendors section first.
        </p>}
        {fitting.map(vendor => {
          const primary = (vendor.contacts || []).find(contact => contact.is_primary);
          const checked = selected.includes(vendor.vendor_id);
          return <label key={vendor.vendor_id} className={`flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-2 text-sm transition-colors ${checked ? "border-blue-600 bg-blue-50/60" : "border-slate-200 hover:border-slate-300"}`}>
            <input type="checkbox" value={vendor.vendor_id} checked={checked} onChange={() => toggle(vendor.vendor_id)} className="size-4 accent-blue-600" aria-label={vendor.vendor_name}/>
            <span className="min-w-0 flex-1">
              <span className="block font-medium text-slate-950">{vendor.vendor_name}</span>
              <span className="block truncate text-xs text-slate-500">{[(vendor.capability_categories || []).join(", "), primary ? `${primary.name}${primary.phone ? ` · ${primary.phone}` : ""}` : "No primary contact - messages can't reach them"].filter(Boolean).join(" · ")}</span>
            </span>
          </label>;
        })}
        {otherTrades > 0 && phase && <p className="text-xs text-slate-400">{otherTrades} other vendor{otherTrades === 1 ? "" : "s"} on this project {otherTrades === 1 ? "doesn't" : "don't"} do {phase}, so {otherTrades === 1 ? "isn't" : "aren't"} listed.</p>}
      </fieldset>
      {singleVendorId && (contactsByVendor.get(singleVendorId) || []).length > 0 && <Field label="Point person (optional)" htmlFor={`point-person-${task.id}`} hint="Messages go to this person and the vendor's primary contact.">
        <Select id={`point-person-${task.id}`} value={contactId} onChange={event => setContactId(event.target.value)}>
          <option value="">Primary contact only</option>
          {pointPersonOptions(contactsByVendor.get(singleVendorId), task.phase).map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
        </Select>
      </Field>}
      {fitting.length > 0 && <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" size="sm" loading={submitting} disabled={selected.length === 0}>{selected.length > 1 ? `Assign ${selected.length} vendors` : "Assign vendor"}</Button>
        {hasVendors && <Button size="sm" variant="ghost" disabled={submitting} onClick={closeForm}>Cancel</Button>}
      </div>}
    </form>}

    {past.length > 0 && <div className="mt-3 border-t border-slate-100 pt-2">
      <button type="button" onClick={() => setShowHistory(open => !open)} className="text-xs font-medium text-slate-500 hover:text-slate-800" aria-expanded={showHistory}>{showHistory ? "Hide" : "Show"} earlier vendors ({past.length})</button>
      {showHistory && <div className="mt-2 grid gap-2">{past.map(card)}</div>}
    </div>}
  </section>;
}
