import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from jobs.policy import Budget, Limits, Denied
from jobs.storage import Owner, Store
from jobs.service import Queue, Pipeline


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.store = Store(Path(root.name))
        self.budget = Budget(self.store.root / 'usage.db', Limits())
        self.provider = AsyncMock(return_value='full transcript')
        self.deliver = AsyncMock()
        self.pipe = Pipeline(self.provider, self.deliver, timeout=1)
        self.queue = Queue(self.pipe, self.budget, self.store)
        self.queue.start()
        self.addAsyncCleanup(self.queue.close)
        self.owner = Owner(1, 1)
        self.job = self.store.create(self.owner, 'both')
        self.job.parts.append('dummy.audio')

    async def test_resume_after_summary_failure(self):
        self.provider.side_effect = ['text', RuntimeError('private details'), 'summary']
        self.queue.submit(self.job)
        await self.queue.join()
        self.assertEqual(self.job.state, 'paused')
        self.assertEqual(self.job.read('transcript'), 'text')
        self.assertFalse(self.job.read('summary'))
        self.assertNotIn('private details', str(self.deliver.await_args_list))
        self.queue.submit(self.job)
        await self.queue.join()
        self.assertEqual(self.job.read('summary'), 'summary')
        self.assertEqual([c.args[0] for c in self.provider.await_args_list],
                         ['transcribe', 'summarize', 'summarize'])

    async def test_failed_delivery_uses_cached_result(self):
        self.deliver.side_effect = OSError()
        self.queue.submit(self.job)
        await self.queue.join()
        self.assertEqual(self.job.state, 'paused')
        self.deliver.side_effect = None
        self.queue.submit(self.job)
        await self.queue.join()
        self.assertEqual(self.provider.await_count, 2)
        self.assertEqual(self.job.state, 'done')

    async def test_duplicate_click(self):
        self.queue.submit(self.job)
        with self.assertRaises(Denied):
            self.queue.submit(self.job)
        await self.queue.join()
        with self.assertRaises(Denied):
            self.queue.submit(self.job)
        self.assertEqual(self.provider.await_count, 2)

    async def test_duplicate_owner(self):
        self.queue.submit(self.job)
        with self.assertRaises(Denied):
            self.queue.submit(self.store.create(self.owner, 'both'))
        await self.queue.join()

    async def test_timeout(self):
        self.pipe.timeout = .02
        self.provider.side_effect = self.slow
        self.queue.submit(self.job)
        await asyncio.wait_for(self.queue.join(), 2)
        self.assertEqual(self.job.state, 'paused')
        self.assertTrue(self.job.parts)

    async def slow(self, *args):
        await asyncio.sleep(30)

    async def test_cancel_running(self):
        started = asyncio.Event()
        async def work(*args):
            started.set()
            await self.slow()
        self.provider.side_effect = work
        self.queue.submit(self.job)
        await asyncio.wait_for(started.wait(), 2)
        await self.queue.cancel(self.job)
        await asyncio.wait_for(self.queue.join(), 2)
        self.assertFalse(self.job.folder.exists())
        self.deliver.assert_not_called()

    async def test_cancel_before_worker(self):
        self.queue.submit(self.job)
        await self.queue.cancel(self.job)
        await self.queue.join()
        self.provider.assert_not_called()
        self.assertFalse(self.job.folder.exists())

    async def test_two_owners_can_run_together(self):
        second = self.store.create(Owner(2, 2), 'transcribe')
        second.parts.append('other.audio')
        both = asyncio.Event()
        started = set()
        async def work(stage, job):
            started.add(job.id)
            if len(started) == 2:
                both.set()
            await both.wait()
            return job.id
        self.provider.side_effect = work
        for job in [self.job, second]:
            self.queue.submit(job)
        await asyncio.wait_for(self.queue.join(), 3)
        for job in [self.job, second]:
            self.assertEqual(job.read('transcript'), job.id)

    async def test_quota_before_provider(self):
        self.budget.limits = Limits(daily=0)
        with self.assertRaises(Denied):
            self.queue.submit(self.job)
        self.provider.assert_not_called()

    async def test_blank_result_is_not_success(self):
        self.provider.return_value = ' '
        self.queue.submit(self.job)
        await self.queue.join()
        self.assertEqual(self.job.state, 'paused')
        self.assertFalse(self.job.read('transcript'))

    async def test_modes(self):
        for mode in ('transcribe', 'summarize', 'both'):
            job = self.store.create(self.owner, mode)
            job.parts.append('input.audio')
            await self.pipe.run(job)
            sent = [c.args[1] for c in self.deliver.await_args_list]
            self.assertEqual('transcript' in sent, mode != 'summarize')
            self.assertEqual('summary' in sent, mode != 'transcribe')
            self.deliver.reset_mock()
