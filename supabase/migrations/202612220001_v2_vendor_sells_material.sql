-- Vendors that supply construction material.
--
-- A yes/no switch on the vendor profile ("Sells material?"). The Vendors
-- directory shows a "Supplies materials" badge for these vendors, and the
-- Material Directory offers only them when an order is placed. Off for every
-- existing vendor; staff turn it on per vendor.
--
-- Additive only: push this before deploying the code that reads it.

alter table siteops_v2.vendors
  add column if not exists sells_material boolean not null default false;

create index if not exists ix_v2_vendors_sells_material
  on siteops_v2.vendors (sells_material) where sells_material;
