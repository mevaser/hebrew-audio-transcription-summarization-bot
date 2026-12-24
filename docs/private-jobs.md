# Private transcription jobs

## What the regression tests protect

A timestamp was once the entire identifier for saved results. In an offline check, two jobs sharing a second produced two files where four were expected. The old summary handler could also look up the newest transcript across all chats. Neither issue requires a high traffic volume.

[Storage tests](../tests/test_storage.py) now fix the clock, create independent jobs and count artifacts. [Gateway tests](../tests/test_gateway.py) check authorization before download, stale buttons and summary ownership. [Service tests](../tests/test_service.py) verify that two workers can run together and that a failed summary does not cause a second transcription.

## Execution model

```mermaid
flowchart LR
    A[Private chat] --> B[Allowlist and rate check]
    B --> C[Owner and job store]
    C --> D[Daily budget and queue]
    D --> E[Worker 1]
    D --> F[Worker 2]
    E --> G[Provider process]
    F --> G
    G --> H[Save transcript]
    H --> I[Optional summary]
    I --> J[Deliver to owner]
```

The [gateway](../handlers/gateway.py) serializes requests per owner while handling up to eight Telegram updates concurrently. Two workers share twelve waiting slots. The [queue](../jobs/service.py) rejects a second active job from the same owner. The design assumes one bot process on one machine. Multiple replicas would require shared coordination.

Downloads use generated names. Audio metadata is checked before download and the actual media is inspected with ffprobe. The [merge processor](../processors/merge_processor.py) normalizes multipart audio. [IvritAI](../utils/ivritAI_utils.py) processes four-minute windows with two seconds of overlap. The text overlap heuristic is approximate. The [summary adapter](../utils/llm_utils.py) requests structured output.

## Defaults and retention

| Control | Default |
| --- | --- |
| Access | Explicit numeric user IDs in private chats only |
| Admission | 20 updates per user per rolling minute |
| Processing | 5 job attempts per user and 20 globally per UTC day, including retries |
| Audio | Up to 10 parts, 18 MB total and 30 minutes per job |
| Text | UTF-8 plain text, 200 KB and 50,000 characters maximum |
| Timeouts | 15 seconds for input inspection, 90 per merge subprocess, 580 per provider stage |
| Job files | 24 hours from the last state change, swept on startup and every five minutes while running |

The store defaults to `~/.transcription-bot`. Configure `BOT_DATA_DIR` on private, non-synced storage with restrictive OS permissions. SQLite tracks usage separately. Old quota rows are removed on subsequent activity. Job data is plaintext on disk. Protect the host and backups. IDs are part of the local directory hierarchy. Old data from the prototype is never loaded automatically or cleaned by this branch.

A restart leaves queued or running jobs paused. Use /status and /resume to continue the latest job. /transcript fetches its saved text. /cancel stops local work and deletes that job. Local deletion does not erase Telegram messages, backups or provider copies. Running work at an external provider may still finish after cancellation. If a provider completed before the local checkpoint was committed, a manual retry could repeat that stage. A delivery retry may repeat a Telegram message.

## Costs and test boundaries

Keep `ENABLE_PAID_PROVIDERS=off` for offline development. Bot startup requires a Telegram token and allowlist, while the tests require neither. The free test suite simulates Telegram, provider responses and most media operations. It measures neither live accuracy nor provider latency.

The optional cloud path needs FFmpeg and ffprobe on PATH, the separate requirements-cloud.txt environment, RUNPOD_API_KEY, RUNPOD_ENDPOINT_ID, OPENAI_API_KEY and an explicit consent value in [policy.py](../jobs/policy.py). The IvritAI SDK has large transitive dependencies. Cloud use can incur charges even on failed or retried jobs. One job may issue multiple provider requests. Review provider limits and user consent before any deployment. The optional comparison scripts in compare_transcripts are standalone tools outside this bot's controls.
