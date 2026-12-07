---
title: Ad-hoc analysis samples
description: Sample workbooks for checking how the Ad-hoc analysis page infers column types and finance roles.
sidebar_position: 10
---

## What it does

`samples/adhoc-inference/` holds deterministic workbooks for the **Ad-hoc analysis**
page, which infers each uploaded column's data type and finance role. They're for
checking that inference by hand; setup doesn't deploy them.

| File | Layout |
|---|---|
| `clean-finance-flash.xlsx` and `.csv` | Flat, with canonical headers |
| `monthly-finance-pivot.xlsx` | Account × month pivot |
| `messy-finance-flash.xlsx` | Flat, with mixed types, empty cells, currency and invalid amounts |

Every file covers the periods 2026-06 and 2026-09.

## Regenerate them

```bash
cd app/frontend
npm run samples:adhoc
```

More: [samples/adhoc-inference/README.md](https://github.com/databricks-industry-solutions/office_of_cfo/blob/main/samples/adhoc-inference/README.md),
which lists the inference each file should produce.
