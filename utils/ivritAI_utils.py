# utils/ivritAI_utils.py – IvritAI wrapper for transcription via Runpod
import os
import time
import shutil
import subprocess
from pathlib import Path
from typing import Tuple, Union, Optional, Callable, Iterable, Any

from functools import lru_cache

CHUNK_SEC, OVERLAP_SEC = 240, 2
FFMPEG_BIN, FFPROBE_BIN = "ffmpeg", "ffprobe"


@lru_cache(maxsize=1)
def get_model():
    from jobs.policy import Limits
    if not Limits.from_env().live:
        raise RuntimeError("Cloud processing disabled")
    import ivrit
    return ivrit.load_model(
        engine="runpod", model="ivrit-ai/whisper-large-v3-turbo-ct2",
        api_key=os.environ["RUNPOD_API_KEY"], endpoint_id=os.environ["RUNPOD_ENDPOINT_ID"],
    )


def _probe_duration_seconds(path: Path) -> float:
    """Return audio duration in seconds using ffprobe."""
    out = subprocess.check_output(
        [
            FFPROBE_BIN,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True, timeout=15,
    ).strip()
    return float(out) if out else 0.0


def _split_with_overlap(
    src: Path, chunk_sec: int, overlap_sec: float, dst_dir: Path
) -> list[Path]:
    """
    Split audio into fixed-length chunks with a small overlap to avoid cutting
    words in the middle. Re-encodes to Opus to avoid edge/keyframe issues.
    Always guarantees a final chunk that reaches the end of the file.
    """
    dst_dir.mkdir(parents=True, exist_ok=True)
    dur = _probe_duration_seconds(src)

    # Starting points every (chunk - overlap) seconds
    step = max(1.0, float(chunk_sec) - float(overlap_sec))
    # Stop as soon as the current window covers the end. Appending a
    # full-length tail window here would replay earlier audio out of order.
    starts = [0.0]
    while starts[-1] + chunk_sec < dur:
        starts.append(starts[-1] + step)

    paths: list[Path] = []
    for i, start in enumerate(starts):
        out = dst_dir / f"chunk_{i:03d}.opus"
        # Re-encode to clean Opus chunk (avoids '-c copy' edge cut issues)
        subprocess.check_call(
            [
                FFMPEG_BIN,
                "-y",
                "-ss",
                f"{start:.3f}",
                "-t",
                f"{float(chunk_sec):.3f}",
                "-i",
                str(src),
                "-vn",
                "-c:a",
                "libopus",
                "-b:a",
                "64k",
                "-ar",
                "48000",
                "-ac",
                "1",
                str(out),
            ], timeout=90
        )
        paths.append(out)

    return paths


def _extract_text_safe(result: Any) -> str:
    """
    Safely extract text from various possible return types of get_model().transcribe().
    Supports dicts, strings, and generators/iterables of dicts/strings.
    """
    # dict-like
    if isinstance(result, dict):
        txt = result.get("text", "")
        return (txt or "").strip()

    # plain string
    if isinstance(result, str):
        return result.strip()

    # bytes (rare)
    if isinstance(result, (bytes, bytearray)):
        try:
            return bytes(result).decode("utf-8", errors="ignore").strip()
        except Exception:
            return str(result).strip()

    # generator / iterable of segments or strings
    if isinstance(result, Iterable):
        parts: list[str] = []
        for item in result:
            if isinstance(item, dict):
                parts.append(str(item.get("text", "")).strip())
            elif isinstance(item, str):
                parts.append(item.strip())
            elif isinstance(item, (bytes, bytearray)):
                try:
                    parts.append(bytes(item).decode("utf-8", errors="ignore").strip())
                except Exception:
                    parts.append(str(item).strip())
            else:
                parts.append(str(item).strip())
        return " ".join(p for p in parts if p).strip()

    # fallback
    return str(result or "").strip()


def _stitch_with_overlap_text(
    chunks_texts: list[str], min_k: int = 10, max_k: int = 80
) -> str:
    """
    Merge transcripts by removing duplicated overlap between the end of the
    previous chunk and the start of the current one.

    If a chunk returns empty text, we insert a visible marker instead of
    silently dropping it—so missing tails won't vanish unnoticed.
    """
    out: list[str] = []
    for i, txt in enumerate(chunks_texts):
        cur = (txt or "").strip()

        if i == 0:
            out.append(cur if cur else "[[ UNTRANSCRIBED CHUNK ]]")
            continue

        if not cur:
            out.append("[[ UNTRANSCRIBED CHUNK ]]")
            continue

        prev = out[-1]
        k_found = 0
        max_try = min(max_k, len(prev), len(cur))
        for k in range(max_try, min_k - 1, -1):
            if prev[-k:] == cur[:k]:
                k_found = k
                break

        out[-1] = prev + ("" if k_found else " ") + cur[k_found:]

    return "\n".join(s for s in out if s).strip()


# ─── Public API ───────────────────────────────────────────────────────────────
def transcribe_audio(
    path: Union[str, os.PathLike[str]],
    *,
    language: str = "he",
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> Tuple[str, float]:
    """
    Transcribe Hebrew audio using IvritAI via Runpod.
    For long audio, automatically chunk with overlap to stay under API payload limits.

    Args:
        path: Path to the audio file.
        language: ASR language code ('he' default).
        progress_cb: Optional callback reporting (chunk_index, total_chunks).

    Returns:
        (transcript_text, elapsed_seconds)
    """
    audio_path = Path(path).expanduser().resolve()
    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    t0 = time.perf_counter()
    duration_sec = _probe_duration_seconds(audio_path)
    if not 0 < duration_sec <= 1801:
        raise ValueError("Invalid duration")

    # Short files: one-shot
    if duration_sec <= CHUNK_SEC:
        try:
            raw = get_model().transcribe(path=str(audio_path), language=language) or {}
        except Exception as e:
            raise RuntimeError(f"Transcription failed for {audio_path}: {e}") from e

        text = _extract_text_safe(raw)
        return text, time.perf_counter() - t0

    # Long files: chunk with overlap
    tmp_dir = audio_path.parent / f"{audio_path.stem}_chunks"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir, ignore_errors=True)

    try:
        chunks = _split_with_overlap(audio_path, CHUNK_SEC, OVERLAP_SEC, tmp_dir)
        texts = []
        for i, ch in enumerate(chunks, 1):
            if progress_cb:
                progress_cb(i, len(chunks))
            try:
                raw = get_model().transcribe(path=str(ch), language=language)
                texts.append(_extract_text_safe(raw))
            except Exception as exc:
                raise RuntimeError(f"Transcription failed for chunk {i}/{len(chunks)}") from exc
        return _stitch_with_overlap_text(texts), time.perf_counter() - t0
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
