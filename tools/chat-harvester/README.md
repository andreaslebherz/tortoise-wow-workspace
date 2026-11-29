# chat-harvester

Weekly pull of real WoW community chatter for Azeroth Voices bots. Stdlib Python only.

Pipeline: Blizzard Discourse forums (WoW: Forever US/EU top weekly threads, short liked replies) + optional Firecrawl search -> blocklist pre-filter (slurs, real streamer/player names) -> local Ollama rewrites into chat lines, Barrens topics, talking points -> `server/modules/mod-azeroth-voices/data/chat_culture/harvested.json`. Items age out after `max_age_days`. History lives in `state.json`.

- Run: `python3 -I harvest.py` (`--dry-run` prints, writes nothing)
- Cron: Mondays 05:30, log in `harvest.log` (`crontab -l`)
- Load: mangosd reads chat_culture/*.json at startup only; restart after a run
- Firecrawl: optional; export `FIRECRAWL_API_KEY` (in the crontab line too) to add Reddit/web results
- LLM: `gemma4:12b` (quality over speed; Ollama swaps out e4b for the run)
- Fails safe: no sources or no LLM -> previous harvested.json is kept

Curated, hand-checked material ships with the module in `core/modules/mod-twow-azeroth-voices/data/chat_culture/curated.json`.
