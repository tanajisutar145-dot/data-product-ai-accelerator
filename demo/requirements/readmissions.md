# Hospital Readmissions Data Product: Requirements

## Purpose
The quality team needs a trusted data product to monitor 30-day hospital readmissions and to find the facilities and providers with the highest rates. Today the numbers are produced by hand from spreadsheets and differ between reports.

## Scope
The product covers inpatient and emergency encounters across all facilities. It must link each patient encounter to the facility, the attending provider and the primary diagnosis.

## Key measures
- 30-day readmission rate: the share of discharges followed by another inpatient admission of the same patient within 30 days of the discharge date.
- Average length of stay by facility and by diagnosis group.
- Readmission count by provider and by primary diagnosis (ICD-10).

## Data and sensitivity
Patient identity (name, date of birth, MRN, address) is protected health information and must be tagged. Reports show de-identified totals only, but analysts may need the patient key to drill down.

## Refresh
Data is refreshed daily before 06:00.

## Other notes
Claims and laboratory results are out of scope for the first release, but the model should allow adding them later.
