#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""map.py — узловая карта и фиксированное время переходов.

Хранит map.json рядом с campaign.json (или по DND_STATE): точки, рёбра с
временем в днях пути по режимам (пешком, верхом, обозом, кораблём) и
текущую точку. Время переходов не пересчитывается «на глаз»: маршрут
считается по записанным рёбрам, а мастер только читает итог.

  1 день пути = 8 часов хода; 0.125 = 1 час, 0.25 = 2 часа, 0.5 = 4 часа.

  py -3 map.py init
  py -3 map.py add-point silvermoon --name "Сильвермун" --kind city --note "..."
  py -3 map.py link silvermoon everlund --horse 5 --cart 7 --foot 7 --note "..."
  py -3 map.py link silvermoon everlund --portal 0.02 --note "портал: нужен ключ"
  py -3 map.py show
  py -3 map.py route silvermoon daggerford --mode horse
  py -3 map.py route silvermoon daggerford --mode horse --no-portals
  py -3 map.py go daggerford --from silvermoon --mode horse
  py -3 map.py here daggerford [--day-part утро]

Порталы — отдельные рёбра `--portal DAYS` (0 = мгновенно, 0.02 ≈ 10 мин):
в route/go они учитываются по умолчанию вместе с дорогами; `--no-portals`
исключает их (закрыты, нет ключа, проверить дорогу).
"""
from __future__ import annotations

import argparse
import heapq
import json
import math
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
HOURS_PER_DAY = 8
TRAVEL_MODES = ("foot", "horse", "cart", "ship")
MODES = TRAVEL_MODES + ("portal",)
MODE_LABELS = {
    "foot": "пешком",
    "horse": "верхом",
    "cart": "обозом",
    "ship": "кораблём",
    "portal": "портал",
}
DAY_PARTS = ("утро", "день", "вечер", "ночь")
ID_RE = re.compile(r"^[\w-]+$", re.UNICODE)


def die(message: str) -> None:
    print(f"ошибка: {message}", file=sys.stderr)
    raise SystemExit(2)


def positive_days(raw: str) -> float:
    try:
        value = float(raw.replace(",", "."))
    except ValueError:
        raise argparse.ArgumentTypeError(f"не число: {raw!r}")
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError(f"время должно быть > 0 дней: {raw!r}")
    return round(value, 4)


def nonnegative_days(raw: str) -> float:
    try:
        value = float(raw.replace(",", "."))
    except ValueError:
        raise argparse.ArgumentTypeError(f"не число: {raw!r}")
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError(f"время портала должно быть >= 0 дней: {raw!r}")
    return round(value, 4)


def campaign_context(require_day: bool = False) -> tuple[Path, Path, int | None, str]:
    env = os.environ.get("DND_STATE")
    camp = Path(env).expanduser().resolve() if env else (Path.cwd() / "state" / "campaign.json").resolve()
    if not camp.exists():
        die(f"нет {camp}. Задай DND_STATE (путь к campaign.json) или запусти из корня проекта.")
    try:
        data = json.loads(camp.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        die(f"не читается {camp}: {exc}")
    if not isinstance(data, dict):
        die(f"{camp}: корень JSON должен быть объектом")
    day = (data.get("calendar") or {}).get("day")
    if not isinstance(day, int) or day < 1:
        if require_day:
            die(f"в {camp} нет корректного calendar.day")
        day = None
    meta = data.get("meta") or {}
    name = meta.get("campaign") or meta.get("name") or data.get("name") or camp.parent.parent.name
    return camp, camp.with_name("map.json"), day, str(name)


def new_state(name: str) -> dict:
    return {
        "schema": SCHEMA,
        "meta": {"campaign": name, "updated": date.today().isoformat(), "unit": "1 день пути = 8 часов хода"},
        "current": None,
        "day_part": None,
        "points": {},
        "links": [],
    }


def load_state(path: Path, name: str) -> dict:
    if not path.exists():
        return new_state(name)
    try:
        state = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        die(f"не читается {path}: {exc}")
    if not isinstance(state, dict):
        die(f"{path}: корень JSON должен быть объектом")
    state.setdefault("schema", SCHEMA)
    state.setdefault("meta", {})
    state.setdefault("current", None)
    state.setdefault("day_part", None)
    state.setdefault("points", {})
    state.setdefault("links", [])
    if not isinstance(state["points"], dict) or not isinstance(state["links"], list):
        die(f"{path}: points должен быть объектом, links — списком")
    return state


def save_state(path: Path, state: dict, name: str) -> None:
    state["schema"] = SCHEMA
    meta = state.setdefault("meta", {})
    meta["campaign"] = name
    meta["updated"] = date.today().isoformat()
    meta.setdefault("unit", "1 день пути = 8 часов хода")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fmt_time(days: float) -> str:
    total_min = int(round(days * HOURS_PER_DAY * 60))
    if total_min <= 0:
        return "0 мин."
    d, rem = divmod(total_min, HOURS_PER_DAY * 60)
    h, m = divmod(rem, 60)
    parts = []
    if d:
        parts.append(f"{d} дн.")
    if h:
        parts.append(f"{h} ч.")
    if m:
        parts.append(f"{m} мин.")
    return " ".join(parts) if parts else "0 мин."


def fmt_days(days: float) -> str:
    clean = f"{days:.4f}".rstrip("0").rstrip(".")
    return clean if clean else "0"


def fmt_portal(days: float) -> str:
    return "мгновенно" if days == 0 else fmt_time(days)


def fmt_link(link: dict) -> str:
    parts = []
    for mode in MODES:
        value = link.get(mode)
        if not isinstance(value, (int, float)):
            continue
        if (mode == "portal" and value >= 0) or (mode != "portal" and value > 0):
            shown = fmt_portal(value) if mode == "portal" else fmt_time(value)
            parts.append(f"{MODE_LABELS[mode]} {shown}")
    if not parts:
        parts.append("время не задано")
    if link.get("oneway"):
        parts.append("только " + link.get("a", "?") + " → " + link.get("b", "?"))
    if link.get("note"):
        parts.append(f"заметка: {link['note']}")
    return ", ".join(parts)


def norm_id(value: str) -> str:
    value = value.strip()
    if not value or not ID_RE.match(value):
        die(f"некорректный id {value!r}: буквы/цифры/_/- без пробелов")
    return value


def require_point(state: dict, point_id: str) -> dict:
    point = state["points"].get(point_id)
    if not isinstance(point, dict):
        known = ", ".join(sorted(state["points"])) or "нет"
        die(f"нет точки {point_id!r}. Известные точки: {known}")
    return point


class Graph:
    def __init__(self, state: dict, mode: str, include_portals: bool = True):
        self.mode = mode
        self.include_portals = include_portals
        self.adj: dict[str, list[tuple[str, float, dict, str]]] = {}

        def add_edge(a: str, b: str, weight: float, link: dict, kind: str) -> None:
            self.adj.setdefault(a, []).append((b, float(weight), link, kind))
            if not link.get("oneway"):
                self.adj.setdefault(b, []).append((a, float(weight), link, kind))

        for link in state.get("links", []):
            if not isinstance(link, dict):
                continue
            a, b = link.get("a"), link.get("b")
            if not isinstance(a, str) or not isinstance(b, str):
                continue
            base = link.get(mode)
            if isinstance(base, (int, float)) and base > 0:
                add_edge(a, b, float(base), link, "road")
            if include_portals:
                portal = link.get("portal")
                if isinstance(portal, (int, float)) and portal >= 0:
                    add_edge(a, b, float(portal), link, "portal")

    def route(self, start: str, target: str, mode: str) -> tuple[float, list[dict], list[str]] | None:
        if start == target:
            return 0.0, [], [start]
        heap = [(0.0, start)]
        dist = {start: 0.0}
        prev: dict[str, tuple[str, dict, str] | None] = {start: None}
        while heap:
            cost, node = heapq.heappop(heap)
            if cost > dist.get(node, math.inf) + 1e-12:
                continue
            if node == target:
                break
            for nxt, weight, link, kind in self.adj.get(node, []):
                new_cost = cost + weight
                if new_cost + 1e-12 < dist.get(nxt, math.inf):
                    dist[nxt] = new_cost
                    prev[nxt] = (node, link, kind)
                    heapq.heappush(heap, (new_cost, nxt))
        if target not in dist:
            return None
        total = dist[target]
        steps: list[dict] = []
        path = [target]
        cur = target
        while cur != start:
            item = prev.get(cur)
            if not item:
                return None
            parent, link, kind = item
            value = link.get("portal", 0.0) if kind == "portal" else link.get(mode, 0.0)
            steps.append({"from": parent, "to": cur, "link": link, "kind": kind, "value": float(value)})
            path.append(parent)
            cur = parent
        steps.reverse()
        path.reverse()
        return total, steps, path


def cmd_init(args: argparse.Namespace, camp: Path, path: Path, day: int | None, name: str) -> int:
    if path.exists():
        print(f"Карта уже есть: {path}")
        return 0
    state = new_state(name)
    save_state(path, state, name)
    print(f"Создана карта: {path}")
    print("Дальше: add-point ... и link ...")
    return 0


def cmd_add_point(args: argparse.Namespace, camp: Path, path: Path, day: int | None, name: str) -> int:
    state = load_state(path, name)
    point_id = norm_id(args.id)
    existing = state["points"].get(point_id, {})
    if not isinstance(existing, dict):
        existing = {}
    entry = dict(existing)
    if args.name is not None:
        entry["name"] = args.name.strip()
    elif "name" not in entry:
        entry["name"] = point_id
    if args.kind is not None:
        entry["kind"] = args.kind.strip()
    if args.region is not None:
        entry["region"] = args.region.strip()
    if args.note is not None:
        entry["note"] = args.note.strip()
    state["points"][point_id] = entry
    save_state(path, state, name)
    verb = "обновлена" if existing else "добавлена"
    print(f"Точка {verb}: {point_id} — {entry['name']}")
    return 0


def cmd_link(args: argparse.Namespace, camp: Path, path: Path, day: int | None, name: str) -> int:
    state = load_state(path, name)
    a, b = norm_id(args.a), norm_id(args.b)
    if a == b:
        die("нельзя связать точку с самой собой")
    require_point(state, a)
    require_point(state, b)
    modes = {m: getattr(args, m) for m in TRAVEL_MODES if getattr(args, m) is not None}
    if getattr(args, "portal", None) is not None:
        modes["portal"] = args.portal
    if args.portal_off and args.portal is not None:
        die("нельзя одновременно --portal и --portal-off")
    if not modes and not args.portal_off:
        die("укажи хотя бы один режим: --foot, --horse, --cart, --ship или --portal (в днях пути)")
    existing = None
    for link in state["links"]:
        if not isinstance(link, dict):
            continue
        pair = {link.get("a"), link.get("b")}
        if pair == {a, b}:
            existing = link
            break
    if args.portal_off:
        if existing is None or "portal" not in existing:
            die(f"у связи {a} ↔ {b} нет портала")
        existing.pop("portal", None)
        if not any(isinstance(existing.get(m), (int, float)) and existing.get(m) > 0 for m in TRAVEL_MODES):
            state["links"].remove(existing)
            save_state(path, state, name)
            print(f"Портал убран; связь {a} ↔ {b} удалена (других режимов не было).")
            return 0
    if existing is None:
        existing = {"a": a, "b": b}
        state["links"].append(existing)
    else:
        # preserve orientation unless the user changed it explicitly
        if existing.get("a") != a or existing.get("b") != b:
            if existing.get("oneway"):
                die("ребро одностороннее; укажи те же a и b, чтобы обновить")
            existing["a"], existing["b"] = a, b
    existing.update(modes)
    if args.note is not None:
        existing["note"] = args.note.strip()
    if args.oneway:
        existing["oneway"] = True
    elif args.two_way:
        existing.pop("oneway", None)
    state["links"].sort(key=lambda l: (str(l.get("a")), str(l.get("b"))))
    save_state(path, state, name)
    print(f"Связь: {a} ↔ {b} — {fmt_link(existing)}")
    return 0


def print_route(state: dict, start: str, target: str, mode: str, include_portals: bool = True) -> tuple[float, list[str]] | None:
    graph = Graph(state, mode, include_portals=include_portals)
    result = graph.route(start, target, mode)
    point = lambda pid: state["points"].get(pid, {}).get("name") or pid  # noqa: E731
    if result is None:
        portal_hint = "" if include_portals else " (без порталов)"
        print(
            f"Маршрут не задан{portal_hint}: {start} → {target} ({MODE_LABELS.get(mode, mode)}). "
            f"Зафиксируй время один раз: map.py link {start} {target} --{mode} <дни> --note \"...\"",
            file=sys.stderr,
        )
        return None
    total, steps, path = result
    has_portal = any(step["kind"] == "portal" for step in steps)
    label = MODE_LABELS.get(mode, mode)
    if has_portal:
        label += " + порталы"
    elif not include_portals:
        label += ", без порталов"
    print(f"Маршрут: {' → '.join(point(p) for p in path)} ({label})")
    for step in steps:
        link = step["link"]
        value = step["value"]
        suffix = ""
        if step["kind"] == "portal":
            suffix = " — портал"
            if link.get("note"):
                suffix += f" ({link['note']})"
        shown = fmt_portal(value) if step["kind"] == "portal" else fmt_time(value)
        print(f"  {point(step['from'])} → {point(step['to'])}: {shown} ({fmt_days(value)} дн.){suffix}")
    print(f"Итого: {fmt_time(total)} ({fmt_days(total)} дн. пути)")
    if include_portals and has_portal:
        base = Graph(state, mode, include_portals=False).route(start, target, mode)
        if base is not None:
            saved = base[0] - total
            if saved > 1e-9:
                print(f"Без порталов: {fmt_time(base[0])} ({fmt_days(base[0])} дн.); короче на {fmt_time(saved)}")
            else:
                print(f"Без порталов было бы: {fmt_time(base[0])} ({fmt_days(base[0])} дн.)")
    return total, path


def cmd_show(args: argparse.Namespace, camp: Path, path: Path, day: int | None, name: str) -> int:
    state = load_state(path, name)
    current = state.get("current")
    cur_point = state["points"].get(current, {}).get("name") if isinstance(current, str) else None
    print(f"# Карта — {name}")
    print(f"Файл: {path}")
    print(f"День кампании: {day if day is not None else '—'} · Текущая точка: {cur_point or '—'}"
          + (f" · Часть дня: {state.get('day_part')}" if state.get("day_part") else ""))
    print("\n## Точки")
    if state["points"]:
        for pid in sorted(state["points"]):
            p = state["points"][pid]
            bits = [p.get("name") or pid]
            if p.get("kind"):
                bits.append(f"[{p['kind']}]")
            if p.get("region"):
                bits.append(f"· {p['region']}")
            line = " ".join(bits)
            if p.get("note"):
                line += f" — {p['note']}"
            print(f"  {pid}: {line}")
    else:
        print("  (пусто)")
    print("\n## Рёбра")
    if state["links"]:
        for link in sorted(state["links"], key=lambda l: (str(l.get("a")), str(l.get("b")))):
            a, b = link.get("a"), link.get("b")
            an = state["points"].get(a, {}).get("name") or a
            bn = state["points"].get(b, {}).get("name") or b
            print(f"  {an} ↔ {bn}: {fmt_link(link)}")
    else:
        print("  (пусто)")
    linked = set()
    for link in state["links"]:
        linked.add(link.get("a"))
        linked.add(link.get("b"))
    lonely = [pid for pid in sorted(state["points"]) if pid not in linked]
    if lonely:
        print("Без рёбер (время появится после первого перехода): " + ", ".join(lonely))
    return 0


def cmd_route(args: argparse.Namespace, camp: Path, path: Path, day: int | None, name: str) -> int:
    state = load_state(path, name)
    a, b = norm_id(args.a), norm_id(args.b)
    require_point(state, a)
    require_point(state, b)
    result = print_route(state, a, b, args.mode, include_portals=not args.no_portals)
    return 0 if result else 1


def cmd_go(args: argparse.Namespace, camp: Path, path: Path, day: int | None, name: str) -> int:
    state = load_state(path, name)
    target = norm_id(args.to)
    require_point(state, target)
    origin = args.frm or state.get("current")
    if not origin:
        die("не указано, откуда идти: задай --from <id> или установи текущую точку (map.py here <id>)")
    origin = norm_id(origin)
    require_point(state, origin)
    result = print_route(state, origin, target, args.mode, include_portals=not args.no_portals)
    if not result:
        return 1
    total, _ = result
    full_days = int(math.floor(total + 1e-9))
    remainder_min = int(round((total - full_days) * HOURS_PER_DAY * 60))
    if day is not None:
        arrival = day + full_days
        print(f"День: {day} → {arrival} (при выходе утром; полных дней пути: {full_days})")
        if full_days > 0:
            print(f"Обнови день: py -3 state/campaign.py day {arrival}")
        else:
            print("День не меняется: переход укладывается в тот же день (если вышли утром).")
        if remainder_min:
            print(
                f"Остаток пути: {fmt_time(total - full_days)} — прибытие в тот же день; "
                "если вышли не утром или ночью, возможно +1 день — реши по сцене и запиши."
            )
    state["current"] = target
    if args.day_part:
        state["day_part"] = args.day_part
    save_state(path, state, name)
    print(f"Текущая точка: {state['points'][target].get('name', target)}")
    return 0


def cmd_here(args: argparse.Namespace, camp: Path, path: Path, day: int | None, name: str) -> int:
    state = load_state(path, name)
    changed = False
    if args.point:
        point = norm_id(args.point)
        require_point(state, point)
        state["current"] = point
        changed = True
    if args.day_part:
        state["day_part"] = args.day_part
        changed = True
    if changed:
        save_state(path, state, name)
    cur = state.get("current")
    if not cur:
        print("Текущая точка не задана. Укажи: map.py here <id> [--day-part утро|день|вечер|ночь]")
        return 0
    p = state["points"].get(cur, {})
    print(f"Текущая точка: {p.get('name', cur)} ({cur})"
          + (f" · {state.get('day_part')}" if state.get("day_part") else ""))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Узловая карта и фиксированное время переходов.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="создать map.json рядом с campaign.json")

    p = sub.add_parser("add-point", help="добавить или обновить точку")
    p.add_argument("id")
    p.add_argument("--name")
    p.add_argument("--kind", help="город, деревня, станция, руина, регион…")
    p.add_argument("--region")
    p.add_argument("--note")

    p = sub.add_parser("link", help="задать/обновить время между точками (в днях пути; 0.125 = 1 ч.)")
    p.add_argument("a")
    p.add_argument("b")
    for mode in TRAVEL_MODES:
        p.add_argument(f"--{mode}", type=positive_days, metavar="DAYS")
    p.add_argument("--portal", type=nonnegative_days, metavar="DAYS",
                   help="время перехода через портал (0 = мгновенно; 0.02 ≈ 10 мин.)")
    p.add_argument("--portal-off", action="store_true", help="убрать портал у этой связи")
    p.add_argument("--note")
    p.add_argument("--oneway", action="store_true", help="только из a в b")
    p.add_argument("--two-way", action="store_true", help="снять прежнюю односторонность")

    sub.add_parser("show", help="показать точки, рёбра, текущую точку")

    p = sub.add_parser("route", help="рассчитать маршрут по записанным рёбрам")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--mode", choices=TRAVEL_MODES, default="foot")
    p.add_argument("--no-portals", action="store_true", help="не учитывать порталы (закрыты, нет ключа)")

    p = sub.add_parser("go", help="рассчитать переход и сделать точку текущей (день не меняет)")
    p.add_argument("to")
    p.add_argument("--from", dest="frm")
    p.add_argument("--mode", choices=TRAVEL_MODES, default="foot")
    p.add_argument("--no-portals", action="store_true", help="не учитывать порталы (закрыты, нет ключа)")
    p.add_argument("--day-part", choices=DAY_PARTS)

    p = sub.add_parser("here", help="показать или установить текущую точку")
    p.add_argument("point", nargs="?")
    p.add_argument("--day-part", choices=DAY_PARTS)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    camp, path, day, name = campaign_context(require_day=(args.cmd == "go"))
    if args.cmd == "init":
        return cmd_init(args, camp, path, day, name)
    if args.cmd == "add-point":
        return cmd_add_point(args, camp, path, day, name)
    if args.cmd == "link":
        return cmd_link(args, camp, path, day, name)
    if args.cmd == "show":
        return cmd_show(args, camp, path, day, name)
    if args.cmd == "route":
        return cmd_route(args, camp, path, day, name)
    if args.cmd == "go":
        return cmd_go(args, camp, path, day, name)
    if args.cmd == "here":
        return cmd_here(args, camp, path, day, name)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
