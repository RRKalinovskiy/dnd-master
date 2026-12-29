#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""npc.py — досье и состояние НПС для D&D-кампании. Только stdlib.

  py -3 npc.py list
  py -3 npc.py show saira
  py -3 npc.py pack saira lissa --scene "таверна, ночь"
  py -3 npc.py pack saira --gm                 # + тайны и горизонт знаний
  py -3 npc.py log saira "Арен закрыл её от стрелы"
  py -3 npc.py feel saira --pull +1 --trust +1
  py -3 npc.py att saira --pc Арен --delta +1 --why "закрыл от стрелы"
  py -3 npc.py promise saira "вернусь за тобой"
  py -3 npc.py resolve saira 1 --broken
  py -3 npc.py clock saira +1
  py -3 npc.py mask saira --stage симпатия --pull 4 --trust 2 --why "притворяется"
  py -3 npc.py tempt saira start --who "принц" --offer "брак и войско" --stakes "долг" --max 5
  py -3 npc.py rival saira add mira --opinion "не отдаст просто так" --bond 1
  py -3 npc.py arc saira --status chosen --note "выбрана сердцем"
  py -3 npc.py hidden saira on --reason "боится потерять дружбу" --sign "письмо под дверью"
  py -3 npc.py circle
  py -3 npc.py growth saira add school --source "учёба у писаря" --direction "речь и манеры" --step-days 30
  py -3 npc.py lint
  py -3 npc.py session
  py -3 npc.py session end
"""

import argparse
import json
import os
import shutil
import sys
from datetime import date
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

STAGES = ["интерес", "симпатия", "уязвимость", "выбор", "союз"]
STAGE_TRUST = {"интерес": 0, "симпатия": 2, "уязвимость": 4, "выбор": 6, "союз": 8}
ROMANCE_STATUSES = ["open", "friend", "lover", "chosen", "not_chosen", "moved_on", "closed"]
ROMANCE_STATUS_LABELS = {
    "open": "открыта",
    "friend": "друзья",
    "lover": "любовники",
    "chosen": "выбрана",
    "not_chosen": "не выбрана",
    "moved_on": "отпустила / ушла своей дорогой",
    "closed": "закрыта",
}


def romance_rivals(ro: dict) -> list[dict]:
    """Соперницы/соперники в романтическом круге (новый список + старый одиночный rival)."""
    if not isinstance(ro, dict):
        return []
    out: list[dict] = []
    legacy = ro.get("rival")
    if isinstance(legacy, dict) and legacy:
        out.append(legacy)
    for item in ro.get("rivals") or []:
        if isinstance(item, dict) and item and item not in out:
            out.append(item)
    return out


def romance_status_line(ro: dict) -> str:
    st = (ro or {}).get("status") or "open"
    label = ROMANCE_STATUS_LABELS.get(st, str(st))
    note = (ro or {}).get("note")
    return f"{label}" + (f" — {note}" if note else "")

GENDER_ALIASES = {
    "м": "м", "муж": "м", "мужской": "м", "мужчина": "м", "m": "м", "male": "м", "он": "м",
    "ж": "ж", "жен": "ж", "женский": "ж", "женщина": "ж", "f": "ж", "female": "ж", "она": "ж",
    "ср": "ср", "средний": "ср", "небинарный": "ср", "nb": "ср", "n": "ср", "оно": "ср", "они": "ср",
    "?": "?", "неизвестно": "?", "не указан": "?", "unknown": "?", "u": "?",
}
GENDER_TEXT = {
    "м": "м — он; сказал, пришёл, сам, готов",
    "ж": "ж — она; сказала, пришла, сама, готова",
    "ср": "ср — согласовывать осторожно (они/оно; форма зависит от персонажа)",
    "?": "? — пол не указан; не угадывать по имени/роли, переформулировать или уточнить",
}


def normalize_gender(value):
    """'м' | 'ж' | 'ср' | '?' | '' (пусто) | None (непонятно)."""
    if value is None:
        return ""
    raw = str(value).strip().lower().replace("ё", "е")
    if not raw:
        return ""
    return GENDER_ALIASES.get(raw)


def gender_line(npc):
    g = normalize_gender(npc.get("gender"))
    if g:
        return f"Пол: {GENDER_TEXT[g]}"
    return "Пол: не указан — не угадывать по имени/роли; уточни в каноне или задай `npc.py gender <id> м|ж`"


def die(msg):
    print(f"ошибка: {msg}", file=sys.stderr)
    raise SystemExit(2)


def root():
    env = os.environ.get("CAMPAIGN_DIR")
    if env:
        return Path(env).resolve()
    here = Path.cwd().resolve()
    for d in (here, *here.parents):
        if (d / "campaign" / "campaign.json").exists():
            return d / "campaign"
    die("не нашёл campaign/campaign.json — запусти из workspace или задай CAMPAIGN_DIR")


def campaign_path(r):
    return r / "campaign.json"


def load_campaign(r):
    return json.loads(campaign_path(r).read_text(encoding="utf-8"))


def save_campaign(r, data):
    campaign_path(r).write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def npc_path(r, nid):
    return r / "npcs" / f"{nid}.json"


def load_npc(r, nid):
    p = npc_path(r, nid)
    if not p.exists():
        die(f"нет НПС «{nid}» — ожидался {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def save_npc(r, npc):
    npc_path(r, npc["id"]).write_text(
        json.dumps(npc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def all_npcs(r):
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted((r / "npcs").glob("*.json"))]


def signed(n):
    return f"+{n}" if n > 0 else str(n)


def att_line(npc, party):
    parts = []
    for pc in party:
        a = (npc.get("attitude") or {}).get(pc)
        if not a:
            continue
        why = f" ({a['why']})" if a.get("why") else ""
        parts.append(f"{pc} {signed(a.get('value', 0))}{why}")
    return " · ".join(parts)


# ---------- рендер ----------

def _life_lines(npc):
    life = npc.get("life") or {}
    out = []
    ro = life.get("routine") or {}
    bits = []
    for key, label in (("morning", "утро"), ("day", "день"), ("evening", "вечер")):
        if ro.get(key):
            bits.append(f"{label} — {ro[key]}")
    if ro.get("busy"):
        bits.append(f"сейчас занят(а): {ro['busy']}")
    if ro.get("where"):
        bits.append(f"где искать: {ro['where']}")
    if bits:
        out.append("  жизнь: " + "; ".join(bits))

    st = life.get("state") or []
    if st:
        parts = []
        for x in st:
            s = str(x.get("tag") or "").strip()
            if not s:
                continue
            if x.get("why"):
                s += f" ({x['why']})"
            if x.get("until"):
                s += f" [до: {x['until']}]"
            parts.append(s)
        if parts:
            out.append("  состояние: " + "; ".join(parts))

    ts = life.get("tastes") or []
    if ts:
        labels = {"like": "любит", "dislike": "не любит", "ritual": "ритуал"}
        parts = []
        for kind in ("like", "dislike", "ritual"):
            vals = [str(x.get("text", "")) for x in ts if x.get("kind", "like") == kind and x.get("text")]
            if vals:
                parts.append(f"{labels[kind]}: {', '.join(vals)}")
        if parts:
            out.append("  вкусы: " + "; ".join(parts))

    ties = life.get("ties") or []
    if ties:
        parts = []
        for t in ties:
            if not t.get("name"):
                continue
            s = f"{t['name']} ({t.get('kind') or '—'}, {signed(t.get('bond', 0))}"
            if t.get("duty"):
                s += f"; долг: {t['duty']}"
            if t.get("note"):
                s += f"; {t['note']}"
            parts.append(s + ")")
        if parts:
            out.append("  связи: " + "; ".join(parts))

    ms = life.get("memory") or []
    if ms:
        parts = []
        for m in ms:
            if not m.get("event"):
                continue
            s = f"«{m['event']}»"
            if m.get("as"):
                s += f" — помнит: «{m['as']}»"
            if m.get("feel"):
                s += f" [{m['feel']}"
                if m.get("weight") is not None:
                    s += f" {m['weight']}"
                s += "]"
            parts.append(s)
        if parts:
            out.append("  память: " + "; ".join(parts))

    ss = life.get("self_story") or ""
    bs = life.get("blind_spot") or ""
    if ss or bs:
        s = "  о себе:"
        if ss:
            s += f" «{ss}»"
        if bs:
            s += f"; слепое пятно: {bs}"
        out.append(s)

    cf = life.get("conflict") or {}
    cbits = []
    if cf.get("style"):
        cbits.append(f"в споре — {cf['style']}")
    if cf.get("repair"):
        cbits.append(f"мирится через: {cf['repair']}")
    if cf.get("grudge"):
        cbits.append(f"зло помнит: {cf['grudge']}")
    if cbits:
        out.append("  конфликт: " + "; ".join(cbits))

    cs = life.get("code_switch") or []
    if cs:
        parts = [f"с {x['with']} — {x['how']}" for x in cs if x.get("with") and x.get("how")]
        if parts:
            out.append("  с кем как: " + "; ".join(parts))

    rs = life.get("rumors") or []
    if rs:
        parts = []
        for x in rs:
            if not x.get("about") or not x.get("version"):
                continue
            s = f"о {x['about']}: «{x['version']}»"
            tail = []
            if x.get("source"):
                tail.append(f"от {x['source']}")
            if x.get("belief"):
                tail.append(str(x["belief"]))
            if tail:
                s += " (" + ", ".join(tail) + ")"
            parts.append(s)
        if parts:
            out.append("  слухи: " + "; ".join(parts))
    return out


def relations_path(r):
    """relations.json рядом со state/campaign.json или явный RELATIONS_FILE."""
    env = os.environ.get("RELATIONS_FILE")
    if env:
        p = Path(env).expanduser()
        return p if p.exists() else None
    state_env = os.environ.get("DND_STATE")
    if state_env:
        p = Path(state_env).expanduser().resolve().parent / "relations.json"
        if p.exists():
            return p
    p = r.parent / "state" / "relations.json"
    return p if p.exists() else None


def load_relations(r):
    p = relations_path(r)
    if not p:
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def find_relation_person(relations, npc):
    people = relations.get("people") or {}
    nid = npc.get("id")
    name = str(npc.get("name") or "").strip().casefold()
    for pid, person in people.items():
        if not isinstance(person, dict):
            continue
        if nid and (pid == nid or person.get("dossier_id") == nid):
            return pid
        names = [pid, person.get("name") or "", *(person.get("aliases") or [])]
        if name and any(str(x).strip().casefold() == name for x in names if str(x).strip()):
            return pid
    return None


def render_relation_lines(npc, relations):
    if not isinstance(relations, dict):
        return []
    pid = find_relation_person(relations, npc)
    if not pid:
        return []
    people = relations.get("people") or {}
    status_labels = {
        "active": "активно", "estranged": "в ссоре/отчуждены",
        "broken": "разорвано", "ended": "завершено", "planned": "готовится",
    }
    union_labels = {"marriage": "брак", "triad": "триада", "partnership": "союз", "betrothal": "помолвка"}
    label = lambda x: (people.get(x) or {}).get("name") or x  # noqa: E731
    links = []
    for edge in relations.get("edges") or []:
        if not isinstance(edge, dict):
            continue
        if edge.get("a") == pid:
            other = edge.get("b")
            role = edge.get("b_role") or edge.get("type")
        elif edge.get("b") == pid:
            other = edge.get("a")
            role = edge.get("a_role") or edge.get("type")
        else:
            continue
        status = edge.get("status", "active")
        bit = f"{label(other)} — {role}"
        if status != "active":
            bit += f" [{status_labels.get(status, status)}]"
        if edge.get("note"):
            bit += f" ({edge['note']})"
        links.append(bit)
    out = []
    if links:
        out.append("Связи (граф): " + "; ".join(links))
    unions = [u for u in relations.get("unions") or [] if isinstance(u, dict) and pid in (u.get("members") or [])]
    if unions:
        bits = []
        for union in unions:
            others = [label(x) for x in union.get("members", []) if x != pid]
            bits.append(
                f"{union_labels.get(union.get('kind'), union.get('kind'))} с {', '.join(others)}"
                f" (с дня {union.get('since_day', '—')}; {status_labels.get(union.get('status'), union.get('status'))})"
                + (f" — {union['note']}" if union.get("note") else "")
            )
        out.append("Союзы (граф): " + "; ".join(bits))
    return out


def render_pack(npc, party, gm=False, relations=None):
    out = []
    head = f"{npc['name']} · {npc.get('kind', 'npc')} · {npc.get('tier', 'C')}"
    if npc.get("role"):
        head += f" · {npc['role']}"
    out.append(head)
    out.append(gender_line(npc))

    v = npc.get("voice") or {}
    if v.get("register"):
        out.append(f"Голос: {v['register']}")
    if v.get("never"):
        out.append("Никогда: " + "; ".join(v["never"]))
    if v.get("tics"):
        out.append("Тики: " + "; ".join(v["tics"]))
    calls = v.get("calls") or {}
    if calls:
        out.append("Обращения: " + ", ".join(f"{k} — «{x}»" for k, x in calls.items()))
    if npc.get("anchors"):
        out.append("Якоря: " + " / ".join(f"«{a}»" for a in npc["anchors"][:3]))

    a = att_line(npc, party)
    if a:
        out.append("К вам: " + a)

    if npc.get("wants"):
        out.append("Хочет: " + "; ".join(npc["wants"]))
    if npc.get("worldview"):
        out.append("Правила: " + "; ".join(npc["worldview"]))
    for t in npc.get("triggers") or []:
        out.append(f"Триггер: {t.get('when')} → {t.get('then')}")

    c = npc.get("companion")
    if c:
        if c.get("now_wants"):
            out.append(f"Сейчас хочет: {c['now_wants']}")
        cl = c.get("clock")
        if cl and cl.get("name"):
            out.append(f"Часы «{cl['name']}»: {cl.get('value', 0)}/{cl.get('max', 6)}")
        if c.get("unprompted"):
            out.append("Без приказа: " + ", ".join(c["unprompted"]))
        if c.get("idle"):
            out.append("Скучает: " + ", ".join(c["idle"]))
        if c.get("cant_stand"):
            out.append("Не выносит: " + c["cant_stand"])
        if c.get("order_conflict"):
            out.append("Приказ против ценностей: " + c["order_conflict"])

    ro = npc.get("romance")
    if ro:
        romantic = (
            ro.get("stage", "интерес") != "интерес"
            or ro.get("pull", 0)
            or ro.get("trust", 0)
        )
        if romantic:
            out.append(
                f"Роман: {ro.get('stage', 'интерес')} · тяга {ro.get('pull', 0)} · доверие {ro.get('trust', 0)}"
            )
        if ro.get("status") and ro.get("status") != "open":
            out.append("  статус: " + romance_status_line(ro))
        elif ro.get("status") == "open" and ro.get("note"):
            out.append("  статус: " + romance_status_line(ro))
        if ro.get("attraction_profile"):
            out.append("  тянет: " + "; ".join(ro["attraction_profile"]))
        if ro.get("criteria"):
            out.append("  критерии: " + "; ".join(ro["criteria"]))
        if ro.get("will_not_forgive"):
            out.append("  не простит: " + "; ".join(ro["will_not_forgive"]))
        for p in ro.get("promises") or []:
            if p.get("status") != "выполнено":
                out.append(f"  обещание: «{p['text']}» — {p['status']} (s{p.get('s', '?')})")
        for rv in romance_rivals(ro):
            who = rv.get("name") or rv.get("id") or "?"
            line = f"  соперница/соперник: {who}"
            if rv.get("opinion"):
                line += f" — «{rv['opinion']}»"
            if rv.get("bond") is not None:
                line += f", связь {signed(rv.get('bond', 0))}"
            out.append(line)
        hd = ro.get("hidden")
        if isinstance(hd, dict) and hd.get("active"):
            line = "  тайно (не раскрывать игроку): " + (hd.get("reason") or "скрытая влюблённость")
            if hd.get("signs"):
                line += " · знаки: " + "; ".join(hd["signs"])
            out.append(line)
        mk = ro.get("mask")
        if mk:
            bits = []
            if mk.get("stage"):
                bits.append(str(mk["stage"]))
            if mk.get("pull") is not None:
                bits.append(f"тяга {mk['pull']}")
            if mk.get("trust") is not None:
                bits.append(f"доверие {mk['trust']}")
            line = "  маска (показное): " + " · ".join(bits)
            if mk.get("why"):
                line += f" — {mk['why']}"
            out.append(line)
        tp = ro.get("temptation")
        if tp:
            line = (
                f"  соблазн/сватовство: {tp.get('who', '?')} — {tp.get('offer', '')}"
                f" · колебание {tp.get('value', 0)}/{tp.get('max', 5)}"
            )
            if tp.get("stakes"):
                line += f" · ставка: {tp['stakes']}"
            out.append(line)
        if ro.get("cost"):
            last = ro["cost"][-1]
            out.append(f"  цена: {last['text']} (s{last.get('s', '?')})")

    portraits = list(npc.get("portrait") or [])
    if ro:
        for p in ro.get("portrait") or []:
            if p not in portraits:
                portraits.append(p)
    for p in portraits:
        out.append(f"  портрет: «{p['claim']}» — {p['state']}")

    for g in npc.get("growth") or []:
        line = (
            f"  среда: {g.get('source', '?')} → {g.get('direction', '')}"
            f" · {g.get('value', 0)}/{g.get('max', 4)}"
            f" (дней {g.get('days', 0)}, шаг {g.get('step_days', 30)} дн.)"
        )
        if g.get("note"):
            line += f" — {g['note']}"
        out.append(line)

    out.extend(_life_lines(npc))
    out.extend(render_relation_lines(npc, relations))

    if npc.get("not_saying"):
        out.append("Не говорит: " + "; ".join(npc["not_saying"]))

    if gm:
        if npc.get("fears"):
            out.append("Боится: " + "; ".join(npc["fears"]))
        if npc.get("secrets"):
            out.append("ТАЙНЫ: " + "; ".join(npc["secrets"]))
        if npc.get("knows"):
            out.append("ЗНАЕТ: " + "; ".join(npc["knows"]))
        if npc.get("not_knows"):
            out.append("НЕ ЗНАЕТ: " + "; ".join(npc["not_knows"]))
    return "\n".join(out)


def render_show(npc, relations=None):
    out = [render_pack(npc, list((npc.get("attitude") or {}).keys()), gm=True, relations=relations)]
    eps = npc.get("episodes") or []
    if eps:
        out.append("Эпизоды:")
        for e in eps[-8:]:
            out.append(f"  s{e.get('s', '?')}: {e['text']}")
    return "\n".join(out)


# ---------- команды ----------

def cmd_list(args):
    r = root()
    camp = load_campaign(r)
    party = camp.get("party", [])
    rows = []
    for n in all_npcs(r):
        ro = n.get("romance") or {}
        romantic = ro and (
            ro.get("stage", "интерес") != "интерес" or ro.get("pull", 0) or ro.get("trust", 0)
        )
        cl = ((n.get("companion") or {}).get("clock")) or {}
        rows.append(
            [
                n["id"],
                n.get("name", ""),
                n.get("gender") or "—",
                n.get("tier", "C"),
                n.get("kind", "npc"),
                ro.get("stage", "—") if romantic else "—",
                f"{ro.get('pull', '—')}/{ro.get('trust', '—')}" if romantic else "—",
                f"{cl.get('value', 0)}/{cl.get('max', 6)}" if cl else "—",
                att_line(n, party) or "—",
            ]
        )
    head = ["id", "имя", "пол", "тир", "кто", "роман", "тяга/дов", "часы", "отношение"]
    widths = [max(len(str(x)) for x in col) for col in zip(head, *rows)] if rows else [len(h) for h in head]
    for line in [head, *rows]:
        print("  ".join(str(c).ljust(w) for c, w in zip(line, widths)).rstrip())
    print(f"\nсессия: {camp.get('session', 0)} · партия: {', '.join(party)}")


def cmd_show(args):
    r = root()
    print(render_show(load_npc(r, args.id), relations=load_relations(r)))


def cmd_pack(args):
    r = root()
    camp = load_campaign(r)
    party = camp.get("party", [])
    relations = load_relations(r)
    blocks = []
    for nid in args.ids:
        blocks.append(render_pack(load_npc(r, nid), party, gm=args.gm, relations=relations))
    if args.scene:
        print(f"СЦЕНА: {args.scene}")
        print()
    print("\n\n".join(blocks))


def cmd_log(args):
    r = root()
    camp = load_campaign(r)
    npc = load_npc(r, args.id)
    npc.setdefault("episodes", []).append({"s": camp.get("session", 0), "text": args.text})
    save_npc(r, npc)
    print(f"записано в {npc['name']} (s{camp.get('session', 0)}): {args.text}")


def cmd_feel(args):
    r = root()
    npc = load_npc(r, args.id)
    ro = npc.setdefault("romance", {"stage": "интерес", "pull": 0, "trust": 0})
    if args.pull:
        ro["pull"] = max(0, min(10, ro.get("pull", 0) + args.pull))
    if args.trust:
        ro["trust"] = max(0, min(10, ro.get("trust", 0) + args.trust))
    if args.stage:
        if args.stage not in STAGES:
            die(f"стадия должна быть одной из: {', '.join(STAGES)}")
        ro["stage"] = args.stage
    save_npc(r, npc)
    print(f"{npc['name']}: {ro['stage']} · тяга {ro.get('pull', 0)} · доверие {ro.get('trust', 0)}")


def cmd_mask(args):
    r = root()
    npc = load_npc(r, args.id)
    ro = npc.setdefault("romance", {"stage": "интерес", "pull": 0, "trust": 0})
    if args.clear:
        ro.pop("mask", None)
        save_npc(r, npc)
        print(f"{npc['name']}: маска снята; настоящие чувства — {ro.get('stage', 'интерес')} · тяга {ro.get('pull', 0)} · доверие {ro.get('trust', 0)}")
        return
    mk = ro.setdefault("mask", {})
    if args.stage is not None:
        mk["stage"] = args.stage
    if args.pull is not None:
        mk["pull"] = max(0, min(10, args.pull))
    if args.trust is not None:
        mk["trust"] = max(0, min(10, args.trust))
    if args.why:
        mk["why"] = args.why
    if not mk:
        die("укажи --stage / --pull / --trust / --why или --clear")
    save_npc(r, npc)
    bits = [str(mk.get("stage", "—"))]
    if mk.get("pull") is not None:
        bits.append(f"тяга {mk['pull']}")
    if mk.get("trust") is not None:
        bits.append(f"доверие {mk['trust']}")
    line = f"{npc['name']}: маска (показное) — " + " · ".join(bits)
    if mk.get("why"):
        line += f" — {mk['why']}"
    print(line)
    print(f"  настоящее: {ro.get('stage', 'интерес')} · тяга {ro.get('pull', 0)} · доверие {ro.get('trust', 0)}")


def cmd_tempt(args):
    r = root()
    npc = load_npc(r, args.id)
    ro = npc.setdefault("romance", {"stage": "интерес", "pull": 0, "trust": 0})
    action = args.action or "show"
    tp = ro.get("temptation")

    def show():
        if not tp:
            print(f"{npc['name']}: активного соблазна/сватовства нет")
            return
        line = f"{npc['name']}: {tp.get('who', '?')} — {tp.get('offer', '')} · колебание {tp.get('value', 0)}/{tp.get('max', 5)}"
        if tp.get("stakes"):
            line += f" · ставка: {tp['stakes']}"
        if tp.get("why"):
            line += f" — {tp['why']}"
        print(line)

    if action == "show":
        show()
        return
    if action == "clear":
        ro.pop("temptation", None)
        save_npc(r, npc)
        print(f"{npc['name']}: соблазн/сватовство снято")
        return
    if action == "start":
        if tp:
            die("соблазн уже идёт — сначала tick/set или clear")
        if not args.who:
            die("нужен --who (кто сватается/соблазняет)")
        mx = args.max or 5
        if mx < 2:
            die("--max должно быть ≥ 2")
        ro["temptation"] = {
            "who": args.who,
            "offer": args.offer,
            "stakes": args.stakes,
            "value": 0,
            "max": mx,
            "why": args.why,
        }
        tp = ro["temptation"]
        save_npc(r, npc)
        show()
        return
    if not tp:
        die("соблазна нет — сначала start")
    mx = int(tp.get("max", 5))
    if action == "tick":
        tp["value"] = max(0, min(mx, int(tp.get("value", 0)) + args.n))
    elif action == "set":
        tp["value"] = max(0, min(mx, args.n))
    if args.why:
        tp["why"] = args.why
    save_npc(r, npc)
    show()
    if tp["value"] >= mx:
        print("⚠ КОЛЕБАНИЕ ПОЛНО: сцена выбора — любовь / долг / отсрочка (не решай за НПС автоматически).")


def cmd_arc(args):
    r = root()
    npc = load_npc(r, args.id)
    ro = npc.setdefault("romance", {"stage": "интерес", "pull": 0, "trust": 0})
    if args.status:
        if args.status not in ROMANCE_STATUSES:
            die(f"статус романа: {', '.join(ROMANCE_STATUSES)}")
        ro["status"] = args.status
    if args.note is not None:
        if args.note.strip():
            ro["note"] = args.note.strip()
        else:
            ro.pop("note", None)
    save_npc(r, npc)
    print(f"{npc['name']}: роман — {romance_status_line(ro)}")


def cmd_rival(args):
    r = root()
    npc = load_npc(r, args.id)
    ro = npc.setdefault("romance", {"stage": "интерес", "pull": 0, "trust": 0})
    action = args.action or "list"
    if action == "list":
        rvs = romance_rivals(ro)
        if not rvs:
            print(f"{npc['name']}: соперников/соперниц в досье нет")
            return
        for rv in rvs:
            who = rv.get("name") or rv.get("id") or "?"
            line = f"- {who}"
            if rv.get("id"):
                line += f" ({rv['id']})"
            if rv.get("opinion"):
                line += f" — «{rv['opinion']}»"
            if rv.get("bond") is not None:
                line += f", связь {signed(rv.get('bond', 0))}"
            print(line)
        return
    if action == "clear":
        ro.pop("rival", None)
        ro["rivals"] = []
        save_npc(r, npc)
        print(f"{npc['name']}: соперники/соперницы очищены")
        return
    raw = (args.who or "").strip()
    if not raw:
        die("нужен кто: id или имя соперницы/соперника")
    target_id = ""
    target_name = args.name.strip() if args.name else ""
    if npc_path(r, raw).exists():
        target_id = raw
        target_doc = load_npc(r, raw)
        target_name = target_name or target_doc.get("name") or raw
    elif not target_name:
        needle = raw.casefold()
        for other in all_npcs(r):
            names = [other.get("id", ""), other.get("name", "")]
            if any(str(x).casefold() == needle for x in names if x):
                target_id = other.get("id", "")
                target_name = other.get("name") or raw
                break
    target_name = target_name or raw
    if action == "add":
        if args.bond is not None and not -5 <= args.bond <= 5:
            die("связь с соперницей/соперником: от −5 до +5")
        # перенести старый одиночный rival в список, чтобы не дублировать
        if ro.get("rival") and "rivals" not in ro:
            ro["rivals"] = [ro["rival"]]
            ro.pop("rival", None)
        rivals = ro.setdefault("rivals", [])
        existing = None
        for rv in rivals:
            if not isinstance(rv, dict):
                continue
            if (target_id and rv.get("id") == target_id) or str(rv.get("name", "")).casefold() == target_name.casefold():
                existing = rv
                break
        if existing is None:
            existing = {"id": target_id, "name": target_name}
            if not target_id:
                existing.pop("id", None)
            rivals.append(existing)
        if args.opinion is not None:
            existing["opinion"] = args.opinion
        if args.bond is not None:
            existing["bond"] = args.bond
        save_npc(r, npc)
        print(f"{npc['name']}: соперник/соперница — {target_name}" + (f" ({target_id})" if target_id else ""))
        if existing.get("opinion"):
            print(f"  мнение: «{existing['opinion']}»")
        if existing.get("bond") is not None:
            print(f"  связь: {signed(existing['bond'])}")
        return
    # remove
    if ro.get("rival"):
        legacy = ro.get("rival")
        if (target_id and legacy.get("id") == target_id) or str(legacy.get("name", "")).casefold() == target_name.casefold() or str(legacy.get("name", "")).casefold() == raw.casefold():
            ro.pop("rival", None)
            save_npc(r, npc)
            print(f"{npc['name']}: соперник/соперница убрана — {legacy.get('name') or legacy.get('id')}")
            return
    rivals = ro.get("rivals") or []
    kept = []
    removed = None
    for rv in rivals:
        if not isinstance(rv, dict):
            continue
        match = (target_id and rv.get("id") == target_id) or str(rv.get("name", "")).casefold() in {target_name.casefold(), raw.casefold()}
        if match and removed is None:
            removed = rv
        else:
            kept.append(rv)
    if removed is None:
        die(f"соперник/соперница «{raw}» не найдены")
    ro["rivals"] = kept
    save_npc(r, npc)
    print(f"{npc['name']}: соперник/соперница убрана — {removed.get('name') or removed.get('id')}")


def cmd_hidden(args):
    r = root()
    npc = load_npc(r, args.id)
    ro = npc.setdefault("romance", {"stage": "интерес", "pull": 0, "trust": 0})
    action = args.action or "show"
    h = ro.get("hidden")
    if action == "show":
        if not isinstance(h, dict) or not h.get("active"):
            print(f"{npc['name']}: активной тайной влюблённости нет")
            return
        print(f"{npc['name']}: тайная влюблённость — {h.get('reason') or 'причина не указана'}")
        for s in h.get("signs") or []:
            print(f"  знак: {s}")
        if not h.get("signs"):
            print("  знаков пока нет — добавь 3–5 намёков (--sign \"...\")")
        return
    if action == "off":
        if not isinstance(h, dict):
            h = {}
        h["active"] = False
        if args.reason is not None:
            h["reason"] = args.reason
        ro["hidden"] = h
        save_npc(r, npc)
        print(f"{npc['name']}: тайная влюблённость снята/раскрыта")
        if args.reason:
            print(f"  причина/итог: {args.reason}")
        return
    if not isinstance(h, dict):
        h = {}
    h["active"] = True
    if args.reason is not None:
        h["reason"] = args.reason
    if args.sign:
        signs = h.setdefault("signs", [])
        for sign in args.sign:
            sign = str(sign).strip()
            if sign and sign not in signs:
                signs.append(sign)
    ro["hidden"] = h
    save_npc(r, npc)
    print(f"{npc['name']}: тайная влюблённость — {h.get('reason') or 'причина не указана'}")
    for s in h.get("signs") or []:
        print(f"  знак: {s}")


def cmd_circle(args):
    r = root()
    npcs = all_npcs(r)
    rows = []
    for n in npcs:
        ro = n.get("romance")
        if not isinstance(ro, dict) or not ro:
            continue
        active = (
            ro.get("stage", "интерес") != "интерес"
            or ro.get("pull", 0)
            or ro.get("trust", 0)
            or ro.get("status")
            or romance_rivals(ro)
            or ro.get("temptation")
            or (isinstance(ro.get("hidden"), dict) and ro["hidden"].get("active"))
        )
        if not active:
            continue
        rvs = romance_rivals(ro)
        rival_txt = ", ".join((rv.get("name") or rv.get("id") or "?") for rv in rvs) or "—"
        tp = ro.get("temptation")
        temp_txt = "—"
        if tp:
            temp_txt = f"{tp.get('who', '?')} {tp.get('value', 0)}/{tp.get('max', 5)}"
        hidden_txt = "тайно" if isinstance(ro.get("hidden"), dict) and ro["hidden"].get("active") else "—"
        rows.append([
            n.get("id", "?"),
            n.get("name", "?"),
            ro.get("stage", "интерес"),
            f"{ro.get('pull', 0)}/{ro.get('trust', 0)}",
            ROMANCE_STATUS_LABELS.get(ro.get("status") or "open", ro.get("status") or "open"),
            rival_txt,
            temp_txt,
            hidden_txt,
        ])
    if not rows:
        print("Романтический круг пуст: в досье нет открытых романтических линий.")
        print("Заведи блок romance (импортом criteria/attraction_profile или feel), затем rival/arc/hidden.")
        return
    head = ["id", "имя", "стадия", "тяга/дов", "статус", "соперники", "соблазн", "скрыто"]
    print(f"Романтический круг ({len(rows)}):")
    widths = [max(len(str(x)) for x in col) for col in zip(head, *rows)]
    for line in [head, *rows]:
        print("  ".join(str(c).ljust(w) for c, w in zip(line, widths)).rstrip())
    print(f"\nлиний в круге: {len(rows)}")


def cmd_growth(args):
    r = root()
    npc = load_npc(r, args.id)
    gl = npc.setdefault("growth", [])
    action = args.action or "list"
    key = args.key

    def line_of(g):
        s = (
            f"{g.get('id', '?')}: {g.get('source', '?')} → {g.get('direction', '')}"
            f" · {g.get('value', 0)}/{g.get('max', 4)}"
            f" (дней {g.get('days', 0)}, шаг {g.get('step_days', 30)} дн.)"
        )
        if g.get("note"):
            s += f" — {g['note']}"
        return s

    if action == "list":
        if not gl:
            print(f"{npc['name']}: влияний среды нет")
            return
        for g in gl:
            print(line_of(g))
        return
    if not key:
        die("нужен ключ влияния (например, school)")
    if action == "add":
        if any(g.get("id") == key for g in gl):
            die(f"влияние «{key}» уже есть")
        if not args.source or not args.direction:
            die("нужны --source и --direction")
        mx = args.max or 4
        sd = args.step_days or 30
        if mx < 2:
            die("--max должно быть ≥ 2")
        if sd < 14:
            die("--step-days должно быть ≥ 14: привычки меняются месяцами, не мгновенно")
        g = {
            "id": key,
            "source": args.source,
            "direction": args.direction,
            "value": 0,
            "max": mx,
            "step_days": sd,
            "days": 0,
            "note": args.note,
        }
        gl.append(g)
        save_npc(r, npc)
        print(f"{npc['name']}: среда «{key}» добавлена — {line_of(g)}")
        return
    g = next((x for x in gl if x.get("id") == key), None)
    if not g:
        die(f"нет влияния «{key}»")
    if action == "tick":
        if args.days <= 0:
            die("нужно --days > 0: только реальные игровые дни в этой среде")
        before = int(g.get("value", 0))
        g["days"] = int(g.get("days", 0)) + args.days
        sd = max(1, int(g.get("step_days", 30)))
        mx = int(g.get("max", 4))
        g["value"] = min(mx, g["days"] // sd)
        if args.note:
            g["note"] = args.note
        save_npc(r, npc)
        print(f"{npc['name']}: «{key}» — дней {g['days']}, ступень {g['value']}/{mx}")
        if g["value"] > before:
            print(f"ШАГ +{g['value'] - before}: одна маленькая перемена в сторону «{g.get('direction', '')}». Покажи её в сцене, не объявляй.")
        if g["value"] >= mx:
            print("УКОРЕНИЛОСЬ: привычка стала частью НПС; в сильном стрессе может вернуться старое.")
        return
    if action == "remove":
        npc["growth"] = [x for x in gl if x.get("id") != key]
        save_npc(r, npc)
        print(f"{npc['name']}: влияние «{key}» убрано")
        return
    if action == "set":
        mx = int(g.get("max", 4))
        g["value"] = max(0, min(mx, args.n))
        save_npc(r, npc)
        print(f"{npc['name']}: «{key}» — ступень {g['value']}/{mx}")
        return


def cmd_life(args):
    r = root()
    npc = load_npc(r, args.id)
    life = npc.setdefault("life", {})
    parts = list(args.parts or [])
    action = parts[0] if parts else "show"
    rest = parts[1:]
    name = npc["name"]

    def save_and(msg):
        save_npc(r, npc)
        print(f"{name}: {msg}")

    if action == "show":
        lines = _life_lines(npc)
        if not lines:
            print(f"{name}: живой слой пока не описан")
            return
        print(f"{name} — живой слой:")
        for line in lines:
            print(line.strip())
        return

    if action == "routine":
        ro = life.setdefault("routine", {})
        changed = False
        for k in ("morning", "day", "evening", "where", "busy"):
            v = getattr(args, k)
            if v is not None:
                ro[k] = v
                changed = True
        if not changed:
            die("укажи --morning / --day / --evening / --where / --busy")
        save_and("рутина обновлена")
        return

    if action == "state":
        if not rest:
            die("state add <тег> [--why ...] [--until ...] | state clear <тег|all>")
        op = rest[0]
        states = life.setdefault("state", [])
        if op == "add":
            if len(rest) < 2 or not rest[1].strip():
                die("нужен тег состояния")
            tag = rest[1].strip()
            item = next((x for x in states if x.get("tag") == tag), None)
            if item is None:
                item = {"tag": tag, "why": "", "until": ""}
                states.append(item)
            if args.why is not None:
                item["why"] = args.why
            if args.until is not None:
                item["until"] = args.until
            save_and(f"состояние «{tag}»")
            return
        if op == "clear":
            if len(rest) < 2:
                die("state clear <тег|all>")
            target = rest[1]
            if target == "all":
                life["state"] = []
            else:
                life["state"] = [x for x in states if x.get("tag") != target]
            save_and(f"состояние снято: {target}")
            return
        die("state: только add или clear")

    if action == "taste":
        if not rest:
            die("taste add <текст> --kind like|dislike|ritual | taste remove <текст>")
        op = rest[0]
        tastes = life.setdefault("tastes", [])
        if op == "add":
            if len(rest) < 2 or not rest[1].strip():
                die("нужен текст вкуса или ритуала")
            text = rest[1].strip()
            kind = args.kind or "like"
            if kind not in ("like", "dislike", "ritual"):
                die("--kind: like | dislike | ritual")
            item = next((x for x in tastes if x.get("text") == text), None)
            if item is None:
                tastes.append({"kind": kind, "text": text})
            else:
                item["kind"] = kind
            save_and(f"вкус/ритуал: {text}")
            return
        if op == "remove":
            if len(rest) < 2:
                die("taste remove <текст>")
            text = rest[1]
            before = len(tastes)
            life["tastes"] = [x for x in tastes if x.get("text") != text]
            if len(life["tastes"]) == before:
                die("такой вкус не найден")
            save_and("вкус убран")
            return
        die("taste: add или remove")

    if action == "tie":
        if not rest:
            die("tie add <имя> [--kind ...] [--bond N] [--duty ...] [--note ...] | tie remove <имя>")
        op = rest[0]
        ties = life.setdefault("ties", [])
        if op == "add":
            if len(rest) < 2 or not rest[1].strip():
                die("нужно имя связи")
            tname = rest[1].strip()
            bond = args.bond if args.bond is not None else 0
            if not -5 <= bond <= 5:
                die("--bond в диапазоне −5..+5")
            item = next((x for x in ties if x.get("name") == tname), None)
            if item is None:
                item = {"name": tname, "kind": "", "bond": 0, "duty": "", "note": ""}
                ties.append(item)
            if args.kind is not None:
                item["kind"] = args.kind
            if args.bond is not None:
                item["bond"] = bond
            if args.duty is not None:
                item["duty"] = args.duty
            if args.note is not None:
                item["note"] = args.note
            save_and(f"связь «{tname}»")
            return
        if op == "remove":
            if len(rest) < 2:
                die("tie remove <имя>")
            tname = rest[1]
            before = len(ties)
            life["ties"] = [x for x in ties if x.get("name") != tname]
            if len(life["ties"]) == before:
                die("такая связь не найдена")
            save_and("связь убрана")
            return
        die("tie: add или remove")

    if action == "memory":
        if not rest:
            die("memory add <событие> [--as ...] [--feel ...] [--weight 1..3] | memory remove <номер>")
        op = rest[0]
        ms = life.setdefault("memory", [])
        if op == "add":
            if len(rest) < 2 or not rest[1].strip():
                die("нужно событие")
            event = rest[1].strip()
            weight = args.weight if args.weight is not None else 1
            if weight not in (1, 2, 3):
                die("--weight: 1..3")
            ms.append({
                "event": event,
                "as": args.as_ or "",
                "feel": args.feel or "",
                "weight": weight,
            })
            save_and("запись памяти добавлена")
            return
        if op == "remove":
            if len(rest) < 2:
                die("memory remove <номер>")
            try:
                idx = int(rest[1])
            except ValueError:
                die("номер памяти должен быть числом")
            if not 1 <= idx <= len(ms):
                die("нет такой записи памяти")
            ms.pop(idx - 1)
            save_and("запись памяти убрана")
            return
        die("memory: add или remove")

    if action == "self":
        if args.story is None and args.blind is None:
            die("укажи --story и/или --blind")
        if args.story is not None:
            life["self_story"] = args.story
        if args.blind is not None:
            life["blind_spot"] = args.blind
        save_and("самоописание обновлено")
        return

    if action == "conflict":
        if args.style is None and args.repair is None and args.grudge is None:
            die("укажи --style / --repair / --grudge")
        cf = life.setdefault("conflict", {})
        if args.style is not None:
            cf["style"] = args.style
        if args.repair is not None:
            cf["repair"] = args.repair
        if args.grudge is not None:
            cf["grudge"] = args.grudge
        save_and("стиль конфликта обновлён")
        return

    if action == "codeswitch":
        if not rest:
            die("codeswitch add <с кем> <как> | codeswitch remove <с кем>")
        op = rest[0]
        cs = life.setdefault("code_switch", [])
        if op == "add":
            if len(rest) < 3:
                die("нужны: с кем и как")
            with_, how = rest[1].strip(), rest[2].strip()
            item = next((x for x in cs if x.get("with") == with_), None)
            if item is None:
                cs.append({"with": with_, "how": how})
            else:
                item["how"] = how
            save_and("манера общения добавлена")
            return
        if op == "remove":
            if len(rest) < 2:
                die("codeswitch remove <с кем>")
            with_ = rest[1]
            before = len(cs)
            life["code_switch"] = [x for x in cs if x.get("with") != with_]
            if len(life["code_switch"]) == before:
                die("такая манера не найдена")
            save_and("манера общения убрана")
            return
        die("codeswitch: add или remove")

    if action == "rumor":
        if not rest:
            die("rumor add <о ком> <версия> [--source ...] [--belief ...] | rumor remove <номер>")
        op = rest[0]
        rs = life.setdefault("rumors", [])
        if op == "add":
            if len(rest) < 3:
                die("нужны: о ком и версия слуха")
            rs.append({
                "about": rest[1].strip(),
                "version": rest[2].strip(),
                "source": args.source or "",
                "belief": args.belief or "",
            })
            save_and("слух записан")
            return
        if op == "remove":
            if len(rest) < 2:
                die("rumor remove <номер>")
            try:
                idx = int(rest[1])
            except ValueError:
                die("номер слуха должен быть числом")
            if not 1 <= idx <= len(rs):
                die("нет такого слуха")
            rs.pop(idx - 1)
            save_and("слух убран")
            return
        die("rumor: add или remove")

    die(f"неизвестное действие жизни: {action}")


def cmd_att(args):
    r = root()
    npc = load_npc(r, args.id)
    att = npc.setdefault("attitude", {})
    cur = att.setdefault(args.pc, {"value": 0, "why": ""})
    cur["value"] = max(-5, min(5, cur.get("value", 0) + args.delta))
    if args.why:
        cur["why"] = args.why
    save_npc(r, npc)
    print(f"{npc['name']} → {args.pc}: {signed(cur['value'])} ({cur.get('why', '')})")


def cmd_promise(args):
    r = root()
    camp = load_campaign(r)
    npc = load_npc(r, args.id)
    ro = npc.setdefault("romance", {"stage": "интерес", "pull": 0, "trust": 0})
    ro.setdefault("promises", []).append(
        {"text": args.text, "s": camp.get("session", 0), "status": "не выполнено"}
    )
    save_npc(r, npc)
    print(f"обещание записано ({npc['name']}, s{camp.get('session', 0)}): {args.text}")


def cmd_resolve(args):
    r = root()
    npc = load_npc(r, args.id)
    pr = ((npc.get("romance") or {}).get("promises")) or []
    if not 1 <= args.n <= len(pr):
        die(f"у {npc['name']} обещаний: {len(pr)}")
    pr[args.n - 1]["status"] = "выполнено" if args.kept else "нарушено"
    save_npc(r, npc)
    print(f"{npc['name']}: «{pr[args.n - 1]['text']}» — {pr[args.n - 1]['status']}")


def cmd_clock(args):
    r = root()
    npc = load_npc(r, args.id)
    cl = ((npc.get("companion") or {}).get("clock")) or {}
    if not cl:
        die(f"у {npc['name']} нет часов")
    cl["value"] = max(0, min(cl.get("max", 6), cl.get("value", 0) + args.delta))
    save_npc(r, npc)
    print(f"часы «{cl['name']}»: {cl['value']}/{cl.get('max', 6)}")
    if cl["value"] >= cl.get("max", 6):
        print("ЧАСЫ ПОЛНЫ: она больше не ждёт — идёт сама.")


def cmd_session(args):
    r = root()
    camp = load_campaign(r)
    if args.action != "end":
        print(f"сессия {camp.get('session', 0)} · {camp.get('name', '')}")
        return
    camp["session"] = camp.get("session", 0) + 1
    save_campaign(r, camp)
    tl = r / "timeline.md"
    stamp = date.today().isoformat()
    with tl.open("a", encoding="utf-8") as f:
        f.write(f"\n## Сессия {camp['session']} — {stamp}\n\n- \n")
    print(f"сессия {camp['session']} открыта. Журнал: {tl}")
    fl = load_fronts(r).get("fronts", [])
    if fl:
        print("\nФронты к новой сессии:")
        for fr in fl:
            mark = "  ⚠ ПОЛОН — разыграй" if fr["value"] >= fr["max"] else ""
            print(f"  {fr['id']}: {fr['name']} — {fr['value']}/{fr['max']}{mark}")
        print("  (двинь фронты, которые продвинулись без игрока)")


def cmd_portrait(args):
    r = root()
    camp = load_campaign(r)
    npc = load_npc(r, args.id)
    claims = npc.setdefault("portrait", [])
    for p in claims:
        if p.get("claim", "").lower() == args.claim.lower():
            p["state"] = args.state
            if args.state == "доказано":
                p["s"] = camp.get("session", 0)
            break
    else:
        claims.append({"claim": args.claim, "state": args.state})
        if args.state == "доказано":
            claims[-1]["s"] = camp.get("session", 0)
    save_npc(r, npc)
    print(f"портрет {npc['name']}: «{args.claim}» — {args.state}")


def cmd_criterion(args):
    r = root()
    npc = load_npc(r, args.id)
    ro = npc.setdefault("romance", {"stage": "интерес", "pull": 0, "trust": 0})
    field = "will_not_forgive" if args.negative else "criteria"
    items = ro.setdefault(field, [])
    if args.text not in items:
        items.append(args.text)
    save_npc(r, npc)
    print(f"{npc['name']} · {field}: {args.text}")


def snaps_dir(r):
    return r / ".snapshots"


def cmd_snapshot(args):
    r = root()
    name = args.name or f"s{load_campaign(r).get('session', 0)}"
    d = snaps_dir(r) / name
    if d.exists():
        die(f"снапшот «{name}» уже есть")
    (d / "npcs").mkdir(parents=True)
    shutil.copy2(campaign_path(r), d / "campaign.json")
    if fronts_path(r).exists():
        shutil.copy2(fronts_path(r), d / "fronts.json")
    files = list((r / "npcs").glob("*.json"))
    for p in files:
        shutil.copy2(p, d / "npcs" / p.name)
    print(f"снапшот «{name}»: {len(files)} НПС")


def cmd_restore(args):
    r = root()
    d = snaps_dir(r) / args.name
    if not d.exists():
        die(f"нет снапшота «{args.name}»")
    shutil.copy2(d / "campaign.json", campaign_path(r))
    snap_fronts = d / "fronts.json"
    if snap_fronts.exists():
        shutil.copy2(snap_fronts, fronts_path(r))
    elif fronts_path(r).exists():
        fronts_path(r).unlink()
    for p in (d / "npcs").glob("*.json"):
        shutil.copy2(p, r / "npcs" / p.name)
    print(f"восстановлен «{args.name}»")


def cmd_snapshots(args):
    r = root()
    d = snaps_dir(r)
    names = sorted(p.name for p in d.iterdir() if p.is_dir()) if d.exists() else []
    print("\n".join(names) if names else "снапшотов нет")


def blank_npc(nid, name, tier="C", kind="npc"):
    npc = {
        "id": nid,
        "name": name,
        "gender": "",
        "tier": tier,
        "kind": kind,
        "role": "",
        "voice": {"register": "", "tics": [], "never": [], "calls": {}},
        "anchors": [],
        "worldview": [],
        "wants": [],
        "fears": [],
        "triggers": [],
        "not_saying": [],
        "secrets": [],
        "knows": [],
        "not_knows": [],
        "attitude": {},
        "portrait": [],
        "episodes": [],
        "growth": [],
        "life": {},
    }
    if kind == "companion":
        npc["companion"] = {
            "now_wants": "",
            "clock": {"name": "", "value": 0, "max": 6},
            "unprompted": [],
            "idle": [],
            "cant_stand": "",
            "order_conflict": "",
        }
    return npc


def find_cli():
    env = os.environ.get("OPENCODE_CLI")
    if env and Path(env).exists():
        return env
    base = Path(os.environ.get("APPDATA", "")) / "ai.opencode.desktop" / "cli"
    if base.exists():
        for p in sorted(base.glob("*/opencode-cli.exe"), reverse=True):
            return str(p)
    return None


def api_get(path):
    cli = find_cli()
    if not cli:
        die("не нашёл opencode-cli.exe — задай OPENCODE_CLI")
    import subprocess

    try:
        p = subprocess.run([cli, "api", "get", path], capture_output=True, timeout=120)
    except Exception as e:
        die(f"вызов API не удался: {e}")
    if p.returncode != 0:
        die("API вернул ошибку: " + p.stderr.decode("utf-8", "replace")[:300])
    try:
        return json.loads(p.stdout.decode("utf-8", "replace"))
    except Exception as e:
        die(f"не разобрал ответ API: {e}")


def cmd_sessions(args):
    data = api_get("/api/session").get("data", [])
    rows = []
    for s in data:
        t = s.get("time", {}).get("created", 0) / 1000
        stamp = date.fromtimestamp(t).isoformat() if t else "?"
        rows.append([s.get("id", ""), stamp, (s.get("title") or "")[:48]])
    for r_ in rows[: args.limit]:
        print(f"{r_[0]}  {r_[1]}  {r_[2]}")
    print(f"\nвсего: {len(rows)}")


def cmd_transcript(args):
    r = root()
    sid = args.session or os.environ.get("OPENCODE_SESSION_ID")
    if not sid:
        die("нет OPENCODE_SESSION_ID — укажи --session ses_…")
    data = api_get(f"/api/session/{sid}/message").get("data", [])
    blocks, users, answers = [], 0, 0
    for m in data:
        kind = m.get("type")
        if kind == "user":
            text = (m.get("text") or "").strip()
            if text:
                users += 1
                blocks.append(f"## Игрок\n\n{text}")
        elif kind == "assistant":
            parts = [c.get("text", "").strip() for c in (m.get("content") or []) if c.get("type") == "text"]
            text = "\n\n".join(x for x in parts if x)
            if text:
                answers += 1
                blocks.append(f"## ГМ\n\n{text}")
    out = Path(args.out) if args.out else r / "import" / f"{sid}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        f"# Стенограмма {sid}\n\nсообщений игрока: {users} · ответов ГМа: {answers}\n\n" + "\n\n".join(blocks) + "\n",
        encoding="utf-8",
    )
    size = out.stat().st_size
    print(f"{out}\nблоков: {len(blocks)} · {size} байт")
    if size > 120_000:
        print("файл большой: читай частями через read с offset/limit")


LIST_KEYS = {
    "tics": ("voice", "tics"),
    "never": ("voice", "never"),
    "wants": ("wants",),
    "fears": ("fears",),
    "worldview": ("worldview",),
    "secrets": ("secrets",),
    "knows": ("knows",),
    "not_knows": ("not_knows",),
    "not_saying": ("not_saying",),
    "anchors": ("anchors",),
    "criteria": ("romance", "criteria"),
    "will_not_forgive": ("romance", "will_not_forgive"),
    "unprompted": ("companion", "unprompted"),
    "idle": ("companion", "idle"),
}


def split_list(value):
    raw = value.replace(" | ", ";").split(";")
    return [x.strip() for x in raw if x.strip()]


def ensure_path(obj, path):
    for key in path:
        obj = obj.setdefault(key, {})
    return obj


def parse_draft(text, session):
    blocks, cur = [], None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("###"):
            parts = [p.strip() for p in line[3:].split("|")]
            nid = parts[0]
            name = parts[1] if len(parts) > 1 and parts[1] else nid
            tier = parts[2] if len(parts) > 2 and parts[2] in ("A", "B", "C") else "B"
            kind = parts[3] if len(parts) > 3 and parts[3] in ("npc", "companion") else "npc"
            cur = {"id": nid, "name": name, "tier": tier, "kind": kind, "lines": []}
            blocks.append(cur)
            continue
        if cur is not None:
            cur["lines"].append(line)
    return blocks


def apply_block(r, camp, block):
    path = npc_path(r, block["id"])
    npc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else blank_npc(
        block["id"], block["name"], block["tier"], block["kind"]
    )
    npc["name"] = block["name"] or npc.get("name")
    npc["tier"] = block["tier"]
    npc["kind"] = block["kind"]
    session = camp.get("session", 0)

    if block["kind"] == "companion" and "companion" not in npc:
        npc.update(blank_npc(block["id"], block["name"], block["tier"], "companion"))

    for line in block["lines"]:
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        key, val = key.strip().lower(), val.strip()

        if key == "role":
            npc["role"] = val
        elif key == "gender":
            g = normalize_gender(val)
            if not g:
                die(f"пол «{val}»: допустимо м, ж, ср или ? (или мужской/женский/неизвестно)")
            npc["gender"] = g
        elif key == "voice":
            npc.setdefault("voice", {})["register"] = val
        elif key == "calls":
            calls = {}
            for pair in split_list(val):
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    calls[k.strip()] = v.strip()
            npc.setdefault("voice", {})["calls"] = calls
        elif key == "now_wants":
            npc.setdefault("companion", {})["now_wants"] = val
        elif key == "cant_stand":
            npc.setdefault("companion", {})["cant_stand"] = val
        elif key == "order_conflict":
            npc.setdefault("companion", {})["order_conflict"] = val
        elif key == "clock":
            parts = [p.strip() for p in val.split("|")]
            cl = {"name": parts[0], "value": 0, "max": 6}
            if len(parts) > 1 and parts[1].isdigit():
                cl["value"] = int(parts[1])
            if len(parts) > 2 and parts[2].isdigit():
                cl["max"] = int(parts[2])
            npc.setdefault("companion", {})["clock"] = cl
        elif key == "trigger":
            if "=>" in val:
                when, then = val.split("=>", 1)
                npc.setdefault("triggers", []).append({"when": when.strip(), "then": then.strip()})
        elif key == "episode":
            s = session
            body = val
            if val.startswith("s") and ":" in val:
                head, rest = val.split(":", 1)
                if head[1:].strip().isdigit():
                    s, body = int(head[1:].strip()), rest.strip()
            npc.setdefault("episodes", []).append({"s": s, "text": body})
        elif key == "attitude":
            for pair in split_list(val):
                if "=" not in pair:
                    continue
                who, rest = pair.split("=", 1)
                why = ""
                if ":" in rest:
                    rest, why = rest.split(":", 1)
                try:
                    num = int(rest.strip())
                except ValueError:
                    continue
                npc.setdefault("attitude", {})[who.strip()] = {"value": num, "why": why.strip()}
        elif key == "romance":
            parts = [p.strip() for p in val.split("|")]
            ro = npc.setdefault("romance", {"stage": "интерес", "pull": 0, "trust": 0})
            if parts and parts[0] in STAGES:
                ro["stage"] = parts[0]
            if len(parts) > 1 and parts[1].isdigit():
                ro["pull"] = int(parts[1])
            if len(parts) > 2 and parts[2].isdigit():
                ro["trust"] = int(parts[2])
            if len(parts) > 3 and parts[3]:
                st = parts[3].strip().lower()
                if st not in ROMANCE_STATUSES:
                    die(f"статус романа «{st}»: допустимо {', '.join(ROMANCE_STATUSES)}")
                ro["status"] = st
        elif key == "romance_status":
            st = val.strip().lower()
            if st not in ROMANCE_STATUSES:
                die(f"статус романа «{st}»: допустимо {', '.join(ROMANCE_STATUSES)}")
            ro = npc.setdefault("romance", {"stage": "интерес", "pull": 0, "trust": 0})
            ro["status"] = st
        elif key == "attraction_profile":
            npc.setdefault("romance", {})["attraction_profile"] = split_list(val)
        elif key == "portrait":
            if "=" in val:
                claim, state = val.split("=", 1)
                claim, state = claim.strip(), state.strip()
                claims = npc.setdefault("portrait", [])
                entry = {"claim": claim, "state": state}
                if state == "доказано":
                    entry["s"] = session
                claims[:] = [c for c in claims if c.get("claim") != claim] + [entry]
        elif key == "promise":
            text, status = val, "не выполнено"
            if "=" in val:
                text, status = [x.strip() for x in val.split("=", 1)]
            ro = npc.setdefault("romance", {"stage": "интерес", "pull": 0, "trust": 0})
            ro.setdefault("promises", []).append({"text": text, "s": session, "status": status})
        elif key in LIST_KEYS:
            target = ensure_path(npc, LIST_KEYS[key][:-1])
            target[LIST_KEYS[key][-1]] = split_list(val)

    save_npc(r, npc)
    return npc


def cmd_import(args):
    r = root()
    camp = load_campaign(r)
    path = Path(args.file)
    if not path.exists():
        die(f"нет файла {path}")
    blocks = parse_draft(path.read_text(encoding="utf-8"), camp.get("session", 0))
    if not blocks:
        die("в файле нет блоков «### id | Имя | тир | кто»")
    names = []
    for b in blocks:
        npc = apply_block(r, camp, b)
        names.append(f"{npc['id']} ({npc['name']}, {npc['tier']})")
    print(f"импортировано: {len(names)}")
    print("\n".join("  " + n for n in names))
    print("\nпроверь: npc.py lint")


def fronts_path(r):
    return r / "fronts.json"


def load_fronts(r):
    p = fronts_path(r)
    if not p.exists():
        return {"fronts": []}
    return json.loads(p.read_text(encoding="utf-8"))


def save_fronts(r, data):
    fronts_path(r).write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def cmd_front(args):
    r = root()
    data = load_fronts(r)
    fl = data.setdefault("fronts", [])
    action = args.action or "list"

    def find(fid):
        for f in fl:
            if f["id"] == fid:
                return f
        die(f"нет фронта «{fid}»")

    if action == "list":
        if not fl:
            print("фронтов нет — добавь: front add <id> --name … --max 5")
            return
        for f in fl:
            mark = "  ⚠ ПОЛОН" if f["value"] >= f["max"] else ""
            line = f"{f['id']}: {f['name']} — {f['value']}/{f['max']}{mark}"
            if f.get("tick"):
                line += f" · {f['tick']}"
            print(line)
        return

    if action == "add":
        if not args.id:
            die("нужен id фронта")
        if any(f["id"] == args.id for f in fl):
            die(f"фронт «{args.id}» уже есть")
        fl.append({
            "id": args.id,
            "name": args.name or args.id,
            "value": 0,
            "max": args.max or 4,
            "tick": args.tick or "",
            "when_full": args.when_full or "",
        })
        save_fronts(r, data)
        print(f"фронт «{args.id}» добавлен: 0/{args.max or 4}")
        return

    f = find(args.id)
    if action == "tick":
        f["value"] = min(f["max"], f["value"] + max(1, args.n))
    elif action == "set":
        f["value"] = max(0, min(f["max"], args.n))
    save_fronts(r, data)
    print(f"фронт «{f['name']}»: {f['value']}/{f['max']}")
    if f["value"] >= f["max"]:
        print("⚠ ФРОНТ ПОЛОН: " + (f.get("when_full") or "угроза срабатывает"))


def cmd_lint(args):
    r = root()
    camp = load_campaign(r)
    sess = camp.get("session", 0)
    problems = []
    for n in all_npcs(r):
        nid, name = n["id"], n.get("name", n["id"])

        def bad(msg):
            problems.append(f"{nid}: {msg}")

        if n.get("tier") == "A" and not n.get("anchors"):
            bad("тир A без якорных реплик — голос не удержится")
        if n.get("gender") not in (None, ""):
            if normalize_gender(n.get("gender")) is None:
                bad(f"пол «{n.get('gender')}»: допустимо м, ж, ср или ?")
        if not ((n.get("voice") or {}).get("never")):
            bad("нет списка «никогда» — НПС сползёт в услужливость")

        for pc, a in (n.get("attitude") or {}).items():
            if not -5 <= a.get("value", 0) <= 5:
                bad(f"отношение к {pc} вне диапазона −5..+5")

        for e in n.get("episodes") or []:
            if e.get("s", 0) > sess:
                bad(f"эпизод из будущего: s{e.get('s')} > s{sess}")

        ro = n.get("romance")
        if ro is not None and not isinstance(ro, dict):
            bad("romance должен быть объектом")
            ro = None
        if ro:
            stage = ro.get("stage", "интерес")
            need = STAGE_TRUST.get(stage, 0)
            if ro.get("trust", 0) < need:
                bad(f"стадия «{stage}» при доверии {ro.get('trust', 0)} — нужно ≥ {need}")
            status = ro.get("status")
            if status is not None and status not in ROMANCE_STATUSES:
                bad(f"статус романа «{status}»: допустимо {', '.join(ROMANCE_STATUSES)}")
            if "rivals" in ro and not isinstance(ro.get("rivals"), list):
                bad("romance.rivals должен быть списком")
            hidden = ro.get("hidden")
            if hidden is not None:
                if not isinstance(hidden, dict):
                    bad("romance.hidden должен быть объектом {active, reason, signs}")
                else:
                    if "signs" in hidden and not isinstance(hidden.get("signs"), list):
                        bad("romance.hidden.signs должен быть списком строк")
            for p in ro.get("portrait") or []:
                if p.get("state") == "доказано" and not p.get("s"):
                    bad(f"портрет «{p['claim']}» доказан без события")
            for p in ro.get("promises") or []:
                if p.get("status") == "не выполнено" and sess - p.get("s", sess) >= 2:
                    bad(f"висящее обещание с s{p.get('s')}: «{p['text']}»")
            for rv in romance_rivals(ro):
                if not (rv.get("name") or rv.get("id")):
                    bad("соперник/соперница без имени/id")
                    continue
                if rv.get("id") and not npc_path(r, rv.get("id", "")).exists():
                    bad(f"соперник/соперница «{rv.get('id')}» не существует")
                if rv.get("bond") is not None and not -5 <= rv.get("bond") <= 5:
                    bad(f"соперник/соперница «{rv.get('name') or rv.get('id')}»: bond вне −5..5")
            mk = ro.get("mask")
            if mk:
                if mk.get("stage") is not None and mk["stage"] not in STAGES:
                    bad(f"маска: неизвестная стадия «{mk.get('stage')}»")
                for fld in ("pull", "trust"):
                    if fld in mk and not 0 <= mk[fld] <= 10:
                        bad(f"маска: {fld} вне 0..10")
            tp = ro.get("temptation")
            if tp:
                mx = tp.get("max", 5)
                val = tp.get("value", 0)
                if not tp.get("who"):
                    bad("соблазн без «who»")
                if mx < 2:
                    bad("соблазн: max < 2")
                if not 0 <= val <= mx:
                    bad(f"соблазн: колебание {val} вне 0..{mx}")
                elif val >= mx:
                    bad(f"колебание полно ({val}/{mx}) — разыграй сцену выбора: любовь / долг / отсрочка")

        for p in n.get("portrait") or []:
            if not isinstance(p, dict) or not p.get("claim"):
                bad("портрет без claim")
                continue
            if p.get("state") == "доказано" and not p.get("s"):
                bad(f"портрет «{p['claim']}» доказан без события")

        seen_growth = set()
        for g in n.get("growth") or []:
            gid = g.get("id", "?")
            if not gid or gid == "?":
                bad("влияние среды без id")
            if gid in seen_growth:
                bad(f"влияние среды «{gid}» повторяется")
            seen_growth.add(gid)
            if not g.get("source") or not g.get("direction"):
                bad(f"влияние «{gid}» без source/direction")
            mx = g.get("max", 4)
            val = g.get("value", 0)
            sd = g.get("step_days", 30)
            if mx < 2:
                bad(f"влияние «{gid}»: max < 2")
            if not isinstance(sd, int) or sd < 14:
                bad(f"влияние «{gid}»: шаг {sd} дн. слишком быстрый (нужно ≥ 14: привычки меняются месяцами)")
            if not 0 <= val <= mx:
                bad(f"влияние «{gid}»: ступень {val} вне 0..{mx}")

        life = n.get("life") or {}
        if life:
            for x in life.get("state") or []:
                if not x.get("tag"):
                    bad("состояние без тега")
            for x in life.get("tastes") or []:
                if x.get("kind", "like") not in ("like", "dislike", "ritual"):
                    bad(f"вкус «{x.get('text', '?')}»: kind вне like/dislike/ritual")
                if not x.get("text"):
                    bad("вкус без текста")
            for t in life.get("ties") or []:
                if not t.get("name"):
                    bad("связь без имени")
                if not -5 <= t.get("bond", 0) <= 5:
                    bad(f"связь «{t.get('name')}»: bond вне −5..5")
            for m in life.get("memory") or []:
                if not m.get("event"):
                    bad("память без события")
                if not 1 <= m.get("weight", 1) <= 3:
                    bad(f"память «{m.get('event')}»: weight вне 1..3")
            for x in life.get("code_switch") or []:
                if not x.get("with") or not x.get("how"):
                    bad("с кем как: нужны with и how")
            for x in life.get("rumors") or []:
                if not x.get("about") or not x.get("version"):
                    bad("слух без about/version")

        if n.get("kind") == "companion":
            c = n.get("companion") or {}
            if not c.get("now_wants"):
                bad("спутник без «сейчас хочет» — будет ждать команды")
            if not c.get("clock"):
                bad("спутник без часов — некуда спешить")
            if not c.get("order_conflict"):
                bad("не задан порог подчинения (приказ = просьба)")
            if not c.get("unprompted"):
                bad("нет поступков без приказа — останется мебелью")

    seen_fronts = set()
    for fr in load_fronts(r).get("fronts", []):
        fid = fr.get("id", "?")
        if fid in seen_fronts:
            problems.append(f"фронт {fid}: повторяется")
        seen_fronts.add(fid)
        mx = fr.get("max", 0)
        val = fr.get("value", 0)
        if mx < 2:
            problems.append(f"фронт {fid}: max {mx} — слишком короткий, нужно ≥ 2")
        if not 0 <= val <= mx:
            problems.append(f"фронт {fid}: значение {val} вне 0..{mx}")
        if not fr.get("tick"):
            problems.append(f"фронт {fid}: не задано, что его двигает (tick)")
        if not fr.get("when_full"):
            problems.append(f"фронт {fid}: не задано, что случится на максимуме (when_full)")
        if mx and val >= mx:
            problems.append(f"фронт {fid}: полон — разыграй «{fr.get('when_full') or 'угрозу'}»")

    if problems:
        print(f"проблем: {len(problems)}")
        for p in problems:
            print(f"  - {p}")
        raise SystemExit(1)
    print(f"чисто · НПС: {len(all_npcs(r))} · сессия {sess}")


def cmd_new(args):
    r = root()
    p = npc_path(r, args.id)
    if p.exists():
        die(f"{p} уже существует")
    gender = ""
    if args.gender:
        gender = normalize_gender(args.gender)
        if not gender:
            die(f"пол «{args.gender}»: допустимо м, ж, ср или ? (или мужской/женский/неизвестно)")
    npc = blank_npc(args.id, args.name, args.tier, args.kind)
    if gender:
        npc["gender"] = gender
    save_npc(r, npc)
    print(f"создан {p}")
    if gender:
        print(f"  {gender_line(npc)}")


def cmd_gender(args):
    r = root()
    npc = load_npc(r, args.id)
    g = normalize_gender(args.value)
    if not g:
        die(f"пол «{args.value}»: допустимо м, ж, ср или ? (или мужской/женский/неизвестно)")
    npc["gender"] = g
    save_npc(r, npc)
    print(f"{npc['name']}: {gender_line(npc)}")


def main():
    ap = argparse.ArgumentParser(description="НПС кампании: досье, события, проверки")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list").set_defaults(func=cmd_list)

    p = sub.add_parser("show")
    p.add_argument("id")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("pack")
    p.add_argument("ids", nargs="+")
    p.add_argument("--scene", default="")
    p.add_argument("--gm", action="store_true", help="добавить тайны и горизонт знаний")
    p.set_defaults(func=cmd_pack)

    p = sub.add_parser("log")
    p.add_argument("id")
    p.add_argument("text")
    p.set_defaults(func=cmd_log)

    p = sub.add_parser("feel")
    p.add_argument("id")
    p.add_argument("--pull", type=int, default=0)
    p.add_argument("--trust", type=int, default=0)
    p.add_argument("--stage", default=None)
    p.set_defaults(func=cmd_feel)

    p = sub.add_parser("mask")
    p.add_argument("id")
    p.add_argument("--stage", default=None, choices=STAGES)
    p.add_argument("--pull", type=int, default=None)
    p.add_argument("--trust", type=int, default=None)
    p.add_argument("--why", default="")
    p.add_argument("--clear", action="store_true")
    p.set_defaults(func=cmd_mask)

    p = sub.add_parser("tempt")
    p.add_argument("id")
    p.add_argument("action", nargs="?", default="show", choices=["show", "start", "tick", "set", "clear"])
    p.add_argument("--who", default="")
    p.add_argument("--offer", default="")
    p.add_argument("--stakes", default="")
    p.add_argument("--max", type=int, default=0)
    p.add_argument("--n", type=int, default=1)
    p.add_argument("--why", default="")
    p.set_defaults(func=cmd_tempt)

    p = sub.add_parser("rival", help="соперницы/соперники в романтическом круге (несколько записей)")
    p.add_argument("id")
    p.add_argument("action", nargs="?", default="list", choices=["list", "add", "remove", "clear"])
    p.add_argument("who", nargs="?", default="", help="id или имя соперницы/соперника")
    p.add_argument("--name", default="", help="имя, если у соперника нет досье")
    p.add_argument("--opinion", default=None, help="что думает о сопернице/сопернике")
    p.add_argument("--bond", type=int, default=None, help="связь между соперниками −5..+5")
    p.set_defaults(func=cmd_rival)

    p = sub.add_parser("arc", help="статус романтической линии: open|friend|lover|chosen|not_chosen|moved_on|closed")
    p.add_argument("id")
    p.add_argument("--status", choices=ROMANCE_STATUSES, default=None)
    p.add_argument("--note", default=None)
    p.set_defaults(func=cmd_arc)

    p = sub.add_parser("hidden", help="тайная влюблённость: причина и 3–5 намёков; on/off/show")
    p.add_argument("id")
    p.add_argument("action", nargs="?", default="show", choices=["show", "on", "off"])
    p.add_argument("--reason", default=None, help="почему чувство скрыто / итог раскрытия")
    p.add_argument("--sign", action="append", default=None, help="намёк (письмо, касание, забота); можно несколько")
    p.set_defaults(func=cmd_hidden)

    sub.add_parser("circle").set_defaults(func=cmd_circle)

    p = sub.add_parser("growth")
    p.add_argument("id")
    p.add_argument("action", nargs="?", default="list", choices=["list", "add", "tick", "set", "remove"])
    p.add_argument("key", nargs="?", default="")
    p.add_argument("--source", default="")
    p.add_argument("--direction", default="")
    p.add_argument("--note", default="")
    p.add_argument("--max", type=int, default=0)
    p.add_argument("--step-days", dest="step_days", type=int, default=0)
    p.add_argument("--days", type=int, default=0)
    p.add_argument("--n", type=int, default=0)
    p.set_defaults(func=cmd_growth)

    p = sub.add_parser("life")
    p.add_argument("id")
    p.add_argument("parts", nargs="*")
    p.add_argument("--morning", default=None)
    p.add_argument("--day", default=None)
    p.add_argument("--evening", default=None)
    p.add_argument("--where", default=None)
    p.add_argument("--busy", default=None)
    p.add_argument("--why", default=None)
    p.add_argument("--until", default=None)
    p.add_argument("--kind", default=None)
    p.add_argument("--bond", type=int, default=None)
    p.add_argument("--duty", default=None)
    p.add_argument("--note", default=None)
    p.add_argument("--as", dest="as_", default=None)
    p.add_argument("--feel", default=None)
    p.add_argument("--weight", type=int, default=None)
    p.add_argument("--story", default=None)
    p.add_argument("--blind", default=None)
    p.add_argument("--style", default=None)
    p.add_argument("--repair", default=None)
    p.add_argument("--grudge", default=None)
    p.add_argument("--source", default=None)
    p.add_argument("--belief", default=None)
    p.set_defaults(func=cmd_life)

    p = sub.add_parser("att")
    p.add_argument("id")
    p.add_argument("--pc", required=True)
    p.add_argument("--delta", type=int, required=True)
    p.add_argument("--why", default="")
    p.set_defaults(func=cmd_att)

    p = sub.add_parser("promise")
    p.add_argument("id")
    p.add_argument("text")
    p.set_defaults(func=cmd_promise)

    p = sub.add_parser("resolve")
    p.add_argument("id")
    p.add_argument("n", type=int)
    p.add_argument("--kept", action="store_true")
    p.add_argument("--broken", action="store_true")
    p.set_defaults(func=cmd_resolve)

    p = sub.add_parser("portrait")
    p.add_argument("id")
    p.add_argument("claim")
    p.add_argument("--state", default="доказано",
                   choices=["доказано", "опровергнуто", "не проверено"])
    p.set_defaults(func=cmd_portrait)

    p = sub.add_parser("criterion")
    p.add_argument("id")
    p.add_argument("text")
    p.add_argument("--negative", action="store_true", help="в «не простит», а не в «критерии»")
    p.set_defaults(func=cmd_criterion)

    p = sub.add_parser("clock")
    p.add_argument("id")
    p.add_argument("delta", type=int)
    p.set_defaults(func=cmd_clock)

    p = sub.add_parser("session")
    p.add_argument("action", nargs="?", default="show", choices=["show", "end"])
    p.set_defaults(func=cmd_session)

    p = sub.add_parser("front")
    p.add_argument("action", nargs="?", default="list", choices=["list", "add", "tick", "set"])
    p.add_argument("id", nargs="?", default="")
    p.add_argument("--name", default="")
    p.add_argument("--max", type=int, default=0)
    p.add_argument("--n", type=int, default=1)
    p.add_argument("--tick", default="")
    p.add_argument("--when-full", dest="when_full", default="")
    p.set_defaults(func=cmd_front)

    sub.add_parser("lint").set_defaults(func=cmd_lint)

    p = sub.add_parser("snapshot")
    p.add_argument("name", nargs="?", default="")
    p.set_defaults(func=cmd_snapshot)

    p = sub.add_parser("restore")
    p.add_argument("name")
    p.set_defaults(func=cmd_restore)

    sub.add_parser("snapshots").set_defaults(func=cmd_snapshots)

    p = sub.add_parser("sessions")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_sessions)

    p = sub.add_parser("transcript")
    p.add_argument("--session", default="")
    p.add_argument("--out", default="")
    p.set_defaults(func=cmd_transcript)

    p = sub.add_parser("import")
    p.add_argument("file")
    p.set_defaults(func=cmd_import)

    p = sub.add_parser("new")
    p.add_argument("id")
    p.add_argument("--name", required=True)
    p.add_argument("--tier", default="C", choices=["A", "B", "C"])
    p.add_argument("--kind", default="npc", choices=["npc", "companion"])
    p.add_argument("--gender", default="", help="м | ж | ср | ?")
    p.set_defaults(func=cmd_new)

    p = sub.add_parser("gender", help="задать пол НПС (м/ж/ср/?) для согласования в сценах")
    p.add_argument("id")
    p.add_argument("value")
    p.set_defaults(func=cmd_gender)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
