# Orders Database Source

## Purpose

This PostgreSQL database simulates the retailer's operational order-management
source.

It is a source system, not the analytical destination.

## Tables

- `commerce.orders`
- `commerce.order_lines`

## Incremental extraction

Both tables expose an indexed `updated_at` column.

The initial portfolio extractor will use a compound boundary:

- `updated_at`
- business primary key

Using only `updated_at > previous_watermark` is unsafe because multiple records
can share the same timestamp.

## Data characteristics

The seed data is deterministic and synthetic.

It contains no real customer, commercial or personal data.

## Reliability behaviour demonstrated

- Database constraints
- Referential integrity
- Deterministic reset
- Incremental inserts
- Incremental updates
- Idempotent mutation replay
- Indexed extraction watermark

## Local connection

- Host: `localhost`
- Port: `5433`
- Database: `supplyshield_orders`
- User: `supplyshield`

The password in `.env.example` is deliberately local-only and must never be
used for cloud deployment.
