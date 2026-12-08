import json
import os
import shutil
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock


def _skip_links(directory, names):
    skipped = []
    for name in names:
        path = Path(directory, name)
        if path.is_symlink() or path.resolve() != path or not (path.is_dir() or path.is_file()):
            skipped.append(name)
    return skipped


def file_entries(root):
    entries = []
    for current, directories, filenames in os.walk(root):
        skipped = _skip_links(current, directories + filenames)
        directories[:] = [name for name in directories if name not in skipped]
        for name in directories + [name for name in filenames if name not in skipped]:
            path = Path(current, name)
            entry = {"path": path.relative_to(root).as_posix(), "name": name, "type": "directory"}
            if path.is_file():
                entry.update(type="file", size=path.stat().st_size)
            entries.append(entry)
    return sorted(entries, key=lambda entry: entry["path"])


class Storage:
    def __init__(self, data_dir):
        self.lock = RLock()
        self.materials_dir = data_dir / "materials"
        self.submission_dir = data_dir / "submission"
        self.rounds_dir = data_dir / "rounds"
        self.database = data_dir / "platform.sqlite3"
        self.rounds_dir.mkdir(parents=True, exist_ok=True)
        with self.connect() as database:
            database.executescript("""
                CREATE TABLE IF NOT EXISTS environment (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    record TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rounds (
                    round_id TEXT PRIMARY KEY,
                    state TEXT NOT NULL,
                    record TEXT NOT NULL
                );
            """)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.database)) as database, database:
            yield database

    def environment(self):
        with self.connect() as database:
            row = database.execute("SELECT record FROM environment WHERE id = 1").fetchone()
        return json.loads(row[0]) if row else None

    def save_environment(self, record):
        with self.connect() as database:
            database.execute("REPLACE INTO environment (id, record) VALUES (1, ?)", (json.dumps(record),))

    def latest_round(self):
        with self.connect() as database:
            row = database.execute("SELECT record FROM rounds ORDER BY rowid DESC LIMIT 1").fetchone()
        return json.loads(row[0]) if row else None

    def round(self, round_id):
        with self.connect() as database:
            row = database.execute("SELECT record FROM rounds WHERE round_id = ?", (round_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def submitted_rounds(self):
        with self.connect() as database:
            rows = database.execute("SELECT record FROM rounds WHERE state = 'submitted' ORDER BY rowid DESC")
            return [json.loads(row[0]) for row in rows]

    def save_round(self, record):
        with self.connect() as database:
            database.execute("""
                INSERT INTO rounds (round_id, state, record) VALUES (?, ?, ?)
                ON CONFLICT(round_id) DO UPDATE SET state = excluded.state, record = excluded.record
            """, (record["round_id"], record["state"], json.dumps(record)))

    def refresh_workspace(self, materials, templates):
        for path in (self.materials_dir, self.submission_dir):
            if path.exists():
                shutil.rmtree(path)
        self.materials_dir.mkdir()
        for paper in materials.iterdir():
            if paper.is_file() and paper.suffix.lower() == ".docx":
                shutil.copy2(paper, self.materials_dir)
        shutil.copytree(templates, self.materials_dir / "提交模板")
        self.submission_dir.mkdir()

    def archive_dir(self, round_id):
        return self.rounds_dir / round_id / "submission"

    def archive_submission(self, round_id):
        archive = self.archive_dir(round_id)
        if not archive.exists():
            archive.parent.mkdir(exist_ok=True)
            with TemporaryDirectory(dir=archive.parent) as staging:
                snapshot = Path(staging) / "submission"
                shutil.copytree(self.submission_dir, snapshot, ignore=_skip_links)
                snapshot.rename(archive)
        return archive
