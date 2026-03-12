# 🧠 Hebrew Audio Transcription & Summarization Bot

AI pipeline that transcribes Hebrew Telegram / WhatsApp voice messages,
compares multiple speech-to-text models, and generates structured summaries.

Main capabilities:

- Hebrew ASR transcription
- Multi-part audio merging
- LLM summarization
- Model accuracy comparison (WER / CER)

Tech stack: Python · Telegram Bot API · IvritAI (RunPod) · OpenAI · ffmpeg

# 🚀 Features

- Hebrew speech-to-text transcription
- Automatic summarization using LLMs
- Telegram bot interface
- Multi-part audio message support
- Logging of transcription performance
- Tools for evaluating and comparing transcription models

---

# 📂 Project Structure

```
TELEGRAM_TRANSCRIBER/
│
├── bot.py                     # Telegram bot entry point
│
├── handlers/                  # Telegram interaction logic
│   ├── audio_handler.py
│   ├── callback_handler.py
│   ├── constants.py
│   ├── menu_handler.py
│   ├── summary_handler.py
│   └── transcription_handler.py
│
├── processors/                # Core processing logic
│   ├── merge_processor.py
│   ├── summary_processor.py
│   └── transcription_processor.py
│
├── utils/
│   ├── ivritAI_utils.py       # IvritAI transcription via RunPod
│   ├── llm_utils.py           # OpenAI summarization utilities
│   └── log_utils.py           # Logging utilities
│
├── compare_transcripts/       # Model comparison tools
│   ├── transcribe_whisper.py
│   ├── transcribe_ivritai.py
│   ├── transcribe_google.py
│   ├── compare.py
│   ├── evaluate.py
│   ├── convert_audio.py
│   └── fix_opus_metadata.py
│
├── data/                      # Runtime storage
│   ├── audio_parts/
│   ├── merged_audio/
│   ├── summaries/
│   └── transcripts/
│
├── logs/
│
├── requirements.txt
└── .env
```

---

# ⚙️ Installation

Clone the repository:

```bash
git clone https://github.com/<your-username>/telegram-transcriber.git
cd telegram-transcriber
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Create a `.env` file with the required configuration.

Example:

```
BOT_TOKEN=your_telegram_bot_token
RUNPOD_API_KEY=your_runpod_api_key
RUNPOD_ENDPOINT_ID=your_runpod_endpoint
OPENAI_API_KEY=your_openai_api_key
```

---

# ▶️ Running the Bot

Run the Telegram bot locally:

```bash
python bot.py
```

The bot will start listening for incoming Telegram audio messages.

---

# 🔁 Processing Workflow

1. User uploads an audio message.
2. The bot asks whether additional parts should be added.
3. Audio parts are merged if necessary.
4. Audio is transcribed using **IvritAI (RunPod)**.
5. Transcript is saved locally.
6. Summary is generated using **OpenAI GPT models**.
7. Results are returned to the Telegram chat.

---

# 🧪 Transcription Model Evaluation

The project includes tools for evaluating transcription quality across multiple models.

Example metrics used:

- WER – Word Error Rate
- CER – Character Error Rate

Example evaluation (sample dataset):

| Model       | CER     | WER     |
| ----------- | ------- | ------- |
| Whisper     | 8.2     | 17.2    |
| IvritAI     | **0.9** | **2.3** |
| TurboScribe | 11.6    | 27.8    |

IvritAI demonstrated the best Hebrew transcription accuracy in these tests.

---

# 🔐 Security Notes

This repository **does not contain**:

- API keys
- Telegram tokens
- audio files
- transcripts
- logs

All secrets must be configured locally using the `.env` file.

---

# 📌 Use Case

The system was built for a real-world workflow where long voice updates are shared regularly.

The bot converts those messages into:

- searchable transcripts
- concise summaries

allowing faster consumption of audio content.

---

# 🛠 Future Improvements

Potential enhancements include:

- WhatsApp integration
- Web dashboard for transcripts
- Searchable transcript database
- Model auto-selection based on audio quality

---

# 📄 License

This project is provided for educational and demonstration purposes.

It is **not affiliated with OpenAI, Google, RunPod, or IvritAI.**
