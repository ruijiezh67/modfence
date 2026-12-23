# The mod in a real Claude Code under claude -p (2026-12-23)

First attempt (invalid): run from Git Bash without MSYS_NO_PATHCONV, so "/modfence-undo cart" reached Claude Code as
"C:/Program Files/Git/modfence-undo cart" (MSYS path conversion), went to the default model (--model haiku was
forgotten: 11 turns, $0.40 notional on the claude.ai subscription) and did nothing. That first conclusion, "mod commands
are not dispatched under -p", was wrong.

With MSYS_NO_PATHCONV=1, Claude Code 2.1.355, the repo loaded with --plugin-dir:
- `/modfence-undo cart` on a copy with one recorded crossing into cart/basket.py: the mod answered by itself (0 model
  turns, $0), "Put back cart/basket.py", and the file was back as before the agent's edit.
- Unattended crossing with the mod loaded: before a0a9a9d (hookEnv fix) the mod's Python child did not know nobody was there,
  wrote a question and the guard held the edit; after it (debug log: mod loaded, no hook failed), place storage, the
  edit into cart went through, 1 crossing recorded for Undo, 0 questions, both files changed. Haiku, ~$0.01 notional.
