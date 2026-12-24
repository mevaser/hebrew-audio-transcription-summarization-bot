import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, patch

from handlers.gateway import Gateway
from jobs.policy import Limits
from jobs.storage import Owner


class GatewayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bot = AsyncMock()
        self.provider = AsyncMock(return_value='sample')
        self.gateway = Gateway(Path(tmp.name), Limits(users={1, 2}, live=True),
                               self.bot, self.provider)
        self.gateway.start()
        self.addAsyncCleanup(self.gateway.close)
        self.owner = Owner(1, 1)

    def update(self, uid=1, text=None, action=None, doc=None, audio=None):
        return Obj(effective_user=Obj(id=uid), effective_chat=Obj(id=uid, type='private'),
                   effective_message=Obj(text=text, document=doc, voice=audio, audio=None),
                   callback_query=Obj(data=action, answer=AsyncMock()) if action else None)

    async def send(self, **kwargs):
        await self.gateway.handle(self.update(**kwargs), None)
        await self.gateway.queue.join()

    async def test_deny_unknown_before_download(self):
        upload = AsyncMock()
        await self.send(uid=3, audio=upload)
        upload.get_file.assert_not_called()

    async def test_private_summary_only(self):
        await self.send(action='summarize')
        await self.send(text='my text')
        await self.send(uid=2, action='summarize')
        self.provider.assert_awaited_once()
        self.assertIsNone(self.gateway.store.latest(Owner(2, 2)))

    async def test_foreign_buttons(self):
        job = self.gateway.store.create(self.owner, 'both')
        job.write('transcript', 'user one')
        for action in ('run', 'get', 'cancel', 'summary'):
            await self.send(uid=2, action=action + ':' + job.id)
        self.provider.assert_not_called()
        self.assertTrue(job.folder.exists())
        self.assertNotIn('user one', str(self.bot.mock_calls))

    async def test_document_never_uses_client_filename(self):
        await self.send(action='summarize')
        doc = AsyncMock(file_name='report.txt', file_size=4, mime_type='text/plain')
        doc.get_file.return_value.download_as_bytearray.return_value = b'test'
        await self.send(doc=doc)
        job = self.gateway.store.latest(self.owner)
        self.assertEqual(job.read('transcript'), 'test')
        self.assertFalse(list(job.folder.rglob('report.txt')))

    async def test_audio_then_cancel(self):
        voice = AsyncMock(mime_type='audio/ogg', duration=4, file_size=4)
        async def download(custom_path):
            Path(custom_path).write_bytes(b'test')
        voice.get_file.return_value.download_to_drive.side_effect = download
        with patch('handlers.gateway.probe', return_value=4):
            await self.send(audio=voice)
            await self.send(audio=voice)
        job = self.gateway.store.latest(self.owner)
        self.assertEqual(len(set(job.parts)), 2)
        await self.send(text='/cancel')
        self.assertFalse(job.folder.exists())

    async def test_disabled_default(self):
        self.gateway.limits = Limits(users={1})
        await self.send(action='summarize')
        await self.send(text='test')
        self.provider.assert_not_called()
        self.assertIsNone(self.gateway.store.latest(self.owner))

    async def test_delivery_mode_and_attachment(self):
        await self.send(action='transcribe')
        job = self.gateway.store.create(self.owner, 'transcribe')
        job.parts.append('part.audio')
        await self.send(action='run:' + job.id)
        self.assertEqual(job.state, 'done')
        self.assertEqual(self.provider.await_count, 1)
        self.bot.send_document.assert_awaited_once()
        self.assertEqual(self.bot.send_document.await_args.kwargs['chat_id'], 1)

    async def test_old_buttons_cannot_cancel_new_job(self):
        old = self.gateway.store.create(self.owner, 'both')
        old.set_state('done')
        new = self.gateway.store.create(self.owner, 'both')
        await self.send(action='cancel:' + old.id)
        self.assertTrue(new.folder.exists())

    async def test_text_never_sent_to_transcription(self):
        await self.send(action='summarize')
        await self.send(text='hello')
        self.assertEqual(self.provider.await_args.args[0], 'summarize')
        await self.send(text='/resume')
        self.provider.assert_awaited_once()

    async def test_invalid_download_cleanup(self):
        voice = AsyncMock(mime_type='audio/ogg', duration=4, file_size=4)
        voice.get_file.side_effect = RuntimeError('private failure')
        await self.send(audio=voice)
        self.assertIsNone(self.gateway.store.latest(self.owner))
        self.assertNotIn('private failure', str(self.bot.mock_calls))

    async def test_empty_output_gets_recovery_buttons(self):
        self.provider.return_value = ''
        await self.send(action='summarize')
        await self.send(text='private input')
        self.assertEqual(self.gateway.store.latest(self.owner).state, 'paused')
        self.assertNotIn('private input', str(self.bot.mock_calls))
        self.assertIn('Get transcript', str(self.bot.mock_calls))

    async def test_attachment_failure_keeps_result(self):
        self.bot.send_document.side_effect = RuntimeError('sensitive details')
        await self.send(action='summarize')
        await self.send(text='input')
        self.assertEqual(self.gateway.store.latest(self.owner).state, 'done')

    async def test_expired_queued_button_cannot_release_new_draft(self):
        job = self.gateway.store.create(self.owner, 'transcribe')
        job.parts.append('one.audio')
        await self.send(action='run:' + job.id)
        await self.send(action='run:' + job.id)
        self.provider.assert_awaited_once()
