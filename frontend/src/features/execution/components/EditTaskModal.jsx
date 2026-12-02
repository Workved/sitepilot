import { X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { taskExecutionApi } from "../../../api/taskExecutionApi";
import { Button, Field, Input, Modal, Select, Textarea } from "../../../components/ui";

// Edit a running project's task: its name, instructions, phase, category,
// whether proof is needed, and what it waits on. Dates have their own
// dialog (Change dates) and subtasks are edited in place on the task.
// Rules the server enforces, said up front here: a task that has started
// can't be given a new wait (only lose one), and proof can't be required
// once the work has been handed in.

const NOT_STARTED = ["planned", "ready"];
const HANDED_IN = ["submitted", "verified", "approval_pending", "completed"];

export function EditTaskModal({ projectId, task, onClose, onSaved }) {
  const [tasks, setTasks] = useState([]);
  const [form, setForm] = useState({
    title: task.title || "", description: task.description || "", phase: task.phase || "", category: task.category || "",
    evidence_required: Boolean(task.evidence_required),
  });
  const [waits, setWaits] = useState(null); // null until the project's tasks load
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const notStarted = NOT_STARTED.includes(task.lifecycle_status);
  const proofLocked = HANDED_IN.includes(task.lifecycle_status) && !task.evidence_required;

  useEffect(() => {
    let live = true;
    taskExecutionApi.list(projectId).then(rows => {
      if (!live) return;
      setTasks(rows || []);
      setWaits((rows || []).find(item => item.id === task.id)?.predecessor_ids || task.predecessor_ids || []);
    }).catch(() => { if (live) setWaits(task.predecessor_ids || []); });
    return () => { live = false; };
  }, [projectId]); // eslint-disable-line react-hooks/exhaustive-deps -- load once per project

  const byId = useMemo(() => new Map(tasks.map(item => [item.id, item])), [tasks]);
  const original = useMemo(() => byId.get(task.id)?.predecessor_ids || task.predecessor_ids || [], [byId, task]);
  const current = waits || [];
  const phases = useMemo(() => [...new Set(tasks.map(item => item.phase).filter(Boolean))], [tasks]);
  const categories = useMemo(() => [...new Set(tasks.filter(item => item.phase === form.phase).map(item => item.category).filter(Boolean))], [tasks, form.phase]);
  // Tasks downstream of this one can't become its predecessors (a loop).
  const downstream = useMemo(() => {
    const after = new Map();
    for (const item of tasks) for (const pred of item.predecessor_ids || []) after.set(pred, [...(after.get(pred) || []), item.id]);
    const seen = new Set();
    const stack = [task.id];
    while (stack.length) for (const next of after.get(stack.pop()) || []) if (!seen.has(next)) { seen.add(next); stack.push(next); }
    return seen;
  }, [tasks, task.id]);
  const choices = tasks.filter(item => item.id !== task.id && !current.includes(item.id) && !downstream.has(item.id) && item.lifecycle_status !== "cancelled");

  const detailChanges = Object.fromEntries(Object.entries(form).filter(([key, value]) => (key === "evidence_required" ? value !== Boolean(task.evidence_required) : value.trim() !== (task[key] || ""))));
  const added = current.filter(id => !original.includes(id));
  const removed = waits === null ? [] : original.filter(id => !current.includes(id));
  const dirty = Object.keys(detailChanges).length > 0 || added.length > 0 || removed.length > 0;
  const set = (key, value) => setForm(current => ({ ...current, [key]: value, ...(key === "phase" ? { category: "" } : {}) }));

  async function save(event) {
    event?.preventDefault();
    if (!form.title.trim()) return setError("The task needs a name.");
    setSaving(true);
    setError("");
    const note = reason.trim() || undefined;
    try {
      if (Object.keys(detailChanges).length) await taskExecutionApi.updateTask(projectId, task.id, { ...detailChanges, reason: note });
      for (const id of removed) await taskExecutionApi.removePredecessor(projectId, task.id, id);
      for (const id of added) await taskExecutionApi.addPredecessor(projectId, task.id, { predecessor_task_id: id, reason: note });
      await onSaved?.();
    } catch (caught) {
      setError(caught?.message || "The task could not be saved.");
      setSaving(false);
    }
  }

  const footer = <div className="flex justify-end gap-2">
    <Button variant="ghost" onClick={onClose}>Cancel</Button>
    <Button onClick={save} loading={saving} disabled={!dirty}>Save changes</Button>
  </div>;

  return <Modal title="Edit task" subtitle={`${task.original_code} · changes apply to this project only`} onClose={onClose} footer={footer}>
    <form onSubmit={save} className="grid gap-4">
      <Field label="Name"><Input value={form.title} onChange={event => set("title", event.target.value)} aria-label="Name" maxLength={500}/></Field>
      <Field label="Instructions" hint="What the team needs to know to do this task."><Textarea value={form.description} onChange={event => set("description", event.target.value)} aria-label="Instructions"/></Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Phase">
          <Input list="edit-task-phases" value={form.phase} onChange={event => set("phase", event.target.value)} aria-label="Phase"/>
          <datalist id="edit-task-phases">{phases.map(value => <option key={value} value={value}/>)}</datalist>
        </Field>
        <Field label="Category">
          <Input list="edit-task-categories" value={form.category} onChange={event => set("category", event.target.value)} aria-label="Category"/>
          <datalist id="edit-task-categories">{categories.map(value => <option key={value} value={value}/>)}</datalist>
        </Field>
      </div>
      <label className={`flex items-start gap-3 rounded-xl border border-slate-200 p-3 text-sm ${proofLocked ? "opacity-60" : ""}`}>
        <input type="checkbox" checked={form.evidence_required} disabled={proofLocked} onChange={event => set("evidence_required", event.target.checked)} className="mt-0.5 size-4 accent-slate-950" aria-label="Proof required to finish"/>
        <span><span className="block font-medium text-slate-950">Proof required to finish</span>
          <span className="text-[13px] text-slate-500">{proofLocked ? "The work has already been handed in, so proof can't be asked for now." : "A photo or document must be attached before the work is submitted."}</span></span>
      </label>

      <fieldset className="grid gap-2">
        <legend className="mb-1 text-sm font-medium text-slate-700">Waits on</legend>
        {waits === null && <p className="text-[13px] text-slate-500">Loading…</p>}
        {waits !== null && current.length === 0 && <p className="text-[13px] text-slate-500">Nothing - it can start whenever it's ready.</p>}
        {current.length > 0 && <ul className="flex flex-wrap gap-1.5">{current.map(id => {
          const item = byId.get(id);
          return <li key={id} className="flex items-center gap-1 rounded-full bg-slate-100 py-1 pl-3 pr-1 text-[13px] text-slate-800">
            {item ? `${item.original_code} · ${item.title}` : "Task"}
            {task.lifecycle_status !== "completed" && <button type="button" onClick={() => setWaits(list => list.filter(value => value !== id))} className="grid size-6 place-items-center rounded-full hover:bg-slate-200" aria-label={`Stop waiting on ${item?.original_code || "task"}`}><X size={13}/></button>}
          </li>;
        })}</ul>}
        {notStarted
          ? <Select value="" onChange={event => event.target.value && setWaits(list => [...(list || []), event.target.value])} aria-label="Add a task it waits on">
              <option value="">Add a task it waits on…</option>
              {choices.map(item => <option key={item.id} value={item.id}>{item.original_code} · {item.title}</option>)}
            </Select>
          : <p className="text-[13px] text-slate-500">This task has started, so it can stop waiting on a task but not start waiting on a new one.</p>}
        {removed.length > 0 && <p className="text-[13px] text-amber-800">Once it stops waiting, it may be able to start straight away.</p>}
      </fieldset>

      <Field label="Why (optional)"><Input value={reason} onChange={event => setReason(event.target.value)} placeholder="e.g. Client changed the scope" aria-label="Why"/></Field>
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    </form>
  </Modal>;
}
