"""Tiny database layer: Cloudflare D1 over REST, or a local SQLite file.

Both backends expose query(sql, params) -> list[dict] and track rows_written.
Local mode (env LOCAL_DB=path.sqlite) is used for tests without Cloudflare.
"""
import json
import os
import sqlite3
import time
import urllib.error
import urllib.request

API = "https://api.cloudflare.com/client/v4"


def lit(v):
    """SQL literal for multi-row inserts (values come from the WCA export)."""
    if v is None:
        return "NULL"
    if isinstance(v, (int, float)):
        return repr(v)
    return "'" + str(v).replace("'", "''") + "'"


class D1:
    def __init__(self, account_id, token, db_name):
        self.account_id, self.token = account_id, token
        self.rows_written = 0
        self.rows_read = 0
        self.uuid = self._ensure_db(db_name)

    def _call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        for attempt in range(5):
            req = urllib.request.Request(
                API + path, data=data, method=method,
                headers={"Authorization": f"Bearer {self.token}",
                         "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                msg = e.read().decode(errors="replace")[:500]
                if e.code in (429, 500, 502, 503, 504) and attempt < 4:
                    time.sleep(2 ** attempt * 2)
                    continue
                raise RuntimeError(f"{method} {path}: HTTP {e.code} {msg}") from None
            except urllib.error.URLError:
                if attempt < 4:
                    time.sleep(2 ** attempt * 2)
                    continue
                raise

    def _ensure_db(self, name):
        base = f"/accounts/{self.account_id}/d1/database"
        found = self._call("GET", f"{base}?name={name}")["result"]
        for db in found:
            if db["name"] == name:
                return db["uuid"]
        return self._call("POST", base, {"name": name})["result"]["uuid"]

    def query(self, sql, params=None):
        body = {"sql": sql}
        if params:
            body["params"] = list(params)
        res = self._call("POST", f"/accounts/{self.account_id}/d1/database/{self.uuid}/query", body)
        if not res.get("success"):
            raise RuntimeError(f"D1 error: {res.get('errors')}")
        out = res["result"]
        for part in out:
            meta = part.get("meta") or {}
            self.rows_written += meta.get("rows_written", 0) or 0
            self.rows_read += meta.get("rows_read", 0) or 0
        return out[-1].get("results") or [] if out else []


class Local:
    def __init__(self, path):
        self.con = sqlite3.connect(path)
        self.con.row_factory = sqlite3.Row
        self.rows_written = 0
        self.rows_read = 0

    def query(self, sql, params=None):
        before = self.con.total_changes
        if params:
            cur = self.con.execute(sql, params)
            rows = [dict(r) for r in cur.fetchall()]
        else:
            # allow multi-statement scripts like D1 does
            stmts = [s for s in sql.split(";\n") if s.strip()]
            rows = []
            for s in stmts:
                rows = [dict(r) for r in self.con.execute(s).fetchall()]
        self.con.commit()
        self.rows_written += self.con.total_changes - before
        return rows


def connect(db_name, expected_account):
    if os.environ.get("LOCAL_DB"):
        return Local(os.environ["LOCAL_DB"])
    acc = os.environ["CLOUDFLARE_ACCOUNT_ID"].strip()
    if acc != expected_account:
        raise SystemExit(f"Refusing to run: CLOUDFLARE_ACCOUNT_ID {acc} != config.ACCOUNT_ID")
    return D1(acc, os.environ["CLOUDFLARE_API_TOKEN"], db_name)


def insert_rows(db, table, cols, rows, conflict=None, max_bytes=90_000, max_rows=400):
    """Multi-row INSERT in chunks below D1's 100 KB statement limit.
    conflict: list of key columns -> upsert (ON CONFLICT DO UPDATE)."""
    head = f"INSERT INTO {table} ({','.join(cols)}) VALUES "
    tail = ""
    if conflict:
        upd = ",".join(f"{c}=excluded.{c}" for c in cols if c not in conflict)
        tail = f" ON CONFLICT({','.join(conflict)}) DO " + (f"UPDATE SET {upd}" if upd else "NOTHING")
    buf, size = [], len(head) + len(tail)
    for r in rows:
        t = "(" + ",".join(lit(v) for v in r) + ")"
        if buf and (size + len(t) + 1 > max_bytes or len(buf) >= max_rows):
            db.query(head + ",".join(buf) + tail)
            buf, size = [], len(head) + len(tail)
        buf.append(t)
        size += len(t) + 1
    if buf:
        db.query(head + ",".join(buf) + tail)
