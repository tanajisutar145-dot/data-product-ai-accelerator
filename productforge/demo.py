"""Synthetic healthcare demo data: three source systems and a partly populated target warehouse.

All data is generated from a seed, so it is reproducible and contains no real patient data.
"""
import random
import sqlite3
from datetime import date, datetime, timedelta

from .config import DEMO_DATA

FIRST = ["Ava", "Liam", "Noah", "Emma", "Olivia", "Ethan", "Mia", "Lucas", "Zoe", "Aria", "Omar", "Priya", "Chen", "Sofia", "Mateo", "Hana"]
LAST = ["Nguyen", "Smith", "Patel", "Garcia", "Kim", "Brown", "Singh", "Lopez", "Cohen", "Okafor", "Silva", "Meyer", "Rossi", "Khan"]
CITIES = [("Austin", "TX"), ("Boston", "MA"), ("Denver", "CO"), ("Seattle", "WA"), ("Atlanta", "GA"), ("Chicago", "IL")]
SPECIALTY = ["Cardiology", "Internal Medicine", "Orthopedics", "Neurology", "Oncology", "Emergency Medicine"]
ICD = ["I50.9", "J44.1", "E11.9", "N18.3", "I10", "J18.9", "K35.80", "M54.5", "F32.9", "I63.9"]
TESTS = [("2345-7", "Glucose"), ("718-7", "Hemoglobin"), ("2160-0", "Creatinine"), ("6690-2", "WBC"), ("2951-2", "Sodium")]

EHR_DDL = """
CREATE TABLE patient(patient_id INTEGER PRIMARY KEY, mrn TEXT, first_name TEXT, last_name TEXT, birth_date TEXT, gender TEXT,
  address_line TEXT, city TEXT, state TEXT, zip TEXT, phone TEXT, email TEXT, ssn TEXT, created_at TEXT);
CREATE TABLE facility(facility_id INTEGER PRIMARY KEY, facility_name TEXT, facility_type TEXT, city TEXT, state TEXT, bed_count INTEGER);
CREATE TABLE provider(provider_id INTEGER PRIMARY KEY, npi TEXT, provider_name TEXT, specialty TEXT, facility_id INTEGER);
CREATE TABLE encounter(encounter_id INTEGER PRIMARY KEY, patient_id INTEGER, facility_id INTEGER, provider_id INTEGER,
  admit_date TEXT, discharge_date TEXT, encounter_type TEXT, discharge_disposition TEXT, primary_dx_code TEXT, updated_at TEXT);
CREATE TABLE diagnosis(diagnosis_id INTEGER PRIMARY KEY, encounter_id INTEGER, icd10_code TEXT, dx_type TEXT, dx_rank INTEGER);
"""
CLAIMS_DDL = """
CREATE TABLE payer(payer_id INTEGER PRIMARY KEY, payer_name TEXT, plan_type TEXT);
CREATE TABLE claim(claim_id INTEGER PRIMARY KEY, patient_mrn TEXT, encounter_ref INTEGER, payer_id INTEGER, claim_date TEXT, total_amount REAL, status TEXT);
CREATE TABLE claim_line(line_id INTEGER PRIMARY KEY, claim_id INTEGER, procedure_code TEXT, units INTEGER, line_amount REAL);
"""
LAB_DDL = """
CREATE TABLE lab_test(test_code TEXT PRIMARY KEY, test_name TEXT, loinc_code TEXT);
CREATE TABLE lab_result(result_id INTEGER PRIMARY KEY, patient_mrn TEXT, test_code TEXT, result_value REAL, unit TEXT, collected_at TEXT);
"""
WH_DDL = """
CREATE TABLE dim_patient(patient_key INTEGER PRIMARY KEY, patient_id INTEGER, mrn TEXT, first_name TEXT, last_name TEXT, birth_date TEXT, gender TEXT, load_ts TEXT);
CREATE TABLE dim_provider(provider_key INTEGER PRIMARY KEY, provider_id INTEGER, npi TEXT, provider_name TEXT, specialty TEXT, facility_id INTEGER, load_ts TEXT);
CREATE TABLE fct_encounter(encounter_key INTEGER PRIMARY KEY, encounter_id INTEGER, patient_key INTEGER, admit_date TEXT, discharge_date TEXT, load_ts TEXT);
"""


def _fresh(path, ddl):
    if path.exists():
        path.unlink()
    c = sqlite3.connect(path)
    c.executescript(ddl)
    return c


def generate(seed=42, force=False):
    """Create the demo databases. Returns a dict of paths."""
    DEMO_DATA.mkdir(parents=True, exist_ok=True)
    paths = {n: DEMO_DATA / f"{n}.db" for n in ("ehr", "claims", "lab", "warehouse")}
    if not force and all(p.exists() for p in paths.values()):
        return paths
    rnd = random.Random(seed)
    base = date(2025, 1, 1)

    ehr = _fresh(paths["ehr"], EHR_DDL)
    for i in range(1, 7):
        city, st = CITIES[i - 1]
        ehr.execute("INSERT INTO facility VALUES(?,?,?,?,?,?)", (i, f"{city} General Hospital", rnd.choice(["Hospital", "Clinic"]), city, st, rnd.randint(60, 600)))
    for i in range(1, 25):
        ehr.execute("INSERT INTO provider VALUES(?,?,?,?,?)", (i, f"{rnd.randint(10**9, 10**10 - 1)}", f"Dr. {rnd.choice(FIRST)} {rnd.choice(LAST)}", rnd.choice(SPECIALTY), rnd.randint(1, 6)))
    patients = 400
    for i in range(1, patients + 1):
        city, st = rnd.choice(CITIES)
        bd = base - timedelta(days=rnd.randint(18 * 365, 90 * 365))
        fn, ln = rnd.choice(FIRST), rnd.choice(LAST)
        ehr.execute("INSERT INTO patient VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (i, f"MRN{100000 + i}", fn, ln, bd.isoformat(), rnd.choice(["F", "M"]), f"{rnd.randint(10, 999)} Main St", city, st,
                     f"{rnd.randint(10000, 99999)}", f"555-01{rnd.randint(10, 99)}", (f"{fn}.{ln}{i}@example.test").lower(),
                     f"900-{rnd.randint(10, 99)}-{rnd.randint(1000, 9999)}" if rnd.random() > 0.02 else None, base.isoformat()))
    enc = 0
    for p in range(1, patients + 1):
        for _ in range(rnd.choice([1, 1, 2, 2, 3])):
            enc += 1
            a = base + timedelta(days=rnd.randint(0, 330))
            d = a + timedelta(days=rnd.randint(1, 9))
            ehr.execute("INSERT INTO encounter VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (enc, p, rnd.randint(1, 6), rnd.randint(1, 24), a.isoformat(), d.isoformat() if rnd.random() > 0.03 else None,
                         rnd.choice(["Inpatient", "Inpatient", "Emergency", "Outpatient"]), rnd.choice(["Home", "SNF", "Rehab", "Home"]),
                         rnd.choice(ICD), datetime.combine(d, datetime.min.time()).isoformat()))
    did = 0
    for e in range(1, enc + 1):
        for r in range(1, rnd.randint(2, 4)):
            did += 1
            ehr.execute("INSERT INTO diagnosis VALUES(?,?,?,?,?)", (did, e, rnd.choice(ICD), "primary" if r == 1 else "secondary", r))
    ehr.commit()
    ehr.close()

    cl = _fresh(paths["claims"], CLAIMS_DDL)
    for i, (n, t) in enumerate([("BlueShield", "PPO"), ("UnitedCare", "HMO"), ("Medicare", "Gov"), ("Medicaid", "Gov")], 1):
        cl.execute("INSERT INTO payer VALUES(?,?,?)", (i, n, t))
    for i in range(1, 900):
        cl.execute("INSERT INTO claim VALUES(?,?,?,?,?,?,?)", (i, f"MRN{100000 + rnd.randint(1, patients)}", rnd.randint(1, enc), rnd.randint(1, 4),
                                                              (base + timedelta(days=rnd.randint(0, 360))).isoformat(), round(rnd.uniform(200, 25000), 2), rnd.choice(["paid", "denied", "pending"])))
        for k in range(rnd.randint(1, 3)):
            cl.execute("INSERT INTO claim_line(claim_id,procedure_code,units,line_amount) VALUES(?,?,?,?)", (i, f"CPT{rnd.randint(10000, 99999)}", rnd.randint(1, 4), round(rnd.uniform(20, 3000), 2)))
    cl.commit()
    cl.close()

    lab = _fresh(paths["lab"], LAB_DDL)
    for c, n in TESTS:
        lab.execute("INSERT INTO lab_test VALUES(?,?,?)", (c, n, c))
    for i in range(1, 1500):
        t = rnd.choice(TESTS)
        lab.execute("INSERT INTO lab_result VALUES(?,?,?,?,?,?)", (i, f"MRN{100000 + rnd.randint(1, patients)}", t[0], round(rnd.uniform(1, 200), 1), "mg/dL",
                                                                   (datetime(2025, 1, 1) + timedelta(hours=rnd.randint(0, 8000))).isoformat()))
    lab.commit()
    lab.close()

    # Target warehouse: partially populated so the reuse check has something to find.
    wh = _fresh(paths["warehouse"], WH_DDL)
    for i in range(1, 60):
        wh.execute("INSERT INTO dim_patient VALUES(?,?,?,?,?,?,?,?)", (i, i, f"MRN{100000 + i}", rnd.choice(FIRST), rnd.choice(LAST), "1980-01-01", "F", "2025-12-01T00:00:00"))
    for i in range(1, 25):
        wh.execute("INSERT INTO dim_provider VALUES(?,?,?,?,?,?,?)", (i, i, "1234567890", f"Dr. {rnd.choice(LAST)}", rnd.choice(SPECIALTY), 1, "2025-12-01T00:00:00"))
    for i in range(1, 80):
        wh.execute("INSERT INTO fct_encounter VALUES(?,?,?,?,?,?)", (i, i, rnd.randint(1, 59), "2025-03-01", "2025-03-04", "2025-12-01T00:00:00"))
    wh.commit()
    wh.close()
    return paths
