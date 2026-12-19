#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ecosystem.py — подключение смежных навыков пачки dnd-master.

Не копирует second-brain, команды или плагин в dnd-master: находит то, что уже
установлено в проекте/пользовательской конфигурации, проверяет ядро и печатает
handshake (короткую инструкцию для модели) или doctor (полную диагностику).

  py -3 ecosystem.py handshake [--root PATH] [--json]
  py -3 ecosystem.py connect   [--root PATH] [--json]   # алиас handshake
  py -3 ecosystem.py doctor    [--root PATH] [--json]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

SKILL_ROOT = Path(__file__).resolve().parent.parent
SKILL_ALIASES = {
    "dnd-campaign": "dnd-master",
    "dnd-gm": "dnd-master",
    "isekai-campaign": "dnd-master",
    "dialogue-quality": "dnd-master",
    "living-prose": "dnd-master",
    "intimate-scenes": "dnd-master",
}
CORE_FILES = (
    "SKILL.md",
    "references/ecosystem.md",
    "references/state-memory.md",
    "scripts/ecosystem.py",
    "scripts/npc.py",
    "scripts/plot_check.py",
    "scripts/world.py",
    "templates/story-brief.md",
    "templates/plot-bible.md",
)


def norm_text(value: str) -> str:
    return " ".join(str(value).replace("ё", "е").replace("Ё", "Е").lower().replace("-", " ").replace("_", " ").split())


def read_frontmatter(path: Path) -> dict[str, str]:
    try:
        with path.open("r", encoding="utf-8-sig", errors="replace") as fh:
            lines = []
            for _ in range(80):
                line = fh.readline()
                if not line:
                    break
                lines.append(line.rstrip("\n\r"))
    except OSError:
        return {}
    if not lines or lines[0].strip() != "---":
        return {}
    out: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" not in line or line.startswith((" ", "\t")):
            continue
        key, value = line.split(":", 1)
        out[key.strip().lower()] = value.strip().strip("\"'")
    return out


def rel_path(path: Path | None, root: Path) -> str:
    if path is None:
        return ""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except (ValueError, OSError):
        pass
    try:
        home = Path.home().resolve()
        return "~/" + path.resolve().relative_to(home).as_posix()
    except (ValueError, OSError):
        return path.as_posix()


def skill_bases(root: Path) -> list[tuple[str, Path]]:
    bases: list[tuple[str, Path]] = []
    for label, base in (
        ("проект", root / ".opencode" / "skills"),
        ("проект", root / ".claude" / "skills"),
        ("проект", root / ".agents" / "skills"),
        ("проект", root / ".codex" / "skills"),
        ("пользователь", Path.home() / ".config" / "opencode" / "skills"),
        ("пользователь", Path.home() / ".claude" / "skills"),
        ("пользователь", Path.home() / ".agents" / "skills"),
    ):
        try:
            resolved = base.resolve()
        except OSError:
            continue
        if resolved.exists() and resolved not in [b for _, b in bases]:
            bases.append((label, resolved))
    return bases


def find_skill(root: Path, folder: str, name_tokens: set[str]) -> dict | None:
    for _label, base in skill_bases(root):
        direct = base / folder / "SKILL.md"
        if direct.exists():
            fm = read_frontmatter(direct)
            return {"path": direct, "name": fm.get("name", folder), "description": fm.get("description", ""), "scope": _label}
        try:
            children = sorted(base.glob("*/SKILL.md"))
        except OSError:
            continue
        for candidate in children:
            fm = read_frontmatter(candidate)
            if norm_text(fm.get("name", "")) in name_tokens or norm_text(candidate.parent.name) in name_tokens:
                return {
                    "path": candidate,
                    "name": fm.get("name", candidate.parent.name),
                    "description": fm.get("description", ""),
                    "scope": _label,
                }
    return None


def find_commands(root: Path) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    for base in (root / ".opencode" / "commands", root / ".claude" / "commands", Path.home() / ".config" / "opencode" / "commands"):
        try:
            resolved = base.resolve()
        except OSError:
            continue
        if not resolved.exists():
            continue
        for path in sorted(resolved.glob("*.md")):
            name = path.stem
            if name in seen:
                continue
            seen.add(name)
            fm = read_frontmatter(path)
            items.append({
                "name": name,
                "description": fm.get("description", ""),
                "path": path,
                "scope": "проект" if resolved.is_relative_to(root.resolve()) else "пользователь",
            })
    return items


def detect_agents(root: Path) -> dict:
    path = root / "AGENTS.md"
    if not path.exists():
        return {"present": False, "path": "", "mentions_dnd_master": False, "mentions_brain": False}
    text = path.read_text(encoding="utf-8-sig", errors="replace").lower()
    return {
        "present": True,
        "path": rel_path(path, root),
        "mentions_dnd_master": "dnd-master" in text,
        "mentions_brain": "second-brain" in text or "brain/brain.py" in text,
    }


def scan(root: Path) -> dict:
    root = root.resolve()
    missing_core = [name for name in CORE_FILES if not (SKILL_ROOT / name).exists()]
    core = {"ok": not missing_core, "path": rel_path(SKILL_ROOT / "SKILL.md", root), "missing": missing_core}

    sb_skill = find_skill(root, "second-brain", {"second brain", "второй мозг"})
    brain_dir = root / "brain"
    brain_py = brain_dir / "brain.py"
    plugin_dir = root / ".opencode" / "plugins" / "second-brain"
    plugin_files = []
    if plugin_dir.exists():
        try:
            plugin_files = sorted(p.name for p in plugin_dir.iterdir() if p.is_file())
        except OSError:
            plugin_files = []
    if sb_skill and brain_py.exists():
        sb_status = "connected"
    elif sb_skill or brain_py.exists():
        sb_status = "partial"
    else:
        sb_status = "absent"
    second_brain = {
        "status": sb_status,
        "skill": None if sb_skill is None else {
            "path": rel_path(sb_skill["path"], root),
            "name": sb_skill["name"],
            "description": sb_skill["description"],
            "scope": sb_skill["scope"],
        },
        "brain_py": {"present": brain_py.exists(), "path": rel_path(brain_py, root) if brain_py.exists() else ""},
        "state": (brain_dir / "STATE.md").exists(),
        "index": (brain_dir / "INDEX.md").exists(),
        "work_playbook": (brain_dir / "playbooks" / "work.md").exists(),
        "plugin": {"present": plugin_dir.exists(), "path": rel_path(plugin_dir, root) if plugin_dir.exists() else "", "files": plugin_files},
        "sessions": {"manual_dir": (brain_dir / "sessions").exists(), "auto_dir": (brain_dir / "sessions" / "auto").exists()},
    }

    all_commands = find_commands(root)
    dnd_commands = [c for c in all_commands if c["name"].startswith("dnd-")]
    brain_commands = [c for c in all_commands if c["name"] in {"brain", "brain-save", "brain-search"} or c["name"].startswith("brain-")]

    aliases = []
    for alias, target in sorted(SKILL_ALIASES.items()):
        found = None
        for _label, base in skill_bases(root):
            candidate = base / alias / "SKILL.md"
            if candidate.exists():
                found = candidate
                break
        if found is not None:
            try:
                text = found.read_text(encoding="utf-8-sig", errors="replace").lower()
            except OSError:
                text = ""
            aliases.append({"name": alias, "target": target, "path": rel_path(found, root), "pointer_ok": target in text})

    project_layer = {
        "campaign": (root / "state" / "campaign.py").exists(),
        "story": (root / "state" / "story.py").exists(),
        "scene_check": (root / "state" / "scene_check.py").exists(),
        "state_dir": (root / "state").exists(),
        "campaign_dir": (root / "campaign").exists(),
    }
    return {
        "schema": 1,
        "date": date.today().isoformat(),
        "root": ".",
        "core": core,
        "second_brain": second_brain,
        "commands": {
            "dnd": [{"name": c["name"], "description": c["description"], "path": rel_path(c["path"], root)} for c in dnd_commands],
            "brain": [{"name": c["name"], "description": c["description"], "path": rel_path(c["path"], root)} for c in brain_commands],
        },
        "aliases": aliases,
        "agents": detect_agents(root),
        "project_layer": project_layer,
    }


def render_handshake(info: dict) -> str:
    lines = [f"# D&D pack · handshake · корень: {info['root']}"]
    core = info["core"]
    lines.append(
        "Ядро: " + ("OK" if core["ok"] else "НЕПОЛНОЕ (нет: " + ", ".join(core["missing"]) + ")")
        + f" · {core['path']} · {SKILL_ROOT.name}"
    )
    sb = info["second_brain"]
    lines.append("")
    lines.append("## Смежные навыки")
    if sb["status"] == "connected":
        skill = sb["skill"]
        lines.append(
            f"- second-brain: ПОДКЛЮЧЁН · навык `{skill['path']}` ({skill['name']}) · инструмент `{sb['brain_py']['path']}` · база `brain/`."
        )
        extras = []
        if sb["state"]:
            extras.append("STATE.md")
        if sb["index"]:
            extras.append("INDEX.md")
        if sb["work_playbook"]:
            extras.append("playbooks/work.md")
        if extras:
            lines.append("  Файлы: " + ", ".join(extras) + "; журналы: brain/sessions/ и sessions/auto/.")
        if sb["plugin"]["present"]:
            lines.append(
                f"  Плагин: `{sb['plugin']['path']}` — автожурнал `brain/sessions/auto/` (черновик, не канон; проверять и переносить в ручной журнал)."
            )
        brain_cmds = info["commands"]["brain"]
        if brain_cmds:
            lines.append("  Команды: " + ", ".join(f"/{c['name']}" for c in brain_cmds) + ".")
        lines.append(
            "  Как использовать: проектные/научные задачи и сохранение — прочитать навык second-brain по ссылке и следовать ему "
            "(brain.py brief/pack/search/note/new-session/lint/stats); в игровом ходу контекст — `campaign.py show --brief` + `story.py`/`npc.py pack`, "
            "`brain.py pack` — только если этого мало; в конце сессии — state → корневые документы → `brain/sessions/`, `STATE.md`, `areas/`, `DECISIONS.md` → `brain.py lint`."
        )
    elif sb["status"] == "partial":
        parts = []
        if sb["skill"]:
            parts.append(f"навык `{sb['skill']['path']}`")
        if sb["brain_py"]["present"]:
            parts.append(f"инструмент `{sb['brain_py']['path']}`")
        lines.append("- second-brain: ЧАСТИЧНО (" + ", ".join(parts) + "). Второй компонент не найден — работать по тому, что есть, либо подключить оба.")
    else:
        lines.append("- second-brain: не найден. Fallback: `state/` (campaign.json, story.py, npc.py, world.py) и `brain/` не требуются; шаги с brain.py пропускать.")

    dnd_cmds = info["commands"]["dnd"]
    if dnd_cmds:
        lines.append("- Команды D&D (опциональные обёртки): " + ", ".join(f"/{c['name']}" for c in dnd_cmds) + ".")
    else:
        lines.append("- Команды D&D: не найдены (необязательно; прямые команды навыка работают без них).")

    if info["aliases"]:
        bad = [a["name"] for a in info["aliases"] if not a["pointer_ok"]]
        names = ", ".join(a["name"] for a in info["aliases"])
        line = f"- Алиасы старых навыков: {names} → dnd-master."
        if bad:
            line += " Проверить указатели: " + ", ".join(bad) + "."
        lines.append(line)
    else:
        lines.append("- Алиасы старых навыков: не найдены (необязательны).")

    agents = info["agents"]
    if agents["present"]:
        flags = []
        flags.append("dnd-master" if agents["mentions_dnd_master"] else "без упоминания dnd-master")
        flags.append("second-brain" if agents["mentions_brain"] else "без упоминания second-brain")
        lines.append(f"- AGENTS.md: есть ({agents['path']}; {', '.join(flags)}).")
    else:
        lines.append("- AGENTS.md: не найден (можно взять `AGENTS.example.md` или инструкции из `references/ecosystem.md`).")

    pl = info["project_layer"]
    if any(pl[k] for k in ("campaign", "story", "scene_check")):
        parts = [name for name, key in (("campaign.py", "campaign"), ("story.py", "story"), ("scene_check.py", "scene_check")) if pl[key]]
        lines.append("- Слой проекта: " + ", ".join(f"`state/{p}`" for p in parts) + ".")
    else:
        lines.append("- Слой проекта: `state/campaign.py`, `state/story.py`, `state/scene_check.py` не найдены в корне (если это другой проект — проверь `--root`).")

    lines.append("")
    lines.append("Правило: смежные навыки не копируются в dnd-master — только ссылки и этот протокол; канон игры — `state/campaign.json` и файлы проекта. Без second-brain шаги с `brain/` пропускаются.")
    return "\n".join(lines)


def render_doctor(info: dict) -> str:
    core = info["core"]
    sb = info["second_brain"]
    lines = [
        "# D&D pack · ecosystem doctor",
        f"Корень проекта: {info['root']}",
        f"Ядро dnd-master: {'OK' if core['ok'] else 'НЕПОЛНОЕ'} · {core['path']}",
    ]
    if core["missing"]:
        lines.append("  Нет файлов ядра: " + ", ".join(core["missing"]))
    lines.append("")
    lines.append(f"second-brain: {sb['status']}")
    if sb["skill"]:
        lines.append(f"  навык: {sb['skill']['path']} ({sb['skill']['scope']}) — {sb['skill']['name']}")
        if sb["skill"]["description"]:
            lines.append(f"  описание: {sb['skill']['description'][:180]}")
    else:
        lines.append("  навык: не найден")
    lines.append(f"  brain.py: {'есть · ' + sb['brain_py']['path'] if sb['brain_py']['present'] else 'нет'}")
    lines.append("  файлы: " + ", ".join(
        f"{name}={'да' if ok else 'нет'}"
        for name, ok in (
            ("STATE.md", sb["state"]),
            ("INDEX.md", sb["index"]),
            ("playbooks/work.md", sb["work_playbook"]),
            ("sessions/", sb["sessions"]["manual_dir"]),
            ("sessions/auto/", sb["sessions"]["auto_dir"]),
        )
    ))
    lines.append(f"  плагин автожурнала: {'есть · ' + sb['plugin']['path'] if sb['plugin']['present'] else 'нет'}")
    lines.append("")
    lines.append("Команды D&D: " + (", ".join("/" + c["name"] for c in info["commands"]["dnd"]) if info["commands"]["dnd"] else "нет"))
    lines.append("Команды brain: " + (", ".join("/" + c["name"] for c in info["commands"]["brain"]) if info["commands"]["brain"] else "нет"))
    if info["aliases"]:
        lines.append("Алиасы: " + ", ".join(f"{a['name']} ({'ok' if a['pointer_ok'] else 'проверить'})" for a in info["aliases"]))
    else:
        lines.append("Алиасы: нет")
    agents = info["agents"]
    lines.append(
        "AGENTS.md: " + ("есть · " + agents["path"] if agents["present"] else "нет")
        + ("" if not agents["present"] else f" · dnd-master={'да' if agents['mentions_dnd_master'] else 'нет'} · second-brain={'да' if agents['mentions_brain'] else 'нет'}")
    )
    pl = info["project_layer"]
    lines.append("Слой проекта: " + ", ".join(
        f"{name}={'да' if pl[key] else 'нет'}"
        for name, key in (("state/campaign.py", "campaign"), ("state/story.py", "story"), ("state/scene_check.py", "scene_check"))
    ))
    lines.append("")
    lines.append("Рекомендации:")
    recs: list[str] = []
    if not core["ok"]:
        recs.append("ядро dnd-master неполное — переустанови/синхронизируй навык целиком.")
    if sb["status"] == "absent":
        recs.append("second-brain не найден — это необязательно; dnd-master работает в fallback-режиме (state/ и файлы проекта).")
    elif sb["status"] == "partial":
        recs.append("second-brain подключён частично: нужны и навык (SKILL.md), и brain/brain.py; до этого шаги с brain пропускай.")
    if sb["status"] == "connected" and not sb["plugin"]["present"]:
        recs.append("плагин автожурнала second-brain не найден — необязателен; ручной журнал ведётся через brain/sessions/.")
    if sb["status"] == "connected" and not info["commands"]["dnd"]:
        recs.append("OpenCode-команды /dnd-* не найдены — необязательны; прямые команды навыка работают без них.")
    if not info["agents"]["present"]:
        recs.append("AGENTS.md не найден — можно взять AGENTS.example.md или блок из references/ecosystem.md.")
    if not any(pl[k] for k in ("campaign", "story", "scene_check")):
        recs.append("state/campaign.py, state/story.py, state/scene_check.py не найдены в корне — проверь --root или установи слой state.")
    if not recs:
        recs.append("всё на месте; смежные навыки подключены по ссылкам, копировать их в dnd-master не нужно.")
    for rec in recs:
        lines.append(f"- {rec}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Подключение смежных навыков пачки dnd-master (без копирования).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name, aliases in (("handshake", ["connect"]), ("doctor", [])):
        p = sub.add_parser(name, aliases=aliases, help="Короткая инструкция для модели" if name == "handshake" else "Полная диагностика пачки")
        p.add_argument("--root", default=".", help="Корень проекта (по умолчанию текущий каталог).")
        p.add_argument("--json", action="store_true", help="Вывести JSON.")
    args = parser.parse_args(argv)
    root = Path(args.root).expanduser()
    if not root.exists() or not root.is_dir():
        print(f"ошибка: корень проекта не найден: {root}", file=sys.stderr)
        return 2
    info = scan(root)
    if args.cmd in ("handshake", "connect"):
        if args.json:
            payload = dict(info)
            payload["handshake"] = render_handshake(info)
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(render_handshake(info))
        return 0 if info["core"]["ok"] else 1
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        print(render_doctor(info))
    return 0 if info["core"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
