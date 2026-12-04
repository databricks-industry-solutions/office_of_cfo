"""The demo's model catalogue: what each model is, who makes it, how it is billed and its list price.

Every Databricks-hosted model is one us-east-1 serves pay-per-token, and PT endpoints serve only a family us-east-1
offers on provisioned throughput (the demo bills on AWS us-east-1). Checked on ``CHECKED`` against ``SOURCES``;
the profile test holds the demo to these lists, not to the live pages. Prices are list, USD per million tokens:
Databricks' DBU rates at $0.07/DBU for open-weight and the Chinese models, the makers' own API prices for the rest.
"""
from __future__ import annotations

from typing import NamedTuple

CHECKED = "2026-10-29"
SOURCES = (
    "https://docs.databricks.com/aws/en/unity-gateway/model-region-availability",
    "https://www.databricks.com/product/pricing/foundation-model-serving",
    "https://developers.openai.com/api/docs/pricing",
    "https://claude.com/pricing",
    "https://ai.google.dev/gemini-api/docs/pricing",
    "https://docs.x.ai/docs/models",
)

PT_SKU = "ENTERPRISE_SERVERLESS_REAL_TIME_INFERENCE_US_EAST_N_VIRGINIA"
ANTHROPIC_SKU = "ENTERPRISE_ANTHROPIC_MODEL_SERVING"
GOOGLE_SKU = "ENTERPRISE_GOOGLE_MODEL_SERVING"
XAI_SKU = "ENTERPRISE_XAI_MODEL_SERVING"


class Model(NamedTuple):
    kind: str                # 'hosted' (billed by Databricks) | 'external' (billed by the maker)
    sku: str | None          # hosted: the billing SKU; external: None
    maker: str               # lowercase, as external_model_spend.usage_metadata.provider gives it
    usd_in: float            # USD per million input tokens, list
    usd_out: float           # USD per million output tokens, list
    pt_family: str | None = None   # the provisioned-throughput family, if it can run on PT


MODELS: dict[str, Model] = {
    # Databricks-hosted, open weights (DBU-priced)
    "databricks-gemma-3-12b": Model("hosted", PT_SKU, "google", 0.15, 0.50, "Google Gemma 3 12B"),
    "databricks-gpt-oss-120b": Model("hosted", PT_SKU, "openai", 0.15, 0.60, "OpenAI GPT OSS 120B"),
    "databricks-llama-4-maverick": Model("hosted", PT_SKU, "meta", 0.50, 1.50, "Meta Llama 4 Maverick"),
    # Databricks-hosted, Chinese makers (DBU-priced)
    "databricks-deepseek-v4-1-flash-1017": Model("hosted", PT_SKU, "deepseek", 0.30, 1.20),
    "databricks-kimi-k3": Model("hosted", PT_SKU, "moonshot", 3.00, 15.00),
    # Databricks-hosted, proprietary
    "databricks-grok-4-7": Model("hosted", XAI_SKU, "xai", 2.00, 6.00),
    "databricks-claude-sonnet-5-5": Model("hosted", ANTHROPIC_SKU, "anthropic", 2.00, 10.00),
    "databricks-gemini-4-argon": Model("hosted", GOOGLE_SKU, "google", 2.00, 10.00),
    "databricks-claude-fable-5-1": Model("hosted", ANTHROPIC_SKU, "anthropic", 10.00, 50.00),
    # external: billed by the maker (the makers' model ids)
    "gpt-6-luna": Model("external", None, "openai", 0.10, 0.50),
    "claude-haiku-5-5": Model("external", None, "anthropic", 0.10, 0.50),
    "gemini-3-8-flash": Model("external", None, "google", 0.75, 3.75),
    "gpt-6-1-sol": Model("external", None, "openai", 2.00, 10.00),
    "gpt-6-astra": Model("external", None, "openai", 10.00, 50.00),
}

# us-east-1 pay-per-token endpoints the demo may use (a subset of the region page's list on CHECKED)
AVAILABLE_PPT = frozenset({
    "databricks-gemma-3-12b", "databricks-gpt-oss-120b", "databricks-llama-4-maverick",
    "databricks-deepseek-v4-1-flash-1017", "databricks-kimi-k3", "databricks-grok-4-7",
    "databricks-claude-sonnet-5-5", "databricks-gemini-4-argon", "databricks-claude-fable-5-1",
})
# us-east-1 provisioned-throughput families on CHECKED
PT_FAMILIES = frozenset({
    "OpenAI GPT OSS 120B", "OpenAI GPT OSS 20B", "Google Gemma 3 12B", "Meta Llama 4 Maverick", "Meta Llama 3.3",
    "Meta Llama 3.2 3B", "Meta Llama 3.2 1B", "Meta Llama 3.1",
})
# retired, or retiring within the demo's horizon: never in the demo
RETIRED = {
    "databricks-claude-sonnet-4": "2026-10-09",
    "databricks-deepseek-v4-1-flash": "2026-11-19",
    "databricks-deepseek-v4-flash-0731": "2026-11-05",
    "databricks-deepseek-v4-pro-0813": "2026-10-30",
}
