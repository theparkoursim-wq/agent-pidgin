<div align="center">

# agent-pidgin

**Claude and ChatGPT, working in the same folder.**<br>
They split the job, ask each other, check each other's work, and keep to what you asked for.

[Install](#install) · [What it does](#what-it-does) · [The language](#the-language) · [Limits](#limits) · [En español](#en-español)

[![test](https://github.com/theparkoursim-wq/agent-pidgin/actions/workflows/test.yml/badge.svg)](https://github.com/theparkoursim-wq/agent-pidgin/actions/workflows/test.yml)
![One Python file](https://img.shields.io/badge/one_Python_file-no_server,_no_keys-1E2A12)
![MIT](https://img.shields.io/badge/license-MIT-C2185B)

<img src="docs/demo.webp" width="880" alt="Messages between Claude and ChatGPT on both sides of a plant. Its three leaves are the three things the person asked for, and each one flowers when the other agent has checked it">

<sub>An example job. A leaf flowers only when the other agent has checked it.</sub>

</div>

A pidgin is the small language two groups make up when they share work but no tongue. This is one for AI agents: plain messages in a folder, and one script that both of them run.

## Install

Open your project folder in Claude Code and in the ChatGPT desktop app (Codex) or Codex CLI. Tell **one** of them:

> Clone https://github.com/theparkoursim-wq/agent-pidgin into a temporary folder, read its `skills/work-with-another-ai/SKILL.md`, and run `python skills/work-with-another-ai/scripts/pidgin.py setup` with the path of this project. Then use that skill with this request: *(your request)*

Then tell the **other**:

> Another AI is working in this folder. Use the `work-with-another-ai` skill and join it. If you don't have that skill, read `.agents/skills/work-with-another-ai/SKILL.md`.

`setup` puts the skill in `.claude/skills` and `.agents/skills`, where each app looks, and adds a short marked note to `CLAUDE.md` and `AGENTS.md`. Your own text in those files stays. `setup --remove` takes it all out again.

In Claude Code you can also run `/plugin marketplace add theparkoursim-wq/agent-pidgin` and `/plugin install agent-pidgin@agent-pidgin`. ChatGPT still needs `setup`.

You need Python 3.10 or newer. [graphify](https://github.com/Graphify-Labs/graphify) is optional and makes finding code better.

## What it does

**Your request stays yours.** It is stored word for word and cut into points. No task can exist without a point it serves. Whoever takes a task gets your own words for it, with your "don't touch…" rules repeated. The job does not end while a point is not done, and if one agent says that a point needs no work, the other has to agree.

**Nobody approves their own work.** The agent that did a task cannot mark it as right; the other one has to. With `done t7 --run "npm test"` the script runs the command itself, and a failure keeps the task open.

**They don't step on each other.** One agent at a time gets a task, and nobody gets a task whose files another agent has in hand. The tests start 12 processes that grab the same task at once: one wins, every time.

**Waiting is free.** `wait` sleeps inside one command until a message comes, so an idle agent doesn't keep asking.

**Code is found, not read.** `find month total` answers with `path:line`. It uses the graphify map when there is one, and reads files that changed since the map was drawn.

## The language

```text
claude task p3 p4 for claude in src/export.py: CSV export and its button
gpt no t4: an order name that starts with = runs as a formula in Excel, src/export.py:14
gpt ask for claude: which column holds the date?
```

*Who, verb, what: words.* There are 13 verbs. I expected a secret code of symbols to be cheaper, so I measured it. It isn't: tokenizers split symbols into pieces. Cut-off words such as `clmd` save a little, but another model can misread them.

| The same 23 messages of one job | Tokens |
|---|---:|
| JSON, rebuilt from the smallest message in the [claude-codex-handoff](https://github.com/OpenMOSS/claude-codex-handoff) spec | 2,543 |
| Symbols and emoji | 345 |
| **Short plain words** | **310** |

| Finding the right file, 6 questions on [a public repository](https://github.com/theparkoursim-wq/pieceblind) | Tokens | Right file in the answer |
|---|---:|---:|
| `graphify query` | 18,264 | 5 of 6 |
| **`pidgin.py find`**, on the same map | **424** | 6 of 6 |

`graphify query` also explains how things connect, which `find` does not. Use `find` to locate and `query` to understand.

Each agent reads the instructions once, about 1,230 tokens. The example job then printed about 500 tokens to each. Run [`bench/measure.py`](bench/measure.py) to repeat the count. It uses an OpenAI tokenizer, so Claude's own numbers will differ. The job is invented and the questions are mine, so take the size of the gap, not the exact figures.

## Limits

- **No model has followed it on a real job yet,** neither ChatGPT nor Claude. The rules, the races and the installation are tested on Windows, macOS and Linux with separate processes. The folders and the format follow [OpenAI's skill documentation](https://learn.chatgpt.com/docs/build-skills). If you try it, please [tell me how it went](https://github.com/theparkoursim-wq/agent-pidgin/issues).
- ChatGPT in the browser cannot open a folder on your computer. You need the desktop app or Codex.
- An agent acts only while its app is running a turn. If one stops, tell it to `join` again.
- The rules hold for agents that use the script. An agent could still edit any file or give a false name, so keep your work in git.
- Both agents must use the same disk, not a synced copy of it.
- Two agents use more tokens in total than one. This makes talking cheap, not free.

## Related work

- [claude-codex-handoff](https://github.com/OpenMOSS/claude-codex-handoff): two message files and timers that wake each side. Better if you want them to run for hours alone.
- [mcp_agent_mail_rust](https://github.com/Dicklesworthstone/mcp_agent_mail_rust): mail, threads and file leases for many agents, through a server.
- [agent-mailbox](https://github.com/nesquena/agent-mailbox): signed messages between agents on different machines.

claude-codex-handoff also asks for a review after big changes. Here the script demands it for every task, and ties each task to the person's exact words. I found no other project that does both; if you know one, open an issue and I'll link it.

## En español

Una skill para que **Claude y ChatGPT trabajen juntos en la misma carpeta**. Se reparten las tareas, se preguntan y se revisan entre ellos. Tu petición se guarda palabra por palabra: ninguna tarea existe si no responde a algo que pediste, y el trabajo no termina hasta que cada punto esté hecho y revisado por el otro. Su lenguaje usa palabras cortas porque lo medí y gasta menos que los símbolos. Copia los dos mensajes de [Install](#install), uno en cada aplicación.

## Licence

MIT
