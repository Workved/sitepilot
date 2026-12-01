// A project can have several Project Managers and Supervisors. Every place
// that shows "the PM" shows all of them, in the order they were assigned.
export function roleNames(memberships, role) {
  const names = (memberships || [])
    .filter(member => member.project_role === role && !member.ends_at)
    .map(member => member.name)
    .filter(Boolean);
  return names.length ? names.join(", ") : undefined;
}
