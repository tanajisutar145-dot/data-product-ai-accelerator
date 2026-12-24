"""What Source Discovery reads for a product: connections, databases, schemas and tables.

The selection is {"sources": [{"connection_id": 1, "database": "", "schemas": [], "prefix": "", "tables": []}]}. An empty schemas list means the
connection's own schema. An empty tables list means every table starting with the prefix, including ones added later. No selection at all means
every enabled source connection, as before."""
import json

from ..connectors import open_connector
from ..store import PFError

WAREHOUSES = {"snowflake": "database", "databricks": "catalog"}       # kind -> the config key that holds the database


def _safe(name):
    if any(c in name for c in '"`;\'\\') or len(name) > 255:
        raise PFError(f"'{name}' is not a usable database or schema name.", 400)
    return name


def _scoped(row, database, schema):
    """The connection, pointed at another database and schema."""
    cfg = json.loads(row["config_json"])
    key = WAREHOUSES.get(row["kind"])
    if key and database:
        cfg[key] = _safe(database)
    if key and schema:
        cfg["schema"] = _safe(schema)
    return open_connector({**dict(row), "config_json": json.dumps(cfg)}, read_only=True)


class Scoped:
    """One connection over the chosen rows. Each row names a schema, and either ticked tables or a prefix rule.
    A table name found in two schemas gets the schema as a prefix."""

    def __init__(self, row, items):
        self._map = {}
        self.dry_run_kind = "preflight" if row["kind"] in WAREHOUSES else ""
        opened, taken = {}, set()
        for it in items:
            wanted, prefix = set(it.get("tables") or []), (it.get("prefix") or "").lower()
            database = it.get("database", "")
            for schema in it.get("schemas") or [""]:
                if (database, schema) not in opened:
                    cn = _scoped(row, database, schema)
                    opened[(database, schema)] = (cn, cn.tables())
                cn, names = opened[(database, schema)]
                for t in names:
                    name = t if t not in self._map or self._map[t][0] is cn else f"{(schema or database).lower()}_{t}"
                    ok = (name in wanted or t in wanted) if wanted else t.lower().startswith(prefix)
                    if ok and (database, schema, t) not in taken:
                        taken.add((database, schema, t))
                        self._map[name] = (cn, t)
        if hasattr(open_connector({**dict(row)}, read_only=True), "overlap"):
            self.overlap = self._overlap

    def tables(self):
        return sorted(self._map)

    def profile_table(self, table, sample=200000):
        cn, actual = self._map[table]
        return cn.profile_table(actual, sample)

    def _overlap(self, ta, ca, tb, cb, n=500):
        (a, x), (b, y) = self._map[ta], self._map[tb]
        if a is not b:
            raise PFError("The tables are in different schemas, so their values are not compared.", 409)
        return a.overlap(x, ca, y, cb, n)


def databases(row):
    if row["kind"] not in WAREHOUSES:
        return []
    cn = open_connector(row, read_only=True)
    if row["kind"] == "snowflake":
        return sorted(r[1] for r in cn._run("SHOW DATABASES"))
    return sorted(r[0] for r in cn._run("SHOW CATALOGS"))


def schemas(row, database):
    if row["kind"] not in WAREHOUSES:
        return []
    cn = open_connector(row, read_only=True)
    db = database or json.loads(row["config_json"]).get(WAREHOUSES[row["kind"]], "")
    if row["kind"] == "snowflake":
        return sorted(r[0] for r in cn._run(f'SELECT schema_name FROM "{_safe(db)}".information_schema.schemata') if r[0] != "INFORMATION_SCHEMA")
    return sorted(r[0] for r in cn._run(f"SHOW SCHEMAS IN `{_safe(db)}`" if db else "SHOW SCHEMAS") if r[0] != "information_schema")
