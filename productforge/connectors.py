"""Source and target connectors (design section 11). SQLite and CSV folders ship in the MVP; others are interfaces."""
import csv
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
            raise PFError("Deployment failed and was rolled back: " + str(e), 500) from e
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
    raise PFError(f"Connector '{k}' is not available in this build. Available: sqlite, csv. Other platforms plug in through the same interface.", 501)
