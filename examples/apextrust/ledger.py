"""Local, USD-only simulator. No payment or remote authorization interfaces."""

import json
import sqlite3
from contextlib import closing


class Ledger:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS cases(
                    tenant TEXT, ticket TEXT, customer TEXT, cap INTEGER,
                    used INTEGER DEFAULT 0, rev INTEGER DEFAULT 0,
                    PRIMARY KEY(tenant,ticket));
                CREATE TABLE IF NOT EXISTS requests(
                    tenant TEXT, key TEXT, body TEXT, status TEXT,
                    rev INTEGER, deadline INTEGER, PRIMARY KEY(tenant,key));
                CREATE TABLE IF NOT EXISTS events(
                    seq INTEGER PRIMARY KEY, tenant TEXT, ticket TEXT, key TEXT,
                    actor TEXT, decision TEXT, total INTEGER);
            """)

    def start(self, tenant, ticket, customer, cap):
        if type(cap) is not int or not 0 < cap <= 10**12:
            raise ValueError("invalid cap in cents")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT INTO cases VALUES(?,?,?,?,0,0)", (tenant, ticket, customer, cap)
            )

    def submit(self, tenant, ticket, customer, key, tool, cents, actor, now):
        if (
            tool not in ("refund", "credit", "replacement")
            or type(cents) is not int
            or not 0 < cents <= 10**12
            or not all(
                isinstance(x, str) and x.strip()
                for x in (tenant, ticket, customer, key, actor)
            )
        ):
            return "INVALID"
        body = json.dumps([ticket, customer, tool, cents, actor])
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            case = db.execute(
                "SELECT customer,cap,used,rev FROM cases WHERE tenant=? AND ticket=?",
                (tenant, ticket),
            ).fetchone()
            if not case or customer != case[0]:
                return "SCOPE_DENIED"
            _, cap, used, rev = case
            prior = db.execute(
                "SELECT body FROM requests WHERE tenant=? AND key=?", (tenant, key)
            ).fetchone()
            if prior:
                decision = "DUPLICATE" if prior[0] == body else "CONFLICT"
            else:
                decision = "ALLOW" if used + cents <= cap else "REVIEW"
                db.execute(
                    "INSERT INTO requests VALUES(?,?,?,?,?,?)",
                    (tenant, key, body, decision, rev, now + 300),
                )
                if decision == "ALLOW":
                    used += cents
                    self._post(db, tenant, ticket, used)
            db.execute(
                "INSERT INTO events VALUES(NULL,?,?,?,?,?,?)",
                (tenant, ticket, key, actor, decision, used),
            )
            return decision

    @staticmethod
    def _post(db, tenant, ticket, total):
        db.execute(
            "UPDATE cases SET used=?,rev=rev+1 WHERE tenant=? AND ticket=?",
            (total, tenant, ticket),
        )

    def review(self, tenant, key, actor, approve, now):
        # Fixed operator fixture. Identity and time come from the trusted test harness.
        if actor != "manager" or type(approve) is not bool:
            return "FORBIDDEN"
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT body,status,rev,deadline FROM requests WHERE tenant=? AND key=?",
                (tenant, key),
            ).fetchone()
            if not row or row[1] != "REVIEW":
                return "CLOSED"
            ticket, _, _, cents, origin = json.loads(row[0])
            if origin == actor:
                return "FORBIDDEN"
            used, rev = db.execute(
                "SELECT used,rev FROM cases WHERE tenant=? AND ticket=?",
                (tenant, ticket),
            ).fetchone()
            if now >= row[3]:
                result = "EXPIRED"
            elif rev != row[2]:
                result = "STALE"
            elif approve:
                result = "APPROVED"
                used += cents
                self._post(db, tenant, ticket, used)
            else:
                result = "REJECTED"
            db.execute(
                "UPDATE requests SET status=? WHERE tenant=? AND key=?",
                (result, tenant, key),
            )
            db.execute(
                "INSERT INTO events VALUES(NULL,?,?,?,?,?,?)",
                (tenant, ticket, key, actor, result, used),
            )
            return result

    def trace(self, tenant, ticket):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute(
                "SELECT key,actor,decision,total FROM events "
                "WHERE tenant=? AND ticket=? ORDER BY seq",
                (tenant, ticket),
            ).fetchall()
