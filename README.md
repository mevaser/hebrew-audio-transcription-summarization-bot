# 🧠 Telegram Transcriber & Model Comparator

This project provides an automated pipeline to:

- Transcribe **Hebrew WhatsApp/Telegram audio messages**
- **Compare multiple transcription models**
- Automatically **summarize** the result with an LLM
- Supports **Telegram bot** integration for full automation

---

## 📂 Project Structure

```
TELEGRAM_TRANSCRIBER/
|
├── bot.py                     # Telegram bot entrypoint
│
├── handlers/                  # Bot interaction logic
│   ├── audio_handler.py       # Handle uploaded audio files
│   ├── callback_handler.py    # Route inline menu callbacks
│   ├── constants.py           # Constants and data directories
│   ├── menu_handler.py        # Main menu (mode selection)
│   ├── summary_handler.py     # Summary handling logic
│   └── transcription_handler.py
│
├── processors/                # Core processing
│   ├── merge_processor.py     # Merge multiple audio parts
│   ├── summary_processor.py   # Summarization pipeline
│   └── transcription_processor.py # Transcription pipeline
│
├── utils/                     # Utility modules
│   ├── ivritAI_utils.py       # IvritAI transcription (RunPod)
│   ├── llm_utils.py           # OpenAI GPT summarization
│   └── log_utils.py           # Logging utilities
│
├── compare_transcripts/       # Model evaluation tools
│   ├── transcribe_whisper.py
│   ├── transcribe_ivritai.py
│   ├── transcribe_google.py
│   ├── compare.py              # WER/similarity comparison
│   ├── evaluate.py             # Accuracy metrics vs. ground truth
│   ├── fix_opus_metadata.py
│   ├── convert_audio.py
│   └── requirements.txt
│
├── data/                      # Organized storage for bot processing
│   ├── audio_parts/
│   ├── merged_audio/
│   ├── parts/
│   ├── summaries/
│   └── transcripts/
│
├── logs/                      # Transcription logs
│   └── transcription.log
│
├── .env                       # API keys + secrets (ignored)
└── requirements.txt           # Main dependencies
```

---

## 🔁 Workflow

1. **Receive voice/audio** via Telegram or manual input.
2. Choose processing mode from the inline menu (Transcribe, Summarize, or Transcribe+Summarize).
3. For multi-part audios, after each upload the bot asks whether to add another part (➕ Yes) or process immediately (✅ No).
4. Audio is transcribed using **IvritAI (RunPod endpoint)**.
5. Transcript is saved to `.txt` and sent back via Telegram.
6. Summary is generated via **OpenAI GPT (default: gpt-4.1-mini)**.
7. Optional: compare transcription quality across models using `compare_transcripts/`.

---

## 🧪 Transcription Model Comparison

We evaluated three Hebrew transcription models:

| Model       | CER (%) | WER (%) |
| ----------- | ------- | ------- |
| Whisper     | 8.2     | 17.2    |
| **IvritAI** | **0.9** | **2.3** |
| TurboScribe | 11.6    | 27.8    |

👉 **IvritAI achieved the best accuracy** across both CER and WER metrics.

> CER = Character Error Rate
> WER = Word Error Rate

---

## 🤖 Telegram Bot Usage

Run locally:

```bash
python bot.py
```

Required `.env` keys:

```
BOT_TOKEN=your_telegram_bot_token
RUNPOD_API_KEY=your_runpod_api_key
RUNPOD_ENDPOINT_ID=your_ivritai_endpoint_id
OPENAI_API_KEY=your_openai_api_key
```

The bot menu allows you to select processing mode and manage multi-part uploads interactively.

---

## ✅ Features

- Hebrew transcription with **state-of-the-art accuracy** (IvritAI)
- Summarization using **OpenAI GPT models**
- Telegram bot interface with interactive inline menu
- Support for **multi-part WhatsApp/Telegram audios**
- Logging of transcription time, device, and audio length
- Tools for model comparison and evaluation

---

## 📌 Project Status

The project is **fully functional** for its main use case:
Transcribing and summarizing daily audio updates for a **traders and investors community manager**.

Remaining optional enhancements:

- WhatsApp integration (manual or API)

---

## 📄 License

This project was developed for a **private client** (a traders & investors community manager).
Not affiliated with OpenAI, Google, RunPod, or IvritAI.
