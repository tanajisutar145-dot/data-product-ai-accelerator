-- Rows that break the rules, to prove the quality checks work. Run, then run the job again.
USE CATALOG workspace;

-- a second record for patient 1 (breaks "patient_id is unique")
INSERT INTO p360_source.patient SELECT patient_id, 'MRN-BAD', first_name, last_name, birth_date, gender, address_line, 'Nowhere', state, zip, phone, email, ssn, created_at FROM p360_source.patient WHERE patient_id = 1;
-- discharged before being admitted
INSERT INTO p360_source.encounter VALUES (999001, 1, 1, 1, DATE'2025-06-10', DATE'2025-06-01', 'Inpatient', 'Home', 'I10', TIMESTAMP'2025-06-10T00:00:00');
-- a visit for a patient who does not exist
INSERT INTO p360_source.encounter VALUES (999002, 999999, 1, 1, DATE'2025-06-10', DATE'2025-06-12', 'Inpatient', 'Home', 'I10', TIMESTAMP'2025-06-12T00:00:00');
-- a diagnosis with no code
INSERT INTO p360_source.diagnosis VALUES (999001, 999001, NULL, 'primary', 1);

-- To remove them again, run only the lines below.
-- DELETE FROM p360_source.patient WHERE mrn = 'MRN-BAD';
-- DELETE FROM p360_source.encounter WHERE encounter_id >= 999000;
-- DELETE FROM p360_source.diagnosis WHERE diagnosis_id >= 999000;
