"""One recoverable GPU worker per database."""

import argparse
import fcntl
import gc
import json
import logging
import os
import time

from . import store
from .cli import save_image
from .models import Writer, Illustrator, TrainedVinaIllustrator


class Engines:
    def __init__(self):
        self.active = None
        self.load_seconds = 0.0

    def get(self, cls):
        self.load_seconds = 0.0
        if not isinstance(self.active, cls):
            start = time.monotonic()
            import torch

            self.active = None
            gc.collect()
            torch.cuda.empty_cache()
            self.active = cls()
            torch.cuda.synchronize()
            self.load_seconds = time.monotonic() - start
        return self.active


def claim():
    with store.transaction(True) as db:
        row = db.execute("""SELECT j.* FROM jobs j WHERE status='queued' AND
             (kind!='reply' OR NOT EXISTS (SELECT 1 FROM jobs older WHERE older.post_id=j.post_id
              AND older.kind='reply' AND older.question<j.question AND older.status!='done'))
             ORDER BY CASE kind WHEN 'reply' THEN 0 ELSE 1 END, created LIMIT 1""").fetchone()
        if row:
            now = time.time()
            metrics = json.loads(row["metrics"] or "{}")
            queued_at = metrics.pop("queued_at", row["created"])
            metrics["queued_seconds"] = metrics.get("queued_seconds", 0) + max(
                0, now - queued_at
            )
            metrics["stage_attempts"] = metrics.get("stage_attempts", 0) + 1
            db.execute(
                "UPDATE jobs SET status='running',started=?,metrics=? WHERE id=?",
                (now, json.dumps(metrics), row["id"]),
            )
            return dict(row) | {"metrics": metrics}


def execute(job, engines):
    jid, pid = job["id"], job["post_id"]
    with store.transaction() as db:
        post = dict(store.get_post(db, pid))
    role = json.loads(post["role"])
    scene = json.loads(post["scene"]) if post["scene"] else None
    metrics = job["metrics"]
    start = time.monotonic()
    if job["stage"] == "story":
        writer = engines.get(Writer)
        scene = writer.story(post["theme"], role)
        metrics["writer_load_seconds"] = engines.load_seconds
        metrics["writer_revision"] = writer.revision
        metrics["writer_peak_mib"] = writer.peak_mib
        del writer
        metrics["story_seconds"] = time.monotonic() - start
        metrics["queued_at"] = time.time()
        with store.transaction(True) as db:
            db.execute(
                "UPDATE posts SET scene=? WHERE id=?",
                (json.dumps(scene, ensure_ascii=False), pid),
            )
            db.execute(
                "UPDATE jobs SET stage='draw',status='queued',metrics=? WHERE id=?",
                (json.dumps(metrics), jid),
            )
        return
    if job["kind"] == "reply":
        with store.transaction() as db:
            messages = db.execute(
                "SELECT * FROM messages WHERE post_id=? AND COALESCE(reply_to,id)>? AND COALESCE(reply_to,id)<? ORDER BY COALESCE(reply_to,id), id",
                (pid, post["summary_until"], job["question"]),
            ).fetchall()
        history = [{"role": m["kind"], "content": m["text"]} for m in messages]
        engine = engines.get(Writer)
        metrics["writer_load_seconds"] = engines.load_seconds
        metrics["writer_revision"] = engine.revision
        summary = post["summary"]
        until = post["summary_until"]
        if len(history) > 14:
            cut = len(history) - 10
            summary = engine.complete(
                [
                    {
                        "role": "system",
                        "content": "简要整理对话中已知的事件和约定，以供下轮接续。",
                    },
                    {
                        "role": "user",
                        "content": summary
                        + json.dumps(history[:cut], ensure_ascii=False),
                    },
                ],
                250,
            )
            until = messages[cut - 1]["reply_to"] or messages[cut - 1]["id"]
            history = history[cut:]
        answer = engine.reply(
            role, scene, history, json.loads(job["payload"])["text"], summary
        )
        metrics["writer_peak_mib"] = engine.peak_mib
        if not answer.strip():
            raise ValueError("回复为空")
        with store.transaction(True) as db:
            db.execute(
                "INSERT INTO messages(post_id,kind,text,reply_to) VALUES(?,'assistant',?,?)",
                (pid, answer, job["question"]),
            )
            db.execute(
                "UPDATE posts SET summary=?,summary_until=? WHERE id=?",
                (summary, until, pid),
            )
            finish(db, jid, start, metrics)
    else:
        folder = store.MEDIA / pid
        seed = int(jid[:8], 16)
        image = folder / (jid + ".png")
        sidecar = folder / (jid + ".json")
        if image.is_file() and sidecar.is_file():
            from PIL import Image

            with Image.open(image) as check:
                check.verify()
        else:
            model = TrainedVinaIllustrator if os.getenv("ARK_VINA_RUN") else Illustrator
            illustrator = engines.get(model)
            metrics["illustrator_load_seconds"] = engines.load_seconds
            save_image(
                illustrator,
                folder,
                jid,
                scene["prompt"],
                seed,
                0.20,
                25,
                scene_first=True,
            )
        metadata = json.loads(sidecar.read_text())
        metrics.update(draw_seconds=metadata["seconds"], peak_mib=metadata["peak_mib"])
        with store.transaction(True) as db:
            db.execute(
                "UPDATE posts SET state='draft',image=?,revision=revision+1 WHERE id=?",
                (f"{pid}/{jid}.png", pid),
            )
            finish(db, jid, start, metrics)


def finish(db, jid, start, metrics):
    metrics["elapsed_seconds"] = (
        time.monotonic() - start + metrics.get("story_seconds", 0)
    )
    db.execute(
        "UPDATE jobs SET status='done',stage='done',finished=?,metrics=? WHERE id=?",
        (time.time(), json.dumps(metrics), jid),
    )


def run():
    store.initialize()
    with store.DB.with_suffix(".worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with store.transaction(True) as db:
            db.execute(
                "UPDATE jobs SET status='queued',metrics=json_set(COALESCE(metrics,'{}'),'$.queued_at',?) WHERE status='running'",
                (time.time(),),
            )
        engines = Engines()
        while True:
            job = claim()
            if job is None:
                time.sleep(0.4)
                continue
            try:
                execute(job, engines)
            except Exception as err:
                logging.exception("job %s", job["id"])
                with store.transaction(True) as db:
                    db.execute(
                        "UPDATE jobs SET status='failed',error=?,finished=? WHERE id=?",
                        (str(err)[:1200], time.time(), job["id"]),
                    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--backup")
    opts = parser.parse_args()
    if opts.backup:
        store.backup(opts.backup)
    else:
        run()
