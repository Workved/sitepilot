-- Material Directory: categories and sub-categories, and sizes / types.
--
-- Categories nest up to three levels, the way the company already splits its
-- material lists:  Electrical > Containment & routing > Conduits & Sleeves.
-- A material sits in one category (any level). The order screen shows the
-- directory shelf by shelf, in each level's `position` order.
--
-- A material can also list the sizes or types it comes in ("20 mm", "25 mm",
-- "32 mm"), so "Conduit" is one entry with three sizes, not three entries.
-- An order line for such a material names the size it wants; the order item
-- keeps a copy of it, like the name and unit.
--
-- The old free-text materials.category is copied into top-level categories
-- here and is no longer written by the app (drop it later).
--
-- Additive only - safe to apply before the code that uses it is deployed.
-- Run each statement as it stands (the Supabase SQL editor is fine).

create table if not exists siteops_v2.material_categories (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  parent_id uuid references siteops_v2.material_categories(id) on delete restrict,
  position integer not null default 0,
  created_by uuid references users(id) on delete set null,
  created_at timestamptz not null default now(),
  constraint ck_v2_material_categories_name check (trim(name) <> '')
);
create index if not exists ix_v2_material_categories_parent
  on siteops_v2.material_categories (parent_id);
-- One name per shelf, whatever the spelling case.
create unique index if not exists uq_v2_material_categories_name
  on siteops_v2.material_categories (coalesce(parent_id, '00000000-0000-0000-0000-000000000000'::uuid), lower(btrim(name)));
alter table siteops_v2.material_categories enable row level security;

alter table siteops_v2.materials
  add column if not exists category_id uuid references siteops_v2.material_categories(id) on delete set null;
create index if not exists ix_v2_materials_category_id on siteops_v2.materials (category_id);

alter table siteops_v2.materials
  add column if not exists variants jsonb not null default '[]'::jsonb;

alter table siteops_v2.material_order_items
  add column if not exists variant text;

-- Old free-text categories become top-level categories.
insert into siteops_v2.material_categories (name, position)
select min(btrim(category)), (row_number() over (order by lower(btrim(category))))::int - 1
from siteops_v2.materials
where category is not null and btrim(category) <> ''
group by lower(btrim(category))
on conflict do nothing;

update siteops_v2.materials m
set category_id = c.id
from siteops_v2.material_categories c
where m.category_id is null
  and c.parent_id is null
  and m.category is not null
  and lower(btrim(m.category)) = lower(btrim(c.name));
