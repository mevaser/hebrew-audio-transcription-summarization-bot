import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jobs.policy import Limits, Denied
from jobs.storage import Owner, Store
from jobs.provider import Provider, probe
from handlers.messages import chunks


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_even_with_keys(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict('os.environ', {
            'OPENAI_API_KEY': 'dummy', 'RUNPOD_API_KEY': 'dummy'
        }), patch('asyncio.create_subprocess_exec') as spawn:
            job = Store(Path(tmp)).create(Owner(1, 1), 'both')
            for stage in ('summarize', 'transcribe'):
                with self.assertRaises(Denied):
                    await Provider(Limits())(stage, job)
            spawn.assert_not_called()

    async def test_invalid_media(self):
        with patch('jobs.provider.command', return_value=b'not audio'):
            with self.assertRaises(Denied):
                await probe(Path('mock.audio'))

    async def test_timeout_stops_process(self):
        from jobs.provider import command
        import sys
        with self.assertRaises(asyncio.TimeoutError):
            await command(sys.executable, '-c', 'import time; time.sleep(5)', timeout=.05)

    def test_utf16_message_budget(self):
        parts = list(chunks('🙂' * 4000))
        self.assertTrue(all(len(p.encode('utf-16-le')) <= 7600 for p in parts))
        self.assertEqual(''.join(parts), '🙂' * 4000)
