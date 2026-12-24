"""Isolate synchronous SDK calls in a cancellable subprocess per stage."""
import asyncio
import contextlib
import json
import math
import os
from pathlib import Path
import signal
import sys

from .policy import Denied, Limits

FORMATS = 'ogg,mp3,wav,flac,mov,aac,matroska,webm'


async def command(*args, timeout, payload=None):
    process = await asyncio.create_subprocess_exec(
        *args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        env={k: v for k, v in os.environ.items() if k not in ('TELEGRAM_BOT_TOKEN', 'BOT_TOKEN')},
        stderr=asyncio.subprocess.DEVNULL, start_new_session=os.name == 'posix')
    try:
        output, _ = await asyncio.wait_for(process.communicate(payload), timeout)
        if process.returncode:
            raise RuntimeError('Processing failed')
        return output
    finally:
        if process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                if os.name == 'posix':
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
            await process.wait()


async def probe(path: Path):
    try:
        raw = await command(
            'ffprobe', '-v', 'error', '-protocol_whitelist', 'file',
            '-format_whitelist', FORMATS, '-select_streams', 'a:0',
            '-show_entries', 'stream=codec_type:format=duration', '-of', 'json',
            str(path), timeout=15)
        info = json.loads(raw)
        seconds = float(info['format']['duration'])
        if info['streams'][0]['codec_type'] != 'audio' or not math.isfinite(seconds) or seconds <= 0:
            raise ValueError
        return seconds
    except (ValueError, TypeError, KeyError, IndexError, RuntimeError, asyncio.TimeoutError):
        raise Denied('Invalid audio or unsupported format.') from None


class Provider:
    def __init__(self, limits: Limits):
        self.limits = limits

    async def __call__(self, stage, job):
        if not self.limits.live:
            raise Denied('Cloud processing is disabled.')
        data = json.dumps(dict(stage=stage, folder=str(job.folder.resolve()),
                               parts=job.parts)).encode()
        output = await command(sys.executable, '-m', 'jobs.provider',
                               timeout=580, payload=data)
        return json.loads(output)['text']


def run(data):
    if not Limits.from_env().live:
        raise Denied('Cloud processing is disabled.')
    folder = Path(data['folder'])
    if data['stage'] == 'summarize':
        from utils.llm_utils import summarize_text
        return summarize_text((folder / 'transcript.txt').read_text(encoding='utf8'))
    if data['stage'] != 'transcribe':
        raise ValueError('Unknown stage')
    from processors.merge_processor import MergeProcessor
    from utils.ivritAI_utils import transcribe_audio
    files = [str(folder / name) for name in data['parts']]
    source = files[0] if len(files) == 1 else MergeProcessor(str(folder)).merge(files, 'merged')
    return transcribe_audio(source)[0]


if __name__ == '__main__':
    with contextlib.redirect_stdout(sys.stderr):
        result = run(json.load(sys.stdin.buffer))
    print(json.dumps({'text': result}))
