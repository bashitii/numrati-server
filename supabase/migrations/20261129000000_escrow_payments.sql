-- Escrow payments ("Buy safely")
--
-- The buyer pays through Numrati and the money is held. The seller only gets it after the
-- plate is officially transferred at DVLD and an admin checks the new ownership document.
-- If the transfer doesn't happen before the deadline (7 days), the buyer gets a full refund.
--
-- Phase 1 (capstone): the payment is simulated, no real money moves, and an admin confirms
-- the transfer by hand. Phase 2: confirm the transfer automatically through Sanad / DVLD.
--
--   held          buyer paid, waiting for the DVLD transfer
--   under_review  buyer or seller uploaded the new ownership document, admin is checking it
--   released      admin approved, money sent to the seller (minus the Numrati fee), plate sold
--   refunded      admin rejected, or the deadline passed, money back to the buyer
create table public.escrow_payments (
  id uuid primary key default gen_random_uuid(),
  plate_id uuid not null references public.plates (id) on delete cascade,
  buyer_id uuid not null references public.profiles (id) on delete cascade,
  seller_id uuid not null references public.profiles (id) on delete cascade,
  amount integer not null check (amount between 1 and 50000000),
  fee integer not null default 0 check (fee >= 0),
  payment_method text not null default 'card' check (payment_method in ('card', 'cliq')),
  status text not null default 'held' check (status in ('held', 'under_review', 'released', 'refunded')),
  document_path text,
  document_uploaded_by uuid references public.profiles (id) on delete set null,
  document_note text check (char_length(document_note) <= 500),
  admin_note text check (char_length(admin_note) <= 500),
  reviewed_by uuid references public.profiles (id) on delete set null,
  deadline_at timestamptz not null default now() + interval '7 days',
  paid_at timestamptz not null default now(),
  document_at timestamptz,
  closed_at timestamptz,
  created_at timestamptz not null default now(),
  check (buyer_id <> seller_id)
);
-- Only one open payment per plate: once someone pays, the plate is reserved for them
create unique index escrow_one_open_per_plate on public.escrow_payments (plate_id) where status in ('held', 'under_review');
create index escrow_buyer_idx on public.escrow_payments (buyer_id, created_at desc);
create index escrow_seller_idx on public.escrow_payments (seller_id, created_at desc);
create index escrow_status_idx on public.escrow_payments (status, created_at);

alter table public.escrow_payments enable row level security;
revoke all on public.escrow_payments from anon, authenticated;

-- New notification type for escrow updates
alter table public.notifications drop constraint notifications_type_check;
alter table public.notifications add constraint notifications_type_check check (type in (
  'message', 'favorite', 'price_change', 'purchase_request', 'purchase_update',
  'listing_approved', 'listing_rejected', 'listing_suspended',
  'verification_approved', 'verification_rejected', 'report_update', 'account_banned',
  'escrow_update'
));
