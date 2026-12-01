-- A project can now have any number of Project Managers and Site Supervisors.
--
-- Until now three partial unique indexes allowed only one active
-- project_manager and one active site_supervisor per project. They go, and
-- one index takes their place that only stops the SAME person holding the
-- SAME role twice at once (internal_employee already had that rule).
--
-- Safe in either deploy order: the old code still ends the previous holder
-- whenever it assigns a PM or Supervisor, so it never creates a second
-- active one, and the new code works with or without the old indexes
-- (with them, adding a second PM is simply refused until this runs).

drop index if exists siteops_v2.uq_v2_active_project_manager;
drop index if exists siteops_v2.uq_v2_active_site_supervisor;
drop index if exists siteops_v2.uq_v2_project_memberships_one_active_role;

create unique index if not exists uq_v2_project_memberships_active_person_role
    on siteops_v2.project_memberships(project_id, project_role, employee_id)
    where ends_at is null;
