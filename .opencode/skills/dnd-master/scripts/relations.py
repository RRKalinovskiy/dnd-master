#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""relations.py — граф связей между персонажами мира (родня, дружба, романтика, союзы).

Один факт — одно место: родство, дружба, наставничество, брак и триада живут
здесь, в relations.json рядом с campaign.json. Отношение к герою (campaign.py
npc attitude, npc.py att) и романтическая динамика (npc.py romance) — отдельные
слои; они не заменяют связи между НПС.

Примеры:
    py -3 relations.py init --scan
    py -3 relations.py add-person kelmo --name "Кэлмо" --kind npc
    py -3 relations.py link kelmo tavven --type father --a-role отец --b-role сын --day 1437 --note "родной отец"
    py -3 relations.py link tavven essa --type friend --day 1444
    py -3 relations.py wedding --members teo lirrael selina --day 1240 --place "Сад" \
        --note "Триада: три чашки" --kind triad
    py -3 relations.py union-end wedding-1240-teo-lirrael-selina --day 1300 --reason "развод"
    py -3 relations.py for "Таввен"
    py -3 relations.py check
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

SCHEMA = 1
STATUSES = ("active", "estranged", "broken", "ended", "planned")
STATUS_LABELS = {
    "active": "активно",
    "estranged": "в ссоре/отчуждены",
    "broken": "разорвано",
    "ended": "завершено",
    "planned": "готовится",
}
UNION_KINDS = ("marriage", "triad", "partnership", "betrothal")
UNION_LABELS = {
    "marriage": "брак",
    "triad": "триада",
    "partnership": "союз",
    "betrothal": "помолвка",
}
GENDER_ALIASES = {
    "м": "м", "муж": "м", "мужской": "м", "мужчина": "м", "m": "м", "male": "м", "он": "м",
    "ж": "ж", "жен": "ж", "женский": "ж", "женщина": "ж", "f": "ж", "female": "ж", "она": "ж",
    "ср": "ср", "средний": "ср", "небинарный": "ср", "nb": "ср", "n": "ср", "оно": "ср", "они": "ср",
    "?": "?", "неизвестно": "?", "не указан": "?", "unknown": "?", "u": "?",
}
GENDER_LABELS = {"м": "м (он)", "ж": "ж (она)", "ср": "ср", "?": "?"}


def normalize_gender(value):
    if value is None:
        return ""
    raw = str(value).strip().lower().replace("ё", "е")
    if not raw:
        return ""
    return GENDER_ALIASES.get(raw)

# type -> (a_role, b_role, group, symmetric)
TYPE_DEFAULTS = {
    "friend": ("друг", "друг", "friendship", True),
    "best_friend": ("близкий друг", "близкий друг", "friendship", True),
    "ally": ("союзник", "союзник", "politics", True),
    "rival": ("соперник", "соперник", "politics", True),
    "enemy": ("враг", "враг", "politics", True),
    "colleague": ("коллега", "коллега", "work", True),
    "neighbor": ("сосед", "сосед", "other", True),
    "spouse": ("супруг(а)", "супруг(а)", "romance", True),
    "partner": ("партнёр", "партнёр", "romance", True),
    "lover": ("возлюбленный(ая)", "возлюбленный(ая)", "romance", True),
    "betrothed": ("жених/невеста", "жених/невеста", "romance", True),
    "sibling": ("брат или сестра", "брат или сестра", "family", True),
    "brother": ("брат", "брат", "family", True),
    "sister": ("сестра", "сестра", "family", True),
    "grandfather": ("дед", "внук/внучка", "family", False),
    "grandmother": ("бабка", "внук/внучка", "family", False),
    "grandparent": ("дед или бабка", "внук или внучка", "family", False),
    "grandson": ("внук", "дед/бабка", "family", False),
    "granddaughter": ("внучка", "дед/бабка", "family", False),
    "grandchild": ("внук/внучка", "дед/бабка", "family", False),
    "uncle": ("дядя", "племянник/племянница", "family", False),
    "aunt": ("тётя", "племянник/племянница", "family", False),
    "nephew": ("племянник", "дядя/тётя", "family", False),
    "niece": ("племянница", "дядя/тётя", "family", False),
    "liege": ("правитель", "подданный", "politics", False),
    "vassal": ("подданный", "правитель", "politics", False),
    "father": ("отец", "ребёнок", "family", False),
    "mother": ("мать", "ребёнок", "family", False),
    "parent": ("родитель", "ребёнок", "family", False),
    "son": ("сын", "родитель", "family", False),
    "daughter": ("дочь", "родитель", "family", False),
    "child": ("ребёнок", "родитель", "family", False),
    "mentor": ("наставник", "ученик", "work", False),
    "student": ("ученик", "наставник", "work", False),
    "servant": ("слуга", "господин", "work", False),
    "master": ("господин", "слуга", "work", False),
    "guardian": ("опекун", "подопечный", "family", False),
    "ward": ("подопечный", "опекун", "family", False),
    "other": ("связь", "связь", "other", True),
}
SYMMETRIC_TYPES = {t for t, d in TYPE_DEFAULTS.items() if d[3]}
ID_RE = re.compile(r"^[^\s]+$")


def die(message: str) -> None:
    print(f"ошибка: {message}", file=sys.stderr)
    raise SystemExit(2)


def resolve_paths() -> tuple[Path, Path]:
    env = os.environ.get("DND_STATE")
    if env:
        camp = Path(env).expanduser().resolve()
        return camp, camp.parent / "relations.json"
    env = os.environ.get("CAMPAIGN_DIR")
    if env:
        campdir = Path(env).expanduser().resolve()
        for cand in (campdir.parent / "state" / "campaign.json", campdir / "campaign.json"):
            if cand.exists():
                return cand, cand.parent / "relations.json"
    here = Path.cwd().resolve()
    for d in (here, *here.parents):
        cand = d / "state" / "campaign.json"
        if cand.exists():
            return cand, cand.parent / "relations.json"
    die("не найден campaign.json — задай DND_STATE/CAMPAIGN_DIR или запусти из корня кампании")


def load_campaign(camp_path: Path) -> dict:
    try:
        data = json.loads(camp_path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError) as exc:
        die(f"не читается {camp_path}: {exc}")
    return {}


def current_day(camp_path: Path) -> int:
    data = load_campaign(camp_path)
    day = (data.get("calendar") or {}).get("day")
    return int(day) if isinstance(day, int) else 1


def campaign_name(camp_path: Path, data: dict | None = None) -> str:
    data = data if data is not None else load_campaign(camp_path)
    meta = data.get("meta") or {}
    return str(meta.get("campaign") or meta.get("name") or camp_path.parent.parent.name or "кампания")


def find_campaign_dir(camp_path: Path) -> Path | None:
    env = os.environ.get("CAMPAIGN_DIR")
    if env:
        p = Path(env).expanduser().resolve()
        if (p / "npcs").exists() or (p / "campaign.json").exists():
            return p
    cand = camp_path.parent.parent / "campaign"
    if (cand / "npcs").exists():
        return cand
    return None


def new_state(name: str) -> dict:
    return {
        "schema": SCHEMA,
        "meta": {"campaign": name, "updated": date.today().isoformat()},
        "people": {},
        "edges": [],
        "unions": [],
    }


def load_state(path: Path, name: str) -> dict:
    if not path.exists():
        die(f"нет {path} — создай: relations.py init --scan")
    try:
        state = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        die(f"не читается {path}: {exc}")
    if not isinstance(state, dict):
        die(f"{path}: корень JSON должен быть объектом")
    state.setdefault("schema", SCHEMA)
    state.setdefault("meta", {}).setdefault("campaign", name)
    state.setdefault("people", {})
    state.setdefault("edges", [])
    state.setdefault("unions", [])
    if not isinstance(state["people"], dict) or not isinstance(state["edges"], list) or not isinstance(state["unions"], list):
        die(f"{path}: people должен быть объектом, edges и unions — списками")
    return state


def save_state(path: Path, state: dict, name: str) -> None:
    state["schema"] = SCHEMA
    meta = state.setdefault("meta", {})
    meta["campaign"] = name
    meta["updated"] = date.today().isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def norm_ref(value: str) -> str:
    return " ".join(str(value).strip().split())


def find_person(state: dict, ref: str) -> str | None:
    ref = norm_ref(ref)
    people = state.get("people", {})
    if ref in people:
        return ref
    cf = ref.casefold()
    matches = []
    for pid, person in people.items():
        names = [pid, person.get("name", ""), *(person.get("aliases") or [])]
        if any(norm_ref(str(x)).casefold() == cf for x in names if str(x).strip()):
            matches.append(pid)
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        die(f"«{ref}» подходит к нескольким: {', '.join(matches)} — уточни id")
    return None


def require_person(state: dict, ref: str) -> str:
    pid = find_person(state, ref)
    if pid is None:
        die(f"нет человека «{ref}» — добавь: relations.py add-person <id> --name \"{ref}\"")
    return pid


def scan_people(camp_path: Path, state: dict) -> int:
    added = 0
    camp = load_campaign(camp_path)

    def ensure(pid: str, name: str, kind: str = "npc", dossier_id: str | None = None,
               gender: str = "") -> None:
        nonlocal added
        g = normalize_gender(gender) or ""
        existing = find_person(state, pid) or find_person(state, name)
        if existing:
            p = state["people"][existing]
            if dossier_id and not p.get("dossier_id"):
                p["dossier_id"] = dossier_id
            if g and not p.get("gender"):
                p["gender"] = g
            return
        entry = {"name": name or pid, "kind": kind, "aliases": []}
        if dossier_id:
            entry["dossier_id"] = dossier_id
        if g:
            entry["gender"] = g
        state["people"][pid] = entry
        added += 1

    for member in camp.get("party", []):
        if isinstance(member, dict) and member.get("name"):
            ensure(str(member["name"]), str(member["name"]), "pc", gender=str(member.get("gender") or ""))
    for npc in camp.get("npcs", []):
        if isinstance(npc, dict) and npc.get("name"):
            ensure(str(npc["name"]), str(npc["name"]), "npc", gender=str(npc.get("gender") or ""))
    campdir = find_campaign_dir(camp_path)
    if campdir and (campdir / "npcs").exists():
        for p in sorted((campdir / "npcs").glob("*.json")):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            nid = str(d.get("id") or p.stem)
            name = str(d.get("name") or nid)
            ensure(nid, name, str(d.get("kind") or "npc"), dossier_id=nid,
                   gender=str(d.get("gender") or ""))
    return added


def find_edge(state: dict, a: str, b: str, etype: str) -> dict | None:
    if etype in SYMMETRIC_TYPES and a > b:
        a, b = b, a
    for edge in state.get("edges", []):
        if edge.get("type") != etype:
            continue
        ea, eb = edge.get("a"), edge.get("b")
        if etype in SYMMETRIC_TYPES and str(ea) > str(eb):
            ea, eb = eb, ea
        if ea == a and eb == b:
            return edge
    return None


def default_roles(etype: str) -> tuple[str, str, str]:
    if etype in TYPE_DEFAULTS:
        ar, br, grp, _ = TYPE_DEFAULTS[etype]
        return ar, br, grp
    return "", "", "other"


def upsert_edge(
    state: dict,
    a: str,
    b: str,
    etype: str,
    *,
    a_role: str | None = None,
    b_role: str | None = None,
    role: str | None = None,
    group: str | None = None,
    status: str = "active",
    day: int = 1,
    note: str = "",
    union: str | None = None,
    action: str = "link",
) -> dict:
    if status not in STATUSES:
        die(f"статус должен быть одним из: {', '.join(STATUSES)}")
    ar_def, br_def, grp_def = default_roles(etype)
    if role:
        ar, br = role, role
    else:
        ar = a_role or ar_def
        br = b_role or br_def
    if not ar or not br:
        die(f"для типа «{etype}» укажи --a-role и --b-role (или --role)")
    if etype in SYMMETRIC_TYPES and a > b:
        a, b = b, a
        ar, br = br, ar
    existing = find_edge(state, a, b, etype)
    if existing is None:
        existing = {
            "a": a,
            "b": b,
            "type": etype,
            "a_role": ar,
            "b_role": br,
            "group": group or grp_def,
            "status": status,
            "since_day": day,
            "note": note or "",
            "history": [],
        }
        state.setdefault("edges", []).append(existing)
    else:
        existing.update({
            "a": a,
            "b": b,
            "a_role": ar,
            "b_role": br,
            "group": group or existing.get("group") or grp_def,
            "status": status,
        })
        if note:
            existing["note"] = note
        if day:
            existing.setdefault("since_day", day)
    if union:
        existing["union"] = union
    existing.setdefault("history", []).append({
        "day": day,
        "action": action,
        "status": status,
        "note": note or "",
    })
    return existing


def edge_line(state: dict, edge: dict) -> str:
    people = state.get("people", {})
    label = lambda pid: (people.get(pid) or {}).get("name") or pid  # noqa: E731
    status = edge.get("status", "active")
    line = (
        f"{label(edge.get('a'))} — {edge.get('a_role', edge.get('type'))}, "
        f"{label(edge.get('b'))} — {edge.get('b_role', edge.get('type'))}: "
        f"{edge.get('type')} · {STATUS_LABELS.get(status, status)}"
    )
    if edge.get("since_day"):
        line += f" · с дня {edge['since_day']}"
    if edge.get("union"):
        line += f" · союз {edge['union']}"
    if edge.get("note"):
        line += f" — {edge['note']}"
    return line


def person_view(state: dict, pid: str, *, with_header: bool = True) -> list[str]:
    people = state.get("people", {})
    person = people.get(pid) or {}
    label = lambda x: (people.get(x) or {}).get("name") or x  # noqa: E731
    out: list[str] = []
    if with_header:
        headline = f"# {person.get('name') or pid} ({pid})"
        if person.get("gender"):
            headline += " · пол: " + GENDER_LABELS.get(person.get("gender"), str(person["gender"]))
        if person.get("alive") is False:
            headline += " · умер(ла)" + (f", день {person['died_day']}" if person.get("died_day") else "")
        out.append(headline)
    links: list[str] = []
    for edge in state.get("edges", []):
        if edge.get("a") == pid and edge.get("b") in people:
            other = edge["b"]
            role = edge.get("b_role") or edge.get("type")
        elif edge.get("b") == pid and edge.get("a") in people:
            other = edge["a"]
            role = edge.get("a_role") or edge.get("type")
        else:
            continue
        status = edge.get("status", "active")
        bit = f"{label(other)} — {role}"
        if status != "active":
            bit += f" [{STATUS_LABELS.get(status, status)}]"
        if edge.get("since_day"):
            bit += f" (с дня {edge['since_day']})"
        if edge.get("union"):
            bit += f" [союз {edge['union']}]"
        if edge.get("note"):
            bit += f" — {edge['note']}"
        links.append(bit)
    if links:
        out.append("Связи: " + "; ".join(links))
    else:
        out.append("Связи: —")
    unions = [u for u in state.get("unions", []) if pid in (u.get("members") or [])]
    if unions:
        bits = []
        for union in unions:
            members = [label(x) for x in union.get("members", []) if x != pid]
            kind = UNION_LABELS.get(union.get("kind"), union.get("kind"))
            status = STATUS_LABELS.get(union.get("status"), union.get("status"))
            line = f"{kind} ({union.get('id', '?')}; с дня {union.get('since_day', '—')}; {status}) с {', '.join(members)}"
            if union.get("place"):
                line += f", место: {union['place']}"
            if union.get("note"):
                line += f" — {union['note']}"
            bits.append(line)
        out.append("Союзы: " + "; ".join(bits))
    return out


def cmd_init(args: argparse.Namespace) -> int:
    camp_path, path = resolve_paths()
    camp = load_campaign(camp_path)
    name = campaign_name(camp_path, camp)
    if path.exists():
        print(f"Граф уже есть: {path} (ничего не менял).")
        if args.scan:
            state = load_state(path, name)
            added = scan_people(camp_path, state)
            save_state(path, state, name)
            print(f"Добавлено людей из кампании: {added}.")
        return 0
    state = new_state(name)
    added = scan_people(camp_path, state) if args.scan else 0
    save_state(path, state, name)
    print(f"Создан граф связей: {path}; людей: {len(state['people'])}" + (f" (из кампании: {added})." if args.scan else "."))
    return 0


def cmd_add_person(args: argparse.Namespace) -> int:
    camp_path, path = resolve_paths()
    name = campaign_name(camp_path)
    state = load_state(path, name)
    pid = norm_ref(args.id)
    if not pid or not ID_RE.match(pid):
        die("id человека — одно слово без пробелов")
    gender = normalize_gender(args.gender) if args.gender is not None else ""
    if args.gender is not None and not gender:
        die(f"пол «{args.gender}»: допустимо м, ж, ср или ? (или мужской/женский/неизвестно)")
    person = state["people"].setdefault(
        pid, {"name": args.name or pid, "kind": args.kind or "npc", "aliases": []}
    )
    if args.name:
        person["name"] = args.name
    if args.kind:
        person["kind"] = args.kind
    if args.dossier_id:
        person["dossier_id"] = args.dossier_id
    if gender:
        person["gender"] = gender
    for alias in (args.alias or []):
        alias = norm_ref(alias)
        if alias and alias not in person.setdefault("aliases", []):
            person["aliases"].append(alias)
    if args.note is not None:
        person["note"] = args.note
    if args.alive:
        person["alive"] = True
        person.pop("died_day", None)
    if args.died_day is not None:
        person["alive"] = False
        person["died_day"] = int(args.died_day)
    save_state(path, state, name)
    print(f"Человек: {person.get('name')} ({pid})")
    return 0


def cmd_link(args: argparse.Namespace) -> int:
    camp_path, path = resolve_paths()
    name = campaign_name(camp_path)
    state = load_state(path, name)
    a = require_person(state, args.a)
    b = require_person(state, args.b)
    if a == b:
        die("нельзя связать человека с самим собой")
    day = args.day if args.day is not None else current_day(camp_path)
    edge = upsert_edge(
        state, a, b, args.type,
        a_role=args.a_role, b_role=args.b_role, role=args.role,
        group=args.group, status=args.status, day=day, note=args.note or "",
    )
    save_state(path, state, name)
    print("Связь: " + edge_line(state, edge))
    return 0


def cmd_unlink(args: argparse.Namespace) -> int:
    camp_path, path = resolve_paths()
    name = campaign_name(camp_path)
    state = load_state(path, name)
    a = require_person(state, args.a)
    b = require_person(state, args.b)
    if args.type:
        edge = find_edge(state, a, b, args.type)
    else:
        matches = [e for e in state.get("edges", []) if {e.get("a"), e.get("b")} == {a, b}]
        edge = matches[0] if len(matches) == 1 else None
        if len(matches) > 1:
            die("между ними несколько связей — укажи --type")
    if edge is None:
        die(f"связь {a} ↔ {b} не найдена")
    day = args.day if args.day is not None else current_day(camp_path)
    status = args.status
    if status not in ("estranged", "broken", "ended"):
        die("--status должен быть estranged | broken | ended")
    edge["status"] = status
    edge.setdefault("history", []).append({"day": day, "action": "unlink", "status": status, "note": args.reason})
    if args.reason:
        edge["note"] = args.reason
    save_state(path, state, name)
    print("Связь: " + edge_line(state, edge))
    return 0


def cmd_wedding(args: argparse.Namespace) -> int:
    camp_path, path = resolve_paths()
    name = campaign_name(camp_path)
    state = load_state(path, name)
    members = []
    for ref in args.members:
        pid = require_person(state, ref)
        if pid not in members:
            members.append(pid)
    if len(members) < 2:
        die("нужно минимум два участника союза")
    day = args.day if args.day is not None else current_day(camp_path)
    kind = args.kind or ("triad" if len(members) >= 3 else "marriage")
    if kind not in UNION_KINDS:
        die(f"вид союза: {', '.join(UNION_KINDS)}")
    uid = args.id or f"{kind}-{day}-" + "-".join(members)
    if any(u.get("id") == uid for u in state.get("unions", [])):
        die(f"союз с id «{uid}» уже есть")
    union = {
        "id": uid,
        "kind": kind,
        "members": members,
        "since_day": day,
        "status": "active",
        "place": args.place or "",
        "note": args.note or "",
        "witnesses": list(args.witness or []),
        "auto_edges": not args.no_auto,
        "history": [{"day": day, "action": "wedding" if kind in ("marriage", "triad") else "union", "note": args.note or ""}],
    }
    state.setdefault("unions", []).append(union)
    if not args.no_auto:
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                upsert_edge(
                    state, members[i], members[j], "spouse",
                    a_role=args.a_role or "супруг(а)", b_role=args.b_role or "супруг(а)",
                    group="romance", status="active", day=day,
                    note="", union=uid, action="wedding",
                )
    save_state(path, state, name)
    people = state["people"]
    names = ", ".join((people.get(m) or {}).get("name") or m for m in members)
    print(f"Союз: {UNION_LABELS.get(kind, kind)} ({uid}) — {names}; с дня {day}; {(args.place or 'место не указано')}.")
    if args.no_auto:
        print("Автосвязи не создавались; добавь явные связи через relations.py link.")
    else:
        print("Супружеские связи добавлены для всех пар; прежние родственные и дружеские связи сохранены.")
    return 0


def cmd_union_end(args: argparse.Namespace) -> int:
    camp_path, path = resolve_paths()
    name = campaign_name(camp_path)
    state = load_state(path, name)
    union = next((u for u in state.get("unions", []) if u.get("id") == args.id), None)
    if union is None:
        die(f"союз «{args.id}» не найден")
    day = args.day if args.day is not None else current_day(camp_path)
    union["status"] = "ended"
    union.setdefault("history", []).append({"day": day, "action": "end", "status": "ended", "note": args.reason})
    for edge in state.get("edges", []):
        if edge.get("union") == args.id and edge.get("type") == "spouse" and edge.get("status") != "ended":
            edge["status"] = "ended"
            edge.setdefault("history", []).append({"day": day, "action": "union-end", "status": "ended", "note": args.reason})
    save_state(path, state, name)
    print(f"Союз {args.id} завершён с дня {day}: {args.reason}")
    print("Супружеские связи помечены как ended; дружба, родство и прочие связи сохранены.")
    return 0


def cmd_for(args: argparse.Namespace) -> int:
    camp_path, path = resolve_paths()
    name = campaign_name(camp_path)
    state = load_state(path, name)
    pid = require_person(state, args.id)
    print("\n".join(person_view(state, pid)))
    return 0


def cmd_show(_: argparse.Namespace) -> int:
    camp_path, path = resolve_paths()
    name = campaign_name(camp_path)
    state = load_state(path, name)
    print(f"# Связи мира — {name}")
    print(f"Файл: {path}")
    print(f"Людей: {len(state.get('people', {}))} · связей: {len(state.get('edges', []))} · союзов: {len(state.get('unions', []))}")
    if state.get("edges"):
        print("\n## Связи")
        for edge in state.get("edges", []):
            print("  - " + edge_line(state, edge))
    if state.get("unions"):
        print("\n## Союзы")
        people = state.get("people", {})
        for union in state.get("unions", []):
            names = ", ".join((people.get(m) or {}).get("name") or m for m in union.get("members", []))
            print(f"  - {union.get('id')}: {UNION_LABELS.get(union.get('kind'), union.get('kind'))} · {names} · "
                  f"{STATUS_LABELS.get(union.get('status'), union.get('status'))} · с дня {union.get('since_day', '—')}"
                  + (f" · {union.get('place')}" if union.get('place') else "")
                  + (f" — {union.get('note')}" if union.get('note') else ""))
    return 0


def validate_state(state: dict) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    people = state.get("people")
    if not isinstance(people, dict):
        errors.append("people должен быть объектом")
        people = {}
    edges = state.get("edges")
    if not isinstance(edges, list):
        errors.append("edges должен быть списком")
        edges = []
    unions = state.get("unions")
    if not isinstance(unions, list):
        errors.append("unions должен быть списком")
        unions = []
    for pid, person in people.items():
        if not isinstance(person, dict):
            errors.append(f"человек {pid}: должен быть объектом")
            continue
        if not person.get("name"):
            errors.append(f"человек {pid}: нет name")
        if person.get("gender") and person.get("gender") not in GENDER_LABELS:
            errors.append(f"человек {pid}: пол {person.get('gender')!r} — допустимо м, ж, ср или ?")
        if "alive" in person and not isinstance(person.get("alive"), bool):
            errors.append(f"человек {pid}: alive должен быть true/false")
        if "died_day" in person and not isinstance(person.get("died_day"), int):
            errors.append(f"человек {pid}: died_day должен быть числом")
    seen: set[tuple] = set()
    for idx, edge in enumerate(edges, 1):
        if not isinstance(edge, dict):
            errors.append(f"связь #{idx}: не объект")
            continue
        a, b, etype = edge.get("a"), edge.get("b"), edge.get("type")
        label = f"{a or '?'}↔{b or '?'} ({etype or '?'})"
        if a not in people:
            errors.append(f"{label}: нет человека a={a!r}")
        if b not in people:
            errors.append(f"{label}: нет человека b={b!r}")
        if a == b:
            errors.append(f"{label}: связь с самим собой")
        if not isinstance(etype, str) or not etype:
            errors.append(f"{label}: нет type")
        if not edge.get("a_role") or not edge.get("b_role"):
            errors.append(f"{label}: пустые роли a_role/b_role")
        if edge.get("status") not in STATUSES:
            errors.append(f"{label}: неверный статус {edge.get('status')!r}")
        if not isinstance(edge.get("since_day"), int):
            errors.append(f"{label}: since_day должен быть числом")
        key = (a, b, etype)
        if etype in SYMMETRIC_TYPES and isinstance(a, str) and isinstance(b, str) and a > b:
            key = (b, a, etype)
        if key in seen:
            errors.append(f"{label}: дубль связи")
        seen.add(key)
        for h in edge.get("history") or []:
            if not isinstance(h.get("day"), int):
                errors.append(f"{label}: запись истории без дня")
    union_ids: set[str] = set()
    for union in unions:
        if not isinstance(union, dict):
            errors.append("союз не объект")
            continue
        uid = union.get("id")
        if not uid:
            errors.append("союз без id")
        elif uid in union_ids:
            errors.append(f"дубль союза: {uid}")
        union_ids.add(str(uid or ""))
        members = union.get("members")
        if not isinstance(members, list) or len(set(members)) < 2:
            errors.append(f"союз {uid}: нужно минимум два разных members")
            members = []
        for m in members:
            if m not in people:
                errors.append(f"союз {uid}: нет человека {m!r}")
        if union.get("kind") not in UNION_KINDS:
            errors.append(f"союз {uid}: неверный kind {union.get('kind')!r}")
        if union.get("status") not in STATUSES:
            errors.append(f"союз {uid}: неверный статус {union.get('status')!r}")
        if not isinstance(union.get("since_day"), int):
            errors.append(f"союз {uid}: since_day должен быть числом")
        if union.get("status") == "active" and union.get("auto_edges", True):
            for i in range(len(members)):
                for j in range(i + 1, len(members)):
                    e = find_edge(state, members[i], members[j], "spouse")
                    if not e or e.get("status") != "active" or e.get("union") != uid:
                        errors.append(f"союз {uid}: нет активной связи spouse с union={uid} для {members[i]}↔{members[j]}")
    return errors, warnings


def cmd_check(_: argparse.Namespace) -> int:
    camp_path, path = resolve_paths()
    name = campaign_name(camp_path)
    state = load_state(path, name)
    errors, warnings = validate_state(state)
    if errors:
        print(f"Ошибки графа связей ({path}):")
        for error in errors:
            print(" -", error)
        raise SystemExit(1)
    for warning in warnings:
        print("Предупреждение:", warning)
    print(f"OK: {len(state.get('people', {}))} людей, {len(state.get('edges', []))} связей, {len(state.get('unions', []))} союзов.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Граф связей между персонажами: родня, дружба, союзы, свадьбы.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="создать relations.json рядом с campaign.json; --scan добавить людей из кампании и досье")
    p.add_argument("--scan", action="store_true", help="добавить людей из campaign.json и campaign/npcs/*.json")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("add-person", help="добавить или обновить человека")
    p.add_argument("id")
    p.add_argument("--name")
    p.add_argument("--kind", default=None, choices=["pc", "npc"])
    p.add_argument("--gender", help="м | ж | ср | ? (для согласования в сценах)")
    p.add_argument("--alias", action="append")
    p.add_argument("--dossier-id")
    p.add_argument("--note")
    p.add_argument("--alive", action="store_true", help="помечен как живой (снять died_day)")
    p.add_argument("--died-day", type=int, help="день смерти; персонаж помечается умершим")
    p.set_defaults(func=cmd_add_person)

    p = sub.add_parser("link", help="задать связь (роль A и роль B)")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--type", required=True, help="father, mother, parent, son, daughter, sibling, brother, sister, friend, spouse, partner, lover, ally, rival, mentor, student…")
    p.add_argument("--a-role", help="кто A по отношению к B (например, отец, брат, друг)")
    p.add_argument("--b-role", help="кто B по отношению к A (например, сын, сестра, друг)")
    p.add_argument("--role", help="одна роль для обоих (симметричная связь)")
    p.add_argument("--group", choices=["family", "friendship", "romance", "work", "politics", "other"])
    p.add_argument("--status", choices=STATUSES, default="active")
    p.add_argument("--day", type=int)
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_link)

    p = sub.add_parser("unlink", help="пометить связь как estranged/broken/ended (не удаляя родство)")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--type")
    p.add_argument("--status", default="estranged", choices=["estranged", "broken", "ended"])
    p.add_argument("--day", type=int)
    p.add_argument("--reason", default="")
    p.set_defaults(func=cmd_unlink)

    p = sub.add_parser("wedding", aliases=["union"], help="записать свадьбу/союз: union + взаимные связи супругов (в т.ч. триада)")
    p.add_argument("--members", nargs="+", required=True)
    p.add_argument("--id")
    p.add_argument("--kind", choices=UNION_KINDS)
    p.add_argument("--day", type=int)
    p.add_argument("--place", default="")
    p.add_argument("--note", default="")
    p.add_argument("--witness", action="append")
    p.add_argument("--no-auto", action="store_true", help="не добавлять автосвязи spouse (добавь явные link)")
    p.add_argument("--a-role", help="роль первого участника в автосвязях")
    p.add_argument("--b-role", help="роль остальных участников в автосвязях")
    p.set_defaults(func=cmd_wedding)

    p = sub.add_parser("union-end", help="завершить союз (ended); прочие связи сохраняются")
    p.add_argument("id")
    p.add_argument("--day", type=int)
    p.add_argument("--reason", default="")
    p.set_defaults(func=cmd_union_end)

    p = sub.add_parser("for", help="показать все связи и союзы человека")
    p.add_argument("id")
    p.set_defaults(func=cmd_for)

    p = sub.add_parser("show", help="показать весь граф связей")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("check", help="проверить граф на дубли, сирот, неполные союзы")
    p.set_defaults(func=cmd_check)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    raise SystemExit(args.func(args))


if __name__ == "__main__":
    main()
