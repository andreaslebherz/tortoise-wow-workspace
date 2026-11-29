"""
@brief Which files the editor manages, how their keys are grouped, and curated descriptions.
"""

import os
import re

ETC = os.environ.get("CONF_EDITOR_ETC") or os.path.expanduser("~/tortoise-wow/server/etc")

CLASSES = {"1": "Warrior", "2": "Paladin", "3": "Hunter", "4": "Rogue", "5": "Priest",
           "7": "Shaman", "8": "Mage", "9": "Warlock", "11": "Druid"}
RACES = {"0": "(all races)", "1": "Human", "2": "Orc", "3": "Dwarf", "4": "Night Elf",
         "5": "Undead", "6": "Tauren", "7": "Gnome", "8": "Troll", "9": "Goblin", "10": "High Elf"}
GEAR_SLOTS = {"0": "Head", "1": "Neck", "2": "Shoulder", "3": "Shirt", "4": "Chest", "5": "Waist",
              "6": "Legs", "7": "Feet", "8": "Wrists", "9": "Hands", "10": "Finger 1", "11": "Finger 2",
              "12": "Trinket 1", "13": "Trinket 2", "14": "Back", "15": "Main hand", "16": "Off hand",
              "17": "Ranged", "18": "Tabard"}

FILES = [
    {
        "id": "playerbots",
        "name": "Playerbots",
        "subtitle": "aiplayerbot.conf",
        "icon": "crown",
        "path": os.path.join(ETC, "aiplayerbot.conf"),
        "dist": os.path.join(ETC, "aiplayerbot.conf.dist"),
        "prefix": "AiPlayerbot.",
        "commented_key_re": r"^AiPlayerbot\.",
        "section_re": None,
        "apply": "Needs a mangosd restart. Only keys whose description says so are re-read by .reload config.",
    },
    {
        "id": "world",
        "name": "World Server",
        "subtitle": "mangosd.conf",
        "icon": "castle",
        "path": os.path.join(ETC, "mangosd.conf"),
        "dist": os.path.join(ETC, "mangosd.conf.dist"),
        "prefix": "",
        "commented_key_re": None,
        "section_re": None,
        "apply": "Most world settings apply with .reload config (GM console). Ports, database and paths need a restart.",
    },
    {
        "id": "voices",
        "name": "Azeroth Voices",
        "subtitle": "modules/mod-azeroth-voices.conf",
        "icon": "voice",
        "path": os.path.join(ETC, "modules", "mod-azeroth-voices.conf"),
        "dist": None,
        "prefix": "AzerothVoices.",
        "commented_key_re": r"^(AzerothVoices|AiPlayerbot)\.",
        "section_re": r"^#\s+(\d+[A-Z]?\.\s+[A-Z].*)$",
        "apply": "Apply with .reload config, then restart the voice workers with the module's reload subcommand (or restart mangosd).",
    },
]

# Ordered (group id, name, icon, [regex on key without file prefix]). First match wins.
GROUPS = {
    "playerbots": [
        ("population", "Bot Population", "crown",
         [r"^Enabled$", r"^RandomBotAutologin$", r"^RandomBotLoginAtStartup$", r"^(Min|Max)RandomBots$",
          r"^RandomBotMaxLevel$", r"^RandomBotAccountPrefix$", r"^RandomBotAutoCreate$", r"^RandomBotPoolReset$",
          r"^PinnedBots$", r"^RandomBotLoginWithPlayer$", r"^RandomBotTimedLogout$", r"^RandomBotUpdateInterval$",
          r"^RandomBotsMaxLoginsPerInterval$", r"^MaxRandomBotInWorldTime$", r"^RandomBotStallRelogMinutes$",
          r"Randomize(Time)?$", r"ChangeStrategyTime$", r"^ExplicitDbStoreSave$", r"^RandomBotStartLevel",
          r"^XPRate$", r"^AltBots", r"^SelfBotLevel$", r"^ToggleAlwaysOnline", r"^SyncAltLevelToMaster$"]),
        ("ladder", "Level Ladder & Lineages", "tree",
         [r"^LevelLadder", r"^RandomBotLineage$", r"^Lineage"]),
        ("world", "Spawning, Zones & Travel", "map",
         [r"^EnableRandomTeleports$", r"^AllowIsolatedCustomStartingZones$", r"^RandomBotEvenStartZones$",
          r"^RandomBotFactionRatio$", r"^RandomBotStartZoneWeights$", r"^RandomBotName", r"^RepopAtGraveyard$",
          r"^RelocateHopelessDeaths$", r"^AbandonedInstanceGraceSec$", r"^AvoidHostileTowns$",
          r"^ExtraTownGuardEntries$", r"^Unstuck", r"^StuckTravelTeleport$", r"^LeaveOutgrownZones$",
          r"^TravelPickBudgetUs$", r"^TransportTeleportType$", r"^AllowRepairedTaxiPaths$", r"^BotInstantFlight$",
          r"^BotAreaTriggers$", r"^AvoidCreatureAuras$", r"^TeleportLandingFall$", r"^Generate(TravelNodes|FishLocations)$",
          r"^EnableMinimalMove$", r"^AsyncTravelPartitions$"]),
        ("camp", "Camping", "campfire", [r"^Camp"]),
        ("economy", "Mounts, Gold & Upkeep", "coins",
         [r"Mount", r"^PoolGearTopUpOnLevel$", r"^PoolMoneyTopUp$", r"Vendor(Batch|MaxDistance)", r"^BotQuestLogUpkeep$",
          r"^BotLootRate", r"^AmmoStacksNonHunter$"]),
        ("gear", "Gear, Talents & Professions", "sword",
         [r"^RandomGear", r"^RollBadItemsWithPlayer$", r"^GenerateItemCaches$", r"^GearScoreCheck$", r"^LevelCheck$",
          r"^AutoEquipUpgradeLoot$", r"^ClaimedBotSelfEquip$", r"^EquipUpgradeThreshold$", r"^BotsSaveEpics$",
          r"^AutoPickTalents$", r"^AutoTrainSpells$", r"^AutoLearn", r"^PetAutoTrain", r"^BotGearPresets$",
          r"^OwnedBotAutogear", r"^PlayerAutogearForAll$", r"^minEnchantingBotLevel$", r"^ProfessionsGrowWithLevel$",
          r"^BotProfessionSpecializations$", r"^RandomBotShow(Helmet|Cloak)$", r"^RandomBotQuestItems$",
          r"^RandomBotSpellIds$", r"^ImmuneSpellIds$", r"^CraftToolsAlways$"]),
        ("hire", "Hiring & Owned Bots", "contract",
         [r"^Hire", r"^ShamanTankEnabled$", r"^OwnedBot", r"^RemoteCommander", r"^RaidEntryByCommander$",
          r"^NonGmFreeSummon$", r"^SummonAtInnkeepersEnabled$"]),
        ("buffs", "World Buffs", "sparkle", [r"^WorldBuffs"]),
        ("social", "Groups, LFG & Social", "chat",
         [r"^RandomBotLft", r"^BotLfg", r"^RandomBotInvitePlayer$", r"^RandomBot(Group|Raid|Guild)Nearby$",
          r"^RandomBotFormGuild$", r"^GuildMaxBotLimit$", r"Greet", r"^PassingBuffs$", r"^AttackEmoteChance$",
          r"^ShareTargets$", r"^TalentsInPublicNote$", r"^BotAcceptDuelMinimumLevel$", r"^AutoPickReward$",
          r"^SyncQuest", r"^AutoDoQuests$", r"^AutoShareConjuredOnTrade$", r"^PoolBotTradeMode$",
          r"^TradeActionExcludedPrefixes$", r"^Command(Prefix|Separator)$", r"^TurnInRpg$", r"^RandombotsWalkingRPG$",
          r"^GlobalSoundEffects$", r"^BotGossipNpcs$"]),
        ("guildorders", "Guild Orders & Activity", "banner",
         [r"^GuildOrder", r"^DisableActivityPriorities$", r"^ForceActiveWhenNearPlayer$", r"^LimitCombatActivity$",
          r"^botActiveAlone$"]),
        ("ah", "Auction House", "scales",
         [r"^AhMarket", r"^ShouldQueryAHListingsOutsideOfAH$", r"^AhOverVendorItemIds$", r"^VendorOverAHItemIds$",
          r"^AhSellBlacklist$", r"^BotCheckAllAuctionListings$", r"^AuctionPriceRefreshInterval$",
          r"^MaxRandomBotsPriceChangeInterval$"]),
        ("ahbot", "Auction House Bot", "scales", [r"^AhBot\."]),
        ("pvp", "PvP & Battlegrounds", "swords",
         [r"^RandomBotBg", r"^WsgFlagRoles$", r"^PvpProhibitedZoneIds$", r"^RandomBotForcePvp", r"^WorldPvpSeek",
          r"^JumpInBg$", r"^HealDistanceBg$"]),
        ("dungeon", "Dungeon Runs", "portal",
         [r"^DungeonRun(MaxMinutes|LootFfa|PlayerLed.*|GiveItems|BotKeysForPlayers|AutoCc.*|NearWipeStop.*|"
          r"RetreatAt2Dead|WalkBack.*|RezHold|LightRest|FightForward|DryWalk|Raid|LinkedDeath|UseObject)$",
          r"^DungeonSelfClear$", r"^DungeonReviveHoldYd$", r"^RunTeleportReturnYd$", r"^DungeonFollowHoldBeforePacks$"]),
        ("tactics", "Dungeon & Boss Tactics (expert)", "skull",
         [r"^DungeonRun", r"^DungeonTactics", r"^Boss", r"^Raid(HealerSeats|TankHealer|Reactions)", r"^Interrupt",
          r"^SpellFacingPrecheck$", r"^FankrissSwapStacks$", r"^PatchwerkOpeningDelay$", r"^OnyxiaWhelpsAndEggs$",
          r"^ReactionHealCastGuardPct$", r"^SpreadRangedMinRange$", r"^RangedReachHoverTarget$",
          r"^AirborneWandYieldsToNukes$", r"^HoverCastHoldsSpread$", r"^EnableCustomRaidTactics$"]),
        ("combat", "Combat & Class Behaviour", "shield",
         [r"^Warlock", r"^Rogue", r"^SapApproach", r"^Warrior", r"^AnnounceSunderStacks$", r"^Hunter", r"^Paladin",
          r"^UsePotionChance$", r"^BoostFollow$", r"^FleeingEnabled$", r"^PoolMeleeHoldGround$",
          r"(Critical|Low|Medium|AlmostFull)(Health|Mana)$", r"^Pull", r"^RangedPull", r"^BombRunoutDistance$",
          r"^HazardEvasionDistance$", r"^ForceRebuffOnReadyCheck$", r"^UseKnockback$", r"^MediumMana\."]),
        ("strategies", "Strategies & Cheats", "book",
         [r"Strategies$", r"^EnableOffSpecStrategies$", r"Cheats$"]),
        ("jump", "Jumping & Flair", "boot", [r"^Jump"]),
        ("movement", "Distances & Formation", "compass",
         [r"Distance$", r"^DefaultFormation$", r"^RaidFollowWedge$", r"^UseWanderAsDefaultFollowStrategy$",
          r"^Wander", r"^EatDrink", r"^AoeRadius$"]),
        ("timing", "Timing & Performance", "hourglass",
         [r"^IterationsPerTick$", r"Budget", r"^PoolNearPlayerYd$", r"^TargetWorldTickMs$", r"^ValueRefreshAtInterval$",
          r"^FailedAction", r"^GlobalCooldown$", r"^MaxWaitForMove$", r"Delay(Delay)?$", r"^ExpireActionTime$",
          r"^DispelAuraDuration$", r"^PerfMonEnabled$", r"^RandomChangeMultiplier$", r"^LogValuesPerTick$"]),
        ("logs", "Logging, Dashboard & Diagnostics", "quill",
         [r"^Observability", r"^RunTrace\.", r"^DecisionCapture\.", r"^EnableActionLog$", r"^ActionLog",
          r"^ActionCountsLog$", r"^HealerDiagnostics$", r"^BotLog", r"^AllowedLogFiles$", r"^RaidBossDiagnostics$",
          r"^Combat(Monitor|Timeline)$", r"^LogRetentionDays$", r"^UpdateCheck$", r"^DebugFilter$", r"^SpellDump$",
          r"^LogInGroupOnly$", r"^ShowProgressBars$"]),
    ],
    "world": [
        ("rates", "Rates & Progression", "potion",
         [r"^Rate\.", r"^Skill(Gain|Chance|Fail)\.", r"^DurabilityLossChance\.", r"^MaxPlayerLevel$",
          r"^StartPlayer(Level|Money)$", r"^Progression\.", r"^AlwaysMaxSkillForLevel$", r"^MaxPrimaryTradeSkill$",
          r"^MaxGroupXPDistance$", r"^WarEffort"]),
        ("players", "Players & Characters", "helm",
         [r"^Characters", r"^Strict(Player|Charter|Pet)Names$", r"^Min(Player|Charter|Pet)Name$", r"^SkipCinematics$",
          r"^InstantLogout$", r"^AllFlightPaths$", r"^CastUnstuck$", r"^CharDelete\.", r"^Death\.", r"^Corpses?\.?",
          r"^Bones\.", r"^Hardcore", r"^Transmog\.", r"^Instance\.", r"^Quests\.", r"^Item\.", r"^Group\.", r"^Guild\.",
          r"^MinPetitionSigns$", r"^Pet(Unsummon|Default)", r"^Mail", r"^MassMailer", r"^Mails\.", r"^BeginnersGuild",
          r"^AllowTwoSide\.", r"^ShowHealthValues$", r"^MaxSpellCastsInChain$", r"^PasswordChangeRewardItem$",
          r"^BackupCharacterInventory$", r"^SendLootRollUponReconnect$", r"^Spells\.", r"^DebuffLimit$"]),
        ("pvp", "Honor, PvP & Battlegrounds", "swords",
         [r"^PvP\.", r"^Battle[Gg]round", r"^Alterac", r"^OutdoorPvp", r"Honor", r"^MinHonorKills$",
          r"^MaintenanceDay$", r"^FactionBalance", r"^MaxFactionImbalance$"]),
        ("worldcfg", "World & Creatures", "tree",
         [r"^Visibility\.", r"^ThreatRadius$", r"^MaxCreature", r"^MaxPlayersStealthDetectRange$", r"^CreatureFamily",
          r"^WorldBossLevelDiff$", r"^DynamicRespawn", r"Weather", r"^Event\.", r"^ListenRange\.",
          r"^EnvironmentalDamage\.", r"^MirrorTimer\.", r"^StaticObjectLOS$"]),
        ("chat", "Chat & Social", "chat",
         [r"^Chat", r"^Channel", r"^WorldChan", r"^Whisper", r"^Yell", r"^Say", r"^PublicChansMute$", r"^Antiflood",
          r"^AutoBroadcast", r"^Motd$", r"^AddonChannel$"]),
        ("gm", "GM, Accounts & Access", "key",
         [r"^GM", r"^PlayerCommands$", r"^Account\.", r"^Suspicious", r"^Shop\.", r"^PTR\.", r"^Player(Hard)?Limit$",
          r"^Login", r"^CharacterScreenMaxIdleTime$"]),
        ("perf", "Server Performance", "hourglass",
         [r"^MapUpdate", r"^Continents", r"^Async", r"^Grid", r"^CleanupTerrain$", r"^Terrain\.", r"^vmap\.", r"^mmap\.",
          r"^Collision\.", r"^DetectPosCollision$", r"^TargetPosRecalculateRange$", r"^Movement\.", r"^Anticrash",
          r"^UseProcessors$", r"^ProcessPriority$", r"^Compression$", r"^MaxCoreStuckTime$", r"^PlayerSave",
          r"^SaveRespawnTimeImmediately$", r"^UpdateUptimeInterval$", r"^GuidReserveSize", r"^Network\.", r"^Perf\.",
          r"^PerformanceLog"]),
        ("anticheat", "Anticheat & Warden", "eye", [r"^Anticheat", r"^Warden", r"^MaxOverspeedPings$"]),
        ("logs", "Logging", "quill", [r"Log", r"^Nostalrius"]),
        ("system", "System & Connection (advanced)", "gear", [r".*"]),
    ],
    "voices": [],
}

VOICE_SECTION_ICONS = {
    "1": "gear", "2": "bolt", "3": "hourglass", "4": "book", "5": "helm", "6": "heart", "7": "compass",
    "8": "chat", "9": "voice", "10": "skull", "11": "swords", "12": "banner", "13": "quill", "14": "chat",
    "14B": "voice", "15": "map", "15B": "map", "16": "hourglass", "17": "tree", "18": "sparkle", "19": "quill",
    "20": "book", "21": "eye", "22": "book", "23": "contract",
}

# Bulk data shown as filterable tables instead of single cards.
FAMILIES = {
    "playerbots": [
        {"id": "classrace", "name": "Class & Race Mix", "icon": "dice",
         "re": r"^ClassRaceProb\.(?P<cls>\d+)(?:\.(?P<race>\d+))?$",
         "cols": [["cls", "Class", CLASSES], ["race", "Race", RACES]],
         "desc": "Relative weight for each class/race combination among random bots. Higher = more common. "
                 "Weights are relative (all 200 equals all 5)."},
        {"id": "specs", "name": "Talent Builds", "icon": "book",
         "re": r"^PremadeSpec(?P<kind>Name|Prob|Link)\.(?P<cls>\d+)\.(?P<spec>\d+)(?:\.(?P<lvl>\d+))?$",
         "cols": [["cls", "Class", CLASSES], ["spec", "Spec #", None], ["kind", "Field", None], ["lvl", "Level", None]],
         "desc": "Premade talent specs per class: Name, pick probability, and a talent link the bot works towards at each level."},
        {"id": "gearprog", "name": "Gear Progression", "icon": "sword",
         "re": r"^GearProgressionSystem\.(?P<tier>\d+)\.(?:(?P<cls>\d+)\.(?P<spec>\d+)\.(?P<slot>\d+)|(?P<field>[A-Za-z]+))$",
         "cols": [["tier", "Tier", None], ["cls", "Class", CLASSES], ["spec", "Spec #", None],
                  ["slot", "Slot", GEAR_SLOTS], ["field", "Field", None]],
         "desc": "Item id per tier, class, spec and slot that grouped bots receive when the player reaches that gear tier. "
                 "Only used with GearProgressionSystem.Enable = 1."},
        {"id": "worldbuff", "name": "Permanent Bot Buffs", "icon": "sparkle",
         "re": r"^WorldBuff(?:\.(?P<path>[0-9.]+))?$",
         "cols": [["path", "Faction.Class.MinLvl.MaxLvl.Event", None]],
         "desc": "Spell ids applied permanently to matching bots. Key suffix: Faction.Class.MinLevel.MaxLevel.EventId."},
        {"id": "ahprice", "name": "AH Bot Price & Stack Tables", "icon": "scales",
         "re": r"^AhBot\.(?P<table>PriceMultiplier\.[A-Za-z]+|ListingStack\.[A-Za-z]+)\.(?P<item>.+)$",
         "cols": [["table", "Table", None], ["item", "Entry", None]],
         "desc": "Per-category / per-quality price multipliers and listing stack sizes of the auction house bot."},
    ],
    "world": [],
    "voices": [],
}


# Checked before GROUPS so connection/path keys never land in a gameplay group.
FORCED = {
    "world": [(r"^(RealmID|DataDir|LogsDir|HonorDir|PDumpDir|ConfVersion|WorldServerPort|BindIP|PidFile|GameType|"
               r"RealmZone|TimeZoneOffset|LoadLocales|BeepAtStart|WaitAtStartupError|MaxPingTime|BanListReloadTimer|"
               r"CleanCharacterDB)$|Database|^AutoPDump|^HttpApi|^SOAP|^Ra\.|^Console|^AutoRestart|^DBC", "system")],
}


# Widget overrides where the 0/1 heuristic guesses wrong: rate multipliers of 1 are not toggles.
TYPE_RULES = {
    "playerbots": [(r"^(LevelLadder|AltBots|AltBotsLogoutWithOwner|AnnounceSunderStacks|ValueRefreshAtInterval|"
                    r"BotLfgGroups|ProfessionsGrowWithLevel|LevelUpMounts|PoolGearTopUpOnLevel|BotsSaveEpics|"
                    r"UnstuckHearthLevelFit|LimitCombatActivity|ShareTargets)$", "bool"),
                   (r"^(XPRate|BotLootRate\w+|UsePotionChance|Jump\w*Chance)$", "number")],
    "world": [(r"^(Rate\.|SkillGain\.|SkillChance\.|SkillFail\.|DurabilityLossChance\.|Death\.Ghost\.RunSpeed|"
               r"Visibility\.Distance|StartPlayerMoney$|PlayerLimit$|MaxPlayerLevel$|StartPlayerLevel$)", "number"),
              (r"^(AlwaysMaxSkillForLevel|LogTime)$", "bool")],
    "voices": [(r"(\.Enable|SubtractGenerationTime)$", "bool"), (r"Chance$", "number")],
}


def type_override(file_id, short):
    """
    @brief Forced widget type for a key, or None.
    """
    for pat, t in TYPE_RULES.get(file_id, []):
        if re.search(pat, short):
            return t
    return None


def classify(file_id, key, section):
    """
    @brief Return (kind, id, segs) placing a key into a family table or a group.
    """
    prefix = next(f["prefix"] for f in FILES if f["id"] == file_id)
    short = key[len(prefix):] if prefix and key.startswith(prefix) else key
    for fam in FAMILIES.get(file_id, []):
        m = re.match(fam["re"], short)
        if m:
            return "family", fam["id"], {k: v for k, v in m.groupdict().items() if v is not None}
    if file_id == "voices":
        if section:
            return "group", "s" + section.split(".")[0], {}
        return "group", "misc", {}
    if short == "GearProgressionSystem.Enable":
        return "group", "gear", {}
    if short.startswith("ClassRace."):
        return "group", "population", {}
    for pat, gid in FORCED.get(file_id, []):
        if re.search(pat, short):
            return "group", gid, {}
    for gid, _name, _icon, pats in GROUPS.get(file_id, []):
        if any(re.search(p, short) for p in pats):
            return "group", gid, {}
    return "group", "misc", {}


def groups_for(file_id, sections):
    """
    @brief Group list for a file; the voices file uses its own numbered sections.
    """
    if file_id == "voices":
        out = []
        for _idx, title in sections:
            num, _, rest = title.partition(".")
            if any(g["id"] == "s" + num for g in out):
                continue
            out.append({"id": "s" + num, "name": rest.strip().title().replace("Npc", "NPC").replace("Rag", "RAG")
                        .replace("Llm", "LLM").replace("Https", "HTTPS").replace("Pvp", "PvP"),
                        "icon": VOICE_SECTION_ICONS.get(num, "voice"), "num": num})
        out.append({"id": "misc", "name": "Other", "icon": "gear"})
        return out
    out = [{"id": g[0], "name": g[1], "icon": g[2]} for g in GROUPS[file_id]]
    out.append({"id": "misc", "name": "Miscellaneous", "icon": "gear"})
    return out
