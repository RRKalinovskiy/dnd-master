#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""world.py — механика развития мира для D&D-кампании.

Мир меняется по решению игрока: стройки и дела, обучение героя, ученики,
реформы и просто решения. Треки идут по дням кампании (из campaign.json),
останавливаются на воротах-выборах и не создают сюжетных крючков.

Состояние — `world.json` рядом с `campaign.json` (или `state/world.json`).

  py -3 world.py brief
  py -3 world.py show [--all]
  py -3 world.py project add forge --title "Расширить кузню" --place "Кузня" --segments 4 --pace-days 7 --effect "..."
  py -3 world.py gate forge --at 2 --text "Согласие гильдии и участок"
  py -3 world.py resolve forge --choice "Занять пустой двор" --effect "Гильдия недовольна, но работа пошла"
  py -3 world.py advance forge 1 --reason "Заплатил каменщикам и помог с чертежом"
  py -3 world.py training add smith --who "Герой" --skill "Кузнечное дело" --teacher "Мастер" --effect "..."
  py -3 world.py student add student-smith --name "Ученица" --skill "Кузнечное дело" --teacher "Мастер" --talent 2 --motive "..."
  py -3 world.py decide bread-law --title "Хлебный закон" --choice "Твёрдая цена" --effect "..." --cost "..."
  py -3 world.py pause forge --reason "Нет денег на камень"
  py -3 world.py resume forge
  py -3 world.py abandon forge --reason "Игрок передумал"
  py -3 world.py check
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

SCHEMA = 1
KINDS = {
    "build": "стройка",
    "project": "дело",
    "learn": "обучение",
    "student": "ученик",
}
STATUSES = ("active", "gated", "paused", "done", "abandoned")
STATUS_LABELS = {
    "active": "в работе",
    "gated": "ждёт решения",
    "paused": "на паузе",
    "done": "готово",
    "abandoned": "заброшено",
}
ID_RE = re.compile(r"^[\w-]+$", re.UNICODE)
MAX_ACTIVE_NOTE = 4
MAX_TEACHER_LOAD = 3


def die(message: str) -> None:
    print(f"ошибка: {message}", file=sys.stderr)
    raise SystemExit(2)


def campaign_context() -> tuple[int, str, Path]:
    env = os.environ.get("DND_STATE")
    camp = Path(env).expanduser().resolve() if env else (Path.cwd() / "state" / "campaign.json").resolve()
    if not camp.exists():
        die(f"нет {camp}. Задай DND_STATE (путь к campaign.json) или запусти из корня проекта.")
    try:
        data = json.loads(camp.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        die(f"не читается {camp}: {exc}")
    day = (data.get("calendar") or {}).get("day")
    if not isinstance(day, int) or day < 1:
        die(f"в {camp} нет корректного calendar.day")
    meta = data.get("meta") or {}
    name = meta.get("campaign") or meta.get("name") or data.get("name") or camp.parent.parent.name
    return day, str(name), camp.with_name("world.json")


def load_state(path: Path, day: int) -> tuple[dict, bool]:
    if path.exists():
        try:
            state = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            die(f"не читается {path}: {exc}")
        if not isinstance(state, dict):
            die(f"{path}: корень JSON должен быть объектом")
        state.setdefault("schema", SCHEMA)
        state.setdefault("meta", {})
        state.setdefault("tracks", [])
        state.setdefault("decisions", [])
        return state, True
    return {
        "schema": SCHEMA,
        "meta": {"created_day": day, "last_sync_day": day},
        "tracks": [],
        "decisions": [],
    }, False


def save_state(path: Path, state: dict, name: str) -> None:
    state["schema"] = SCHEMA
    meta = state.setdefault("meta", {})
    meta["campaign"] = name
    meta["updated"] = date.today().isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def unresolved_gates(track: dict) -> list[dict]:
    return sorted(
        [g for g in track.get("gates", []) if not g.get("done")],
        key=lambda g: int(g.get("at", 0)),
    )


def reached_gate(track: dict) -> dict | None:
    value = int(track.get("value", 0))
    for gate in unresolved_gates(track):
        if int(gate.get("at", 0)) <= value:
            return gate
    return None


def next_gate_at(track: dict) -> int | None:
    value = int(track.get("value", 0))
    future = [int(g["at"]) for g in unresolved_gates(track) if int(g["at"]) > value]
    return min(future) if future else None


def find_track(state: dict, track_id: str) -> dict:
    for track in state.get("tracks", []):
        if track.get("id") == track_id:
            return track
    ids = ", ".join(str(t.get("id", "?")) for t in state.get("tracks", [])) or "—"
    die(f"нет трека «{track_id}». Есть: {ids}")


def campaign_dir() -> Path | None:
    env = os.environ.get("CAMPAIGN_DIR")
    if env:
        path = Path(env).expanduser().resolve()
        return path if (path / "campaign.json").exists() else None
    env_state = os.environ.get("DND_STATE")
    camp_json = Path(env_state).expanduser().resolve() if env_state else (Path.cwd() / "state" / "campaign.json").resolve()
    for candidate in (camp_json.parent.parent / "campaign", camp_json.parent / "campaign", Path.cwd() / "campaign"):
        if (candidate / "campaign.json").exists():
            return candidate
    return None


def npc_dossier(npc_id: str) -> Path | None:
    if not npc_id:
        return None
    folder = campaign_dir()
    if folder is None:
        return None
    path = folder / "npcs" / f"{npc_id}.json"
    return path if path.exists() else None


def npc_log(npc_id: str, day: int, text: str) -> bool:
    """Мягко пишет эпизод в досье НПС, если трек привязан к --npc."""
    path = npc_dossier(npc_id)
    if path is None:
        return False
    try:
        npc = json.loads(path.read_text(encoding="utf-8-sig"))
        folder = path.parent.parent
        session = 0
        camp = folder / "campaign.json"
        if camp.exists():
            session = int(json.loads(camp.read_text(encoding="utf-8-sig")).get("session", 0) or 0)
        npc.setdefault("episodes", []).append({"s": session, "text": text})
        path.write_text(json.dumps(npc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return True
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return False


def add_log(track: dict, day: int, delta: int, source: str, note: str = "") -> None:
    logs = track.setdefault("logs", [])
    logs.append({"day": day, "delta": delta, "source": source, "note": note})
    track["logs"] = logs[-60:]


def finish_track(track: dict, day: int) -> None:
    if track.get("status") == "done":
        return
    track["status"] = "done"
    track["completed_day"] = day
    add_log(track, day, 0, "done", track.get("effect") or "завершено")


def sync_state(state: dict, day: int) -> tuple[list[str], bool]:
    """Догоняет автотреки по календарю кампании. Ручные треки не трогает."""
    events: list[str] = []
    mutated = False
    meta = state.setdefault("meta", {})
    for track in state.get("tracks", []):
        if track.get("status") != "active":
            continue
        pace = int(track.get("pace_days", 0) or 0)
        if pace <= 0:
            continue
        value = int(track.get("value", 0))
        target = int(track.get("target", 0))
        last = int(track.get("last_tick_day", track.get("created_day", day)))
        if day < last:
            track["last_tick_day"] = day
            mutated = True
            continue
        due = (day - last) // pace
        if due <= 0:
            continue
        if reached_gate(track):
            track["status"] = "gated"
            mutated = True
            continue
        next_at = next_gate_at(track)
        limit = min(target, next_at) if next_at is not None else target
        add = min(due, limit - value)
        if add <= 0:
            continue
        old = value
        track["value"] = old + add
        track["last_tick_day"] = last + add * pace
        add_log(track, day, add, "auto", f"темп {pace} дн./шаг")
        events.append(
            f"[{KINDS.get(track.get('kind'), track.get('kind'))}] «{track.get('title', '?')}»: "
            f"{old}→{track['value']}/{target} (авто, день {day})"
        )
        mutated = True
        gate = reached_gate(track)
        if gate:
            track["status"] = "gated"
            npc_log(
                track.get("npc_id", ""), day,
                f"Трек «{track.get('title', '?')}»: достигнуты ворота {gate['at']}/{target} — «{gate['text']}»",
            )
            events.append(
                f"«{track.get('title', '?')}»: достигнуты ворота {gate['at']}/{target} — «{gate['text']}»"
            )
        elif track["value"] >= target:
            finish_track(track, day)
            npc_log(
                track.get("npc_id", ""), day,
                f"Трек «{track.get('title', '?')}» завершён: {track.get('effect') or '—'}",
            )
            events.append(f"«{track.get('title', '?')}»: готово — {track.get('effect') or '—'}")
    if meta.get("last_sync_day") != day:
        meta["last_sync_day"] = day
        mutated = True
    return events, mutated


def new_track(
    track_id: str,
    kind: str,
    title: str,
    target: int,
    pace_days: int,
    day: int,
    *,
    place: str = "",
    owner: str = "",
    learner: str = "",
    teacher: str = "",
    skill: str = "",
    talent: int = 0,
    motive: str = "",
    effect: str = "",
    cost: str = "",
    needs: str = "",
    source: str = "",
    tags: str = "",
    npc_id: str = "",
) -> dict:
    return {
        "id": track_id,
        "kind": kind,
        "title": title,
        "place": place,
        "owner": owner,
        "learner": learner,
        "teacher": teacher,
        "skill": skill,
        "talent": talent,
        "motive": motive,
        "target": target,
        "value": 0,
        "pace_days": pace_days,
        "status": "active",
        "gates": [],
        "effect": effect,
        "cost": cost,
        "needs": needs,
        "source": source,
        "tags": tags,
        "npc_id": npc_id,
        "created_day": day,
        "started_day": day,
        "last_tick_day": day,
        "completed_day": None,
        "logs": [],
    }


def check_new_id(state: dict, track_id: str) -> None:
    if not track_id or not ID_RE.fullmatch(track_id):
        die("id трека: только буквы/цифры/дефис/подчёркивание, без пробелов")
    if any(t.get("id") == track_id for t in state.get("tracks", [])):
        die(f"трек «{track_id}» уже есть")


def parse_segments(value: int) -> int:
    if not 2 <= value <= 12:
        die("--segments должно быть 2..12")
    return value


def parse_pace(value: int) -> int:
    if value < 0:
        die("--pace-days должно быть >= 0 (0 = только вручную)")
    return value


def start_tail(track: dict) -> str:
    pace = int(track.get("pace_days", 0))
    if pace > 0:
        return f"{pace} дн./шаг (след. шаг ~день {int(track['last_tick_day']) + pace})"
    return "по действиям игрока"


def append_decision(
    state: dict,
    day: int,
    title: str,
    choice: str,
    *,
    effect: str = "",
    cost: str = "",
    reason: str = "",
    track: str = "",
    tags: str = "",
) -> dict:
    used = {str(d.get("id", "")) for d in state.setdefault("decisions", [])}
    n = 1
    while f"d{n}" in used:
        n += 1
    decision = {
        "id": f"d{n}",
        "day": day,
        "title": title,
        "choice": choice,
        "effect": effect,
        "cost": cost,
        "reason": reason,
        "track": track,
        "tags": tags,
    }
    state["decisions"].append(decision)
    return decision


def teacher_overloads(state: dict) -> list[tuple[str, int]]:
    counts: dict[str, int] = {}
    for track in state.get("tracks", []):
        if track.get("kind") != "student":
            continue
        if track.get("status") not in ("active", "gated"):
            continue
        teacher = str(track.get("teacher", "")).strip()
        if teacher:
            counts[teacher] = counts.get(teacher, 0) + 1
    return [(name, count) for name, count in sorted(counts.items()) if count > MAX_TEACHER_LOAD]


def command_project_add(args: argparse.Namespace) -> None:
    day, name, path = campaign_context()
    state, _ = load_state(path, day)
    sync_state(state, day)
    check_new_id(state, args.id)
    target = parse_segments(args.segments)
    pace = parse_pace(args.pace_days)
    track = new_track(
        args.id, args.kind, args.title, target, pace, day,
        place=args.place, owner=args.owner, effect=args.effect, cost=args.cost,
        needs=args.needs, source=args.source, tags=args.tags,
    )
    state["tracks"].append(track)
    save_state(path, state, name)
    print(f"Добавлено: [{KINDS[track['kind']]}] «{track['title']}» — 0/{target}, {start_tail(track)}.")


def command_training_add(args: argparse.Namespace) -> None:
    day, name, path = campaign_context()
    state, _ = load_state(path, day)
    sync_state(state, day)
    check_new_id(state, args.id)
    target = parse_segments(args.segments)
    pace = parse_pace(args.pace_days)
    if args.npc and npc_dossier(args.npc) is None:
        die(f"нет досье НПС «{args.npc}» (нужен campaign/npcs/{args.npc}.json и CAMPAIGN_DIR или campaign рядом с state).")
    title = args.title or f"{args.who}: {args.skill}"
    track = new_track(
        args.id, "learn", title, target, pace, day,
        learner=args.who, teacher=args.teacher, skill=args.skill,
        effect=args.effect, source=args.source, tags=args.tags, npc_id=args.npc,
    )
    state["tracks"].append(track)
    save_state(path, state, name)
    print(f"Добавлено обучение: «{track['title']}» — 0/{target}, {start_tail(track)}.")


def command_student_add(args: argparse.Namespace) -> None:
    day, name, path = campaign_context()
    state, _ = load_state(path, day)
    sync_state(state, day)
    check_new_id(state, args.id)
    target = parse_segments(args.segments)
    pace = parse_pace(args.pace_days)
    if not 1 <= args.talent <= 3:
        die("--talent должно быть 1..3")
    if args.npc and npc_dossier(args.npc) is None:
        die(f"нет досье НПС «{args.npc}» (нужен campaign/npcs/{args.npc}.json и CAMPAIGN_DIR или campaign рядом с state).")
    title = args.title or f"{args.name}: {args.skill}"
    track = new_track(
        args.id, "student", title, target, pace, day,
        learner=args.name, teacher=args.teacher, skill=args.skill,
        talent=args.talent, motive=args.motive, effect=args.effect,
        source=args.source, tags=args.tags, npc_id=args.npc,
    )
    state["tracks"].append(track)
    save_state(path, state, name)
    print(f"Добавлен ученик: «{track['title']}» — 0/{target}, {start_tail(track)}.")
    for teacher, count in teacher_overloads(state):
        if teacher == args.teacher:
            print(f"⚠ У учителя «{teacher}» {count} учеников (больше {MAX_TEACHER_LOAD}) — проверь нагрузку.")


def command_advance(args: argparse.Namespace) -> None:
    day, name, path = campaign_context()
    state, _ = load_state(path, day)
    sync_state(state, day)
    track = find_track(state, args.id)
    status = track.get("status")
    if status == "gated":
        gate = reached_gate(track)
        text = f"«{gate['text']}»" if gate else "ворота"
        die(f"«{track.get('title')}» ждёт решения ворот {text}. Сначала: world.py resolve {track['id']} --choice \"...\"")
    if status != "active":
        die(f"«{track.get('title')}» не в работе (статус: {STATUS_LABELS.get(status, status)}).")
    if args.n < 1:
        die("шаг должен быть >= 1")
    value = int(track["value"])
    target = int(track["target"])
    if value >= target:
        die("трек уже завершён")
    cap = next_gate_at(track)
    cap = target if cap is None else min(target, cap)
    new_value = min(cap, value + args.n)
    delta = new_value - value
    if delta <= 0:
        die("трек уже упёрся в ворота или финал")
    track["value"] = new_value
    add_log(track, day, delta, "advance", args.reason)
    print(f"«{track['title']}»: {value} → {new_value}/{target} — {args.reason}")
    gate = reached_gate(track)
    if gate:
        track["status"] = "gated"
        npc_log(
            track.get("npc_id", ""), day,
            f"Трек «{track['title']}»: достигнуты ворота {gate['at']}/{target} — «{gate['text']}»",
        )
        print(f"⚠ Достигнуты ворота {gate['at']}/{target} — «{gate['text']}». Нужно решение игрока (resolve).")
    elif new_value >= target:
        finish_track(track, day)
        npc_log(
            track.get("npc_id", ""), day,
            f"Трек «{track['title']}» завершён: {track.get('effect') or '—'}",
        )
    save_state(path, state, name)
    if track.get("status") == "done":
        print(f"Готово: «{track['title']}» — {track.get('effect') or '—'}")


def command_gate(args: argparse.Namespace) -> None:
    day, name, path = campaign_context()
    state, _ = load_state(path, day)
    sync_state(state, day)
    track = find_track(state, args.id)
    if track.get("status") not in ("active", "gated", "paused"):
        die(f"ворота можно ставить только на открытый трек (сейчас: {STATUS_LABELS.get(track.get('status'), track.get('status'))}).")
    target = int(track["target"])
    at = args.at
    if not 1 <= at < target:
        die(f"--at должно быть от 1 до {target - 1} (ворота ставятся до финала)")
    if at <= int(track["value"]):
        die(f"--at должно быть впереди: сейчас {track['value']}/{target}")
    if any(int(g.get("at", 0)) == at for g in track.get("gates", [])):
        die(f"ворота на {at}/{target} уже есть")
    track.setdefault("gates", []).append({
        "at": at, "text": args.text, "done": False, "choice": "", "day": None,
    })
    track["gates"].sort(key=lambda g: int(g.get("at", 0)))
    save_state(path, state, name)
    print(f"Ворота для «{track['title']}»: {at}/{target} — «{args.text}».")


def command_resolve(args: argparse.Namespace) -> None:
    day, name, path = campaign_context()
    state, _ = load_state(path, day)
    sync_state(state, day)
    track = find_track(state, args.id)
    gate = reached_gate(track)
    if not gate:
        die(f"у «{track.get('title')}» нет достигнутых ворот для решения.")
    target = int(track["target"])
    gate["done"] = True
    gate["choice"] = args.choice
    gate["day"] = day
    add_log(track, day, 0, "gate", f"ворота {gate['at']}/{target}: {args.choice}")
    npc_log(
        track.get("npc_id", ""), day,
        f"Трек «{track['title']}»: ворота {gate['at']}/{target} — «{args.choice}»",
    )
    decision = append_decision(
        state, day, f"Ворота: {track['title']}", args.choice,
        effect=args.effect, reason=args.reason, track=track["id"], tags="ворота",
    )
    track["last_tick_day"] = day
    if reached_gate(track):
        track["status"] = "gated"
    elif int(track["value"]) >= target:
        finish_track(track, day)
        npc_log(
            track.get("npc_id", ""), day,
            f"Трек «{track['title']}» завершён: {track.get('effect') or '—'}",
        )
    else:
        track["status"] = "active"
    save_state(path, state, name)
    print(f"Ворота {gate['at']}/{target} пройдены («{track['title']}»): «{gate['text']}» → «{args.choice}». Решение {decision['id']}.")
    next_gate = reached_gate(track)
    if next_gate:
        print(f"⚠ Следующие ворота уже достигнуты: {next_gate['at']}/{target} — «{next_gate['text']}».")
    elif track.get("status") == "done":
        print(f"Готово: «{track['title']}» — {track.get('effect') or '—'}")


def command_decide(args: argparse.Namespace) -> None:
    day, name, path = campaign_context()
    state, _ = load_state(path, day)
    sync_state(state, day)
    decision = append_decision(
        state, day, args.title, args.choice,
        effect=args.effect, cost=args.cost, reason=args.reason, tags=args.tags,
    )
    save_state(path, state, name)
    print(f"Решение {decision['id']} (день {day}): «{decision['title']}» — «{decision['choice']}».")


def command_pause(args: argparse.Namespace) -> None:
    day, name, path = campaign_context()
    state, _ = load_state(path, day)
    sync_state(state, day)
    track = find_track(state, args.id)
    if track.get("status") not in ("active", "gated"):
        die(f"на паузу можно поставить только открытый трек (сейчас: {STATUS_LABELS.get(track.get('status'), track.get('status'))}).")
    track["paused_from"] = track.get("status")
    track["status"] = "paused"
    track["pause_reason"] = args.reason
    add_log(track, day, 0, "pause", args.reason)
    save_state(path, state, name)
    print(f"«{track['title']}» на паузе — {args.reason}")


def command_resume(args: argparse.Namespace) -> None:
    day, name, path = campaign_context()
    state, _ = load_state(path, day)
    sync_state(state, day)
    track = find_track(state, args.id)
    if track.get("status") != "paused":
        die(f"«{track.get('title')}» не на паузе (статус: {STATUS_LABELS.get(track.get('status'), track.get('status'))}).")
    track["last_tick_day"] = day
    gate = reached_gate(track)
    if gate:
        track["status"] = "gated"
    else:
        track["status"] = "active"
    add_log(track, day, 0, "resume", "работа продолжена")
    save_state(path, state, name)
    if gate:
        print(f"«{track['title']}» снова открыт, но ждёт решения: «{gate['text']}».")
    else:
        print(f"«{track['title']}» снова в работе: {track['value']}/{track['target']}.")


def command_abandon(args: argparse.Namespace) -> None:
    day, name, path = campaign_context()
    state, _ = load_state(path, day)
    sync_state(state, day)
    track = find_track(state, args.id)
    if track.get("status") in ("done", "abandoned"):
        die(f"«{track.get('title')}» уже {STATUS_LABELS.get(track.get('status'), track.get('status'))}.")
    track["status"] = "abandoned"
    track["abandon_reason"] = args.reason
    add_log(track, day, 0, "abandon", args.reason)
    save_state(path, state, name)
    print(f"«{track['title']}» заброшен — {args.reason}")


# ---------------------------------------------------------------------------
# Вывод
# ---------------------------------------------------------------------------

def gate_phrase(track: dict, gate: dict, reached: bool = False) -> str:
    suffix = " [ждёт решения]" if reached else " [впереди]"
    return f"{gate['at']}/{track['target']} — «{gate['text']}»{suffix}"


def render_brief(state: dict, day: int, name: str) -> str:
    tracks = state.get("tracks", [])
    active = [t for t in tracks if t.get("status") == "active"]
    gated = [t for t in tracks if t.get("status") == "gated"]
    paused = [t for t in tracks if t.get("status") == "paused"]
    done = [t for t in tracks if t.get("status") == "done"]
    open_tracks = active + gated + paused
    if not open_tracks and not done and not state.get("decisions"):
        return f"Развитие · день {day}: пока пусто — стройки, обучение и ученики появляются только по решению игрока."

    counts = {
        "стройки/дела": len([t for t in active if t.get("kind") in ("build", "project")]),
        "обучение": len([t for t in active if t.get("kind") == "learn"]),
        "ученики": len([t for t in active if t.get("kind") == "student"]),
    }
    count_text = ", ".join(f"{k} {v}" for k, v in counts.items() if v)
    head = f"Развитие · день {day} · «{name}»: в работе {len(active)}"
    if count_text:
        head += f" ({count_text})"
    head += f" · ждут решения {len(gated)}"
    if paused:
        head += f" · на паузе {len(paused)}"
    head += f" · готово {len(done)}"
    lines = [head]

    gated_sorted = sorted(gated, key=lambda t: (t.get("created_day", 0), t.get("id", "")))
    for track in gated_sorted[:3]:
        gate = reached_gate(track)
        text = gate["text"] if gate else "—"
        lines.append(
            f"⚠ [{KINDS.get(track.get('kind'), '?')}] «{track.get('title', '?')}» — "
            f"{track.get('value', 0)}/{track.get('target', 0)}: «{text}»"
        )
    if len(gated_sorted) > 3:
        lines.append(f"… ещё ждут решения: {len(gated_sorted) - 3}")

    for track in active[:4]:
        pace = int(track.get("pace_days", 0) or 0)
        if pace > 0:
            tail = f"след. шаг ~день {int(track.get('last_tick_day', day)) + pace}"
        else:
            tail = "по действиям игрока"
        if track.get("kind") == "student" and track.get("teacher"):
            tail = f"учитель: {track['teacher']}, {tail}"
        lines.append(
            f"- [{KINDS.get(track.get('kind'), '?')}] «{track.get('title', '?')}» — "
            f"{track.get('value', 0)}/{track.get('target', 0)} ({tail})"
        )
    if len(active) > 4:
        lines.append(f"… ещё активных: {len(active) - 4} (см. world.py show)")
    for track in paused[:2]:
        reason = track.get("pause_reason") or "причина не указана"
        lines.append(
            f"- [{KINDS.get(track.get('kind'), '?')}] «{track.get('title', '?')}» — "
            f"{track.get('value', 0)}/{track.get('target', 0)} (пауза: {reason})"
        )
    if len(paused) > 2:
        lines.append(f"… ещё на паузе: {len(paused) - 2} (см. world.py show)")
    for teacher, count in teacher_overloads(state):
        lines.append(f"⚠ У учителя «{teacher}» {count} учеников (больше {MAX_TEACHER_LOAD}) — проверь нагрузку.")
    return "\n".join(lines)


def render_brief_line(state: dict) -> str | None:
    """Одна строка для campaign.py show --brief: счётчики и первые достигнутые ворота."""
    tracks = state.get("tracks", [])
    decisions = state.get("decisions", [])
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
        gate = reached_gate(first)
        if gate:
            text += f" — ⚠ «{first.get('title', '?')}» {first.get('value', 0)}/{first.get('target', 0)}: «{gate.get('text', '')}»"
            if len(gated) > 1:
                text += f" (+ещё {len(gated) - 1})"
    return text


def render_show(state: dict, day: int, name: str, show_all: bool = False) -> str:
    tracks = state.get("tracks", [])
    decisions = state.get("decisions", [])
    lines = [
        "# Развитие мира",
        f"День {day} · {name} · треков: {len(tracks)} · решений: {len(decisions)}",
        "",
    ]
    if not tracks and not decisions:
        lines.append("Пока пусто. Стройки, обучение и ученики появляются только по решению игрока.")
        return "\n".join(lines)

    groups = [
        ("Стройки и дела", ("build", "project")),
        ("Обучение героя", ("learn",)),
        ("Ученики", ("student",)),
    ]
    for title, kinds in groups:
        group = [
            t for t in tracks
            if t.get("kind") in kinds and t.get("status") in ("active", "gated", "paused")
        ]
        if not group:
            continue
        lines.append(f"## {title}")
        for track in group:
            lines.extend(render_track_show(track))
        lines.append("")

    gated = [t for t in tracks if t.get("status") == "gated"]
    if gated:
        lines.append("## Ждут решения")
        for track in gated:
            gate = reached_gate(track)
            if not gate:
                continue
            lines.append(
                f"- [{KINDS.get(track.get('kind'), '?')}] «{track.get('title', '?')}» "
                f"({track.get('value', 0)}/{track.get('target', 0)}): «{gate['text']}» — "
                f"реши: world.py resolve {track.get('id')} --choice \"...\""
            )
        lines.append("")

    done = sorted(
        [t for t in tracks if t.get("status") == "done"],
        key=lambda t: (int(t.get("completed_day") or 0), str(t.get("id", ""))),
        reverse=True,
    )
    if done:
        lines.append("## Сделано")
        shown = done if show_all else done[:6]
        for track in shown:
            lines.append(
                f"- [{KINDS.get(track.get('kind'), '?')}] «{track.get('title', '?')}» "
                f"(день {track.get('completed_day', '—')}): {track.get('effect') or '—'}"
            )
        if not show_all and len(done) > len(shown):
            lines.append(f"… ещё готово: {len(done) - len(shown)}")
        lines.append("")

    abandoned = [t for t in tracks if t.get("status") == "abandoned"]
    if abandoned:
        lines.append("## Заброшено")
        for track in abandoned:
            lines.append(f"- [{KINDS.get(track.get('kind'), '?')}] «{track.get('title', '?')}» — {track.get('abandon_reason') or '—'}")
        lines.append("")

    if decisions:
        lines.append("## Решения игрока")
        shown_decisions = decisions if show_all else decisions[-8:]
        for decision in shown_decisions:
            line = f"- {decision.get('id', '?')} · день {decision.get('day', '?')}: «{decision.get('title', '?')}» — «{decision.get('choice', '?')}»"
            if decision.get("effect"):
                line += f"; эффект: {decision['effect']}"
            if decision.get("cost"):
                line += f"; цена: {decision['cost']}"
            if decision.get("reason"):
                line += f" ({decision['reason']})"
            lines.append(line)
        if not show_all and len(decisions) > len(shown_decisions):
            lines.append(f"… ещё решений: {len(decisions) - len(shown_decisions)} (world.py show --all)")
        lines.append("")

    notes: list[str] = []
    openish = [t for t in tracks if t.get("status") in ("active", "gated")]
    if len(openish) > MAX_ACTIVE_NOTE:
        notes.append(f"Активных треков {len(openish)} — лучше держать 2–4, остальное в паузу или фон.")
    for teacher, count in teacher_overloads(state):
        notes.append(f"У учителя «{teacher}» {count} учеников (больше {MAX_TEACHER_LOAD}) — проверь нагрузку.")
    if notes:
        lines.append("## Заметки мастера")
        for note in notes:
            lines.append(f"- {note}")
    return "\n".join(lines)


def render_track_show(track: dict) -> list[str]:
    status = track.get("status", "active")
    head = (
        f"- [{KINDS.get(track.get('kind'), '?')}] «{track.get('title', '?')}» — "
        f"{track.get('value', 0)}/{track.get('target', 0)} · {STATUS_LABELS.get(status, status)}"
    )
    pace = int(track.get("pace_days", 0) or 0)
    if pace > 0:
        head += f" · {pace} дн./шаг"
        if status == "active":
            head += f" (след. шаг ~день {int(track.get('last_tick_day', 0)) + pace})"
    else:
        head += " · по действиям игрока"
    out = [head]
    details: list[str] = []
    kind = track.get("kind")
    if kind in ("build", "project"):
        if track.get("place"):
            details.append(f"место: {track['place']}")
        if track.get("owner"):
            details.append(f"заказчик/владелец: {track['owner']}")
    elif kind == "learn":
        if track.get("learner"):
            details.append(f"кто учится: {track['learner']}")
        if track.get("teacher"):
            details.append(f"наставник: {track['teacher']}")
        if track.get("skill"):
            details.append(f"предмет: {track['skill']}")
    elif kind == "student":
        if track.get("learner"):
            details.append(f"ученик: {track['learner']}")
        if track.get("teacher"):
            details.append(f"учитель: {track['teacher']}")
        if track.get("skill"):
            details.append(f"ремесло/наука: {track['skill']}")
        if track.get("talent"):
            details.append(f"талант: {track['talent']}/3")
        if track.get("motive"):
            details.append(f"мотив: {track['motive']}")
    if details:
        out.append("  " + " · ".join(details))
    if track.get("npc_id"):
        out.append(f"  досье НПС: {track['npc_id']}")
    if track.get("effect"):
        out.append(f"  эффект: {track['effect']}")
    if track.get("cost"):
        out.append(f"  цена: {track['cost']}")
    if track.get("needs"):
        out.append(f"  нужно: {track['needs']}")
    if track.get("source"):
        out.append(f"  источник: {track['source']}")
    if status == "paused" and track.get("pause_reason"):
        out.append(f"  пауза: {track['pause_reason']}")
    gates = unresolved_gates(track)
    if gates:
        value = int(track.get("value", 0))
        parts = [gate_phrase(track, g, reached=int(g.get("at", 0)) <= value) for g in gates]
        out.append("  ворота: " + "; ".join(parts))
    return out


def render_track_detail(state: dict, track: dict) -> str:
    lines = [
        f"# Трек: {track.get('title', '?')}",
        f"id: {track.get('id', '?')} · {KINDS.get(track.get('kind'), '?')} · {STATUS_LABELS.get(track.get('status'), track.get('status'))}",
        "",
    ]
    lines.extend(line[2:] if line.startswith("- ") else line for line in render_track_show(track))
    gates = sorted(track.get("gates", []), key=lambda g: int(g.get("at", 0)))
    if gates:
        lines.extend(["", "## Ворота"])
        for gate in gates:
            at = gate.get("at")
            line = f"- {at}/{track.get('target')} — «{gate.get('text', '')}»"
            if gate.get("done"):
                line += f" · решено: «{gate.get('choice', '—')}» (день {gate.get('day', '—')})"
            elif int(at or 0) <= int(track.get("value", 0)):
                line += " · ждёт решения"
            else:
                line += " · впереди"
            lines.append(line)
    lines.extend(["", "## Журнал"])
    logs = track.get("logs", [])
    if not logs:
        lines.append("—")
    else:
        for entry in logs:
            delta = int(entry.get("delta", 0) or 0)
            sign = f"+{delta}" if delta > 0 else str(delta)
            line = f"- день {entry.get('day', '—')}: {sign} · {entry.get('source', '—')}"
            if entry.get("note"):
                line += f" — {entry['note']}"
            lines.append(line)
    decisions = [d for d in state.get("decisions", []) if d.get("track") == track.get("id")]
    if decisions:
        lines.extend(["", "## Решения"])
        for decision in decisions:
            line = f"- {decision.get('id', '?')} · день {decision.get('day', '?')}: «{decision.get('choice', '?')}»"
            if decision.get("effect"):
                line += f"; эффект: {decision['effect']}"
            lines.append(line)
    return "\n".join(lines)


def read_command(show_all: bool = False, brief: bool = False) -> None:
    day, name, path = campaign_context()
    state, existed = load_state(path, day)
    _, mutated = sync_state(state, day)
    if existed and mutated:
        save_state(path, state, name)
    if brief:
        print(render_brief(state, day, name))
    else:
        print(render_show(state, day, name, show_all=show_all))


def command_show(args: argparse.Namespace) -> None:
    track_id = getattr(args, "id", None)
    if not track_id:
        read_command(show_all=args.all, brief=False)
        return
    day, name, path = campaign_context()
    state, existed = load_state(path, day)
    _, mutated = sync_state(state, day)
    if existed and mutated:
        save_state(path, state, name)
    track = find_track(state, track_id)
    print(render_track_detail(state, track))


def command_brief(_: argparse.Namespace) -> None:
    read_command(brief=True)


# ---------------------------------------------------------------------------
# Проверка
# ---------------------------------------------------------------------------

def validate_state(state: object) -> list[str]:
    problems: list[str] = []
    if not isinstance(state, dict):
        return ["корень JSON — не объект"]
    tracks = state.get("tracks", [])
    decisions = state.get("decisions", [])
    if not isinstance(tracks, list):
        problems.append("tracks должен быть списком")
        tracks = []
    if not isinstance(decisions, list):
        problems.append("decisions должен быть списком")
        decisions = []
    meta = state.get("meta", {})
    if meta is not None and not isinstance(meta, dict):
        problems.append("meta должен быть объектом")
    elif isinstance(meta, dict) and "last_sync_day" in meta and not isinstance(meta["last_sync_day"], int):
        problems.append("meta.last_sync_day должен быть целым")

    seen_tracks: set[str] = set()
    for track in tracks:
        if not isinstance(track, dict):
            problems.append("трек не является объектом")
            continue
        tid = str(track.get("id", ""))
        label = tid or "?"
        if not tid:
            problems.append("трек без id")
        elif not ID_RE.fullmatch(tid):
            problems.append(f"{label}: id содержит недопустимые символы")
        elif tid in seen_tracks:
            problems.append(f"{label}: повтор id трека")
        seen_tracks.add(tid)

        kind = track.get("kind")
        if kind not in KINDS:
            problems.append(f"{label}: неизвестный kind {kind!r}")
        if not str(track.get("title", "")).strip():
            problems.append(f"{label}: пустой title")
        target = track.get("target")
        value = track.get("value")
        if not isinstance(target, int) or not 2 <= target <= 12:
            problems.append(f"{label}: target должен быть 2..12")
            target = 2
        if not isinstance(value, int) or not 0 <= value <= target:
            problems.append(f"{label}: value должен быть 0..{target}")
            value = 0
        status = track.get("status")
        if status not in STATUSES:
            problems.append(f"{label}: неизвестный статус {status!r}")
        pace = track.get("pace_days")
        if not isinstance(pace, int) or pace < 0:
            problems.append(f"{label}: pace_days должен быть >= 0")
        if "npc_id" in track and not isinstance(track.get("npc_id"), str):
            problems.append(f"{label}: npc_id должен быть строкой")
        if not isinstance(track.get("last_tick_day"), int):
            problems.append(f"{label}: last_tick_day должен быть целым")

        gates = track.get("gates", [])
        if not isinstance(gates, list):
            problems.append(f"{label}: gates должен быть списком")
            gates = []
        seen_gate_at: set[int] = set()
        unresolved: list[dict] = []
        for gate in gates:
            if not isinstance(gate, dict):
                problems.append(f"{label}: ворота не объект")
                continue
            at = gate.get("at")
            if not isinstance(at, int) or not 1 <= at < target:
                problems.append(f"{label}: ворота at вне 1..{target - 1}")
                continue
            if at in seen_gate_at:
                problems.append(f"{label}: повтор ворот на {at}")
            seen_gate_at.add(at)
            if not str(gate.get("text", "")).strip():
                problems.append(f"{label}: ворота на {at} без текста")
            if not gate.get("done"):
                unresolved.append(gate)
        reached = [g for g in unresolved if int(g.get("at", 0)) <= value]
        if status == "gated" and not reached:
            problems.append(f"{label}: статус gated, но достигнутых ворот нет")
        if status in ("active", "paused") and reached:
            problems.append(f"{label}: есть достигнутые ворота, но статус {status} (должен быть gated)")
        if status == "done":
            if value != target:
                problems.append(f"{label}: done при value {value}/{target}")
            if not isinstance(track.get("completed_day"), int):
                problems.append(f"{label}: done без completed_day")
        if kind == "learn":
            if not str(track.get("learner", "")).strip() or not str(track.get("skill", "")).strip():
                problems.append(f"{label}: обучение без learner/skill")
        if kind == "student":
            if not str(track.get("learner", "")).strip() or not str(track.get("teacher", "")).strip() or not str(track.get("skill", "")).strip():
                problems.append(f"{label}: ученик без learner/teacher/skill")
            talent = track.get("talent", 0)
            if not isinstance(talent, int) or not 1 <= talent <= 3:
                problems.append(f"{label}: талант должен быть 1..3")
        logs = track.get("logs", [])
        if not isinstance(logs, list):
            problems.append(f"{label}: logs должен быть списком")

    seen_decisions: set[str] = set()
    for decision in decisions:
        if not isinstance(decision, dict):
            problems.append("решение не объект")
            continue
        did = str(decision.get("id", ""))
        label = did or "?"
        if not did:
            problems.append("решение без id")
        elif did in seen_decisions:
            problems.append(f"{label}: повтор id решения")
        seen_decisions.add(did)
        if not isinstance(decision.get("day"), int):
            problems.append(f"{label}: day должен быть целым")
        if not str(decision.get("title", "")).strip():
            problems.append(f"{label}: пустой title решения")
        if not str(decision.get("choice", "")).strip():
            problems.append(f"{label}: пустой choice решения")
    return problems


def command_check(_: argparse.Namespace) -> None:
    day, _, path = campaign_context()
    if not path.exists():
        print("OK: world.json ещё не создан — треков 0, решений 0.")
        return
    try:
        state = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        die(f"не читается {path}: {exc}")
    problems = validate_state(state)
    if problems:
        print(f"ошибки: {len(problems)}")
        for problem in problems:
            print(f"  - {problem}")
        raise SystemExit(1)
    tracks = state.get("tracks", [])
    decisions = state.get("decisions", [])
    print(f"OK: треков {len(tracks)}, решений {len(decisions)}.")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Развитие мира D&D: стройки, обучение, ученики, решения.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("brief", help="Короткая сводка для хода (автосинк по дню кампании).")
    p.set_defaults(func=command_brief)

    p = sub.add_parser("show", help="Полная сводка развития; show <id> — карточка трека с журналом.")
    p.add_argument("id", nargs="?", default=None, help="ID трека для подробной карточки.")
    p.add_argument("--all", action="store_true", help="Показать все завершённые треки и решения.")
    p.set_defaults(func=command_show)

    p = sub.add_parser("check", help="Проверить world.json.")
    p.set_defaults(func=command_check)

    p = sub.add_parser("project", help="Стройка, дело или реформа.")
    project_sub = p.add_subparsers(dest="project_cmd", required=True)
    p_add = project_sub.add_parser("add", help="Начать стройку/дело по решению игрока.")
    p_add.add_argument("id")
    p_add.add_argument("--title", required=True)
    p_add.add_argument("--kind", choices=["build", "project"], default="build")
    p_add.add_argument("--place", default="")
    p_add.add_argument("--owner", default="")
    p_add.add_argument("--segments", type=int, default=4)
    p_add.add_argument("--pace-days", dest="pace_days", type=int, default=7,
                       help="Дней на сегмент; 0 = только вручную.")
    p_add.add_argument("--effect", default="", help="Что меняется в мире по завершении.")
    p_add.add_argument("--cost", default="")
    p_add.add_argument("--needs", default="")
    p_add.add_argument("--source", default="")
    p_add.add_argument("--tags", default="")
    p_add.set_defaults(func=command_project_add)

    p = sub.add_parser("training", help="Обучение героя/спутника ремеслу или навыку.")
    training_sub = p.add_subparsers(dest="training_cmd", required=True)
    p_add = training_sub.add_parser("add", help="Начать обучение.")
    p_add.add_argument("id")
    p_add.add_argument("--who", required=True, help="Кто учится.")
    p_add.add_argument("--skill", required=True, help="Чему учится.")
    p_add.add_argument("--teacher", default="")
    p_add.add_argument("--title", default="")
    p_add.add_argument("--segments", type=int, default=4)
    p_add.add_argument("--pace-days", dest="pace_days", type=int, default=0,
                       help="0 = по сценам/действиям игрока; >0 = авто по дням.")
    p_add.add_argument("--effect", default="")
    p_add.add_argument("--source", default="")
    p_add.add_argument("--tags", default="")
    p_add.add_argument("--npc", default="", help="ID досье НПС в campaign/npcs для авто-лога этапов.")
    p_add.set_defaults(func=command_training_add)

    p = sub.add_parser("student", help="Ученик/подмастерье.")
    student_sub = p.add_subparsers(dest="student_cmd", required=True)
    p_add = student_sub.add_parser("add", help="Взять ученика (по решению игрока).")
    p_add.add_argument("id")
    p_add.add_argument("--name", required=True, help="Имя ученика.")
    p_add.add_argument("--skill", required=True, help="Ремесло/наука.")
    p_add.add_argument("--teacher", required=True, help="Кто учит.")
    p_add.add_argument("--title", default="")
    p_add.add_argument("--talent", type=int, default=2, help="1..3 — темп и потолок в сценах.")
    p_add.add_argument("--motive", default="")
    p_add.add_argument("--segments", type=int, default=4)
    p_add.add_argument("--pace-days", dest="pace_days", type=int, default=14,
                       help="Дней на сегмент; 0 = только вручную.")
    p_add.add_argument("--effect", default="")
    p_add.add_argument("--source", default="")
    p_add.add_argument("--tags", default="")
    p_add.add_argument("--npc", default="", help="ID досье ученика в campaign/npcs для авто-лога этапов.")
    p_add.set_defaults(func=command_student_add)

    p = sub.add_parser("advance", help="Продвинуть трек вручную (сцена, практика, вложение).")
    p.add_argument("id")
    p.add_argument("n", nargs="?", type=int, default=1)
    p.add_argument("--reason", required=True)
    p.set_defaults(func=command_advance)

    p = sub.add_parser("gate", help="Добавить ворота-выбор на будущем сегменте.")
    p.add_argument("id")
    p.add_argument("--at", type=int, required=True)
    p.add_argument("--text", required=True)
    p.set_defaults(func=command_gate)

    p = sub.add_parser("resolve", help="Разрешить достигнутые ворота выбором игрока.")
    p.add_argument("id")
    p.add_argument("--choice", required=True)
    p.add_argument("--effect", default="")
    p.add_argument("--reason", default="")
    p.set_defaults(func=command_resolve)

    p = sub.add_parser("decide", help="Записать решение игрока, меняющее мир.")
    p.add_argument("--title", required=True)
    p.add_argument("--choice", required=True)
    p.add_argument("--effect", default="")
    p.add_argument("--cost", default="")
    p.add_argument("--reason", default="")
    p.add_argument("--tags", default="")
    p.set_defaults(func=command_decide)

    p = sub.add_parser("pause", help="Поставить трек на паузу.")
    p.add_argument("id")
    p.add_argument("--reason", required=True)
    p.set_defaults(func=command_pause)

    p = sub.add_parser("resume", help="Вернуть трек с паузы.")
    p.add_argument("id")
    p.set_defaults(func=command_resume)

    p = sub.add_parser("abandon", help="Закрыть трек как заброшенный.")
    p.add_argument("id")
    p.add_argument("--reason", required=True)
    p.set_defaults(func=command_abandon)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
