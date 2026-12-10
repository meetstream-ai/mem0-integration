"""Mem0 Platform v3. Store exact attributed text so recalls can cite the original words."""

import os
from urllib.parse import quote
from transport import http, RemoteError, ident


def write_scope(meeting, person):
    if person is None:
        return None
    return "team" if meeting.get("share_with_workspace") is True else "person:" + person


def read_scope(meeting):
    if meeting.get("private_audience"):
        return "person:" + meeting["private_audience"]
    return "team"


class Provider:
    def __init__(self):
        self.auth = "Token " + os.environ["MEM0_API_KEY"]

    def call(self, method, path, data=None, timeout=8):
        return http("https://api.mem0.ai", self.auth, method, path, data, timeout)[1]

    def put(self, turn):
        metadata = {k: turn[k] for k in ("source", "speaker", "bot", "seconds")}
        result = self.call(
            "POST",
            "/v3/memories/add/",
            {
                "messages": [{"role": "user", "content": turn["text"]}],
                "user_id": ident(turn["workspace"], turn["audience"]),
                "run_id": turn["source"],
                "metadata": metadata,
                "infer": False,
            },
        )
        rows = result.get("results") or []
        if len(rows) == 1:
            return rows[0]["id"]
        try:
            return self.recover(turn)
        except RemoteError as exc:
            # The add request succeeded. A failed confirmation must leave the ledger pending.
            raise ValueError(
                f"Provider accepted the write; confirmation returned HTTP {exc.code}. Retry sync to reconcile."
            ) from None

    def recover(self, turn):
        result = self.call(
            "POST",
            "/v3/memories/",
            {
                "filters": {
                    "AND": [
                        {"user_id": ident(turn["workspace"], turn["audience"])},
                        {"run_id": turn["source"]},
                    ]
                }
            },
        )
        rows = result["results"]
        if len(rows) > 1:
            raise ValueError(
                "Multiple remote records for the same source; inspect the Mem0 project"
            )
        return rows[0]["id"] if rows else None

    def search(self, workspace, audience, query):
        scope = ident(workspace, audience)
        result = self.call(
            "POST",
            "/v3/memories/search/",
            {"query": query, "filters": {"user_id": scope}, "top_k": 6},
            3.0,
        )
        return [
            ((r.get("metadata") or {}).get("source"), r["id"], r.get("memory"))
            for r in result["results"]
            if r.get("user_id") == scope
        ]

    def forget(self, workspace, bot, rows):
        for row in rows:
            rid = row["remote"] or self.recover(row)
            if not rid:
                raise ValueError(
                    "Remote write not yet reconciled. Meeting is hidden; retry deletion after reconciliation."
                )
            try:
                self.call("DELETE", "/v1/memories/" + quote(rid, safe="") + "/")
            except RemoteError as e:
                if e.code != 404:
                    raise
