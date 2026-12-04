# Prompts to paste

## 1. Start or continue work (an AI that can open the folder: Claude Code, or ChatGPT's Codex)

Open the AI in the project folder (`C:\Medal`) and paste:

> Continue building Project SANJAYA. You are one of two AIs, Claude and ChatGPT, taking turns on one shared task list, and the other may have stopped in the middle of a task. Read AGENTS.md (the rules), then HANDOFF.md (where the work stopped), then TASKS.md. Continue from "Next step" in HANDOFF.md without redoing finished work. Work in small steps; after each one, update HANDOFF.md and commit. Before you stop, update HANDOFF.md so the other AI can carry on.

## 2. Ordinary ChatGPT chat (cannot open the folder)

Upload or paste `AGENTS.md`, `HANDOFF.md`, `TASKS.md` and the files the next step needs, then paste:

> Continue building Project SANJAYA from the attached AGENTS.md, HANDOFF.md and TASKS.md. Another AI (Claude) may have stopped in the middle of a task: continue from "Next step" in HANDOFF.md without redoing finished work. You cannot edit my files, so reply with the complete contents of every file you change, each under its path, then the complete updated HANDOFF.md. Never ask me for passwords, API keys or other secrets.

Save the files it gives you, or tell Claude: "Apply ChatGPT's changes, run the tests and commit."

## 3. When an AI is close to its limit

> Stop now. Update HANDOFF.md with exactly where you are and the next step, then commit.
