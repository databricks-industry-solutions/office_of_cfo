---
title: Tenant onboarding
description: Adding a client and its users, upgrading a client and removing one.
sidebar_position: 3
---

This page is an outline. Each section says what it will cover. It follows the
Partner Well-Architected Framework's
[Customer and User Onboarding](https://databrickslabs.github.io/partner-architecture/built-on/operations/onboarding)
page.

## Design principles

Onboarding a client and onboarding its users as separate workflows, with access
granted to groups rather than to individuals.

## Client onboarding

The groups for the CFO, Controller and Accountant personas, the client's data
(its catalog and seed), the pre-configured compute (SQL warehouse and Lakebase),
and one bundle target per client.

## User onboarding

Connecting the client's identity provider and assigning users to groups.

## Upgrading and offboarding a client

Rolling out a new version to a client, and removing a client with `--teardown`.

## Checklists

A client onboarding checklist and a user onboarding checklist.
