---
title: Security
description: How the app handles data, secrets and access, its known limitations, and what to review before pointing it at real data.
sidebar_position: 3
---

This page summarises the repo's
[security policy](https://github.com/databricks-industry-solutions/office_of_cfo/blob/main/SECURITY.md),
which is the authoritative version and explains how to report a vulnerability.

## Data

All data is synthetic: the GL, subledgers, statements and 24 months of history are
generated. No customer data, personal data or proprietary information is included.
Once deployed, the app connects to real Databricks resources in your workspace, and
securing anything you point it at is your responsibility.

## Secrets

Configuration comes from environment variables and OAuth, and no secrets are
committed. Deployed on Databricks Apps, the app runs as its own service principal and
mints a fresh OAuth database credential for each Lakebase connection, so no Postgres
user or password is pinned in config.

## Access

- Databricks Apps signs viewers in and lets only users with `CAN USE` on the app open
  it, but the app doesn't act on the viewer's identity. Warehouse and Lakebase reads
  and writes run as the app's service principal. Genie is the one exception: it uses
  the viewer's token first.
- The persona switcher (CFO, Controller, Accountant) changes the navigation and data
  scope, and every read is filtered to that scope. It is not access control: the
  server checks that the persona is known, not who chose it.
- For production, enforce access at the data layer, with Unity Catalog fine-grained
  access control or row-level security in Lakebase.

## Known limitations

The security policy lists them in full. In short:
- persona scoping is not row-level security;
- adjustments in Lakebase have no full audit log;
- Genie spaces keep default permissions;
- AI Functions send prompts to shared model endpoints;
- credentials are not rotated;
- the demo reset route has no authorization check;
- competitor benchmarking sends a contact email to SEC EDGAR.

## Before you use real data

Work through the security policy's review checklist: authentication, data-level
access, secrets, audit logging, AI egress, and compliance with your data residency,
encryption and retention rules.
