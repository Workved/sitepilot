-- Material Directory: the materials used on site, the vendors who usually
-- supply each one, and orders placed with those vendors.
--
-- A supervisor picks a project and delivery date, adds materials to a cart
-- and places the order. A cart holding materials from several vendors
-- becomes one order per vendor; each vendor gets its order on WhatsApp and
-- answers with ORDERACCEPT / ORDERDECLINE <MO number>. The site then records
-- what arrived (in full or in part), with photos.
--
-- Only vendors with sells_material (202612220001) can supply material. Who
-- may add, edit, order, cancel and record delivery is enforced in the API
-- (app/services/materials.py) because it depends on project membership.
-- Order items copy the material's name, unit and specification, so editing
-- the directory never rewrites an order that was already sent.
--
-- Additive only - safe to apply before the code that uses it is deployed.

create table if not exists siteops_v2.materials (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  category text,
  unit text not null,
  specification text,
  lead_time_days integer not null default 1,
  active boolean not null default true,
  created_by uuid references users(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint ck_v2_materials_name check (trim(name) <> ''),
  constraint ck_v2_materials_lead_time check (lead_time_days >= 0)
);
create index if not exists ix_v2_materials_category on siteops_v2.materials (category);
-- One row per name + specification + unit, whatever the spelling case.
create unique index if not exists uq_v2_materials_identity
  on siteops_v2.materials (lower(btrim(name)), lower(coalesce(btrim(specification), '')), unit);

create table if not exists siteops_v2.material_vendors (
  id uuid primary key default gen_random_uuid(),
  material_id uuid not null references siteops_v2.materials(id) on delete cascade,
  vendor_id uuid not null references siteops_v2.vendors(id) on delete cascade,
  position integer not null default 0,
  created_at timestamptz not null default now(),
  constraint uq_v2_material_vendors_pair unique (material_id, vendor_id)
);
create index if not exists ix_v2_material_vendors_vendor on siteops_v2.material_vendors (vendor_id);

create table if not exists siteops_v2.material_orders (
  id uuid primary key default gen_random_uuid(),
  order_no integer not null,
  project_id uuid not null references siteops_v2.projects(id) on delete restrict,
  vendor_id uuid not null references siteops_v2.vendors(id) on delete restrict,
  delivery_date date not null,
  notes text,
  status text not null default 'sent',
  placed_by uuid references users(id) on delete set null,
  placed_at timestamptz not null default now(),
  responded_at timestamptz,
  response_channel text,
  response_note text,
  delivered_at timestamptz,
  delivered_by uuid references users(id) on delete set null,
  delivery_note text,
  cancelled_at timestamptz,
  cancelled_by uuid references users(id) on delete set null,
  cancel_reason text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint uq_v2_material_orders_order_no unique (order_no),
  constraint ck_v2_material_orders_status
    check (status in ('sent', 'accepted', 'declined', 'partly_delivered', 'delivered', 'cancelled')),
  constraint ck_v2_material_orders_cancelled check (status <> 'cancelled' or cancelled_at is not null)
);
create index if not exists ix_v2_material_orders_project on siteops_v2.material_orders (project_id, delivery_date);
create index if not exists ix_v2_material_orders_vendor on siteops_v2.material_orders (vendor_id);

create table if not exists siteops_v2.material_order_items (
  id uuid primary key default gen_random_uuid(),
  order_id uuid not null references siteops_v2.material_orders(id) on delete cascade,
  material_id uuid references siteops_v2.materials(id) on delete set null,
  material_name text not null,
  unit text not null,
  specification text,
  quantity numeric(12, 2) not null,
  received_quantity numeric(12, 2),
  note text,
  position integer not null default 0,
  constraint ck_v2_material_order_items_quantity check (quantity > 0),
  constraint ck_v2_material_order_items_received check (received_quantity is null or received_quantity >= 0)
);
create index if not exists ix_v2_material_order_items_order on siteops_v2.material_order_items (order_id);

create table if not exists siteops_v2.material_order_files (
  id uuid primary key default gen_random_uuid(),
  order_id uuid not null references siteops_v2.material_orders(id) on delete cascade,
  file_id uuid not null references siteops_v2.file_objects(id) on delete cascade,
  uploaded_by uuid references users(id) on delete set null,
  created_at timestamptz not null default now()
);
create index if not exists ix_v2_material_order_files_order on siteops_v2.material_order_files (order_id);

-- Optional photos of a material, shown in the directory and when ordering.
create table if not exists siteops_v2.material_images (
  id uuid primary key default gen_random_uuid(),
  material_id uuid not null references siteops_v2.materials(id) on delete cascade,
  file_id uuid not null references siteops_v2.file_objects(id) on delete cascade,
  position integer not null default 0,
  uploaded_by uuid references users(id) on delete set null,
  created_at timestamptz not null default now()
);
create index if not exists ix_v2_material_images_material on siteops_v2.material_images (material_id);

alter table siteops_v2.materials enable row level security;
alter table siteops_v2.material_images enable row level security;
alter table siteops_v2.material_vendors enable row level security;
alter table siteops_v2.material_orders enable row level security;
alter table siteops_v2.material_order_items enable row level security;
alter table siteops_v2.material_order_files enable row level security;
