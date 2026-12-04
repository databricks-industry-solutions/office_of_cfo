"""Per-industry AI ROI demo profiles: projects (desks in capmarkets), model services, PT, scale.

Every industry uses the same template (same slots, launches, BU shares, tags and
attribution paths); only codes, names and scale targets differ, as data.
Business lines are baseline names (``Products`` / ``Services`` /
``Shared Services``) and are relabelled at write time.
"""
from __future__ import annotations

from dataclasses import dataclass

Tag = tuple[str | None, str | None, str | None]   # (BU, business line, project) request tags


@dataclass(frozen=True)
class BenefitStream:
    benefit_type: str                # revenue_uplift | cost_reduction | productivity | losses_avoided
    subtype: str | None              # productivity: headcount_reduction | hiring_savings | time_saved
    share: float                     # of the project's counted benefit (context streams: of the same base)
    evidence: str                    # metered | attested | modelled
    accounts: tuple[str, ...] = ()   # cost / headcount reduction: candidate GL accounts, in order


@dataclass(frozen=True)
class Project:
    code: str
    name: str
    launch_period: str
    customer_facing: bool
    bu_shares: dict[str, float]      # BU-id -> share of the project's usage / benefit; may span BUs
    business_line: str               # baseline name
    has_project_cost: bool = True    # False exercises the n/a path
    shared_cost_share: float = 0.0   # part of project cost with no single BU
    owner: str | None = None
    benefit_multiple: float = 2.0    # relative benefit / token spend at maturity (scaled to the group target)
    realisation: float = 1.0         # realised / plan
    streams: tuple[BenefitStream, ...] = ()
    phase: str | None = None         # register phase (PMO stage gate); None = derived from the dates
    ramp_up_months: int | None = None    # from the business case; None = the setting
    planned_token_share: float = 0.0     # not yet live at the close: planned share of the programme's run rate


@dataclass(frozen=True)
class ModelService:
    name: str
    kind: str                        # 'hosted' | 'external'
    model: str
    tag_bu: str | None
    tag_line: str | None
    tag_project: str | None
    weight: float                    # relative share of the industry's pay-per-token spend
    request_tag_mix: dict[Tag, float] | None = None   # shared services: token share per request-tag triple


@dataclass(frozen=True)
class PTEndpoint:
    endpoint_id: str
    name: str
    capacity_share: float            # share of the industry's PT capacity spend
    tag_bu: str | None
    tag_project: str | None          # None / None = shared
    served_by: tuple[str, ...]       # hosted model services routing traffic to it


@dataclass(frozen=True)
class Scale:
    token_pct_revenue: float         # run-rate token spend at the seed close, as a share of revenue
    customer_facing_share: float     # share of token spend on customer-facing projects
    pt_share: float                  # PT share of token spend at the seed close
    no_project_share: float          # share of token spend without a project code
    other_spend_multiple: float      # lifetime other project spend / annual token spend
    rotu_band: tuple[float, float]   # group Return on Tokens Used at the seed close
    revenue_uplift_share: float      # target share of benefits from revenue uplift (Task 0, revised 20 Oct)
    loaded_cost_fte: float = 120_000.0   # annual loaded cost per FTE (no headcount in the GL)
    productivity_share: float = 0.15     # target share of benefits from headcount reduction + hiring savings
    losses_avoided_share: float = 0.0    # losses avoided (context) as a share of the stream's base
    uplift_margin_rate: float = 0.5      # contribution margin on uplift revenue (capped by the GL's gross margin)


@dataclass(frozen=True)
class AiRoiProfile:
    prefix: str
    projects: list[Project]
    services: list[ModelService]
    pt_endpoints: list[PTEndpoint]
    scale: Scale


# --- shared template ---------------------------------------------------------
# slot -> (launch, customer_facing, bu_shares, business_line, has_project_cost, shared_cost_share)
_PROJECT_SLOTS = {
    "01": ("2024-10", True, {"BU-100": 0.7, "BU-200": 0.3}, "Services", True, 0.0),
    "02": ("2025-01", False, {"BU-100": 1.0}, "Products", True, 0.0),
    "03": ("2024-11", False, {"BU-100": 0.5, "BU-200": 0.25, "BU-300": 0.15, "BU-400": 0.1},
           "Shared Services", True, 0.3),
    "04": ("2025-07", False, {"BU-200": 0.75, "BU-900": 0.25}, "Shared Services", True, 0.0),
    "05": ("2025-04", True, {"BU-300": 1.0}, "Services", True, 0.0),
    "06": ("2025-02", False, {"BU-400": 1.0}, "Products", False, 0.0),
    "07": ("2026-01", False, {"BU-300": 1.0}, "Services", True, 0.0),
    "08": ("2026-08", False, {"BU-200": 1.0}, "Products", True, 0.0),     # in build at the close
}
# per-industry realisation, so each industry has its own at-risk project and breakeven story
# (the template's 04 at 0.60 stays the at-risk one in software)
_REALISATION = {
    "consumer": {"03": 0.45, "04": 0.85},
    "fsi": {"05": 0.50, "04": 0.90},
    "energy": {"02": 0.45, "04": 0.85},
    "capmarkets": {"01": 0.60, "04": 0.90},
}

# slot -> (register phase, planned token share): only for projects not live at the close
_PLANNED_SLOTS = {"08": ("build", 0.06)}

# slot -> (benefit multiple, realisation, streams). Each family (uplift, productivity, cost reduction) is
# scaled to its share of the group target; within a family, shares weigh projects and streams. Bounded
# streams (cost / headcount reduction) claim only within the measured GL change; what they can't claim
# moves to the project's uplift (or hiring savings where the BU has no revenue).
_S = BenefitStream
_BENEFIT_SLOTS = {
    "01": (4.0, 1.05, (_S("revenue_uplift", None, 0.5, "metered"), _S("revenue_uplift", None, 0.35, "attested"),
                       _S("cost_reduction", None, 0.15, "metered", ("67000", "63000")))),
    "02": (3.0, 0.90, (_S("revenue_uplift", None, 1.0, "modelled"),)),
    "03": (2.0, 0.85, (_S("productivity", "hiring_savings", 0.8, "attested"),
                       _S("revenue_uplift", None, 0.2, "modelled"),
                       _S("productivity", "time_saved", 0.5, "modelled"))),
    "04": (2.0, 0.60, (_S("cost_reduction", None, 0.4, "metered", ("67000", "63000", "62000")),
                       _S("productivity", "hiring_savings", 0.3, "modelled"),
                       _S("productivity", "headcount_reduction", 0.3, "attested", ("66000", "60000")),
                       _S("productivity", "time_saved", 0.5, "modelled"))),
    "05": (5.0, 1.10, (_S("revenue_uplift", None, 0.6, "metered"), _S("revenue_uplift", None, 0.4, "modelled"))),
    "06": (3.0, 0.95, (_S("productivity", "headcount_reduction", 0.4, "metered", ("66000",)),
                       _S("revenue_uplift", None, 0.6, "attested"),
                       _S("losses_avoided", None, 1.0, "metered"))),
    # ramping up and on plan: net return negative early on, as its business case expects
    "07": (2.5, 0.90, (_S("revenue_uplift", None, 1.0, "modelled"),)),
    "08": (3.0, 1.00, (_S("productivity", "hiring_savings", 1.0, "attested"),)),
}

# (suffix, kind, model, tag_bu, tag_line, tag_project slot, weight, request_tag_mix with slots)
# Models from catalogue.MODELS. A workload served by more than one model is one service per model, with the same
# tags and request-tag mix, so the workload's weight (and its spend by unit and project) is the services' sum.
_CODE_MIX = {("BU-100", "Products", "03"): 0.6, ("BU-200", "Products", "03"): 0.2,
             ("BU-300", "Services", "03"): 0.1, (None, None, "03"): 0.1}
_COPILOT_MIX = {("BU-200", "Shared Services", "04"): 0.5, ("BU-900", "Shared Services", "04"): 0.2,
                ("BU-100", "Products", "02"): 0.2, (None, None, None): 0.1}
_GENERAL_MIX = {("BU-100", "Products", None): 0.3, ("BU-400", "Products", None): 0.2,
                ("BU-300", "Services", "99"): 0.1, ("BU-300", "Services", "07"): 0.2, (None, None, None): 0.2}
_SERVICE_SLOTS = [
    ("p01_agent", "hosted", "databricks-llama-4-maverick", "BU-100", "Services", "01", 0.22, None),
    ("p01_agent_eu", "hosted", "databricks-claude-sonnet-5-5", "BU-200", "Services", "01", 0.08, None),
    ("code_assist", "hosted", "databricks-claude-fable-5-1", None, None, "03", 0.11, _CODE_MIX),
    ("code_assist_fast", "hosted", "databricks-gpt-oss-120b", None, None, "03", 0.03, _CODE_MIX),
    ("copilot", "external", "gpt-6-1-sol", None, None, None, 0.05, _COPILOT_MIX),
    ("copilot_research", "external", "gpt-6-astra", None, None, None, 0.07, _COPILOT_MIX),
    ("bu300_assistant", "hosted", "databricks-kimi-k3", "BU-300", "Services", None, 0.08, None),
    ("p05_assistant", "hosted", "databricks-gemini-4-argon", "BU-300", "Services", "05", 0.09, None),
    ("p05_assistant_reasoning", "hosted", "databricks-grok-4-7", "BU-300", "Services", "05", 0.05, None),
    ("p06_extract", "external", "claude-haiku-5-5", "BU-400", "Products", "06", 0.03, None),
    ("p06_extract_flash", "external", "gemini-3-8-flash", "BU-400", "Products", "06", 0.02, None),
    ("p06_extract_nano", "external", "gpt-6-luna", "BU-400", "Products", "06", 0.02, None),
    ("general", "hosted", "databricks-gpt-oss-120b", None, None, None, 0.08, _GENERAL_MIX),
    ("general_flash", "hosted", "databricks-deepseek-v4-1-flash-1017", None, None, None, 0.04, _GENERAL_MIX),
    ("general_small", "hosted", "databricks-gemma-3-12b", None, None, None, 0.03, _GENERAL_MIX),
]

# per-industry split of a workload between its models (same tags, same total weight, so spend by unit and project
# holds): each industry's model mix tells its own story. Code assist: the premium model against the economy one;
# copilot: the mid-range model against the premium research one.
_WORKLOAD_SPLIT = {
    "software": {"code_assist": 0.135, "code_assist_fast": 0.005, "copilot": 0.02, "copilot_research": 0.10},
    "capmarkets": {"code_assist": 0.135, "code_assist_fast": 0.005, "copilot": 0.005, "copilot_research": 0.115},
    "fsi": {"code_assist": 0.04, "code_assist_fast": 0.10, "copilot": 0.08, "copilot_research": 0.04},
    "energy": {"code_assist": 0.025, "code_assist_fast": 0.115, "copilot": 0.10, "copilot_research": 0.02},
    "consumer": {"code_assist": 0.02, "code_assist_fast": 0.12, "copilot": 0.10, "copilot_research": 0.02},
}

# (suffix, capacity_share, tag_bu, tag_project slot, served_by service suffixes): an endpoint serves one model, of
# a family provisioned throughput supports (catalogue.PT_FAMILIES), so its services share that model
_PT_SLOTS = [
    ("pt-dedicated", 0.55, "BU-100", "01", ("p01_agent",)),
    ("pt-shared", 0.45, None, None, ("code_assist_fast", "general")),
]

# --- per-industry data ---------------------------------------------------------
# prefix, code stem, project names (slots 01..07), owners
_NAMES = {
    "consumer": ("cg", "PRJ-CG-", ["Shopper assistant", "Demand-sensing model", "Code assist",
                                   "Finance copilot", "Product content generator",
                                   "Trade-promotion optimiser", "Supplier-risk pilot", "Demand-planning agent"]),
    "software": ("sw", "PRJ-SW-", ["Service agent", "Renewal-risk model", "Code assist",
                                   "Finance copilot", "In-product assistant",
                                   "Support ticket triage", "Contract review pilot", "Pricing agent"]),
    "fsi": ("fs", "PRJ-FS-", ["Client service agent", "Credit-risk early warning", "Code assist",
                              "Finance copilot", "Mortgage advice assistant",
                              "KYC document review", "Fraud-alert triage pilot", "AML investigation assistant"]),
    "energy": ("en", "PRJ-EN-", ["Customer service agent", "Load-forecasting model", "Code assist",
                                 "Finance copilot", "Billing query assistant",
                                 "Asset-maintenance planner", "Trading research pilot", "Outage response assistant"]),
    "capmarkets": ("cm", "DSK-CM-", ["ETF desk", "Fixed income desk", "Engineering & quant tooling",
                                     "Finance & control", "Client RFQ desk",
                                     "Surveillance & compliance", "Options desk", "Digital assets desk"]),
}
_OWNERS = ["Head of Customer Operations", "Chief Commercial Officer", "CTO", "CFO",
           "Head of Digital", "COO", "Head of Strategy", "Head of Data & AI"]

_SCALE = {   # token % revenue and customer-facing share from the spec's "Scale" table
    # uplift margin: what an extra dollar of revenue earns after variable cost, by industry (not the GL's
    # gross margin, which the shared baseline GL puts near 88% everywhere)
    "consumer": Scale(0.0015, 0.30, 0.25, 0.18, 1.5, (1.0, 3.0), 0.78, 85_000, uplift_margin_rate=0.40),
    "energy": Scale(0.0015, 0.30, 0.25, 0.18, 1.5, (1.0, 3.0), 0.78, 110_000, uplift_margin_rate=0.25),
    "fsi": Scale(0.0025, 0.40, 0.25, 0.18, 1.5, (1.0, 3.0), 0.78, 120_000, losses_avoided_share=0.15,
                 uplift_margin_rate=0.60),
    "capmarkets": Scale(0.0030, 0.60, 0.32, 0.18, 1.5, (1.0, 3.0), 0.78, 160_000, losses_avoided_share=0.15,
                        uplift_margin_rate=0.55),
    "software": Scale(0.0050, 0.60, 0.32, 0.18, 1.5, (1.5, 2.5), 0.78, 140_000, uplift_margin_rate=0.75),
}


def _build(industry: str) -> AiRoiProfile:
    prefix, stem, names = _NAMES[industry]

    def code(slot: str | None) -> str | None:
        return None if slot is None else f"{stem}{slot}"

    projects = [
        Project(f"{stem}{slot}", names[i], launch, cf, dict(bus), line, has_cost, shared, _OWNERS[i],
                _BENEFIT_SLOTS[slot][0], _REALISATION.get(industry, {}).get(slot, _BENEFIT_SLOTS[slot][1]),
                _BENEFIT_SLOTS[slot][2], phase=_PLANNED_SLOTS.get(slot, (None, 0.0))[0],
                planned_token_share=_PLANNED_SLOTS.get(slot, (None, 0.0))[1])
        for i, (slot, (launch, cf, bus, line, has_cost, shared)) in enumerate(_PROJECT_SLOTS.items())
    ]
    services = [
        ModelService(f"{prefix}.ai.{suffix}", kind, model, bu, line, code(proj),
                     _WORKLOAD_SPLIT.get(industry, {}).get(suffix, weight),
                     None if mix is None else {(b, ln, code(p)): s for (b, ln, p), s in mix.items()})
        for suffix, kind, model, bu, line, proj, weight, mix in _SERVICE_SLOTS
    ]
    pt = [
        PTEndpoint(f"{prefix}-{suffix}", f"{prefix}-{suffix}", share, bu, code(proj),
                   tuple(f"{prefix}.ai.{s}" for s in served))
        for suffix, share, bu, proj, served in _PT_SLOTS
    ]
    return AiRoiProfile(prefix, projects, services, pt, _SCALE[industry])


PROFILES: dict[str, AiRoiProfile] = {ind: _build(ind) for ind in _NAMES}
