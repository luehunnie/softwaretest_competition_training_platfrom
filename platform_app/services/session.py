import logging
import math
from datetime import datetime, timezone
from threading import Condition, Thread

from platform_app.config import ERPInstance, EXAM_DURATION, read_json
from platform_app.storage import file_entries

from . import ApiError
from .environment import ACTIVE_STATES


def _timestamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="milliseconds")


def _remaining(record, now):
    if record["state"] == "running":
        return max(0, record["deadline"] - now)
    return record["remaining"]


class Sessions:
    def __init__(self, config, storage, environment, clock):
        self.config = config
        self.storage = storage
        self.environment = environment
        self.clock = clock
        self.changed = Condition(storage.lock)
        self.closed = False
        self.watcher = Thread(target=self._watch, name="exam-timer", daemon=True)
        self.watcher.start()

    def close(self):
        with self.changed:
            self.closed = True
            self.changed.notify_all()
        self.watcher.join()

    def _view(self, record, include_files=True):
        prepared = self.environment.record
        if record:
            state = record["state"]
            submission = (
                self.storage.archive_dir(record["round_id"]) if state == "submitted"
                else self.storage.submission_dir
            )
            instances = tuple(ERPInstance(**item) for item in record["instances"])
        else:
            state = "idle"
            submission = self.storage.submission_dir if prepared["prepared"] else None
            instances = self.environment.instances
        files = file_entries(submission) if submission and include_files else []
        return {
            "state": state,
            "remaining_seconds": math.ceil(_remaining(record, self.clock())) if record else EXAM_DURATION,
            "duration_seconds": record["duration_seconds"] if record else EXAM_DURATION,
            "round_id": record["round_id"] if record else None,
            "erp_version": record["erp_version"] if record else prepared["version_id"] if submission else None,
            "materials_dir": str(self.storage.materials_dir) if submission else None,
            "submission_dir": str(submission) if submission else None,
            "submission_files": [entry for entry in files if entry["type"] == "file"],
            "environment_manifest": self.environment.manifest(instances),
            "started_at": record["started_at"] if record else None,
            "submitted_at": record.get("submitted_at") if record else None,
            "submit_reason": record.get("submit_reason") if record else None,
        }

    def current(self, include_files=True):
        with self.changed:
            record = self._settle_expiration(self.storage.latest_round(), self.clock())
            prepared = self.environment.record
            if record and record["state"] == "submitted" and prepared["prepared"]:
                if prepared["round_id"] != record["round_id"]:
                    record = None
            return self._view(record, include_files)

    def start(self, duration):
        self.environment.status()
        with self.changed:
            current = self._settle_expiration(self.storage.latest_round(), self.clock())
            if current and current["state"] in ACTIVE_STATES:
                raise ApiError(409, "已有进行中的考试。")
            if not self.environment._ready():
                raise ApiError(409, "请先完成环境配置和检测。")
            prepared = self.environment.record
            now = self.clock()
            record = {
                "round_id": prepared["round_id"],
                "erp_version": prepared["version_id"],
                "instances": prepared["instances"],
                "state": "running",
                "started_at": _timestamp(now),
                "duration_seconds": duration,
                "remaining": duration,
                "deadline": now + duration,
            }
            self.storage.save_round(record)
            self.changed.notify_all()
            return self._view(record)

    def change_timer(self, state):
        with self.changed:
            now = self.clock()
            record = self._settle_expiration(self.storage.latest_round(), now)
            expected = "running" if state == "paused" else "paused"
            if not record or record["state"] != expected:
                raise ApiError(409, "当前考试状态无法执行此操作。")
            remaining = _remaining(record, now)
            record.update(state=state, remaining=remaining, deadline=now + remaining if state == "running" else None)
            self.storage.save_round(record)
            self.changed.notify_all()
            return self._view(record)

    def submit(self, include_files=True):
        with self.changed:
            now = self.clock()
            record = self.storage.latest_round()
            if not record or record["state"] not in ACTIVE_STATES:
                raise ApiError(409, "没有可提交的考试。")
            record = self._settle_expiration(record, now)
            if record["state"] != "submitted":
                record = self._archive_and_grade(record, now, "manual")
            self.changed.notify_all()
            return {**self._view(record, include_files), "grade": record["grade"]}

    def _settle_expiration(self, record, now):
        if record and record["state"] == "running" and record["deadline"] <= now:
            return self._archive_and_grade(record, record["deadline"], "timeout")
        return record

    def _archive_and_grade(self, record, now, reason):
        from platform_app.grading import grade_submission

        version = self.config.versions[record["erp_version"]]
        rubric = read_json(self.config.version_dir / version["rubric"])
        manifest = read_json(self.config.version_dir / version["manifest"])
        archive = self.storage.archive_submission(record["round_id"])
        grade = grade_submission(archive, rubric, manifest)
        elapsed = record["duration_seconds"] - _remaining(record, now)
        record.update(state="submitted", remaining=0, deadline=None, submitted_at=_timestamp(now),
                      submit_reason=reason, elapsed_seconds=round(elapsed, 3), grade=grade)
        self.storage.save_round(record)
        return record

    def _watch(self):
        with self.changed:
            while not self.closed:
                record = self.storage.latest_round()
                if not record or record["state"] != "running":
                    self.changed.wait()
                    continue
                now = self.clock()
                delay = record["deadline"] - now
                if delay > 0:
                    self.changed.wait(min(delay, 60))
                    continue
                try:
                    self._settle_expiration(record, now)
                except Exception:
                    logging.exception("到期自动交卷失败")
                    self.changed.wait()
