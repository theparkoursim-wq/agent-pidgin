"""python -m unittest discover tests"""
import importlib.util
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "skills/work-with-another-ai/scripts/pidgin.py"
spec = importlib.util.spec_from_file_location("pidgin", TOOL)
pidgin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pidgin)

PROMPT = "Hello! Export the orders to CSV. It must work with accents: ñ, é. Do not touch the database.\n- Add tests\n"


class Case(unittest.TestCase):
    def setUp(self):
        # A space in the path, as in many real folders.
        self.dir = Path(tempfile.mkdtemp(prefix="pid gin "))
        self.addCleanup(shutil.rmtree, self.dir, True)

    def run_as(self, who, *args, ok=True, stdin=None):
        done = subprocess.run([sys.executable, str(TOOL), *(["--as", who] if who else []), *map(str, args)], cwd=self.dir,
                              capture_output=True, text=True, encoding="utf-8", input=stdin)
        self.assertEqual(done.returncode, 0 if ok else 1, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def begin(self):
        (self.dir / "prompt.txt").write_text(PROMPT, encoding="utf-8")
        self.run_as("claude", "start", "prompt.txt")

    def log(self):
        return pidgin.State(pidgin.events(self.dir / ".pidgin"))


class Language(unittest.TestCase):
    def test_every_line_reads_back_as_it_was_written(self):
        rng = random.Random(4)
        words = ["fix", "in", "for gpt", "after t3", ": colon", "a:b", "p4", "ñandú", "100%", "in src: x", "日本"]
        files = ["src/a.ts", "my docs/a b.md", "50% off.txt", "a%20b", "C:odd", "tests"]
        for _ in range(3000):
            made = dict(who=rng.choice(["claude", "gpt", "you"]), verb=rng.choice(pidgin.VERBS.split()),
                        refs=[f"p{rng.randint(1, 99)}" for _ in range(rng.randint(0, 3))], to=rng.choice([None, "gpt"]),
                        after=[f"t{rng.randint(1, 9)}" for _ in range(rng.randint(0, 2))], files=rng.sample(files, rng.randint(0, 3)),
                        text=pidgin.one_line(" ".join(rng.choices(words, k=rng.randint(0, 5)))))
            line = pidgin.write(**made)
            self.assertEqual(pidgin.read(line), made, line)

    def test_a_request_is_cut_without_losing_a_word(self):
        text = "Hi. Use v2.5 of the API, e.g. orders. ¿Puedes? Sí!\n\n1. Ask Dr. Ruiz\n* done... Then stop"
        parts = pidgin.sentences(text)
        self.assertEqual("".join("".join(parts).split()), "".join(text.split()))
        self.assertIn("Use v2.5 of the API, e.g. orders.", parts)

    def test_paths_that_touch(self):
        for a, b, hit in ((["src"], ["src/a.py"], True), (["src/a.py"], ["src/ab.py"], False), (["./src/"], ["src/x/y"], True), (["."], ["x"], True), ([], ["x"], False)):
            self.assertEqual(bool(pidgin.overlap(a, b)), hit, (a, b))


class Work(Case):
    def test_a_whole_job(self):
        self.begin()
        self.run_as("claude", "skip", "p1", "greeting")
        self.run_as("claude", "rule", "p4")
        self.assertIn("t4", self.run_as("claude", "task", "p2", "p3", "write export", "--for", "claude", "--in", "src/orders.py"))
        self.assertIn("t5", self.run_as("claude", "task", "p5", "test: accents", "--for", "gpt", "--in", "tests dir", "--after", "t4"))
        joined = self.run_as("gpt", "join")
        self.assertIn("p3 It must work with accents: ñ, é.", joined)
        self.assertIn("p4 (rule) Do not touch the database.", joined)
        self.assertIn("agree p1 p4", joined)
        self.assertIn("waits for t4", self.run_as("gpt", "take", "t5", ok=False))
        taken = self.run_as("claude", "take", "t4")
        self.assertIn("rule: Do not touch the database.", taken)
        self.assertIn("p2 Export the orders to CSV.", taken)
        self.assertIn("not yours", self.run_as("gpt", "done", "t4", "x", ok=False))
        self.run_as("claude", "done", "t4", "ran it on 3 orders")
        self.assertIn("other agent checks", self.run_as("claude", "ok", "t4", "fine", ok=False))
        self.assertIn("check t4", self.run_as("gpt", "look"))
        self.run_as("gpt", "no", "t4", "é is broken in Excel")
        self.assertIn("last: é is broken in Excel", self.run_as("claude", "take", "t4"))
        self.run_as("claude", "done", "t4", "added a BOM")
        self.run_as("gpt", "ok", "t4", "opened it")
        self.assertIn("p5 - Add tests", self.run_as("claude", "finish", ok=False))
        self.assertIn("in: tests dir", self.run_as("gpt", "take", "t5"))
        self.run_as("gpt", "done", "t5", "3 tests")
        self.run_as("claude", "ok", "t5", "ran them")
        self.assertIn("cannot agree with yourself", self.run_as("claude", "agree", "p1", ok=False))
        self.assertIn("not agreed on p1", self.run_as("claude", "finish", ok=False))
        self.run_as("gpt", "agree", "p1", "p4")
        self.assertIn("goal 3/3 | run finish", self.run_as("claude", "look"))
        self.run_as("claude", "finish")
        self.assertIn("FINISHED", self.run_as("gpt", "wait"))
        self.assertIn("é is broken", self.run_as("gpt", "show", "t4"))

    def test_the_goal_cannot_drift(self):
        self.begin()
        self.assertIn("must serve a point", self.run_as("claude", "task", "add a dark mode", ok=False))
        self.assertIn("no p9", self.run_as("claude", "task", "p9", "x", ok=False))
        self.assertIn("started here already", self.run_as("claude", "start", "prompt.txt", ok=False))
        f = self.dir / ".pidgin/log/0001"
        f.write_text(f.read_text(encoding="utf-8").replace("CSV", "PDF"), encoding="utf-8")
        self.assertIn("edited by hand", self.run_as("claude", "join", ok=False))

    def test_one_agent_cannot_wave_the_work_away(self):
        self.begin()
        self.run_as("claude", "skip", "p1", "p2", "p3", "p4", "p5", "no work")
        self.run_as("claude", "finish", ok=False)
        self.run_as("gpt", "agree", "p1", "p4")
        self.run_as("gpt", "task", "p2", "p3", "p5", "there is work here")
        self.assertIn("p5 - Add tests", self.run_as("claude", "finish", ok=False))
        self.assertEqual(sorted(self.log().skipped), ["p1", "p4"])

    def test_new_words_reach_the_other_agent_and_reopen_the_goal(self):
        self.begin()
        self.run_as("gpt", "join")
        self.run_as("claude", "add", "-", stdin="Also export to JSON.")
        seen = self.run_as("gpt", "look")
        self.assertIn("p6 Also export to JSON.", seen)
        self.assertIn("claude wrote down new words", seen)
        self.assertIn("p6", self.run_as("gpt", "look").split("no task")[1])

    def test_look_shows_each_message_once(self):
        self.begin()
        self.run_as("gpt", "join")
        self.run_as("claude", "ask", "gpt", "comma or semicolon?")
        self.assertIn("comma or semicolon?", self.run_as("gpt", "look"))
        second = self.run_as("gpt", "look")
        self.assertNotIn("semicolon", second)
        self.assertIn("answer q2", second)
        self.run_as("gpt", "say", "q2", "comma: RFC 4180")
        self.assertIn("comma: RFC 4180", self.run_as("claude", "look"))
        self.assertNotIn("answer", self.run_as("gpt", "look"))

    def test_done_with_a_failing_command_is_refused(self):
        self.begin()
        self.run_as("claude", "task", "p5", "tests")
        self.run_as("claude", "take", "t2")
        (self.dir / "bad.py").write_text("raise SystemExit('one test failed')")
        (self.dir / "good.py").write_text("")
        self.assertIn("one test failed", self.run_as("claude", "done", "t2", "--run", f'"{sys.executable}" bad.py', ok=False))
        self.assertEqual(self.log().tasks["t2"]["state"], "taken")
        self.run_as("claude", "done", "t2", "--run", f'"{sys.executable}" good.py')
        self.assertIn("passed:", self.log().tasks["t2"]["note"])

    def test_two_agents_never_share_a_file(self):
        self.begin()
        self.run_as("claude", "task", "p2", "a", "--in", "src")
        self.run_as("claude", "task", "p3", "b", "--in", "src/orders.py")
        self.run_as("claude", "take", "t2")
        self.assertIn("claude is working on src/orders.py", self.run_as("gpt", "take", "t3", ok=False))

    def test_only_a_quiet_agent_loses_its_task(self):
        self.begin()
        self.run_as("claude", "task", "p2", "a")
        self.run_as("claude", "take", "t2")
        self.run_as("gpt", "take", "t2", "--over", ok=False)
        for f in (self.dir / ".pidgin/log").iterdir():
            stamp, line = f.read_text(encoding="utf-8").split(" ", 1)
            f.write_text(f"{int(stamp) - 3600} {line}", encoding="utf-8")
        # Claude sent nothing for an hour but looked a moment ago: it is still there.
        self.assertNotIn("went quiet", self.run_as("gpt", "look"))
        old = time.time() - 3600
        os.utime(self.dir / ".pidgin/seen/claude", (old, old))
        self.assertIn("went quiet t2", self.run_as("gpt", "look"))
        self.run_as("gpt", "take", "t2", "--over")
        self.assertEqual(self.log().tasks["t2"]["owner"], "gpt")

    def test_wait_wakes_when_a_message_comes(self):
        self.begin()
        self.run_as("gpt", "join")
        with ThreadPoolExecutor() as pool:
            waiting = pool.submit(self.run_as, "gpt", "wait", "--minutes", "0.5")
            time.sleep(1)
            began = time.time()
            self.run_as("claude", "ask", "gpt", "awake?")
            self.assertIn("awake?", waiting.result())
        self.assertLess(time.time() - began, 10)


class Races(Case):
    def test_one_task_goes_to_one_agent(self):
        self.begin()
        self.run_as("claude", "task", "p2", "a")
        go = lambda i: subprocess.run([sys.executable, str(TOOL), "--as", f"a{i}", "take", "t2"], cwd=self.dir, capture_output=True).returncode
        with ThreadPoolExecutor(12) as pool:
            self.assertEqual(sorted(pool.map(go, range(12))), [0] + [1] * 11)

    def test_overlapping_files_go_to_one_agent(self):
        self.begin()
        for i in range(8):
            self.run_as("claude", "task", "p2", "a", "--in", "src" if i % 2 else f"src/{i}.py", "src/shared.py")
        go = lambda i: subprocess.run([sys.executable, str(TOOL), "--as", f"a{i}", "take", f"t{i + 2}"], cwd=self.dir, capture_output=True).returncode
        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(sorted(pool.map(go, range(8))), [0] + [1] * 7)

    def test_no_message_is_lost_or_cut(self):
        self.begin()
        base = self.dir / ".pidgin"
        code = (f"import importlib.util as u,sys;s=u.spec_from_file_location('p',r'{TOOL}');p=u.module_from_spec(s);s.loader.exec_module(p);from pathlib import Path\n"
                "for i in range(25): p.send(Path(sys.argv[1]), lambda s: p.write(sys.argv[2],'ask',to='gpt',text=f'{i} '+'x'*3000))")
        run = [subprocess.Popen([sys.executable, "-c", code, str(base), f"a{k}"]) for k in range(6)]
        while any(p.poll() is None for p in run):
            pidgin.events(base)  # a reader must never meet half a message
        self.assertEqual([p.returncode for p in run], [0] * 6)
        log = pidgin.events(base)
        self.assertEqual([e["n"] for e in log], list(range(1, 152)))
        for k in range(6):
            self.assertEqual([int(e["text"].split()[0]) for e in log if e["who"] == f"a{k}"], list(range(25)))
        self.assertEqual([f for f in base.iterdir() if f.name.startswith("new-")], [])


class Find(Case):
    def setUp(self):
        super().setUp()
        (self.dir / "src").mkdir()
        (self.dir / "src/orders.py").write_text("import csv\n\ndef export_orders(rows):\n    pass\n\ndef load(path):\n    pass\n")
        (self.dir / "src/user.ts").write_text("export class UserProfile {\n}\n")

    def test_without_a_map(self):
        out = self.run_as(None, "find", "export", "orders")
        self.assertTrue(out.startswith("src/orders.py:3 export_orders"), out)
        self.assertTrue(self.run_as(None, "find", "user profile").startswith("src/user.ts:1 UserProfile"))
        self.assertIn("nothing found", self.run_as(None, "find", "zzzz"))

    def test_with_a_map_that_is_out_of_date(self):
        nodes = [{"label": "export_orders()", "source_file": "src/orders.py", "source_location": "L3"}, {"label": "gone()", "source_file": "src/gone.py", "source_location": "L1"}]
        (self.dir / "graphify-out").mkdir()
        graph = self.dir / "graphify-out/graph.json"
        graph.write_text(json.dumps({"nodes": nodes, "links": []}))
        old = time.time() - 100
        (self.dir / "notes.md").write_text("# Shipping zones\n")
        for f in ("src/orders.py", "notes.md"):
            os.utime(self.dir / f, (old, old))
        os.utime(graph, (old + 50, old + 50))
        (self.dir / "src/new.py").write_text("def gone_elsewhere():\n    pass\n")
        self.assertTrue(self.run_as(None, "find", "export", "orders").startswith("src/orders.py:3 export_orders()"))
        out = self.run_as(None, "find", "gone")
        self.assertIn("src/new.py:1 gone_elsewhere", out)
        self.assertNotIn("src/gone.py", out)
        self.assertIn("notes.md:1 Shipping zones", self.run_as(None, "find", "shipping zones"))


class Setup(Case):
    def test_it_keeps_what_the_project_had_and_leaves_no_trace(self):
        mine = b"\xef\xbb\xbf# Mine\r\n\r\nKeep this.\r\n"
        (self.dir / "CLAUDE.md").write_bytes(mine)
        self.run_as(None, "setup", ".")
        once = {f: f.read_bytes() for f in self.dir.rglob("*") if f.is_file()}
        self.assertTrue((self.dir / ".agents/skills/work-with-another-ai/SKILL.md").is_file())
        self.assertTrue(once[self.dir / "CLAUDE.md"].startswith(mine.rstrip()))
        self.run_as(None, "setup", ".")
        self.assertEqual(once, {f: f.read_bytes() for f in self.dir.rglob("*") if f.is_file()})
        self.run_as(None, "setup", ".", "--remove")
        self.assertEqual((self.dir / "CLAUDE.md").read_bytes(), mine)
        self.assertFalse((self.dir / "AGENTS.md").exists())
        self.assertFalse((self.dir / ".agents/skills/work-with-another-ai").exists())


if __name__ == "__main__":
    unittest.main()
