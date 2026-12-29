#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Локальный индекс сюжета: SQLite + FTS5.

Таблица не заменяет прозу. Она хранит короткие факты, линии, сцены и ссылки
на исходные файлы, чтобы перед сценой читать 2-4 тыс. символов вместо 7-10 тыс.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "story.db"
JSONL_PATH = ROOT / "story_index.jsonl"
CAMPAIGN_PATH = ROOT / "campaign.json"

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def load_campaign() -> dict[str, Any]:
    return json.loads(CAMPAIGN_PATH.read_text(encoding="utf-8"))


def load_manual() -> list[dict[str, Any]]:
    if not JSONL_PATH.exists():
        return []
    items: list[dict[str, Any]] = []
    for line in JSONL_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            items.append(json.loads(line))
        except json.JSONDecodeError as exc:
            print(f"Пропущена битая строка JSONL: {exc}", file=sys.stderr)
    return items


def next_uid(items: list[dict[str, Any]]) -> str:
    used = {str(item.get("uid")) for item in items if item.get("uid")}
    number = 1
    while f"m{number}" in used:
        number += 1
    return f"m{number}"


def write_manual(items: list[dict[str, Any]]) -> None:
    JSONL_PATH.write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items),
        encoding="utf-8",
        newline="\n",
    )


def has_uid_column(con: sqlite3.Connection) -> bool:
    try:
        return any(row["name"] == "uid" for row in con.execute("PRAGMA table_info(entries)"))
    except sqlite3.Error:
        return False


def try_index_manual(item: dict[str, Any]) -> bool:
    """Инкрементально добавляет ручную запись в существующий FTS-индекс."""
    if not DB_PATH.exists():
        return False
    con = connect()
    try:
        if not has_uid_column(con):
            return False
        cur = con.execute(
            """
            INSERT INTO entries(uid, day, type, title, summary, tags, source, status)
            VALUES (:uid, :day, :type, :title, :summary, :tags, :source, :status)
            """,
            item,
        )
        con.execute(
            "INSERT INTO entries_fts(rowid, title, summary, tags) VALUES (?, ?, ?, ?)",
            (cur.lastrowid, item["title"], item["summary"], item["tags"]),
        )
        con.commit()
        return True
    except sqlite3.Error:
        con.rollback()
        return False
    finally:
        con.close()


def compact(text: Any, limit: int = 420) -> str:
    value = " ".join(str(text or "").split())
    if len(value) <= limit:
        return value
    return value[: limit - 1].rstrip() + "…"


def campaign_dir() -> Path | None:
    env = os.environ.get("CAMPAIGN_DIR")
    if env:
        path = Path(env).expanduser().resolve()
        return path if (path / "campaign.json").exists() else None
    here = CAMPAIGN_PATH.parent
    for candidate in (here.parent / "campaign", here / "campaign", Path.cwd() / "campaign"):
        if (candidate / "campaign.json").exists():
            return candidate
    return None


def _joined(value: Any) -> str:
    if isinstance(value, list):
        return "; ".join(str(item) for item in value[:3])
    return str(value or "")


def auto_entries(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    for event in data.get("calendar", {}).get("events", []):
        title = compact(event.get("title", "Событие"), 160)
        stakes = compact(event.get("stakes") or title, 360)
        rows.append(
            {
                "day": int(event.get("day", 0) or 0),
                "type": "event",
                "title": title,
                "summary": stakes,
                "tags": compact(event.get("kind", ""), 80),
                "source": f"state/campaign.json#event:{event.get('id', '?')}",
                "status": event.get("status", "planned"),
            }
        )

    for npc in data.get("npcs", []):
        name = compact(npc.get("name", "НПС"), 120)
        bits = []
        for key in ("role", "stage", "goal", "fear", "secret", "notes"):
            value = compact(npc.get(key, ""), 120)
            if value:
                bits.append(value)
        rows.append(
            {
                "day": 0,
                "type": "npc",
                "title": name,
                "summary": compact("; ".join(bits), 420),
                "tags": compact(npc.get("stage", ""), 80),
                "source": f"state/campaign.json#npc:{name}",
                "status": "active",
            }
        )

    seen_npc_names = {compact(npc.get("name", ""), 120).casefold() for npc in data.get("npcs", []) if npc.get("name")}
    folder = campaign_dir()
    if folder is not None and (folder / "npcs").exists():
        for path in sorted((folder / "npcs").glob("*.json")):
            try:
                npc = json.loads(path.read_text(encoding="utf-8-sig"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(npc, dict):
                continue
            name = compact(npc.get("name", ""), 120)
            if not name or name.casefold() in seen_npc_names:
                continue
            seen_npc_names.add(name.casefold())
            bits = []
            for key in ("role", "wants", "fears", "notes"):
                value = compact(_joined(npc.get(key, "")), 120)
                if value:
                    bits.append(value)
            rows.append(
                {
                    "day": 0,
                    "type": "npc",
                    "title": name,
                    "summary": compact("; ".join(bits), 420),
                    "tags": compact(npc.get("tier", ""), 80),
                    "source": f"campaign/npcs/{path.name}",
                    "status": "active",
                }
            )

    for member in data.get("party", []):
        name = compact(member.get("name", "?"), 120)
        summary = f"{member.get('class', '?')}, уровень {member.get('level', '?')}"
        if member.get("xp") is not None:
            summary += f", опыт {member.get('xp')}"
        if member.get("note"):
            summary += f"; {compact(member.get('note'), 220)}"
        rows.append(
            {
                "day": 0,
                "type": "pc",
                "title": name,
                "summary": compact(summary, 360),
                "tags": "партия",
                "source": "state/campaign.json#party",
                "status": "active",
            }
        )

    return rows


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def build(verbose: bool = True) -> dict[str, int]:
    data = load_campaign()
    rows: list[dict[str, Any]] = []
    for row in auto_entries(data):
        item = dict(row)
        item["uid"] = ""
        rows.append(item)
    for row in load_manual():
        item = dict(row)
        item["uid"] = str(item.get("uid") or "")
        rows.append(item)

    con = connect()
    con.executescript(
        """
        DROP TABLE IF EXISTS entries_fts;
        DROP TABLE IF EXISTS entries;
        CREATE TABLE entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid TEXT NOT NULL DEFAULT '',
            day INTEGER NOT NULL DEFAULT 0,
            type TEXT NOT NULL,
            title TEXT NOT NULL,
            summary TEXT NOT NULL,
            tags TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT ''
        );
        CREATE VIRTUAL TABLE entries_fts USING fts5(
            title, summary, tags,
            content='entries', content_rowid='id',
            tokenize='unicode61 remove_diacritics 1'
        );
        CREATE INDEX idx_entries_uid ON entries(uid);
        CREATE INDEX idx_entries_day ON entries(day);
        CREATE INDEX idx_entries_type ON entries(type);
        CREATE INDEX idx_entries_status ON entries(status);
        """
    )
    con.executemany(
        """
        INSERT INTO entries(uid, day, type, title, summary, tags, source, status)
        VALUES (:uid, :day, :type, :title, :summary, :tags, :source, :status)
        """,
        rows,
    )
    con.execute("INSERT INTO entries_fts(entries_fts) VALUES('rebuild')")
    con.commit()

    counts: dict[str, int] = {}
    for row in con.execute("SELECT type, COUNT(*) AS n FROM entries GROUP BY type ORDER BY type"):
        counts[row["type"]] = int(row["n"])
    con.close()

    if verbose:
        total = sum(counts.values())
        print(f"Индекс собран: {total} записей -> {DB_PATH}")
        print(", ".join(f"{k}: {v}" for k, v in counts.items()))
    return counts


def fts_query(text: str) -> str:
    words = re.findall(r"[\w\-]+", text, flags=re.UNICODE)
    if not words:
        return '""'
    return " OR ".join(f'"{w}"' for w in words[:12])


def search(query: str, limit: int = 20) -> list[sqlite3.Row]:
    if not DB_PATH.exists():
        build(verbose=False)
    con = connect()
    try:
        rows = con.execute(
            """
            SELECT e.day, e.type, e.title, e.summary, e.tags, e.source, e.status,
                   bm25(entries_fts) AS rank
            FROM entries_fts
            JOIN entries e ON e.id = entries_fts.rowid
            WHERE entries_fts MATCH ?
            ORDER BY rank, e.day DESC
            LIMIT ?
            """,
            (fts_query(query), limit),
        ).fetchall()
        if rows:
            return rows
        like = f"%{query.strip()}%"
        return con.execute(
            """
            SELECT day, type, title, summary, tags, source, status, 0 AS rank
            FROM entries
            WHERE title LIKE ? OR summary LIKE ? OR tags LIKE ?
            ORDER BY day DESC
            LIMIT ?
            """,
            (like, like, like, limit),
        ).fetchall()
    finally:
        con.close()


def format_row(row: sqlite3.Row) -> str:
    day = row["day"]
    prefix = f"[{day}] " if day else ""
    status = f"/{row['status']}" if row["status"] else ""
    tags = f" · {row['tags']}" if row["tags"] else ""
    source = f"\n  источник: {row['source']}" if row["source"] else ""
    return f"- {prefix}{row['type']}{status}: {row['title']} — {row['summary']}{tags}{source}"


TYPE_PRIORITY = {
    "thread": 0,
    "fact": 1,
    "scene": 2,
    "decision": 3,
    "npc": 4,
    "pc": 5,
    "event": 6,
}


def sort_for_context(rows: list[sqlite3.Row]) -> list[sqlite3.Row]:
    return sorted(
        rows,
        key=lambda row: (
            TYPE_PRIORITY.get(row["type"], 9),
            row["rank"] if "rank" in row.keys() else 0,
        ),
    )


def cmd_search(args: argparse.Namespace) -> None:
    rows = sort_for_context(search(args.query, args.limit))
    print(f"# Поиск: {args.query}")
    if not rows:
        print("Ничего не найдено.")
        return
    for row in rows:
        print(format_row(row))


def cmd_pack(args: argparse.Namespace) -> None:
    rows = sort_for_context(search(args.query, max(args.limit, 80)))
    print(f"# Контекст: {args.query}")
    print(f"Бюджет: {args.budget} символов")
    if not rows:
        print("Ничего не найдено. Открой brain/STATE.md и нужный файл.")
        return

    used = 0
    shown = 0
    for row in rows:
        line = format_row(row)
        if used + len(line) + 1 > args.budget and shown:
            break
        print(line)
        used += len(line) + 1
        shown += 1
    print(f"\nПоказано: {shown}; символов: {used}.")


def cmd_timeline(args: argparse.Namespace) -> None:
    if not DB_PATH.exists():
        build(verbose=False)
    con = connect()
    try:
        rows = con.execute(
            """
            SELECT day, type, title, summary, tags, source, status
            FROM entries
            WHERE type = 'event' AND day BETWEEN ? AND ?
            ORDER BY day, id
            """,
            (args.start, args.end),
        ).fetchall()
    finally:
        con.close()
    print(f"# Таймлайн: дни {args.start}–{args.end}")
    for row in rows:
        print(format_row(row))


def cmd_threads(args: argparse.Namespace) -> None:
    if not DB_PATH.exists():
        build(verbose=False)
    con = connect()
    try:
        rows = con.execute(
            """
            SELECT day, type, title, summary, tags, source, status
            FROM entries
            WHERE type = 'thread' AND status != 'closed'
            ORDER BY day DESC, id DESC
            LIMIT ?
            """,
            (args.limit,),
        ).fetchall()
    finally:
        con.close()
    print("# Открытые линии")
    if not rows:
        print("Нет открытых линий.")
        return
    for row in rows:
        print(format_row(row))


def cmd_add(args: argparse.Namespace) -> None:
    item = {
        "uid": next_uid(load_manual()),
        "day": args.day,
        "type": args.type,
        "title": compact(args.title, 180),
        "summary": compact(args.summary, 600),
        "tags": compact(args.tags, 160),
        "source": compact(args.source, 260),
        "status": args.status,
    }
    with JSONL_PATH.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(item, ensure_ascii=False) + "\n")
    indexed = try_index_manual(item)
    if not indexed:
        build(verbose=False)
    con = connect()
    try:
        total = int(con.execute("SELECT COUNT(*) FROM entries").fetchone()[0])
    finally:
        con.close()
    print(f"Запись {item['uid']} добавлена (день {item['day']}, {item['type']}/{item['status']}): {item['title']}")
    print(f"Индекс: {total} записей -> {DB_PATH}" + ("" if indexed else " (пересобран)"))


def find_manual(items: list[dict[str, Any]], query: str) -> dict[str, Any]:
    needle = query.strip().casefold()
    by_uid = [item for item in items if str(item.get("uid", "")).casefold() == needle]
    if by_uid:
        return by_uid[0]
    exact = [item for item in items if str(item.get("title", "")).casefold() == needle]
    if len(exact) == 1:
        return exact[0]
    matches = [item for item in items if needle in str(item.get("title", "")).casefold()]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        names = "; ".join(f"{item.get('uid') or '—'} «{item.get('title', '')}»" for item in matches[:8])
        print(f"Неоднозначно: «{query}» подходит к нескольким записям: {names}", file=sys.stderr)
        raise SystemExit(1)
    print(f"Не найдено: «{query}»", file=sys.stderr)
    raise SystemExit(1)


def cmd_close(args: argparse.Namespace) -> None:
    raw = load_manual()
    if not raw:
        print("Ручных записей нет.", file=sys.stderr)
        raise SystemExit(1)
    target = find_manual(raw, args.query)
    position = raw.index(target)
    items = [dict(item) for item in raw]
    entry = items[position]
    generated_uid = False
    if not entry.get("uid"):
        entry["uid"] = next_uid(raw)
        generated_uid = True
    entry["status"] = "closed"
    write_manual(items)
    updated = False
    if not generated_uid and DB_PATH.exists():
        con = connect()
        try:
            if has_uid_column(con):
                con.execute("UPDATE entries SET status='closed' WHERE uid=?", (entry["uid"],))
                con.commit()
                updated = True
        except sqlite3.Error:
            con.rollback()
            updated = False
        finally:
            con.close()
    if not updated and DB_PATH.exists():
        build(verbose=False)
    print(f"Закрыто: {entry['uid']} — {entry['title']}")


def cmd_stats(_: argparse.Namespace) -> None:
    if not DB_PATH.exists():
        build(verbose=False)
    con = connect()
    try:
        total = con.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
        by_type = con.execute(
            "SELECT type, COUNT(*) AS n FROM entries GROUP BY type ORDER BY n DESC"
        ).fetchall()
        by_status = con.execute(
            "SELECT status, COUNT(*) AS n FROM entries GROUP BY status ORDER BY n DESC"
        ).fetchall()
    finally:
        con.close()
    print(f"Записей: {total}; база: {DB_PATH.stat().st_size} байт")
    print("Типы: " + ", ".join(f"{r['type']}={r['n']}" for r in by_type))
    print("Статусы: " + ", ".join(f"{r['status']}={r['n']}" for r in by_status))


def main() -> None:
    parser = argparse.ArgumentParser(description="Локальный индекс сюжета (SQLite FTS5)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_build = sub.add_parser("build", help="Пересобрать индекс")
    p_build.set_defaults(func=lambda _: build(verbose=True))

    p_search = sub.add_parser("search", help="Полнотекстовый поиск")
    p_search.add_argument("query")
    p_search.add_argument("--limit", type=int, default=20)
    p_search.set_defaults(func=cmd_search)

    p_pack = sub.add_parser("pack", help="Компактный контекст перед сценой")
    p_pack.add_argument("query")
    p_pack.add_argument("--budget", type=int, default=4000)
    p_pack.add_argument("--limit", type=int, default=30)
    p_pack.set_defaults(func=cmd_pack)

    p_timeline = sub.add_parser("timeline", help="События по дням")
    p_timeline.add_argument("--from", dest="start", type=int, default=0)
    p_timeline.add_argument("--to", dest="end", type=int, default=9999)
    p_timeline.set_defaults(func=cmd_timeline)

    p_threads = sub.add_parser("threads", help="Открытые сюжетные линии")
    p_threads.add_argument("--limit", type=int, default=20)
    p_threads.set_defaults(func=cmd_threads)

    p_add = sub.add_parser("add", help="Добавить факт/линию/сцену (инкрементально, без полной пересборки)")
    p_add.add_argument("--day", type=int, required=True)
    p_add.add_argument("--type", required=True, choices=["thread", "fact", "scene", "decision", "item", "npc", "event"])
    p_add.add_argument("--title", required=True)
    p_add.add_argument("--summary", required=True)
    p_add.add_argument("--tags", default="")
    p_add.add_argument("--source", default="")
    p_add.add_argument("--status", default="open")
    p_add.set_defaults(func=cmd_add)

    p_close = sub.add_parser("close", help="Закрыть ручную линию/запись по uid или названию")
    p_close.add_argument("query")
    p_close.set_defaults(func=cmd_close)

    p_stats = sub.add_parser("stats", help="Размер и состав индекса")
    p_stats.set_defaults(func=cmd_stats)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
