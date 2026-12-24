"""Offline regression tests. No provider SDKs, credentials or recordings required."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from utils import ivritAI_utils as asr
from processors.merge_processor import MergeProcessor
from handlers.messages import chunks


class AudioTests(unittest.TestCase):
    def setUp(self):
        self.model = Mock()
        stub = patch.object(asr, "get_model", return_value=self.model)
        stub.start()
        self.addCleanup(stub.stop)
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
        ), patch.object(self.model, "transcribe", side_effect=["ראשון", "שני", "משפט אחרון"]) as model:
            progress = []
            text, _ = asr.transcribe_audio(self.src, progress_cb=lambda i, n: progress.append((i,n)))
            self.assertEqual(text, "ראשון שני משפט אחרון")
            self.assertEqual(progress, [(1, 3), (2, 3), (3, 3)])
            self.assertEqual(model.call_count, 3)
            self.assertFalse((self.root / "input_chunks").exists())

    def test_provider_error_identifies_chunk_and_cleans_up(self):
        with patch.object(asr, "_probe_duration_seconds", return_value=241), patch.object(
            asr.subprocess, "check_call"
        ), patch.object(self.model, "transcribe", side_effect=["ok", TimeoutError()]):
            with self.assertRaisesRegex(RuntimeError, "chunk 2/2"):
                asr.transcribe_audio(self.src)
            self.assertFalse((self.root / "input_chunks").exists())

    def test_short_file_uses_one_request(self):
        with patch.object(asr, "_probe_duration_seconds", return_value=240), patch.object(
            self.model, "transcribe", return_value={"text": "שלום"}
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
            parts = list(chunks(text))
            self.assertTrue(all(0 < len(s) <= 3800 for s in parts))
            self.assertEqual("".join("".join(parts).split()), "".join(text.split()))
