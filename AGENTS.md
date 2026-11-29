# Tortoise WoW Server Workspace

## Paths & Runtime
- Source tree: ~/tortoise-wow/core (vMaNGOS-based, voice module at ~/tortoise-wow/core/modules/mod-twow-azeroth-voices)
- Server runtime & configs: ~/tortoise-wow/server/etc/ (mangosd.conf, realmd.conf, mod-azeroth-voices.conf, aiplayerbot.conf)
- Running daemons: tmux session "turtlewow", window "server" (left pane = realmd, right pane = mangosd)

## Database & LLM Backend
- MariaDB character database: tw_char (access via `sudo mysql -D tw_char`)
- Local LLM endpoint: Windows Ollama at http://172.29.144.1:11434/v1/chat/completions using model gemma4:e4b (requires `"reasoning_effort": "none"` to prevent reasoning-token starvation)

## Conventions
- After editing C++ files in core/modules/mod-twow-azeroth-voices, rebuild incrementally with `cmake --build` targeting `mangosd`.
- Never kill or restart the tmux server panes automatically without asking first.
