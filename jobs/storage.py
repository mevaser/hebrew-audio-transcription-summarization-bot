"""Single-process job store. Only internal IDs are used as path components."""
import json
import logging
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4


@dataclass(frozen=True)
class Owner:
    user: int
    chat: int


def atomic(path: Path, value: str):
    temp = path.with_suffix('.tmp')
    temp.write_text(value, encoding='utf8')
    temp.replace(path)


@dataclass
class Job:
    owner: Owner
    folder: Path
    mode: str
    state: str = 'draft'
    parts: list[str] = field(default_factory=list)
    seconds: float = 0
    updated: float = 0

    @property
    def id(self):
        return self.folder.name

    def upload(self):
        return self.folder / (uuid4().hex + '.audio')

    def set_state(self, state):
        updated = time.time()
        atomic(self.folder / 'job.json', json.dumps(dict(
            mode=self.mode, parts=self.parts, seconds=self.seconds,
            updated=updated, state=state)))
        self.updated, self.state = updated, state

    def write(self, kind, text):
        if kind not in ('transcript', 'summary') or not text.strip():
            raise ValueError('Invalid artifact')
        atomic(self.folder / (kind + '.txt'), text)

    def read(self, kind):
        if kind not in ('transcript', 'summary'):
            raise ValueError('Invalid artifact')
        path = self.folder / (kind + '.txt')
        return path.read_text(encoding='utf8') if path.exists() else ''


class Store:
    def __init__(self, root: Path):
        self.root = root
        self.jobs = {}
        self.quarantined = {}
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        for folder in root.glob('*/*/*'):
            if (not folder.is_dir() or not re.fullmatch('[a-f0-9]{32}', folder.name)
                    or not folder.parent.name.isdecimal() or not folder.parent.parent.name.isdecimal()
                    or folder.resolve() != root.resolve() / folder.relative_to(root)):
                continue
            owner = Owner(int(folder.parent.parent.name), int(folder.parent.name))
            try:
                meta = json.loads((folder / 'job.json').read_text(encoding='utf8'))
                job = Job(owner, folder, **meta)
                if (job.mode not in ('both', 'transcribe', 'summarize')
                        or not isinstance(job.updated, (float, int))
                        or not isinstance(job.seconds, (float, int))
                        or not isinstance(job.parts, list)
                        or any(not re.fullmatch(r'[a-f0-9]{32}\.audio', n) for n in job.parts)):
                    raise ValueError
            except (OSError, ValueError, TypeError):
                logging.warning('Ignoring invalid local job metadata')
                self.quarantined[folder] = folder.stat().st_mtime
                continue
            if job.state in ('uploading', 'draft') and not job.parts and not job.read('transcript'):
                self.quarantined[folder] = folder.stat().st_mtime
                continue
            if job.state in ('queued', 'running', 'uploading'):
                job.state = 'paused' if job.state != 'uploading' else 'draft'
            self.jobs[owner, job.id] = job

    def create(self, owner, mode):
        folder = self.root / str(owner.user) / str(owner.chat) / uuid4().hex
        folder.mkdir(parents=True, mode=0o700)
        job = Job(owner, folder, mode)
        job.set_state('draft')
        self.jobs[owner, job.id] = job
        return job

    def find(self, owner, job_id):
        return self.jobs.get((owner, job_id))

    def latest(self, owner):
        return max((j for j in self.jobs.values() if j.owner == owner),
                   key=lambda j: j.updated, default=None)

    def remove(self, job):
        shutil.rmtree(job.folder)
        del self.jobs[job.owner, job.id]

    def expire(self, ttl, now=None):
        now = time.time() if now is None else now
        for folder, modified in list(self.quarantined.items()):
            if now - modified >= ttl:
                shutil.rmtree(folder)
                del self.quarantined[folder]
        for job in list(self.jobs.values()):
            if job.state not in ('queued', 'running', 'uploading') and now - job.updated >= ttl:
                self.remove(job)
