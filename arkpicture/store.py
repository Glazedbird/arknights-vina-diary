"""Journal state on a host-local disk. Assets live on the project volume."""

import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from .models import ROLE, ROOT, check_scene

DB = Path(os.getenv("ARK_DB", Path.home() / ".local/state/arkpicture/journal.db"))
MEDIA = Path(os.getenv("ARK_MEDIA", ROOT / "output/posts"))
SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
 id TEXT PRIMARY KEY, theme TEXT NOT NULL, role TEXT NOT NULL, scene TEXT,
 state TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0, image TEXT,
 published REAL, summary TEXT NOT NULL DEFAULT '', summary_until INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS messages (
 id INTEGER PRIMARY KEY, post_id TEXT NOT NULL REFERENCES posts(id),
 kind TEXT NOT NULL, text TEXT NOT NULL, reply_to INTEGER UNIQUE REFERENCES messages(id));
CREATE TABLE IF NOT EXISTS jobs (
 id TEXT PRIMARY KEY, post_id TEXT NOT NULL REFERENCES posts(id), kind TEXT NOT NULL,
 request_key TEXT UNIQUE NOT NULL, payload TEXT NOT NULL, question INTEGER REFERENCES messages(id),
 status TEXT NOT NULL, stage TEXT NOT NULL, created REAL NOT NULL, started REAL, finished REAL,
 error TEXT, metrics TEXT);
"""


@contextmanager
def transaction(write=False):
    db = sqlite3.connect(DB, timeout=20, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def initialize():
    DB.parent.mkdir(parents=True, exist_ok=True)
    MEDIA.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)


def enqueue(kind, key, payload, post_id=None):
    value = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    with transaction(True) as db:
        old = db.execute("SELECT * FROM jobs WHERE request_key=?", (key,)).fetchone()
        if old:
            if (old["kind"], old["payload"]) != (kind, value) or (
                post_id and post_id != old["post_id"]
            ):
                raise ValueError("请求标识已用于其他操作")
            return dict(post_id=old["post_id"], job_id=old["id"])
        question = None
        if kind == "create":
            post_id = uuid.uuid4().hex
            db.execute(
                "INSERT INTO posts(id,theme,role,state) VALUES(?,?,?,'generating')",
                (post_id, payload["theme"], json.dumps(ROLE, ensure_ascii=False)),
            )
        else:
            post = get_post(db, post_id)
            if kind == "reply":
                if post["state"] != "published":
                    raise ValueError("发布后可留言")
                question = db.execute(
                    "INSERT INTO messages(post_id,kind,text) VALUES(?,'user',?)",
                    (post_id, payload["text"]),
                ).lastrowid
            elif kind == "redraw":
                if post["state"] != "draft" or post["revision"] != payload["revision"]:
                    raise ValueError("草稿已更新，请刷新")
                db.execute("UPDATE posts SET state='generating' WHERE id=?", (post_id,))
            else:
                raise ValueError("未知任务")
        job_id = uuid.uuid4().hex
        stage = {"create": "story", "redraw": "draw", "reply": "reply"}[kind]
        db.execute(
            """INSERT INTO jobs(id,post_id,kind,request_key,payload,question,status,stage,created)
                    VALUES(?,?,?,?,?,?,'queued',?,?)""",
            (job_id, post_id, kind, key, value, question, stage, time.time()),
        )
    return dict(post_id=post_id, job_id=job_id)


def get_post(db, post_id):
    row = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
    if row is None:
        raise KeyError("动态不存在")
    return row


def revise(post_id, revision, changes=None):
    with transaction(True) as db:
        post = get_post(db, post_id)
        if (
            changes is None
            and post["state"] == "published"
            and post["revision"] == revision
        ):
            return
        if post["state"] != "draft" or post["revision"] != revision:
            raise ValueError("草稿已更新，请刷新")
        if changes is not None:
            scene = check_scene({**json.loads(post["scene"]), **changes})
            db.execute(
                "UPDATE posts SET scene=?,revision=revision+1 WHERE id=?",
                (json.dumps(scene, ensure_ascii=False), post_id),
            )
        else:
            if not post["image"] or not (MEDIA / post["image"]).is_file():
                raise ValueError("配图尚未就绪")
            db.execute(
                "UPDATE posts SET state='published',published=? WHERE id=?",
                (time.time(), post_id),
            )


def retry(job_id):
    with transaction(True) as db:
        job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not job:
            raise KeyError("任务不存在")
        if job["status"] == "failed":
            db.execute(
                "UPDATE jobs SET status='queued',error=NULL,metrics=json_set(COALESCE(metrics,'{}'),'$.queued_at',?) WHERE id=?",
                (time.time(), job_id),
            )
        return dict(job_id=job_id, post_id=job["post_id"])


def backup(target):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + "." + uuid.uuid4().hex + ".tmp")
    with sqlite3.connect(DB) as source, sqlite3.connect(temp) as dest:
        source.backup(dest)
    temp.replace(target)
