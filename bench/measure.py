"""Counts the tokens in the README. Needs: pip install tiktoken; graphify for the last table.

    python bench/measure.py session
    python bench/measure.py find path/to/a/repository "question=path that answers it" ...

Tokens are counted with o200k_base, an OpenAI tokenizer. Claude's own count will differ.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import tiktoken

TOOL = Path(__file__).resolve().parent.parent / "skills/work-with-another-ai/scripts/pidgin.py"
sys.path.insert(0, str(TOOL.parent))
import pidgin  # noqa: E402

count = lambda text: len(tiktoken.get_encoding("o200k_base").encode(text))

PROMPT = """Hi! I sell pottery and I need my orders page to do more.
Add a button that downloads the orders as CSV. It must open well in Excel, with accents.
Show the total sold this month at the top. Do not touch the checkout. Write tests for all of it."""

# An invented job for two agents, in order: who, then the command.
JOB = """
claude skip p1 p2 'greeting and context'
claude rule p6
claude task p3 p4 'CSV export and its button' --for claude --in src/export.py src/orders.html
claude task p5 'month total at the top' --for gpt --in src/totals.py
claude task p7 'tests for export and total' --for gpt --in tests --after t4 t5
gpt agree p1 p2 p6
gpt take t5
claude take t4
gpt ask you 'does the total include refunds?'
claude ask gpt 'which column holds the date?'
gpt say q11 'orders.created_at, in UTC'
you say q10 'no, leave refunds out'
claude done t4 'opened the file in Excel, accents are fine'
gpt no t4 'an order name that starts with = runs as a formula in Excel, src/export.py:14'
claude take t4
gpt done t5 'matches the 3 months I added by hand'
claude done t4 'names that start with = + - @ get a quote before them'
gpt ok t4 'tried =1+1 and é in Excel'
claude ok t5 'checked December against the orders, refunds out'
gpt take t6
gpt done t6 '9 tests pass'
claude ok t6 'ran them, broke the total on purpose and one failed'
claude finish
"""


def session():
    import shlex
    with tempfile.TemporaryDirectory() as folder:
        run = lambda *a: subprocess.run([sys.executable, str(TOOL), *a], cwd=folder, capture_output=True, text=True, encoding="utf-8")
        (Path(folder) / "p.txt").write_text(PROMPT, encoding="utf-8")
        out = {"claude": count(run("--as", "claude", "start", "p.txt").stdout), "gpt": count(run("--as", "gpt", "join").stdout)}
        typed = 0
        for row in JOB.strip().splitlines():
            who, *args = shlex.split(row)
            if who == "you":
                who = "gpt"  # the agent that the person answered writes it down
            else:
                out[who] += count(run("--as", who, "look").stdout)
            done = run("--as", who, *args)
            if done.returncode:
                raise SystemExit(row + "\n" + done.stderr)
            out[who] += count(done.stdout)
            typed += count(f"python $P --as {who} " + row.split(" ", 1)[1])
        log = pidgin.events(Path(folder) / ".pidgin")
    lines = [e["line"] for e in log if e["verb"] != "goal"]
    # The same messages as the smallest message in claude-codex-handoff's PROTOCOL.md v1.12 (section 3). Built here, not by its tool.
    kind = {"task": "task", "ask": "question", "say": "status", "done": "done", "take": "status", "no": "handoff"}
    rows = [json.dumps({"v": "1.0", "id": f"{e['who']}-{e['n']:06d}", "ts": "2026-12-26T20:03:11.000Z", "from": e["who"], "type": kind.get(e["verb"], "status"),
                        "thread": f"claude-{e['n']:06d}", "summary": e["line"].split(" ", 1)[1], "blocking": False, "peer_cursor_observed": e["n"] - 1,
                        "refs": {"reply_to": None, "notes_file": None, "commit": None}}, ensure_ascii=False) for e in log if e["verb"] != "goal"]
    signs = dict(skip="⏭️", rule="⚖️", agree="🤝", task="📋➤", take="✊", done="✅∷", ok="👍", no="❌", ask="❓", say="💬", finish="🏁")
    symbols = [" ".join(signs.get(w, w) for w in line.split(" ")).replace(" for ", "→").replace(" in ", "§").replace(" after ", "⇠") for line in lines]
    print(f"{len(lines)} messages of one job")
    for name, version in (("JSON, their smallest message", rows), ("symbols and emoji", symbols), ("this language", lines)):
        print(f"  {name:32}{count(chr(10).join(version)):6}")
    print(f"whole job: the tool printed {out['claude']} tokens to claude and {out['gpt']} to gpt; the commands took {typed}")
    print(f"SKILL.md, read once by each agent: {count((TOOL.parent.parent / 'SKILL.md').read_text(encoding='utf-8'))}")


def find(root, pairs):
    total = [0, 0]
    for pair in pairs:
        question, answer = pair.split("=")
        a = subprocess.run(["graphify", "query", question], cwd=root, capture_output=True, text=True, encoding="utf-8").stdout
        b = subprocess.run([sys.executable, str(TOOL), "find", *question.split()], cwd=root, capture_output=True, text=True, encoding="utf-8").stdout
        total[0] += count(a)
        total[1] += count(b)
        place = next((i for i, r in enumerate(b.splitlines(), 1) if r.startswith(answer)), "missing")
        print(f"{question:42} query {count(a):5} {'found' if answer in a else 'missing':8} find {count(b):4} row {place}")
    print(f"total: query {total[0]}, find {total[1]}")


if __name__ == "__main__":
    session() if sys.argv[1] == "session" else find(sys.argv[2], sys.argv[3:])
