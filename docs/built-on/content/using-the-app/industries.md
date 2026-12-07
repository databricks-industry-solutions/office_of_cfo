---
title: Five industries
description: The five synthetic industries, what each one has of its own, and the modules they share.
sidebar_position: 1
---

The app serves five industries, each with synthetic FY2025 figures. Each one is a
generic company of its type. Its headline figures are illustrative and don't
match any real company's reported results.

| id | label | basis |
|------------|---------------------|--------------------|
| `consumer` | Consumer Goods | Global home & personal care and foods group |
| `software` | Software & SaaS | Global enterprise SaaS vendor |
| `fsi` | Financial Services | European retail & wholesale bank |
| `energy` | Energy & Utilities | Integrated energy company (USD) |
| `capmarkets` | Capital Markets | Global ETP market maker |

Each industry has its own data (`{catalog}.{industry}_{raw,close,serving,ops}`),
its own Lakebase database (`close_{industry}`) and its own headline KPIs. All
industries share the same pages, and you switch between them in **Settings**.

**Month-End Close** and **FP&A** are the two working modules. Treasury and Tax
appear in the module bar as placeholders. The command palette (⌘/) and the
**Genie** window are available from every page.
