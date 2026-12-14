import json
import os
import shutil
import sqlite3
import stat
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock


SCORE_KEYS = ("base_score", "extra_score", "total_score", "grade_tier")
_SESSION_QUERY = """
    SELECT coalesce(s.record, r.record)
    FROM rounds r LEFT JOIN round_summaries s ON s.round_id = r.round_id
"""


def _regular_entry(info):
    if os.name == "nt" and info.st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT:
        return False
    return stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)


def _skip_links(directory, names):
    return [name for name in names if not _regular_entry(os.lstat(os.path.join(directory, name)))]


def file_entries(root):
    entries = []
    if root.resolve() != root.absolute():
        return entries
    pending = [(root, "")]
    while pending:
        directory, prefix = pending.pop()
        try:
            children = os.scandir(directory)
        except (FileNotFoundError, NotADirectoryError):
            continue
        with children:
            for child in children:
                try:
                    info = child.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if not _regular_entry(info):
                    continue
                relative = prefix + child.name
                entry = {"path": relative, "name": child.name}
                if stat.S_ISDIR(info.st_mode):
                    entry["type"] = "directory"
                    pending.append((child.path, relative + "/"))
                else:
                    entry.update(type="file", size=info.st_size)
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
                CREATE TABLE IF NOT EXISTS round_summaries (
                    round_id TEXT PRIMARY KEY,
                    record TEXT NOT NULL
                );
            """)
            rows = database.execute("""
                SELECT record FROM rounds WHERE state = 'submitted'
                AND round_id NOT IN (SELECT round_id FROM round_summaries) ORDER BY rowid
            """)
            for row in rows:
                self._save_summary(database, json.loads(row[0]))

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
            row = database.execute(_SESSION_QUERY + " ORDER BY r.rowid DESC LIMIT 1").fetchone()
        return json.loads(row[0]) if row else None

    def round_state(self, round_id):
        with self.connect() as database:
            row = database.execute("SELECT state FROM rounds WHERE round_id = ?", (round_id,)).fetchone()
        return row[0] if row else None

    def round(self, round_id, *, with_grade=True):
        query = "SELECT r.record FROM rounds r" if with_grade else _SESSION_QUERY
        with self.connect() as database:
            row = database.execute(query + " WHERE r.round_id = ?", (round_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def submitted_rounds(self):
        with self.connect() as database:
            rows = database.execute("SELECT record FROM round_summaries ORDER BY rowid DESC")
            for row in rows:
                yield json.loads(row[0])

    def _save_summary(self, database, record):
        summary = {**record, "grade": {key: record["grade"][key] for key in SCORE_KEYS}}
        database.execute("""
            INSERT INTO round_summaries (round_id, record) VALUES (?, ?)
            ON CONFLICT(round_id) DO UPDATE SET record = excluded.record
        """, (record["round_id"], json.dumps(summary, ensure_ascii=False)))

    def save_round(self, record):
        with self.connect() as database:
            database.execute("""
                INSERT INTO rounds (round_id, state, record) VALUES (?, ?, ?)
                ON CONFLICT(round_id) DO UPDATE SET state = excluded.state, record = excluded.record
            """, (record["round_id"], record["state"], json.dumps(record, ensure_ascii=False)))
            if record["state"] == "submitted":
                self._save_summary(database, record)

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
                if self.submission_dir.resolve() == self.submission_dir.absolute():
                    shutil.copytree(self.submission_dir, snapshot, ignore=_skip_links)
                else:
                    snapshot.mkdir()
                snapshot.rename(archive)
        return archive
