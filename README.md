# Mem0 Meeting Memory for Recalling Decisions by Speaker

Mem0 stores exact speaker turns through the v3 additive endpoint with inference disabled. A workspace plus verified participant identifies a private Mem0 user. Explicit team sharing uses a different user. One source chunk maps to a Mem0 run ID and memory ID. A follow-up can ask about preferences, decisions and commitments in the speaker’s own words.

[Provider API](https://docs.mem0.ai/api-reference/memory/add-memories)

For meeting hosts and participants, start with the [meeting quickstart](quickstart.md).

## Requirements

Use Python 3.9 or later on Linux or macOS. The connector uses the standard library, including SQLite and POSIX file locking. Supply `MEETSTREAM_API_KEY`, `MEM0_API_KEY` and a per-bot callback token. The follow-up agent needs MeetStream-managed pipeline credentials and a reachable HTTPS callback.

## Connect MeetStream

For a live deployment, copy the two templates and enter your own workspace, source bot and follow-up bot. Keep the real settings private.

```sh
umask 077
cp -n .env.example .env
cp -n meetings.example.json meetings.json
# Fill .env with your sandbox values before loading it into this shell.
set -a
. ./.env
set +a
```

1. Enter the opted-in source bot ID, workspace and verified roster. Enable formatted post-call transcription on the source meeting.
2. After `transcription.processed`, invoke the importer below from a trusted worker. It calls the official bot transcript endpoint. An exported formatted transcript also works with `--file transcript.json`. While transcription is processing, the command exits with status 75 for rescheduling. A skipped transcription returns `status: skipped` and writes zero records. Source IDs and timestamps survive service restarts.
3. Generate a distinct random token of at least 32 characters for the follow-up bot. Store it in `MIA_FOLLOWUP_TOKEN` in both the setup and serving environments. Start the server, then expose only its `/recall` route through a TLS reverse proxy with connection and request limits. Keep its SQLite database on a private persistent local volume.
4. Create a MIA configuration with the setup command below. Use the returned `agent_config_id` with MeetStream’s Create Bot endpoint to launch the follow-up. Enter the returned bot ID in `meetings.json` and set its audience before asking a question. The service rereads the file on each turn. The MIA configuration uses MeetStream-managed pipeline keys and chat responses.
5. Ask the named agent which day the team agreed to ship the notebook. A sourced answer includes the prior bot ID and the offset in seconds. Empty results and provider timeouts return a small empty context so the meeting can continue.

```sh
python3 connector.py sync SOURCE_BOT_ID
python3 connector.py sources example-workspace SOURCE_BOT_ID
python3 connector.py serve --port 8787
# In a second terminal with the same exported configuration
python3 agent_setup.py --name 'Meeting Memory' --endpoint https://YOUR_HOST/recall --token-env MIA_FOLLOWUP_TOKEN
```

[MeetStream transcript contract](https://docs.meetstream.ai/api-reference/api-endpoints/transcription/get-transcript-by-bot-id) · [MIA custom functions](https://docs.meetstream.ai/guides/mia/mia-custom-configurations) · [Launch a configured agent](https://docs.meetstream.ai/guides/mia/create-an-agent)

## Consent and retrieval

Private imports require an operator-verified roster mapping. MeetStream’s numeric participant ID is local to one call. Map it again in each source call. Two people with the same display name remain separate. The legacy name-only format and unmapped speakers are skipped for personal memory.

A MIA response is visible to the room. After the participant approves sharing a specific excerpt with the follow-up call, copy that source ID into its `room_releases` list and set `private_audience` to their stable ID. Other private excerpts stay inaccessible. Use a fresh callback token per destination bot. Removing a release stops future lookups for that excerpt in that room. Set `share_with_workspace` to true on a source only when the speaker consents to workspace-wide recall. A follow-up without `private_audience` searches the team scope.

The server checks the function token, the `X-Bot-ID`, and the bot ID in the authenticated function request body. Model-generated arguments may contain only a query. The local ledger independently checks workspace, audience, source ID, remote ID and deletion state. Each turn returns up to three cited excerpts with 360 text characters each, within a 3.5-second application deadline.

## Retention, deletion and recovery

Choose a retention period appropriate to your workspace. Run this command when consent is withdrawn or the retention period ends.

```sh
python3 connector.py forget example-workspace SOURCE_BOT_ID
```

This immediately tombstones the meeting, rejects subsequent imports and removes it from recall while provider deletion runs. Retry the command after a provider outage. The connector deletes each recorded memory ID using the Mem0 deletion endpoint. A tombstone stores only the workspace and bot ID. The provider stores the source text. The local ledger holds source identifiers, speaker labels and offsets until removal. The original MeetStream recording and data already delivered into meeting chat have separate retention policies.

A write interrupted before acknowledgment is reconciled using its exact source identity. The connector stops if it cannot determine whether the provider committed the write. Only after the provider’s activity confirms a source was never written, run `python3 connector.py release-unconfirmed SOURCE_ID --confirmed-never-written` and repeat the import. This preserves one logical record across retries. Back up the SQLite ledger and protected meeting configuration together.

## Troubleshooting

| Symptom | Code to inspect | Focused offline test |
| --- | --- | --- |
| Import repeats a write or returns the wrong speaker or offset | [connector.py](connector.py), `turns` and `Store.ingest` | `python3 -m unittest -v test_connector.ConnectorTest.test_replay_concurrency_and_source_citation` |
| Recall survives withdrawal of consent | [connector.py](connector.py), `Store.forget` and `Store.recall` | `python3 -m unittest -v test_connector.ConnectorTest.test_forget_tombstones_even_when_provider_cannot_start` |
| Tests pass, but the provider returns no matching records | [provider.py](provider.py), `Provider.put` and `Provider.recover` | `python3 -m unittest -v test_provider` |
| MIA cannot call the tool or the function rejects its request | [agent_setup.py](agent_setup.py), `configuration`, and [connector.py](connector.py), `handler` | `python3 -m unittest -v test_connector.ConnectorTest.test_callback_scope_budget_deadline_and_auth` |

Run the full suite with `python3 -m unittest -v`. The callback tests start a short-lived server on loopback. The provider tests use synthetic API replies.
