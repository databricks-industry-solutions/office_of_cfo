-- AI ROI token spend ledger: price billing / external spend, apply the cut-off,
-- attribute to BU x business line x project x account (spec "Cost side").
-- Rendered by render.py: the braced names are table names, tag keys and fragments.
-- Months are UTC whatever the session time zone: usage_date is UTC, event_time is converted.
WITH
prices AS (
  SELECT sku_name, cloud, usage_unit, price_start_time, price_end_time,
         pricing.effective_list.`default` AS unit_price
  FROM {list_prices}
  WHERE currency_code = 'USD'
),
billing AS (
  -- cut-off: a row counts in its usage month, or in the month whose close it arrived in if that
  -- is later; rows arriving after the open month's close wait. Month M closes on day {close_day}
  -- of M+1, so a month never changes once closed.
  SELECT *, greatest(usage_period, arrived_period) AS period
  FROM (
    SELECT b.*,
           date_format(b.usage_date, 'yyyy-MM') AS usage_period,
           -- ingested by day {close_day} of M+1 = arrived during M's close
           date_format(date_sub(coalesce(b.ingestion_date, b.usage_date), {close_day}), 'yyyy-MM') AS arrived_period,
           b.record_type IN ('RETRACTION', 'RESTATEMENT') AS is_correction,
           coalesce(b.product_features.model_serving.offering_type = 'PROVISIONED_THROUGHPUT'{pt_override},
                    false) AS is_pt
    FROM {billing_usage} b
    WHERE b.billing_origin_product = 'MODEL_SERVING' AND b.usage_unit = 'DBU'
  )
  WHERE usage_period <= '{open_period}' AND arrived_period <= '{open_period}'
),
priced AS (
  -- priced in DOUBLE (DECIMAL(38,18) x DECIMAL(38,18) overflows on strict engines); cents at the end
  SELECT b.*, CAST(b.usage_quantity AS DOUBLE) * CAST(p.unit_price AS DOUBLE) AS list_cost
  FROM billing b
  JOIN prices p
    ON b.sku_name = p.sku_name AND b.cloud = p.cloud AND b.usage_unit = p.usage_unit
   AND b.usage_start_time >= p.price_start_time
   AND (p.price_end_time IS NULL OR b.usage_start_time < p.price_end_time)
),

-- hosted pay-per-token: cost per model service x model x month, split by its request-tag token share
-- (per model: a service routing to several models must give each its own tokens, or every model would
-- show the service's blended price)
hosted AS (
  -- tokens stay with the usage month: only rows recognised there (not corrections, not late rows)
  -- carry them. A service whose tags changed in the month has one row per tag set; each takes the
  -- month's tokens in proportion to its cost, so tokens are never counted twice.
  SELECT *, CASE WHEN on_time THEN cost / nullif(sum(cost) OVER (PARTITION BY model_service, model, usage_period, on_time), 0)
            END AS tag_share
  FROM (SELECT *, NOT is_correction AND period = usage_period AS on_time FROM (
    SELECT usage_metadata.ai_gateway.endpoint_name AS model_service,
           usage_metadata.ai_gateway.destination_model AS model, usage_period, period, is_correction,
           custom_tags['{tag_bu}'] AS svc_bu, custom_tags['{tag_line}'] AS svc_line,
           custom_tags['{tag_project}'] AS svc_project,
           sum(list_cost) * {mult_hosted} AS cost
    FROM priced
    WHERE NOT is_pt AND usage_metadata.ai_gateway.endpoint_name IS NOT NULL
    GROUP BY ALL
  ))
),
ppt_share AS (
  SELECT model_service, model, usage_period, req_bu, req_line, req_project, tokens,
         tokens / sum(tokens) OVER (PARTITION BY model_service, model, usage_period) AS share
  FROM (
    SELECT endpoint_name AS model_service, destination_model AS model,
           date_format(to_utc_timestamp(event_time, current_timezone()), 'yyyy-MM') AS usage_period,
           request_tags['{tag_bu}'] AS req_bu, request_tags['{tag_line}'] AS req_line,
           request_tags['{tag_project}'] AS req_project,
           sum(total_tokens) AS tokens
    FROM {ai_gateway_usage}
    WHERE destination_type = 'PAY_PER_TOKEN_FOUNDATION_MODEL' AND total_tokens > 0
    GROUP BY ALL
  )
),
hosted_lines AS (
  SELECT h.model_service, h.model, CAST(NULL AS STRING) AS provider, h.usage_period, h.period, 'hosted' AS source,
         h.svc_bu, h.svc_line, h.svc_project, s.req_bu, s.req_line, s.req_project,
         s.tokens * h.tag_share AS tokens,
         h.cost * coalesce(s.share, 1) AS cost
  FROM hosted h
  LEFT JOIN ppt_share s ON s.model_service = h.model_service AND s.model <=> h.model AND s.usage_period = h.usage_period
),

-- provisioned throughput: dedicated endpoints by their tags, shared ones by token share
pt_cost AS (
  SELECT *, CASE WHEN on_time THEN cost / nullif(sum(cost) OVER (PARTITION BY endpoint_id, usage_period, on_time), 0)
            END AS tag_share
  FROM (SELECT *, NOT is_correction AND period = usage_period AS on_time FROM (
    SELECT usage_metadata.endpoint_id AS endpoint_id, usage_metadata.endpoint_name AS model_service,
           usage_period, period, is_correction,
           custom_tags['{tag_bu}'] AS pt_bu, custom_tags['{tag_line}'] AS pt_line,
           custom_tags['{tag_project}'] AS pt_project,
           sum(list_cost) * {mult_pt} AS cost
    FROM priced
    WHERE is_pt
    GROUP BY ALL
  ))
),
pt_traffic AS (
  SELECT endpoint_id, usage_period, svc_bu, svc_line, svc_project, req_bu, req_line, req_project, tokens,
         tokens / sum(tokens) OVER (PARTITION BY endpoint_id, usage_period) AS share,
         sum(tokens) OVER (PARTITION BY endpoint_id, usage_period) AS endpoint_tokens
  FROM (
    SELECT e.endpoint_id, date_format(to_utc_timestamp(r.event_time, current_timezone()), 'yyyy-MM') AS usage_period,
           coalesce(r.service_tags['{tag_bu}'], r.endpoint_tags['{tag_bu}']) AS svc_bu,
           coalesce(r.service_tags['{tag_line}'], r.endpoint_tags['{tag_line}']) AS svc_line,
           coalesce(r.service_tags['{tag_project}'], r.endpoint_tags['{tag_project}']) AS svc_project,
           r.request_tags['{tag_bu}'] AS req_bu, r.request_tags['{tag_line}'] AS req_line,
           r.request_tags['{tag_project}'] AS req_project,
           sum(r.total_tokens) AS tokens
    FROM {ai_gateway_usage} r
    JOIN (SELECT DISTINCT endpoint_id, model_service FROM pt_cost) e
      ON r.destination_name = e.model_service      -- ai_gateway.usage has no destination id
    WHERE r.total_tokens > 0
    GROUP BY ALL
  )
),
pt_model AS (
  -- billing names no model for PT: an endpoint serves one, the model its traffic names (no traffic: NULL)
  SELECT endpoint_id, usage_period, max_by(model, tokens) AS model
  FROM (
    SELECT e.endpoint_id, date_format(to_utc_timestamp(r.event_time, current_timezone()), 'yyyy-MM') AS usage_period,
           r.destination_model AS model, sum(r.total_tokens) AS tokens
    FROM {ai_gateway_usage} r
    JOIN (SELECT DISTINCT endpoint_id, model_service FROM pt_cost) e
      ON r.destination_name = e.model_service
    WHERE r.total_tokens > 0
    GROUP BY ALL
  )
  GROUP BY endpoint_id, usage_period
),
pt_lines AS (
  -- dedicated (tagged to a BU and a project), or shared with no traffic that month
  SELECT c.model_service, m.model, CAST(NULL AS STRING) AS provider, c.usage_period, c.period, 'pt' AS source,
         c.pt_bu AS svc_bu, c.pt_line AS svc_line, c.pt_project AS svc_project,
         CAST(NULL AS STRING) AS req_bu, CAST(NULL AS STRING) AS req_line, CAST(NULL AS STRING) AS req_project,
         t.endpoint_tokens * c.tag_share AS tokens,
         c.cost
  FROM pt_cost c
  LEFT JOIN (SELECT DISTINCT endpoint_id, usage_period, endpoint_tokens FROM pt_traffic) t
    ON t.endpoint_id = c.endpoint_id AND t.usage_period = c.usage_period
  LEFT JOIN pt_model m ON m.endpoint_id = c.endpoint_id AND m.usage_period = c.usage_period
  WHERE (c.pt_bu IS NOT NULL AND c.pt_project IS NOT NULL) OR t.endpoint_tokens IS NULL
  UNION ALL
  -- shared: each request group resolves by the PT tags, then the routing service's, then its own
  SELECT c.model_service, m.model, CAST(NULL AS STRING) AS provider, c.usage_period, c.period, 'pt' AS source,
         coalesce(c.pt_bu, t.svc_bu), coalesce(c.pt_line, t.svc_line), coalesce(c.pt_project, t.svc_project),
         t.req_bu, t.req_line, t.req_project,
         t.tokens * c.tag_share AS tokens,
         c.cost * t.share AS cost
  FROM pt_cost c
  JOIN pt_traffic t ON t.endpoint_id = c.endpoint_id AND t.usage_period = c.usage_period
  LEFT JOIN pt_model m ON m.endpoint_id = c.endpoint_id AND m.usage_period = c.usage_period
  WHERE NOT (c.pt_bu IS NOT NULL AND c.pt_project IS NOT NULL)
),

-- external models: provider-estimated USD, tagged per row; the same cut-off as billing
external_cost AS (
  SELECT model_service, model, provider, usage_period, greatest(usage_period, arrived_period) AS period,
         svc_bu, svc_line, svc_project, req_bu, req_line, req_project,
         sum(cost) * {mult_external} AS cost
  FROM (
    SELECT usage_metadata.endpoint_name AS model_service,
           usage_metadata.model AS model, lower(usage_metadata.provider) AS provider,
           date_format(usage_date, 'yyyy-MM') AS usage_period,
           date_format(date_sub(coalesce(ingestion_date, usage_date), {close_day}), 'yyyy-MM') AS arrived_period,
           custom_tags.endpoint_tags['{tag_bu}'] AS svc_bu, custom_tags.endpoint_tags['{tag_line}'] AS svc_line,
           custom_tags.endpoint_tags['{tag_project}'] AS svc_project,
           custom_tags.request_tags['{tag_bu}'] AS req_bu, custom_tags.request_tags['{tag_line}'] AS req_line,
           custom_tags.request_tags['{tag_project}'] AS req_project,
           CAST(usage_quantity AS DOUBLE) AS cost
    FROM {external_model_spend}
    WHERE usage_unit = 'USD'
  )
  WHERE usage_period <= '{open_period}' AND arrived_period <= '{open_period}'
  GROUP BY ALL
),
external_tokens AS (
  -- the gateway's tokens per external endpoint x model x month x request tags (the spend rows carry the
  -- same tags and model)
  SELECT endpoint_name AS model_service, destination_model AS model,
         date_format(to_utc_timestamp(event_time, current_timezone()), 'yyyy-MM') AS usage_period,
         request_tags['{tag_bu}'] AS req_bu, request_tags['{tag_line}'] AS req_line,
         request_tags['{tag_project}'] AS req_project,
         sum(total_tokens) AS tokens
  FROM {ai_gateway_usage}
  WHERE destination_type = 'EXTERNAL_FOUNDATION_MODEL' AND total_tokens > 0
  GROUP BY ALL
),
external_lines AS (
  -- tokens stay with the usage month, as hosted: rows recognised there take them by their share of its
  -- cost. Only spend takes tokens: a credit (negative) carries none, as a correction carries none in hosted
  SELECT c.model_service, c.model, c.provider, c.usage_period, c.period, 'external' AS source,
         c.svc_bu, c.svc_line, c.svc_project, c.req_bu, c.req_line, c.req_project,
         CASE WHEN c.period = c.usage_period AND c.cost > 0
              THEN t.tokens * c.cost / nullif(sum(CASE WHEN c.period = c.usage_period AND c.cost > 0 THEN c.cost END)
                                              OVER (PARTITION BY c.model_service, c.model, c.usage_period,
                                                                 c.req_bu, c.req_line, c.req_project), 0)
         END AS tokens,
         c.cost
  FROM external_cost c
  LEFT JOIN external_tokens t
    ON t.model_service = c.model_service AND t.model <=> c.model AND t.usage_period = c.usage_period
   AND t.req_bu <=> c.req_bu AND t.req_line <=> c.req_line AND t.req_project <=> c.req_project
),

lines AS (
  SELECT * FROM hosted_lines
  UNION ALL SELECT * FROM pt_lines
  UNION ALL SELECT * FROM external_lines
),
-- attribution: service tags, then request tags. A tag counts only if it names a BU in the org,
-- a known business line or a registered project; anything else is treated as untagged
resolved AS (
  SELECT l.*,
         o.business_unit_id AS tag_bu,
         CASE WHEN {line_known} THEN coalesce(l.svc_line, l.req_line) END AS tag_line,
         p.project_code AS project, p.customer_facing, p.business_line AS project_line
  FROM lines l
  LEFT JOIN (SELECT DISTINCT business_unit_id FROM {org_table}) o
    ON o.business_unit_id = coalesce(l.svc_bu, l.req_bu)
  LEFT JOIN {project_table} p ON p.project_code = coalesce(l.svc_project, l.req_project)
),
attributed AS (
  SELECT period, usage_period,
         coalesce(tag_bu, 'BU-900') AS business_unit_id,
         CASE WHEN tag_bu IS NULL THEN 'Shared Services'
              ELSE coalesce(tag_line, project_line, 'Shared Services') END AS line,
         project AS project_code,
         tag_bu IS NOT NULL AS bu_assigned,
         project IS NOT NULL AS project_assigned,
         CASE WHEN project IS NOT NULL AND customer_facing THEN '50000' ELSE '67000' END AS account_code,
         source,
         -- request_share only when a request tag supplied a value the service tags did not
         CASE WHEN tag_bu IS NULL AND project IS NULL THEN 'unassigned'
              WHEN (svc_bu IS NULL AND req_bu IS NOT NULL AND tag_bu IS NOT NULL)
                OR (tag_bu IS NOT NULL AND svc_line IS NULL AND req_line IS NOT NULL AND tag_line IS NOT NULL)
                OR (svc_project IS NULL AND req_project IS NOT NULL AND project IS NOT NULL) THEN 'request_share'
              ELSE 'service_tag' END AS method,
         model_service, model,
         -- the maker: from the model name, else the source's provider (external only), else other
         CASE WHEN model IS NOT NULL THEN coalesce({provider_case}, provider, 'other') END AS provider,
         tokens, cost
  FROM resolved
)
SELECT period, usage_period, business_unit_id,
       {line_case} AS business_line,
       project_code, bu_assigned, project_assigned, account_code, source, method, model_service, model, provider,
       CAST(round(sum(tokens)) AS BIGINT) AS tokens,
       CAST(round(sum(cost), 2) AS DECIMAL(18,2)) AS amount_usd
FROM attributed
GROUP BY ALL
