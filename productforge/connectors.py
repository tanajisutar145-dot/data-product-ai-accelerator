"""Source and target connectors (design section 11): SQLite, CSV folders, Snowflake and Databricks.

Snowflake and Databricks need optional packages (requirements-warehouses.txt)."""
import csv
import re
import sqlite3
from pathlib import Path

from .store import PFError


class SqliteConnector:
    kind = "sqlite"

    def __init__(self, cfg, read_only=True):
        self.path = Path(cfg["path"])
        self.read_only = read_only
        if not self.path.exists():
            raise PFError(f"Database file not found: {self.path}", 404)

    def _c(self):
        if self.read_only:
            return sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)
        return sqlite3.connect(self.path)

    def tables(self):
        c = self._c()
        try:
            return [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        finally:
            c.close()

    def columns(self, table):
        c = self._c()
        try:
            return [{"name": r[1], "type": (r[2] or "TEXT").upper(), "pk": bool(r[5]), "notnull": bool(r[3])} for r in c.execute(f'PRAGMA table_info("{table}")')]
        finally:
            c.close()

    def profile_table(self, table, sample=200000):
        c = self._c()
        try:
            cols = self.columns(table)
            total = c.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            out = []
            for col in cols:
                n = col["name"]
                nn, dist, mn, mx = c.execute(f'SELECT COUNT("{n}"), COUNT(DISTINCT "{n}"), MIN("{n}"), MAX("{n}") FROM (SELECT * FROM "{table}" LIMIT {sample})').fetchone()
                ex = c.execute(f'SELECT "{n}" FROM "{table}" WHERE "{n}" IS NOT NULL LIMIT 1').fetchone()
                seen = min(total, sample)
                out.append({**col, "null_pct": round(100 * (seen - nn) / seen, 1) if seen else 0.0, "distinct": dist,
                            "min": None if mn is None else str(mn), "max": None if mx is None else str(mx),
                            "pattern": _pattern(ex[0]) if ex else "", "non_null": nn})
            return {"rows": total, "columns": out, "sampled": total > sample}
        finally:
            c.close()

    def overlap(self, ta, ca, tb, cb, n=500):
        """(checked, matched): how many of up to n distinct values of ta.ca exist in tb.cb. Only the counts are returned."""
        c = self._c()
        try:
            r = c.execute(f'SELECT COUNT(*), COUNT(b.k) FROM (SELECT DISTINCT "{ca}" AS v FROM "{ta}" WHERE "{ca}" IS NOT NULL LIMIT {int(n)}) x '
                          f'LEFT JOIN (SELECT DISTINCT "{cb}" AS k FROM "{tb}") b ON x.v = b.k').fetchone()
            return int(r[0]), int(r[1])
        finally:
            c.close()

    def run_script(self, statements):
        """Execute DDL statements in one transaction (target connections only)."""
        if self.read_only:
            raise PFError("This connection is read-only.", 403)
        c = sqlite3.connect(self.path, isolation_level=None)
        log = []
        try:
            c.execute("BEGIN")
            for s in statements:
                c.execute(s)
                log.append({"sql": s, "ok": True})
            c.execute("COMMIT")
        except Exception as e:  # noqa
            c.execute("ROLLBACK")
            log.append({"sql": s, "ok": False, "error": str(e)})
            err = PFError("Deployment failed and was rolled back: " + str(e), 500)
            err.failed_log = log
            raise err from e
        finally:
            c.close()
        return log

    def dry_run_script(self, statements):
        """Validate DDL by executing it inside a transaction that is always rolled back."""
        c = sqlite3.connect(self.path, isolation_level=None)
        res = []
        try:
            c.execute("BEGIN")
            for s in statements:
                try:
                    c.execute(s)
                    res.append({"sql": s, "ok": True})
                except Exception as e:  # noqa
                    res.append({"sql": s, "ok": False, "error": str(e)})
        finally:
            c.execute("ROLLBACK")
            c.close()
        return res


class CsvConnector:
    """A folder of CSV files; each file is a table. Read only."""
    kind = "csv"

    def __init__(self, cfg, read_only=True):
        self.dir = Path(cfg["path"])
        if not self.dir.is_dir():
            raise PFError(f"Folder not found: {self.dir}", 404)

    def tables(self):
        return sorted(p.stem for p in self.dir.glob("*.csv"))

    def _rows(self, table):
        with open(self.dir / f"{table}.csv", newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    def columns(self, table):
        rows = self._rows(table)
        return [{"name": c, "type": "TEXT", "pk": False, "notnull": False} for c in (rows[0].keys() if rows else [])]

    def profile_table(self, table, sample=200000):
        rows = self._rows(table)[:sample]
        out = []
        for col in self.columns(table):
            vals = [r[col["name"]] for r in rows if r[col["name"]] not in ("", None)]
            out.append({**col, "null_pct": round(100 * (len(rows) - len(vals)) / len(rows), 1) if rows else 0, "distinct": len(set(vals)),
                        "min": min(vals) if vals else None, "max": max(vals) if vals else None, "pattern": _pattern(vals[0]) if vals else "", "non_null": len(vals)})
        return {"rows": len(rows), "columns": out, "sampled": False}

    def overlap(self, ta, ca, tb, cb, n=500):
        a = list({r[ca] for r in self._rows(ta) if r.get(ca) not in ("", None)})[:n]
        b = {r[cb] for r in self._rows(tb) if r.get(cb) not in ("", None)}
        return len(a), sum(1 for v in a if v in b)


SECRET_KEYS = ("password", "access_token", "private_key", "passphrase", "token")
MASK = "********"

CONFIG_FIELDS = {   # used by the Admin form and by validation
    "snowflake": [("account", "Account identifier (e.g. xy12345.eu-west-1)", True), ("user", "User", True), ("password", "Password", True), ("warehouse", "Warehouse", True),
                  ("database", "Database", True), ("schema", "Schema", True), ("role", "Role (optional)", False)],
    "databricks": [("server_hostname", "Server hostname (e.g. adb-123.4.azuredatabricks.net)", True), ("http_path", "SQL warehouse HTTP path", True), ("access_token", "Personal access token", True),
                   ("catalog", "Catalog (blank = hive_metastore / default)", False), ("schema", "Schema", True)],
    "sqlite": [("path", "Database file path", True)],
    "csv": [("path", "Folder path", True)],
}


def check_config(kind, cfg, keep=None):
    """Raise PFError if required fields are missing. `keep` is the stored config, used when a secret is left masked."""
    for key, label, req in CONFIG_FIELDS.get(kind, []):
        v = cfg.get(key)
        if v == MASK and keep:
            v = keep.get(key)
        if req and not v:
            raise PFError(f"{label.split(' (')[0]} is required for a {kind} connection.", 400)


def mask_config(cfg):
    return {k: (MASK if k in SECRET_KEYS and v else v) for k, v in (cfg or {}).items()}


def merge_secrets(new, old):
    """A masked secret in `new` means 'unchanged': take the stored value."""
    out = dict(new)
    for k, v in new.items():
        if k in SECRET_KEYS and v == MASK:
            out[k] = (old or {}).get(k, "")
    return out


def _lit(v):
    return "'" + str(v).replace("'", "''") + "'"


class WarehouseConnector:
    """Shared logic for SQL warehouses reached through a DB-API driver.

    Warehouse DDL is not transactional, so there is no rolled-back dry-run: `dry_run_script`
    is a pre-flight check (connection, schema, existing objects). Deploy runs statements in order
    and stops at the first failure; the saved rollback script undoes what was applied."""
    kind = ""
    dry_run_kind = "preflight"
    q = '"'

    def __init__(self, cfg, read_only=True):
        self.cfg = cfg
        self.read_only = read_only
        self._conn = None
        self._names = {}          # lower-case table name -> actual name

    # -- to be provided by subclasses
    def _connect(self):
        raise NotImplementedError

    def _list_tables(self):
        raise NotImplementedError

    def _describe(self, actual_table):
        raise NotImplementedError

    def _scope(self):
        return self.cfg.get("schema", "")

    def _qt(self, actual):
        return self._qualified(actual)

    def _qualified(self, actual):
        raise NotImplementedError

    # -- common
    def _c(self):
        if self._conn is None:
            self._conn = self._connect()
        return self._conn

    def _run(self, sql, fetch=True):
        cur = self._c().cursor()
        try:
            cur.execute(sql.strip().rstrip(";"))
            return cur.fetchall() if fetch else None
        finally:
            try:
                cur.close()
            except Exception:  # noqa
                pass

    def close(self):
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:  # noqa
                pass
            self._conn = None

    def tables(self):
        actual = self._list_tables()
        self._names = {t.lower(): t for t in actual}
        return sorted(self._names)

    def _actual(self, table):
        if not self._names:
            self.tables()
        return self._names.get(table.lower(), table)

    def columns(self, table):
        return [{"name": n.lower(), "type": str(t).upper(), "pk": False, "notnull": nn, "actual": n} for n, t, nn in self._describe(self._actual(table))]

    def profile_table(self, table, sample=200000):
        actual = self._actual(table)
        cols = self.columns(table)
        qt = self._qualified(actual)
        total = int(self._run(f"SELECT COUNT(*) FROM {qt}")[0][0])
        out = []
        for col in cols:
            n = self.q + col["actual"] + self.q
            nn, dist, mn, mx = self._run(f"SELECT COUNT({n}), COUNT(DISTINCT {n}), MIN({n}), MAX({n}) FROM (SELECT {n} FROM {qt} LIMIT {int(sample)}) t")[0]
            ex = self._run(f"SELECT {n} FROM {qt} WHERE {n} IS NOT NULL LIMIT 1")
            seen = min(total, sample)
            c = {k: v for k, v in col.items() if k != "actual"}
            out.append({**c, "null_pct": round(100 * (seen - nn) / seen, 1) if seen else 0.0, "distinct": int(dist),
                        "min": None if mn is None else str(mn), "max": None if mx is None else str(mx),
                        "pattern": _pattern(ex[0][0]) if ex else "", "non_null": int(nn)})
        return {"rows": total, "columns": out, "sampled": total > sample}

    def overlap(self, ta, ca, tb, cb, n=500):
        qa, qb = self._qualified(self._actual(ta)), self._qualified(self._actual(tb))
        act = lambda t, c: next((x["actual"] for x in self.columns(t) if x["name"] == c), c)
        ka, kb = self.q + act(ta, ca) + self.q, self.q + act(tb, cb) + self.q
        r = self._run(f"SELECT COUNT(*), COUNT(b.k) FROM (SELECT DISTINCT {ka} AS v FROM {qa} WHERE {ka} IS NOT NULL LIMIT {int(n)}) x "
                      f"LEFT JOIN (SELECT DISTINCT {kb} AS k FROM {qb}) b ON x.v = b.k")[0]
        return int(r[0]), int(r[1])

    def test(self):
        self._run("SELECT 1")
        return self.tables()

    def run_script(self, statements):
        if self.read_only:
            raise PFError("This connection is read-only.", 403)
        log = []
        for s in statements:
            try:
                self._run(s, fetch=False)
                log.append({"sql": s, "ok": True})
            except Exception as e:  # noqa
                log.append({"sql": s, "ok": False, "error": str(e)})
                err = PFError(f"Deployment stopped at statement {len(log)} of {len(statements)}: {e}. "
                              f"{len(log) - 1} earlier statement(s) were applied. Use Roll back to undo them.", 500)
                err.partial = log
                raise err from e
        return log

    _create_re = re.compile(r"^\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([\w.\"`]+)", re.I)
    _alter_re = re.compile(r"^\s*ALTER\s+TABLE\s+([\w.\"`]+)\s+ADD\s+COLUMN\s+([\w\"`]+)", re.I)

    def dry_run_script(self, statements):
        """Pre-flight: connection, schema access, and that each statement fits the current state. Executes nothing."""
        res = []
        try:
            existing = {t: {c["name"] for c in self.columns(t)} for t in self.tables()}
        except Exception as e:  # noqa
            return [{"sql": "connect", "ok": False, "error": f"Cannot read the target: {e}"}]
        res.append({"sql": "connection and schema check", "ok": True})
        for s in statements:
            base = lambda ref: ref.replace('"', "").replace("`", "").split(".")[-1].lower()  # noqa: E731
            m, a = self._create_re.match(s), self._alter_re.match(s)
            if m:
                t = base(m.group(1))
                res.append({"sql": s, "ok": t not in existing, **({} if t not in existing else {"error": f"Table {t} already exists in the target."})})
                existing[t] = set()
            elif a:
                t, col = base(a.group(1)), a.group(2).replace('"', "").replace("`", "").lower()
                if t not in existing:
                    res.append({"sql": s, "ok": False, "error": f"Table {t} does not exist in the target."})
                elif col in existing[t]:
                    res.append({"sql": s, "ok": False, "error": f"Column {col} already exists in {t}."})
                else:
                    res.append({"sql": s, "ok": True})
                    existing[t].add(col)
            else:
                res.append({"sql": s, "ok": True, "note": "Not checked in pre-flight."})
        return res


class SnowflakeConnector(WarehouseConnector):
    kind = "snowflake"

    def _connect(self):
        try:
            import snowflake.connector as sf
        except ImportError as e:
            raise PFError("The Snowflake driver is not installed. Run: pip install -r requirements-warehouses.txt", 501) from e
        c = self.cfg
        kw = dict(account=c["account"], user=c["user"], password=c["password"], warehouse=c["warehouse"], database=c["database"], schema=c["schema"],
                  login_timeout=30, network_timeout=120, application="ProductForge")
        if c.get("role"):
            kw["role"] = c["role"]
        try:
            return sf.connect(**kw)
        except Exception as e:  # noqa
            raise PFError(f"Snowflake connection failed: {e}", 502) from e

    def _qualified(self, actual):
        c = self.cfg
        return f'"{c["database"]}"."{c["schema"]}"."{actual}"'

    def _list_tables(self):
        c = self.cfg
        rows = self._run(f'SELECT table_name FROM "{c["database"]}".information_schema.tables WHERE UPPER(table_schema)=UPPER({_lit(c["schema"])}) AND table_type=\'BASE TABLE\' ORDER BY table_name')
        return [r[0] for r in rows]

    def _describe(self, actual):
        c = self.cfg
        rows = self._run(f'SELECT column_name, data_type, is_nullable FROM "{c["database"]}".information_schema.columns WHERE UPPER(table_schema)=UPPER({_lit(c["schema"])}) AND table_name={_lit(actual)} ORDER BY ordinal_position')
        return [(r[0], r[1], str(r[2]).upper() == "NO") for r in rows]


class DatabricksConnector(WarehouseConnector):
    kind = "databricks"
    q = "`"

    def _connect(self):
        try:
            from databricks import sql as dbsql
        except ImportError as e:
            raise PFError("The Databricks SQL driver is not installed. Run: pip install -r requirements-warehouses.txt", 501) from e
        c = self.cfg
        try:
            if c["server_hostname"] == "your-workspace.cloud.databricks.com":
                raise RuntimeError("Demo mode: this connection has dummy values and is not opened.")
            return dbsql.connect(server_hostname=c["server_hostname"], http_path=c["http_path"], access_token=c["access_token"], _user_agent_entry="ProductForge")
        except Exception as e:  # noqa
            raise PFError(f"Databricks connection failed: {e}", 502) from e

    def _scope(self):
        c = self.cfg
        return (f"`{c['catalog']}`." if c.get("catalog") else "") + f"`{c['schema']}`"

    def _qualified(self, actual):
        return f"{self._scope()}.`{actual}`"

    def _list_tables(self):
        rows = self._run(f"SHOW TABLES IN {self._scope()}")
        return [r[1] for r in rows if not (len(r) > 2 and r[2])]          # skip temporary views

    def _describe(self, actual):
        rows = self._run(f"DESCRIBE TABLE {self._qualified(actual)}")
        out = []
        for r in rows:
            name = (r[0] or "").strip()
            if not name or name.startswith("#"):
                break                                                    # partition / detail section follows
            out.append((name, r[1], False))
        return out


def _pattern(v):
    s = str(v)[:24]
    return "".join("9" if ch.isdigit() else ("A" if ch.isalpha() else ch) for ch in s)


def open_connector(row, read_only=None):
    import json
    cfg = json.loads(row["config_json"])
    ro = bool(row["read_only"]) if read_only is None else read_only
    k = row["kind"]
    if k == "sqlite":
        return SqliteConnector(cfg, ro)
    if k == "csv":
        return CsvConnector(cfg, ro)
    if k == "snowflake":
        return SnowflakeConnector(cfg, ro)
    if k == "databricks":
        return DatabricksConnector(cfg, ro)
    raise PFError(f"Connector '{k}' is not available. Available: sqlite, csv, snowflake, databricks.", 501)
