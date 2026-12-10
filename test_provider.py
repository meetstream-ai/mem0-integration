import os
import unittest
from unittest.mock import patch
from provider import Provider
from transport import ident
from connector import turns


class Mem0Contract(unittest.TestCase):
    def test_verbatim_insert_scoped_search_reconciliation_delete(self):
        src = {"workspace": "one", "speakers": {"100": "sam"}, "opt_in": True}
        rows = [
            {
                "participant": {"id": 100, "name": "Sam"},
                "words": [
                    {"text": "I prefer notes.", "start_timestamp": {"relative": 0}}
                ],
            }
        ]
        turn = next(turns(rows, "a", src))
        scope = ident("one", "person:sam")
        hit = {
            "id": "memory",
            "memory": turn["text"],
            "metadata": {"source": turn["source"]},
            "user_id": scope,
        }
        with patch.dict(os.environ, {"MEM0_API_KEY": "fixture"}):
            p = Provider()
        with patch.object(
            p,
            "call",
            side_effect=[
                {"results": [{"id": "memory"}]},
                {"results": [hit, {**hit, "user_id": "other"}]},
                {"results": [hit]},
                {},
            ],
        ) as calls:
            self.assertEqual(p.put(turn), "memory")
            self.assertEqual(
                p.search("one", "person:sam", "notes"),
                [(turn["source"], "memory", turn["text"])],
            )
            self.assertEqual(p.recover(turn), "memory")
            p.forget("one", "a", [{**turn, "remote": "memory"}])
            create = calls.call_args_list[0].args[2]
            self.assertEqual(create["run_id"], turn["source"])
            self.assertFalse(create["infer"])
            self.assertEqual(
                calls.call_args_list[1].args[2]["filters"], {"user_id": scope}
            )
            self.assertEqual(
                calls.call_args_list[-1].args, ("DELETE", "/v1/memories/memory/")
            )

    def test_team_visibility_requires_explicit_source_opt_in(self):
        from provider import write_scope, read_scope

        self.assertEqual(write_scope({}, "a"), "person:a")
        self.assertEqual(write_scope({"share_with_workspace": True}, "a"), "team")
        self.assertEqual(read_scope({}), "team")

    def test_accepted_write_survives_a_failed_confirmation_read(self):
        import tempfile
        from pathlib import Path
        from connector import Store
        from transport import RemoteError
        from unittest.mock import Mock

        meeting = {
            "workspace": "example",
            "opt_in": True,
            "share_with_workspace": True,
            "speakers": {"7": "speaker"},
        }
        rows = [
            {
                "participant": {"id": 7, "name": "Sample"},
                "words": [{"text": "Sample", "start_timestamp": {"relative": 0}}],
            }
        ]
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, {"MEM0_API_KEY": "fixture"}),
        ):
            store, adapter = Store(Path(tmp) / "state.db"), Provider()
            adapter.call = Mock(side_effect=[{"results": []}, RemoteError(404)])
            with self.assertRaisesRegex(ValueError, "accepted the write"):
                store.ingest("source", meeting, rows, adapter)
            adapter.call.reset_mock()
            adapter.call.side_effect = [{"results": [{"id": "record"}]}]
            self.assertEqual(
                store.ingest("source", meeting, rows, adapter)["written"], 1
            )
            self.assertEqual(adapter.call.call_count, 1)
            self.assertEqual(adapter.call.call_args.args[1], "/v3/memories/")
