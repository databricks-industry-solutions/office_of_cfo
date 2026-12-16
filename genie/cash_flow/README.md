# Cash Flow Forecasting Genie spaces

One Genie space per industry that answers plain-language questions about the cash
forecast: where cash lands over the next 13 weeks, the monthly outlook to fiscal
year-end, what drives it, how accurate it is and how much stress it can take. Ask
Genie uses it on the **Cash Flow** and **13-Week Cash** pages (`topic: "cash"`);
every other page keeps the close space.

## Why tables

Genie only answers from tables, and the forecasts are computed by the app at request
time. `refresh_tables.py` runs the app's own engines and writes their output to
`office_of_cfo.<industry>_serving`, so Genie's numbers match the pages to the cent:

| Table | Answers |
|---|---|
| `cash_13w_weekly` | cash by week, lowest week, headroom to minimum, likely range |
| `cash_13w_lines` | what drives a week: receipts, suppliers, payroll, tax, rent, interest, capex |
| `cash_13w_invoices` | who pays / gets paid when, overdue items, confidence |
| `cash_13w_drivers` | each customer's and supplier's payment habit |
| `cash_13w_accuracy` | backtest: error by week, chip hit rates, days off, AI vs due date |
| `cash_13w_stress_limits` | how late / how big a shock can be before cash breaches minimum |
| `cash_monthly_forecast` | monthly cash to year-end, cash bridge, WC drivers, 13-week tie-out |

What-ifs (a custom shock or minimum cash) and saved scenarios are not in the tables;
Genie answers from the stored breaking points and points to the Cash stress panel.

## Run

```bash
python genie/cash_flow/refresh_tables.py all     # after a reseed or an engine change
python genie/cash_flow/build.py all              # writes generated/<industry>.serialized_space.json
python genie/cash_flow/deploy.py all             # create/update spaces, grant the app SPs CAN RUN
```

`scripts/setup.py` runs all three (its `cash_genie` step) and hands the space ids to the
app as `GENIE_CASH_SPACE_ID_<INDUSTRY>`. Run by hand, `deploy.py` records them in the file
`CFO_CASH_ASSETS_FILE` names (its `app_env` block is that env list). Dates are on the seed
calendar like every other table; the app shifts ISO dates in Genie answers for display.
