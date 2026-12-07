import { useState } from "react";
import { taskExecutionApi } from "../../../api/taskExecutionApi";
import { Button, Field, Input, Textarea } from "../../../components/ui";
import { EvidenceFilesInput, evidenceFilesProblem } from "./EvidenceFilesInput";

// U3: append-only progress note plus optional evidence files, using
// client.js's FormData-aware request handling. Submitting never changes
// lifecycle_status itself - it's evidence for a later `submitted`
// transition (U2) to reference.
export function TaskProgressForm({ projectId, task, onSubmitted }) {
  const [note, setNote] = useState("");
  const [statusClaim, setStatusClaim] = useState("");
  const [files, setFiles] = useState([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      const formData = new FormData();
      if (note.trim()) formData.append("note", note.trim());
      if (statusClaim.trim()) formData.append("status_claim", statusClaim.trim());
      files.forEach(file => formData.append("evidence", file));
      await taskExecutionApi.submitProgress(projectId, task.id, formData);
      setNote("");
      setStatusClaim("");
      setFiles([]);
      await onSubmitted();
    } catch (caught) {
      setError(caught?.message || "This progress update could not be submitted.");
    } finally {
      setSubmitting(false);
    }
  }

  return <section className="rounded-xl border border-emerald-200 bg-emerald-50 p-4">
    <h4 className="text-xs font-medium text-emerald-800">Log progress</h4>
    <form className="mt-3 grid gap-3" onSubmit={submit}>
      <Field label="Note"><Textarea className="min-h-20" value={note} onChange={event => setNote(event.target.value)} placeholder="Describe the work completed or in progress"/></Field>
      <Field label="Status claim (optional)"><Input value={statusClaim} onChange={event => setStatusClaim(event.target.value)} placeholder="e.g. Ready for Supervisor review"/></Field>
      <EvidenceFilesInput label="Evidence photos or PDFs (optional)" files={files} onChange={setFiles} disabled={submitting}/>
      {error && <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-sm font-bold text-rose-700">{error}</div>}
      <Button type="submit" size="sm" loading={submitting} disabled={!!evidenceFilesProblem(files) || (!note.trim() && !statusClaim.trim() && !files.length)}>Submit progress</Button>
    </form>
  </section>;
}
