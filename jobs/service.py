"""Queue state changes run on one asyncio loop. Providers never call Telegram."""
import asyncio
import logging
from typing import Awaitable, Callable

from .policy import Budget, Denied
from .storage import Job, Store

log = logging.getLogger(__name__)


class Pipeline:
    def __init__(self, provider: Callable[[str, Job], Awaitable[str]],
                 deliver: Callable[[Job, str], Awaitable[None]], timeout=600):
        self.provider, self.deliver, self.timeout = provider, deliver, timeout

    async def run(self, job: Job):
        job.set_state('running')
        try:
            if not job.read('transcript'):
                result = await asyncio.wait_for(self.provider('transcribe', job), self.timeout)
                job.write('transcript', result)
            if job.mode != 'transcribe' and not job.read('summary'):
                result = await asyncio.wait_for(self.provider('summarize', job), self.timeout)
                job.write('summary', result)
            if job.mode != 'summarize':
                await self.deliver(job, 'transcript')
            if job.mode != 'transcribe':
                await self.deliver(job, 'summary')
            job.set_state('done')
        except Exception as exc:
            log.warning('Job paused (%s)', type(exc).__name__)
            job.set_state('paused')
            await self.deliver(job, 'paused')


class Queue:
    def __init__(self, pipeline: Pipeline, budget: Budget, store: Store, capacity=12):
        self.pipeline, self.budget, self.store = pipeline, budget, store
        self.pending = asyncio.Queue(maxsize=capacity)
        self.active = {}
        self.running = {}
        self.workers = []

    def start(self):
        self.workers = [asyncio.create_task(self._worker()) for _ in range(2)]

    def submit(self, job):
        if job.state not in ('draft', 'paused') or job.owner in self.active:
            raise Denied('Already handled. Use /status.')
        if self.pending.full():
            raise Denied('Queue full. Retry shortly with /resume.')
        if not job.parts and not job.read('transcript'):
            raise Denied('Upload audio or text first.')
        self.budget.reserve(job.owner.user)
        job.set_state('queued')
        self.active[job.owner] = job
        self.pending.put_nowait(job)

    async def _worker(self):
        while True:
            job = await self.pending.get()
            try:
                if self.active.get(job.owner) is not job:
                    continue
                task = self.running[job.id] = asyncio.create_task(self.pipeline.run(job))
                # A cancelled child must not terminate the worker.
                result, = await asyncio.gather(task, return_exceptions=True)
                if isinstance(result, Exception):
                    log.warning('Job notification or storage failed (%s)', type(result).__name__)
            finally:
                self.running.pop(job.id, None)
                if self.active.get(job.owner) is job:
                    del self.active[job.owner]
                self.pending.task_done()

    async def cancel(self, job):
        task = self.running.get(job.id)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if self.active.get(job.owner) is job:
            del self.active[job.owner]
        self.store.remove(job)

    async def join(self):
        await self.pending.join()

    async def close(self):
        for task in self.workers:
            task.cancel()
        await asyncio.gather(*self.workers, return_exceptions=True)
        self.workers.clear()
