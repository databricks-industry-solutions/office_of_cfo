"""AI ROI API (the CFO lens) over the active industry's serving schema; payloads from ``ai_roi.service``."""
# ruff: noqa: B008
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, Field

from ..ai_roi import claims
from ..ai_roi import service as v2
from ..ai_roi.errors import SelectionError, Unavailable
from ..personas import persona_label

router = APIRouter(prefix="/ai-roi", tags=["AI ROI"])


def _selection_params(
    scope_type: str | None = Query(default=None),
    scope_id: str | None = Query(default=None, max_length=128),
    project: str | None = Query(default=None, max_length=64),
    period: str | None = Query(default=None, max_length=7),
    window: str | None = Query(default=None, max_length=8),
    compare: str | None = Query(default=None, max_length=16),
    start: str | None = Query(default=None, max_length=7),
) -> dict:
    return {"scope_type": scope_type, "scope_id": scope_id, "project": project, "period": period,
            "window": window, "compare": compare, "start": start}


def _serve(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except SelectionError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Unavailable as e:
        if e.code == "org":                 # transient: the org can't be read right now
            raise HTTPException(status_code=503, detail=str(e)) from e
        return {"available": False, "reason": str(e), "code": e.code}


@router.get("/selection")
def v2_selection():
    return _serve(v2.selection_options)


@router.get("/summary")
def v2_summary(params: dict = Depends(_selection_params)):
    return _serve(v2.summary, **params)


@router.get("/breakeven")
def v2_breakeven(params: dict = Depends(_selection_params)):
    return _serve(v2.breakeven, **params)


@router.get("/portfolio")
def v2_portfolio(params: dict = Depends(_selection_params)):
    return _serve(v2.portfolio, **params)


@router.get("/contribution")
def v2_contribution(by: str = Query(default="entity", max_length=8), params: dict = Depends(_selection_params)):
    return _serve(v2.contribution, by=by, **params)


@router.get("/evolution")
def v2_evolution(params: dict = Depends(_selection_params)):
    return _serve(v2.evolution, **params)


@router.get("/ai-spend")
def v2_ai_spend(params: dict = Depends(_selection_params)):
    return _serve(v2.ai_spend, **params)


@router.get("/ai-spend/mix-simulation")
def v2_mix_simulation(mix: str | None = Query(default=None, max_length=64),
                      params: dict = Depends(_selection_params)):
    return _serve(v2.mix_simulation, mix=mix, **params)


@router.get("/benefits")
def v2_benefits(params: dict = Depends(_selection_params)):
    return _serve(v2.benefits, **params)


@router.get("/definitions")
def v2_definitions():
    return _serve(v2.definitions)


@router.get("/reference")
def v2_reference():
    return _serve(v2.reference)


@router.get("/methodology")
def v2_methodology(params: dict = Depends(_selection_params)):
    return _serve(v2.methodology, **params)


@router.get("/export")
def v2_export(dataset: str | None = Query(default=None, max_length=16),
              format: str = Query(default="json", max_length=8),  # noqa: A002 - the query parameter's name
              params: dict = Depends(_selection_params)):
    out = _serve(v2.export, dataset=dataset, format=format, **params)
    if isinstance(out, tuple):
        body, filename = out
        return Response(content=body, media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    return out


# --- finance sign-off on benefit claims (Controller and CFO act; everyone with the module reads) -----
class ClaimAction(BaseModel):
    note: str | None = Field(default=None, max_length=1000)
    benefit_amount: float | None = None
    evidence_level: str | None = Field(default=None, max_length=16)


def _claims(fn, *args, **kwargs):
    try:
        return _serve(fn, *args, **kwargs)
    except claims.WorkflowError as e:
        raise HTTPException(status_code=e.status, detail=str(e)) from e


@router.get("/claims")
def v2_claims(status: str | None = Query(default=None, max_length=16),
              project: str | None = Query(default=None, max_length=64),
              business_unit: str | None = Query(default=None, max_length=32),
              period: str | None = Query(default=None, max_length=7)):
    return _claims(claims.queue, status=status, project=project, business_unit=business_unit, period=period)


class ClaimEntry(BaseModel):
    project_code: str = Field(max_length=64)
    business_unit_id: str = Field(max_length=32)
    period: str = Field(max_length=7)
    kind: str = Field(max_length=40)
    evidence_level: str = Field(max_length=16)
    amount: float | None = None
    revenue_amount: float | None = None
    affected_account: str | None = Field(default=None, max_length=16)
    note: str | None = Field(default=None, max_length=1000)


@router.get("/claims/form")
def v2_claim_form():
    return _claims(claims.form)


@router.post("/claims")
def v2_claim_submit(body: ClaimEntry, x_persona: str | None = Header(default=None)):
    if not claims.may_sign_off(x_persona):
        raise HTTPException(status_code=403, detail="Only a Controller or the CFO can enter benefit claims.")
    return _claims(claims.submit, persona_label(x_persona), **body.model_dump())


@router.get("/claims/{claim_id}")
def v2_claim(claim_id: str):
    return _claims(claims.detail, claim_id)


@router.post("/claims/{claim_id}/{action}")
def v2_claim_action(claim_id: str, action: str, body: ClaimAction, x_persona: str | None = Header(default=None)):
    if not claims.may_sign_off(x_persona):
        raise HTTPException(status_code=403, detail="Only a Controller or the CFO can sign off benefit claims.")
    return _claims(claims.act, claim_id, action, persona_label(x_persona), note=body.note,
                   benefit_amount=body.benefit_amount, evidence_level=body.evidence_level)
