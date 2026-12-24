"""Offline regression tests. No provider SDKs, credentials or recordings required."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

# The production adapter initializes its model on import. Replace SDKs first.
with patch.dict(os.environ, RUNPOD_API_KEY="offline", RUNPOD_ENDPOINT_ID="offline"), patch.dict(
    sys.modules, {name: Mock() for name in (
        "ivrit", "dotenv", "telegram", "telegram.constants", "utils.log_utils"
    )}
):
    from utils import ivritAI_utils as asr
    from processors import transcription_processor as pipeline
    from processors.merge_processor import MergeProcessor


class AudioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "input.opus"
        self.src.touch()

    def test_split_covers_tail_once_in_order(self):
        for seconds, expected in [(240, [0]), (241, [0, 238]), (478, [0, 238]),
                                  (478.1, [0, 238, 476]), (500, [0, 238, 476])]:
            with self.subTest(seconds=seconds), patch.object(
                asr, "_probe_duration_seconds", return_value=seconds
            ), patch.object(asr.subprocess, "check_call") as encode:
                asr._split_with_overlap(self.src, 240, 2, self.root)
                commands = [c.args[0] for c in encode.call_args_list]
                starts = [float(cmd[cmd.index("-ss") + 1]) for cmd in commands]
                self.assertEqual(starts, expected)
                self.assertGreaterEqual(starts[-1] + float(commands[-1][commands[-1].index("-t")+1]), seconds)

    def test_progress_and_final_sentence(self):
        with patch.object(asr, "_probe_duration_seconds", return_value=500), patch.object(
            asr.subprocess, "check_call"
        ), patch.object(asr.model, "transcribe", side_effect=["ראשון", "שני", "משפט אחרון"]) as model:
            progress = []
            text, _ = asr.transcribe_audio(self.src, progress_cb=lambda i, n: progress.append((i,n)))
            self.assertEqual(text, "ראשון שני משפט אחרון")
            self.assertEqual(progress, [(1, 3), (2, 3), (3, 3)])
            self.assertEqual(model.call_count, 3)
            self.assertFalse((self.root / "input_chunks").exists())

    def test_provider_error_identifies_chunk_and_cleans_up(self):
        with patch.object(asr, "_probe_duration_seconds", return_value=241), patch.object(
            asr.subprocess, "check_call"
        ), patch.object(asr.model, "transcribe", side_effect=["ok", TimeoutError()]):
            with self.assertRaisesRegex(RuntimeError, "chunk 2/2"):
                asr.transcribe_audio(self.src)
            self.assertFalse((self.root / "input_chunks").exists())

    def test_short_file_uses_one_request(self):
        with patch.object(asr, "_probe_duration_seconds", return_value=240), patch.object(
            asr.model, "transcribe", return_value={"text": "שלום"}
        ) as model:
            self.assertEqual(asr.transcribe_audio(self.src)[0], "שלום")
            model.assert_called_once()

    def test_overlap_preserves_last_words(self):
        parts = ["אחד משפט משותף ארוך", "משפט משותף ארוך סוף"]
        self.assertEqual(asr._stitch_with_overlap_text(parts), "אחד משפט משותף ארוך סוף")

    def test_empty_tail_is_visible(self):
        self.assertIn("UNTRANSCRIBED", asr._stitch_with_overlap_text(["שלום", ""]))

    def test_segments_from_generator(self):
        segments = ({"text": s} for s in ["א", "ב"])
        self.assertEqual(asr._extract_text_safe(segments), "א ב")

    def test_invalid_merge_inputs(self):
        merger = MergeProcessor(str(self.root))
        with self.assertRaises(ValueError):
            merger.merge([], "out")
        with self.assertRaises(FileNotFoundError):
            merger.merge([str(self.root / "missing")], "out")

    def test_telegram_limits(self):
        for text in ["שלום " * 1900, "א" * 7601]:
            parts = list(pipeline._chunk_for_telegram(text))
            self.assertTrue(all(0 < len(s) <= 3800 for s in parts))
            self.assertEqual("".join("".join(parts).split()), "".join(text.split()))


class BotTests(unittest.IsolatedAsyncioTestCase):
    async def test_summary_modes(self):
        for mode in ("transcribe", "summarize", "both"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp, patch.object(
                pipeline, "SUMMARIES_DIR", tmp
            ), patch.object(pipeline, "ATTACH_TXT_FILES", False), patch.object(
                pipeline, "transcribe_audio", return_value=("טקסט מלא", 0.1)
            ):
                message = AsyncMock()
                update = SimpleNamespace(effective_message=message, effective_chat=None, effective_user=None)
                service = Mock()
                service.summarize.return_value = "תקציר"
                await pipeline.TranscriptionProcessor(tmp).process_file(
                    update, "dummy.opus", mode=mode, summarizer=service
                )
                replies = [call.args[0] for call in message.reply_text.await_args_list]
                self.assertEqual("טקסט מלא" in replies, mode != "summarize")
                self.assertEqual("תקציר" in replies, mode != "transcribe")
                if mode == "transcribe":
                    service.summarize.assert_not_called()
                else:
                    service.summarize.assert_called_once_with("טקסט מלא")
