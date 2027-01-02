#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Оперативный трекер D&D-кампании.

Только стандартная библиотека. Данные — в state/campaign.json,
дашборд для чата — в state/DASHBOARD.md.

Запуск:
    py -3 state/campaign.py show
    py -3 state/campaign.py validate
    py -3 state/campaign.py day 237
    py -3 state/campaign.py event list
    py -3 state/campaign.py gold +120 --reason "продажа жемчужины"
    py -3 state/campaign.py xp --who "Герой" --amount 300
    py -3 state/campaign.py npc delta --name "Мира" +1 --reason "..."
    py -3 state/campaign.py rep delta --city "Порт" +1 --reason "..."
    py -3 state/campaign.py business tick
    py -3 state/campaign.py chapter show
    py -3 state/campaign.py combat start --location "..."
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

STATE_DIR = Path(__file__).resolve().parent
DATA = Path(os.environ.get("DND_STATE") or (STATE_DIR / "campaign.json")).resolve()
DASH = DATA.parent / "DASHBOARD.md"
NPCS = DATA.parent / "NPCS.md"

XP_TABLE = [
    0, 300, 900, 2700, 6500, 14000, 23000, 34000, 48000, 64000,
    85000, 100000, 120000, 140000, 165000, 195000, 225000, 265000,
    305000, 355000,
]

GENERIC_STAGES = {"враг", "враждебный", "настороженный", "знакомый", "союзник", "друг", "близкий"}
GENDER_ALIASES = {
    "м": "м", "муж": "м", "мужской": "м", "мужчина": "м", "m": "м", "male": "м", "он": "м",
    "ж": "ж", "жен": "ж", "женский": "ж", "женщина": "ж", "f": "ж", "female": "ж", "она": "ж",
    "ср": "ср", "средний": "ср", "небинарный": "ср", "nb": "ср", "n": "ср", "оно": "ср", "они": "ср",
    "?": "?", "неизвестно": "?", "не указан": "?", "unknown": "?", "u": "?",
}
GENDER_BADGE = {"м": "м (он)", "ж": "ж (она)", "ср": "ср", "?": "?"}
GENDER_WORD = {"м": "он", "ж": "она", "ср": "ср", "?": "пол ?"}
EVENT_STATUSES = ("planned", "due", "done", "missed", "cancelled")
TRIGGER_STATUSES = ("armed", "done", "cancelled")
TRIGGER_KINDS = ("scene", "guide", "branch", "echo", "twist")
EVENT_LABELS = {
    "planned": "план",
    "due": "наступило",
    "done": "готово",
    "missed": "пропущено",
    "cancelled": "отменено",
}


def setup_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


def die(message: str) -> None:
    print(f"Ошибка: {message}", file=sys.stderr)
    raise SystemExit(1)


def load() -> dict:
    if not DATA.exists():
        die(f"нет файла {DATA}. Запусти: py -3 state/campaign.py init")
    try:
        return json.loads(DATA.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        die(f"битый JSON в {DATA}: {exc}")


def save(data: dict, dry_run: bool = False) -> None:
    if dry_run:
        return
    data.setdefault("meta", {})["updated"] = date.today().isoformat()
    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    DASH.write_text(render_dashboard(data), encoding="utf-8")
    NPCS.write_text(render_npcs(data), encoding="utf-8")


def write_dashboard(data: dict) -> None:
    DASH.parent.mkdir(parents=True, exist_ok=True)
    DASH.write_text(render_dashboard(data), encoding="utf-8")
    NPCS.write_text(render_npcs(data), encoding="utf-8")


def parse_signed(value: str) -> int:
    text = str(value).strip().replace("−", "-").replace("–", "-")
    if text.startswith("+"):
        text = text[1:]
    return int(text)


def clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def normalize_gender(value) -> str | None:
    """'м' | 'ж' | 'ср' | '?' | '' (пусто) | None (непонятно)."""
    if value is None:
        return ""
    raw = str(value).strip().lower().replace("ё", "е")
    if not raw:
        return ""
    return GENDER_ALIASES.get(raw)


def gender_badge(value) -> str:
    g = normalize_gender(value)
    return GENDER_BADGE.get(g or "", "")


def gender_word(value) -> str:
    g = normalize_gender(value)
    return GENDER_WORD.get(g or "", "")


def money(value: float) -> str:
    if isinstance(value, float) and not value.is_integer():
        return f"{value:,.2f}".replace(",", " ").replace(".", ",")
    return f"{int(value):,}".replace(",", " ")


def stage_for(attitude: int) -> str:
    if attitude <= -8:
        return "враг"
    if attitude <= -4:
        return "враждебный"
    if attitude <= -1:
        return "настороженный"
    if attitude <= 2:
        return "знакомый"
    if attitude <= 4:
        return "союзник"
    if attitude <= 6:
        return "друг"
    return "близкий"


def next_xp(level: int) -> int | None:
    if 1 <= level < 20:
        return XP_TABLE[level]
    return None


def find_npc(data: dict, name: str) -> dict:
    needle = name.strip().lower()
    for npc in data.get("npcs", []):
        if npc.get("name", "").strip().lower() == needle:
            return npc
    names = ", ".join(n.get("name", "?") for n in data.get("npcs", []))
    die(f"НПС «{name}» не найден. Есть: {names}")


def find_party(data: dict, name: str) -> dict:
    needle = name.strip().lower()
    for member in data.get("party", []):
        if member.get("name", "").strip().lower() == needle:
            return member
    names = ", ".join(m.get("name", "?") for m in data.get("party", []))
    die(f"персонаж «{name}» не найден. Есть: {names}")


def find_business(data: dict, name: str) -> dict:
    needle = name.strip().lower()
    for business in data.get("businesses", []):
        if business.get("name", "").strip().lower() == needle or business.get("id", "").lower() == needle:
            return business
    names = ", ".join(b.get("name", "?") for b in data.get("businesses", []))
    die(f"дело «{name}» не найдено. Есть: {names}")


def md_table(headers: list[str], rows: list[list[object]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |"]
    lines.append("|" + "|".join(["---"] * len(headers)) + "|")
    for row in rows:
        lines.append("| " + " | ".join("" if cell is None else str(cell) for cell in row) + " |")
    return lines


def event_when(day: int, current: int) -> str:
    delta = day - current
    if delta == 0:
        return "сегодня"
    if delta > 0:
        return f"через {delta} дн."
    return f"просрочено {-delta} дн."


def render_dashboard(data: dict) -> str:
    cal = data.get("calendar", {})
    eco = data.get("economy", {})
    world = data.get("world", {})
    story = data.get("story", {})
    chapter = story.get("chapter", {}) or {}
    day = int(cal.get("day", 0))
    lines: list[str] = []

    lines.append("# Состояние кампании")
    lines.append("")
    lines.append(f"**День {day}** · {cal.get('season', '—')} · обновлено {data.get('meta', {}).get('updated', '—')}")
    lines.append("")
    lines.append(f"**Мир:** {world.get('system', '—')} · {world.get('setting', '—')}")
    lines.append(f"**Тон:** {world.get('tone', '—')}")
    lines.append(f"**Конец партии:** {world.get('end_condition', '—')}")
    lines.append("")

    lines.append("## Ближайшие события")
    events = [
        event for event in cal.get("events", [])
        if event.get("status") in ("planned", "due")
    ]
    events.sort(key=lambda item: (int(item.get("day", 0)), item.get("id", "")))
    if events:
        rows = [
            [event.get("day", "—"), event_when(int(event.get("day", 0)), day), event.get("title", "—"), EVENT_LABELS.get(event.get("status", ""), event.get("status", ""))]
            for event in events[:8]
        ]
        lines.extend(md_table(["День", "Когда", "Событие", "Статус"], rows))
    else:
        lines.append("—")
    lines.append("")

    lines.append("## Деньги")
    lines.append(f"Наличные: **{money(eco.get('gold', 0))} зм** · Счёт: {money(eco.get('bank', 0))} зм")
    debts = eco.get("debts", [])
    lines.append(f"Долги: {', '.join(str(item) for item in debts) if debts else 'нет'}")
    for obligation in eco.get("obligations", []):
        lines.append(f"Обязательство: {obligation.get('name', '—')} — {money(obligation.get('amount', 0))} зм ({obligation.get('terms', '')})")
    lines.append("")

    lines.append("## Партия")
    party = data.get("party", [])
    if party:
        show_gender = any(normalize_gender(member.get("gender")) for member in party)
        rows = []
        for member in party:
            xp = "—" if member.get("xp") is None else money(member.get("xp", 0))
            nxt = "—" if member.get("next") is None else money(member.get("next", 0))
            row = [member.get("name", "—"), member.get("class", "—"), member.get("level", "—"), xp, nxt]
            if show_gender:
                row.insert(1, gender_badge(member.get("gender")) or "—")
            rows.append(row)
        headers = ["Кто", "Класс", "Ур.", "Опыт", "До след."]
        if show_gender:
            headers.insert(1, "Пол")
        lines.extend(md_table(headers, rows))
    else:
        lines.append("—")
    lines.append("")

    lines.append("## Дела (пассивно)")
    active = [business for business in data.get("businesses", []) if business.get("active", True)]
    if active:
        rows = []
        for business in active:
            income = float(business.get("profit", 0)) * float(business.get("share", 0))
            rows.append([
                business.get("name", "—"),
                business.get("level", "—"),
                business.get("rep", "—"),
                f"{money(round(income, 2))} зм/мес",
                business.get("manager", "—") or "—",
                f"день {business.get('next_tick', '—')}",
            ])
        lines.extend(md_table(["Дело", "Ур.", "Реп.", "Доход", "Управляющий", "След. тик"], rows))
    else:
        lines.append("—")
    lines.append("")

    lines.append("## Отношения (шкала −10…+10)")
    npcs = sorted(data.get("npcs", []), key=lambda item: (-int(item.get("attitude", 0)), item.get("name", "")))
    if npcs:
        show_gender = any(normalize_gender(npc.get("gender")) for npc in npcs[:12])
        rows = []
        for npc in npcs[:12]:
            history = npc.get("history", [])
            last = "—"
            if history:
                last_entry = history[-1]
                last = f"день {last_entry.get('day', '—')}: {last_entry.get('reason', '—')}"
            stage = npc.get("stage", "—")
            family = npc.get("family", "")
            if family and family not in stage:
                stage = f"{stage} / {family}"
            row = [npc.get("name", "—"), npc.get("role", "—"), npc.get("attitude", 0), stage, last]
            if show_gender:
                row.insert(1, gender_badge(npc.get("gender")) or "—")
            rows.append(row)
        headers = ["НПС", "Роль", "Отн.", "Стадия", "Последнее"]
        if show_gender:
            headers.insert(1, "Пол")
        lines.extend(md_table(headers, rows))
    else:
        lines.append("—")
    lines.append("")

    triggers = (story.get("triggers") or [])
    if triggers:
        lines.append("## Триггеры сюжета")
        for item in triggers:
            if isinstance(item, dict):
                lines.append("- " + _trigger_line(item))
        lines.append("")

    lines.append("## Репутация по городам")
    reputation = sorted(data.get("reputation", []), key=lambda item: (-int(item.get("value", 0)), item.get("city", "")))
    if reputation:
        rows = [[item.get("city", "—"), item.get("value", 0), item.get("for", "—")] for item in reputation]
        lines.extend(md_table(["Город", "Репутация", "За что"], rows))
    else:
        lines.append("—")
    lines.append("")

    lines.append("## Текущая глава")
    if chapter:
        lines.append(f"**Глава {chapter.get('number', '—')}. {chapter.get('title', '—')}** · статус: {chapter.get('status', '—')}")
        lines.append(f"Цель главы: {chapter.get('goal', '—')}")
        lines.append(f"Цель игрока: {story.get('player_goal', '—')} _( {story.get('goal_confidence', '—')} )_")
        beats = chapter.get("beats", [])
        if beats:
            lines.append("Биты: " + "; ".join(str(beat) for beat in beats))
        seeds = chapter.get("seeds", [])
        if seeds:
            lines.append("Семена: " + "; ".join(str(seed) for seed in seeds))
    else:
        lines.append("—")
    open_world = story.get("open_world")
    if isinstance(open_world, dict):
        note = str(open_world.get("note") or "").strip()
        line = f"**Открытый мир:** с дня {open_world.get('day', day)} — стержень завершён; мир идёт по инерции."
        if note:
            line += f" Заметка: {_brief(note, 260)}"
        lines.append(line)
    elif chapter.get("status") == "done":
        lines.append("**Глава завершена:** следующая глава — `chapter new`; открытый мир — `chapter open-world`.")
    lines.append("")

    combat = data.get("combat", {})
    lines.append("## Бой")
    if combat.get("active"):
        lines.append(f"**Раунд {combat.get('round', 1)}** · {combat.get('location', '—')}")
        combatants = combat.get("combatants", [])
        if combatants:
            rows = []
            for unit in combatants:
                conditions = ", ".join(unit.get("conditions", []))
                rows.append([
                    unit.get("name", "—"),
                    unit.get("side", "—"),
                    unit.get("init", "—"),
                    unit.get("ac", "—"),
                    f"{unit.get('hp', 0)}/{unit.get('max_hp', unit.get('hp', 0))}",
                    conditions or "—",
                ])
            lines.extend(md_table(["Кто", "Сторона", "Иниц.", "КД", "ХП", "Состояния"], rows))
    else:
        lines.append("нет")
    lines.append("")

    lines.append("## Напоминания")
    lines.append("- Перед сценой: навык `dnd-master`; ворота — `references/dialogue-prose.md` и `references/quality-gates.md`.")
    lines.append("- Короткая реплика игрока не сокращает ответ мастера.")
    lines.append("- Важные решения принимает игрок; НПС сопротивляются по характеру.")
    lines.append("- Бой — по механикам 5e: инициатива, КД, ХП, ресурсы, лут и опыт.")
    lines.append("- После сцены обновить state и корневые документы.")
    lines.append("")
    return "\n".join(lines)


def render_npcs(data: dict) -> str:
    def cell(value: object) -> str:
        return str(value if value is not None else "").replace("|", "\\|").replace("\n", " ")

    lines = [
        "# Таблица НПС",
        "",
        f"Обновлено: {data.get('meta', {}).get('updated', '—')} · шкала отношений −10…+10",
        "",
    ]
    npcs = sorted(data.get("npcs", []), key=lambda item: (-int(item.get("attitude", 0)), item.get("name", "")))
    show_gender = any(normalize_gender(npc.get("gender")) for npc in npcs)
    rows = []
    for npc in npcs:
        row = [
            cell(npc.get("name", "—")),
            cell(npc.get("role", "—")),
            cell(npc.get("attitude", 0)),
            cell(npc.get("stage", "—")),
            cell(npc.get("family", "")),
            cell(npc.get("voice", "")),
            cell(npc.get("goal", "")),
            cell(npc.get("fear", "")),
            cell(npc.get("secret", "")),
            cell(npc.get("notes", "")),
        ]
        if show_gender:
            row.insert(1, cell(gender_badge(npc.get("gender")) or "—"))
        rows.append(row)
    headers = ["НПС", "Роль", "Отн.", "Стадия", "Семья", "Голос", "Хочет", "Боится", "Скрывает", "Заметки"]
    if show_gender:
        headers.insert(1, "Пол")
    lines.extend(md_table(headers, rows))
    lines.append("")
    return "\n".join(lines)


def default_state() -> dict:
    today = date.today().isoformat()
    return {
        "schema": 1,
        "meta": {"campaign": "Новая кампания", "updated": today, "seeded": today},
        "world": {
            "started": False,
            "end_condition": "Партия идёт до смерти персонажа или бесконечно; сценарного финала нет.",
            "setting": "",
            "system": "D&D 5e (2014)",
            "tone": "",
            "lethality": "смерть возможна; опасность телеграфируется заранее",
            "magic": "официальные книги; домашние правила только с согласия игрока",
            "romance": "",
            "boundaries": [],
            "survey": {"status": "pending", "answers": {}},
        },
        "calendar": {
            "day": 1,
            "season": "",
            "last_business_tick_day": 1,
            "next_business_tick_day": 31,
            "events": [],
        },
        "economy": {"gold": 0, "bank": 0, "debts": [], "obligations": [], "transactions": []},
        "party": [],
        "businesses": [],
        "npcs": [],
        "reputation": [],
        "story": {
            "player_goal": "",
            "goal_confidence": "не сформулирована",
            "goal_evidence": [],
            "goal_history": [],
            "chapter": {
                "number": 1,
                "title": "Глава 1",
                "started_day": 1,
                "status": "active",
                "goal": "",
                "beats": [],
                "seeds": [],
            },
            "history": [],
        },
        "combat": {"active": False, "location": "", "round": 0, "combatants": [], "last": None},
    }


def cmd_init(args: argparse.Namespace) -> None:
    if DATA.exists():
        data = load()
        updated = False
        if getattr(args, "campaign", None):
            data.setdefault("meta", {})["campaign"] = args.campaign
            updated = True
        if getattr(args, "season", None):
            data.setdefault("calendar", {})["season"] = args.season
            updated = True
        if updated:
            save(data)
            print(f"Состояние уже есть, название/сезон обновлены: {DATA}")
        else:
            write_dashboard(data)
            print(f"Состояние уже есть: {DATA}")
        print(f"Дашборд: {DASH}")
        return
    data = default_state()
    if getattr(args, "campaign", None):
        data["meta"]["campaign"] = args.campaign
    if getattr(args, "season", None):
        data["calendar"]["season"] = args.season
    save(data)
    print(f"Создано пустое состояние: {DATA}")
    print("Заполни мир, партию и первую главу; затем запусти: py -3 state/campaign.py show")


def cmd_meta_set(args: argparse.Namespace) -> None:
    if args.campaign is None and args.season is None:
        die("укажи --campaign и/или --season.")
    data = load()
    if args.campaign is not None:
        if not args.campaign.strip():
            die("--campaign не должен быть пустым.")
        data.setdefault("meta", {})["campaign"] = args.campaign.strip()
    if args.season is not None:
        data.setdefault("calendar", {})["season"] = args.season.strip()
    save(data)
    meta = data.get("meta", {})
    season = data.get("calendar", {}).get("season", "")
    print(f"Кампания: {meta.get('campaign', '—')} · сезон: {season or '—'}")


def _brief(text: object, limit: int = 480) -> str:
    value = " ".join(str(text).split())
    if len(value) <= limit:
        return value
    cut = value[: limit - 1]
    best = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if best >= limit // 2:
        return cut[: best + 1].rstrip() + " …"
    space = cut.rfind(" ")
    return (cut[:space] if space > 0 else cut).rstrip() + "…"


def _load_brief_fronts() -> list[dict]:
    candidates = []
    campaign_dir = os.environ.get("CAMPAIGN_DIR")
    if campaign_dir:
        candidates.append(Path(campaign_dir) / "fronts.json")
    candidates.append(DATA.parent.parent / "campaign" / "fronts.json")
    candidates.append(Path.cwd() / "campaign" / "fronts.json")
    for path in candidates:
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        fronts = data.get("fronts") or []
        if fronts:
            return fronts
    return []


def _world_script_path() -> Path | None:
    env_path = os.environ.get("DND_WORLD_SCRIPT")
    here = Path(__file__).resolve()
    candidates: list[Path] = []
    if env_path:
        candidates.append(Path(env_path).expanduser())
    candidates.extend([
        here.parent / "world.py",
        here.parent.parent / ".opencode" / "skills" / "dnd-master" / "scripts" / "world.py",
        Path.cwd() / ".opencode" / "skills" / "dnd-master" / "scripts" / "world.py",
    ])
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved.exists():
            return resolved
    return None


def _load_world_module():
    path = _world_script_path()
    if path is None:
        return None
    try:
        spec = importlib.util.spec_from_file_location("dnd_master_world_runtime", str(path))
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:
        return None


def _world_fallback_line(state: object) -> str | None:
    if not isinstance(state, dict):
        return None
    tracks = state.get("tracks") or []
    decisions = state.get("decisions") or []
    if not tracks and not decisions:
        return None
    active = [t for t in tracks if t.get("status") == "active"]
    gated = [t for t in tracks if t.get("status") == "gated"]
    paused = [t for t in tracks if t.get("status") == "paused"]
    done = [t for t in tracks if t.get("status") == "done"]
    counts = {
        "стройки/дела": len([t for t in active if t.get("kind") in ("build", "project")]),
        "обучение": len([t for t in active if t.get("kind") == "learn"]),
        "ученики": len([t for t in active if t.get("kind") == "student"]),
    }
    count_text = ", ".join(f"{k} {v}" for k, v in counts.items() if v)
    text = f"в работе {len(active)}"
    if count_text:
        text += f" ({count_text})"
    text += f" · ждут решения {len(gated)}"
    if paused:
        text += f" · на паузе {len(paused)}"
    text += f" · готово {len(done)}"
    if gated:
        first = sorted(gated, key=lambda t: (t.get("created_day", 0), t.get("id", "")))[0]
        gate = next(
            (
                g for g in sorted(first.get("gates", []), key=lambda g: int(g.get("at", 0)))
                if not g.get("done") and int(g.get("at", 0)) <= int(first.get("value", 0))
            ),
            None,
        )
        if gate:
            text += f" — ⚠ «{first.get('title', '?')}» {first.get('value', 0)}/{first.get('target', 0)}: «{gate.get('text', '')}»"
            if len(gated) > 1:
                text += f" (+ещё {len(gated) - 1})"
    return text


def world_brief_addon(data: dict) -> str | None:
    """Одна строка развития для show --brief; синхронизирует world.json, если доступен world.py."""
    world_path = DATA.with_name("world.json")
    if not world_path.exists():
        return None
    day = int(data.get("calendar", {}).get("day", 1))
    name = str((data.get("meta") or {}).get("campaign") or "")
    module = _load_world_module()
    if module is not None:
        try:
            state, existed = module.load_state(world_path, day)
            _, mutated = module.sync_state(state, day)
            if existed and mutated:
                module.save_state(world_path, state, name)
            if hasattr(module, "render_brief_line"):
                return module.render_brief_line(state)
            return _world_fallback_line(state)
        except Exception:
            pass
    try:
        state = json.loads(world_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None
    return _world_fallback_line(state)


def campaign_dir() -> Path | None:
    env = os.environ.get("CAMPAIGN_DIR")
    if env:
        path = Path(env).expanduser().resolve()
        return path if (path / "campaign.json").exists() else None
    for candidate in (
        DATA.parent.parent / "campaign",
        DATA.parent / "campaign",
        Path.cwd() / "campaign",
    ):
        if (candidate / "campaign.json").exists():
            return candidate
    return None


def dossier_relations(data: dict) -> list[str]:
    """НПС, которые ведутся только в досье npc.py (без дубля в таблице campaign.json)."""
    folder = campaign_dir()
    if folder is None:
        return []
    npcs_dir = folder / "npcs"
    if not npcs_dir.exists():
        return []
    party = [str(member.get("name", "")).strip() for member in data.get("party", []) if member.get("name")]
    if not party:
        return []
    hero = party[0]
    table_names = {str(npc.get("name", "")).strip().casefold() for npc in data.get("npcs", [])}
    items: list[tuple[str, int, str]] = []
    for path in sorted(npcs_dir.glob("*.json")):
        try:
            npc = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(npc, dict):
            continue
        name = str(npc.get("name", "")).strip()
        if not name or name.casefold() in table_names:
            continue
        attitude = (npc.get("attitude") or {}).get(hero)
        if not isinstance(attitude, dict):
            continue
        value = attitude.get("value")
        if not isinstance(value, int):
            continue
        items.append((
            name,
            value,
            str((npc.get("role") or "").split(",")[0].strip()),
            gender_word(npc.get("gender")),
        ))
    items.sort(key=lambda item: (-item[1], item[0]))
    bits = []
    for name, value, role, gword in items[:10]:
        bit = f"{name} {value:+d}"
        if gword in ("он", "она"):
            bit += f" [{gword}]"
        if role:
            bit += f" — {role}"
        bits.append(bit)
    if len(items) > 10:
        bits.append(f"… ещё {len(items) - 10}")
    return bits


def _trigger_line(trigger: dict) -> str:
    status = trigger.get("status", "armed")
    kind = trigger.get("kind", "scene")
    label = str(trigger.get("id", "?"))
    if kind == "guide":
        label += " · поводырь"
    elif kind == "branch":
        label += " · ветка"
    elif kind == "echo":
        label += " · эхо"
    elif kind == "twist":
        label += " · поворот"
    elif kind != "scene":
        label += f" · {kind}"
    line = (
        f"[{label}] когда {trigger.get('when', '—')} "
        f"→ {trigger.get('then', '—')}"
    )
    if status != "armed":
        line += f" [{status}]"
    if trigger.get("done_day"):
        line += f" (день {trigger['done_day']})"
    if trigger.get("note"):
        line += f" — {trigger['note']}"
    return line


def armed_triggers(data: dict) -> list[dict]:
    triggers = (data.get("story") or {}).get("triggers") or []
    return [item for item in triggers if isinstance(item, dict) and item.get("status", "armed") == "armed"]


def render_brief(data: dict) -> str:
    cal = data.get("calendar", {})
    eco = data.get("economy", {})
    story = data.get("story", {})
    chapter = story.get("chapter", {}) or {}
    day = int(cal.get("day", 0))
    header = f"# Краткий дашборд · День {day}"
    campaign_name = str((data.get("meta") or {}).get("campaign") or "").strip()
    season = str(cal.get("season") or "").strip()
    if campaign_name:
        header += f" · {campaign_name}"
    if season:
        header += f" · {season}"
    if data.get("meta", {}).get("updated"):
        header += f" · обновлено {data['meta']['updated']}"
    lines = [header]

    events = [
        event for event in cal.get("events", [])
        if event.get("status") in ("planned", "due")
    ]
    events.sort(key=lambda item: (int(item.get("day", 0)), item.get("id", "")))
    if events:
        bits = []
        for event in events[:3]:
            eday = int(event.get("day", 0))
            bits.append(
                f"день {event.get('day', '—')} ({event_when(eday, day)}): "
                f"{event.get('title', '—')} [{EVENT_LABELS.get(event.get('status', ''), event.get('status', ''))}]"
            )
        lines.append("**События:** " + "; ".join(bits))

    triggers = armed_triggers(data)
    if triggers:
        lines.append("**Триггеры:** " + "; ".join(_brief(_trigger_line(item), 420) for item in triggers[:4]))

    eco_line = f"**Деньги:** {money(eco.get('gold', 0))} зм"
    if eco.get("bank"):
        eco_line += f" · счёт {money(eco.get('bank', 0))} зм"
    debts = eco.get("debts", [])
    eco_line += " · долги: " + (", ".join(str(item) for item in debts) if debts else "нет")
    lines.append(eco_line)
    for obligation in eco.get("obligations", []):
        lines.append(
            f"Обязательство: {obligation.get('name', '—')} — {money(obligation.get('amount', 0))} зм "
            f"({obligation.get('terms', '')})"
        )
    world_line = world_brief_addon(data)
    if world_line:
        lines.append(f"**Развитие:** {world_line}")

    party = data.get("party", [])
    if party:
        pcs = []
        for member in party:
            xp = "—" if member.get("xp") is None else money(member.get("xp", 0))
            nxt = "—" if member.get("next") is None else money(member.get("next", 0))
            label = (
                f"{member.get('name', '—')} ({member.get('class', '—')}, "
                f"{member.get('level', '—')} ур., {xp}/{nxt})"
            )
            word = gender_word(member.get("gender"))
            if word and normalize_gender(member.get("gender")) in ("м", "ж"):
                label += f" — {word}"
            pcs.append(label)
        lines.append("**Партия:** " + "; ".join(pcs))

    active_business = [b for b in data.get("businesses", []) if b.get("active", True)]
    if active_business:
        bits = []
        for business in active_business:
            income = float(business.get("profit", 0)) * float(business.get("share", 0))
            bits.append(
                f"{business.get('name', '—')} ({business.get('level', '—')} ур., "
                f"{business.get('rep', '—')} реп., {money(round(income, 2))} зм/мес, "
                f"тик день {business.get('next_tick', '—')})"
            )
        lines.append("**Дела:** " + "; ".join(bits))

    npcs = sorted(data.get("npcs", []), key=lambda item: (-int(item.get("attitude", 0)), item.get("name", "")))
    dossier_bits = dossier_relations(data)
    if npcs or dossier_bits:
        bits = []
        for npc in npcs[:10]:
            stage = npc.get("stage", "")
            npc_line = f"{npc.get('name', '—')} {int(npc.get('attitude', 0)):+d}"
            if gender_word(npc.get("gender")) in ("он", "она"):
                npc_line += f" [{gender_word(npc.get('gender'))}]"
            bits.append(npc_line + (f" ({stage})" if stage else ""))
        if len(npcs) > 10:
            bits.append(f"… ещё {len(npcs) - 10}")
        bits.extend(dossier_bits)
        lines.append("**Отношения:** " + "; ".join(bits))

    reputation = data.get("reputation", [])
    if reputation:
        lines.append(
            "**Репутация:** "
            + "; ".join(f"{item.get('city', '—')} {int(item.get('value', 0)):+d}" for item in reputation)
        )

    fronts = _load_brief_fronts()
    if fronts:
        bits = []
        for front in fronts:
            value = int(front.get("value", 0))
            max_value = int(front.get("max", 0) or 0)
            line = f"{front.get('name', '—')} {value}/{max_value}"
            if max_value and value >= max_value:
                line += " ⚠"
            bits.append(line)
        lines.append("**Фронты:** " + "; ".join(bits))

    if chapter:
        lines.append(
            f"**Глава {chapter.get('number', '—')}. {chapter.get('title', '—')}** · статус: {chapter.get('status', '—')}"
        )
        lines.append("Цель главы: " + str(chapter.get("goal", "—")))
        lines.append(
            f"Цель игрока: {story.get('player_goal', '—')} ({story.get('goal_confidence', '—')})"
        )
        beats = chapter.get("beats", [])
        if beats:
            lines.append("Последние биты:")
            for beat in beats[-2:]:
                lines.append("- " + _brief(beat, 520))
        seeds = chapter.get("seeds", [])
        if seeds:
            lines.append("Последнее семя: " + _brief(seeds[-1], 420))
    else:
        lines.append("**Глава:** —")
    open_world = story.get("open_world")
    if isinstance(open_world, dict):
        note = str(open_world.get("note") or "").strip()
        line = f"**Открытый мир:** с дня {open_world.get('day', day)} — стержень завершён; мир идёт по инерции."
        if note:
            line += f" Заметка: {_brief(note, 260)}"
        lines.append(line)
    elif chapter.get("status") == "done":
        lines.append("**Глава завершена:** следующая глава — `chapter new`; открытый мир — `chapter open-world`.")

    combat = data.get("combat", {})
    if combat.get("active"):
        lines.append(f"**Бой:** раунд {combat.get('round', 1)} · {combat.get('location', '—')}")
        for unit in combat.get("combatants", []):
            lines.append(
                f"- {unit.get('name', '—')} ({unit.get('side', '—')}): "
                f"ХП {unit.get('hp', 0)}/{unit.get('max_hp', unit.get('hp', 0))}, "
                f"КД {unit.get('ac', '—')}, иниц. {unit.get('init', '—')}"
            )
    return "\n".join(lines)


def cmd_show(args: argparse.Namespace) -> None:
    data = load()
    if getattr(args, "brief", False):
        print(render_brief(data))
        return
    write_dashboard(data)
    print(render_dashboard(data))


def cmd_world_show(args: argparse.Namespace) -> None:
    data = load()
    world = data.get("world", {})
    print("# Мир")
    for key, label in (
        ("setting", "Сеттинг"),
        ("system", "Система"),
        ("tone", "Тон"),
        ("lethality", "Смертность"),
        ("magic", "Магия"),
        ("romance", "Романтика"),
        ("end_condition", "Конец партии"),
    ):
        print(f"{label}: {world.get(key, '—')}")
    boundaries = world.get("boundaries", [])
    print(f"Границы: {', '.join(boundaries) if boundaries else 'не заданы'}")
    survey = world.get("survey", {})
    print(f"Опрос: {survey.get('status', '—')}")
    for question, answer in survey.get("answers", {}).items():
        print(f"- {question}: {answer}")


def cmd_world_set(args: argparse.Namespace) -> None:
    data = load()
    world = data.setdefault("world", {})
    changed = False
    for key, value in (
        ("setting", args.setting),
        ("tone", args.tone),
        ("lethality", args.lethality),
        ("magic", args.magic),
        ("romance", args.romance),
        ("end_condition", args.end_condition),
    ):
        if value is not None:
            world[key] = value
            changed = True
    if args.boundary:
        boundaries = world.setdefault("boundaries", [])
        for boundary in args.boundary:
            if boundary not in boundaries:
                boundaries.append(boundary)
        changed = True
    if args.survey_status:
        world.setdefault("survey", {})["status"] = args.survey_status
        changed = True
    if not changed:
        die("не указано ни одного поля мира.")
    save(data)
    print("Мир обновлён.")


def cmd_world_answer(args: argparse.Namespace) -> None:
    data = load()
    survey = data.setdefault("world", {}).setdefault("survey", {"status": "in_progress", "answers": {}})
    survey.setdefault("answers", {})[args.question] = args.answer
    if args.status:
        survey["status"] = args.status
    save(data)
    print(f"Ответ записан: {args.question} — {args.answer}")


def cmd_party_list(args: argparse.Namespace) -> None:
    data = load()
    party = data.get("party", [])
    show_gender = any(normalize_gender(member.get("gender")) for member in party)
    rows = []
    for member in party:
        row = [
            member.get("name", "—"),
            member.get("role", "—"),
            member.get("class", "—"),
            member.get("level", "—"),
            member.get("xp") if member.get("xp") is not None else "—",
            member.get("next") if member.get("next") is not None else "—",
        ]
        if show_gender:
            row.insert(1, gender_badge(member.get("gender")) or "—")
        rows.append(row)
    headers = ["Кто", "Роль", "Класс", "Ур.", "Опыт", "До след."]
    if show_gender:
        headers.insert(1, "Пол")
    for line in md_table(headers, rows):
        print(line)


def cmd_party_add(args: argparse.Namespace) -> None:
    data = load()
    for member in data.get("party", []):
        if member.get("name", "").lower() == args.name.lower():
            die(f"персонаж «{args.name}» уже есть.")
    gender = ""
    if args.gender:
        gender = normalize_gender(args.gender)
        if not gender:
            die(f"пол «{args.gender}»: допустимо м, ж, ср или ? (или мужской/женский/неизвестно)")
    threshold = args.next if args.next is not None else next_xp(args.level)
    member = {
        "name": args.name,
        "role": args.role,
        "class": args.class_name,
        "level": args.level,
        "xp": args.xp,
        "next": threshold,
    }
    if gender:
        member["gender"] = gender
    data.setdefault("party", []).append(member)
    save(data)
    print(f"Добавлен в партию: {member['name']} ({member['class']}, ур. {member['level']}).")
    if gender:
        print(f"  Пол: {GENDER_BADGE[gender]}")


def cmd_party_gender(args: argparse.Namespace) -> None:
    data = load()
    member = find_party(data, args.name)
    gender = normalize_gender(args.gender)
    if not gender:
        die(f"пол «{args.gender}»: допустимо м, ж, ср или ? (или мужской/женский/неизвестно)")
    member["gender"] = gender
    save(data)
    print(f"{member.get('name', '?')}: пол {GENDER_BADGE[gender]}")


def validate_data(data: dict) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(data, dict):
        return ["корень JSON — не объект"], warnings
    world = data.get("world", {})
    if not world.get("end_condition"):
        errors.append("world.end_condition пуст: не объявлено, до чего идёт партия.")
    if world.get("survey", {}).get("status") == "pending":
        warnings.append("опрос мира ещё не проведён (world.survey.status = pending).")

    cal = data.get("calendar", {})
    day = cal.get("day")
    if not isinstance(day, int) or day < 1:
        errors.append("calendar.day должен быть целым >= 1.")
        day = 1
    event_ids: set[str] = set()
    for event in cal.get("events", []):
        event_id = str(event.get("id", ""))
        if not event_id:
            errors.append("у события нет id.")
        elif event_id in event_ids:
            errors.append(f"повтор id события: {event_id}.")
        event_ids.add(event_id)
        if not isinstance(event.get("day"), int):
            errors.append(f"событие {event_id}: day не целое.")
        if event.get("status") not in EVENT_STATUSES:
            errors.append(f"событие {event_id}: неизвестный статус {event.get('status')!r}.")
        if event.get("status") == "planned" and isinstance(event.get("day"), int) and event["day"] <= day:
            warnings.append(f"событие {event_id} «{event.get('title', '')}» уже наступило (день {event['day']}).")

    eco = data.get("economy", {})
    for key in ("gold", "bank"):
        value = eco.get(key, 0)
        if not isinstance(value, (int, float)) or value < 0:
            errors.append(f"economy.{key} должен быть числом >= 0.")

    party_names: set[str] = set()
    for member in data.get("party", []):
        name = member.get("name", "")
        if not name:
            errors.append("в партии есть персонаж без имени.")
        elif name in party_names:
            errors.append(f"повтор в партии: {name}.")
        party_names.add(name)
        level = member.get("level")
        if not isinstance(level, int) or not 1 <= level <= 20:
            errors.append(f"{name}: уровень должен быть 1..20.")
        xp = member.get("xp")
        if xp is not None and (not isinstance(xp, int) or xp < 0):
            errors.append(f"{name}: опыт должен быть целым >= 0 или null.")
        nxt = member.get("next")
        if nxt is not None and (not isinstance(nxt, int) or nxt <= 0):
            errors.append(f"{name}: next должен быть целым > 0 или null.")
        if member.get("gender") not in (None, "") and normalize_gender(member.get("gender")) is None:
            errors.append(f"{name}: пол {member.get('gender')!r} — допустимо м, ж, ср или ?.")

    business_ids: set[str] = set()
    for business in data.get("businesses", []):
        bid = business.get("id", "")
        if not bid:
            errors.append("у дела нет id.")
        elif bid in business_ids:
            errors.append(f"повтор id дела: {bid}.")
        business_ids.add(bid)
        level = business.get("level")
        if not isinstance(level, int) or not 1 <= level <= 5:
            errors.append(f"{business.get('name', bid)}: уровень дела должен быть 1..5.")
        rep = business.get("rep")
        if not isinstance(rep, int) or not 1 <= rep <= 10:
            errors.append(f"{business.get('name', bid)}: репутация дела должна быть 1..10.")
        turnover = business.get("turnover", 0)
        expenses = business.get("expenses", 0)
        profit = business.get("profit", 0)
        if all(isinstance(x, (int, float)) for x in (turnover, expenses, profit)):
            if abs(float(profit) - (float(turnover) - float(expenses))) > 1:
                warnings.append(f"{business.get('name', bid)}: прибыль {profit} не равна обороту минус расходы ({turnover} - {expenses}).")
        share = business.get("share")
        if not isinstance(share, (int, float)) or not 0 <= share <= 1:
            errors.append(f"{business.get('name', bid)}: share должен быть 0..1.")

    npc_names: set[str] = set()
    for npc in data.get("npcs", []):
        name = npc.get("name", "")
        if not name:
            errors.append("в таблице НПС есть запись без имени.")
        elif name in npc_names:
            errors.append(f"повтор НПС: {name}.")
        npc_names.add(name)
        attitude = npc.get("attitude")
        if not isinstance(attitude, int) or not -10 <= attitude <= 10:
            errors.append(f"{name}: отношение должно быть -10..10.")
        if not npc.get("stage"):
            warnings.append(f"{name}: не указана стадия отношений.")
        if npc.get("gender") not in (None, "") and normalize_gender(npc.get("gender")) is None:
            errors.append(f"{name}: пол {npc.get('gender')!r} — допустимо м, ж, ср или ?.")

    rep_cities: set[str] = set()
    for item in data.get("reputation", []):
        city = item.get("city", "")
        if not city:
            errors.append("в репутации есть запись без города.")
        elif city in rep_cities:
            errors.append(f"повтор города в репутации: {city}.")
        rep_cities.add(city)
        value = item.get("value")
        if not isinstance(value, int) or not -10 <= value <= 10:
            errors.append(f"{city}: репутация должна быть -10..10.")

    story = data.get("story", {})
    if not story.get("player_goal"):
        warnings.append("story.player_goal пуст: не сформулирована цель игрока.")
    chapter = story.get("chapter") or {}
    if not chapter:
        errors.append("story.chapter пуст.")
    elif not chapter.get("goal"):
        warnings.append("у текущей главы нет цели.")
    open_world = story.get("open_world")
    if open_world is not None:
        if not isinstance(open_world, dict):
            errors.append("story.open_world должен быть объектом {day, note}.")
        elif not isinstance(open_world.get("day"), int) or open_world["day"] < 1:
            errors.append("story.open_world.day должен быть целым >= 1.")
        elif chapter.get("status") == "active":
            warnings.append("открытый мир отмечен, но текущая глава active: заверши её (chapter end) или начни новую (chapter new).")

    triggers = story.get("triggers")
    if triggers is not None:
        if not isinstance(triggers, list):
            errors.append("story.triggers должен быть списком.")
        else:
            trigger_ids: set[str] = set()
            for trigger in triggers:
                if not isinstance(trigger, dict):
                    errors.append("триггер сюжета должен быть объектом {id, when, then, status}.")
                    continue
                tid = str(trigger.get("id", "")).strip()
                if not tid:
                    errors.append("у триггера нет id.")
                elif tid in trigger_ids:
                    errors.append(f"повтор id триггера: {tid}.")
                trigger_ids.add(tid)
                if not str(trigger.get("when", "")).strip():
                    errors.append(f"триггер {tid or '?'}: нет условия «когда» (when).")
                if not str(trigger.get("then", "")).strip():
                    errors.append(f"триггер {tid or '?'}: нет события «тогда» (then).")
                if trigger.get("status", "armed") not in TRIGGER_STATUSES:
                    errors.append(f"триггер {tid or '?'}: статус {trigger.get('status')!r} не из {TRIGGER_STATUSES}.")
                if trigger.get("kind", "scene") not in TRIGGER_KINDS:
                    errors.append(f"триггер {tid or '?'}: вид {trigger.get('kind')!r} не из {TRIGGER_KINDS}.")
                if trigger.get("status") == "armed" and trigger.get("done_day"):
                    warnings.append(f"триггер {tid}: статус armed, но указан done_day — проверь.")

    active_businesses = [b for b in data.get("businesses", []) if b.get("active", True)]
    next_tick = cal.get("next_business_tick_day")
    if active_businesses and isinstance(next_tick, int) and next_tick <= day:
        warnings.append(f"пассивный тик дел просрочен: next_business_tick_day {next_tick}, день {day}.")

    combat = data.get("combat", {})
    if combat.get("active"):
        if not combat.get("combatants"):
            warnings.append("бой активен, но список участников пуст.")
        for unit in combat.get("combatants", []):
            hp = unit.get("hp")
            max_hp = unit.get("max_hp", hp)
            if not isinstance(hp, (int, float)) or not isinstance(max_hp, (int, float)):
                errors.append(f"бой: у {unit.get('name', '?')} некорректные ХП.")
            elif hp > max_hp:
                warnings.append(f"бой: у {unit.get('name', '?')} ХП {hp} больше максимума {max_hp}.")

    return errors, warnings


def cmd_validate(args: argparse.Namespace) -> None:
    data = load()
    errors, warnings = validate_data(data)
    print("# Проверка состояния")
    if errors:
        print("\n## Ошибки")
        for error in errors:
            print(f"- {error}")
    if warnings:
        print("\n## Предупреждения")
        for warning in warnings:
            print(f"- {warning}")
    if not errors and not warnings:
        print("OK: ошибок и предупреждений нет.")
    print(f"\nФайл: {DATA}")
    if errors:
        raise SystemExit(1)


def is_absent(data: dict, day: int, explicit: bool = False) -> bool:
    if explicit:
        return True
    until = data.get("calendar", {}).get("absence_until")
    try:
        return until is not None and day <= int(until)
    except (TypeError, ValueError):
        return False


def run_business_tick(data: dict, day: int, absent: bool = False, dry_run: bool = False) -> list[str]:
    lines: list[str] = []
    cal = data.setdefault("calendar", {})
    active_businesses = [b for b in data.get("businesses", []) if b.get("active", True)]
    if not active_businesses:
        cal["next_business_tick_day"] = None
        return ["Пассивный тик не нужен: активных дел нет."]
    tick_days: list[int] = []
    for business in active_businesses:
        last = int(business.get("last_tick", day))
        periods = 0
        while last + 30 <= day:
            last += 30
            periods += 1
            tick_days.append(last)
            profit = float(business.get("profit", 0))
            share = float(business.get("share", 0))
            income = round(profit * share, 2)
            if absent:
                income = round(income * 0.9, 2)
            rep_change = -1 if absent and int(business.get("manager_skill", 0)) < 5 else 0
            old_level = int(business.get("level", 1))
            months = int(business.get("months_active", 0)) + 1
            new_level = old_level
            if months % 6 == 0 and old_level < 5:
                new_level = old_level + 1
            new_rep = clamp(int(business.get("rep", 1)) + rep_change, 1, 10)
            if not dry_run:
                business["last_tick"] = last
                business["next_tick"] = last + 30
                business["months_active"] = months
                business["level"] = new_level
                business["rep"] = new_rep
                business.setdefault("tick_log", []).append({
                    "day": last,
                    "income": income,
                    "absent": absent,
                    "level": new_level,
                    "rep": new_rep,
                })
                business["tick_log"] = business["tick_log"][-24:]
                if income:
                    account = "bank" if absent else "gold"
                    data.setdefault("economy", {}).setdefault(account, 0)
                    data["economy"][account] = round(float(data["economy"].get(account, 0)) + income, 2)
                    data["economy"].setdefault("transactions", []).append({
                        "day": last,
                        "delta": income,
                        "reason": f"Пассивный доход: {business.get('name', business.get('id', 'дело'))}",
                        "account": account,
                    })
                    data["economy"]["transactions"] = data["economy"]["transactions"][-200:]
            level_note = f", уровень {old_level}→{new_level}" if new_level != old_level else ""
            rep_note = f", репутация {new_rep}" if rep_change else ""
            absent_note = " (отсутствие: −10%, на счёт)" if absent else ""
            lines.append(
                f"- День {last}: {business.get('name', business.get('id', 'дело'))} — "
                f"+{money(income)} зм{level_note}{rep_note}{absent_note}"
            )
    if tick_days:
        cal["last_business_tick_day"] = max(tick_days)
    next_days = [
        int(business.get("next_tick", day))
        for business in data.get("businesses", [])
        if business.get("active", True) and business.get("next_tick")
    ]
    if next_days:
        cal["next_business_tick_day"] = min(next_days)
    if not lines:
        lines.append(f"Пассивный тик не нужен: следующий — день {cal.get('next_business_tick_day', '—')}.")
    if dry_run:
        lines.append("(черновой расчёт, данные не изменены)")
    return lines


def cmd_day(args: argparse.Namespace) -> None:
    data = load()
    cal = data.setdefault("calendar", {})
    old = int(cal.get("day", 1))
    new = args.day
    if new < old and not args.allow_back:
        die(f"нельзя откатить день с {old} на {new} без --allow-back.")
    cal["day"] = new
    due = [
        event for event in cal.get("events", [])
        if event.get("status") == "planned" and int(event.get("day", 0)) <= new
    ]
    tick_lines: list[str] = []
    if not args.no_tick:
        absent = is_absent(data, new, args.absent)
        tick_lines = run_business_tick(data, new, absent=absent, dry_run=args.dry_run)
    save(data, dry_run=args.dry_run)
    print(f"День: {old} → {new}")
    if due:
        print("\nНаступили события:")
        for event in due:
            print(f"- {event.get('id')}: день {event.get('day')} — {event.get('title')}")
    else:
        print("Новых плановых событий нет.")
    print("\nПассивные дела:")
    for line in tick_lines:
        print(line)
    if args.dry_run:
        print("\n(черновой расчёт, данные не изменены)")


def next_event_id(events: list[dict]) -> str:
    used = set()
    for event in events:
        match = re.fullmatch(r"e(\d+)", str(event.get("id", "")))
        if match:
            used.add(int(match.group(1)))
    number = 1
    while number in used:
        number += 1
    return f"e{number}"


def cmd_event_list(args: argparse.Namespace) -> None:
    data = load()
    day = int(data.get("calendar", {}).get("day", 0))
    events = data.get("calendar", {}).get("events", [])
    if not args.all:
        events = [event for event in events if event.get("status") in ("planned", "due")]
    if args.status:
        events = [event for event in events if event.get("status") == args.status]
    events = sorted(events, key=lambda item: (int(item.get("day", 0)), item.get("id", "")))
    if not events:
        print("Событий нет.")
        return
    rows = [
        [event.get("id", "—"), event.get("day", "—"), event_when(int(event.get("day", 0)), day), event.get("title", "—"), EVENT_LABELS.get(event.get("status", ""), event.get("status", "")), event.get("stakes", "—")]
        for event in events
    ]
    for line in md_table(["ID", "День", "Когда", "Событие", "Статус", "Ставки"], rows):
        print(line)


def cmd_event_add(args: argparse.Namespace) -> None:
    data = load()
    events = data.setdefault("calendar", {}).setdefault("events", [])
    event = {
        "id": next_event_id(events),
        "day": args.day,
        "title": args.title,
        "kind": args.kind,
        "status": args.status,
        "stakes": args.stakes or "",
    }
    events.append(event)
    save(data)
    print(f"Добавлено событие {event['id']}: день {event['day']} — {event['title']}")


def cmd_event_done(args: argparse.Namespace) -> None:
    data = load()
    for event in data.get("calendar", {}).get("events", []):
        if event.get("id") == args.id:
            event["status"] = "done"
            event["done_day"] = data.get("calendar", {}).get("day")
            save(data)
            print(f"Событие {args.id} закрыто.")
            return
    die(f"событие {args.id} не найдено.")


def cmd_event_cancel(args: argparse.Namespace) -> None:
    data = load()
    for event in data.get("calendar", {}).get("events", []):
        if event.get("id") == args.id:
            event["status"] = "cancelled"
            save(data)
            print(f"Событие {args.id} отменено.")
            return
    die(f"событие {args.id} не найдено.")


def cmd_event_update(args: argparse.Namespace) -> None:
    data = load()
    for event in data.get("calendar", {}).get("events", []):
        if event.get("id") == args.id:
            if args.day is not None:
                event["day"] = args.day
            if args.title is not None:
                event["title"] = args.title
            if args.status is not None:
                event["status"] = args.status
            if args.stakes is not None:
                event["stakes"] = args.stakes
            save(data)
            print(f"Событие {args.id} обновлено.")
            return
    die(f"событие {args.id} не найдено.")


def cmd_trigger(args: argparse.Namespace) -> None:
    data = load()
    story = data.setdefault("story", {})
    triggers = story.setdefault("triggers", [])
    action = args.trigger_cmd
    if action == "list":
        if not triggers:
            print("Триггеров сюжета нет.")
            return
        for item in triggers:
            if isinstance(item, dict):
                print(_trigger_line(item))
        return
    if action == "add":
        when = (args.when or "").strip()
        then = (args.then or "").strip()
        if not when or not then:
            die("триггеру нужны --when (условие события) и --then (что происходит).")
        tid = (args.id or "").strip() or f"t{len(triggers) + 1}"
        if any(isinstance(item, dict) and item.get("id") == tid for item in triggers):
            die(f"триггер {tid} уже есть.")
        kind = getattr(args, "kind", "scene") or "scene"
        if kind not in TRIGGER_KINDS:
            die(f"вид триггера {kind!r} не из {TRIGGER_KINDS}.")
        item = {"id": tid, "kind": kind, "when": when, "then": then, "status": "armed"}
        triggers.append(item)
        save(data)
        print(f"Триггер добавлен ({kind}): {tid} — когда {when} → {then}")
        return
    tid = args.id
    item = next((t for t in triggers if isinstance(t, dict) and t.get("id") == tid), None)
    if item is None:
        die(f"триггер {tid} не найден.")
    if action == "done":
        item["status"] = "done"
        item["done_day"] = int(data.get("calendar", {}).get("day", 0))
        note = getattr(args, "note", "")
        if note:
            item["note"] = note
        save(data)
        print(f"Триггер {tid} закрыт (день {item['done_day']}).")
        return
    if action == "cancel":
        item["status"] = "cancelled"
        save(data)
        print(f"Триггер {tid} отменён.")
        return
    if action == "arm":
        item["status"] = "armed"
        item.pop("done_day", None)
        save(data)
        print(f"Триггер {tid} снова активен.")
        return
    die(f"неизвестное действие триггера: {action}")


def cmd_gold(args: argparse.Namespace) -> None:
    data = load()
    eco = data.setdefault("economy", {})
    key = "gold" if args.account == "cash" else "bank"
    old = float(eco.get(key, 0))
    if args.set is not None:
        new = args.set
        delta = new - old
    else:
        if args.value is None:
            die("укажи сумму: +120, -35 или --set 1000.")
        delta = parse_signed(args.value)
        new = old + delta
    if new < 0 and not args.allow_negative:
        die(f"{key} станет отрицательным: {money(new)}. Добавь --allow-negative, если это долг.")
    eco[key] = round(new, 2)
    eco.setdefault("transactions", []).append({
        "day": int(data.get("calendar", {}).get("day", 0)),
        "delta": round(delta, 2),
        "reason": args.reason,
        "account": key,
    })
    eco["transactions"] = eco["transactions"][-200:]
    save(data)
    label = "наличные" if key == "gold" else "счёт"
    print(f"{label}: {money(old)} → {money(new)} зм ({'+' if delta >= 0 else ''}{money(delta)}) — {args.reason}")


def add_xp(member: dict, amount: int) -> list[str]:
    notes: list[str] = []
    if member.get("xp") is None:
        die(f"{member.get('name', '?')}: опыт не ведётся (растёт сюжетно); используй level.")
    member["xp"] = int(member.get("xp", 0)) + amount
    while True:
        level = int(member.get("level", 1))
        threshold = member.get("next")
        if not isinstance(threshold, int):
            threshold = next_xp(level)
        if level >= 20 or threshold is None or member["xp"] < threshold:
            break
        member["level"] = level + 1
        member["next"] = next_xp(level + 1)
        notes.append(f"{member['name']}: уровень {level}→{level + 1}")
    return notes


def cmd_xp(args: argparse.Namespace) -> None:
    data = load()
    if args.all:
        members = [member for member in data.get("party", []) if member.get("xp") is not None]
    elif args.who:
        members = [find_party(data, args.who)]
    else:
        die("укажи --who или --all.")
    notes: list[str] = []
    for member in members:
        notes.extend(add_xp(member, args.amount))
        print(f"{member.get('name')}: +{args.amount} опыта → {member.get('xp')} (ур. {member.get('level')}, до след. {member.get('next')})")
    for note in notes:
        print(note)
    save(data)


def cmd_level(args: argparse.Namespace) -> None:
    data = load()
    member = find_party(data, args.who)
    old = member.get("level")
    member["level"] = args.level
    member["next"] = next_xp(args.level) if member.get("xp") is not None else None
    if args.xp is not None:
        member["xp"] = args.xp
    save(data)
    print(f"{member.get('name')}: уровень {old} → {args.level}; опыт {member.get('xp')}; до след. {member.get('next')}")


def cmd_npc_list(args: argparse.Namespace) -> None:
    data = load()
    npcs = sorted(data.get("npcs", []), key=lambda item: (-int(item.get("attitude", 0)), item.get("name", "")))
    rows = []
    for npc in npcs:
        stage = npc.get("stage", "—")
        if npc.get("family"):
            stage = f"{stage} / {npc['family']}"
        name = npc.get("name", "—")
        if gender_word(npc.get("gender")) in ("он", "она"):
            name += f" [{gender_word(npc.get('gender'))}]"
        rows.append([name, npc.get("role", "—"), npc.get("attitude", 0), stage])
    for line in md_table(["НПС", "Роль", "Отношение", "Стадия"], rows):
        print(line)


def cmd_npc_table(args: argparse.Namespace) -> None:
    data = load()
    text = render_npcs(data)
    NPCS.write_text(text, encoding="utf-8")
    print(text)


def cmd_npc_show(args: argparse.Namespace) -> None:
    data = load()
    npc = find_npc(data, args.name)
    print(f"# {npc.get('name')}")
    print(f"Роль: {npc.get('role', '—')}")
    if npc.get("gender"):
        print(f"Пол: {gender_badge(npc.get('gender'))}")
    print(f"Отношение: {npc.get('attitude')} ({npc.get('stage', '—')})")
    if npc.get("family"):
        print(f"Семья: {npc['family']}")
    for key, label in (("voice", "Голос"), ("goal", "Хочет"), ("fear", "Боится"), ("secret", "Скрывает"), ("notes", "Заметки")):
        if npc.get(key):
            print(f"{label}: {npc[key]}")
    history = npc.get("history", [])
    if history:
        print("\nИстория:")
        for entry in history[-10:]:
            print(f"- день {entry.get('day', '—')}: {entry.get('delta', 0):+d} → {entry.get('attitude', '—')} — {entry.get('reason', '—')}")


def cmd_npc_add(args: argparse.Namespace) -> None:
    data = load()
    for npc in data.get("npcs", []):
        if npc.get("name", "").lower() == args.name.lower():
            die(f"НПС «{args.name}» уже есть.")
    attitude = clamp(args.attitude, -10, 10)
    gender = ""
    if getattr(args, "gender", ""):
        gender = normalize_gender(args.gender)
        if not gender:
            die(f"пол «{args.gender}»: допустимо м, ж, ср или ? (или мужской/женский/неизвестно)")
    npc = {
        "name": args.name,
        "role": args.role,
        "attitude": attitude,
        "stage": args.stage or stage_for(attitude),
        "family": args.family or "",
        "voice": args.voice or "",
        "goal": args.goal or "",
        "fear": args.fear or "",
        "secret": args.secret or "",
        "notes": args.notes or "",
        "history": [],
    }
    if gender:
        npc["gender"] = gender
    data.setdefault("npcs", []).append(npc)
    save(data)
    print(f"Добавлен НПС: {npc['name']} (отношение {attitude}, стадия {npc['stage']}).")
    if gender:
        print(f"  Пол: {GENDER_BADGE[gender]}")


def cmd_npc_set(args: argparse.Namespace) -> None:
    data = load()
    npc = find_npc(data, args.name)
    old_attitude = int(npc.get("attitude", 0))
    changed = False
    if getattr(args, "gender", None) is not None:
        gender = normalize_gender(args.gender)
        if not gender:
            die(f"пол «{args.gender}»: допустимо м, ж, ср или ? (или мужской/женский/неизвестно)")
        npc["gender"] = gender
        changed = True
    for key, value in (
        ("role", args.role), ("stage", args.stage), ("family", args.family),
        ("voice", args.voice), ("goal", args.goal), ("fear", args.fear),
        ("secret", args.secret), ("notes", args.notes),
    ):
        if value is not None:
            npc[key] = value
            changed = True
    if args.attitude is not None:
        npc["attitude"] = clamp(args.attitude, -10, 10)
        changed = True
    if not changed:
        die("не указано ни одного поля для изменения.")
    if npc["attitude"] != old_attitude:
        if args.stage is None and npc.get("stage") in GENERIC_STAGES:
            npc["stage"] = stage_for(npc["attitude"])
        npc.setdefault("history", []).append({
            "day": int(data.get("calendar", {}).get("day", 0)),
            "delta": npc["attitude"] - old_attitude,
            "attitude": npc["attitude"],
            "reason": args.reason,
        })
        npc["history"] = npc["history"][-20:]
    save(data)
    print(f"{npc['name']}: отношение {old_attitude} → {npc['attitude']}, стадия {npc.get('stage')}.")


def cmd_npc_delta(args: argparse.Namespace) -> None:
    data = load()
    npc = find_npc(data, args.name)
    old = int(npc.get("attitude", 0))
    new = clamp(old + args.delta, -10, 10)
    npc["attitude"] = new
    if args.stage is not None:
        npc["stage"] = args.stage
    elif npc.get("stage") in GENERIC_STAGES:
        npc["stage"] = stage_for(new)
    npc.setdefault("history", []).append({
        "day": int(data.get("calendar", {}).get("day", 0)),
        "delta": new - old,
        "attitude": new,
        "reason": args.reason,
    })
    npc["history"] = npc["history"][-20:]
    save(data)
    print(f"{npc['name']}: {old} → {new} ({new - old:+d}); стадия {npc.get('stage')} — {args.reason}")


def cmd_rep_list(args: argparse.Namespace) -> None:
    data = load()
    items = sorted(data.get("reputation", []), key=lambda item: (-int(item.get("value", 0)), item.get("city", "")))
    rows = [[item.get("city", "—"), item.get("value", 0), item.get("for", "—")] for item in items]
    for line in md_table(["Город", "Репутация", "За что"], rows):
        print(line)


def set_reputation(data: dict, city: str, value: int, reason: str, for_what: str | None = None) -> dict:
    for item in data.setdefault("reputation", []):
        if item.get("city", "").lower() == city.lower():
            old = int(item.get("value", 0))
            item["value"] = clamp(value, -10, 10)
            if for_what is not None:
                item["for"] = for_what
            if item["value"] != old:
                item.setdefault("history", []).append({
                    "day": int(data.get("calendar", {}).get("day", 0)),
                    "delta": item["value"] - old,
                    "value": item["value"],
                    "reason": reason,
                })
                item["history"] = item["history"][-20:]
            return item
    item = {
        "city": city,
        "value": clamp(value, -10, 10),
        "for": for_what or "",
        "history": [{
            "day": int(data.get("calendar", {}).get("day", 0)),
            "delta": clamp(value, -10, 10),
            "value": clamp(value, -10, 10),
            "reason": reason,
        }],
    }
    data["reputation"].append(item)
    return item


def cmd_rep_set(args: argparse.Namespace) -> None:
    data = load()
    item = set_reputation(data, args.city, args.value, args.reason, args.for_what)
    save(data)
    print(f"{item['city']}: репутация {item['value']} — {item.get('for', '')}")


def cmd_rep_delta(args: argparse.Namespace) -> None:
    data = load()
    current = 0
    for item in data.get("reputation", []):
        if item.get("city", "").lower() == args.city.lower():
            current = int(item.get("value", 0))
            break
    item = set_reputation(data, args.city, current + args.delta, args.reason)
    save(data)
    print(f"{item['city']}: репутация {current} → {item['value']} ({item['value'] - current:+d}) — {args.reason}")


def cmd_business_list(args: argparse.Namespace) -> None:
    data = load()
    rows = []
    for business in data.get("businesses", []):
        income = float(business.get("profit", 0)) * float(business.get("share", 0))
        rows.append([
            business.get("name", "—"),
            "да" if business.get("active", True) else "нет",
            business.get("level", "—"),
            business.get("rep", "—"),
            f"{money(round(income, 2))} зм/мес",
            business.get("manager", "—") or "—",
            business.get("next_tick", "—"),
        ])
    for line in md_table(["Дело", "Активно", "Ур.", "Реп.", "Доход", "Управляющий", "След. тик"], rows):
        print(line)


def cmd_business_tick(args: argparse.Namespace) -> None:
    data = load()
    day = args.day if args.day is not None else int(data.get("calendar", {}).get("day", 1))
    absent = is_absent(data, day, args.absent)
    lines = run_business_tick(data, day, absent=absent, dry_run=args.dry_run)
    if not args.dry_run:
        save(data)
    print(f"# Пассивный тик дел на день {day}")
    for line in lines:
        print(line)


def cmd_business_add(args: argparse.Namespace) -> None:
    data = load()
    for business in data.get("businesses", []):
        if business.get("name", "").lower() == args.name.lower():
            die(f"дело «{args.name}» уже есть.")
    day = int(data.get("calendar", {}).get("day", 1))
    profit = args.turnover - args.expenses
    base_id = re.sub(r"[^a-z0-9]+", "-", args.name.lower()).strip("-") or "business"
    business_id = base_id
    counter = 2
    while any(business.get("id") == business_id for business in data.get("businesses", [])):
        business_id = f"{base_id}-{counter}"
        counter += 1
    business = {
        "id": business_id,
        "name": args.name,
        "active": True,
        "level": args.level,
        "rep": args.rep,
        "turnover": args.turnover,
        "expenses": args.expenses,
        "profit": profit,
        "share": args.share,
        "manager": args.manager,
        "manager_skill": args.manager_skill,
        "months_active": 0,
        "last_tick": day,
        "next_tick": day + 30,
        "note": args.note or "",
        "tick_log": [],
    }
    data.setdefault("businesses", []).append(business)
    next_days = [
        int(item.get("next_tick"))
        for item in data["businesses"]
        if item.get("active", True) and isinstance(item.get("next_tick"), int)
    ]
    if next_days:
        data.setdefault("calendar", {})["next_business_tick_day"] = min(next_days)
    save(data)
    print(f"Добавлено дело: {business['name']} (прибыль {money(profit)} зм/мес, доля {int(args.share * 100)}%).")


def cmd_chapter_show(args: argparse.Namespace) -> None:
    data = load()
    story = data.get("story", {})
    chapter = story.get("chapter") or {}
    print(f"# Глава {chapter.get('number', '—')}. {chapter.get('title', '—')}")
    print(f"Статус: {chapter.get('status', '—')}; день начала: {chapter.get('started_day', '—')}")
    print(f"Цель главы: {chapter.get('goal', '—')}")
    print(f"Цель игрока: {story.get('player_goal', '—')} ({story.get('goal_confidence', '—')})")
    beats = chapter.get("beats", [])
    if beats:
        print("Биты: " + "; ".join(str(beat) for beat in beats))
    seeds = chapter.get("seeds", [])
    if seeds:
        print("Семена: " + "; ".join(str(seed) for seed in seeds))
    history = story.get("history", [])
    if history:
        print("\nЗавершённые главы:")
        for old in history[-10:]:
            print(f"- {old.get('number')}. {old.get('title')} (день {old.get('started_day')}–{old.get('end_day', '—')})")
    open_world = story.get("open_world")
    if isinstance(open_world, dict):
        note = str(open_world.get("note") or "").strip()
        print(f"\nРежим: открытый мир с дня {open_world.get('day', '—')} — стержень завершён" + (f" ({note})" if note else ""))
    elif chapter.get("status") == "done":
        print("\nГлава завершена: новая глава — `chapter new`; открытый мир — `chapter open-world`.")


def cmd_chapter_new(args: argparse.Namespace) -> None:
    data = load()
    story = data.setdefault("story", {})
    current = story.get("chapter") or {}
    day = int(data.get("calendar", {}).get("day", 1))
    if current and current.get("status") == "active":
        current["status"] = "done"
        current["end_day"] = day
        story.setdefault("history", []).append(current)
    number = args.number if args.number is not None else int(current.get("number", 0)) + 1
    chapter = {
        "number": number,
        "title": args.title,
        "started_day": day,
        "status": "active",
        "goal": args.goal,
        "beats": [],
        "seeds": [],
    }
    story["chapter"] = chapter
    story.pop("open_world", None)
    save(data)
    print(f"Начата глава {number}. {args.title} (день {day}). Цель: {args.goal}")


def cmd_chapter_end(args: argparse.Namespace) -> None:
    data = load()
    story = data.get("story", {})
    chapter = story.get("chapter") or {}
    if not chapter:
        die("текущей главы нет.")
    chapter["status"] = "done"
    chapter["end_day"] = int(data.get("calendar", {}).get("day", 1))
    save(data)
    print(f"Глава {chapter.get('number')}. {chapter.get('title')} завершена. Следующая: py -3 state/campaign.py chapter new --title ... --goal ...")
    print("Если это конец стержня: py -3 state/campaign.py chapter open-world --note \"чем закрыт стержень\".")


def cmd_chapter_open_world(args: argparse.Namespace) -> None:
    data = load()
    story = data.setdefault("story", {})
    chapter = story.get("chapter") or {}
    if chapter and chapter.get("status") == "active":
        die("сначала заверши текущую главу: py -3 state/campaign.py chapter end")
    day = int(data.get("calendar", {}).get("day", 1))
    note = str(getattr(args, "note", "") or "").strip()
    story["open_world"] = {"day": day, "note": note}
    save(data)
    print(f"Открытый мир отмечен с дня {day}. Стержень завершён; мир идёт по инерции.")
    print("Продолжение — по выбору игрока: py -3 state/campaign.py chapter new --title ... --goal ...")


def cmd_chapter_beat(args: argparse.Namespace) -> None:
    data = load()
    chapter = data.get("story", {}).get("chapter") or {}
    chapter.setdefault("beats", []).append(args.text)
    save(data)
    print(f"Бит добавлен: {args.text}")


def cmd_chapter_seed(args: argparse.Namespace) -> None:
    data = load()
    chapter = data.get("story", {}).get("chapter") or {}
    chapter.setdefault("seeds", []).append(args.text)
    save(data)
    print(f"Семя добавлено: {args.text}")


def cmd_goal(args: argparse.Namespace) -> None:
    data = load()
    story = data.setdefault("story", {})
    old = story.get("player_goal", "")
    if old and old != args.text:
        story.setdefault("goal_history", []).append({
            "day": int(data.get("calendar", {}).get("day", 0)),
            "old": old,
            "new": args.text,
            "confidence": args.confidence,
            "reason": args.reason,
        })
    story["player_goal"] = args.text
    story["goal_confidence"] = args.confidence
    if args.evidence:
        story.setdefault("goal_evidence", []).append(args.evidence)
        story["goal_evidence"] = story["goal_evidence"][-20:]
    save(data)
    print(f"Цель игрока: {args.text} ({args.confidence})")


def cmd_combat_start(args: argparse.Namespace) -> None:
    data = load()
    combat = data.setdefault("combat", {})
    if combat.get("active") and not args.force:
        die("бой уже активен; заверши его или добавь --force.")
    combat.update({
        "active": True,
        "location": args.location,
        "round": 1,
        "combatants": [],
        "last": None,
    })
    save(data)
    print(f"Бой начат: {args.location}, раунд 1.")


def cmd_combat_add(args: argparse.Namespace) -> None:
    data = load()
    combat = data.get("combat", {})
    if not combat.get("active"):
        die("активного боя нет; сначала combat start.")
    for unit in combat.get("combatants", []):
        if unit.get("name", "").lower() == args.name.lower():
            die(f"участник «{args.name}» уже есть.")
    max_hp = args.max_hp if args.max_hp is not None else args.hp
    combat.setdefault("combatants", []).append({
        "name": args.name,
        "side": args.side,
        "init": args.init,
        "ac": args.ac,
        "hp": args.hp,
        "max_hp": max_hp,
        "conditions": [],
        "notes": args.notes or "",
    })
    save(data)
    print(f"Добавлен участник: {args.name} ({args.side}, иниц. {args.init}, КД {args.ac}, ХП {args.hp}/{max_hp}).")


def find_combatant(data: dict, name: str) -> dict:
    combat = data.get("combat", {})
    for unit in combat.get("combatants", []):
        if unit.get("name", "").lower() == name.lower():
            return unit
    die(f"участник «{name}» не найден.")


def cmd_combat_damage(args: argparse.Namespace) -> None:
    data = load()
    unit = find_combatant(data, args.name)
    old = unit.get("hp", 0)
    unit["hp"] = max(0, old - args.amount)
    save(data)
    print(f"{unit['name']}: ХП {old} → {unit['hp']} (−{args.amount}).")


def cmd_combat_heal(args: argparse.Namespace) -> None:
    data = load()
    unit = find_combatant(data, args.name)
    old = unit.get("hp", 0)
    unit["hp"] = min(unit.get("max_hp", old), old + args.amount)
    save(data)
    print(f"{unit['name']}: ХП {old} → {unit['hp']} (+{args.amount}).")


def cmd_combat_condition(args: argparse.Namespace) -> None:
    data = load()
    unit = find_combatant(data, args.name)
    conditions = unit.setdefault("conditions", [])
    if args.add:
        if args.add not in conditions:
            conditions.append(args.add)
        print(f"{unit['name']}: состояния — {', '.join(conditions) or 'нет'}.")
    if args.remove:
        conditions = [item for item in conditions if item != args.remove]
        unit["conditions"] = conditions
        print(f"{unit['name']}: состояния — {', '.join(conditions) or 'нет'}.")
    if args.add or args.remove:
        save(data)


def cmd_combat_next(args: argparse.Namespace) -> None:
    data = load()
    combat = data.get("combat", {})
    if not combat.get("active"):
        die("активного боя нет.")
    combat["round"] = int(combat.get("round", 1)) + 1
    save(data)
    print(f"Раунд {combat['round']}.")


def cmd_combat_status(args: argparse.Namespace) -> None:
    data = load()
    combat = data.get("combat", {})
    if not combat.get("active"):
        print("Активного боя нет.")
        return
    print(f"# Бой: {combat.get('location', '—')}, раунд {combat.get('round', 1)}")
    rows = []
    for unit in combat.get("combatants", []):
        rows.append([
            unit.get("name", "—"),
            unit.get("side", "—"),
            unit.get("init", "—"),
            unit.get("ac", "—"),
            f"{unit.get('hp', 0)}/{unit.get('max_hp', unit.get('hp', 0))}",
            ", ".join(unit.get("conditions", [])) or "—",
        ])
    for line in md_table(["Кто", "Сторона", "Иниц.", "КД", "ХП", "Состояния"], rows):
        print(line)


def cmd_combat_end(args: argparse.Namespace) -> None:
    data = load()
    combat = data.get("combat", {})
    if not combat.get("active"):
        die("активного боя нет.")
    combat["last"] = {
        "location": combat.get("location", ""),
        "round": combat.get("round", 0),
        "combatants": [
            {
                "name": unit.get("name"),
                "hp": unit.get("hp"),
                "max_hp": unit.get("max_hp"),
            }
            for unit in combat.get("combatants", [])
        ],
    }
    combat.update({"active": False, "location": "", "round": 0, "combatants": []})
    save(data)
    print("Бой завершён. Не забудь лут, опыт и последствия.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Оперативный трекер D&D-кампании.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Создать пустое состояние, если файла нет.")
    p_init.add_argument("--campaign", help="Название кампании (meta.campaign).")
    p_init.add_argument("--season", help="Сезон/период (calendar.season).")
    p_init.set_defaults(func=cmd_init)

    p_meta = sub.add_parser("meta", help="Название кампании и сезон.")
    meta_sub = p_meta.add_subparsers(dest="meta_cmd", required=True)
    p_meta_set = meta_sub.add_parser("set", help="Задать название кампании и/или сезон.")
    p_meta_set.add_argument("--campaign")
    p_meta_set.add_argument("--season")
    p_meta_set.set_defaults(func=cmd_meta_set)

    p_show = sub.add_parser("show", help="Показать дашборд и обновить DASHBOARD.md; --brief — кратко для хода.")
    p_show.add_argument("--brief", action="store_true", help="краткий дашборд для обычного хода (без старых битов и длинных описаний)")
    p_show.set_defaults(func=cmd_show)

    p_validate = sub.add_parser("validate", help="Проверить диапазоны, события и ссылки.")
    p_validate.set_defaults(func=cmd_validate)

    p_world = sub.add_parser("world", help="Контракт мира и ответы сессии ноль.")
    world_sub = p_world.add_subparsers(dest="world_cmd", required=True)
    p = world_sub.add_parser("show")
    p.set_defaults(func=cmd_world_show)
    p = world_sub.add_parser("set")
    p.add_argument("--setting")
    p.add_argument("--tone")
    p.add_argument("--lethality")
    p.add_argument("--magic")
    p.add_argument("--romance")
    p.add_argument("--end-condition")
    p.add_argument("--boundary", action="append")
    p.add_argument("--survey-status", choices=["pending", "in_progress", "done"])
    p.set_defaults(func=cmd_world_set)
    p = world_sub.add_parser("answer")
    p.add_argument("--question", required=True)
    p.add_argument("--answer", required=True)
    p.add_argument("--status", choices=["pending", "in_progress", "done"])
    p.set_defaults(func=cmd_world_answer)

    p_party = sub.add_parser("party", help="Партия: золото/уровни ведутся отдельно.")
    party_sub = p_party.add_subparsers(dest="party_cmd", required=True)
    p = party_sub.add_parser("list")
    p.set_defaults(func=cmd_party_list)
    p = party_sub.add_parser("add")
    p.add_argument("--name", required=True)
    p.add_argument("--class", dest="class_name", required=True)
    p.add_argument("--level", type=int, default=1)
    p.add_argument("--xp", type=int, default=0)
    p.add_argument("--next", type=int)
    p.add_argument("--role", default="спутник")
    p.add_argument("--gender", default="", help="м | ж | ср | ? (для согласования в сценах)")
    p.set_defaults(func=cmd_party_add)
    p = party_sub.add_parser("gender", help="задать пол участника партии")
    p.add_argument("--name", required=True)
    p.add_argument("gender")
    p.set_defaults(func=cmd_party_gender)

    p_day = sub.add_parser("day", help="Перевести день; при 30 днях — пассивный тик дел.")
    p_day.add_argument("day", type=int)
    p_day.add_argument("--absent", action="store_true", help="герой в отъезде: доход −10%%.")
    p_day.add_argument("--no-tick", action="store_true", help="Не запускать пассивный тик.")
    p_day.add_argument("--dry-run", action="store_true")
    p_day.add_argument("--allow-back", action="store_true")
    p_day.set_defaults(func=cmd_day)

    p_event = sub.add_parser("event", help="Плановые события календаря.")
    event_sub = p_event.add_subparsers(dest="event_cmd", required=True)
    p = event_sub.add_parser("list")
    p.add_argument("--all", action="store_true")
    p.add_argument("--status", choices=EVENT_STATUSES)
    p.set_defaults(func=cmd_event_list)
    p = event_sub.add_parser("add")
    p.add_argument("--day", type=int, required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--kind", default="plot")
    p.add_argument("--stakes", default="")
    p.add_argument("--status", choices=EVENT_STATUSES, default="planned")
    p.set_defaults(func=cmd_event_add)
    p = event_sub.add_parser("done")
    p.add_argument("id")
    p.set_defaults(func=cmd_event_done)
    p = event_sub.add_parser("cancel")
    p.add_argument("id")
    p.set_defaults(func=cmd_event_cancel)
    p = event_sub.add_parser("update")
    p.add_argument("id")
    p.add_argument("--day", type=int)
    p.add_argument("--title")
    p.add_argument("--stakes")
    p.add_argument("--status", choices=EVENT_STATUSES)
    p.set_defaults(func=cmd_event_update)

    p_trigger = sub.add_parser("trigger", help="Сюжетные триггеры: сцена по событию, а не по расписанию.")
    trig_sub = p_trigger.add_subparsers(dest="trigger_cmd", required=True)
    p = trig_sub.add_parser("list")
    p.set_defaults(func=cmd_trigger)
    p = trig_sub.add_parser("add")
    p.add_argument("--id")
    p.add_argument("--kind", choices=TRIGGER_KINDS, default="scene",
                   help="scene — вход/сцена; guide — поводырь; branch — ветка после цели/развилки; echo — отложенное эхо бездействия; twist — возможный большой разворот")
    p.add_argument("--when", required=True, help="условие: что должно случиться в игре")
    p.add_argument("--then", required=True, help="что происходит, когда условие сработало")
    p.set_defaults(func=cmd_trigger)
    p = trig_sub.add_parser("done")
    p.add_argument("id")
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_trigger)
    p = trig_sub.add_parser("cancel")
    p.add_argument("id")
    p.set_defaults(func=cmd_trigger)
    p = trig_sub.add_parser("arm")
    p.add_argument("id")
    p.set_defaults(func=cmd_trigger)

    p_gold = sub.add_parser("gold", help="Наличные или банковский счёт.")
    p_gold.add_argument("value", nargs="?", help="+120 или -35")
    p_gold.add_argument("--set", type=float)
    p_gold.add_argument("--account", choices=["cash", "bank"], default="cash")
    p_gold.add_argument("--reason", required=True)
    p_gold.add_argument("--allow-negative", action="store_true")
    p_gold.set_defaults(func=cmd_gold)

    p_xp = sub.add_parser("xp", help="Начислить опыт.")
    group = p_xp.add_mutually_exclusive_group(required=True)
    group.add_argument("--who")
    group.add_argument("--all", action="store_true")
    p_xp.add_argument("--amount", type=int, required=True)
    p_xp.set_defaults(func=cmd_xp)

    p_level = sub.add_parser("level", help="Установить уровень вручную.")
    p_level.add_argument("--who", required=True)
    p_level.add_argument("--level", type=int, required=True)
    p_level.add_argument("--xp", type=int)
    p_level.set_defaults(func=cmd_level)

    p_npc = sub.add_parser("npc", help="Таблица НПС и отношения.")
    npc_sub = p_npc.add_subparsers(dest="npc_cmd", required=True)
    p = npc_sub.add_parser("list")
    p.set_defaults(func=cmd_npc_list)
    p = npc_sub.add_parser("table")
    p.set_defaults(func=cmd_npc_table)
    p = npc_sub.add_parser("show")
    p.add_argument("--name", required=True)
    p.set_defaults(func=cmd_npc_show)
    p = npc_sub.add_parser("add")
    p.add_argument("--name", required=True)
    p.add_argument("--role", default="")
    p.add_argument("--gender", default="", help="м | ж | ср | ?")
    p.add_argument("--attitude", type=int, default=0)
    p.add_argument("--stage")
    p.add_argument("--family", default="")
    p.add_argument("--voice", default="")
    p.add_argument("--goal", default="")
    p.add_argument("--fear", default="")
    p.add_argument("--secret", default="")
    p.add_argument("--notes", default="")
    p.set_defaults(func=cmd_npc_add)
    p = npc_sub.add_parser("set")
    p.add_argument("--name", required=True)
    p.add_argument("--attitude", type=int)
    p.add_argument("--stage")
    p.add_argument("--family")
    p.add_argument("--role")
    p.add_argument("--gender", help="м | ж | ср | ?")
    p.add_argument("--voice")
    p.add_argument("--goal")
    p.add_argument("--fear")
    p.add_argument("--secret")
    p.add_argument("--notes")
    p.add_argument("--reason", default="ручное обновление")
    p.set_defaults(func=cmd_npc_set)
    p = npc_sub.add_parser("delta")
    p.add_argument("--name", required=True)
    p.add_argument("delta", type=int)
    p.add_argument("--reason", required=True)
    p.add_argument("--stage")
    p.set_defaults(func=cmd_npc_delta)

    p_rep = sub.add_parser("rep", help="Репутация по городам.")
    rep_sub = p_rep.add_subparsers(dest="rep_cmd", required=True)
    p = rep_sub.add_parser("list")
    p.set_defaults(func=cmd_rep_list)
    p = rep_sub.add_parser("set")
    p.add_argument("--city", required=True)
    p.add_argument("--value", type=int, required=True)
    p.add_argument("--for", dest="for_what")
    p.add_argument("--reason", required=True)
    p.set_defaults(func=cmd_rep_set)
    p = rep_sub.add_parser("delta")
    p.add_argument("--city", required=True)
    p.add_argument("delta", type=int)
    p.add_argument("--reason", required=True)
    p.set_defaults(func=cmd_rep_delta)

    p_business = sub.add_parser("business", help="Дела и пассивный доход.")
    business_sub = p_business.add_subparsers(dest="business_cmd", required=True)
    p = business_sub.add_parser("list")
    p.set_defaults(func=cmd_business_list)
    p = business_sub.add_parser("tick")
    p.add_argument("--day", type=int)
    p.add_argument("--absent", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_business_tick)
    p = business_sub.add_parser("add")
    p.add_argument("--name", required=True)
    p.add_argument("--level", type=int, default=1)
    p.add_argument("--rep", type=int, default=1)
    p.add_argument("--turnover", type=float, required=True)
    p.add_argument("--expenses", type=float, required=True)
    p.add_argument("--share", type=float, required=True)
    p.add_argument("--manager", default="")
    p.add_argument("--manager-skill", type=int, default=0)
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_business_add)

    p_chapter = sub.add_parser("chapter", help="Главы и цели.")
    chapter_sub = p_chapter.add_subparsers(dest="chapter_cmd", required=True)
    p = chapter_sub.add_parser("show")
    p.set_defaults(func=cmd_chapter_show)
    p = chapter_sub.add_parser("new")
    p.add_argument("--title", required=True)
    p.add_argument("--goal", required=True)
    p.add_argument("--number", type=int)
    p.set_defaults(func=cmd_chapter_new)
    p = chapter_sub.add_parser("end")
    p.set_defaults(func=cmd_chapter_end)
    p = chapter_sub.add_parser("open-world", help="Отметить открытый мир: стержень завершён, мир идёт по инерции.")
    p.add_argument("--note", default="", help="Чем закрыт стержень / короткая пометка.")
    p.set_defaults(func=cmd_chapter_open_world)
    p = chapter_sub.add_parser("beat")
    p.add_argument("text")
    p.set_defaults(func=cmd_chapter_beat)
    p = chapter_sub.add_parser("seed")
    p.add_argument("text")
    p.set_defaults(func=cmd_chapter_seed)

    p_goal = sub.add_parser("goal", help="Обновить цель игрока.")
    p_goal.add_argument("--text", required=True)
    p_goal.add_argument("--confidence", default="гипотеза")
    p_goal.add_argument("--evidence")
    p_goal.add_argument("--reason", default="уточнение по игре")
    p_goal.set_defaults(func=cmd_goal)

    p_combat = sub.add_parser("combat", help="Трекер боя.")
    combat_sub = p_combat.add_subparsers(dest="combat_cmd", required=True)
    p = combat_sub.add_parser("start")
    p.add_argument("--location", required=True)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_combat_start)
    p = combat_sub.add_parser("add")
    p.add_argument("--name", required=True)
    p.add_argument("--side", choices=["party", "enemy", "neutral"], required=True)
    p.add_argument("--init", type=int, required=True)
    p.add_argument("--ac", type=int, required=True)
    p.add_argument("--hp", type=int, required=True)
    p.add_argument("--max-hp", type=int)
    p.add_argument("--notes", default="")
    p.set_defaults(func=cmd_combat_add)
    p = combat_sub.add_parser("damage")
    p.add_argument("--name", required=True)
    p.add_argument("amount", type=int)
    p.set_defaults(func=cmd_combat_damage)
    p = combat_sub.add_parser("heal")
    p.add_argument("--name", required=True)
    p.add_argument("amount", type=int)
    p.set_defaults(func=cmd_combat_heal)
    p = combat_sub.add_parser("condition")
    p.add_argument("--name", required=True)
    p.add_argument("--add")
    p.add_argument("--remove")
    p.set_defaults(func=cmd_combat_condition)
    p = combat_sub.add_parser("next")
    p.set_defaults(func=cmd_combat_next)
    p = combat_sub.add_parser("status")
    p.set_defaults(func=cmd_combat_status)
    p = combat_sub.add_parser("end")
    p.set_defaults(func=cmd_combat_end)

    return parser


def main() -> None:
    setup_stdout()
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
