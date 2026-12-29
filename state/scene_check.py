#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка сцены на деградацию описаний и диалогов.

Не оценивает художественность. Ловит измеримые признаки: короткие реплики,
малую долю диалога, служебные обмены, повторяющиеся зачины, ИИ-обороты
и эмоциональный слой (телесные/действенные сигналы, подтекст, ярлыки, клише).

Запуск:
    py -3 state/scene_check.py --file state/drafts/scene.md
    py -3 state/scene_check.py --file scene.md --mode combat
    py -3 state/scene_check.py --file scene.md --mode description
    py -3 state/scene_check.py --file state/drafts/move.md --mode short

Инструмент не запускается на каждый ход: ключевая сцена — обязательно,
обычный ход — короткий ответ сразу, `--mode short` только при сомнении.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

WORD_RE = re.compile(r"[А-Яа-яЁёA-Za-z0-9]+(?:[-'’][А-Яа-яЁёA-Za-z0-9]+)*")
DIALOGUE_RE = re.compile(r"^\s*[—–]\s*(.+)$")
SENTENCE_RE = re.compile(r"[^.!?…]+[.!?…]?")

BANNED_LINES = {
    "да",
    "нет",
    "что",
    "почему",
    "кто",
    "м",
    "хм",
    "ага",
    "угу",
    "ясно",
}

AI_TELLS = [
    "важный",
    "символический",
    "уникальный",
    "отражает",
    "подчёркивает",
    "подчеркивает",
    "играет роль",
    "нечто",
    "своего рода",
    "в каком-то смысле",
    "важно отметить",
    "стоит отметить",
    "нельзя не сказать",
]

# Эмоциональный слой: эвристики для диагностики, а не оценка качества.
EMOTION_LABEL_PATTERNS = [
    r"\bгруст\w*", r"\bпечальн\w*", r"\bрадост\w*", r"\bсчастлив\w*",
    r"\bвесел\w*", r"\bиспуг\w*", r"\bтревог\w*", r"\bтревожн\w*",
    r"\bволновал\w*", r"\bволнен\w*", r"\bвзволнован\w*", r"\bрастерян\w*",
    r"\bсердит\w*", r"\bраздраж\w*", r"\bразозл\w*", r"\bзлил\w*",
    r"\bзл(?:ой|ая|ое|ые|ым|ому|ую|ых|ого|ой)\b", r"\bзлост\w*", r"\bзол\b", r"\bзла\b", r"\bзлы\b",
    r"\bобижен\w*", r"\bобидн\w*", r"\bобид(?:а|ы|е|у|ой|ам|ами|ах)\b",
    r"\bудивлен\w*", r"\bудивлён\w*", r"\bизумлен\w*", r"\bизумлён\w*", r"\bудивил\w*",
    r"\bвосхищен\w*", r"\bвосхищён\w*", r"\bвосхищ\w*", r"\bвосторг\w*",
    r"\bблагодарн\w*", r"\bнежн\w*", r"\bнежност\w*", r"\bвиноват\w*",
    r"\bвин(?:а|ы|е|у|ой)\b", r"\bстыд\w*", r"\bстыдн\w*", r"\bстыдлив\w*",
    r"\bсмущ\w*", r"\bсмущен\w*", r"\bсмущён\w*",
    r"\bгорд(?:ый|ая|ое|ые|ым|ому|ую|ых|ого|ой|ость|ости|остью|о)?\b",
    r"\bгордост\w*",
    r"\bбеспокой\w*", r"\bбеспокоен\w*", r"\bстрах\w*", r"\bстрашн\w*",
    r"\bбоял(?:ся|ась|ось|ись)\b", r"\bбоится\b", r"\bбоятся\b", r"\bбоюсь\b",
    r"\bбоишься\b", r"\bжалост\w*", r"\bревност\w*", r"\bревну\w*", r"\bзавист\w*",
    r"\bзавиду\w*", r"\bотчаян\w*", r"\bотчаяни\w*", r"\bбезнадеж\w*", r"\bбезнадёж\w*",
    r"\bтоск\w*", r"\bгорест\w*", r"\bскорб\w*", r"\bоблегчен\w*", r"\bоблегчён\w*",
    r"\bдосад\w*", r"\bвозмущен\w*", r"\bвозмущён\w*", r"\bвозмущ\w*", r"\bпаник\w*",
    r"\bужас\w*", r"\bумилен\w*", r"\bумилён\w*", r"\bнеловк\w*", r"\bсмущени\w*",
    r"\bсчасть\w*", r"\bлюбовь\b", r"\bвлюблен\w*", r"\bвлюблён\w*", r"\bвлюбил\w*",
    r"\bненавист\w*", r"\bненавидел\w*", r"\bпрезрен\w*", r"\bжалко\b",
    r"\bрасстро\w*", r"\bогорч\w*", r"\bподавлен\w*", r"\bудруч\w*",
    r"\bпотрясен\w*", r"\bпотрясён\w*", r"\bошеломлен\w*", r"\bошеломлён\w*",
]

BODY_SIGNAL_PATTERNS = [
    r"\bдыхан\w+", r"\bвдох\w*", r"\bвыдох\w*", r"\bзадышал\w*", r"\bдыша\w+",
    r"\bсжал\w*", r"\bсжав\w*", r"\bстиснул\w*", r"\bстиснув\w*", r"\bвцепил\w*",
    r"\bзадрожал\w*", r"\bдрожал\w*", r"\bдрожащ\w*", r"\bдрогн\w*", r"\bдрогнул\w*",
    r"\bвздрогнул\w*", r"\bвздрагива\w*", r"\bсглотнул\w*", r"\bпобледнел\w*",
    r"\bпобледн\w*", r"\bпокраснел\w*", r"\bпорозовел\w*", r"\bпобагровел\w*",
    r"\bпобелел\w*", r"\bотшатнул\w*", r"\bотвернул\w*", r"\bотвернувшись\b",
    r"\bзамер\w*", r"\bзастыл\w*",
    r"\b(?:пальц|палец|ладон|рука|руки|руку|рукой|кулак|кист|плеч|губ|челюст|горл)\w*\b"
    r"[^.!?\n]{0,40}\b(?:сжал|сжала|стиснул|стиснула|дрогн|задрож|замер|побелел|"
    r"покраснел|вцепил|прижал|прижала|накрыл|накрыла|отпустил|отпустила|убрал|"
    r"убрала|спрятал|спрятала|потер|обхватил|обхватила|схватил|схватила|закусил|"
    r"кусал|кусала)\w*",
    r"\b(?:сжал|сжала|стиснул|стиснула|вцепил|прижал|прижала|накрыл|накрыла|потер|"
    r"обхватил|обхватила|схватил|схватила|закусил|кусал|кусала)\w*[^.!?\n]{0,30}"
    r"\b(?:пальц|палец|ладон|рука|руки|руку|рукой|кулак|кист|плеч|губ|челюст)\w*",
    r"\b(?:отвел|отвела|отвели|поднял|подняла|подняли|опустил|опустила|опустили)\w*"
    r"\s+(?:взгляд|глаза|голову)\b",
    r"\b(?:посмотрел|посмотрела|посмотрели|смотрел|смотрела|смотрели|глядел|глядела)\w*"
    r"\s+(?:в сторону|мимо|в пол|себе под ноги|на свои руки|в окно|на дверь)\b",
    r"\b(?:голос|голосом|голосе)\w*\b[^.!?\n]{0,35}\b(?:тих|тише|сорвал|дрогн|сел|"
    r"стих|охрип|упал|изменил|жестк|холодн|ласков|шепот|дрож|прервал|сломал|"
    r"сорвался|дрогнул|понизил)\w*",
    r"\b(?:прошептал|прошипел|выдавил|выкрикнул|шепнул|буркнул|пробормотал|"
    r"рявкнул|воскликнул|усмехн|усмешк|улыбн|улыбк|нахмур|поморщил|скривил|"
    r"вздохн|всхлип|заплакал|расплакал|смахнул|вытер)\w*",
    r"\bпожал\w*\s+плеч\w*",
    r"\bслёз\w*", r"\bслез(?:а|ы|ам|ами|ах|у|ой|е)\b",
    r"\bдрожь\b",
]

SUBTEXT_PATTERNS = [
    r"\bне договорил\w*", r"\bне закончил\w*", r"\bосек\w*", r"\bзапнул\w*",
    r"\bперебил\w*", r"\bперебив\w*", r"\bперебивая\b",
    r"\bзамолчал\w*", r"\bне ответил\w*", r"\bне ответила\w*", r"\bпромолчал\w*",
    r"\bпомолчал\w*", r"\bмолча\b", r"\bмолчани\w+", r"\bтишин\w+", r"\bпауз\w*",
    r"\bвместо ответа\b", r"\bне сразу\b", r"\bне стал\w* отвечать\b",
    r"\bне стала\w* отвечать\b", r"\bотвел\w* тему\b", r"\bперевел\w* разговор\b",
    r"\bперевёл\w* разговор\b", r"\bуклонил\w*", r"\bничего не сказал\w*",
    r"\bничего не ответил\w*", r"\bсловно не слышал\w*", r"\bкак будто не услышал\w*",
    r"\bне поднимая глаз\b", r"\bне глядя\b", r"\bповторил\w*", r"\bповторив\b",
    r"\bэхом\b",
]

EMOTION_CLICHE_PATTERNS = [
    r"\bсердце\s+(?:сжалось|замерло|билось|колотилось|ёкнуло|екнуло|упало|"
    r"пропустило|разрывалось|оборвалось)\b",
    r"\bмурашк\w*", r"\bкровь\s+(?:застыла|стынет|закипела)\b",
    r"\bдуша\s+(?:ушла\s+в\s+пятки|замерла|оборвалась)\b",
    r"\bком\s+(?:в|подкатил\s+к)\s+горл\w*", r"\bподкосились\s+колени\b",
    r"\bзадержал\w*\s+дыхани\w*", r"\bвыдохнул\w*[^.!?\n]{0,25}не\s+заметив\b",
    r"\bне\s+замеча\w*[^.!?\n]{0,25}задержал\w*\s+дыхани\w*",
    r"\bодинок\w*\s+слез\w*", r"\bслез\w*\s+скатил\w*",
    r"\b(?:щёки|щеки)\s+(?:вспыхнули|покраснели|запылали)\b",
    r"\bв\s+глазах\s+(?:читал\w*|стоял\w*|блестел\w*|застыл\w*)\s+"
    r"(?:боль|страх|ужас|печаль|тоск\w*|слез\w*)\b",
    r"\bвсё\s+внутри\s+оборвалось\b", r"\bвсе\s+внутри\s+оборвалось\b",
]

CONFESSION_PATTERNS = [
    r"\bя\s+(?:боюсь|люблю|ненавижу|злюсь|рад|рада|рады|счастлив|счастлива|"
    r"виноват|виновата|прошу|прости)\b",
    r"\bмне\s+(?:страшно|больно|стыдно|тревожно|обидно|жаль|радостно|тяжело)\b",
    r"\bпрости\b", r"\bпрощаю\b",
]

BODY_SIGNAL_PATTERNS = [re.compile(pattern, re.IGNORECASE) for pattern in BODY_SIGNAL_PATTERNS]
SUBTEXT_PATTERNS = [re.compile(pattern, re.IGNORECASE) for pattern in SUBTEXT_PATTERNS]
EMOTION_LABEL_PATTERNS = [re.compile(pattern, re.IGNORECASE) for pattern in EMOTION_LABEL_PATTERNS]
EMOTION_CLICHE_PATTERNS = [re.compile(pattern, re.IGNORECASE) for pattern in EMOTION_CLICHE_PATTERNS]
CONFESSION_PATTERNS = [re.compile(pattern, re.IGNORECASE) for pattern in CONFESSION_PATTERNS]

# ---------- Пол и согласование (русский) ----------
GENDER_ALIASES = {
    "м": "м", "муж": "м", "мужской": "м", "мужчина": "м", "m": "м", "male": "м", "он": "м",
    "ж": "ж", "жен": "ж", "женский": "ж", "женщина": "ж", "f": "ж", "female": "ж", "она": "ж",
    "ср": "ср", "средний": "ср", "небинарный": "ср", "nb": "ср", "n": "ср", "оно": "ср", "они": "ср",
    "?": "?", "неизвестно": "?", "не указан": "?", "unknown": "?", "u": "?",
}
SPEECH_PAIRS = [
    ("сказал", "сказала"), ("ответил", "ответила"), ("спросил", "спросила"),
    ("прошептал", "прошептала"), ("прошипел", "прошипела"), ("крикнул", "крикнула"),
    ("закричал", "закричала"), ("воскликнул", "воскликнула"),
    ("пробормотал", "пробормотала"), ("буркнул", "буркнула"),
    ("произнес", "произнесла"), ("добавил", "добавила"), ("продолжил", "продолжила"),
    ("повторил", "повторила"), ("перебил", "перебила"), ("отрезал", "отрезала"),
    ("заметил", "заметила"), ("молвил", "молвила"),
]
ACTION_PAIRS = [
    ("выдохнул", "выдохнула"), ("вздохнул", "вздохнула"),
    ("усмехнулся", "усмехнулась"), ("улыбнулся", "улыбнулась"),
    ("засмеялся", "засмеялась"), ("рассмеялся", "рассмеялась"),
    ("хмыкнул", "хмыкнула"), ("фыркнул", "фыркнула"),
    ("кивнул", "кивнула"), ("мотнул", "мотнула"),
    ("пожал", "пожала"), ("покачал", "покачала"),
    ("нахмурился", "нахмурилась"), ("поморщился", "поморщилась"),
    ("удивился", "удивилась"), ("обрадовался", "обрадовалась"),
    ("испугался", "испугалась"), ("рассердился", "рассердилась"),
    ("задумался", "задумалась"), ("смутился", "смутилась"),
    ("растерялся", "растерялась"), ("согласился", "согласилась"),
    ("отказался", "отказалась"), ("повернулся", "повернулась"),
    ("обернулся", "обернулась"), ("отвернулся", "отвернулась"),
    ("подошел", "подошла"), ("пришел", "пришла"), ("ушел", "ушла"),
    ("вошел", "вошла"), ("вышел", "вышла"), ("вернулся", "вернулась"),
    ("остался", "осталась"), ("остановился", "остановилась"),
    ("встал", "встала"), ("сел", "села"),
    ("поднялся", "поднялась"), ("спустился", "спустилась"), ("лег", "легла"),
    ("поднял", "подняла"), ("опустил", "опустила"), ("взял", "взяла"),
    ("дал", "дала"), ("положил", "положила"), ("поставил", "поставила"),
    ("протянул", "протянула"), ("показал", "показала"),
    ("спрятал", "спрятала"), ("достал", "достала"),
    ("схватил", "схватила"), ("сжал", "сжала"), ("отпустил", "отпустила"),
    ("толкнул", "толкнула"), ("ударил", "ударила"),
    ("коснулся", "коснулась"), ("прикоснулся", "прикоснулась"),
    ("обнял", "обняла"), ("поцеловал", "поцеловала"),
    ("посмотрел", "посмотрела"), ("взглянул", "взглянула"), ("глянул", "глянула"),
    ("увидел", "увидела"), ("услышал", "услышала"), ("слушал", "слушала"),
    ("смотрел", "смотрела"), ("говорил", "говорила"),
    ("замолчал", "замолчала"), ("помолчал", "помолчала"),
    ("подумал", "подумала"), ("понял", "поняла"), ("решил", "решила"),
    ("знал", "знала"), ("хотел", "хотела"), ("мог", "могла"),
    ("был", "была"), ("стал", "стала"), ("жил", "жила"),
    ("любил", "любила"), ("боялся", "боялась"), ("надеялся", "надеялась"),
    ("верил", "верила"), ("помнил", "помнила"), ("забыл", "забыла"),
    ("ждал", "ждала"), ("искал", "искала"), ("нашел", "нашла"),
    ("потерял", "потеряла"), ("бросил", "бросила"), ("оставил", "оставила"),
    ("держал", "держала"), ("нес", "несла"), ("шел", "шла"),
    ("бежал", "бежала"), ("ехал", "ехала"), ("спал", "спала"),
    ("сидел", "сидела"), ("стоял", "стояла"), ("лежал", "лежала"),
    ("пил", "пила"), ("ел", "ела"), ("работал", "работала"),
    ("сделал", "сделала"), ("попробовал", "попробовала"),
    ("успел", "успела"), ("сумел", "сумела"), ("смог", "смогла"),
    ("ошибся", "ошиблась"), ("сам", "сама"), ("готов", "готова"),
    ("рад", "рада"), ("должен", "должна"), ("согласен", "согласна"),
    ("уверен", "уверена"), ("виноват", "виновата"),
    ("счастлив", "счастлива"), ("спокоен", "спокойна"),
]
WORD_GENDER: dict[str, str] = {}
for _m, _f in SPEECH_PAIRS + ACTION_PAIRS:
    WORD_GENDER.setdefault(_m, "м")
    WORD_GENDER.setdefault(_f, "ж")
SPEECH_WORDS = {w for pair in SPEECH_PAIRS for w in pair}
ONE_WORD_SELF = {
    "сам", "сама", "готов", "готова", "рад", "рада", "должен", "должна",
    "согласен", "согласна", "уверен", "уверена", "виноват", "виновата",
    "счастлив", "счастлива", "спокоен", "спокойна", "пришел", "пришла",
    "понял", "поняла", "решил", "решила",
}
NEUTRAL_MODS = (
    "же", "не", "уже", "ведь", "снова", "опять", "тихо", "молча", "просто",
    "даже", "все", "также", "тоже", "быстро", "медленно", "громко", "сразу",
    "наконец", "явно", "осторожно", "вдруг", "теперь", "тут", "здесь",
    "потом", "сначала", "еще", "больше", "никогда", "всегда", "точно",
    "правда", "честно", "совсем", "очень", "слишком", "немного", "чуть",
    "почти", "наверное", "конечно", "действительно", "обычно", "часто",
    "редко", "иногда", "сегодня", "вчера", "завтра", "утром", "вечером",
    "ночью", "днем", "давно", "раньше", "пока", "только",
)
NEUTRAL_MODS_RE = "|".join(NEUTRAL_MODS)
STOP_AFTER_YA = {
    "что", "чтобы", "когда", "если", "пока", "как", "потому", "поэтому",
    "который", "которая", "которое", "которые", "которого", "которой",
    "он", "она", "они", "ты", "вы", "мы",
}
SENTENCE_SPLIT_RE = re.compile(r"[^.!?…]+[.!?…]?")


def _norm_ru(value: object) -> str:
    return str(value).lower().replace("ё", "е")


def _norm_gender(value: object) -> str:
    if value is None:
        return ""
    raw = _norm_ru(value).strip()
    if not raw:
        return ""
    g = GENDER_ALIASES.get(raw)
    return g if g in ("м", "ж", "ср", "?") else ""


def _gender_word(value: object) -> str:
    return {"м": "мужской", "ж": "женский"}.get(_norm_gender(value), "неизвестный")


def _load_gender_people(state_arg: str | None, file_path: Path) -> dict[str, str]:
    """Имена → пол из campaign.json, досье campaign/npcs и relations.json."""
    people: dict[str, str] = {}

    def add_person(name: object, gender: object, aliases: list | tuple = ()) -> None:
        g = _norm_gender(gender)
        if g not in ("м", "ж"):
            return
        names = [name, *list(aliases or [])]
        for raw in names:
            nm = _norm_ru(raw).strip()
            if nm and len(nm) >= 2 and nm not in people:
                people[nm] = g

    state_paths: list[Path] = []
    if state_arg:
        state_paths.append(Path(state_arg).expanduser())
    env_state = os.environ.get("DND_STATE")
    if env_state:
        state_paths.append(Path(env_state).expanduser())
    for anc in (file_path.parent, *file_path.parents):
        cand = anc / "campaign.json"
        if cand.exists():
            state_paths.append(cand)
            break
    for cand in (Path.cwd() / "state" / "campaign.json",):
        if cand.exists():
            state_paths.append(cand)
    seen_states: set[Path] = set()
    loaded_states: list[Path] = []
    for sp in state_paths:
        try:
            rp = sp.resolve()
        except OSError:
            continue
        if rp in seen_states or not rp.exists():
            continue
        seen_states.add(rp)
        try:
            data = json.loads(rp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        loaded_states.append(rp)
        for member in data.get("party") or []:
            if isinstance(member, dict):
                add_person(member.get("name"), member.get("gender"), member.get("aliases") or [])
        for npc in data.get("npcs") or []:
            if isinstance(npc, dict):
                add_person(npc.get("name"), npc.get("gender"), npc.get("aliases") or [])

    dossier_dirs: list[Path] = []
    env_camp = os.environ.get("CAMPAIGN_DIR")
    if env_camp:
        dossier_dirs.append(Path(env_camp).expanduser() / "npcs")
    for sp in loaded_states:
        dossier_dirs.extend([sp.parent.parent / "campaign" / "npcs", sp.parent / "campaign" / "npcs"])
    dossier_dirs.append(Path.cwd() / "campaign" / "npcs")
    seen_dirs: set[Path] = set()
    for dd in dossier_dirs:
        try:
            rdd = dd.resolve()
        except OSError:
            continue
        if rdd in seen_dirs or not rdd.is_dir():
            continue
        seen_dirs.add(rdd)
        for fp in sorted(rdd.glob("*.json")):
            try:
                d = json.loads(fp.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(d, dict):
                add_person(d.get("name") or fp.stem, d.get("gender"), d.get("aliases") or [])

    relation_paths: list[Path] = []
    env_rel = os.environ.get("RELATIONS_FILE")
    if env_rel:
        relation_paths.append(Path(env_rel).expanduser())
    for sp in loaded_states:
        relation_paths.append(sp.parent / "relations.json")
    for rp in relation_paths:
        try:
            real = rp.resolve()
        except OSError:
            continue
        if not real.exists():
            continue
        try:
            rel = json.loads(real.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(rel, dict):
            for person in (rel.get("people") or {}).values():
                if isinstance(person, dict):
                    add_person(person.get("name"), person.get("gender"), person.get("aliases") or [])
    return people


def _clause_snippet(text: str, start: int, end: int, pad: int = 32) -> str:
    part = text[max(0, start - pad): min(len(text), end + pad)]
    return " ".join(part.split())


def _first_person_markers_from_sentence(raw_sentence: str) -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    snorm = _norm_ru(raw_sentence)
    core = re.sub(r"^\s*[-—–]+\s*", "", raw_sentence).strip()
    bg = _norm_ru(core).strip(" .,!?…;:—–-\"'«»")
    if " " not in bg and bg in ONE_WORD_SELF and not core.rstrip().endswith("?"):
        g = WORD_GENDER.get(bg)
        if g:
            found.add((bg, g))
    for m in re.finditer(r"(?<![а-яa-z])я(?![а-яa-z])", snorm):
        tail = snorm[m.end(): m.end() + 60]
        cut = re.search(r"[.,;:!?—–]", tail)
        if cut:
            tail = tail[:cut.start()]
        tokens = re.findall(r"[а-яa-z-]+", tail)
        for token in tokens[:7]:
            if token in STOP_AFTER_YA:
                break
            g = WORD_GENDER.get(token)
            if g:
                found.add((token, g))
                break
    for m in re.finditer(r"(?<![а-яa-z])я\b([^,.;!?]{0,80}?)\b(сам|сама)\b", snorm):
        between = m.group(1)
        if re.search(r"(?<![а-яa-z])(?:он|она|они|ты|вы|мы)\b", between):
            continue
        word = m.group(2)
        g = WORD_GENDER.get(word)
        if g:
            found.add((word, g))
    return found


def _subject_pattern(people: dict[str, str]) -> str:
    names = sorted(people.keys(), key=len, reverse=True)
    parts = ["он", "она", *[re.escape(n) for n in names]]
    return "(?:" + "|".join(parts) + ")"


def _extract_attributions(narr_norm: str, narr_raw: str, people: dict[str, str]) -> tuple[set[str], list[tuple[str, str]]]:
    """Вернуть (пол автора реплики, [(сообщение, сниппет)])."""
    if not narr_norm.strip():
        return set(), []
    subject_alt = _subject_pattern(people)
    after_re = re.compile(rf"^\s+(?:(?:{NEUTRAL_MODS_RE})\s+){{0,3}}({subject_alt})(?![а-яa-z])")
    before_re = re.compile(rf"(?<![а-яa-z])({subject_alt})\s+(?:(?:{NEUTRAL_MODS_RE})\s+){{0,3}}$")
    genders: set[str] = set()
    problems: list[tuple[str, str]] = []
    for m in re.finditer(r"[а-яa-z-]+", narr_norm):
        word = m.group(0)
        if word not in SPEECH_WORDS:
            continue
        verb_g = WORD_GENDER.get(word)
        if not verb_g:
            continue
        start, end = m.span()
        subject = None
        subj_span = None
        after = narr_norm[end:]
        ma = after_re.match(after)
        if ma:
            subject = ma.group(1)
            subj_span = (end + ma.start(1), end + ma.end(1))
        else:
            before = narr_norm[:start].rstrip()
            mb = before_re.search(before)
            if mb:
                subject = mb.group(1)
                subj_span = (mb.start(1), mb.end(1))
        if not subject:
            continue
        if subject in ("он", "она"):
            subj_g = "м" if subject == "он" else "ж"
        else:
            subj_g = people.get(subject) or ""
        genders.add(verb_g)
        snip_start = min(start, subj_span[0]) if subj_span else start
        snip_end = max(end, subj_span[1]) if subj_span else end
        snippet = _clause_snippet(narr_raw, snip_start, snip_end, pad=22)
        if subj_g and subj_g != verb_g:
            msg = (
                f"авторские слова «{snippet}»: «{word}» — {_gender_word(verb_g)} род, "
                f"а «{subject}» — {_gender_word(subj_g)}."
            )
            problems.append((msg, snippet))
    return genders, problems


def _split_dialogue_line(line: str) -> tuple[str, str] | None:
    if "—" not in line and "–" not in line:
        return None
    parts = re.split(r"[—–]", line)
    if len(parts) < 2:
        return None
    speech = " ".join(parts[1::2]).strip()
    narration = " ".join(parts[0::2]).strip()
    return speech, narration


def check_gender(text: str, people: dict[str, str]) -> list[str]:
    issues: list[str] = []
    seen: set[str] = set()

    def add(msg: str, key: str | None = None) -> None:
        k = key or msg
        if k in seen:
            return
        seen.add(k)
        issues.append(msg)

    norm = _norm_ru(text)

    pron_re = re.compile(
        rf"(?<![а-яa-z])(он|она)(?:\s+(?:{NEUTRAL_MODS_RE})){{0,3}}\s+([а-яa-z-]+)"
    )
    for m in pron_re.finditer(norm):
        pron, word = m.group(1), m.group(2)
        wg = WORD_GENDER.get(word)
        if not wg:
            continue
        exp = "м" if pron == "он" else "ж"
        if wg != exp:
            snip = _clause_snippet(text, m.start(), m.end(), pad=14)
            add(
                f"согласование: «{snip}» — «{pron}» ({_gender_word(exp)}) "
                f"не сочетается с «{word}» ({_gender_word(wg)}).",
                key=f"pron:{m.start()}:{word}",
            )

    if people:
        for name, g in sorted(people.items(), key=lambda x: -len(x[0])):
            name = name.strip()
            if len(name) < 2:
                continue
            pattern = re.compile(
                rf"(?<![а-яa-z]){re.escape(name)}(?:\s+(?:{NEUTRAL_MODS_RE})){{0,2}}\s+([а-яa-z-]+)"
            )
            for m in pattern.finditer(norm):
                word = m.group(1)
                wg = WORD_GENDER.get(word)
                if wg and wg != g:
                    snip = _clause_snippet(text, m.start(), m.end(), pad=10)
                    add(
                        f"имя и род: «{snip}» — «{word}» ({_gender_word(wg)}), "
                        f"а имя «{text[m.start():m.start() + len(name)]}» ({_gender_word(g)}).",
                        key=f"name:{m.start()}:{word}",
                    )

    for line in text.splitlines():
        split = _split_dialogue_line(line)
        if not split:
            continue
        speech_raw, narr_raw = split
        if not speech_raw and not narr_raw:
            continue
        speech_markers: set[tuple[str, str]] = set()
        if speech_raw:
            for raw_sent in SENTENCE_SPLIT_RE.findall(speech_raw):
                speech_markers |= _first_person_markers_from_sentence(raw_sent)
        attr_genders: set[str] = set()
        attr_problems: list[tuple[str, str]] = []
        if narr_raw:
            attr_genders, attr_problems = _extract_attributions(
                _norm_ru(narr_raw), narr_raw, people
            )
            for msg, snip in attr_problems:
                add("пол/согласование: " + msg, key="attr:" + snip)
        marker_genders = {g for _, g in speech_markers}
        if len(marker_genders) > 1:
            words = ", ".join(f"«{w}»" for w, _ in sorted(speech_markers))
            add(
                f"речь от первого лица: в одной реплике смешаны формы ({words}) — "
                "один говорящий не может быть то «он», то «она».",
                key=f"mixed:{line.strip()[:80]}",
            )
        if len(attr_genders) == 1 and len(marker_genders) == 1:
            ag = next(iter(attr_genders))
            mg = next(iter(marker_genders))
            if ag != mg:
                attr_word = "мужской" if ag == "м" else "женский"
                mark_word = "мужской" if mg == "м" else "женский"
                marks = ", ".join(f"«{w}»" for w, _ in sorted(speech_markers))
                narr_snip = " ".join(narr_raw.split())
                add(
                    f"реплика: в авторских словах «{narr_snip}» — {attr_word} род, "
                    f"а в речи от первого лица ({marks}) — {mark_word}. "
                    "Один и тот же говорящий не может быть то «он», то «сама».",
                    key=f"turn:{narr_snip}:{marks}",
                )
    return issues




MODES = {
    "dialogue": {
        "min_words": 500,
        "min_replies": 4,
        "min_long": 3,
        "max_short_share": 0.75,
        "max_consecutive_short": 3,
        "min_share": 0.30,
        "min_emotion": 4,
    },
    "combat": {
        "min_words": 300,
        "min_replies": 2,
        "min_long": 1,
        "max_short_share": 0.90,
        "max_consecutive_short": 4,
        "min_share": 0.10,
        "min_emotion": 2,
    },
    "description": {
        "min_words": 400,
        "min_replies": 0,
        "min_long": 0,
        "max_short_share": 1.0,
        "max_consecutive_short": 99,
        "min_share": 0.0,
        "min_emotion": 3,
    },
    "short": {
        "min_words": 60,
        "max_words": 400,
        "min_replies": 0,
        "min_long": 0,
        "max_short_share": 1.0,
        "max_consecutive_short": 99,
        "min_share": 0.0,
        "min_emotion": 0,
    },
}


def setup_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


def words(text: str) -> list[str]:
    return WORD_RE.findall(text)


def count_patterns(text: str, patterns: list[re.Pattern], limit_examples: int = 3) -> tuple[int, list[str]]:
    total = 0
    examples: list[str] = []
    for pattern in patterns:
        for match in pattern.finditer(text):
            total += 1
            if len(examples) < limit_examples:
                word = match.group(0).strip().lower()
                if word and word not in examples:
                    examples.append(word)
    return total, examples


def analyze(text: str) -> dict:
    lines = text.splitlines()
    replies: list[dict] = []
    for line in lines:
        match = DIALOGUE_RE.match(line)
        if not match:
            continue
        reply = match.group(1).strip()
        if not reply:
            continue
        count = len(words(reply))
        replies.append({
            "text": reply,
            "words": count,
            "banned": reply.strip().rstrip(".!?…").strip().lower() in BANNED_LINES,
        })

    total_words = len(words(text))
    dialogue_words = sum(reply["words"] for reply in replies)
    counts = [reply["words"] for reply in replies]
    short = [count for count in counts if count < 12]
    long = [count for count in counts if count > 25]
    very_long = [count for count in counts if count >= 20]

    max_consecutive_short = 0
    current = 0
    for count in counts:
        if count < 12:
            current += 1
            max_consecutive_short = max(max_consecutive_short, current)
        else:
            current = 0

    paragraphs = [part for part in re.split(r"\n\s*\n", text) if part.strip()]
    sentences = [sentence.strip() for sentence in SENTENCE_RE.findall(text) if len(words(sentence)) >= 3]
    starts: dict[str, int] = {}
    for sentence in sentences:
        key = " ".join(words(sentence)[:3]).lower()
        if key:
            starts[key] = starts.get(key, 0) + 1
    repeated_starts = {key: count for key, count in starts.items() if count >= 3}

    lowered = text.lower()
    tells = [tell for tell in AI_TELLS if tell in lowered]
    not_x_but_y = len(re.findall(r"\bне\s+[^,.!?;]{2,40},\s*а\s+", lowered))
    dice_terms = sum(lowered.count(term) for term in ("d20", "кд", "хп", "инициатив", "спасброс", "урон"))
    question_count = sum(1 for reply in replies if reply["text"].rstrip().endswith("?"))
    question_share = (question_count / len(replies)) if replies else 0.0
    pause_count = lowered.count("пауза")
    silence_count = lowered.count("долго молчит")

    narration_text = "\n".join(line for line in lines if not DIALOGUE_RE.match(line.strip()))
    dialogue_text = "\n".join(reply["text"] for reply in replies)
    ellipsis_replies = sum(1 for reply in replies if "…" in reply["text"] or "..." in reply["text"])
    body_signals, _ = count_patterns(text, BODY_SIGNAL_PATTERNS)
    subtext_hits, _ = count_patterns(text, SUBTEXT_PATTERNS)
    subtext_markers = subtext_hits + ellipsis_replies
    emotion_labels, label_examples = count_patterns(narration_text, EMOTION_LABEL_PATTERNS)
    emotion_cliches, cliche_examples = count_patterns(text, EMOTION_CLICHE_PATTERNS)
    confessions, _ = count_patterns(dialogue_text, CONFESSION_PATTERNS)

    return {
        "total_words": total_words,
        "replies": replies,
        "reply_count": len(replies),
        "dialogue_words": dialogue_words,
        "dialogue_share": (dialogue_words / total_words) if total_words else 0.0,
        "short": short,
        "long": long,
        "very_long": very_long,
        "avg_reply": (sum(counts) / len(counts)) if counts else 0.0,
        "max_consecutive_short": max_consecutive_short,
        "paragraphs": len(paragraphs),
        "sentences": len(sentences),
        "repeated_starts": repeated_starts,
        "tells": tells,
        "not_x_but_y": not_x_but_y,
        "dice_terms": dice_terms,
        "question_share": question_share,
        "pause_count": pause_count,
        "silence_count": silence_count,
        "banned": [reply["text"] for reply in replies if reply["banned"]],
        "emotion_body": body_signals,
        "emotion_subtext": subtext_markers,
        "emotion_labels": emotion_labels,
        "emotion_label_examples": label_examples,
        "emotion_cliches": emotion_cliches,
        "emotion_cliche_examples": cliche_examples,
        "confessions": confessions,
        "ellipsis_replies": ellipsis_replies,
    }


def main() -> int:
    setup_stdout()
    parser = argparse.ArgumentParser(description="Проверка сцены на деградацию.")
    parser.add_argument("--file", required=True, help="Путь к черновику сцены.")
    parser.add_argument("--mode", choices=sorted(MODES), default="dialogue")
    parser.add_argument("--min-words", type=int)
    parser.add_argument("--state", help="campaign.json для сверки пола персонажей (иначе DND_STATE или рядом с черновиком)")
    args = parser.parse_args()

    path = Path(args.file)
    if not path.exists():
        print(f"Ошибка: файл не найден: {path}", file=sys.stderr)
        return 2
    text = path.read_text(encoding="utf-8-sig")
    metrics = analyze(text)
    gender_people = _load_gender_people(args.state, path.resolve())
    gender_issues = check_gender(text, gender_people)
    limits = dict(MODES[args.mode])
    if args.min_words is not None:
        limits["min_words"] = args.min_words

    failures: list[str] = []
    warnings: list[str] = []

    if metrics["total_words"] < limits["min_words"]:
        failures.append(f"мало текста: {metrics['total_words']} слов, нужно >= {limits['min_words']}.")
    if metrics["reply_count"] < limits["min_replies"]:
        failures.append(f"мало реплик: {metrics['reply_count']}, нужно >= {limits['min_replies']}.")
    if len(metrics["long"]) < limits["min_long"]:
        failures.append(f"мало длинных реплик (>25 слов): {len(metrics['long'])}, нужно >= {limits['min_long']}.")
    if metrics["dialogue_share"] < limits["min_share"]:
        failures.append(f"малая доля диалога: {metrics['dialogue_share']:.0%}, нужно >= {limits['min_share']:.0%}.")
    if metrics["banned"]:
        failures.append("служебные обмены: " + "; ".join(f"«{line}»" for line in metrics["banned"][:5]) + ".")
    if "max_words" in limits and metrics["total_words"] > limits["max_words"]:
        warnings.append(
            f"длинновато для обычного хода: {metrics['total_words']} слов "
            f"(норма <= {limits['max_words']}); сожми или подними вес сцены до важного бита/ключевой."
        )

    short_share = (len(metrics["short"]) / metrics["reply_count"]) if metrics["reply_count"] else 0.0
    if short_share > limits["max_short_share"]:
        warnings.append(f"много коротких реплик: {short_share:.0%} (норма <= {limits['max_short_share']:.0%}).")
    if metrics["max_consecutive_short"] > limits["max_consecutive_short"]:
        warnings.append(f"длинная цепочка коротких реплик: {metrics['max_consecutive_short']} подряд (норма <= {limits['max_consecutive_short']}).")

    if metrics["tells"]:
        warnings.append("ИИ-обороты: " + ", ".join(metrics["tells"]) + ".")
    if metrics["not_x_but_y"] > 1:
        warnings.append(f"конструкция «не X, а Y» встречается {metrics['not_x_but_y']} раз (норма <= 1).")
    if metrics["pause_count"] > 6:
        warnings.append(f"много «Пауза»: {metrics['pause_count']}. Пауза должна быть действием, а не запятой.")
    if metrics["silence_count"] > 2:
        warnings.append(f"повторяется «долго молчит»: {metrics['silence_count']}.")
    if metrics["question_share"] > 0.45:
        warnings.append(f"слишком много вопросов: {metrics['question_share']:.0%} реплик — вопросы. Похоже на допрос, а не на сцену.")
    if metrics["repeated_starts"]:
        examples = "; ".join(f"«{key}…» ×{count}" for key, count in list(metrics["repeated_starts"].items())[:3])
        warnings.append("повторяющиеся зачины предложений: " + examples + ".")
    if args.mode == "combat" and metrics["dice_terms"] < 3:
        warnings.append("мало механических маркеров боя (d20, КД, ХП, инициатива, спасбросок, урон).")
    if gender_issues:
        for issue in gender_issues[:8]:
            warnings.append("пол/согласование: " + issue)
        if len(gender_issues) > 8:
            warnings.append(f"пол/согласование: ещё {len(gender_issues) - 8} замечаний — проверь диалог целиком.")

    signals = metrics["emotion_body"] + metrics["emotion_subtext"]
    if metrics["total_words"] >= 300 and signals < limits["min_emotion"]:
        # для mode=short min_emotion=0 — проверка не срабатывает
        warnings.append(
            f"мало эмоциональных сигналов (тело, действие, подтекст): {signals} "
            f"(норма >= {limits['min_emotion']}). Добавь 2–3 конкретных реакции, умолчание или трещину."
        )
    if metrics["emotion_labels"] >= 2 and (
        metrics["emotion_labels"] >= signals or metrics["emotion_labels"] >= 4
    ):
        examples = ", ".join(metrics["emotion_label_examples"][:3])
        warnings.append(
            f"эмоции названы ярлыками в авторской речи: {metrics['emotion_labels']} ({examples}) — "
            "замени на тело, действие, речь или подтекст."
        )
    if metrics["emotion_cliches"] >= 2:
        examples = ", ".join(metrics["emotion_cliche_examples"][:3])
        warnings.append(
            f"клише-реакции: {metrics['emotion_cliches']} ({examples}) — замени на телесный почерк этого человека."
        )
    if (
        args.mode == "dialogue"
        and metrics["reply_count"] >= 3
        and metrics["total_words"] >= 300
        and metrics["emotion_subtext"] == 0
    ):
        warnings.append(
            "нет подтекста и умолчания: все реплики прямые и полные — добавь паузу, обрыв, "
            "недоговорённость или ответ не на тот вопрос."
        )

    print("# Проверка сцены")
    print(f"Файл: {path}")
    print(f"Режим: {args.mode}")
    print("")
    print(f"Слов: {metrics['total_words']}")
    print(f"Реплик: {metrics['reply_count']} (коротких <12: {len(metrics['short'])}, длинных >25: {len(metrics['long'])}, средняя: {metrics['avg_reply']:.1f})")
    print(f"Доля диалога: {metrics['dialogue_share']:.0%}")
    print(
        f"Эмоциональный слой: сигналов {signals} "
        f"(тело/действие {metrics['emotion_body']}, подтекст {metrics['emotion_subtext']}), "
        f"ярлыков {metrics['emotion_labels']}, клише {metrics['emotion_cliches']}"
    )
    if metrics["emotion_label_examples"]:
        print("Ярлыки: " + ", ".join(metrics["emotion_label_examples"]))
    print(f"Абзацев: {metrics['paragraphs']}; предложений: {metrics['sentences']}")
    if metrics["reply_count"]:
        print("Длины реплик: " + ", ".join(str(reply["words"]) for reply in metrics["replies"]))
    if gender_issues:
        print(f"Пол и согласование: замечаний {len(gender_issues)} (известно имён: {len(gender_people)}).")
    else:
        print(f"Пол и согласование: замечаний нет (известно имён: {len(gender_people)}).")
    print("")

    if failures:
        print("## Провалы")
        for failure in failures:
            print(f"- {failure}")
    if warnings:
        print("## Предупреждения")
        for warning in warnings:
            print(f"- {warning}")
    if not failures and not warnings:
        print("OK: измеримые признаки в норме.")
    elif not failures:
        print("OK: критических провалов нет, есть предупреждения.")
    else:
        print("FAIL: сцену нужно переписать или расширить.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
