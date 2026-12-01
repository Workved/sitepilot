-- WhatsApp welcome message: the one-time "set your password" link a new
-- Project Manager or Supervisor gets in their welcome message.
--
-- Only a SHA-256 hash of the token is stored. The token itself is minted at
-- send time (app/services/account_setup.py), goes into the WhatsApp message
-- and nowhere else, so nothing in the database can be replayed as a link.
-- A new token for a user replaces any unused older one; a token works once
-- and for 7 days.
--
-- Additive only - safe to apply before the code that uses it is deployed.

create table if not exists siteops_v2.account_setup_tokens (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references users(id) on delete cascade,
  token_hash text not null,
  expires_at timestamptz not null,
  used_at timestamptz,
  created_at timestamptz not null default now(),
  constraint uq_v2_account_setup_tokens_token_hash unique (token_hash)
);

create index if not exists ix_v2_account_setup_tokens_user
  on siteops_v2.account_setup_tokens(user_id);

alter table siteops_v2.account_setup_tokens enable row level security;
revoke all on table siteops_v2.account_setup_tokens from anon, authenticated;
