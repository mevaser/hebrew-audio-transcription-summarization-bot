"""Private Telegram adapter. Each action is authorized before any file access."""
import asyncio
import logging
import os
from collections import defaultdict
from contextlib import suppress

from jobs.policy import Budget, Denied, allow, parse_text, validate_audio
from jobs.provider import probe
from jobs.service import Queue, Pipeline
from jobs.storage import Store, Owner
from .messages import chunks

log = logging.getLogger(__name__)
MODES = [('Transcribe + summarize', 'both'), ('Transcribe', 'transcribe'),
         ('Summarize', 'summarize')]


class Gateway:
    def __init__(self, root, limits, bot, provider, keyboard=lambda rows: rows):
        self.limits, self.bot, self.keyboard = limits, bot, keyboard
        self.store = Store(root / 'jobs')
        self.budget = Budget(root / 'usage.sqlite', limits)
        self.queue = Queue(Pipeline(provider, self.deliver), self.budget, self.store)
        self.modes = {}
        self.locks = defaultdict(asyncio.Lock)
        self.attach = os.getenv('ATTACH_TXT_FILES', '1') == '1'

    def start(self):
        self.store.expire(self.limits.ttl)
        self.queue.start()
        self.cleaner = asyncio.create_task(self.clean())

    async def clean(self):
        while True:
            await asyncio.sleep(300)
            try:
                self.store.expire(self.limits.ttl)
            except OSError:
                log.warning('Cleanup failed. Will retry.')

    async def close(self):
        self.cleaner.cancel()
        with suppress(asyncio.CancelledError):
            await self.cleaner
        await self.queue.close()

    async def say(self, owner, text, buttons=None):
        await self.bot.send_message(chat_id=owner.chat, text=text,
                                    reply_markup=self.keyboard(buttons) if buttons else None)

    async def deliver(self, job, kind):
        if kind == 'paused':
            buttons = [('Resume', 'run:' + job.id), ('Cancel', 'cancel:' + job.id)]
            if job.read('transcript'):
                buttons.append(('Get transcript', 'get:' + job.id))
            await self.say(job.owner, 'Processing or delivery paused. Saved results are available.',
                           buttons)
            return
        text = job.read(kind)
        if not text:
            raise Denied('No saved result.')
        await self.say(job.owner, kind.capitalize())
        for part in chunks(text):
            await self.say(job.owner, part)
        if self.attach:
            try:
                await self.bot.send_document(chat_id=job.owner.chat,
                                             document=text.encode(), filename=kind + '.txt')
            except Exception as exc:
                log.warning('Optional attachment failed (%s)', type(exc).__name__)

    async def handle(self, update, context):
        user, chat, msg = update.effective_user, update.effective_chat, update.effective_message
        if not user or not chat or not msg:
            return
        owner = Owner(user.id, chat.id)
        try:
            allow(self.limits, owner, chat.type)
        except Denied:
            return
        query = update.callback_query
        async with self.locks[owner]:
            try:
                self.budget.admit(owner.user)
                if query:
                    await query.answer()
                self.store.expire(self.limits.ttl)
                await self.route(owner, msg, query.data if query else '')
            except Denied as exc:
                await self.say(owner, str(exc))
            except Exception as exc:
                log.warning('Request interrupted (%s)', type(exc).__name__)
                await self.say(owner, 'Request interrupted. Check /status before retrying.')

    async def route(self, owner, msg, action):
        latest = self.store.latest(owner)
        text = msg.text or ''
        cmd = text.split('@', 1)[0] if not action else ''
        mode = self.modes.get(owner, 'both')
        if cmd == '/start':
            await self.say(owner, 'Choose a mode. Use /status, /resume or /cancel. '
                           'Files expire after 24 hours. Cloud processing, when enabled, '
                           'shares audio with RunPod and text with OpenAI.', MODES)
            return
        if action in ('both', 'transcribe', 'summarize'):
            if latest and latest.state in ('draft', 'running', 'queued', 'paused'):
                raise Denied('Finish or /cancel the current job first.')
            self.modes[owner] = action
            if action == 'summarize':
                buttons = []
                if latest and latest.read('transcript'):
                    buttons.append(('Summarize last transcript', 'summary:' + latest.id))
                await self.say(owner, 'Send text, a UTF-8 .txt file or audio.', buttons)
            else:
                await self.say(owner, 'Send audio or a voice note.')
            return
        if cmd == '/status':
            await self.say(owner, f'Latest job: {latest.state}' if latest else 'No saved jobs.')
            return
        if cmd in ('/cancel', '/resume', '/transcript'):
            if not latest:
                raise Denied('No saved jobs.')
            action = {'/cancel': 'cancel', '/resume': 'run', '/transcript': 'get'}[cmd] + ':' + latest.id
        if action:
            operation, _, job_id = action.partition(':')
            job = self.store.find(owner, job_id)
            if not job or job is not latest:
                raise Denied('This button has expired. Use /status.')
            if operation == 'cancel':
                await self.queue.cancel(job)
                await self.say(owner, 'Local job deleted.')
                return
            if operation == 'get':
                await self.deliver(job, 'transcript')
                return
        if not self.limits.live:
            raise Denied('Cloud processing is off. No request was sent.')
        if action:
            if operation == 'run':
                self.queue.submit(job)
            elif operation == 'summary' and job.state == 'done' and job.read('transcript'):
                if job.read('summary'):
                    await self.deliver(job, 'summary')
                    return
                copy = self.store.create(owner, 'summarize')
                copy.write('transcript', job.read('transcript'))
                self.queue.submit(copy)
            else:
                raise Denied('Choose an action from /start.')
            await self.say(owner, 'Queued. Use /status or /cancel.')
            return
        if latest and latest.state in ('running', 'queued', 'paused'):
            raise Denied('Check /status, /resume or /cancel the previous job.')
        draft = latest if latest and latest.state == 'draft' else None
        if msg.voice or msg.audio:
            await self.audio(owner, msg.voice or msg.audio, draft, mode)
            return
        if draft or mode != 'summarize' or text.startswith('/'):
            raise Denied('Choose Summarize in /start before sending text.')
        if msg.document:
            doc = msg.document
            if (doc.mime_type != 'text/plain' or not (doc.file_name or '').lower().endswith('.txt')
                    or not doc.file_size or not 0 < doc.file_size <= 200_000):
                raise Denied('Send a plain .txt file up to 200 KB.')
            raw = await (await doc.get_file()).download_as_bytearray()
        else:
            raw = text.encode()
        value = parse_text(raw)
        job = self.store.create(owner, 'summarize')
        job.write('transcript', value)
        self.queue.submit(job)
        await self.say(owner, 'Queued. Use /status or /cancel.')

    async def audio(self, owner, item, draft, mode):
        limits = self.limits
        if draft and (len(draft.parts) >= limits.parts or draft.read('transcript')):
            raise Denied('Use /resume or /cancel first.')
        used = sum((draft.folder / n).stat().st_size for n in draft.parts) if draft else 0
        elapsed = draft.seconds if draft else 0
        validate_audio(limits, item.file_size, item.duration, item.mime_type)
        validate_audio(limits, used + item.file_size, elapsed + item.duration, item.mime_type)
        job = draft or self.store.create(owner, mode)
        target = job.upload()
        job.set_state('uploading')
        try:
            await (await item.get_file()).download_to_drive(custom_path=str(target))
            seconds = await probe(target)
            size = target.stat().st_size
            validate_audio(limits, size, seconds, item.mime_type)
            validate_audio(limits, used + size, elapsed + seconds, item.mime_type)
            job.parts.append(target.name)
            job.seconds += seconds
        finally:
            if target.name not in job.parts:
                target.unlink(missing_ok=True)
            if job.parts:
                job.set_state('draft')
            else:
                self.store.remove(job)
        await self.say(owner, f'Saved part {len(job.parts)}. Send another or start processing.',
                       [('Process', 'run:' + job.id), ('Cancel', 'cancel:' + job.id)])
