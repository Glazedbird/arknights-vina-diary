"""Exercise state transitions using local fixtures, without model weights."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from arkpicture import store, worker
from arkpicture.models import ROLE, Writer, check_scene

BODY = "雨停以后，我在站台等到最后一班车。椅背上的旧外套还在滴水，我把它挪到屋檐下。过了一会儿，一个年轻人跑回来，拿起外套向我道谢。我看着他跑上车，门关了才转身往回走。"
SCENE = dict(
    place="站台",
    time="雨后",
    people="维娜",
    action="拿起外套",
    object="外套",
    event="失主返回",
    body=BODY,
    prompt="reaching for a coat on a railway bench",
)


class JournalCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for name, value in [("DB", root / "local/db"), ("MEDIA", root / "images")]:
            p = patch.object(store, name, value)
            p.start()
            self.addCleanup(p.stop)
        store.initialize()

    def publication(self):
        payload = {"theme": "雨后", "role": ROLE["id"]}
        entry = store.enqueue("create", "post1", payload)
        self.assertEqual(entry, store.enqueue("create", "post1", payload))
        pid = entry["post_id"]
        with store.transaction(True) as db:
            db.execute(
                "UPDATE posts SET scene=?,state='draft',revision=1,image='fixture.png' WHERE id=?",
                (json.dumps(SCENE), pid),
            )
            db.execute("UPDATE jobs SET status='done'")
        (store.MEDIA / "fixture.png").touch()
        store.revise(pid, 1)
        store.revise(pid, 1)
        return pid

    def test_scope_and_order(self):
        pid = self.publication()
        with self.assertRaises(ValueError):
            store.revise(pid, 1, {"body": BODY})
        a = store.enqueue("reply", "first", {"text": "他是谁？"}, pid)
        b = store.enqueue("reply", "second", {"text": "赶上了吗？"}, pid)
        job = worker.claim()
        self.assertEqual(job["id"], a["job_id"])
        self.assertIsNone(worker.claim())

        class Stub:
            revision = "fixture"
            peak_mib = 0.0
            load_seconds = 0.0

            def get(self, cls):
                return self

            def reply(self, *args):
                self.history = args[2]
                return "他是外套的主人。"

        engine = Stub()
        worker.execute(job, engine)
        job = worker.claim()
        self.assertEqual(job["id"], b["job_id"])
        worker.execute(job, engine)
        self.assertEqual([m["role"] for m in engine.history], ["user", "assistant"])
        self.assertEqual(a, store.enqueue("reply", "first", {"text": "他是谁？"}, pid))
        with store.transaction() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 4
            )

    def test_retry_and_backup(self):
        pid = self.publication()
        entry = store.enqueue("reply", "message", {"text": "谁？"}, pid)
        with store.transaction(True) as db:
            db.execute("UPDATE jobs SET status='failed' WHERE id=?", (entry["job_id"],))
        store.retry(entry["job_id"])
        snapshot = store.DB.parent / "backup.db"
        store.backup(snapshot)
        with patch.object(store, "DB", snapshot):
            self.assertEqual(worker.claim()["id"], entry["job_id"])
            with store.transaction() as db:
                self.assertEqual(store.get_post(db, pid)["state"], "published")

    def test_short_body_continues_without_rewriting_scene(self):
        prefix, ending = BODY[:30], BODY[30:]
        fake = Writer.__new__(Writer)
        with patch.object(
            fake,
            "complete",
            side_effect=[json.dumps({**SCENE, "body": prefix}), ending],
        ) as call:
            self.assertEqual(fake.story("雨后", ROLE), SCENE)
            self.assertEqual(call.call_count, 2)

    def test_repaired_scene_gets_an_english_caption(self):
        fake = Writer.__new__(Writer)
        scene = {
            **SCENE,
            "body": [BODY[:30], BODY[30:]],
            "prompt": "我在长椅旁寻找失主。",
        }
        missing_event = {k: v for k, v in scene.items() if k != "event"}
        with patch.object(
            fake,
            "complete",
            side_effect=[json.dumps(missing_event), json.dumps(scene), SCENE["prompt"]],
        ) as call:
            self.assertEqual(fake.story("雨后", ROLE), SCENE)
            self.assertEqual(call.call_count, 3)

    def test_missing_field_repair(self):
        with self.assertRaises(ValueError):
            check_scene({"body": BODY})
        fake = Writer.__new__(Writer)
        with patch.object(
            fake, "complete", side_effect=['{"body":"短"}', json.dumps(SCENE)]
        ) as call:
            self.assertEqual(fake.story("雨后", ROLE), SCENE)
            self.assertEqual(call.call_count, 2)


if __name__ == "__main__":
    unittest.main()
