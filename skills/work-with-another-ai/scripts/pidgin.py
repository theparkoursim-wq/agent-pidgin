"""Lets two AI agents share one folder: tasks, questions, checks and a goal neither can bend.

    pidgin.py setup [project]                     put the skill where Claude and ChatGPT look; --remove undoes it

All of these need  --as claude  or  --as gpt  (any short name) before the command, and run in the project's top folder.

    start prompt.txt                              keep the person's words, cut into points p1, p2...
    add more.txt                                  the person said something new
    join                                          the whole goal and what is still open; also after losing your context
    look                                          only what is new, and what waits for you
    wait [--minutes 1.5]                          the same, but sleeps until something is new
    skip p1 p4 "greeting, no work in it"          points that ask for nothing
    rule p5                                       points that limit all the work; every task repeats them
    agree p1 p5                                   to what the other agent marked with skip or rule; if not, give it a task
    task p2 p3 "add CSV export" [--for gpt] [--in src/orders tests/orders.py] [--after t5]
    take t7 [--over]                              start it; --over takes it from an agent that went quiet
    free t7 "why"                                 give it back
    done t7 "what shows it works" [--run "npm test"]   --run must pass, or the task stays open
    show t7                                       the person's words behind it and all that happened to it
    ok t7 "what I checked"      no t7 "what is wrong"   only for the other agent's work
    ask gpt "question"   ask you "question"       you = the person
    say q9 "answer"
    find words to look for [-n 8]                 path:line of code, from the graphify map if there is one
    finish                                        refuses while any point is not done and checked

Python 3.10+, no packages, no server. Everything is kept in .pidgin/ as one small text file per message.
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

SKILL = "work-with-another-ai"
QUIET = 30 * 60
VERBS = "goal skip rule agree task take free done ok no ask say finish"


class Problem(Exception):
    pass


NAME = r"[a-z][a-z0-9-]{0,15}"


def one_line(text):
    return " ".join(text.split())


# ---- the language -------------------------------------------------------------
# who verb [points or tasks] [for who] [after tasks] [in files]: words

LINE = re.compile(rf"(\S+) ({'|'.join(VERBS.split())})((?: [ptq]\d+)*)(?: for ([^\s:]+))?(?: after((?: t\d+)+))?(?: in ([^\s:]+(?: [^\s:]+)*))?(?:: (.*))?", re.S)


def write(who, verb, refs=(), to=None, after=(), files=(), text=""):
    out = " ".join([who, verb, *refs])
    if to:
        out += f" for {to}"
    if after:
        out += " after " + " ".join(after)
    if files:
        # A path may hold spaces and colons; a word of the language may not.
        out += " in " + " ".join(f.replace("%", "%25").replace(" ", "%20").replace(":", "%3A") for f in files)
    return out + (f": {text}" if text else "")


def read(line):
    m = LINE.fullmatch(line)
    if not m:
        raise Problem(f"not a line of this language: {line[:80]}")
    who, verb, refs, to, after, files, text = m.groups()
    files = [f.replace("%3A", ":").replace("%20", " ").replace("%25", "%") for f in (files or "").split()]
    return {"who": who, "verb": verb, "refs": refs.split(), "to": to, "after": (after or "").split(), "files": files, "text": text or ""}


# ---- the folder ---------------------------------------------------------------

def home(start=None):
    here = Path(start or os.getcwd()).resolve()
    for folder in (here, *here.parents):
        if (folder / ".pidgin" / "log").is_dir():
            return folder / ".pidgin"
    raise Problem("no work here yet; save the person's request in a file and run: pidgin.py start that-file")


def events(base):
    out = []
    for f in sorted((base / "log").glob("[0-9]*"), key=lambda f: int(f.name)):
        stamp, line = f.read_text(encoding="utf-8").split(" ", 1)
        out.append({"n": int(f.name), "time": int(stamp), "line": line, **read(line)})
    return out


def load(base):
    """The log, plus when each agent last ran any command: thinking for a long time is not the same as being gone."""
    return State(events(base), {f.name: f.stat().st_mtime for f in (base / "seen").glob("*")})


def put(base, n, line):
    """Writes message n, or returns False if another agent wrote n first. Nobody ever sees half a message."""
    target = base / "log" / f"{n:04d}"
    handle, name = tempfile.mkstemp(dir=base, prefix="new-")
    with os.fdopen(handle, "w", encoding="utf-8", newline="") as f:
        f.write(f"{int(time.time())} {line}")
    try:
        os.link(name, target)
        return True
    except FileExistsError:
        return False
    except OSError as e:
        # Some disks have no links. Windows refuses to rename onto a file that exists, which is just as safe.
        if os.name != "nt":
            raise Problem(f"this disk cannot be shared safely ({e.strerror}); use a folder on a local disk")
        try:
            os.rename(name, target)
            return True
        except FileExistsError:
            return False
    finally:
        Path(name).unlink(missing_ok=True)


def send(base, make):
    """make(state) checks the rules and returns a line. If somebody else wrote meanwhile, the rules are checked again."""
    while True:
        state = load(base)
        line = make(state)
        n = state.last + 1
        if put(base, n, line):
            return n


# ---- what the messages add up to ----------------------------------------------

def sentences(text):
    """Cuts a request into points without changing a word of it."""
    out = []
    for row in text.splitlines():
        row = row.strip()
        start = 0
        for m in re.finditer(r"[.!?…]+[\"”»)]*\s+(?=[\"“«(¿¡]*[A-ZÁÉÍÓÚÑ0-9])", row):
            word = row[start:m.start()].rsplit(" ", 1)[-1].lower()
            if word in ("dr", "mr", "mrs", "ms", "sr", "sra", "st", "vs", "etc", "e.g", "i.e", "p.ej", "no", "núm", "vol") and row[m.start()] == "." and row[m.start():m.end()].strip() == ".":
                continue
            out.append(row[start:m.end()].strip())
            start = m.end()
        out.append(row[start:].strip())
    return [s for s in out if re.search(r"\w", s)]


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:12]


class State:
    def __init__(self, log, beats=None):
        self.beats, self.agreed = beats or {}, set()
        self.log, self.last = log, (log[-1]["n"] if log else 0)
        self.points, self.skipped, self.rules, self.tasks, self.questions, self.seen_at = {}, {}, {}, {}, {}, {}
        self.finished = False
        for e in log:
            self.seen_at[e["who"]] = e["time"]
            getattr(self, "on_" + e["verb"])(e)

    def on_goal(self, e):
        text = json.loads(e["text"])
        if digest(text) != e["to"]:
            raise Problem(f"message {e['n']} holds the person's words and was edited by hand; put it back")
        for s in sentences(text):
            self.points[f"p{len(self.points) + 1}"] = s
        self.finished = False

    def on_skip(self, e):
        for p in e["refs"]:
            self.skipped[p] = e["who"]
            self.agreed.discard(p)

    def on_rule(self, e):
        for p in e["refs"]:
            self.rules[p] = e["who"]
            self.agreed.discard(p)

    def on_agree(self, e):
        self.agreed.update(e["refs"])

    def on_task(self, e):
        self.tasks[f"t{e['n']}"] = {**e, "state": "open", "owner": None, "since": e["time"], "note": ""}
        for p in e["refs"]:
            self.skipped.pop(p, None)
            self.rules.pop(p, None)
        self.finished = False

    def on_take(self, e):
        self.tasks[e["refs"][0]].update(state="taken", owner=e["who"], since=e["time"])

    def on_free(self, e):
        self.tasks[e["refs"][0]].update(state="open", owner=None, to=None, note=e["text"])

    def on_done(self, e):
        self.tasks[e["refs"][0]].update(state="done", owner=e["who"], note=e["text"])

    def on_ok(self, e):
        self.tasks[e["refs"][0]].update(state="ok", note=e["text"])

    def on_no(self, e):
        t = self.tasks[e["refs"][0]]
        t.update(state="open", to=t["owner"], owner=None, note=e["text"])

    def on_ask(self, e):
        self.questions[f"q{e['n']}"] = e

    def on_say(self, e):
        self.questions.pop(e["refs"][0], None)

    def on_finish(self, e):
        self.finished = True

    def task(self, name):
        if name not in self.tasks:
            raise Problem(f"there is no task {name}")
        return self.tasks[name]

    def without_task(self):
        used = {p for t in self.tasks.values() for p in t["refs"]}
        return [p for p in self.points if p not in used and p not in self.skipped and p not in self.rules]

    def closed(self, point):
        mine = [t for t in self.tasks.values() if point in t["refs"]]
        return point in self.skipped or point in self.rules or bool(mine) and all(t["state"] == "ok" for t in mine)

    def quiet(self, t):
        return time.time() - max(t["since"], self.seen_at.get(t["owner"], 0), self.beats.get(t["owner"], 0)) > QUIET

    def unagreed(self, who=None):
        """Points that one agent closed by saying that they need no work. The other one has to think so too."""
        return [p for p in self.points for by in (self.skipped.get(p) or self.rules.get(p),) if by and by != who and p not in self.agreed]

    def ready(self, t):
        return all(self.tasks[a]["state"] == "ok" for a in t["after"])

    def brief(self, name):
        t = self.tasks[name]
        return ([f"{p} {self.points[p]}" for p in t["refs"]] + [f"rule: {self.points[p]}" for p in self.rules]
                + [f"do: {t['text']}"] + ([f"in: {' '.join(t['files'])}"] if t["files"] else []) + ([f"last: {t['note']}"] if t["note"] else []))

    def status(self, who):
        """One line: what waits for this agent. Nothing in it needs a second command to understand."""
        pick = lambda test: " ".join(n for n, t in self.tasks.items() if test(t))
        real = [p for p in self.points if p not in self.skipped and p not in self.rules]
        parts = [f"goal {sum(map(self.closed, real))}/{len(real)}"]
        for name, found in (
            ("yours", pick(lambda t: t["state"] == "taken" and t["owner"] == who)),
            ("agree", " ".join(self.unagreed(who))),
            ("check", pick(lambda t: t["state"] == "done" and t["owner"] != who)),
            ("answer", " ".join(q for q, e in self.questions.items() if e["to"] == who)),
            ("person must answer", " ".join(q for q, e in self.questions.items() if e["to"] == "you")),
            ("take", pick(lambda t: t["state"] == "open" and t["to"] in (None, who) and self.ready(t))),
            ("went quiet", pick(lambda t: t["state"] == "taken" and t["owner"] != who and self.quiet(t))),
            ("no task", " ".join(self.without_task())),
        ):
            if found:
                parts.append(f"{name} {found}")
        if self.finished:
            parts.append("FINISHED")
        elif real and all(map(self.closed, real)) and not self.questions and not self.unagreed():
            parts.append("run finish")
        elif len(parts) == 1:
            parts.append("nothing for you; wait")
        return " | ".join(parts)


def overlap(a, b):
    norm = lambda p: os.path.normcase(os.path.normpath(p)).replace("\\", "/").rstrip("/")
    for x in map(norm, a):
        for y in map(norm, b):
            if x == y or "." in (x, y) or x.startswith(y + "/") or y.startswith(x + "/"):
                return x if len(x) >= len(y) else y
    return None


# ---- commands -----------------------------------------------------------------

def shown(e):
    """A message as the other agent reads it: the log line plus the name of what it made."""
    name = {"task": f"t{e['n']} ", "ask": f"q{e['n']} "}.get(e["verb"], "")
    return name + e["line"]


def goal(state):
    mark = lambda p: "(skip) " if p in state.skipped else "(rule) " if p in state.rules else ""
    return [f"{p} {mark(p)}{s}" for p, s in state.points.items()]


def news(base, who):
    cursor = base / "seen" / who
    seen = int(cursor.read_text() or 0) if cursor.exists() else 0
    state = load(base)
    new = [e for e in state.log if e["n"] > seen and e["who"] != who]
    filed = [f"{e['who']} wrote down new words of the person" for e in new if e["verb"] == "goal" and e["n"] > 1]
    return state, filed + (goal(state) if any(e["verb"] == "goal" for e in new) else []) + [shown(e) for e in new if e["verb"] != "goal"], bool(new)


def summary(state):
    """What an agent needs that knows nothing, or forgot: the goal and what is open. Closed work is left out."""
    out = goal(state)
    for name, t in state.tasks.items():
        if t["state"] != "ok":
            out.append(f"{name} {t['line']} ({t['state']}{' ' + t['owner'] if t['owner'] else ''}{': ' + t['note'] if t['note'] else ''})")
    return out + [shown(e) for e in state.questions.values()]


def tell(base, who, state, lines):
    cursor = base / "seen" / who
    cursor.parent.mkdir(exist_ok=True)
    cursor.write_text(str(state.last))
    print("\n".join([*lines, state.status(who)]))


def start(a):
    base = Path.cwd() / ".pidgin"
    text = (sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8-sig")).strip()
    if not text:
        raise Problem("the request is empty")
    if a.command == "start":
        if (base / "log").is_dir() and any((base / "log").iterdir()):
            raise Problem(f"work has started here already; use join, or move {base} away for a new goal")
        (base / "log").mkdir(parents=True, exist_ok=True)
        # The folder keeps itself out of git without touching the project's own files.
        (base / ".gitignore").write_text("*\n")
        if not put(base, 1, write(a.name, "goal", to=digest(text), text=json.dumps(text, ensure_ascii=False))):
            raise Problem("the other agent started a moment ago; use join")
    else:
        base = home()
        send(base, lambda s: write(a.name, "goal", to=digest(text), text=json.dumps(text, ensure_ascii=False)))
    state = load(base)
    print("\n".join(goal(state)))
    if a.command == "start":
        (base / "seen").mkdir(exist_ok=True)
        (base / "seen" / a.name).write_text(str(state.last))


def refs(a, letter, state=None, known=None):
    names = [x for x in a.args if re.fullmatch(rf"{letter}\d+", x)]
    words = one_line(" ".join(x for x in a.args if x not in names))
    for n in names:
        if known is not None and n not in known(state):
            raise Problem(f"there is no {n}")
    return names, words


def act(a):
    base, who = home(), a.name
    other = a.args[0] if a.command == "ask" and a.args else getattr(a, "to", None)
    if other and not re.fullmatch(NAME, other):
        raise Problem(f"{other[:30]!r} is not a name; names look like gpt or claude")
    note = {}

    def make(s):
        v = a.command
        if v == "skip":
            points, words = refs(a, "p", s, lambda s: s.points)
            if not points or not words:
                raise Problem('say which points and why: skip p1 "greeting"')
            busy = [p for p in points if any(p in t["refs"] for t in s.tasks.values())]
            if busy:
                raise Problem(f"{' '.join(busy)} already has a task")
            return write(who, v, points, text=words)
        if v == "rule":
            points, words = refs(a, "p", s, lambda s: s.points)
            if not points or words:
                raise Problem("say only which points: rule p5")
            return write(who, v, points)
        if v == "agree":
            points, words = refs(a, "p", s, lambda s: s.points)
            if any(p not in s.unagreed(who) for p in points):
                raise Problem(f"nothing for you to agree on there; you cannot agree with yourself. Open: {' '.join(s.unagreed(who)) or 'none'}")
            if not points or words:
                raise Problem("say only which points: agree p1")
            return write(who, v, points)
        if v == "task":
            points, words = refs(a, "p", s, lambda s: s.points)
            if not points:
                raise Problem("a task must serve a point of the goal: task p2 \"...\". If none fits, the person did not ask for it; use ask you")
            if not words:
                raise Problem("say what to do")
            for t in a.after:
                s.task(t)
            return write(who, v, points, a.to, a.after, a.files, words)
        if v == "ask":
            if len(a.args) < 2:
                raise Problem('ask gpt "question", or ask you "question" for the person')
            return write(who, v, to=a.args[0], text=one_line(" ".join(a.args[1:])))
        if v == "say":
            names, words = refs(a, "q", s, lambda s: s.questions)
            if len(names) != 1 or not words:
                raise Problem('say q9 "answer"')
            return write(who, v, names, text=words)
        if v == "finish":
            left = [p for p in s.points if not s.closed(p)]
            if left or s.questions or s.unagreed():
                waits = "".join(f"\nthe other agent has not agreed on {p}" for p in s.unagreed())
                raise Problem("not finished: " + s.status(who) + waits + "".join(f"\n{p} {s.points[p]}" for p in left))
            return write(who, v)
        names, words = refs(a, "t", s, lambda s: s.tasks)
        if len(names) != 1:
            raise Problem(f"{v} needs one task, such as {v} t7")
        name, t = names[0], s.task(names[0])
        if v == "take":
            if t["state"] == "taken" and t["owner"] == who:
                raise Problem(f"{name} is yours already")
            if t["state"] == "taken" and not (a.over and s.quiet(t)):
                raise Problem(f"{t['owner']} has {name}" + (" and went quiet; add --over to take it" if s.quiet(t) else ""))
            if t["state"] in ("done", "ok"):
                raise Problem(f"{name} is {t['state']}")
            if t["to"] not in (None, who) and not a.over:
                raise Problem(f"{name} is for {t['to']}")
            if not s.ready(t):
                raise Problem(f"{name} waits for " + " ".join(x for x in t["after"] if s.tasks[x]["state"] != "ok"))
            for other, o in s.tasks.items():
                if other != name and o["state"] == "taken" and o["owner"] != who and (hit := overlap(t["files"], o["files"])):
                    raise Problem(f"{o['owner']} is working on {hit} in {other}; take another task or wait")
            # The person's own words and rules arrive with the task, so the work cannot drift from them.
            note["show"] = s.brief(name)
            return write(who, v, names)
        if v in ("done", "free") and (t["state"] != "taken" or t["owner"] != who):
            raise Problem(f"{name} is not yours; take it first")
        if v in ("ok", "no"):
            if t["state"] != "done":
                raise Problem(f"{name} is {t['state']}, there is nothing to check")
            if t["owner"] == who:
                raise Problem("you did this one; the other agent checks it")
        if v == "done" and a.run:
            words = one_line(f"{words} [passed: {a.run}]")
        if not words:
            raise Problem({"done": "say what shows that it works", "ok": "say what you checked", "no": "say what is wrong", "free": "say why"}[v])
        return write(who, v, names, text=words)

    if a.command == "done" and a.run:
        make(load(base))
        try:
            ran = subprocess.run(a.run, shell=True, cwd=base.parent, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1200)
        except subprocess.TimeoutExpired:
            raise Problem(f"it ran for 20 minutes without an end, so the task stays yours: {a.run}")
        if ran.returncode:
            raise Problem(f"it failed, so the task stays yours: {a.run}\n" + "\n".join((ran.stdout + ran.stderr).strip().splitlines()[-15:]))
    n = send(base, make)
    (base / "seen").mkdir(exist_ok=True)
    (base / "seen" / who).touch()
    print({"task": f"t{n}", "ask": f"q{n}"}.get(a.command, "sent"))
    for line in note.get("show", ()):
        print(line)


def follow(a):
    base = home()
    if a.command == "show":
        state = load(base)
        state.task(a.task)
        print("\n".join(state.brief(a.task) + [e["line"] for e in state.log if a.task in e["refs"]]))
        return
    if a.command == "join":
        state = load(base)
        return tell(base, a.name, state, summary(state))
    end = time.time() + (a.minutes * 60 if a.command == "wait" else 0)
    while True:
        state, lines, new = news(base, a.name)
        if new or time.time() >= end or state.finished:
            return tell(base, a.name, state, lines)
        time.sleep(1)


# ---- finding code -------------------------------------------------------------

SKIP = {".git", ".pidgin", "node_modules", "target", "dist", "build", "graphify-out", "__pycache__", ".venv", "venv", ".next", "vendor"}
EMPTY = set("a an the is are be of for from in on to that this which where what how does do and or with it "
            "el la los las un una de del en que y o para por con donde dónde como cómo es son se".split())
DEFINES = re.compile(r"^\s*(?:export\s+|pub(?:\([^)]*\))?\s+|async\s+|default\s+|static\s+|public\s+|private\s+|abstract\s+)*(?:fn|def|function|class|struct|interface|enum|trait|type|const|let|var|func|mod|module|impl|CREATE\s+TABLE|create\s+table)\s+(?:\([^)]*\)\s*)?([A-Za-z_$][\w$]*)|^(#{1,4}\s+.+)$")


def words_of(text):
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    return [w.lower() for w in re.findall(r"[^\W_]+", text)]


def scan(root, newer=0, known=()):
    for folder, inside, files in os.walk(root):
        inside[:] = [d for d in inside if d not in SKIP]
        for name in files:
            f = Path(folder) / name
            try:
                info = f.stat()
                if info.st_size > 400_000 or info.st_mtime <= newer and f.relative_to(root).as_posix() in known:
                    continue
                data = f.read_bytes()
            except OSError:
                continue
            if b"\0" in data[:2000]:
                continue
            path = f.relative_to(root).as_posix()
            yield path, 1, ""
            for i, row in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
                if m := DEFINES.match(row):
                    yield path, i, (m[1] or m[2].lstrip("# ")).strip()


def places(root):
    graph = root / "graphify-out" / "graph.json"
    if not graph.exists():
        return list(scan(root)), "no graphify map; searched the files"
    made, out, texts = graph.stat().st_mtime, [], {}
    nodes = json.loads(graph.read_text(encoding="utf-8")).get("nodes", [])
    known = {(n.get("source_file") or "").replace("\\", "/") for n in nodes}
    # The other agent may have written files since the map was drawn; those are read fresh, like the ones it left out.
    fresh = list(scan(root, made, known))
    changed = {p for p, _, _ in fresh}
    for n in nodes:
        path = (n.get("source_file") or "").replace("\\", "/")
        if not path or path in changed:
            continue
        if path not in texts:
            f = root / path
            texts[path] = f.is_file() and f.suffix.lower() not in (".png", ".jpg", ".webp", ".pdf", ".mp4")
        if texts[path]:
            line = re.search(r"\d+", str(n.get("source_location") or "")) or [1]
            out.append((path, int(line[0]), str(n.get("label") or "")))
    return out + fresh, ""


def find(a):
    try:
        root = home().parent
    except Problem:
        root = Path.cwd()
    want = list(dict.fromkeys(words_of(" ".join(a.words))))
    want = [w for w in want if w not in EMPTY] or want
    if not want:
        raise Problem("say what to look for")
    rows, warning = places(root)
    bags = [(set(words_of(label)), set(words_of(path))) for path, _, label in rows]
    count = Counter(w for b, p in bags for w in b | p)
    close = lambda w, bag: 1 if w in bag else .6 if len(w) > 3 and any(x.startswith(w) or len(x) > 3 and w.startswith(x) for x in bag) else 0
    scored = []
    for row, (label, path) in zip(rows, bags):
        score = sum(math.log(2 + len(rows) / (1 + count[w])) * (close(w, label) * 2 + close(w, path)) for w in want)
        if score:
            # Of two names with the same words, the shorter one says it better.
            scored.append((-score * (1 + 1 / (1 + len(label))), row))
    shown_rows = []
    for _, (path, line, label) in sorted(scored):
        if (path, line) not in [r[:2] for r in shown_rows]:
            shown_rows.append((path, line, label))
        if len(shown_rows) == a.n:
            break
    for path, line, label in shown_rows:
        print(f"{path}:{line}" + (f" {label[:60]}" if label and label != Path(path).name else ""))
    if not shown_rows:
        print("nothing found")
    if warning:
        print(f"({warning}; `graphify update .` draws one)")


# ---- putting it into a project -------------------------------------------------

MARK = ("<!-- pidgin -->", "<!-- /pidgin -->")
BLOCK = f"""{MARK[0]}
Another AI agent may be working in this folder too. When `.pidgin/` exists, or the person mentions the other agent,
use the `{SKILL}` skill before changing any file.
{MARK[1]}"""


def setup(a):
    project = Path(a.project).resolve()
    if not project.is_dir():
        raise Problem(f"no such folder: {project}")
    here = Path(__file__).resolve().parent.parent
    for place in (".claude/skills", ".agents/skills"):
        to = project / place / SKILL
        if a.remove:
            shutil.rmtree(to, ignore_errors=True)
        elif to != here:
            shutil.copytree(here, to, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("CLAUDE.md", "AGENTS.md"):
        f = project / name
        with_bom = f.exists() and f.read_bytes().startswith(b"\xef\xbb\xbf")
        old = f.read_bytes().decode("utf-8-sig") if f.exists() else ""
        nl = "\r\n" if "\r\n" in old else "\n"
        rest = re.sub(rf"(?:\r?\n)?{MARK[0]}.*?{MARK[1]}(?:\r?\n)?", "", old, flags=re.S)
        new = rest if a.remove else rest + ("" if not rest else nl if rest.endswith("\n") else nl * 2) + BLOCK.replace("\n", nl) + nl
        if a.remove and not new.strip():
            f.unlink(missing_ok=True)
        elif new != old:
            f.write_bytes((b"\xef\xbb\xbf" if with_bom else b"") + new.encode())
    print("Removed." if a.remove else f"Ready in {project}. Open that folder in both agents and tell each one: use the {SKILL} skill.")


def main():
    for s in (sys.stdout, sys.stderr, sys.stdin):
        s.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="pidgin.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--as", dest="name", default=os.environ.get("PIDGIN_AS"), help="your name in this work")
    s = p.add_subparsers(dest="command", required=True, metavar="command")
    c = s.add_parser("setup")
    c.add_argument("project", nargs="?", default=".")
    c.add_argument("--remove", action="store_true")
    for v in ("start", "add"):
        s.add_parser(v).add_argument("file", help="a text file, or - to read what is piped in")
    for v in ("join", "look", "wait"):
        c = s.add_parser(v)
        c.add_argument("--minutes", type=float, default=1.5)
    s.add_parser("show").add_argument("task")
    c = s.add_parser("find")
    c.add_argument("words", nargs="+")
    c.add_argument("-n", type=int, default=8)
    for v in VERBS.split()[1:]:
        c = s.add_parser(v)
        c.add_argument("args", nargs="*")
        if v == "task":
            c.add_argument("--for", dest="to")
            c.add_argument("--after", nargs="+", default=[])
            c.add_argument("--in", dest="files", nargs="+", default=[])
        if v == "take":
            c.add_argument("--over", action="store_true")
        if v == "done":
            c.add_argument("--run")
    a = p.parse_args()
    try:
        if a.command in ("setup", "find"):
            return {"setup": setup, "find": find}[a.command](a)
        if not a.name or not re.fullmatch(NAME, a.name) or a.name == "you":
            raise Problem("say who you are first, in small letters: pidgin.py --as claude " + a.command)
        if a.command in ("start", "add"):
            return start(a)
        (follow if a.command in ("join", "look", "wait", "show") else act)(a)
    except (Problem, FileNotFoundError) as e:
        print(f"No: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
