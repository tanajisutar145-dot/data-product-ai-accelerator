-- Hide personal data in gold from everyone outside the group phi_readers. Run AFTER the job has loaded the tables.
-- Needs Unity Catalog. Add yourself (and whoever runs the job) to phi_readers first, or you will see the masked values too.
-- Bronze and silver still hold the clear values: limit who can read those schemas.
USE CATALOG workspace;

CREATE OR REPLACE FUNCTION p360_gold.mask_text(v STRING) RETURNS STRING
  RETURN CASE WHEN is_account_group_member('phi_readers') THEN v ELSE '***' END;
CREATE OR REPLACE FUNCTION p360_gold.mask_date(v DATE) RETURNS DATE
  RETURN CASE WHEN is_account_group_member('phi_readers') THEN v ELSE make_date(year(v), 1, 1) END;

ALTER TABLE p360_gold.dim_patient ALTER COLUMN mrn SET MASK p360_gold.mask_text;
ALTER TABLE p360_gold.dim_patient ALTER COLUMN first_name SET MASK p360_gold.mask_text;
ALTER TABLE p360_gold.dim_patient ALTER COLUMN last_name SET MASK p360_gold.mask_text;
ALTER TABLE p360_gold.dim_patient ALTER COLUMN address_line SET MASK p360_gold.mask_text;
ALTER TABLE p360_gold.dim_patient ALTER COLUMN phone SET MASK p360_gold.mask_text;
ALTER TABLE p360_gold.dim_patient ALTER COLUMN email SET MASK p360_gold.mask_text;
ALTER TABLE p360_gold.dim_patient ALTER COLUMN birth_date SET MASK p360_gold.mask_date;
