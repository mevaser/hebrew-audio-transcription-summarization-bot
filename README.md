# [![Hebrew Transcription Bot — open the interactive demo](.github/cover.png)](https://mevaserzehoray.com/voice/index.html?lang=en)

**[Try the demo](https://mevaserzehoray.com/voice/index.html?lang=en) · [Improved code](https://github.com/mevaser/hebrew-audio-transcription-summarization-bot/tree/feature/private-transcription-jobs) · [Test results](https://github.com/mevaser/hebrew-audio-transcription-summarization-bot/actions/runs/51600133661) · [Original version](https://github.com/mevaser/hebrew-audio-transcription-summarization-bot/tree/f2ad6917b4398d6200c2ed26478ae3ba85f9f5a0)**

> **Engineering follow-up** — I separated concurrent conversations into private jobs so a failed summary can reuse the saved transcript.

**Python · Telegram · FFmpeg · IvritAI · OpenAI**  
[Try the interactive demo](https://mevaserzehoray.com/voice/index.html?lang=en) · [Audio handling](handlers/audio_handler.py) · [Transcription pipeline](processors/transcription_processor.py)

Long Hebrew voice updates often arrived as several Telegram messages. Reviewing them meant listening to every part in order. I built a bot that joins the recordings and returns a transcript and a structured summary in the same chat.

**Reported impact** · Reviewing an update took about **3 minutes instead of 20** in the original workflow. These are user estimates of review time, separate from processing latency.

## How it works

1. The user sends audio or a voice note and can add more parts before processing.
2. The [merge processor](processors/merge_processor.py) uses FFmpeg to combine recordings.
3. The [IvritAI wrapper](utils/ivritAI_utils.py) sends audio for transcription through RunPod.
4. The bot saves the transcript locally and can request a summary through the [OpenAI integration](utils/llm_utils.py).
5. Long responses are split into messages that fit Telegram's size limit.

## Engineering decisions

- **Keep the chat responsive.** Transcription is blocking work. I run it in a worker thread with `asyncio.to_thread` so the bot can keep sending progress indicators.
- **Handle one update as a unit.** Combining parts before summarization gives the model context across recording boundaries.
- **Compare Hebrew transcription quality.** I evaluated candidate engines using character and word error rates. IvritAI had the lowest error rates on the sample below.

## Offline tests

[![Offline tests](https://github.com/mevaser/hebrew-audio-transcription-summarization-bot/actions/workflows/offline.yml/badge.svg)](https://github.com/mevaser/hebrew-audio-transcription-summarization-bot/actions/workflows/offline.yml)

Run `python -S -m unittest discover -s tests -v` from the repository root with Python 3.10+. The suite uses the standard library and simulated provider responses. No keys, recordings, FFmpeg installation or paid inference are needed.

One regression test models a 500-second recording. With 240-second windows and a two-second overlap, the expected start times are 0, 238 and 476 seconds. The test catches a previous bug where a fourth window replayed audio from second 260. Other tests cover missing responses, cleanup, Hebrew text and the three delivery modes. They do not measure speech recognition accuracy.

## Run locally

The portfolio demo works without credentials. Running the actual bot requires a Telegram bot token and a configured RunPod endpoint. RunPod and OpenAI usage can incur charges. Only process recordings you have permission to share with these providers.

Use Python 3.10+ and install FFmpeg with both `ffmpeg` and `ffprobe` on your PATH.

```powershell
git clone https://github.com/mevaser/hebrew-audio-transcription-summarization-bot.git
cd hebrew-audio-transcription-summarization-bot
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# For macOS or Linux, replace the activation line with
# source .venv/bin/activate
python -m pip install -r requirements.txt
```

Create a local `.env` file. Keep credentials and user recordings out of Git.

```dotenv
TELEGRAM_BOT_TOKEN=
RUNPOD_API_KEY=
RUNPOD_ENDPOINT_ID=
OPENAI_API_KEY=
```

Start with `python bot.py`. Send a short test recording to your bot, then try a multipart update and check that the final sentence appears in the transcript.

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
