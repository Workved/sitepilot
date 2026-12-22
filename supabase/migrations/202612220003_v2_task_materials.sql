-- Materials on template tasks, and draft material orders made from them.
--
-- A template task can list the materials it needs (material, quantity,
-- preferred vendor) as a JSON list, like its subtasks. When a project is
-- activated, each live task's materials become DRAFT orders - one per vendor,
-- for delivery on the task's planned start - that the PM or Supervisor checks
-- and sends. Nothing goes to a vendor by itself.
--
-- Additive: push before the code that reads these columns.

alter table siteops_v2.v2_template_tasks
  add column if not exists materials jsonb not null default '[]'::jsonb;

-- A draft may not have a vendor yet (the material had no preferred or usual
-- vendor); it needs one before it is sent. A discarded draft keeps none.
alter table siteops_v2.material_orders alter column vendor_id drop not null;

-- The live task a draft was made for (null for orders placed from the cart).
alter table siteops_v2.material_orders
  add column if not exists task_id uuid references siteops_v2.tasks(id) on delete set null;
create index if not exists ix_v2_material_orders_task on siteops_v2.material_orders (task_id) where task_id is not null;

alter table siteops_v2.material_orders drop constraint if exists ck_v2_material_orders_status;
alter table siteops_v2.material_orders add constraint ck_v2_material_orders_status
  check (status in ('draft', 'sent', 'accepted', 'declined', 'partly_delivered', 'delivered', 'cancelled'));

alter table siteops_v2.material_orders drop constraint if exists ck_v2_material_orders_vendor;
alter table siteops_v2.material_orders add constraint ck_v2_material_orders_vendor
  check (status in ('draft', 'cancelled') or vendor_id is not null);
