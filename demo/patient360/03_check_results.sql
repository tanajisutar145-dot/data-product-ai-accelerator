-- Run after the job. Run each statement and compare with the note above it.
-- Table names are those the app usually generates. If one is not found, look in the schema and use its name.
USE CATALOG workspace;

SHOW TABLES IN p360_bronze;
SHOW TABLES IN p360_silver;
SHOW TABLES IN p360_gold;

-- expect 400 current patients and no patient twice
SELECT COUNT(*) AS rows_current, COUNT(DISTINCT patient_id) AS patients FROM p360_gold.dim_patient WHERE is_current;

-- expect 720 visits and no visit twice. Run the job a second time: the numbers must not change.
SELECT COUNT(*) AS rows_total, COUNT(DISTINCT encounter_id) AS visits FROM p360_gold.fct_encounter;

-- expect 0: discharge before admission
SELECT COUNT(*) AS bad_dates FROM p360_gold.fct_encounter WHERE discharge_date < admit_date;

-- expect 0: visits without a patient
SELECT COUNT(*) AS orphans FROM p360_gold.fct_encounter f LEFT JOIN p360_gold.dim_patient p ON p.patient_key = f.patient_key WHERE p.patient_key IS NULL;

-- rows set aside by the quality checks
SHOW TABLES IN p360_silver LIKE '*rejected*';
