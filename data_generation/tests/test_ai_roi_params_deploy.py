"""The params-only deploy writes the settings, the targets and the metric view, nothing else, and keeps the close
state and the sign-off trail's reset from the live table."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

DATA_GENERATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA_GENERATION))

pytest.importorskip("pandas")
pytest.importorskip("pyarrow")

from ai_roi.seed import apply_params  # noqa: E402
from ai_roi.settings import load_settings  # noqa: E402

DST = {"raw": "c.software_raw", "close": "c.software_close", "serving": "c.software_serving", "ops": "c.software_ops"}
LIVE = [["materiality_usd", "1000.0"], ["open_period", "2026-06"], ["seeded_at", "2026-10-01T00:00:00Z"],
        ["close_day", "5"], ["grouping_tag_key", "project_code"], ["pricing_basis", "list price x price_multiplier"],
        ["price_multiplier.hosted", "1.0"], ["status.min_months_live", "3"]]


class _Files:
    def __init__(self):
        self.uploads: dict[str, bytes] = {}

    def upload(self, path, buf, overwrite=False):
        self.uploads[path] = buf.read()


def _run_deploy(tmp_path, config_edit=None, live=LIVE):
    statements: list[str] = []
    path = tmp_path / "ai_roi.yaml"
    text = (DATA_GENERATION.parent / "config" / "ai_roi.yaml").read_text()
    path.write_text(config_edit(text) if config_edit else text)

    def query(sql):
        if "FROM c.software_serving.ai_roi_settings" in sql:
            return live
        if "ai_roi_project" in sql:
            return [["PRJ-SW-01"], ["PRJ-SW-03"]]
        if "dim_org" in sql:
            return [[f"BU-{n}00"] for n in (1, 2, 3, 4, 9)]
        return []                                         # no live columns, no release markers
    files = _Files()
    written = apply_params("software", DST, statements.append, query, files, settings=load_settings(path),
                           now="2026-10-28T12:00:00Z")
    return written, statements, files


def test_only_the_settings_the_targets_and_the_metric_view_are_written(tmp_path):
    written, statements, files = _run_deploy(tmp_path)
    assert written == ["c.software_serving.ai_roi_settings", "c.software_serving.ai_roi_targets",
                       "c.software_serving.mv_ai_roi_v2"]                 # v1 still live: the pre-release copy
    touched = set()
    for s in statements:
        touched |= set(re.findall(r"c\.software_\w+\.\w+", s))
    assert touched <= {"c.software_serving.ai_roi_settings", "c.software_serving.ai_roi_targets",
                       "c.software_serving.mv_ai_roi_v2", "c.software_serving.ai_roi_facts",
                       "c.software_raw.ai_roi_landing"}, touched
    assert all(not s.lstrip().upper().startswith(("DROP", "GRANT", "DELETE")) for s in statements)
    assert set(files.uploads) == {f"/Volumes/c/software_raw/ai_roi_landing/{t}/{t}.parquet"
                                  for t in ("ai_roi_settings", "ai_roi_targets")}


def test_the_close_and_the_sign_off_reset_stay_and_the_parameters_change(tmp_path):
    import io

    import pyarrow.parquet as pq
    _, _, files = _run_deploy(tmp_path, lambda t: t.replace("  min_months_live: 3", "  min_months_live: 4"))
    table = pq.read_table(io.BytesIO(files.uploads[
        "/Volumes/c/software_raw/ai_roi_landing/ai_roi_settings/ai_roi_settings.parquet"])).to_pylist()
    kv = {r["key"]: r["value"] for r in table}
    assert kv["open_period"] == "2026-06" and kv["seeded_at"] == "2026-10-01T00:00:00Z"
    assert kv["status.min_months_live"] == "4" and kv["params_applied_at"] == "2026-10-28T12:00:00Z"
    assert kv["forecast.trend_months"] == "3"                               # every parameter, new keys included


def test_a_data_setting_that_differs_is_reported_not_applied(tmp_path, capsys):
    _, _, files = _run_deploy(tmp_path, lambda t: t.replace("close_day: 5", "close_day: 7"))
    assert "close_day is 5 in the warehouse and 7 in the config" in capsys.readouterr().out


def test_a_bad_parameter_or_an_unseeded_industry_writes_nothing(tmp_path):
    from ai_roi.engine import ParamsError
    with pytest.raises(ParamsError):
        _run_deploy(tmp_path, lambda t: t.replace("  trend_months: 3", "  trend_months: 0"))
    statements: list[str] = []
    with pytest.raises(ValueError, match="not seeded"):
        apply_params("software", DST, statements.append, lambda sql: [], _Files(), settings=load_settings())
    assert statements == []
