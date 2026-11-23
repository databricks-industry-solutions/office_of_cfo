---
title: Tenant isolation
description: How one partner deployment keeps each client's data, users and compute apart.
sidebar_position: 2
---

This page is an outline. Each section says what it will cover. It follows the
Partner Well-Architected Framework's
[Unity Catalog Governance](https://databrickslabs.github.io/partner-architecture/built-on/architecture/governance)
page.

## The isolation boundaries in this app

What keeps one client apart from another: identity (the app's service principal),
data, the Lakebase project, compute, and the Genie spaces and dashboards.

## One client per catalog

Giving each client its own catalog with `--var catalog=`, and binding that catalog
to the workspaces that may use it.

## Multi-tenant patterns

Schema per client, shared tables, table per client and a hybrid of these, and
which of them the app supports.

## Access control

View-based access, row- and column-level security, and the app's own permissions.

## What the industry switch is not

The `X-Industry` header selects which industry's demo data the app shows. It is not
a boundary between clients.

## Audit and lineage

How Unity Catalog's audit logs and lineage show who read or changed each client's
data.

## Decision framework

Choosing an isolation pattern for a client.
