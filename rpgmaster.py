#!/usr/bin/env python3
"""
RPGmaster - Standalone Terminal Text-Based RPG Engine starring Rikito.

Run with:
    python3 rpgmaster.py [chapter_file.txt]
"""

from __future__ import annotations

import copy
import json
import os
import random
import re
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


SAVE_FILE_DEFAULT = "rikito_save.json"
BASE_DIR = Path(__file__).resolve().parent


# ---------------------------------------------------------------------------
# Terminal UI & Formatting Helpers
# ---------------------------------------------------------------------------

class Color:
    """ANSI color palette with automatic TTY fallback."""

    ENABLED = sys.stdout.isatty() and os.environ.get("NO_COLOR", "") == ""

    RESET = "\033[0m" if ENABLED else ""
    BOLD = "\033[1m" if ENABLED else ""
    DIM = "\033[2m" if ENABLED else ""
    RED = "\033[31m" if ENABLED else ""
    GREEN = "\033[32m" if ENABLED else ""
    YELLOW = "\033[33m" if ENABLED else ""
    BLUE = "\033[34m" if ENABLED else ""
    MAGENTA = "\033[35m" if ENABLED else ""
    CYAN = "\033[36m" if ENABLED else ""
    WHITE = "\033[37m" if ENABLED else ""
    BRIGHT_CYAN = "\033[96m" if ENABLED else ""
    BRIGHT_YELLOW = "\033[93m" if ENABLED else ""
    BRIGHT_GREEN = "\033[92m" if ENABLED else ""
    BRIGHT_RED = "\033[91m" if ENABLED else ""
    BRIGHT_MAGENTA = "\033[95m" if ENABLED else ""


def ctext(text: str, *styles: str) -> str:
    if not Color.ENABLED or not styles:
        return text
    return "".join(styles) + text + Color.RESET


def hr(char: str = "-", width: int = 72) -> str:
    return ctext(char * width, Color.DIM)


def wrap_print(text: str, indent: str = "") -> None:
    paragraphs = re.split(r"\n\s*\n", text.strip())
    for idx, para in enumerate(paragraphs):
        joined = " ".join(line.strip() for line in para.splitlines() if line.strip())
        if joined:
            print(textwrap.fill(joined, width=74, initial_indent=indent, subsequent_indent=indent))
        if idx < len(paragraphs) - 1:
            print()


def meter_bar(current: int, maximum: int, width: int = 16, fill_color: str = Color.GREEN) -> str:
    maximum = max(1, maximum)
    clamped = max(0, min(current, maximum))
    filled = int(round((clamped / maximum) * width))
    bar = "#" * filled + "-" * (width - filled)
    return f"[{ctext(bar, fill_color)}] {current}/{maximum}"


def normalize_token(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def parse_bool(val: str | bool | None, default: bool = False) -> bool:
    if isinstance(val, bool):
        return val
    if val is None:
        return default
    return str(val).strip().lower() in {"true", "yes", "1", "on"}


def parse_int(val: Any, default: int = 0) -> int:
    if val is None or val == "":
        return default
    return int(str(val).strip())


def parse_float(val: Any, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    return float(str(val).strip())


def parse_list(val: Any) -> list[str]:
    if val is None:
        return []
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    return [part.strip() for part in str(val).split(",") if part.strip()]


# ---------------------------------------------------------------------------
# Chapter Data Models & Parser
# ---------------------------------------------------------------------------

class ChapterParseError(Exception):
    """Raised when a chapter .txt file has invalid structure."""


@dataclass
class ChapterExit:
    label: str
    chapter_file: str
    min_level: int = 1
    required_flag: str = ""
    description: str = ""


@dataclass
class ChoiceOutcome:
    label: str
    outcome_type: str  # "reward", "combat", "heal", "chapter", "none"
    outcome_value: str = ""
    result_text: str = ""
    reward_xp: int = 0
    reward_gold: int = 0
    reward_items: list[str] = field(default_factory=list)
    set_flag: str = ""


@dataclass
class GameEvent:
    id: str
    name: str
    description: str
    trigger: str = "enter"  # enter, random, explore
    min_level: int = 1
    max_level: int = 99
    once: bool = True
    chance: float = 1.0
    required_flag: str = ""
    forbidden_flag: str = ""
    combat_enemy: str = ""
    reward_xp: int = 0
    reward_gold: int = 0
    reward_items: list[str] = field(default_factory=list)
    set_flag: str = ""
    choices: list[ChoiceOutcome] = field(default_factory=list)


@dataclass
class Door:
    id: str
    name: str
    description: str
    target_location: str
    locked: bool = True
    key_item: str = ""
    required_level: int = 1
    required_flag: str = ""
    unlock_text: str = ""
    flag_set: str = ""


@dataclass
class Chest:
    id: str
    name: str
    description: str
    locked: bool = False
    key_item: str = ""
    required_level: int = 1
    gold: int = 0
    items: list[str] = field(default_factory=list)
    unlock_text: str = ""
    flag_set: str = ""


@dataclass
class NPC:
    id: str
    name: str
    role: str = "villager"
    greeting: str = ""
    dialogues: list[str] = field(default_factory=list)
    shop_items: list[str] = field(default_factory=list)
    can_upgrade: bool = False
    teaches: list[tuple[str, int]] = field(default_factory=list)
    duel_enemy: str = ""
    gift_item: str = ""
    gift_gold: int = 0
    gift_flag: str = ""
    required_flag: str = ""


@dataclass
class Enemy:
    id: str
    name: str
    level: int = 1
    hp: int = 30
    attack: int = 8
    defense: int = 3
    magic: int = 4
    xp: int = 20
    gold: int = 10
    is_boss: bool = False
    is_duel: bool = False
    weakness: str = "none"
    taunt: str = ""
    defeat_text: str = ""
    drops: list[tuple[str, float]] = field(default_factory=list)
    abilities: list[dict[str, Any]] = field(default_factory=list)
    flag_on_win: str = ""


@dataclass
class Location:
    id: str
    name: str
    description: str
    rest_allowed: bool = False
    exits: dict[str, str] = field(default_factory=dict)  # direction -> location_id
    chapter_exits: list[ChapterExit] = field(default_factory=list)
    npcs: list[str] = field(default_factory=list)
    enemies: list[tuple[str, int]] = field(default_factory=list)
    encounter_chance: float = 0.0
    doors: list[str] = field(default_factory=list)
    chests: list[str] = field(default_factory=list)
    events: list[str] = field(default_factory=list)


@dataclass
class Chapter:
    filename: str
    id: str
    title: str
    subtitle: str
    recommended_level: int
    start_location: str
    intro: str
    starter_gold: int = 50
    starter_items: list[str] = field(default_factory=list)
    starter_skills: list[str] = field(default_factory=list)
    items: dict[str, dict[str, Any]] = field(default_factory=dict)
    skills: dict[str, dict[str, Any]] = field(default_factory=dict)
    enemies: dict[str, Enemy] = field(default_factory=dict)
    npcs: dict[str, NPC] = field(default_factory=dict)
    doors: dict[str, Door] = field(default_factory=dict)
    chests: dict[str, Chest] = field(default_factory=dict)
    events: dict[str, GameEvent] = field(default_factory=dict)
    locations: dict[str, Location] = field(default_factory=dict)


def _parse_block_fields(lines: list[str]) -> dict[str, Any]:
    """Parse key: value, multiline '|', and '- list_item' fields inside a block."""
    fields: dict[str, Any] = {}
    i = 0
    n = len(lines)
    while i < n:
        raw = lines[i]
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if ":" not in raw:
            i += 1
            continue
        key, rest = raw.split(":", 1)
        key = key.strip().lower()
        val = rest.strip()

        if val == "|":
            block_lines: list[str] = []
            i += 1
            while i < n:
                nxt = lines[i]
                if nxt.strip() == "":
                    block_lines.append("")
                    i += 1
                    continue
                if nxt.startswith(" ") or nxt.startswith("\t"):
                    block_lines.append(nxt.lstrip(" \t").rstrip())
                    i += 1
                else:
                    break
            fields[key] = "\n".join(block_lines).strip()
            continue

        if val == "":
            # Collect indented list items (with or without leading '- ')
            items: list[str] = []
            j = i + 1
            while j < n:
                nxt = lines[j]
                nst = nxt.strip()
                if not nst or nst.startswith("#"):
                    j += 1
                    continue
                if nxt.startswith(" ") or nxt.startswith("\t"):
                    items.append(nst[2:].strip() if nst.startswith("- ") else nst)
                    j += 1
                else:
                    break
            fields[key] = items if items else ""
            i = j
            continue

        fields[key] = val
        i += 1

    return fields


def _parse_choice_line(line: str) -> ChoiceOutcome:
    """
    Format:
      Label -> outcome_type:outcome_value | result_text | xp:N | gold:N | item:ID | flag:NAME
    """
    parts = [p.strip() for p in line.split("|")]
    head = parts[0]
    if "->" in head:
        label, outcome_raw = [x.strip() for x in head.split("->", 1)]
    else:
        label, outcome_raw = head, "reward"

    if ":" in outcome_raw:
        otype, oval = [x.strip() for x in outcome_raw.split(":", 1)]
    else:
        otype, oval = outcome_raw.strip(), ""

    result_text = ""
    reward_xp = 0
    reward_gold = 0
    reward_items: list[str] = []
    set_flag = ""

    for extra in parts[1:]:
        low = extra.lower()
        if low.startswith("xp:"):
            reward_xp = parse_int(extra.split(":", 1)[1], 0)
        elif low.startswith("gold:"):
            reward_gold = parse_int(extra.split(":", 1)[1], 0)
        elif low.startswith("item:"):
            reward_items.extend(parse_list(extra.split(":", 1)[1]))
        elif low.startswith("flag:"):
            set_flag = extra.split(":", 1)[1].strip()
        else:
            result_text = extra if not result_text else f"{result_text} {extra}"

    return ChoiceOutcome(
        label=label,
        outcome_type=otype.lower(),
        outcome_value=oval,
        result_text=result_text,
        reward_xp=reward_xp,
        reward_gold=reward_gold,
        reward_items=reward_items,
        set_flag=set_flag,
    )


def _parse_chapter_exit(line: str) -> ChapterExit:
    """
    Format:
      label -> Chapter-File.txt | min_level:5 | flag:foo | Description text
    """
    parts = [p.strip() for p in line.split("|")]
    head = parts[0]
    if "->" in head:
        label, ch_file = [x.strip() for x in head.split("->", 1)]
    else:
        label, ch_file = head, head

    min_level = 1
    req_flag = ""
    desc = ""
    for extra in parts[1:]:
        low = extra.lower()
        if low.startswith("min_level:"):
            min_level = parse_int(extra.split(":", 1)[1], 1)
        elif low.startswith("flag:"):
            req_flag = extra.split(":", 1)[1].strip()
        else:
            desc = extra if not desc else f"{desc} | {extra}"

    return ChapterExit(
        label=label,
        chapter_file=ch_file,
        min_level=min_level,
        required_flag=req_flag,
        description=desc,
    )


def is_chapter_file(path: Path) -> bool:
    """Quickly verify whether a .txt file begins with a chapter header."""
    try:
        with path.open("r", encoding="utf-8") as f:
            for _ in range(25):
                line = f.readline()
                if not line:
                    break
                if line.strip() == "=== CHAPTER ===":
                    return True
    except OSError:
        return False
    return False


def parse_chapter(path: Path) -> Chapter:
    """Load and parse a human-readable .txt chapter file."""
    if not path.exists():
        raise ChapterParseError(f"Chapter file not found: {path}")

    raw_lines = path.read_text(encoding="utf-8").splitlines()
    blocks: list[tuple[str, str, list[str]]] = []
    cur_type = ""
    cur_id = ""
    cur_lines: list[str] = []

    section_re = re.compile(r"^\[([A-Za-z_]+)\s*:\s*([^\]]+)\]\s*$")

    for line in raw_lines:
        st = line.strip()
        if st == "=== CHAPTER ===":
            if cur_type:
                blocks.append((cur_type, cur_id, cur_lines))
            cur_type, cur_id, cur_lines = "CHAPTER", "meta", []
            continue
        m = section_re.match(st)
        if m:
            if cur_type:
                blocks.append((cur_type, cur_id, cur_lines))
            cur_type = m.group(1).strip().upper()
            cur_id = m.group(2).strip()
            cur_lines = []
            continue
        if cur_type:
            cur_lines.append(line)

    if cur_type:
        blocks.append((cur_type, cur_id, cur_lines))

    if not blocks or blocks[0][0] != "CHAPTER":
        raise ChapterParseError(f"{path.name} is missing a '=== CHAPTER ===' header block.")

    meta: dict[str, Any] = {}
    items: dict[str, dict[str, Any]] = {}
    skills: dict[str, dict[str, Any]] = {}
    enemies: dict[str, Enemy] = {}
    npcs: dict[str, NPC] = {}
    doors: dict[str, Door] = {}
    chests: dict[str, Chest] = {}
    events: dict[str, GameEvent] = {}
    locations: dict[str, Location] = {}

    for btype, bid, blines in blocks:
        data = _parse_block_fields(blines)
        if btype == "CHAPTER":
            meta = data
        elif btype == "ITEM":
            price = parse_int(data.get("price"), 0)
            items[bid] = {
                "id": bid,
                "name": str(data.get("name", bid)),
                "type": str(data.get("type", "material")).lower(),
                "description": str(data.get("description", "")),
                "price": price,
                "sell_price": parse_int(data.get("sell_price"), max(1, price // 2) if price > 0 else 5),
                "attack": parse_int(data.get("attack"), 0),
                "defense": parse_int(data.get("defense"), 0),
                "magic": parse_int(data.get("magic"), 0),
                "max_hp_bonus": parse_int(data.get("max_hp_bonus"), 0),
                "max_mp_bonus": parse_int(data.get("max_mp_bonus"), 0),
                "hp_restore": parse_int(data.get("hp_restore"), 0),
                "mp_restore": parse_int(data.get("mp_restore"), 0),
                "cure_status": parse_bool(data.get("cure_status"), False),
                "teaches": str(data.get("teaches", "")).strip(),
                "max_upgrade": parse_int(data.get("max_upgrade"), 5),
                "upgrade_cost": parse_int(data.get("upgrade_cost"), max(25, price // 2) if price > 0 else 30),
                "upgrade_level": 0,
            }
        elif btype == "SKILL":
            skills[bid] = {
                "id": bid,
                "name": str(data.get("name", bid)),
                "kind": str(data.get("kind", "skill")).lower(),
                "element": str(data.get("element", "physical")).lower(),
                "description": str(data.get("description", "")),
                "mp_cost": parse_int(data.get("mp_cost"), 0),
                "power": parse_float(data.get("power"), 1.3),
                "bonus_damage": parse_int(data.get("bonus_damage"), 4),
                "target": str(data.get("target", "enemy")).lower(),
                "effect": str(data.get("effect", "none")).lower(),
                "effect_chance": parse_float(data.get("effect_chance"), 1.0),
                "effect_duration": parse_int(data.get("effect_duration"), 2),
                "heal_amount": parse_int(data.get("heal_amount"), 0),
                "cooldown": parse_int(data.get("cooldown"), 0),
                "unlock_level": parse_int(data.get("unlock_level"), 0),
                "auto_learn": parse_bool(data.get("auto_learn"), False),
            }
        elif btype == "ENEMY":
            drops: list[tuple[str, float]] = []
            for d in parse_list(data.get("drops")):
                if ":" in d:
                    item_id, ch = d.split(":", 1)
                    drops.append((item_id.strip(), parse_float(ch, 0.5)))
                else:
                    drops.append((d, 0.5))

            abilities: list[dict[str, Any]] = []
            for ab in parse_list(data.get("abilities")):
                parts = [p.strip() for p in ab.split("|")]
                abilities.append({
                    "name": parts[0],
                    "power": parse_float(parts[1], 1.25) if len(parts) > 1 else 1.25,
                    "effect": parts[2].lower() if len(parts) > 2 else "none",
                    "chance": parse_float(parts[3], 0.35) if len(parts) > 3 else 0.35,
                })

            enemies[bid] = Enemy(
                id=bid,
                name=str(data.get("name", bid)),
                level=parse_int(data.get("level"), 1),
                hp=parse_int(data.get("hp"), 35),
                attack=parse_int(data.get("attack"), 8),
                defense=parse_int(data.get("defense"), 3),
                magic=parse_int(data.get("magic"), 4),
                xp=parse_int(data.get("xp"), 20),
                gold=parse_int(data.get("gold"), 12),
                is_boss=parse_bool(data.get("is_boss"), False),
                is_duel=parse_bool(data.get("is_duel"), False),
                weakness=str(data.get("weakness", "none")).lower(),
                taunt=str(data.get("taunt", "")),
                defeat_text=str(data.get("defeat_text", "")),
                drops=drops,
                abilities=abilities,
                flag_on_win=str(data.get("flag_on_win", "")).strip(),
            )
        elif btype == "NPC":
            teaches: list[tuple[str, int]] = []
            for entry in parse_list(data.get("teaches")):
                if ":" in entry:
                    sid, cost = entry.split(":", 1)
                    teaches.append((sid.strip(), parse_int(cost, 40)))
                else:
                    teaches.append((entry, 40))

            raw_dialogues = data.get("dialogues", [])
            if isinstance(raw_dialogues, str):
                dialogues = [raw_dialogues] if raw_dialogues else []
            else:
                dialogues = [str(d) for d in raw_dialogues]

            npcs[bid] = NPC(
                id=bid,
                name=str(data.get("name", bid)),
                role=str(data.get("role", "villager")).lower(),
                greeting=str(data.get("greeting", "")),
                dialogues=dialogues,
                shop_items=parse_list(data.get("shop_items")),
                can_upgrade=parse_bool(data.get("can_upgrade"), False),
                teaches=teaches,
                duel_enemy=str(data.get("duel_enemy", "")).strip(),
                gift_item=str(data.get("gift_item", "")).strip(),
                gift_gold=parse_int(data.get("gift_gold"), 0),
                gift_flag=str(data.get("gift_flag", "")).strip(),
                required_flag=str(data.get("required_flag", "")).strip(),
            )
        elif btype == "DOOR":
            doors[bid] = Door(
                id=bid,
                name=str(data.get("name", bid)),
                description=str(data.get("description", "")),
                target_location=str(data.get("target_location", "")).strip(),
                locked=parse_bool(data.get("locked"), True),
                key_item=str(data.get("key_item", "")).strip(),
                required_level=parse_int(data.get("required_level"), 1),
                required_flag=str(data.get("required_flag", "")).strip(),
                unlock_text=str(data.get("unlock_text", "The door swings open.")),
                flag_set=str(data.get("flag_set", "")).strip(),
            )
        elif btype == "CHEST":
            chests[bid] = Chest(
                id=bid,
                name=str(data.get("name", bid)),
                description=str(data.get("description", "")),
                locked=parse_bool(data.get("locked"), False),
                key_item=str(data.get("key_item", "")).strip(),
                required_level=parse_int(data.get("required_level"), 1),
                gold=parse_int(data.get("gold"), 0),
                items=parse_list(data.get("items")),
                unlock_text=str(data.get("unlock_text", "You open the chest and claim its contents!")),
                flag_set=str(data.get("flag_set", "")).strip(),
            )
        elif btype == "EVENT":
            raw_choices = data.get("choices", [])
            if isinstance(raw_choices, str):
                raw_choices = [raw_choices] if raw_choices else []
            choices = [_parse_choice_line(c) for c in raw_choices]
            events[bid] = GameEvent(
                id=bid,
                name=str(data.get("name", bid)),
                description=str(data.get("description", "")),
                trigger=str(data.get("trigger", "enter")).lower(),
                min_level=parse_int(data.get("min_level"), 1),
                max_level=parse_int(data.get("max_level"), 99),
                once=parse_bool(data.get("once"), True),
                chance=parse_float(data.get("chance"), 1.0),
                required_flag=str(data.get("required_flag", "")).strip(),
                forbidden_flag=str(data.get("forbidden_flag", "")).strip(),
                combat_enemy=str(data.get("combat_enemy", "")).strip(),
                reward_xp=parse_int(data.get("reward_xp"), 0),
                reward_gold=parse_int(data.get("reward_gold"), 0),
                reward_items=parse_list(data.get("reward_items")),
                set_flag=str(data.get("set_flag", "")).strip(),
                choices=choices,
            )
        elif btype == "LOCATION":
            exits: dict[str, str] = {}
            raw_exits = data.get("exits", [])
            if isinstance(raw_exits, str):
                raw_exits = parse_list(raw_exits)
            for ex in raw_exits:
                if "->" in ex:
                    d, loc = [x.strip() for x in ex.split("->", 1)]
                    exits[d] = loc
                elif ":" in ex:
                    d, loc = [x.strip() for x in ex.split(":", 1)]
                    exits[d] = loc

            ch_exits: list[ChapterExit] = []
            raw_ch = data.get("chapter_exits", [])
            if isinstance(raw_ch, str):
                raw_ch = [raw_ch] if raw_ch else []
            for cx in raw_ch:
                ch_exits.append(_parse_chapter_exit(cx))

            loc_enemies: list[tuple[str, int]] = []
            for en in parse_list(data.get("enemies")):
                if ":" in en:
                    eid, wt = en.split(":", 1)
                    loc_enemies.append((eid.strip(), parse_int(wt, 1)))
                else:
                    loc_enemies.append((en, 1))

            locations[bid] = Location(
                id=bid,
                name=str(data.get("name", bid)),
                description=str(data.get("description", "")),
                rest_allowed=parse_bool(data.get("rest_allowed"), False),
                exits=exits,
                chapter_exits=ch_exits,
                npcs=parse_list(data.get("npcs")),
                enemies=loc_enemies,
                encounter_chance=parse_float(data.get("encounter_chance"), 0.0),
                doors=parse_list(data.get("doors")),
                chests=parse_list(data.get("chests")),
                events=parse_list(data.get("events")),
            )

    start_loc = str(meta.get("start_location", "")).strip()
    if not start_loc or start_loc not in locations:
        raise ChapterParseError(
            f"{path.name}: start_location '{start_loc}' is missing or undefined in locations."
        )

    return Chapter(
        filename=path.name,
        id=str(meta.get("id", path.stem)).strip(),
        title=str(meta.get("title", path.stem)),
        subtitle=str(meta.get("subtitle", "")),
        recommended_level=parse_int(meta.get("recommended_level"), 1),
        start_location=start_loc,
        intro=str(meta.get("intro", "")),
        starter_gold=parse_int(meta.get("starter_gold"), 50),
        starter_items=parse_list(meta.get("starter_items")),
        starter_skills=parse_list(meta.get("starter_skills")),
        items=items,
        skills=skills,
        enemies=enemies,
        npcs=npcs,
        doors=doors,
        chests=chests,
        events=events,
        locations=locations,
    )


# ---------------------------------------------------------------------------
# Player State (Rikito) & Progression
# ---------------------------------------------------------------------------

def xp_required_for_level(level: int) -> int:
    return 50 + (level - 1) * 35 + ((level - 1) ** 2) * 5


class Player:
    """Represents Rikito and all persistent RPG state."""

    def __init__(self) -> None:
        self.name: str = "Rikito"
        self.level: int = 1
        self.xp: int = 0
        self.base_max_hp: int = 100
        self.base_max_mp: int = 40
        self.hp: int = 100
        self.mp: int = 40
        self.base_attack: int = 12
        self.base_defense: int = 6
        self.base_magic: int = 10
        self.gold: int = 60

        self.inventory: list[dict[str, Any]] = []
        self.equipped: dict[str, dict[str, Any] | None] = {
            "weapon": None,
            "armor": None,
            "accessory": None,
        }
        self.skills: dict[str, dict[str, Any]] = {}

        self.current_chapter: str = ""
        self.current_location: str = ""
        self.unlocked_doors: dict[str, list[str]] = {}
        self.looted_chests: dict[str, list[str]] = {}
        self.completed_events: dict[str, list[str]] = {}
        self.flags: list[str] = []
        self.chosen_paths: list[str] = []
        self.defeated_bosses: list[str] = []

    @property
    def xp_to_next(self) -> int:
        return xp_required_for_level(self.level)

    def _gear_item_stat(self, item: dict[str, Any] | None, stat: str) -> int:
        if not item:
            return 0
        base = int(item.get(stat, 0))
        upg = int(item.get("upgrade_level", 0))
        itype = item.get("type", "")
        if upg > 0:
            if stat == "attack" and itype == "weapon":
                return base + upg * 3
            if stat == "magic" and (itype == "weapon" or itype == "accessory") and base > 0:
                return base + upg * 2
            if stat == "defense" and itype == "armor":
                return base + upg * 2
            if stat in ("attack", "defense", "magic") and itype == "accessory" and base > 0:
                return base + upg
        return base

    def gear_bonus(self, stat: str) -> int:
        return sum(self._gear_item_stat(eq, stat) for eq in self.equipped.values())

    @property
    def max_hp(self) -> int:
        return self.base_max_hp + self.gear_bonus("max_hp_bonus")

    @property
    def max_mp(self) -> int:
        return self.base_max_mp + self.gear_bonus("max_mp_bonus")

    @property
    def attack(self) -> int:
        return self.base_attack + self.gear_bonus("attack")

    @property
    def defense(self) -> int:
        return self.base_defense + self.gear_bonus("defense")

    @property
    def magic(self) -> int:
        return self.base_magic + self.gear_bonus("magic")

    def clamp_vitals(self) -> None:
        self.hp = max(0, min(self.hp, self.max_hp))
        self.mp = max(0, min(self.mp, self.max_mp))

    def has_flag(self, flag: str) -> bool:
        return not flag or flag in self.flags

    def add_flag(self, flag: str) -> None:
        if flag and flag not in self.flags:
            self.flags.append(flag)

    def add_item(self, item_template: dict[str, Any], qty: int = 1) -> None:
        upg = int(item_template.get("upgrade_level", 0))
        stackable = item_template.get("type") in {"consumable", "key", "material", "scroll"}
        if stackable:
            for entry in self.inventory:
                if entry["id"] == item_template["id"] and entry.get("upgrade_level", 0) == upg:
                    entry["quantity"] = entry.get("quantity", 1) + qty
                    return
            copy_item = copy.deepcopy(item_template)
            copy_item["quantity"] = qty
            self.inventory.append(copy_item)
        else:
            for _ in range(qty):
                copy_item = copy.deepcopy(item_template)
                copy_item["quantity"] = 1
                self.inventory.append(copy_item)

    def has_item(self, item_id: str) -> bool:
        return any(it["id"] == item_id for it in self.inventory)

    def consume_item(self, index: int, qty: int = 1) -> dict[str, Any]:
        entry = self.inventory[index]
        cur = entry.get("quantity", 1)
        if cur > qty:
            entry["quantity"] = cur - qty
            return entry
        return self.inventory.pop(index)

    def learn_skill(self, skill_data: dict[str, Any]) -> bool:
        sid = skill_data["id"]
        if sid in self.skills:
            return False
        self.skills[sid] = copy.deepcopy(skill_data)
        return True

    def gain_xp(self, amount: int, chapter: Chapter | None = None) -> list[int]:
        """Add XP, handle multi-level ups, and return list of newly reached levels."""
        if amount <= 0:
            return []
        self.xp += amount
        leveled: list[int] = []
        while self.xp >= self.xp_to_next:
            self.xp -= self.xp_to_next
            self.level += 1
            self.base_max_hp += 18
            self.base_max_mp += 8
            self.base_attack += 3
            self.base_defense += 2
            self.base_magic += 3
            self.hp = self.max_hp
            self.mp = self.max_mp
            leveled.append(self.level)
            if chapter:
                for sk in chapter.skills.values():
                    if sk.get("auto_learn") and sk.get("unlock_level", 0) <= self.level:
                        self.learn_skill(sk)
        return leveled

    def scale_to_level(self, target_level: int) -> None:
        """Scale fresh Rikito up when launching a mid/late chapter directly."""
        while self.level < target_level:
            self.level += 1
            self.base_max_hp += 18
            self.base_max_mp += 8
            self.base_attack += 3
            self.base_defense += 2
            self.base_magic += 3
        self.hp = self.max_hp
        self.mp = self.max_mp

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "level": self.level,
            "xp": self.xp,
            "base_max_hp": self.base_max_hp,
            "base_max_mp": self.base_max_mp,
            "hp": self.hp,
            "mp": self.mp,
            "base_attack": self.base_attack,
            "base_defense": self.base_defense,
            "base_magic": self.base_magic,
            "gold": self.gold,
            "inventory": self.inventory,
            "equipped": self.equipped,
            "skills": self.skills,
            "current_chapter": self.current_chapter,
            "current_location": self.current_location,
            "unlocked_doors": self.unlocked_doors,
            "looted_chests": self.looted_chests,
            "completed_events": self.completed_events,
            "flags": self.flags,
            "chosen_paths": self.chosen_paths,
            "defeated_bosses": self.defeated_bosses,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Player":
        p = cls()
        p.name = str(data.get("name", "Rikito"))
        p.level = int(data.get("level", 1))
        p.xp = int(data.get("xp", 0))
        p.base_max_hp = int(data.get("base_max_hp", 100))
        p.base_max_mp = int(data.get("base_max_mp", 40))
        p.hp = int(data.get("hp", p.base_max_hp))
        p.mp = int(data.get("mp", p.base_max_mp))
        p.base_attack = int(data.get("base_attack", 12))
        p.base_defense = int(data.get("base_defense", 6))
        p.base_magic = int(data.get("base_magic", 10))
        p.gold = int(data.get("gold", 50))
        p.inventory = list(data.get("inventory", []))
        eq = data.get("equipped", {})
        p.equipped = {
            "weapon": eq.get("weapon"),
            "armor": eq.get("armor"),
            "accessory": eq.get("accessory"),
        }
        p.skills = dict(data.get("skills", {}))
        p.current_chapter = str(data.get("current_chapter", ""))
        p.current_location = str(data.get("current_location", ""))
        p.unlocked_doors = dict(data.get("unlocked_doors", {}))
        p.looted_chests = dict(data.get("looted_chests", {}))
        p.completed_events = dict(data.get("completed_events", {}))
        p.flags = list(data.get("flags", []))
        p.chosen_paths = list(data.get("chosen_paths", []))
        p.defeated_bosses = list(data.get("defeated_bosses", []))
        p.clamp_vitals()
        return p


# ---------------------------------------------------------------------------
# Built-in Fallback Core Skills (ensures Rikito always has basic abilities)
# ---------------------------------------------------------------------------

DEFAULT_SKILLS: dict[str, dict[str, Any]] = {
    "focused_strike": {
        "id": "focused_strike",
        "name": "Focused Strike",
        "kind": "skill",
        "element": "physical",
        "description": "A disciplined blade strike that deals extra damage.",
        "mp_cost": 0,
        "power": 1.45,
        "bonus_damage": 4,
        "target": "enemy",
        "effect": "none",
        "effect_chance": 1.0,
        "effect_duration": 0,
        "heal_amount": 0,
        "cooldown": 2,
        "unlock_level": 1,
        "auto_learn": True,
    },
    "first_aid_spark": {
        "id": "first_aid_spark",
        "name": "Warmth Mend",
        "kind": "magic",
        "element": "holy",
        "description": "Channel soothing magic to restore Rikito's HP.",
        "mp_cost": 10,
        "power": 1.2,
        "bonus_damage": 18,
        "target": "self",
        "effect": "heal",
        "effect_chance": 1.0,
        "effect_duration": 0,
        "heal_amount": 22,
        "cooldown": 0,
        "unlock_level": 1,
        "auto_learn": True,
    },
}


# ---------------------------------------------------------------------------
# RPGmaster Game Engine
# ---------------------------------------------------------------------------

class RPGMasterEngine:
    """Main interactive loop, command parser, commerce, exploration, and combat."""

    def __init__(self, workdir: Path) -> None:
        self.workdir = workdir
        self.player = Player()
        self.chapter: Chapter | None = None
        self.running = True
        self.last_saved_snapshot = ""

    def resolve_chapter_path(self, name_or_path: str) -> Path:
        p = Path(name_or_path)
        if p.exists():
            return p
        in_work = self.workdir / name_or_path
        if in_work.exists():
            return in_work
        in_base = BASE_DIR / name_or_path
        if in_base.exists():
            return in_base
        if not name_or_path.lower().endswith(".txt"):
            return self.resolve_chapter_path(f"{name_or_path}.txt")
        return in_work

    def discover_chapters(self) -> list[Path]:
        seen: set[Path] = set()
        found: list[Path] = []
        for folder in (self.workdir, BASE_DIR):
            if not folder.exists():
                continue
            for p in sorted(folder.glob("*.txt")):
                rp = p.resolve()
                if rp not in seen and is_chapter_file(p):
                    seen.add(rp)
                    found.append(p)
        return found

    def load_chapter(self, path: Path, init_fresh_player: bool = False) -> None:
        chap = parse_chapter(path)
        self.chapter = chap
        self.player.current_chapter = chap.filename

        if init_fresh_player:
            self.player = Player()
            self.player.current_chapter = chap.filename
            self.player.current_location = chap.start_location
            self.player.gold = chap.starter_gold
            if chap.recommended_level > 1:
                self.player.scale_to_level(chap.recommended_level)
            for sid, sk in DEFAULT_SKILLS.items():
                self.player.learn_skill(sk)
            for sk in chap.skills.values():
                if sk.get("auto_learn") and sk.get("unlock_level", 0) <= self.player.level:
                    self.player.learn_skill(sk)
            for sid in chap.starter_skills:
                if sid in chap.skills:
                    self.player.learn_skill(chap.skills[sid])
            for iid in chap.starter_items:
                if iid in chap.items:
                    item_def = chap.items[iid]
                    itype = item_def.get("type")
                    if itype in ("weapon", "armor", "accessory") and self.player.equipped.get(itype) is None:
                        eq = copy.deepcopy(item_def)
                        eq["quantity"] = 1
                        self.player.equipped[itype] = eq
                    else:
                        self.player.add_item(item_def, 1)
            self.player.clamp_vitals()
        else:
            if self.player.current_location not in chap.locations:
                self.player.current_location = chap.start_location
            for sk in chap.skills.values():
                if sk.get("auto_learn") and sk.get("unlock_level", 0) <= self.player.level:
                    self.player.learn_skill(sk)

        self._show_chapter_banner()

    def _show_chapter_banner(self) -> None:
        assert self.chapter is not None
        print()
        print(ctext("=" * 72, Color.BRIGHT_CYAN))
        print(ctext(f"  {self.chapter.title}", Color.BOLD, Color.BRIGHT_YELLOW))
        if self.chapter.subtitle:
            print(ctext(f"  {self.chapter.subtitle}", Color.CYAN))
        print(ctext("=" * 72, Color.BRIGHT_CYAN))
        if self.chapter.intro:
            print()
            wrap_print(self.chapter.intro)
        print()

    @property
    def loc(self) -> Location:
        assert self.chapter is not None
        return self.chapter.locations[self.player.current_location]

    def is_door_unlocked(self, door_id: str) -> bool:
        assert self.chapter is not None
        door = self.chapter.doors.get(door_id)
        if not door:
            return False
        if not door.locked:
            return True
        return door_id in self.player.unlocked_doors.get(self.chapter.id, [])

    def mark_door_unlocked(self, door_id: str) -> None:
        assert self.chapter is not None
        arr = self.player.unlocked_doors.setdefault(self.chapter.id, [])
        if door_id not in arr:
            arr.append(door_id)

    def is_chest_looted(self, chest_id: str) -> bool:
        assert self.chapter is not None
        return chest_id in self.player.looted_chests.get(self.chapter.id, [])

    def mark_chest_looted(self, chest_id: str) -> None:
        assert self.chapter is not None
        arr = self.player.looted_chests.setdefault(self.chapter.id, [])
        if chest_id not in arr:
            arr.append(chest_id)

    def is_event_done(self, event_id: str) -> bool:
        assert self.chapter is not None
        return event_id in self.player.completed_events.get(self.chapter.id, [])

    def mark_event_done(self, event_id: str) -> None:
        assert self.chapter is not None
        arr = self.player.completed_events.setdefault(self.chapter.id, [])
        if event_id not in arr:
            arr.append(event_id)

    def _item_display_name(self, item: dict[str, Any]) -> str:
        upg = int(item.get("upgrade_level", 0))
        suffix = f" +{upg}" if upg > 0 else ""
        return f"{item['name']}{suffix}"

    def _award_loot(self, xp: int = 0, gold: int = 0, item_ids: list[str] | None = None) -> None:
        assert self.chapter is not None
        if gold > 0:
            self.player.gold += gold
            print(ctext(f"  + {gold} Gold", Color.BRIGHT_YELLOW))
        for raw_id in (item_ids or []):
            qty = 1
            iid = raw_id
            if ":" in raw_id:
                iid, qstr = raw_id.split(":", 1)
                qty = parse_int(qstr, 1)
            item_def = self.chapter.items.get(iid.strip())
            if item_def:
                self.player.add_item(item_def, qty)
                print(ctext(f"  + Acquired: {item_def['name']} x{qty}", Color.BRIGHT_GREEN))
        if xp > 0:
            print(ctext(f"  + {xp} XP", Color.CYAN))
            leveled = self.player.gain_xp(xp, self.chapter)
            for lvl in leveled:
                print()
                print(ctext(f"*** LEVEL UP! Rikito reached Level {lvl}! ***", Color.BOLD, Color.BRIGHT_YELLOW))
                print(
                    f"    HP: {self.player.max_hp} | MP: {self.player.max_mp} | "
                    f"ATK: {self.player.attack} | DEF: {self.player.defense} | MAG: {self.player.magic}"
                )

    def _prompt_choice(self, options: list[str], prompt_label: str = "Choose an option") -> int | None:
        if not options:
            return None
        for idx, opt in enumerate(options, 1):
            print(f"  {ctext(str(idx), Color.BRIGHT_CYAN)}. {opt}")
        while True:
            ans = input(ctext(f"{prompt_label} (number or 'cancel'): ", Color.DIM)).strip().lower()
            if ans in {"", "c", "cancel", "back", "n", "no"}:
                return None
            if ans.isdigit():
                num = int(ans)
                if 1 <= num <= len(options):
                    return num - 1
            print(ctext("Invalid selection. Enter a number or 'cancel'.", Color.RED))

    # -----------------------------------------------------------------------
    # Startup Menu
    # -----------------------------------------------------------------------

    def startup_menu(self) -> bool:
        """Let player choose a chapter .txt or load rikito_save.json."""
        chapters = self.discover_chapters()
        save_path = self.workdir / SAVE_FILE_DEFAULT

        print(ctext("=" * 72, Color.BRIGHT_CYAN))
        print(ctext("        RPGMASTER - CHRONICLES OF RIKITO", Color.BOLD, Color.BRIGHT_YELLOW))
        print(ctext("=" * 72, Color.BRIGHT_CYAN))
        print()

        if save_path.exists():
            try:
                sdata = json.loads(save_path.read_text(encoding="utf-8"))
                print(
                    ctext("[L] Load Saved Game: ", Color.BRIGHT_GREEN)
                    + f"Rikito Lv.{sdata.get('level', 1)} | {sdata.get('current_chapter')} "
                    + f"({sdata.get('current_location')}) | {sdata.get('gold', 0)}g"
                )
                print()
            except (OSError, json.JSONDecodeError):
                pass

        if not chapters:
            print(ctext("No chapter .txt files found in this folder.", Color.RED))
            return False

        print(ctext("Available Chapters:", Color.BOLD))
        for idx, cp in enumerate(chapters, 1):
            try:
                meta = parse_chapter(cp)
                print(
                    f"  {ctext(str(idx), Color.BRIGHT_CYAN)}. {cp.name} "
                    f"- {ctext(meta.title, Color.YELLOW)} "
                    f"(Rec. Lv {meta.recommended_level})"
                )
            except ChapterParseError as exc:
                print(f"  {idx}. {cp.name} [Parse Error: {exc}]")

        print()
        while True:
            choice = input(ctext("Select chapter number, 'L' to load save, or 'Q' to quit: ", Color.BRIGHT_CYAN)).strip()
            low = choice.lower()
            if low in {"q", "quit", "exit"}:
                return False
            if low in {"l", "load"} and save_path.exists():
                if self.load_game(save_path):
                    return True
            if choice.isdigit():
                num = int(choice)
                if 1 <= num <= len(chapters):
                    self.load_chapter(chapters[num - 1], init_fresh_player=True)
                    return True
            print(ctext("Please enter a valid chapter number, 'L', or 'Q'.", Color.RED))

    # -----------------------------------------------------------------------
    # Events & Exploration Triggers
    # -----------------------------------------------------------------------

    def _event_eligible(self, ev: GameEvent, trigger_filter: str | None = None) -> bool:
        if trigger_filter and ev.trigger != trigger_filter:
            return False
        if ev.once and self.is_event_done(ev.id):
            return False
        if not (ev.min_level <= self.player.level <= ev.max_level):
            return False
        if ev.required_flag and not self.player.has_flag(ev.required_flag):
            return False
        if ev.forbidden_flag and self.player.has_flag(ev.forbidden_flag):
            return False
        return True

    def trigger_location_events(self, trigger_type: str = "enter") -> None:
        assert self.chapter is not None
        for eid in self.loc.events:
            ev = self.chapter.events.get(eid)
            if not ev or not self._event_eligible(ev, trigger_type):
                continue
            if random.random() <= ev.chance:
                self.run_event(ev)
                if not self.running:
                    return
                if trigger_type == "explore":
                    break

    def run_event(self, ev: GameEvent) -> None:
        assert self.chapter is not None
        print()
        print(ctext(f"--- EVENT: {ev.name} ---", Color.BOLD, Color.MAGENTA))
        wrap_print(ev.description)

        if ev.choices:
            print()
            labels = [c.label for c in ev.choices]
            for idx, lbl in enumerate(labels, 1):
                print(f"  {ctext(str(idx), Color.BRIGHT_CYAN)}. {lbl}")
            while True:
                ans = input(ctext("Your choice (number): ", Color.BRIGHT_CYAN)).strip()
                if ans.isdigit() and 1 <= int(ans) <= len(ev.choices):
                    chosen = ev.choices[int(ans) - 1]
                    break
                print(ctext("Please pick a valid choice number.", Color.RED))

            print()
            if chosen.result_text:
                wrap_print(chosen.result_text)
            if chosen.set_flag:
                self.player.add_flag(chosen.set_flag)
            self.player.chosen_paths.append(f"{ev.name}: {chosen.label}")

            if chosen.outcome_type == "combat" and chosen.outcome_value in self.chapter.enemies:
                won = self.run_combat(chosen.outcome_value)
                if won:
                    self._award_loot(chosen.reward_xp, chosen.reward_gold, chosen.reward_items)
            elif chosen.outcome_type == "heal":
                self.player.hp = self.player.max_hp
                self.player.mp = self.player.max_mp
                print(ctext("  Rikito's HP and MP are restored!", Color.BRIGHT_GREEN))
                self._award_loot(chosen.reward_xp, chosen.reward_gold, chosen.reward_items)
            elif chosen.outcome_type == "chapter":
                if chosen.set_flag:
                    self.player.add_flag(chosen.set_flag)
                self._award_loot(chosen.reward_xp, chosen.reward_gold, chosen.reward_items)
                self.mark_event_done(ev.id)
                self.transition_to_chapter(chosen.outcome_value)
                return
            else:
                self._award_loot(chosen.reward_xp, chosen.reward_gold, chosen.reward_items)
        else:
            if ev.combat_enemy and ev.combat_enemy in self.chapter.enemies:
                won = self.run_combat(ev.combat_enemy)
                if not won:
                    return
            if ev.set_flag:
                self.player.add_flag(ev.set_flag)
            self._award_loot(ev.reward_xp, ev.reward_gold, ev.reward_items)

        if ev.once:
            self.mark_event_done(ev.id)

    # -----------------------------------------------------------------------
    # Movement, Look, Doors, Chests
    # -----------------------------------------------------------------------

    def show_location(self) -> None:
        assert self.chapter is not None
        loc = self.loc
        print()
        print(hr("="))
        rest_tag = ctext(" [Safe / Rest]", Color.GREEN) if loc.rest_allowed else ""
        print(ctext(f" {loc.name}", Color.BOLD, Color.BRIGHT_YELLOW) + rest_tag)
        print(hr("-"))
        wrap_print(loc.description)
        print()

        # Exits
        exit_strs: list[str] = []
        for direction, target_id in loc.exits.items():
            tloc = self.chapter.locations.get(target_id)
            tname = tloc.name if tloc else target_id
            exit_strs.append(f"{ctext(direction, Color.BRIGHT_CYAN)} ({tname})")

        # Unlocked doors also serve as exits
        for did in loc.doors:
            door = self.chapter.doors.get(did)
            if not door:
                continue
            if self.is_door_unlocked(did):
                tloc = self.chapter.locations.get(door.target_location)
                tname = tloc.name if tloc else door.target_location
                exit_strs.append(f"{ctext(door.target_location, Color.BRIGHT_GREEN)} ({tname} - open door)")

        if exit_strs:
            print(ctext("Exits: ", Color.BOLD) + ", ".join(exit_strs))

        # Doors
        locked_doors = [self.chapter.doors[d] for d in loc.doors if d in self.chapter.doors and not self.is_door_unlocked(d)]
        if locked_doors:
            print(ctext("Doors: ", Color.BOLD) + ", ".join(f"{d.name} [LOCKED]" for d in locked_doors))

        # Chests
        unlooted = [self.chapter.chests[c] for c in loc.chests if c in self.chapter.chests and not self.is_chest_looted(c)]
        if unlooted:
            print(ctext("Chests: ", Color.BOLD) + ", ".join(c.name for c in unlooted))

        # NPCs
        npcs_here = [self.chapter.npcs[n] for n in loc.npcs if n in self.chapter.npcs]
        if npcs_here:
            npc_desc = []
            for n in npcs_here:
                tags = []
                if n.shop_items:
                    tags.append("Shop")
                if n.can_upgrade:
                    tags.append("Upgrade")
                if n.teaches:
                    tags.append("Trainer")
                if n.duel_enemy:
                    tags.append("Duel")
                tstr = f" [{', '.join(tags)}]" if tags else ""
                npc_desc.append(f"{ctext(n.name, Color.BRIGHT_GREEN)}{tstr}")
            print(ctext("People: ", Color.BOLD) + ", ".join(npc_desc))

        # Enemies
        if loc.enemies:
            enames = [self.chapter.enemies[eid].name for eid, _ in loc.enemies if eid in self.chapter.enemies]
            if enames:
                print(ctext("Hostiles / Hunting: ", Color.BOLD) + ctext(", ".join(enames), Color.RED) + " (type 'attack' or 'explore')")

        # Chapter exits
        if loc.chapter_exits:
            print(ctext("Chapter Paths:", Color.BOLD, Color.MAGENTA))
            for cx in loc.chapter_exits:
                req = []
                if cx.min_level > 1:
                    req.append(f"Lv {cx.min_level}+")
                if cx.required_flag:
                    req.append(f"Flag: {cx.required_flag}")
                req_str = f" ({', '.join(req)})" if req else ""
                desc_str = f" - {cx.description}" if cx.description else ""
                print(f"  -> {ctext(cx.label, Color.MAGENTA)} => {cx.chapter_file}{req_str}{desc_str}")

        print(hr("-"))

    def cmd_look(self, arg: str) -> None:
        assert self.chapter is not None
        if not arg:
            self.show_location()
            return

        q = normalize_token(arg)
        # Inspect NPC
        for nid in self.loc.npcs:
            npc = self.chapter.npcs.get(nid)
            if npc and q in npc.name.lower():
                print(ctext(f"{npc.name} ({npc.role.title()})", Color.BRIGHT_GREEN, Color.BOLD))
                if npc.greeting:
                    wrap_print(npc.greeting)
                return
        # Inspect Door
        for did in self.loc.doors:
            door = self.chapter.doors.get(did)
            if door and (q in door.name.lower() or "door" in q):
                state = "OPEN" if self.is_door_unlocked(did) else "LOCKED"
                print(ctext(f"{door.name} [{state}]", Color.YELLOW, Color.BOLD))
                wrap_print(door.description)
                return
        # Inspect Chest
        for cid in self.loc.chests:
            ch = self.chapter.chests.get(cid)
            if ch and (q in ch.name.lower() or "chest" in q):
                state = "LOOTED" if self.is_chest_looted(cid) else ("LOCKED" if ch.locked else "CLOSED")
                print(ctext(f"{ch.name} [{state}]", Color.YELLOW, Color.BOLD))
                wrap_print(ch.description)
                return
        # Inspect Inventory Item
        for item in self.player.inventory:
            if q in item["name"].lower():
                print(ctext(self._item_display_name(item), Color.BRIGHT_CYAN, Color.BOLD))
                wrap_print(item.get("description", "No description."))
                return
        # Inspect Enemy
        for eid, _ in self.loc.enemies:
            en = self.chapter.enemies.get(eid)
            if en and q in en.name.lower():
                print(ctext(f"{en.name} (Lv {en.level})", Color.RED, Color.BOLD))
                print(f"  HP: {en.hp} | ATK: {en.attack} | DEF: {en.defense} | Weakness: {en.weakness}")
                return

        print(ctext(f"You see nothing special matching '{arg}'.", Color.DIM))

    def transition_to_chapter(self, chapter_filename: str, path_label: str = "") -> None:
        target = self.resolve_chapter_path(chapter_filename)
        if not target.exists():
            print(ctext(f"Cannot travel yet: chapter file '{chapter_filename}' was not found in {self.workdir}.", Color.RED))
            return
        if path_label:
            self.player.chosen_paths.append(f"Traveled to {chapter_filename} via {path_label}")
        self.player.current_location = ""
        self.load_chapter(target, init_fresh_player=False)
        self.show_location()
        self.trigger_location_events("enter")

    def cmd_move(self, arg: str) -> None:
        assert self.chapter is not None
        loc = self.loc

        # Build combined navigable options
        local_options: list[tuple[str, str]] = []
        for direction, tid in loc.exits.items():
            local_options.append((direction, tid))
        for did in loc.doors:
            door = self.chapter.doors.get(did)
            if door and self.is_door_unlocked(did):
                local_options.append((door.target_location, door.target_location))

        if not arg:
            opts = []
            actions: list[tuple[str, Any]] = []
            for direction, tid in local_options:
                tname = self.chapter.locations[tid].name if tid in self.chapter.locations else tid
                opts.append(f"{direction} -> {tname}")
                actions.append(("local", tid))
            for cx in loc.chapter_exits:
                opts.append(f"[Chapter] {cx.label} -> {cx.chapter_file}")
                actions.append(("chapter", cx))
            if not opts:
                print("There are no exits from here.")
                return
            idx = self._prompt_choice(opts, "Where do you want to travel")
            if idx is None:
                return
            kind, val = actions[idx]
            if kind == "local":
                self._enter_location(val)
            else:
                self._attempt_chapter_exit(val)
            return

        q = normalize_token(arg)
        # Check chapter exits first if matched
        for cx in loc.chapter_exits:
            if q == normalize_token(cx.label) or q in normalize_token(cx.label) or q in normalize_token(cx.chapter_file):
                self._attempt_chapter_exit(cx)
                return

        # Match direction or target location name
        for direction, tid in local_options:
            tname = self.chapter.locations[tid].name if tid in self.chapter.locations else tid
            if q == normalize_token(direction) or q == normalize_token(tid) or q in normalize_token(tname):
                self._enter_location(tid)
                return

        # Check if blocked by a locked door
        for did in loc.doors:
            door = self.chapter.doors.get(did)
            if door and not self.is_door_unlocked(did):
                tname = self.chapter.locations.get(door.target_location, Location(door.target_location, door.target_location, "")).name
                if q in door.name.lower() or q in door.target_location.lower() or q in tname.lower():
                    print(ctext(f"{door.name} is locked! Try 'open door'.", Color.YELLOW))
                    return

        print(ctext(f"No exit matching '{arg}'. Type 'look' to see available exits.", Color.RED))

    def _attempt_chapter_exit(self, cx: ChapterExit) -> None:
        if self.player.level < cx.min_level:
            print(ctext(f"You need to be Level {cx.min_level} before taking '{cx.label}' (currently Lv {self.player.level}).", Color.YELLOW))
            return
        if cx.required_flag and not self.player.has_flag(cx.required_flag):
            print(ctext(f"Path '{cx.label}' is not unlocked yet (requires: {cx.required_flag}).", Color.YELLOW))
            return
        self.transition_to_chapter(cx.chapter_file, cx.label)

    def _enter_location(self, target_id: str) -> None:
        assert self.chapter is not None
        if target_id not in self.chapter.locations:
            print(ctext(f"Destination '{target_id}' is not defined in this chapter.", Color.RED))
            return
        self.player.current_location = target_id
        self.show_location()

        # Enter events
        self.trigger_location_events("enter")
        if not self.running:
            return

        # Random monster encounter on travel
        if self.loc.enemies and self.loc.encounter_chance > 0:
            if random.random() < self.loc.encounter_chance:
                eid = self._pick_weighted_enemy(self.loc.enemies)
                if eid:
                    print(ctext("\nAmbush! An enemy blocks your path!", Color.RED, Color.BOLD))
                    self.run_combat(eid)

    def _pick_weighted_enemy(self, pool: list[tuple[str, int]]) -> str | None:
        assert self.chapter is not None
        valid = [(eid, wt) for eid, wt in pool if eid in self.chapter.enemies]
        if not valid:
            return None
        ids, weights = zip(*valid)
        return random.choices(ids, weights=weights, k=1)[0]

    def cmd_open_door(self, arg: str) -> None:
        assert self.chapter is not None
        doors = [self.chapter.doors[d] for d in self.loc.doors if d in self.chapter.doors]
        if not doors:
            print("There are no doors here.")
            return

        target: Door | None = None
        if arg:
            q = normalize_token(arg)
            for d in doors:
                if q in d.name.lower() or q == d.id.lower():
                    target = d
                    break
        elif len(doors) == 1:
            target = doors[0]
        else:
            idx = self._prompt_choice([d.name for d in doors], "Which door")
            if idx is None:
                return
            target = doors[idx]

        if not target:
            print(ctext(f"No door matching '{arg}'.", Color.RED))
            return

        if self.is_door_unlocked(target.id):
            print(f"{target.name} is already open. Use 'go {target.target_location}' to step through.")
            return

        if self.player.level < target.required_level:
            print(ctext(f"{target.name} requires Level {target.required_level} to force open.", Color.YELLOW))
            return
        if target.required_flag and not self.player.has_flag(target.required_flag):
            print(ctext(f"{target.name} won't budge yet (missing prerequisite: {target.required_flag}).", Color.YELLOW))
            return
        if target.key_item and not self.player.has_item(target.key_item):
            kname = self.chapter.items.get(target.key_item, {}).get("name", target.key_item)
            print(ctext(f"{target.name} is locked. You need '{kname}'.", Color.YELLOW))
            return

        self.mark_door_unlocked(target.id)
        if target.flag_set:
            self.player.add_flag(target.flag_set)
        print(ctext(target.unlock_text, Color.BRIGHT_GREEN))
        tname = self.chapter.locations.get(target.target_location, Location(target.target_location, target.target_location, "")).name
        print(f"Exit unlocked: '{target.target_location}' ({tname}).")

    def cmd_open_chest(self, arg: str) -> None:
        assert self.chapter is not None
        chests = [self.chapter.chests[c] for c in self.loc.chests if c in self.chapter.chests]
        if not chests:
            print("There are no chests here.")
            return

        target: Chest | None = None
        if arg:
            q = normalize_token(arg)
            for c in chests:
                if q in c.name.lower() or q == c.id.lower():
                    target = c
                    break
        elif len(chests) == 1:
            target = chests[0]
        else:
            idx = self._prompt_choice([c.name for c in chests], "Which chest")
            if idx is None:
                return
            target = chests[idx]

        if not target:
            print(ctext(f"No chest matching '{arg}'.", Color.RED))
            return

        if self.is_chest_looted(target.id):
            print(f"{target.name} is empty—you already looted it.")
            return

        if self.player.level < target.required_level:
            print(ctext(f"A ward seals {target.name} until Level {target.required_level}.", Color.YELLOW))
            return
        if target.locked and target.key_item and not self.player.has_item(target.key_item):
            kname = self.chapter.items.get(target.key_item, {}).get("name", target.key_item)
            print(ctext(f"{target.name} is locked! You need '{kname}'.", Color.YELLOW))
            return

        print(ctext(target.unlock_text, Color.BRIGHT_GREEN))
        self.mark_chest_looted(target.id)
        if target.flag_set:
            self.player.add_flag(target.flag_set)
        self._award_loot(xp=10, gold=target.gold, item_ids=target.items)

    # -----------------------------------------------------------------------
    # Social, Commerce & Upgrades
    # -----------------------------------------------------------------------

    def _pick_local_npc(self, arg: str, filter_fn=None) -> NPC | None:
        assert self.chapter is not None
        npcs = [self.chapter.npcs[n] for n in self.loc.npcs if n in self.chapter.npcs]
        if filter_fn:
            npcs = [n for n in npcs if filter_fn(n)]
        if not npcs:
            return None
        if arg:
            q = normalize_token(arg)
            for n in npcs:
                if q in n.name.lower() or q == n.id.lower():
                    return n
            return None
        if len(npcs) == 1:
            return npcs[0]
        idx = self._prompt_choice([f"{n.name} ({n.role})" for n in npcs], "Select person")
        return npcs[idx] if idx is not None else None

    def cmd_talk(self, arg: str) -> None:
        assert self.chapter is not None
        npc = self._pick_local_npc(arg)
        if not npc:
            print("There is no one here matching that name." if arg else "There is no one here to talk to.")
            return

        print()
        print(ctext(f"[{npc.name}]", Color.BOLD, Color.BRIGHT_GREEN))
        if npc.greeting:
            wrap_print(f'"{npc.greeting}"')

        if npc.dialogues:
            line = random.choice(npc.dialogues)
            wrap_print(f'"{line}"')

        # Gift logic (once via gift_flag)
        if (npc.gift_item or npc.gift_gold > 0) and self.player.has_flag(npc.required_flag):
            gflag = npc.gift_flag or f"gift_{self.chapter.id}_{npc.id}"
            if not self.player.has_flag(gflag):
                self.player.add_flag(gflag)
                print(ctext(f"\n{npc.name} hands you a gift!", Color.BRIGHT_YELLOW))
                items = [npc.gift_item] if npc.gift_item else []
                self._award_loot(gold=npc.gift_gold, item_ids=items)

        hints = []
        if npc.shop_items:
            hints.append("'buy' / 'sell'")
        if npc.can_upgrade:
            hints.append("'upgrade'")
        if npc.teaches:
            hints.append("'train'")
        if npc.duel_enemy:
            hints.append(f"'duel' ({npc.name})")
        if hints:
            print(ctext("Services available: " + ", ".join(hints), Color.DIM))

    def cmd_buy(self, arg: str) -> None:
        assert self.chapter is not None
        merchant = self._pick_local_npc("", lambda n: len(n.shop_items) > 0)
        if not merchant:
            print("There is no shopkeeper here.")
            return

        stock: list[dict[str, Any]] = []
        for iid in merchant.shop_items:
            if iid in self.chapter.items:
                stock.append(self.chapter.items[iid])

        if not stock:
            print(f"{merchant.name} is currently out of stock.")
            return

        print()
        print(ctext(f"--- {merchant.name}'s Shop (Your Gold: {self.player.gold}g) ---", Color.BRIGHT_YELLOW, Color.BOLD))
        for idx, it in enumerate(stock, 1):
            stats = []
            if it["attack"]:
                stats.append(f"+{it['attack']} ATK")
            if it["defense"]:
                stats.append(f"+{it['defense']} DEF")
            if it["magic"]:
                stats.append(f"+{it['magic']} MAG")
            if it["hp_restore"]:
                stats.append(f"+{it['hp_restore']} HP")
            if it["mp_restore"]:
                stats.append(f"+{it['mp_restore']} MP")
            sdesc = f" [{' '.join(stats)}]" if stats else ""
            print(f"  {ctext(str(idx), Color.BRIGHT_CYAN)}. {it['name']} ({it['type']}){sdesc} - {ctext(str(it['price']) + 'g', Color.YELLOW)}")
            if it["description"]:
                print(f"     {ctext(it['description'], Color.DIM)}")

        chosen: dict[str, Any] | None = None
        if arg:
            q = normalize_token(arg)
            if q.isdigit() and 1 <= int(q) <= len(stock):
                chosen = stock[int(q) - 1]
            else:
                for it in stock:
                    if q in it["name"].lower() or q == it["id"].lower():
                        chosen = it
                        break
        else:
            sel = input(ctext("Enter item number/name to buy (or 'cancel'): ", Color.BRIGHT_CYAN)).strip()
            if sel and sel.lower() not in {"c", "cancel"}:
                if sel.isdigit() and 1 <= int(sel) <= len(stock):
                    chosen = stock[int(sel) - 1]
                else:
                    q = normalize_token(sel)
                    for it in stock:
                        if q in it["name"].lower():
                            chosen = it
                            break

        if not chosen:
            return

        if self.player.gold < chosen["price"]:
            print(ctext(f"Not enough gold! Need {chosen['price']}g, you have {self.player.gold}g.", Color.RED))
            return

        self.player.gold -= chosen["price"]
        self.player.add_item(chosen, 1)
        print(ctext(f"Purchased {chosen['name']} for {chosen['price']}g! (Remaining Gold: {self.player.gold}g)", Color.BRIGHT_GREEN))

    def cmd_sell(self, arg: str) -> None:
        merchant = self._pick_local_npc("", lambda n: len(n.shop_items) > 0 or n.can_upgrade)
        if not merchant:
            print("You need to be near a merchant or blacksmith to sell items.")
            return
        if not self.player.inventory:
            print("Your inventory is empty.")
            return

        print()
        print(ctext(f"--- Sell to {merchant.name} (Your Gold: {self.player.gold}g) ---", Color.YELLOW, Color.BOLD))
        for idx, it in enumerate(self.player.inventory, 1):
            qty = it.get("quantity", 1)
            sprice = it.get("sell_price", 5) + it.get("upgrade_level", 0) * 10
            print(f"  {idx}. {self._item_display_name(it)} x{qty} -> {sprice}g each")

        target_idx: int | None = None
        if arg:
            q = normalize_token(arg)
            if q.isdigit() and 1 <= int(q) <= len(self.player.inventory):
                target_idx = int(q) - 1
            else:
                for i, it in enumerate(self.player.inventory):
                    if q in it["name"].lower():
                        target_idx = i
                        break
        else:
            sel = input(ctext("Enter item number/name to sell (or 'cancel'): ", Color.BRIGHT_CYAN)).strip()
            if sel and sel.lower() not in {"c", "cancel"}:
                if sel.isdigit() and 1 <= int(sel) <= len(self.player.inventory):
                    target_idx = int(sel) - 1
                else:
                    q = normalize_token(sel)
                    for i, it in enumerate(self.player.inventory):
                        if q in it["name"].lower():
                            target_idx = i
                            break

        if target_idx is None:
            return

        item = self.player.inventory[target_idx]
        if item.get("type") == "key":
            print(ctext("Better not sell keys—you might need them!", Color.YELLOW))
            return
        sprice = item.get("sell_price", 5) + item.get("upgrade_level", 0) * 10
        name = self._item_display_name(item)
        self.player.consume_item(target_idx, 1)
        self.player.gold += sprice
        print(ctext(f"Sold {name} for {sprice}g! (Gold: {self.player.gold}g)", Color.BRIGHT_GREEN))

    def cmd_upgrade(self, arg: str) -> None:
        smith = self._pick_local_npc("", lambda n: n.can_upgrade)
        if not smith:
            print("There is no blacksmith or upgrade artisan here.")
            return

        # Gather upgradable equipped + inventory gear
        candidates: list[tuple[str, Any, dict[str, Any]]] = []
        for slot in ("weapon", "armor", "accessory"):
            eq = self.player.equipped.get(slot)
            if eq:
                candidates.append((f"Equipped {slot.title()}", ("equipped", slot), eq))
        for idx, it in enumerate(self.player.inventory):
            if it.get("type") in {"weapon", "armor", "accessory"}:
                candidates.append(("Bag", ("inventory", idx), it))

        if not candidates:
            print("You have no weapons, armor, or accessories to upgrade.")
            return

        print()
        print(ctext(f"--- {smith.name}'s Forge & Upgrades (Gold: {self.player.gold}g) ---", Color.BRIGHT_CYAN, Color.BOLD))
        for i, (where, _, it) in enumerate(candidates, 1):
            upg = int(it.get("upgrade_level", 0))
            max_u = int(it.get("max_upgrade", 5))
            cost = int(it.get("upgrade_cost", 30)) * (upg + 1)
            status = "MAX" if upg >= max_u else f"{cost}g"
            print(f"  {i}. [{where}] {self._item_display_name(it)} (Lv {upg}/{max_u}) -> Next: {status}")

        chosen_idx: int | None = None
        if arg:
            q = normalize_token(arg)
            if q.isdigit() and 1 <= int(q) <= len(candidates):
                chosen_idx = int(q) - 1
            else:
                for i, (_, _, it) in enumerate(candidates):
                    if q in it["name"].lower():
                        chosen_idx = i
                        break
        else:
            sel = input(ctext("Choose gear number/name to upgrade (or 'cancel'): ", Color.BRIGHT_CYAN)).strip()
            if sel and sel.lower() not in {"c", "cancel"}:
                if sel.isdigit() and 1 <= int(sel) <= len(candidates):
                    chosen_idx = int(sel) - 1
                else:
                    q = normalize_token(sel)
                    for i, (_, _, it) in enumerate(candidates):
                        if q in it["name"].lower():
                            chosen_idx = i
                            break

        if chosen_idx is None:
            return

        _, _, item = candidates[chosen_idx]
        upg = int(item.get("upgrade_level", 0))
        max_u = int(item.get("max_upgrade", 5))
        if upg >= max_u:
            print(ctext(f"{self._item_display_name(item)} is already at max upgrade level!", Color.YELLOW))
            return

        cost = int(item.get("upgrade_cost", 30)) * (upg + 1)
        if self.player.gold < cost:
            print(ctext(f"Need {cost}g to upgrade, but you only have {self.player.gold}g.", Color.RED))
            return

        self.player.gold -= cost
        item["upgrade_level"] = upg + 1
        print(ctext(f"CLANG! {smith.name} tempers your gear into {self._item_display_name(item)}!", Color.BRIGHT_GREEN))

    def cmd_train(self, arg: str) -> None:
        assert self.chapter is not None
        trainer = self._pick_local_npc("", lambda n: len(n.teaches) > 0)
        if not trainer:
            print("There is no trainer here.")
            return

        offerings: list[tuple[dict[str, Any], int]] = []
        for sid, cost in trainer.teaches:
            sk = self.chapter.skills.get(sid)
            if sk:
                offerings.append((sk, cost))

        if not offerings:
            print(f"{trainer.name} has nothing left to teach right now.")
            return

        print()
        print(ctext(f"--- {trainer.name}'s Training (Gold: {self.player.gold}g) ---", Color.BRIGHT_MAGENTA, Color.BOLD))
        for i, (sk, cost) in enumerate(offerings, 1):
            known = ctext(" [LEARNED]", Color.GREEN) if sk["id"] in self.player.skills else f" - {cost}g"
            print(f"  {i}. {sk['name']} ({sk['kind'].upper()}, MP {sk['mp_cost']}){known}")
            print(f"     {ctext(sk['description'], Color.DIM)}")

        sel = arg or input(ctext("Enter number/name to learn (or 'cancel'): ", Color.BRIGHT_CYAN)).strip()
        if not sel or sel.lower() in {"c", "cancel"}:
            return

        chosen: tuple[dict[str, Any], int] | None = None
        if sel.isdigit() and 1 <= int(sel) <= len(offerings):
            chosen = offerings[int(sel) - 1]
        else:
            q = normalize_token(sel)
            for sk, cost in offerings:
                if q in sk["name"].lower():
                    chosen = (sk, cost)
                    break

        if not chosen:
            return
        sk, cost = chosen
        if sk["id"] in self.player.skills:
            print("You already know that technique!")
            return
        if self.player.gold < cost:
            print(ctext(f"Need {cost}g, you have {self.player.gold}g.", Color.RED))
            return

        self.player.gold -= cost
        self.player.learn_skill(sk)
        print(ctext(f"Rikito learned {sk['name']}!", Color.BRIGHT_GREEN))

    # -----------------------------------------------------------------------
    # Gear, Skills, Magic, Healing, Resting, Utility
    # -----------------------------------------------------------------------

    def cmd_weapons(self, arg: str) -> None:
        """View or equip weapons (and supports 'equip' for any gear)."""
        self._handle_equip(arg, weapon_only=True)

    def cmd_equip(self, arg: str) -> None:
        self._handle_equip(arg, weapon_only=False)

    def _handle_equip(self, arg: str, weapon_only: bool = False) -> None:
        allowed = {"weapon"} if weapon_only else {"weapon", "armor", "accessory"}
        gear = [(i, it) for i, it in enumerate(self.player.inventory) if it.get("type") in allowed]

        if not arg:
            print()
            label = "Weapons" if weapon_only else "Equipment"
            print(ctext(f"--- Equipped {label} ---", Color.BRIGHT_CYAN, Color.BOLD))
            slots = ("weapon",) if weapon_only else ("weapon", "armor", "accessory")
            for sl in slots:
                eq = self.player.equipped.get(sl)
                eq_name = self._item_display_name(eq) if eq else "None"
                print(f"  {sl.title()}: {ctext(eq_name, Color.BRIGHT_YELLOW)}")
            if not gear:
                print(ctext("  (No other gear in bag.)", Color.DIM))
                return
            print(ctext("\nIn Bag:", Color.BOLD))
            for n, (_, it) in enumerate(gear, 1):
                print(
                    f"  {n}. {self._item_display_name(it)} ({it['type']}) "
                    f"[ATK+{self.player._gear_item_stat(it, 'attack')} "
                    f"DEF+{self.player._gear_item_stat(it, 'defense')} "
                    f"MAG+{self.player._gear_item_stat(it, 'magic')}]"
                )
            sel = input(ctext("Equip number/name (or Enter to close): ", Color.DIM)).strip()
            if not sel:
                return
            arg = sel

        q = normalize_token(arg)
        chosen_inv_idx: int | None = None
        if q.isdigit() and 1 <= int(q) <= len(gear):
            chosen_inv_idx = gear[int(q) - 1][0]
        else:
            for inv_i, it in gear:
                if q in it["name"].lower() or q == it["id"].lower():
                    chosen_inv_idx = inv_i
                    break

        if chosen_inv_idx is None:
            print(ctext(f"No matching gear '{arg}' in inventory.", Color.RED))
            return

        new_item = self.player.inventory.pop(chosen_inv_idx)
        slot = new_item["type"]
        old_item = self.player.equipped.get(slot)
        if old_item:
            self.player.inventory.append(old_item)
        self.player.equipped[slot] = new_item
        self.player.clamp_vitals()
        print(ctext(f"Equipped {self._item_display_name(new_item)} in {slot} slot!", Color.BRIGHT_GREEN))

    def cmd_skills(self, arg: str = "") -> None:
        skills = [s for s in self.player.skills.values() if s.get("kind") == "skill"]
        print()
        print(ctext("--- Rikito's Martial Skills ---", Color.BRIGHT_CYAN, Color.BOLD))
        if not skills:
            print("  No martial skills learned yet.")
            return
        for s in skills:
            cd = f" | CD: {s['cooldown']}t" if s.get("cooldown") else ""
            eff = f" | Effect: {s['effect']}" if s.get("effect", "none") != "none" else ""
            print(f"  * {ctext(s['name'], Color.BRIGHT_YELLOW)} (Power x{s['power']}{cd}{eff})")
            print(f"    {ctext(s['description'], Color.DIM)}")
        if arg:
            print(ctext("Tip: Martial skills can be used during combat with 'skill <name>'.", Color.DIM))

    def cmd_magic(self, arg: str = "") -> None:
        spells = [s for s in self.player.skills.values() if s.get("kind") == "magic"]
        if arg:
            q = normalize_token(arg)
            match = next((s for s in spells if q in s["name"].lower() or q == s["id"].lower()), None)
            if match:
                if match.get("target") == "self" and match.get("effect") == "heal":
                    self._cast_out_of_combat_heal(match)
                    return
                print(ctext(f"{match['name']} can be cast in combat!", Color.CYAN))
                return

        print()
        print(ctext(f"--- Rikito's Magic Spells (MP: {self.player.mp}/{self.player.max_mp}) ---", Color.MAGENTA, Color.BOLD))
        if not spells:
            print("  No spells learned yet.")
            return
        for s in spells:
            eff = f" | {s['effect']}" if s.get("effect", "none") != "none" else ""
            print(f"  * {ctext(s['name'], Color.BRIGHT_CYAN)} (MP: {s['mp_cost']} | Element: {s['element']}{eff})")
            print(f"    {ctext(s['description'], Color.DIM)}")

    def _cast_out_of_combat_heal(self, spell: dict[str, Any]) -> bool:
        cost = int(spell.get("mp_cost", 0))
        if self.player.mp < cost:
            print(ctext(f"Not enough MP to cast {spell['name']} (need {cost} MP).", Color.RED))
            return False
        self.player.mp -= cost
        amt = int(spell.get("heal_amount", 20)) + int(self.player.magic * 1.1)
        old_hp = self.player.hp
        self.player.hp = min(self.player.max_hp, self.player.hp + amt)
        print(ctext(f"Rikito casts {spell['name']} and recovers {self.player.hp - old_hp} HP!", Color.BRIGHT_GREEN))
        return True

    def cmd_heal(self, arg: str = "") -> None:
        healing_items = [
            (i, it)
            for i, it in enumerate(self.player.inventory)
            if it.get("type") == "consumable" and (it.get("hp_restore", 0) > 0 or it.get("mp_restore", 0) > 0)
        ]
        heal_spells = [
            s for s in self.player.skills.values()
            if s.get("kind") == "magic" and s.get("effect") == "heal"
        ]

        if arg:
            q = normalize_token(arg)
            for idx, it in healing_items:
                if q in it["name"].lower():
                    self._use_consumable(idx)
                    return
            for sp in heal_spells:
                if q in sp["name"].lower():
                    self._cast_out_of_combat_heal(sp)
                    return
            print(ctext(f"No healing item or spell matching '{arg}'.", Color.RED))
            return

        if not healing_items and not heal_spells:
            print("You have no healing items or healing spells.")
            return

        opts: list[str] = []
        actions: list[tuple[str, Any]] = []
        for idx, it in healing_items:
            opts.append(f"[Item] {it['name']} x{it.get('quantity', 1)} (+{it.get('hp_restore', 0)} HP, +{it.get('mp_restore', 0)} MP)")
            actions.append(("item", idx))
        for sp in heal_spells:
            opts.append(f"[Spell] {sp['name']} ({sp['mp_cost']} MP)")
            actions.append(("spell", sp))

        choice = self._prompt_choice(opts, "Heal with")
        if choice is None:
            return
        kind, val = actions[choice]
        if kind == "item":
            self._use_consumable(val)
        else:
            self._cast_out_of_combat_heal(val)

    def _use_consumable(self, inv_idx: int) -> bool:
        it = self.player.inventory[inv_idx]
        if it.get("type") == "scroll":
            sid = it.get("teaches", "")
            if self.chapter and sid in self.chapter.skills:
                if self.player.learn_skill(self.chapter.skills[sid]):
                    self.player.consume_item(inv_idx, 1)
                    print(ctext(f"Studied {it['name']} and learned {self.chapter.skills[sid]['name']}!", Color.BRIGHT_GREEN))
                    return True
                print("You already know that skill/spell.")
                return False
        if it.get("type") != "consumable":
            print(ctext(f"{it['name']} cannot be consumed directly.", Color.YELLOW))
            return False

        hp_gain = int(it.get("hp_restore", 0))
        mp_gain = int(it.get("mp_restore", 0))
        old_hp, old_mp = self.player.hp, self.player.mp
        self.player.hp = min(self.player.max_hp, self.player.hp + hp_gain)
        self.player.mp = min(self.player.max_mp, self.player.mp + mp_gain)
        name = it["name"]
        self.player.consume_item(inv_idx, 1)
        print(
            ctext(
                f"Used {name}! (+{self.player.hp - old_hp} HP, +{self.player.mp - old_mp} MP)",
                Color.BRIGHT_GREEN,
            )
        )
        return True

    def cmd_use(self, arg: str) -> None:
        if not arg:
            self.cmd_heal("")
            return
        q = normalize_token(arg)
        for i, it in enumerate(self.player.inventory):
            if q in it["name"].lower() or q == it["id"].lower():
                if it.get("type") in {"weapon", "armor", "accessory"}:
                    self._handle_equip(it["name"], weapon_only=False)
                else:
                    self._use_consumable(i)
                return
        print(ctext(f"No item matching '{arg}' in inventory.", Color.RED))

    def cmd_rest(self) -> None:
        if not self.loc.rest_allowed:
            print(ctext("It isn't safe enough to rest here. Find a town square, café, bakery, or camp.", Color.YELLOW))
            return
        self.player.hp = self.player.max_hp
        self.player.mp = self.player.max_mp
        print(ctext("Rikito takes a breather and recovers full HP and MP!", Color.BRIGHT_GREEN))

    def cmd_status(self) -> None:
        p = self.player
        print()
        print(ctext("=" * 60, Color.BRIGHT_CYAN))
        print(ctext(f"  {p.name}  |  Level {p.level}  |  Gold: {p.gold}g", Color.BOLD, Color.BRIGHT_YELLOW))
        print(ctext("=" * 60, Color.BRIGHT_CYAN))
        print(f"  HP : {meter_bar(p.hp, p.max_hp, fill_color=Color.GREEN)}")
        print(f"  MP : {meter_bar(p.mp, p.max_mp, fill_color=Color.BLUE)}")
        print(f"  XP : {meter_bar(p.xp, p.xp_to_next, fill_color=Color.MAGENTA)}")
        print(f"  ATK: {p.attack} (base {p.base_attack}) | DEF: {p.defense} (base {p.base_defense}) | MAG: {p.magic} (base {p.base_magic})")
        print()
        print(ctext("  Equipped Gear:", Color.BOLD))
        for slot in ("weapon", "armor", "accessory"):
            eq = p.equipped.get(slot)
            print(f"    {slot.title():9s}: {self._item_display_name(eq) if eq else 'None'}")
        print()
        print(f"  Chapter  : {p.current_chapter}")
        print(f"  Location : {self.loc.name} ({p.current_location})")
        if p.chosen_paths:
            print(ctext("  Chosen Paths:", Color.BOLD))
            for cp in p.chosen_paths[-5:]:
                print(f"    - {cp}")
        print(ctext("=" * 60, Color.BRIGHT_CYAN))

    def cmd_inventory(self) -> None:
        print()
        print(ctext(f"--- Rikito's Inventory (Gold: {self.player.gold}g) ---", Color.BRIGHT_YELLOW, Color.BOLD))
        if not self.player.inventory:
            print("  (Empty)")
            return
        for idx, it in enumerate(self.player.inventory, 1):
            qty = it.get("quantity", 1)
            qstr = f" x{qty}" if qty > 1 else ""
            stats = []
            if it.get("attack"):
                stats.append(f"ATK+{self.player._gear_item_stat(it, 'attack')}")
            if it.get("defense"):
                stats.append(f"DEF+{self.player._gear_item_stat(it, 'defense')}")
            if it.get("magic"):
                stats.append(f"MAG+{self.player._gear_item_stat(it, 'magic')}")
            if it.get("hp_restore"):
                stats.append(f"HP+{it['hp_restore']}")
            if it.get("mp_restore"):
                stats.append(f"MP+{it['mp_restore']}")
            sstr = f" [{', '.join(stats)}]" if stats else ""
            print(f"  {idx:2d}. {self._item_display_name(it)}{qstr} ({it['type']}){sstr}")
        print(ctext("Tip: Use 'equip <item>', 'use <item>', or 'sell <item>'.", Color.DIM))

    # -----------------------------------------------------------------------
    # Save & Load
    # -----------------------------------------------------------------------

    def cmd_save(self, arg: str = "") -> None:
        fname = arg.strip() if arg.strip() else SAVE_FILE_DEFAULT
        if not fname.endswith(".json"):
            fname += ".json"
        path = self.workdir / fname
        payload = json.dumps(self.player.to_dict(), indent=2)
        path.write_text(payload, encoding="utf-8")
        self.last_saved_snapshot = payload
        print(ctext(f"Game saved to {path.name}!", Color.BRIGHT_GREEN))

    def load_game(self, path: Path) -> bool:
        if not path.exists():
            print(ctext(f"Save file '{path.name}' not found.", Color.RED))
            return False
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(ctext(f"Failed to read save file: {exc}", Color.RED))
            return False

        chap_file = data.get("current_chapter", "")
        cpath = self.resolve_chapter_path(chap_file)
        if not cpath.exists():
            print(ctext(f"Saved chapter '{chap_file}' could not be found.", Color.RED))
            return False

        self.player = Player.from_dict(data)
        self.load_chapter(cpath, init_fresh_player=False)
        self.last_saved_snapshot = json.dumps(self.player.to_dict(), indent=2)
        print(ctext(f"Loaded save from {path.name}!", Color.BRIGHT_GREEN))
        return True

    def cmd_load(self, arg: str = "") -> None:
        fname = arg.strip() if arg.strip() else SAVE_FILE_DEFAULT
        if not fname.endswith(".json"):
            fname += ".json"
        if self.load_game(self.workdir / fname):
            self.show_location()

    def cmd_quit(self) -> None:
        cur_snap = json.dumps(self.player.to_dict(), indent=2)
        if cur_snap != self.last_saved_snapshot:
            try:
                ans = input(ctext("Save progress before quitting? (y/n): ", Color.BRIGHT_CYAN)).strip().lower()
                if ans in {"y", "yes"}:
                    self.cmd_save("")
            except (EOFError, KeyboardInterrupt):
                print()
        print(ctext("Farewell, Rikito. Until the next chapter!", Color.BRIGHT_YELLOW))
        self.running = False

    # -----------------------------------------------------------------------
    # Combat Initiation & Turn-Based Resolution
    # -----------------------------------------------------------------------

    def cmd_explore(self) -> None:
        assert self.chapter is not None
        # Check for explore-triggered or random events first
        eligible = [
            self.chapter.events[eid]
            for eid in self.loc.events
            if eid in self.chapter.events and self._event_eligible(self.chapter.events[eid], "explore")
        ]
        if eligible and random.random() < 0.6:
            ev = random.choice(eligible)
            self.run_event(ev)
            return
        if self.loc.enemies:
            eid = self._pick_weighted_enemy(self.loc.enemies)
            if eid:
                self.run_combat(eid)
                return
        print("You scout the area carefully, but everything seems calm for now.")

    def cmd_attack(self, arg: str) -> None:
        assert self.chapter is not None
        # Gather local monsters + NPC duelists
        targets: list[tuple[str, Enemy, bool]] = []
        for eid, _ in self.loc.enemies:
            en = self.chapter.enemies.get(eid)
            if en:
                targets.append((en.name, en, en.is_duel))
        for nid in self.loc.npcs:
            npc = self.chapter.npcs.get(nid)
            if npc and npc.duel_enemy and npc.duel_enemy in self.chapter.enemies:
                en = self.chapter.enemies[npc.duel_enemy]
                targets.append((f"{en.name} (Duel via {npc.name})", en, True))

        if not targets:
            print("There are no enemies or duelists to fight here.")
            return

        chosen: Enemy | None = None
        duel_mode = False
        if arg:
            q = normalize_token(arg)
            for label, en, is_d in targets:
                if q in label.lower() or q in en.name.lower() or q == en.id.lower():
                    chosen = en
                    duel_mode = is_d
                    break
        elif len(targets) == 1:
            chosen = targets[0][1]
            duel_mode = targets[0][2]
        else:
            idx = self._prompt_choice([f"{lbl} [Lv {en.level}]" for lbl, en, _ in targets], "Fight whom")
            if idx is None:
                return
            chosen = targets[idx][1]
            duel_mode = targets[idx][2]

        if not chosen:
            print(ctext(f"No enemy or duelist matching '{arg}'.", Color.RED))
            return

        self.run_combat(chosen.id, is_duel_override=duel_mode)

    def run_combat(self, enemy_id: str, is_duel_override: bool = False) -> bool:
        """Execute full turn-based combat. Returns True on victory."""
        assert self.chapter is not None
        template = self.chapter.enemies.get(enemy_id)
        if not template:
            print(ctext(f"Enemy '{enemy_id}' not found.", Color.RED))
            return False

        is_duel = template.is_duel or is_duel_override
        en_hp = template.hp
        en_max_hp = template.hp
        en_statuses: dict[str, int] = {}  # status -> remaining turns
        player_statuses: dict[str, int] = {}
        cooldowns: dict[str, int] = {}

        print()
        print(ctext("=" * 60, Color.RED))
        mode_tag = " [DUEL]" if is_duel else (" [BOSS]" if template.is_boss else "")
        print(ctext(f"  COMBAT{mode_tag}: Rikito vs {template.name} (Lv {template.level})", Color.BOLD, Color.BRIGHT_RED))
        print(ctext("=" * 60, Color.RED))
        if template.taunt:
            print(ctext(f'  "{template.taunt}"', Color.YELLOW))

        turn = 1
        while en_hp > 0 and self.player.hp > 0:
            print()
            print(ctext(f"--- Turn {turn} ---", Color.DIM))
            print(f"  Rikito   : HP {meter_bar(self.player.hp, self.player.max_hp, 14, Color.GREEN)} | MP {meter_bar(self.player.mp, self.player.max_mp, 10, Color.BLUE)}")
            print(f"  {template.name:9s}: HP {meter_bar(en_hp, en_max_hp, 14, Color.RED)}")
            if player_statuses:
                print(ctext(f"  Rikito Status: {player_statuses}", Color.CYAN))
            if en_statuses:
                print(ctext(f"  Enemy Status : {en_statuses}", Color.MAGENTA))

            # Player turn
            acted = False
            fled = False
            while not acted:
                cmd_raw = input(
                    ctext("[Combat] (attack / skill / magic / weapon / heal / guard / inspect / flee): ", Color.BRIGHT_CYAN)
                ).strip()
                if not cmd_raw:
                    continue
                parts = cmd_raw.split(maxsplit=1)
                verb = parts[0].lower()
                rest = parts[1].strip() if len(parts) > 1 else ""

                if verb in {"a", "att", "attack", "hit", "strike"}:
                    dmg = self._calc_damage(self.player.attack, template.defense, variance=True)
                    en_hp = max(0, en_hp - dmg)
                    mp_rec = min(self.player.max_mp - self.player.mp, 3)
                    self.player.mp += mp_rec
                    print(ctext(f"Rikito strikes {template.name} for {dmg} damage! (+{mp_rec} MP)", Color.BRIGHT_GREEN))
                    acted = True

                elif verb in {"g", "guard", "defend", "block"}:
                    player_statuses["guard"] = 1
                    mp_rec = min(self.player.max_mp - self.player.mp, 8)
                    self.player.mp += mp_rec
                    print(ctext(f"Rikito raises his guard (incoming damage halved, +{mp_rec} MP)!", Color.CYAN))
                    acted = True

                elif verb in {"skill", "skills", "sk"}:
                    res = self._combat_use_ability("skill", rest, cooldowns, template, player_statuses, en_statuses)
                    if res is not None:
                        dmg, healed = res
                        en_hp = max(0, en_hp - dmg)
                        if healed:
                            self.player.hp = min(self.player.max_hp, self.player.hp + healed)
                        acted = True

                elif verb in {"magic", "cast", "spell", "spells", "m"}:
                    res = self._combat_use_ability("magic", rest, cooldowns, template, player_statuses, en_statuses)
                    if res is not None:
                        dmg, healed = res
                        en_hp = max(0, en_hp - dmg)
                        if healed:
                            self.player.hp = min(self.player.max_hp, self.player.hp + healed)
                        acted = True

                elif verb in {"weapon", "weapons", "equip"}:
                    self._handle_equip(rest, weapon_only=(verb != "equip"))
                    # Weapon swap is tactical; does not waste turn if cancelled, costs 0 turn or quick swap

                elif verb in {"heal", "use", "potion"}:
                    before_hp, before_mp = self.player.hp, self.player.mp
                    self.cmd_heal(rest)
                    if self.player.hp != before_hp or self.player.mp != before_mp:
                        acted = True

                elif verb in {"inv", "inventory"}:
                    self.cmd_inventory()

                elif verb in {"status", "stats"}:
                    self.cmd_status()

                elif verb in {"look", "inspect"}:
                    print(f"{template.name} Lv.{template.level} | ATK {template.attack} | DEF {template.defense} | Weakness: {template.weakness}")

                elif verb in {"flee", "run", "escape"}:
                    if template.is_boss:
                        print(ctext("You cannot flee from a boss battle!", Color.RED))
                    elif is_duel:
                        print(ctext("You yield the duel gracefully.", Color.YELLOW))
                        return False
                    elif random.random() < 0.7:
                        print(ctext("Rikito slips away safely!", Color.YELLOW))
                        fled = True
                        acted = True
                    else:
                        print(ctext("Failed to escape!", Color.RED))
                        acted = True
                elif verb in {"help", "commands", "?"}:
                    print("Combat commands: attack, skill [name], magic [name], weapon [name], heal [item], guard, inspect, inv, flee")
                else:
                    print("Unknown combat command. Try: attack, skill, magic, weapon, heal, guard, flee.")

            if fled:
                return False

            if en_hp <= 0:
                break

            # Enemy status tick (burn / bleed)
            if "burn" in en_statuses:
                bdmg = max(4, int(self.player.magic * 0.45))
                en_hp = max(0, en_hp - bdmg)
                print(ctext(f"{template.name} takes {bdmg} burn damage!", Color.YELLOW))
                en_statuses["burn"] -= 1
                if en_statuses["burn"] <= 0:
                    del en_statuses["burn"]
            if "bleed" in en_statuses and en_hp > 0:
                bld = max(4, int(self.player.attack * 0.35))
                en_hp = max(0, en_hp - bld)
                print(ctext(f"{template.name} suffers {bld} bleed damage!", Color.RED))
                en_statuses["bleed"] -= 1
                if en_statuses["bleed"] <= 0:
                    del en_statuses["bleed"]

            if en_hp <= 0:
                break

            # Enemy Turn
            if "freeze" in en_statuses or "stun" in en_statuses:
                st_name = "frozen" if "freeze" in en_statuses else "stunned"
                print(ctext(f"{template.name} is {st_name} and cannot move!", Color.BRIGHT_CYAN))
                for k in ("freeze", "stun"):
                    if k in en_statuses:
                        en_statuses[k] -= 1
                        if en_statuses[k] <= 0:
                            del en_statuses[k]
            else:
                self._enemy_attack_turn(template, player_statuses)

            # Tick player debuffs & cooldowns
            for sname in list(player_statuses.keys()):
                if sname in {"burn", "bleed"} and self.player.hp > 0:
                    tick = max(3, int(template.attack * 0.3))
                    self.player.hp = max(0, self.player.hp - tick)
                    print(ctext(f"Rikito takes {tick} {sname} damage!", Color.RED))
                player_statuses[sname] -= 1
                if player_statuses[sname] <= 0:
                    del player_statuses[sname]

            for sk_id in list(cooldowns.keys()):
                cooldowns[sk_id] -= 1
                if cooldowns[sk_id] <= 0:
                    del cooldowns[sk_id]

            turn += 1

        # Victory or Defeat
        if en_hp <= 0:
            print()
            print(ctext(f"VICTORY! {template.name} has been defeated!", Color.BOLD, Color.BRIGHT_GREEN))
            if template.defeat_text:
                wrap_print(template.defeat_text)

            drops: list[str] = []
            for item_id, chance in template.drops:
                if random.random() <= chance:
                    drops.append(item_id)

            self._award_loot(xp=template.xp, gold=template.gold, item_ids=drops)
            if template.flag_on_win:
                self.player.add_flag(template.flag_on_win)
            if template.is_boss or is_duel:
                if template.id not in self.player.defeated_bosses:
                    self.player.defeated_bosses.append(template.id)
            return True

        # Defeat handling
        print()
        if is_duel:
            print(ctext(f"DEFEAT! {template.name} bested you in the duel.", Color.YELLOW, Color.BOLD))
            print("Your opponent offers a hand and helps you recover.")
            self.player.hp = max(1, self.player.max_hp // 2)
            self.player.mp = max(1, self.player.max_mp // 2)
            return False

        print(ctext("Rikito has fallen in battle...", Color.BRIGHT_RED, Color.BOLD))
        opts = [f"Revive at {self.chapter.locations[self.chapter.start_location].name} (50% HP, lose 15% gold)"]
        save_path = self.workdir / SAVE_FILE_DEFAULT
        if save_path.exists():
            opts.append(f"Load last save ({SAVE_FILE_DEFAULT})")
        opts.append("Quit game")
        idx = self._prompt_choice(opts, "Choose how to proceed")
        if idx == 1 and save_path.exists():
            self.load_game(save_path)
            return False
        if idx == len(opts) - 1:
            self.running = False
            return False

        lost_gold = int(self.player.gold * 0.15)
        self.player.gold = max(0, self.player.gold - lost_gold)
        self.player.hp = max(1, self.player.max_hp // 2)
        self.player.mp = max(1, self.player.max_mp // 2)
        self.player.current_location = self.chapter.start_location
        print(ctext(f"Rikito awakens at {self.loc.name} (-{lost_gold}g).", Color.YELLOW))
        return False

    def _calc_damage(self, raw_atk: int, target_def: int, variance: bool = True) -> int:
        mitigation = target_def * 0.55
        base = max(3.0, raw_atk - mitigation)
        if variance:
            base *= random.uniform(0.9, 1.15)
        return max(2, int(round(base)))

    def _combat_use_ability(
        self,
        kind: str,
        arg: str,
        cooldowns: dict[str, int],
        enemy: Enemy,
        player_statuses: dict[str, int],
        en_statuses: dict[str, int],
    ) -> tuple[int, int] | None:
        pool = [s for s in self.player.skills.values() if s.get("kind") == kind]
        if not pool:
            print(f"You haven't learned any {kind}s yet.")
            return None

        chosen: dict[str, Any] | None = None
        if arg:
            q = normalize_token(arg)
            if q.isdigit() and 1 <= int(q) <= len(pool):
                chosen = pool[int(q) - 1]
            else:
                for s in pool:
                    if q in s["name"].lower() or q == s["id"].lower():
                        chosen = s
                        break
        else:
            opts = []
            for s in pool:
                cd = cooldowns.get(s["id"], 0)
                cd_str = f" [CD {cd}t]" if cd > 0 else ""
                mp_str = f" ({s['mp_cost']} MP)" if s.get("mp_cost", 0) > 0 else ""
                opts.append(f"{s['name']}{mp_str}{cd_str} - {s['description']}")
            idx = self._prompt_choice(opts, f"Choose {kind}")
            if idx is None:
                return None
            chosen = pool[idx]

        if not chosen:
            print(ctext(f"No {kind} matching '{arg}'.", Color.RED))
            return None

        cd_left = cooldowns.get(chosen["id"], 0)
        if cd_left > 0:
            print(ctext(f"{chosen['name']} is on cooldown for {cd_left} more turn(s)!", Color.YELLOW))
            return None

        mp_cost = int(chosen.get("mp_cost", 0))
        if self.player.mp < mp_cost:
            print(ctext(f"Not enough MP! Need {mp_cost}, have {self.player.mp}.", Color.RED))
            return None

        self.player.mp -= mp_cost
        if chosen.get("cooldown", 0) > 0:
            cooldowns[chosen["id"]] = int(chosen["cooldown"])

        effect = chosen.get("effect", "none")
        if chosen.get("target") == "self":
            if effect == "heal":
                healed = int(chosen.get("heal_amount", 20)) + int(self.player.magic * 1.1)
                print(ctext(f"Rikito uses {chosen['name']} and recovers {healed} HP!", Color.BRIGHT_GREEN))
                return (0, healed)
            if effect == "guard":
                dur = max(1, int(chosen.get("effect_duration", 2)))
                player_statuses["guard"] = dur
                print(ctext(f"Rikito casts {chosen['name']}! Damage halved for {dur} turns.", Color.CYAN))
                return (0, 0)

        stat = self.player.magic if kind == "magic" else self.player.attack
        raw = int(stat * float(chosen.get("power", 1.4))) + int(chosen.get("bonus_damage", 4))
        dmg = self._calc_damage(raw, enemy.defense, variance=True)
        if chosen.get("element") and chosen["element"] == enemy.weakness:
            dmg = int(dmg * 1.5)
            print(ctext("  Super effective against enemy weakness!", Color.BRIGHT_YELLOW))

        print(ctext(f"Rikito uses {chosen['name']} on {enemy.name} for {dmg} damage!", Color.BRIGHT_CYAN))

        healed = 0
        if effect == "drain":
            healed = max(4, dmg // 2)
            print(ctext(f"  Drained {healed} HP!", Color.GREEN))
        elif effect in {"burn", "bleed", "freeze", "stun"}:
            if random.random() <= float(chosen.get("effect_chance", 1.0)):
                dur = max(1, int(chosen.get("effect_duration", 2)))
                en_statuses[effect] = dur
                print(ctext(f"  {enemy.name} is afflicted with {effect.upper()} ({dur}t)!", Color.MAGENTA))

        return (dmg, healed)

    def _enemy_attack_turn(self, enemy: Enemy, player_statuses: dict[str, int]) -> None:
        use_ab = None
        if enemy.abilities and random.random() < 0.35:
            use_ab = random.choice(enemy.abilities)

        if use_ab:
            raw = int(enemy.attack * float(use_ab.get("power", 1.25)))
            dmg = self._calc_damage(raw, self.player.defense, variance=True)
            if "guard" in player_statuses:
                dmg = max(1, dmg // 2)
            self.player.hp = max(0, self.player.hp - dmg)
            print(ctext(f"{enemy.name} uses {use_ab['name']} for {dmg} damage!", Color.RED))
            eff = use_ab.get("effect", "none")
            if eff in {"burn", "bleed"} and random.random() <= float(use_ab.get("chance", 0.35)):
                player_statuses[eff] = 2
                print(ctext(f"  Rikito is afflicted with {eff.upper()}!", Color.BRIGHT_RED))
        else:
            dmg = self._calc_damage(enemy.attack, self.player.defense, variance=True)
            if "guard" in player_statuses:
                dmg = max(1, dmg // 2)
            self.player.hp = max(0, self.player.hp - dmg)
            print(ctext(f"{enemy.name} attacks Rikito for {dmg} damage!", Color.RED))

    # -----------------------------------------------------------------------
    # Help & Main REPL
    # -----------------------------------------------------------------------

    def cmd_help(self) -> None:
        print()
        print(ctext("=== RPGMASTER COMMANDS ===", Color.BOLD, Color.BRIGHT_CYAN))
        print(ctext("Movement & Exploration:", Color.BRIGHT_YELLOW))
        print("  move / go / travel <place>   Move to an exit or branch to a new chapter")
        print("  look / inspect [target]      Examine current area, NPC, door, chest, or item")
        print("  open door [name]             Unlock/open a door in the current location")
        print("  open chest [name]            Open a loot chest in the current location")
        print("  explore / hunt               Search for random events or monsters here")
        print(ctext("Social & Commerce:", Color.BRIGHT_YELLOW))
        print("  talk [npc]                   Speak with an NPC (gifts, quests, services)")
        print("  buy [item]                   Buy items from a local shopkeeper")
        print("  sell [item]                  Sell inventory items to a merchant")
        print("  upgrade [gear]               Upgrade weapons/armor/accessories at a smith")
        print("  train [skill]                Learn skills/magic from a trainer")
        print(ctext("Combat & Recovery:", Color.BRIGHT_YELLOW))
        print("  attack / duel [target]       Engage an enemy or NPC duelist in combat")
        print("  skills / skill               View martial skills (usable in combat)")
        print("  weapons / weapon [name]      View or switch equipped weapon")
        print("  magic / cast [spell]         View spells or cast healing magic")
        print("  heal [item/spell]            Recover HP/MP using potions, food, or magic")
        print("  rest                         Recover full HP & MP in safe locations")
        print(ctext("Utility:", Color.BRIGHT_YELLOW))
        print("  status / stats               Show Rikito's stats, gear, and chosen paths")
        print("  inventory / inv              List items in Rikito's bag (use / equip)")
        print("  save [file] / load [file]    Save or load progress (default: rikito_save.json)")
        print("  help / commands              Show this help message")
        print("  quit / exit                  Exit the game")
        print()

    def dispatch(self, raw_input: str) -> None:
        text = raw_input.strip()
        if not text:
            return
        low = text.lower()

        # Multi-word commands first
        if low == "open door" or low.startswith("open door "):
            self.cmd_open_door(text[9:].strip())
            return
        if low == "open chest" or low.startswith("open chest "):
            self.cmd_open_chest(text[10:].strip())
            return

        parts = text.split(maxsplit=1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd in {"move", "go", "travel", "walk", "enter"}:
            self.cmd_move(arg)
        elif cmd in {"look", "l", "inspect", "examine"}:
            self.cmd_look(arg)
        elif cmd == "open":
            if "chest" in arg.lower():
                self.cmd_open_chest(re.sub(r"chest", "", arg, flags=re.I).strip())
            elif "door" in arg.lower():
                self.cmd_open_door(re.sub(r"door", "", arg, flags=re.I).strip())
            elif self.loc.chests and not self.loc.doors:
                self.cmd_open_chest(arg)
            elif self.loc.doors and not self.loc.chests:
                self.cmd_open_door(arg)
            else:
                print("Specify 'open door' or 'open chest'.")
        elif cmd in {"explore", "hunt", "search"}:
            self.cmd_explore()
        elif cmd in {"talk", "speak", "chat"}:
            self.cmd_talk(arg)
        elif cmd in {"buy", "purchase", "shop"}:
            self.cmd_buy(arg)
        elif cmd == "sell":
            self.cmd_sell(arg)
        elif cmd in {"upgrade", "forge", "enhance"}:
            self.cmd_upgrade(arg)
        elif cmd in {"train", "learn"}:
            self.cmd_train(arg)
        elif cmd in {"attack", "fight", "duel", "challenge"}:
            self.cmd_attack(arg)
        elif cmd in {"skills", "skill"}:
            self.cmd_skills(arg)
        elif cmd in {"weapons", "weapon"}:
            self.cmd_weapons(arg)
        elif cmd == "equip":
            self.cmd_equip(arg)
        elif cmd in {"magic", "cast", "spell", "spells"}:
            self.cmd_magic(arg)
        elif cmd == "heal":
            self.cmd_heal(arg)
        elif cmd == "use":
            self.cmd_use(arg)
        elif cmd in {"rest", "sleep"}:
            self.cmd_rest()
        elif cmd in {"status", "stats", "st"}:
            self.cmd_status()
        elif cmd in {"inventory", "inv", "bag", "i"}:
            self.cmd_inventory()
        elif cmd == "save":
            self.cmd_save(arg)
        elif cmd == "load":
            self.cmd_load(arg)
        elif cmd in {"help", "commands", "?"}:
            self.cmd_help()
        elif cmd in {"quit", "exit", "q"}:
            self.cmd_quit()
        else:
            # Allow typing an exit name directly as shorthand if exact match
            if self.chapter and any(normalize_token(ex) == normalize_token(text) for ex in self.loc.exits):
                self.cmd_move(text)
            else:
                print(ctext(f"Unknown command '{text}'. Type 'help' for a list of commands.", Color.RED))

    def run(self, chapter_arg: str | None = None) -> None:
        if chapter_arg:
            cpath = self.resolve_chapter_path(chapter_arg)
            if not cpath.exists():
                print(ctext(f"Error: Chapter file '{chapter_arg}' not found.", Color.RED))
                sys.exit(1)
            self.load_chapter(cpath, init_fresh_player=True)
        else:
            if not self.startup_menu():
                return

        self.show_location()
        self.trigger_location_events("enter")

        while self.running:
            try:
                prompt = ctext(f"\n[Rikito Lv.{self.player.level} | {self.loc.name}]> ", Color.BRIGHT_CYAN)
                raw = input(prompt)
                self.dispatch(raw)
            except (EOFError, KeyboardInterrupt):
                print()
                self.cmd_quit()
                break


def main() -> None:
    chapter_arg = sys.argv[1] if len(sys.argv) > 1 else None
    engine = RPGMasterEngine(Path.cwd())
    engine.run(chapter_arg)


if __name__ == "__main__":
    main()
