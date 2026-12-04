WITH register AS (
  SELECT p.project_code, p.project_name, p.launch_period, p.owner, p.phase,
         coalesce(p.ramp_up_months, 9) AS ramp_up_months,
         (CAST(left(o.value, 4) AS INT) * 12 + CAST(right(o.value, 2) AS INT))
           - (CAST(left(p.launch_period, 4) AS INT) * 12 + CAST(right(p.launch_period, 2) AS INT)) AS months_live
  FROM office_of_cfo.capmarkets_serving.ai_roi_project p
  CROSS JOIN office_of_cfo.capmarkets_serving.ai_roi_settings o
  WHERE o.key = 'open_period'
), phased AS (
  SELECT project_code, project_name, launch_period, owner, phase, ramp_up_months, months_live,
         coalesce(phase, CASE WHEN months_live < 0 THEN 'build'
                              WHEN months_live < ramp_up_months THEN 'ramp_up' ELSE 'run' END) AS current_phase
  FROM register
)
SELECT project_code, project_name AS desk, launch_period AS go_live, owner, current_phase AS phase,
       CASE WHEN phase IS NULL THEN 'from the go-live month' ELSE 'from the register' END AS phase_source,
       greatest(months_live, 0) AS months_live, ramp_up_months
FROM phased
WHERE current_phase <> 'run'
ORDER BY launch_period
