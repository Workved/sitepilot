import { useState } from "react";
import { projectsApi } from "../../../api/projectsApi";
import { Button, Field, Input, Modal, Select } from "../../../components/ui";
import { initials } from "../../../utils/format";
import { PersonAvatar } from "../../profile/PersonAvatar";
import { PaneHeader } from "../../../components/layout/PaneKit";
import { PendingRoleChangesPanel } from "./PendingRoleChangesPanel";
import { ProjectTeamReplaceModal } from "./ProjectTeamReplaceModal";

const roleLabel = { project_manager: "Project Manager", site_supervisor: "Site Supervisor", internal_employee: "Internal Employee" };

// Mirrors set_membership's own `allowed` computation (backend/app/routes/
// projects_v2.py) exactly: Admin can assign any role; a PM can assign
// Supervisor/Internal Employee; a Supervisor can assign Internal Employee
// only. Project-specific (is this actor the PM/Supervisor *of this
// project*), not the actor's global role - same distinction the backend
// itself draws.
const TEAM_ROLE_OPTIONS = [
  { value: "project_manager", label: "Project Manager", referenceKey: "project_managers" },
  { value: "site_supervisor", label: "Site Supervisor", referenceKey: "supervisors" },
  { value: "internal_employee", label: "Internal Employee", referenceKey: "internal_employees" },
];

function AddTeamMemberForm({ project, user, references, onChanged }) {
  const isAdmin = user.role === "admin" || user.role === "super_admin";
  const isPmOnProject = project.memberships?.some(item => item.project_role === "project_manager" && item.user_id === user.id);
  const isSupervisorOnProject = project.memberships?.some(item => item.project_role === "site_supervisor" && item.user_id === user.id);
  const assignableRoles = TEAM_ROLE_OPTIONS.filter(option => {
    if (option.value === "project_manager") return isAdmin;
    if (option.value === "site_supervisor") return isAdmin || isPmOnProject;
    return isAdmin || isPmOnProject || isSupervisorOnProject;
  });

  const [role, setRole] = useState(assignableRoles[0]?.value || "");
  const [employeeId, setEmployeeId] = useState("");
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState(null);
  const [error, setError] = useState(null);

  if (!assignableRoles.length || project.status === "completed" || project.status === "archived") return null;

  // Anyone already holding this role on the project is left out.
  const holding = new Set((project.memberships || []).filter(item => item.project_role === role).map(item => item.employee_id));
  const candidates = (references[TEAM_ROLE_OPTIONS.find(option => option.value === role)?.referenceKey] || []).filter(candidate => !holding.has(candidate.employee_id));

  async function submit(event) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const result = await projectsApi.setMembership(project.id, { employee_id: employeeId, project_role: role, reason });
      setNotice(result.status ? "Request submitted - pending approval." : "Added to the project team.");
      setEmployeeId("");
      setReason("");
      await onChanged();
    } catch (caught) {
      setError(caught?.message || "Could not add this team member.");
    } finally {
      setSaving(false);
    }
  }

  return <section className="rounded-[20px] border border-line bg-white p-5">
    <h3 className="text-[15px] font-medium text-slate-950">Add team member</h3>
    <p className="mt-0.5 text-[13px] text-slate-500">A project can have any number of Project Managers and Supervisors. Adding someone keeps everyone else; to swap a person out, use Replace next to their name.</p>
    <form onSubmit={submit} className="mt-4 grid gap-3 md:grid-cols-[170px_minmax(0,1fr)_minmax(0,1fr)_auto] md:items-end">
      <Field label="Role">
        <Select value={role} onChange={event => { setRole(event.target.value); setEmployeeId(""); }}>
          {assignableRoles.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
        </Select>
      </Field>
      <Field label="Person">
        <Select value={employeeId} onChange={event => setEmployeeId(event.target.value)} required>
          <option value="">{candidates.length ? "Select person" : "No eligible active users"}</option>
          {candidates.map(candidate => <option key={candidate.employee_id} value={candidate.employee_id}>{candidate.name} - {candidate.designation}</option>)}
        </Select>
      </Field>
      <Field label="Reason">
        <Input value={reason} onChange={event => setReason(event.target.value)} minLength={4} required placeholder="Why is this person joining the team?"/>
      </Field>
      <Button type="submit" loading={saving} disabled={!employeeId}>Add</Button>
    </form>
    {notice && <p className="mt-3 text-sm text-emerald-700">{notice}</p>}
    {error && <p className="mt-3 text-sm text-rose-700">{error}</p>}
  </section>;
}

// Internal Employee can always be removed directly (subject to the actor
// permission check the caller already applied). A PM or Supervisor can be
// removed directly too, except the LAST one on an active project: that one
// can only leave through the replace/approve flow (ProjectTeamReplaceModal,
// including its "Vacate now" option). Mirrors end_membership's own rule; the
// caller only renders this where end_membership will accept it.
function RemoveMembershipModal({ project, membership, onClose, onChanged }) {
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  async function submit(event) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await projectsApi.endMembership(project.id, membership.id, reason);
      await onChanged();
      onClose();
    } catch (caught) {
      setError(caught?.message || "Could not remove this team member.");
    } finally {
      setSaving(false);
    }
  }

  return <Modal title={`Remove ${membership.name}`} onClose={onClose}>
    <form onSubmit={submit} className="grid gap-4">
      <p className="text-sm text-slate-500">This ends {membership.name}'s {roleLabel[membership.project_role]} assignment on this project. They can be re-added later if needed.</p>
      <Field label="Reason">
        <Input value={reason} onChange={event => setReason(event.target.value)} minLength={4} required placeholder="Why is this person leaving the project team?"/>
      </Field>
      {error && <p className="text-sm text-rose-700">{error}</p>}
      <div className="flex justify-end gap-3">
        <Button type="button" variant="secondary" onClick={onClose}>Cancel</Button>
        <Button type="submit" variant="danger" loading={saving} disabled={reason.trim().length < 4}>Remove</Button>
      </div>
    </form>
  </Modal>;
}

export function ProjectTeamPane({ project, references, user, onChanged }) {
  const [replacingMembership, setReplacingMembership] = useState(null);
  const [removingMembership, setRemovingMembership] = useState(null);
  const isAdmin = user.role === "admin" || user.role === "super_admin";
  const isPmOnProject = project.memberships?.some(item => item.project_role === "project_manager" && item.user_id === user.id);
  const isSupervisorOnProject = project.memberships?.some(item => item.project_role === "site_supervisor" && item.user_id === user.id);
  const closed = ["completed", "archived"].includes(project.status);
  const canRemoveInternalEmployee = (isAdmin || isPmOnProject || isSupervisorOnProject) && !closed;
  const members = project.memberships || [];
  const holders = role => members.filter(item => item.project_role === role);
  // Mirrors the backend's hierarchy (set_membership / _require_hierarchy_actor):
  // PMs are managed by Admin only; Supervisors by Admin or the project's PM.
  const canManage = {
    project_manager: isAdmin,
    site_supervisor: isAdmin || isPmOnProject,
  };
  // Replace (request + approval) is for draft and active projects.
  const canReplace = item => canManage[item.project_role] && ["draft", "active"].includes(project.status);
  // Direct removal: always on draft/on hold; on an active project only while
  // someone else still holds the role (end_membership refuses the last one).
  const canRemoveAccountable = item => canManage[item.project_role] && !closed
    && (project.status !== "active" || holders(item.project_role).length > 1);

  const summary = [
    ["Creator", [project.creator?.name || project.created_by_name || "—"], false],
    ["Project Managers", holders("project_manager").map(item => item.name), true],
    ["Supervisors", holders("site_supervisor").map(item => item.name), true],
  ];

  return <div className="grid gap-5">
    <PaneHeader title="Team" description="Who is accountable for this project, and everyone else working on it."/>

    <section className="grid gap-3 md:grid-cols-3">
      {summary.map(([label, names, accountable]) => {
        const missing = accountable && !names.length;
        return <article key={label} className="flex items-center gap-3 rounded-[20px] border border-line bg-white p-4">
          <span className={`grid size-11 shrink-0 place-items-center rounded-xl text-sm font-medium ${missing ? "bg-orange-50 text-orange-800" : "bg-blue-50 text-blue-800"}`}>{missing ? "?" : names.length > 1 ? names.length : initials(names[0])}</span>
          <div className="min-w-0 flex-1">
            <p className="text-xs text-slate-500">{label}</p>
            <h4 className={`truncate text-[15px] ${missing ? "text-orange-800" : "text-slate-950"}`} title={names.join(", ")}>{missing ? "Not assigned" : names.join(", ")}</h4>
          </div>
        </article>;
      })}
    </section>

    <section className="overflow-hidden rounded-[20px] border border-line bg-white">
      <div className="flex items-center justify-between border-b border-line px-5 py-3.5">
        <h3 className="text-[15px] font-medium text-slate-950">Memberships</h3>
        <span className="text-xs text-slate-500">{members.length} {members.length === 1 ? "person" : "people"}</span>
      </div>
      <ul className="divide-y divide-slate-100">
        {members.map(item => <li key={item.id} className="flex items-center gap-3 px-5 py-3">
          <PersonAvatar person={item} className="size-9 rounded-full text-xs" tone="bg-slate-100 text-slate-700"/>
          <div className="min-w-0 flex-1">
            <strong className="block truncate text-sm font-normal text-slate-950">{item.name}</strong>
            <span className="block truncate text-xs text-slate-500">{item.designation || item.employee_code}</span>
          </div>
          <span className="hidden shrink-0 rounded-md bg-slate-100 px-2 py-0.5 text-xs text-slate-700 sm:inline">{roleLabel[item.project_role]}</span>
          {item.project_role === "internal_employee" && canRemoveInternalEmployee && <Button size="sm" variant="ghost" className="!text-rose-700 hover:!bg-rose-50" aria-label={`Remove ${item.name}`} onClick={() => setRemovingMembership(item)}>Remove</Button>}
          {item.project_role !== "internal_employee" && canReplace(item) && <Button size="sm" variant="secondary" aria-label={`Replace ${item.name}`} onClick={() => setReplacingMembership(item)}>Replace</Button>}
          {item.project_role !== "internal_employee" && canRemoveAccountable(item) && <Button size="sm" variant="ghost" className="!text-rose-700 hover:!bg-rose-50" aria-label={`Remove ${item.name}`} onClick={() => setRemovingMembership(item)}>Remove</Button>}
        </li>)}
        {!members.length && <li className="px-5 py-6 text-sm text-slate-500">Nobody is assigned to this project yet.</li>}
      </ul>
    </section>

    <AddTeamMemberForm project={project} user={user} references={references} onChanged={onChanged}/>

    <PendingRoleChangesPanel projectId={project.id} user={user} onChanged={onChanged}/>

    {replacingMembership && <ProjectTeamReplaceModal project={project} membership={replacingMembership} references={references} onClose={() => setReplacingMembership(null)} onChanged={onChanged}/>}
    {removingMembership && <RemoveMembershipModal project={project} membership={removingMembership} onClose={() => setRemovingMembership(null)} onChanged={onChanged}/>}
  </div>;
}
