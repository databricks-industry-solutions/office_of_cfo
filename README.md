# Office of the CFO

A month-end close and FP&A app for finance teams, built on Databricks. It runs as
one Databricks App (React and FastAPI), comes with sample data for five
industries, and installs into your own workspace with one command.

Many finance teams run the close on spreadsheets that are hard to inventory,
validate or trace. This solution moves those spreadsheets, and every subledger
feed, onto one governed platform in Unity Catalog. Data-quality checks catch
reconciliation breaks and propose repairs for someone to approve. The trial
balance is computed from the governed data whenever it is read. Accountants post
adjustments in the app instead of in Excel, and controllers approve them. The CFO
asks questions in plain language through Genie, and every number traces back to
its source. On top of the close, the FP&A pages use 24 months of governed history
for trends, variance, scenarios and peer benchmarking.

**Documentation: [databricks-industry-solutions.github.io/office_of_cfo](https://databricks-industry-solutions.github.io/office_of_cfo/)** covers what's in the
app, the full install, how it works, the architecture, development and partner
deployment.

![Close Dashboard: go/no-go, close progress, data-quality checks and task breakdown](docs/built-on/static/img/screenshots/close-dashboard.png)

## Quick start

```bash
git clone https://github.com/databricks-industry-solutions/office_of_cfo.git office-of-cfo && cd office-of-cfo
databricks auth login --host https://<your-workspace-url> --profile my-workspace
uv run scripts/setup.py --profile my-workspace --company "<your company>"
```

`--company` is your company's name. The app shows it in the top bar, and the
Competitors benchmarking page asks the model for that company's listed peers. No
company is built into the code. If you leave `--company` out, setup asks for it.
Setup saves the name, so later runs reuse it. To change it, run setup again with
`--company "<new name>" --only app`.

What you need first and the guided install with Genie Code are in
[Get started](https://databricks-industry-solutions.github.io/office_of_cfo/docs/get-started);
configuration, removal and troubleshooting are in
[Configure and operate](https://databricks-industry-solutions.github.io/office_of_cfo/docs/operate).

## Roadmap

Approved items and their target quarter. Status as of 2026-10-21; targets are
indicative and may move.

### Q4 2026

| Item | Area | Status |
|---|---|---|
| **AI ROI: Return on Tokens Used (ROTU)**: AI spend by business unit and project from Unity AI Gateway, benefits with evidence levels, break-even and portfolio view | New module | In development |
| **Cash flow forecasting**: driver-based forecast, single currency first | FP&A | In development |
| **Forecast accuracy**: track forecast vs actuals accuracy over time | FP&A | Planned |
| **Connected planning & budgeting**: extend forecast vs actuals into planning and budgets | FP&A | Planned |
| **Architecture diagram** of the solution | Docs | In development |
| **Minimum data requirements**: the key data needed to power the core features | Docs | In development |

## Contributing

1. **git clone** this project locally
2. Utilize the Databricks CLI to test your changes against a Databricks workspace of your choice
3. Contribute to repositories with pull requests (PRs), ensuring that you always have a second-party review from a capable teammate

## 📄 Third-Party Package Licenses

&copy; 2025 Databricks, Inc. All rights reserved. The source in this project is provided subject to the Databricks License [https://databricks.com/db-license-source]. All included or referenced third party libraries are subject to the licenses set forth below.

Only dependencies that are **actually distributed** in the published app are listed — the single-page frontend (built from `app/frontend/` by the Databricks Apps runtime on deploy) and the offline Python wheelhouse (`app/wheels/`). Build- and test-only tooling (Vite, TypeScript, Vitest, Playwright, PostCSS, Autoprefixer) is not shipped and is not listed. Full per-package attribution (version, project URL, copyright) is in [`NOTICE.md`](NOTICE.md).

| Package | License | Copyright |
|---------|---------|-----------|
| FastAPI | MIT | 2018 Sebastián Ramírez |
| Pydantic | MIT | 2017-present Pydantic Services Inc. and contributors |
| Uvicorn | BSD 3-Clause | 2017-present Encode OSS Ltd. |
| python-multipart | Apache 2.0 | 2012 Andrew Dunham |
| Databricks SDK for Python | Apache 2.0 | 2023 Databricks, Inc. |
| psycopg (binary, pool) | LGPL v3.0 &sup1; | 2020 The Psycopg Team |
| React / React DOM | MIT | Meta Platforms, Inc. and affiliates |
| Framer Motion | MIT | 2018 Framer B.V. |
| clsx | MIT | Luke Edwards |
| tailwind-merge | MIT | 2021 Dany Castillo |
| jsPDF | MIT | 2010-2021 James Hall and contributors; yWorks GmbH |
| jspdf-autotable | MIT | 2014 Simon Bengtsson |
| html2canvas | MIT | 2012 Niklas von Hertzen |
| canvg | MIT | 2010 Gabe Lerner and contributors |
| react-force-graph-2d / force-graph | MIT | 2018 Vasco Asturiano |
| d3-force-3d | MIT | 2010-2016 Michael Bostock; Vasco Asturiano |
| d3-sankey | BSD 3-Clause | 2015 Mike Bostock |
| lucide-react | ISC | 2022 Lucide Contributors |
| SheetJS (xlsx) | Apache 2.0 | 2012-present SheetJS LLC |
| DOMPurify | MPL-2.0 OR Apache 2.0 | 2015 Mario Heiderich |

&sup1; psycopg (LGPL v3.0) is distributed unmodified and dynamically linked / imported as a library, satisfying the LGPL distribution conditions. See the LGPL compliance note in [`NOTICE.md`](NOTICE.md).
