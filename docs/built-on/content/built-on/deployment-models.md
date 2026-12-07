---
title: Deployment models
description: Partner Hosted or Customer Managed, and how a partner places clients in a shared workspace or a workspace of their own.
sidebar_position: 1
---

This page is an outline. Each section says what it will cover. It follows the
Partner Well-Architected Framework's
[Deployment Models](https://databrickslabs.github.io/partner-architecture/built-on/deployment-models),
[Partner Hosted (SaaS)](https://databrickslabs.github.io/partner-architecture/built-on/deployment-models/partner-hosted)
and [SaaS Workspace Models](https://databrickslabs.github.io/partner-architecture/built-on/deployment-models/workspace-models)
pages.

## Overview

The two ways to run the app: Partner Hosted, where a partner runs it on its own
Databricks account for many clients, and Customer Managed, where each client
installs it in its own workspace, as `scripts/setup.py` does today.

## Comparison

The two models side by side: who owns the workspace, the data and the compute,
and who operates upgrades.

## Choosing a model

The questions that decide between Partner Hosted and Customer Managed.

## Workspace tenancy models

The three ways to place clients under Partner Hosted: one workspace per client, a
multi-tenant workspace shared by many clients, and the hybrid of a shared
workspace for most clients with dedicated workspaces for larger ones.

## Tenancy consideration factors

What decides where a client goes: regulation and data residency, data volume,
contract terms, cost and operating effort.

## Application architecture

What each part of the app (catalog, app and its service principal, Lakebase
project, SQL warehouse, Genie spaces and dashboards) becomes under each model.
