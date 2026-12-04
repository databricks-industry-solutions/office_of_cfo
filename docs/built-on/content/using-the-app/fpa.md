---
title: FP&A
description: Executive KPIs, variance, historical and market insights, scenario planning, concentration risk and competitor benchmarking.
sidebar_position: 3
---

| Topic | Pages |
|-------|--------|
| Overview | Executive KPIs: working capital (DSO, DPO, DIO, CCC) and the industry's headline tiles |
| Performance & Trends | Variance Analysis, Historical Insights, Market Insights |
| Risk & Insights | Scenario Planning, Concentration Risk |
| Competitors benchmarking | Peers suggested for your company, their public filings, curated metrics and an AI note |

**Variance Analysis** compares the income statement, balance sheet and cash-flow
statement against budget, the prior period or the prior year, with driver
breakdowns, commentary and a visual dashboard.

**Historical Insights** shows how this month compares with history:

- KPI trend explorer (month on month and year on year)
- A normal range from the trailing average, with a z-score flag
- Area leaderboard (best and worst month on month)
- CCC drivers (DSO + DIO − DPO) with CCC overlaid
- Seasonality heatmap
- An `ai_query` narrative based on the computed metrics (left out when `ai_query` isn't available)

**Market Insights** shows commodity, macro and sector signals and driver
sensitivities, and links into Scenario Planning.

**Scenario Planning** projects P&L and cash from driver levers. You can draft,
commit and publish plans, and compare eligible plans with the baseline.

**Concentration Risk** is the live exposure graph. **Competitors benchmarking**
asks the model (`ai_query`) for the listed peers of the company you named at
install, keeps those whose public XBRL filings (ESEF or SEC EDGAR) yield metrics,
and benchmarks them. You can also search for any listed company by name or ticker.

Three more pages are built but hidden from the navigation: Payment Behaviour,
Stress Test and Inventory Exposure. Their APIs still work, and the generator still
builds the payment-behaviour profiles.
