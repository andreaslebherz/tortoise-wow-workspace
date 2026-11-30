# Party finder test kit

1. Logged out, run `./restart_and_selftest.sh`. It restarts mangosd with the staged build and runs
   `.bot run party selftest` for RFC, SFK and Frostmane Hollow. Expect only PASS lines.
2. Start `python3 monitor.py` in a second terminal, then log in. Ctrl-C prints the table (also `report.txt`).
3. Live cases (Mogre, orc warrior, with or without your alt):

| Case | What you do | Expect |
| :--- | :--- | :--- |
| T1 | whisper "inv" to a bot posting `lf2m <dungeon> ...` in World | invite popup within ~3 s, one short whisper, no model chatter, no item list |
| T2 | accept | lead passes to you, 20-60 s later the missing roles join one by one |
| T2b | wait | after 30-90 s the bots "omw", then appear at the entrance and wait there |
| T2c | walk to the entrance or zone in | bots follow you (zoning in: they are summoned in after you) |
| T3 | grouped with your alt, whisper an LFM poster "can i join?" | "inv me, 2 more with me"; invite him, the rest join |
| T4 | whisper a poster whose band is far from your level | a short refusal |
| T5 | whisper a full sentence ("hey can i still join?") | handled like "inv" |
| T6 | whisper a `lfg <dungeon>` poster "want to join?" | "sure inv"; invite him, he comes |
| T7 | post `lf2m rfc need tank and dps` in World | 2-3 bots answer by whisper or in World within ~50 s; invite one |
| T7b | post `lfg rfc` and later `lf30m mc` | lfg: 1-2 bots offer you a group; the raid post gets many more answers, over minutes |
| T8 | /invite any far pool bot by name | it comes to you after 30-90 s |
| T9 | leave the group | bots go back to normal bot life |
| T11 | buy an item from a WTS bot (trade window) | still works |

Rollback: `AiPlayerbot.PartyFinder = 0` and `AzerothVoices.PartyFinder.* = 0`, then `.reload config` and `.av restart`
(the bot side stops on the next tick; the voices side reads its keys on reload), or put back
`server/bin/mangosd.bak-20261129`.
