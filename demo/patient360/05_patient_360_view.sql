-- The one-row-per-patient summary, as a view. Use it if the app does not generate patient_360 itself.
-- Check the column names against your gold tables first.
USE CATALOG workspace;

-- facility is already a curated table, so the app does not rebuild it. xxhash64 is how the generated code makes keys.
CREATE OR REPLACE VIEW p360_gold.dim_facility AS
SELECT xxhash64(facility_id) AS facility_key, * FROM p360_source.facility;

CREATE OR REPLACE VIEW p360_gold.patient_360 AS
WITH visits AS (
  SELECT patient_key,
         COUNT(*) AS total_visits,
         MAX(admit_date) AS last_visit_date,
         MODE(primary_dx_code) AS main_diagnosis,
         SUM(CASE WHEN readmit_30d_flag = 1 THEN 1 ELSE 0 END) AS readmits_30d,
         ROUND(AVG(length_of_stay_days), 1) AS avg_stay_days
  FROM p360_gold.fct_encounter
  GROUP BY patient_key)
SELECT p.patient_id,
       CAST(FLOOR(months_between(current_date(), p.birth_date) / 12) AS INT) AS age,
       p.gender, p.city, p.state,
       COALESCE(v.total_visits, 0) AS total_visits, v.last_visit_date, v.main_diagnosis,
       COALESCE(v.readmits_30d, 0) AS readmits_30d, v.avg_stay_days
FROM p360_gold.dim_patient p
LEFT JOIN visits v ON v.patient_key = p.patient_key
WHERE p.is_current;
