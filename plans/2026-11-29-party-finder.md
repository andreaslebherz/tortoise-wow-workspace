# Party Finder: join bot groups / invite bots for dungeons

Status (2026-11-29 16:45): IMPLEMENTED on branch feat/party-finder in core, TortoiseBots, voices (uncommitted).
Built, offline tests pass; server selftest + live test pending. See section 7.

## 1. Findings (chat + code, 2026-11-29)

- ~100 LFM/LFG posts in logs, all from AzerothVoices director (grounded posts), e.g.
  `Hawkblade: sm lib lf2m need tank and dps`, `Sheepbot: lfg frostmane 14 mage dps`.
- These groups are VIRTUAL: `DirectorGroup` (voices, AzerothVoicesManager.cpp ~9050) only holds
  counters (have/needTanks/...); "joins" are random `GrowDirectorGroup` rolls. Leader is a real online bot.
- 26 Nov test: Mogre (orc warrior 13, duo with alt Shida) whispered Gwenne "you're lfg for it" on
  `lf2m frostmane` -> nothing happened; Gwenne then logged out by pool rotation (18:19).
- Today a whisper "inv" to a pool bot = TB tactical command "list items" (whispers.md), and voices
  also sends an LLM reply. No path creates a group.
- TortoiseBots already has a dormant REAL group system `BotLfgService` (`AiPlayerbot.BotLfgGroups = 0`):
  crews of 4 bots for plan dungeons (`ai_bot_lfg_plan`, 30 dungeons), post in `LookingForGroup`,
  intercept whispers to the leader (`BotLfgWhisperInbox`, packet level), invite on "inv/join/+"
  (`BotLfgAdvert::IsInviteRequest`), refusals by level band/role/grouped. Gaps: "travel is not built"
  (group released 2 min after player joins, bot stays leader, bots stay scattered), only 1 open slot,
  refuses grouped players (user always plays duo), TB fixed phrasing, plan dungeons only (no Frostmane etc).
- Player invites a pool bot: `AcceptInvitationAction` already accepts (LevelCheck=30, not grouped),
  binds the player as master, follows. But pool bots are never summoned -> bot stays on its continent.
- Reusable TB pieces: `BotLfg::CandidatesFor/PickForRole/ComposeWithOpen`, `BotCommands::JoinBotToLeadGroup`,
  `BotManager::BindBotMaster/ClearBotMaster`, `BotActivityLeaseManager` `Dungeon` lease (blocks timed
  logout/relocation), entrance lookup via AreaTriggerTeleport (BotLfgService::LoadPlans), `.bot run lfg` GM cmds.
- Seam precedent: core `PlayerScript::GetBotSellPrice` hook (ScriptObjects.h / ScriptMgr), answered by
  TB `BotPlayerAdapter`, guarded by `TORTOISEBOTS_CORE_HAS_BOT_SELL_PRICE`.

## 2. Approach (recommended): "materialize on join"

Keep the director's varied World posts (user liked them) and make each one real only when a player
answers. TB owns bots, groups, leases, travel; voices owns posting and chat. One core seam.

Why not just enable BotLfgGroups: plan dungeons only, idle pre-formed crews, 1 open slot, LookingForGroup
channel with stiff text, no duo support, no travel. It is still used as a smoke test of the invite path.

### Flows
- A. Player -> bot LFM poster: whisper "inv", "can i join?", "+", "tank here" -> leader bot invites
  (real popup) -> on accept: lead passed to player ("u lead"), masters bound, missing roles filled with
  real bots after 20-60 s, "omw" lines, bots travel to the entrance, follow player there.
- A2. Player already grouped (duo with alt): leader replies "inv me, got N more" -> player invites leader ->
  rest of the crew auto-joins player's group, total capped at 5, roles = post needs minus player party roles.
- B. Player -> solo LFG poster ("lfg frostmane 14 mage dps"): whisper join intent -> "sure inv" -> player
  invites -> accept + travel.
- C. Player posts LFM/LF healer in World -> 1-3 fitting bots (faction, band, role, ungrouped, not
  owned/hired/busy) whisper "healer 15 inv?" within 10-60 s -> player invites -> accept + travel.
- D. Player /invites any pool bot directly -> existing accept, plus new travel (to player) when far.
- End: player leaves/kicks/disbands, logs out (2 min grace) or run max minutes -> bot gets "ty for group",
  leaves, master cleared, lease released, back to pool life.

## 3. Implementation steps

### Step 1 - core seam (core/src/game, small, generic)
- ScriptObjects.h: `struct BotGroupAdvert { uint8 kind /*0 withdraw,1 lfm,2 lfg,3 offer*/; uint32 mapId;
  uint8 minLevel, maxLevel, size, have, needTanks, needHealers, needDamage; ObjectGuid forPlayer; uint32 ttlSec; };`
- `PlayerScript::OnBotGroupAdvert(Player* bot, BotGroupAdvert const&)` returns bool (taken), hook
  `PLAYERHOOK_ON_BOT_GROUP_ADVERT`, `ScriptMgr::OnBotGroupAdvert` (first taker wins, like GetBotSellPrice).
- TB guard macro `TORTOISEBOTS_CORE_HAS_BOT_GROUP_ADVERT` (TortoiseBots.cmake, like sell price).

### Step 2 - TB `PartyFinderService` (runtime/PartyFinderService.{h,cpp} + runtime/policy/lfg/PartyFinderPolicy.h)
- Toggle `AiPlayerbot.PartyFinder = 0` (off by default per TB rules). Keys: `PartyFinderFillDelayMin/MaxSeconds`
  (20/60), `PartyFinderTravel` (entrance|player, default entrance), `PartyFinderTravelDelayMin/MaxSeconds`
  (30/90), `PartyFinderRunMaxMinutes` (180), `PartyFinderLogoutGraceSeconds` (120). Code fallback = template.
- Advert registry keyed by bot guid (from hook); expiry by ttl; advertised leaders get the `Dungeon` lease
  (no rotation logout mid-post) and are published to `BotLfgWhisperInbox` (merge with BotLfgService leaders).
- Whisper handling: reuse `IsInviteRequest`, extend policy with join phrases ("can i join", "still need",
  "<role> here", "room for", "want to join") and duo detection; deterministic, varied, lowercase replies
  (per-bot style seed); 10 s reply gap like BotLfg. Refusals: level band, faction, hardcore, full, role taken.
- Materialize: candidates via `CandidatesFor` near the entrance, `PickForRole` for remaining needs,
  `JoinBotToLeadGroup`, `Dungeon` lease, `BindBotMaster(bot, player)`, lead to player, fill delay.
- Travel: per bot random delay, then TeleportTo entrance (AreaTriggerTeleport by mapId, fallback player),
  hold (stay) at entrance until player within 40 yd, then follow. Skip if bot already near.
- Flow D: accepted pool-bot invites far from player (other map or > sight) -> travel to player after delay
  (only while PartyFinder on; owned/hired untouched).
- End/release as in flow End. Log prefix `TortoiseBots: party finder:` for every state change.
- GM/console: `.bot party list | release <bot> | selftest <dungeonMapId> [alliance|horde]`.
  selftest = full chain with a bot as stand-in joiner (form, invite, lead, fill, travel, release) and
  PASS/FAIL per step in the log; runs without a client.
- Inbox fix: whisper "inv" to an advertising bot never reaches the items command.
- Docs/gates per TB AGENTS.md: docs/server/configuration.md (+ settings page), docs/play/commands/README.md,
  conf template, `python3 tools/verify_okf.py`, `bash tools/verify_all.sh`.

### Step 3 - voices bridge (mod-twow-azeroth-voices)
- Keys: `AzerothVoices.Director.RealGroups = 0`, `AzerothVoices.Director.AnswerPlayerLfm = 0`,
  `AzerothVoices.Director.PlayerLfmMaxOffers = 3`.
- On every director LFM/LFG (re)post -> `sScriptMgr.OnBotGroupAdvert` with mapId/band/needs; withdraw on
  erase. If not taken (TB off) keep current virtual behaviour.
- Stop reposting a group once its leader's real group holds a non-bot player.
- Whisper to an advertising leader/LFG poster -> no LLM reply (TB answers). Remove seller-only gating clash.
- Flow C: parse player World LFM/LF (dungeon aliases from `DirectorDungeon.names`, role words, "lf1m"),
  pick bots (faction, `DirectorDungeonsForLevel` band, `sScriptMgr.GetBotRoles`, ungrouped, not owned),
  schedule whispers via `BotWhisperPlayer` with exact typing; send `kind=offer, forPlayer` advert.
- Parser in a pure header `AzerothVoicesGroupIntent.h` (no core deps) so it unit-tests with plain g++.

### Step 4 - config + build + install
- Backups: aiplayerbot.conf.bak-<date>, etc/modules/mod-azeroth-voices.conf.bak-<date>, server/bin/mangosd.bak-<date>.
- Set PartyFinder=1, RealGroups=1, AnswerPlayerLfm=1 (voices user override block at bottom of etc/modules conf).
- `cmake --build ~/tortoise-wow/core/build --target mangosd -j6`, install binary.
- Restart only after user OK (procedure in memory: `.server shutdown 5` in turtlewow:server.1, wait PID exit,
  `./mangosd -c ../etc/mangosd.conf`, ~36 s).

## 4. Automated testing

### 4a. Offline (no server)
- TB unit tests `tools/test_party_finder_policy.cpp`: intent parse table (~40 phrases incl. negatives like
  "inventory?", "lol"), reply decision matrix, slot/role allocation (solo, duo tank+heal, duo dps+dps,
  overfull -> refuse), travel target choice, end conditions. Wiring tests `tools/test_party_finder_wiring.py`
  (config keys in template + docs + PlayerbotAIConfig, hook registered) modelled on test_bot_lfg_*_wiring.py.
- Voices parser test: scratchpad g++ test over `AzerothVoicesGroupIntent.h` (player LFM phrases -> dungeon, needs).
- Gates: `bash tools/verify_all.sh`, `python3 tools/verify_okf.py`, `git diff --check`, full mangosd build.

### 4b. Server, no client (I run it via tmux console)
- Boot log: `party finder: on`, no new errors in errors.log.
- `.bot party selftest <map>` for 3 dungeons (RFC 389, SFK 33, a Turtle one e.g. Frostmane if area trigger
  exists) -> expect all steps PASS, bots released, no lingering master binds (`.bot party list` empty).
- `.bot run lfg form` smoke (BotLfgGroups temporarily 1) to prove the stock whisper-invite path once.

### 4c. Live with user (user plays, I only watch)
- `tools/party-finder-test/monitor.py`: tails server log + chat.log, matches expected patterns per case,
  prints PASS/FAIL/timeout table and timings. Cases:
  T1 whisper "inv" to LFM poster -> invite <= 3 s, one reply, no LLM reply, no item dump.
  T2 accept -> lead to player, fill joins in 20-60 s, travel teleports logged, follow at entrance.
  T3 duo (with alt) -> "inv me" reply, invite leader -> crew joins, size <= 5.
  T4 out-of-band level -> refusal.  T5 natural "hey can i still join?" -> invite.
  T6 solo LFG poster "want to join?" -> "sure inv" -> accept + travel.
  T7 player World LFM -> 1-3 bot whispers in 60 s -> invite one -> accept + travel.
  T8 direct /invite far pool bot -> travel to player.  T9 leave group -> release lines, bots back in pool.
  T10 logout mid-run -> release after grace.  T11 regression: WTS buy from bot (trade window) still works.
- Rollback: config toggles to 0 + `.reload config` (TB keys hot), or restore mangosd.bak.

## 5. Order of work at "go"
1 seam -> 2 TB service + tests -> 3 voices bridge + parser test -> build -> 4a gates -> backups/config ->
restart (ask) -> 4b selftests -> tell user ready -> 4c live with monitor.

## 6. Decisions (user, 2026-11-29)
1. Travel: bots meet at the dungeon entrance.
2. Duo: alt takes a slot, crew shrinks to fit (user duo-levels most of the time).
3. Leader passes lead to player on join.
4. DANDYMAN (acct 58) = player, no GM commands in gm.log; DANDYMAN_GM (acct 80, char Gobo) = GM.
   Tests run as a normal player.
5. Version control: forks under github.com/andreaslebherz, branch `local` = our baseline,
   `feat/party-finder` for this work. User commits/pushes (never the agent).
6. Flow C: whispers plus some World replies ("healer here, inv"), World preferred for immersion.
   Responder count scales with need: lf1m/lfg ~1-2, lf2m-lf4m ~2-4, raid lfXm (e.g. lf30m) many
   (scaled to X, capped, spread over minutes).

## 7. Implementation notes (as built)

- Core: `BotGroupAdvert` + `PlayerScript::OnBotGroupAdvert` + `ScriptMgr::OnBotGroupAdvert` (ScriptObjects.h,
  ScriptMgr.h/.cpp). Kinds: WITHDRAW, LFM, LFG (bot posts), PLAYER_LFM, PLAYER_LFG (real player posts), QUERY
  (does the bot module answer this bot's group whispers).
- TB: runtime/PartyFinderService.{h,cpp}, runtime/policy/lfg/PartyFinderPolicy.h, tools/test_party_finder_policy.cpp,
  8 config keys `AiPlayerbot.PartyFinder*`, `.bot run party list|selftest <mapId>`, second whisper inbox
  `BotLfgWhisperInbox::PartyFinder()`, BotLfgService scan helpers made public, docs (dungeons-raids settings,
  commander.md, host-api.md).
- Simplification vs plan: no custom master binding or lead hand-over. With no Dungeon lease, TB's native rules
  already pass the lead to the real player, adopt him as master and summon bots into the dungeon after him.
  Responders to player posts are picked and phrased in TB (it knows real roles), not in voices.
- Voices: src/AzerothVoicesGroupIntent.h (parser) + tests/test_group_intent.cpp, keys
  `AzerothVoices.PartyFinder.BotPosts` / `.PlayerPosts`, adverts from PlanDirectorGroundedLines, group whispers
  to claimed bots skip the LLM, player World/channel posts forwarded (90 s cooldown per player).
- Live config: aiplayerbot.conf + etc/modules/mod-azeroth-voices.conf (backups .bak-20261129).
- Monitor: tools/party-finder-test/monitor.py (PASS table, report.txt).
- 2026-12-02 in-band posts: `AzerothVoices.PartyFinder.InBandPercent` (50) of new bot group posts are made for a
  real player online (any character, same faction): a bot within 3 levels (any online bot, joins the director cast
  for its reposts) posts a five-man dungeon fitting both (src/AzerothVoicesInBand.h, tools/test_in_band.cpp).
  Falls back to the random pick. Log: `[AzerothVoices][PARTY] in-band post for <player> (<lvl>): <bot> (<lvl>) <key>`.
