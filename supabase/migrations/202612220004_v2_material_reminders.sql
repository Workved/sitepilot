-- Reminders around material orders (app/services/material_reminders.py).
--
-- Each reminder goes out at most once per order: the scheduler claims its
-- column with "update ... where <column> is null" before queueing the
-- WhatsApp message, so two servers running the same pass never both send.
--   draft_reminded_at     PM + Supervisor: a task's draft is still unsent and
--                         the vendor's notice period has been reached
--   delivery_reminded_at  vendor: delivery is tomorrow
--   delivery_checked_at   PM + Supervisor: the delivery date has passed and
--                         nothing is marked delivered
-- Moving the delivery date clears them, so the new date gets its reminders.
--
-- delivery_reply is the vendor's answer to the day-before reminder
-- ('confirmed' = will deliver, 'delayed' = can't deliver on time).
--
-- Additive: push before the code that reads these columns.

alter table siteops_v2.material_orders
  add column if not exists draft_reminded_at timestamptz,
  add column if not exists delivery_reminded_at timestamptz,
  add column if not exists delivery_checked_at timestamptz,
  add column if not exists delivery_reply text,
  add column if not exists delivery_replied_at timestamptz;

alter table siteops_v2.material_orders drop constraint if exists ck_v2_material_orders_delivery_reply;
alter table siteops_v2.material_orders add constraint ck_v2_material_orders_delivery_reply
  check (delivery_reply is null or delivery_reply in ('confirmed', 'delayed'));

-- The daily pass looks up open orders by delivery date.
create index if not exists ix_v2_material_orders_open_delivery
  on siteops_v2.material_orders (delivery_date)
  where status in ('draft', 'sent', 'accepted');
