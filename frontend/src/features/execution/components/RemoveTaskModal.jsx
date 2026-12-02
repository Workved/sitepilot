import { useState } from "react";
import { taskExecutionApi } from "../../../api/taskExecutionApi";
import { Button, Modal, Textarea } from "../../../components/ui";

// Take a task out of this project's plan. Under the hood it is the task's
// "cancelled" status (with a reason, PM / Admin only, kept in the history),
// so nothing is deleted and the template is never touched. Tasks that were
// waiting on it no longer wait.

const REASONS = ["Not needed for this project", "Client removed it from scope", "Done by the client", "Duplicate of another task"];

export function RemoveTaskModal({ projectId, task, waiting = [], onClose, onRemoved }) {
  const [chip, setChip] = useState("");
  const [detail, setDetail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const reason = [chip, detail.trim()].filter(Boolean).join(": ");

  async function remove() {
    if (!reason) return setError("Say why it's being removed.");
    setBusy(true);
    setError("");
    try {
      await taskExecutionApi.transitionStatus(projectId, task.id, { target_status: "cancelled", reason });
      await onRemoved?.();
    } catch (caught) {
      setError(caught?.message || "The task could not be removed.");
      setBusy(false);
    }
  }

  const footer = <div className="flex justify-end gap-2">
    <Button variant="ghost" onClick={onClose}>Keep it</Button>
    <Button variant="danger" onClick={remove} loading={busy} disabled={!reason}>Remove from project</Button>
  </div>;

  return <Modal title="Remove from this project?" subtitle={`${task.original_code} · ${task.title}`} onClose={onClose} footer={footer}>
    <div className="grid gap-4 text-sm">
      <p className="text-slate-700">The task leaves this project's plan and shows as Cancelled in its history. The template and other projects don't change.</p>
      {waiting.length > 0 && <div className="rounded-2xl bg-amber-50 p-3.5 text-amber-900 ring-1 ring-amber-200">
        <p className="font-medium">{waiting.length === 1 ? "1 task waits" : `${waiting.length} tasks wait`} on it. They'll stop waiting and can start without it:</p>
        <p className="mt-1 text-[13px]">{waiting.slice(0, 6).map(item => `${item.original_code} · ${item.title}`).join(", ")}{waiting.length > 6 ? `, and ${waiting.length - 6} more` : ""}</p>
      </div>}
      <fieldset className="grid gap-2">
        <legend className="mb-1 font-medium text-slate-700">Why</legend>
        <div className="flex flex-wrap gap-1.5">
          {REASONS.map(option => <button key={option} type="button" aria-pressed={chip === option} onClick={() => setChip(current => (current === option ? "" : option))}
            className={`h-8 rounded-full px-3 text-[13px] ${chip === option ? "bg-slate-950 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"}`}>{option}</button>)}
        </div>
        <Textarea value={detail} onChange={event => setDetail(event.target.value)} aria-label="Details" className="min-h-16" placeholder={chip ? "Add a detail (optional)" : "Or write the reason"}/>
      </fieldset>
      {error && <p role="alert" className="text-rose-700">{error}</p>}
    </div>
  </Modal>;
}
