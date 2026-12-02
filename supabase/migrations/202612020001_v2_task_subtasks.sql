-- Subtasks: the smaller steps that make up a task, as a checklist.
--
--  * v2_template_tasks.subtasks - titles authored on the template task.
--  * project_tasks.subtasks     - copied from the template when a project's
--                                 tasks are generated (or typed in for a
--                                 project-specific task).
--  * task_subtasks              - the live checklist on a running project's
--                                 task, created at activation and then added
--                                 to, ticked off, renamed or removed.
--
-- A task can't be submitted or completed while any subtask is open; who may
-- change or tick them is enforced in the API (app/services/task_subtasks.py).
-- Additive only - safe to apply before the code that uses it is deployed.
-- Published template versions keep their content hash: the hash only
-- includes subtasks when a task has some.

alter table siteops_v2.v2_template_tasks
  add column if not exists subtasks jsonb not null default '[]'::jsonb;

alter table siteops_v2.project_tasks
  add column if not exists subtasks jsonb not null default '[]'::jsonb;

create table if not exists siteops_v2.task_subtasks (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references siteops_v2.projects(id) on delete cascade,
  task_id uuid not null references siteops_v2.tasks(id) on delete cascade,
  sequence_no integer not null,
  title text not null,
  done_at timestamptz,
  done_by uuid references users(id) on delete set null,
  created_from_template boolean not null default false,
  created_by uuid references users(id) on delete set null,
  created_at timestamptz not null default now(),
  constraint ck_v2_task_subtasks_title check (btrim(title) <> '')
);
create index if not exists ix_v2_task_subtasks_task on siteops_v2.task_subtasks(task_id);
create index if not exists ix_v2_task_subtasks_project on siteops_v2.task_subtasks(project_id);

alter table siteops_v2.task_subtasks enable row level security;
revoke all on table siteops_v2.task_subtasks from anon, authenticated;
