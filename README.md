# [![Hebrew Transcription Bot — open the interactive demo](.github/cover.png)](https://mevaserzehoray.com/voice/index.html?lang=en)

**Python · Telegram · FFmpeg · IvritAI · OpenAI**  
[Try the interactive demo](https://mevaserzehoray.com/voice/index.html?lang=en) · [Audio handling](handlers/gateway.py) · [Transcription pipeline](jobs/service.py)

Long Hebrew voice updates often arrived as several Telegram messages. Reviewing them meant listening to every part in order. I built a bot that joins the recordings and returns a transcript and a structured summary in the same chat.

**Reported impact** · Reviewing an update took about **3 minutes instead of 20** in the original workflow. These are user estimates of review time, separate from processing latency.

## Private jobs · development branch

[Design and trade-offs](docs/private-jobs.md) · [Original version](https://github.com/mevaser/hebrew-audio-transcription-summarization-bot/tree/f2ad6917b4398d6200c2ed26478ae3ba85f9f5a0)

The original prototype handled one team's workflow. This branch isolates conversations, limits concurrency and saves intermediate results. The portfolio demo and the reported time savings describe the original project. The changes here have been tested offline.

## Engineering decisions

- **Who owns a transcript?** A job belongs to a user and a private chat. A UUID separates recordings received in the same second. Each button is checked against the latest job for that owner.
- **What happens when a summary fails?** The transcript is saved before summarization. A manual retry reuses completed stages. No automatic provider replay occurs on restart.
- **How does a long recording affect other people?** Two workers take jobs from a bounded queue. The bot accepts at most one active job per owner. Slow provider calls run in separate processes.
- **What prevents accidental spend?** The default configuration blocks cloud processing even when API keys exist. CI uses only Python's standard library. Daily limits count job attempts and cannot guarantee a currency cap when cloud processing is explicitly enabled.

## Offline tests

[![Offline tests](https://github.com/mevaser/hebrew-audio-transcription-summarization-bot/actions/workflows/offline.yml/badge.svg?branch=feature%2Fprivate-transcription-jobs)](https://github.com/mevaser/hebrew-audio-transcription-summarization-bot/actions/workflows/offline.yml)

Run `python -S -m unittest discover -s tests -v` from the repository root with Python 3.10+. The suite uses the standard library and simulated provider responses. No keys, recordings, FFmpeg installation or paid inference are needed.

One regression test models a 500-second recording. With 240-second windows and a two-second overlap, the expected start times are 0, 238 and 476 seconds. The test catches a previous bug where a fourth window replayed audio from second 260. Other tests cover missing responses, cleanup, Hebrew text and the three delivery modes. They do not measure speech recognition accuracy.

## Local setup

For the free test suite, run the command above directly after checkout. No installation is required. To inspect the Telegram interface separately, use Python 3.11+ in a virtual environment and install the base dependencies.

```bash
git clone --branch feature/private-transcription-jobs https://github.com/mevaser/hebrew-audio-transcription-summarization-bot.git
cd hebrew-audio-transcription-summarization-bot
python -m pip install -r requirements.txt
```

Copy [.env.example](.env.example) to a private local `.env`. Supply your own Telegram token and comma-separated numeric user IDs for private chats. Run `python bot.py` only when you intend to connect to Telegram. Commands include `/start`, `/status`, `/resume`, `/transcript` and `/cancel`.

With the default settings, you can inspect the menu. Audio and text processing stay off. The optional original RunPod and OpenAI adapters require separate dependencies, provider credentials and explicit paid opt-in. See the [operating notes](docs/private-jobs.md) before considering a live deployment.

## Evaluation

[Comparison scripts](compare_transcripts/) · Lower values indicate fewer errors. The sample is specific to this workflow.

| Model       | CER     | WER     |
| ----------- | ------- | ------- |
| Whisper     | 8.2     | 17.2    |
| IvritAI     | **0.9** | **2.3** |
| TurboScribe | 11.6    | 27.8    |

The comparison scripts are separate from the Telegram runtime and may require additional dependencies. [test.py](test.py) checks the local PyTorch and CUDA environment only.

## License

This project is provided for educational and demonstration purposes.

It is **not affiliated with OpenAI, Google, RunPod, or IvritAI.**
