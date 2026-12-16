"""AI ROI engine: every AI ROI calculation, rule and explanation, in one place.

Spec: ``docs/superpowers/specs/2026-10-28-ai-roi-engine-design.md``.

Pure: the engine reads nothing, writes nothing and never sees an industry or the demo calendar. It takes fact
rows (``facts.Fact``, seed months), a ``Basis`` (the parameters, the month in close, the projects not live yet)
and plain lookups, and returns numbers, ``{"value": x}`` / ``{"value": None, "na": reason}`` and plain dicts.
It imports only the standard library and itself (``test_ai_roi_engine_purity`` checks), so the app, the seed
and the Genie build can all load it.

The API (``server.ai_roi``) reads, cuts to the selection's months, calls the engine and shapes the payload;
a threshold or a rule anywhere else is a review finding.

- ``params``: every threshold and constant, with its default, unit and meaning
- ``basis``: what every rule needs besides the rows
- ``periods``: month arithmetic on "YYYY-MM"
- ``facts``: the fact-row contract and its predicates
- ``measures``: the metric-view measures, one function each
- ``forecast``: token spend, project cost and benefit forecasts as fact-like rows
- ``breakeven``: lifetime series, breakeven month, payback
- ``status``: phase, status, flags
- ``portfolio``: a project's year to date, last three months, forward view and figures; the buckets
- ``headline``: the headline's composite figures, the full year, the month points, data quality
- ``spend``: spend vs plan, the buckets, coverage, contribution and the target mix
- ``mix``: token spend by model maker and by model tier; what a different model mix would cost
- ``benefits``: approved benefits against plan by type, project and month; uplift and context
- ``checks``: a claim's checks, totals and the margin uplift counts at
"""
