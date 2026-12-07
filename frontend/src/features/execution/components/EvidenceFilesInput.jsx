import { Camera, FileText, Paperclip, X } from "lucide-react";
import { useRef } from "react";

// Mirrors the backend allowlist and limits (task_progress.py /
// project_gate_submission.py) so a bad pick is caught before the round trip.
export const EVIDENCE_MIME_TYPES = ["image/jpeg", "image/png", "image/webp", "application/pdf"];
export const MAX_EVIDENCE_FILES = 10;
const MAX_EVIDENCE_SIZE_BYTES = 10 * 1024 * 1024;

export function evidenceFilesProblem(files) {
  if (files.length > MAX_EVIDENCE_FILES) return `Attach at most ${MAX_EVIDENCE_FILES} files.`;
  const badType = files.find(file => !EVIDENCE_MIME_TYPES.includes(file.type));
  if (badType) return `${badType.name} must be JPG, PNG, WebP, or PDF.`;
  const tooBig = files.find(file => file.size > MAX_EVIDENCE_SIZE_BYTES);
  if (tooBig) return `${tooBig.name} is over 10 MB.`;
  return "";
}

/**
 * Photos/PDFs as evidence, several at once. Each pick ADDS to the list rather
 * than replacing it, and each file can be removed before submitting.
 *
 * Two pickers because phones treat `capture` as camera-only (no gallery):
 * "Take photo" opens the rear camera and returns one shot per pick - adding
 * up is how the same work gets sent from different angles - while "Choose
 * files" has no `capture`, so the gallery/files picker can multi-select.
 */
export function EvidenceFilesInput({ label, files, onChange, disabled }) {
  const camera = useRef(null);
  const picker = useRef(null);
  const full = files.length >= MAX_EVIDENCE_FILES;
  const problem = evidenceFilesProblem(files);

  function add(event) {
    const chosen = Array.from(event.target.files || []);
    event.target.value = "";
    if (chosen.length) onChange([...files, ...chosen]);
  }

  return <div className="grid gap-2 text-sm font-bold text-slate-700">
    <span>{label}</span>
    {files.length > 0 && <ul className="flex flex-wrap gap-2">
      {files.map((file, index) => <li key={`${file.name}-${file.size}-${index}`} className="flex max-w-full items-center gap-1 rounded-lg border border-slate-200 bg-white py-1 pl-2.5 pr-1 text-xs font-semibold text-slate-700">
        {file.type === "application/pdf" ? <FileText size={12} aria-hidden="true"/> : <Camera size={12} aria-hidden="true"/>}
        <span className="max-w-[12rem] truncate">{file.name}</span>
        <button type="button" disabled={disabled} aria-label={`Remove ${file.name}`} onClick={() => onChange(files.filter((_, i) => i !== index))} className="grid size-5 place-items-center rounded text-slate-400 hover:text-rose-700"><X size={12}/></button>
      </li>)}
    </ul>}
    <input ref={camera} type="file" accept={EVIDENCE_MIME_TYPES.filter(type => type.startsWith("image/")).join(",")} capture="environment" className="sr-only" tabIndex={-1} aria-label={`${label}: take photo`} disabled={disabled} onChange={add}/>
    <input ref={picker} type="file" multiple accept={EVIDENCE_MIME_TYPES.join(",")} className="sr-only" tabIndex={-1} aria-label={`${label}: choose files`} disabled={disabled} onChange={add}/>
    <div className="flex flex-wrap gap-2">
      <button type="button" disabled={disabled || full} onClick={() => camera.current?.click()} className="flex items-center gap-2 rounded-xl bg-emerald-700 px-3 py-2 text-sm font-bold text-white hover:bg-emerald-800 disabled:cursor-not-allowed disabled:opacity-50">
        <Camera size={15} aria-hidden="true"/>{files.length ? "Take another photo" : "Take photo"}
      </button>
      <button type="button" disabled={disabled || full} onClick={() => picker.current?.click()} className="flex items-center gap-2 rounded-xl border border-emerald-700 bg-white px-3 py-2 text-sm font-bold text-emerald-800 hover:bg-emerald-50 disabled:cursor-not-allowed disabled:opacity-50">
        <Paperclip size={15} aria-hidden="true"/>Choose files
      </button>
    </div>
    <span className="text-xs font-normal text-slate-500">You can add several, e.g. the same work from different angles. JPG, PNG, WebP or PDF, up to {MAX_EVIDENCE_FILES} files, 10 MB each.</span>
    {problem && <p className="text-xs font-bold text-rose-700">{problem}</p>}
  </div>;
}
