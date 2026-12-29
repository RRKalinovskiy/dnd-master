#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка «Библии сюжета» (templates/plot-bible.md) перед игрой.

Ищет заглушки, отсутствие обязательных разделов и колонок, нарушения
правил развилок, поворотов, посевов, арки героя, откровений и улик
(три следа), романтических веток и финалов, а также фразы, назначающие
выбор игрока или исход за него.

Код возврата: 0 — ошибок нет; 1 — есть ошибки (или предупреждения при --strict).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# ---------------------------------------------------------------------------
# Утилиты
# ---------------------------------------------------------------------------

def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("**", "").replace("`", "")).strip()


def is_placeholder(value: str) -> bool:
    """Заглушка шаблона: ..., <...>, «заполнить», TBD и т. п."""
    v = norm(value).strip("*_ ")
    if not v:
        return True
    low = v.lower()
    if low in {"tbd", "todo", "заполнить", "заполнить позже", "нет данных"}:
        return True
    if re.fullmatch(r"[.\-–—…<>\s/\\]+", v):
        return True
    if len(re.findall(r"\.{3,}|…", v)) >= 2:
        return True
    if re.findall(r"<[^>]*>", v):
        stripped = re.sub(r"<[^>]*>", "", v).strip(" .,;:-—")
        if not stripped:
            return True
    if re.search(r"(?i)(?:^|\s)(?:заполнить|todo|tbd)(?:\s|$)", v):
        return True
    return False


def is_missing_trace(value: str) -> bool:
    v = norm(value).lower().strip(" .")
    return is_placeholder(value) or v in {"нет", "отсутствует", "нет следа", "без следа"}


def clean_cell(value: str) -> str:
    return norm(value)


# ---------------------------------------------------------------------------
# Разбор Markdown
# ---------------------------------------------------------------------------

def split_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def is_sep_row(line: str) -> bool:
    cells = split_row(line)
    return len(cells) >= 2 and all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "")) for c in cells)


def split_sections(lines: list[str]) -> list[dict]:
    sections: list[dict] = []
    cur: dict | None = None
    for ln, line in enumerate(lines, 1):
        if line.startswith("## "):
            if cur is not None:
                sections.append(cur)
            cur = {"title": line[3:].strip(), "line": ln, "lines": []}
        elif cur is not None:
            cur["lines"].append((ln, line))
    if cur is not None:
        sections.append(cur)
    return sections


def parse_tables(sec_lines: list[tuple[int, str]]) -> list[dict]:
    tables: list[dict] = []
    i = 0
    while i + 1 < len(sec_lines):
        ln, text = sec_lines[i]
        if text.lstrip().startswith("|") and is_sep_row(sec_lines[i + 1][1]):
            header = split_row(text)
            rows: list[tuple[int, list[str]]] = []
            j = i + 2
            while j < len(sec_lines) and sec_lines[j][1].lstrip().startswith("|"):
                rows.append((sec_lines[j][0], split_row(sec_lines[j][1])))
                j += 1
            tables.append({"header": header, "rows": rows, "line": ln})
            i = j
        else:
            i += 1
    return tables


def find_col(header: list[str], *keywords: str) -> int | None:
    low = [h.lower() for h in header]
    for i, h in enumerate(low):
        if all(k.lower() in h for k in keywords):
            return i
    return None


def row_id(cells: list[str], id_idx: int | None, line_no: int) -> str:
    if id_idx is not None and id_idx < len(cells) and cells[id_idx].strip():
        return f"строка {line_no} ({cells[id_idx].strip()})"
    return f"строка {line_no}"


# ---------------------------------------------------------------------------
# Проверка
# ---------------------------------------------------------------------------

class Checker:
    def __init__(self, text: str):
        self.text = text
        self.lines = text.splitlines()
        self.sections = split_sections(self.lines)
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def err(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)

    def section(self, *keywords: str) -> dict | None:
        for sec in self.sections:
            low = sec["title"].lower()
            if all(k.lower() in low for k in keywords):
                return sec
        return None

    def require_section(self, label: str, *keywords: str) -> dict | None:
        sec = self.section(*keywords)
        if sec is None:
            self.err(f"Нет обязательного раздела «{label}».")
        return sec

    def table(self, sec: dict, label: str) -> dict | None:
        tables = parse_tables(sec["lines"])
        if not tables:
            self.err(f"[{label}] Нет таблицы.")
            return None
        return tables[0]

    def get_cols(self, table: dict, label: str, columns: dict[str, tuple[str, ...]]) -> dict[str, int] | None:
        idx: dict[str, int] = {}
        ok = True
        for key, kws in columns.items():
            pos = find_col(table["header"], *kws)
            if pos is None:
                self.err(f"[{label}] В таблице нет колонки «{kws[0]}» (или она названа иначе).")
                ok = False
            else:
                idx[key] = pos
        return idx if ok else None

    def check_rows(
        self,
        table: dict,
        label: str,
        idx: dict[str, int],
        required: list[str],
        id_key: str | None = "id",
    ) -> list[tuple[int, list[str], str]]:
        """Проверяет ширину строк, заглушки и уникальность ID. Возвращает валидные по ширине строки."""
        good: list[tuple[int, list[str], str]] = []
        seen_ids: dict[str, int] = {}
        width = len(table["header"])
        for line_no, cells in table["rows"]:
            rid = row_id(cells, idx.get(id_key, -1) if id_key else None, line_no)
            if len(cells) != width:
                self.err(f"[{label}] {rid}: колонок {len(cells)}, а в шапке {width}. Строка пропущена.")
                continue
            for key in required:
                if key not in idx:
                    continue
                val = cells[idx[key]]
                if is_placeholder(val):
                    self.err(f"[{label}] {rid}: пусто или заглушка в колонке «{table['header'][idx[key]]}».")
            if id_key and id_key in idx:
                rid_value = clean_cell(cells[idx[id_key]]).lower()
                if rid_value and not is_placeholder(cells[idx[id_key]]):
                    if rid_value in seen_ids:
                        self.err(
                            f"[{label}] {rid}: ID «{clean_cell(cells[idx[id_key]])}» уже встречался "
                            f"в строке {seen_ids[rid_value]}."
                        )
                    else:
                        seen_ids[rid_value] = line_no
            good.append((line_no, cells, rid))
        return good

    def split_multi(self, value: str) -> list[str]:
        return [p.strip() for p in value.split(";") if p.strip()]

    # --- разделы ----------------------------------------------------------

    def check_passport(self) -> None:
        label = "Паспорт"
        sec = self.require_section(label, "паспорт")
        if sec is None:
            return
        fields: dict[str, tuple[str, str]] = {}
        for _, line in sec["lines"]:
            m = re.match(r"^\s*\*\*([^*]+?)\*\*\s*:?\s*(.*)$", line)
            if m:
                key = m.group(1).strip().rstrip(":").strip().lower()
                fields[key] = (m.group(1).strip(), m.group(2).strip())
        required = [
            ("кампания", "Кампания"),
            ("логлайн", "Логлайн"),
            ("тематическ", "Тематический вопрос"),
            ("драматическ", "Драматический вопрос"),
            ("тон", "Тон и обещание"),
            ("границ", "Границы стола"),
        ]
        for stem, title in required:
            found = next(((k, v) for k, v in fields.items() if stem in k), None)
            if found is None:
                self.err(f"[{label}] Нет поля «{title}» (формат `**{title}:** ...`).")
                continue
            _, (orig, value) = found
            if is_placeholder(value):
                self.err(f"[{label}] Поле «{title}» пустое или содержит шаблонную заглушку.")
        self.passport_text = " ".join(v for _, v in fields.values()).lower()

    def check_layers(self) -> None:
        label = "Слои и дуги"
        sec = self.require_section(label, "слои")
        if sec is None:
            return
        table = self.table(sec, label)
        if table is None:
            return
        columns = {
            "layer": ("слой",),
            "question": ("вопрос",),
            "changes": ("меняется", "меняет"),
            "stakes": ("ставк",),
        }
        idx = self.get_cols(table, label, columns)
        if idx is None:
            return
        good = self.check_rows(table, label, idx, ["layer", "question", "changes", "stakes"])
        if len(good) < 3:
            self.err(f"[{label}] Нужно минимум 3 строки: внешний слой, личная арка, отношения.")
        layers = " ".join(clean_cell(c[idx["layer"]]).lower() for _, c, _ in good)
        for word in ("внеш", "личн", "отношен"):
            if word not in layers:
                self.warn(f"[{label}] Не нашёл слой со словом «{word}» — проверь, что все три слоя описаны.")

    def check_frame(self) -> None:
        label = "Каркас"
        sec = self.require_section(label, "каркас")
        if sec is None:
            return
        table = self.table(sec, label)
        if table is None:
            return
        columns = {
            "phase": ("фаза",),
            "chapters": ("глав",),
            "question": ("вопрос",),
            "true": ("правд",),
            "turn": ("поворот",),
            "price": ("цена",),
            "front": ("фронт",),
        }
        idx = self.get_cols(table, label, columns)
        if idx is None:
            return
        good = self.check_rows(table, label, idx, list(columns.keys()))
        if len(good) < 3:
            self.err(f"[{label}] Нужно минимум 3 фазы (например: настройка, давление, развязка).")

    def check_branches(self) -> None:
        label = "Развилки"
        sec = self.require_section(label, "развилк")
        if sec is None:
            return
        table = self.table(sec, label)
        if table is None:
            return
        columns = {
            "id": ("id",),
            "where": ("где",),
            "question": ("вопрос",),
            "trigger": ("триггер",),
            "outcomes": ("исход",),
            "carry": ("перенос",),
            "not_scripted": ("не назначаем",),
        }
        idx = self.get_cols(table, label, columns)
        if idx is None:
            return
        good = self.check_rows(table, label, idx, [k for k in columns if k != "id"])
        if len(good) < 3:
            self.err(f"[{label}] Нужно минимум 3 развилки на акт (сейчас {len(good)}).")
        if len(good) > 8:
            self.warn(f"[{label}] {len(good)} развилок — много. Оставь 3–6 ключевых, остальное — микро-выборы.")
        for _, cells, rid in good:
            outcomes = self.split_multi(cells[idx["outcomes"]])
            if len(outcomes) < 2:
                self.err(
                    f"[{label}] {rid}: в «{table['header'][idx['outcomes']]}» нужно 2–4 исхода через «;» "
                    f"(сейчас {len(outcomes)})."
                )
            if len(outcomes) > 4:
                self.warn(f"[{label}] {rid}: исходов больше 4 — проверь, не расползается ли развилка.")
            not_scripted = clean_cell(cells[idx["not_scripted"]]).lower()
            if not_scripted in {"нет", "ничего"}:
                self.warn(f"[{label}] {rid}: «Что не назначаем» = «{not_scripted}». Лучше прямо назвать выбор игрока/броски/реакцию НПС.")

    def check_twists(self) -> None:
        label = "Повороты"
        sec = self.require_section(label, "поворот")
        if sec is None:
            return
        table = self.table(sec, label)
        if table is None:
            return
        columns = {
            "id": ("id",),
            "chapter": ("глав",),
            "expectation": ("ожидание",),
            "truth": ("скрытая правда",),
            "clue1": ("след 1",),
            "clue2": ("след 2",),
            "red": ("красная",),
            "reframe": ("переосмысл",),
            "cost": ("цена",),
            "knows": ("кто знает",),
        }
        idx = self.get_cols(table, label, columns)
        if idx is None:
            return
        required = [k for k in columns if k not in {"id", "clue1", "clue2"}]
        good = self.check_rows(table, label, idx, required)
        if len(good) < 2:
            self.err(f"[{label}] Нужно минимум 2 поворота на акт (сейчас {len(good)}).")
        if len(good) > 6:
            self.warn(f"[{label}] {len(good)} поворотов — много. Норма: 1 большой + 2–3 средних на акт.")
        for _, cells, rid in good:
            c1, c2 = cells[idx["clue1"]], cells[idx["clue2"]]
            for key, val in (("clue1", c1), ("clue2", c2)):
                if is_missing_trace(val):
                    self.err(
                        f"[{label}] {rid}: «{table['header'][idx[key]]}» пуст или «нет». "
                        "До поворота нужны два разных следа."
                    )
            if not is_missing_trace(c1) and not is_missing_trace(c2):
                if clean_cell(c1).lower() == clean_cell(c2).lower():
                    self.err(f"[{label}] {rid}: «След 1» и «След 2» совпадают — нужны два разных следа.")

    def check_seeds(self) -> None:
        label = "Посевы и выплаты"
        sec = self.require_section(label, "посев")
        if sec is None:
            return
        table = self.table(sec, label)
        if table is None:
            return
        columns = {
            "id": ("id",),
            "seed": ("семя",),
            "planted": ("посеяно",),
            "watered": ("полив",),
            "paid": ("собрано",),
            "effect": ("меняет",),
        }
        idx = self.get_cols(table, label, columns)
        if idx is None:
            return
        good = self.check_rows(table, label, idx, [k for k in columns if k != "id"])
        if len(good) < 3:
            self.err(f"[{label}] Нужно минимум 3 семени на акт (сейчас {len(good)}).")
        for _, cells, rid in good:
            paid = clean_cell(cells[idx["paid"]]).lower()
            if paid in {"открыто", "нет", "позже", "пока открыто"}:
                self.warn(f"[{label}] {rid}: выплата не назначена даже планом — реши, когда семя сработает, или удали его.")

    def check_arc(self) -> None:
        label = "Арка героя"
        sec = self.require_section(label, "арка героя")
        if sec is None:
            return
        fields: dict[str, tuple[str, str]] = {}
        for _, line in sec["lines"]:
            m = re.match(r"^\s*(?:[-*]\s*)?\*\*([^*]+?)\*\*\s*:?\s*(.*)$", line)
            if m:
                key = m.group(1).strip().rstrip(":").strip().lower()
                fields[key] = (m.group(1).strip(), m.group(2).strip())
        required = [
            ("хочу", "Хочу (want)"),
            ("нужно", "Нужно (need)"),
            ("рана", "Рана"),
            ("ложь", "Ложь"),
            ("правда", "Правда"),
        ]
        values: dict[str, str] = {}
        for stem, title in required:
            found = next(((k, v) for k, v in fields.items() if stem in k), None)
            if found is None:
                self.err(f"[{label}] Нет поля «{title}» (формат `**{title}:** ...`).")
                continue
            _, (orig, value) = found
            values[stem] = clean_cell(value).lower()
            if is_placeholder(value):
                self.err(f"[{label}] Поле «{title}» пустое или содержит шаблонную заглушку.")
        if values.get("хочу") and values.get("хочу") == values.get("нужно"):
            self.err(f"[{label}] «Хочу» и «Нужно» совпадают — нет внутреннего конфликта.")
        if values.get("ложь") and values.get("ложь") == values.get("правда"):
            self.err(f"[{label}] «Ложь» и «Правда» совпадают — арке нечего менять.")
        mirror = next((v for k, v in fields.items() if "зеркал" in k), None)
        if mirror is None or is_placeholder(mirror[1]):
            self.warn(f"[{label}] Нет поля «Зеркало в финале» — чем финальный выбор похож на стартовый и чем отличается?")

    def check_revelations(self) -> None:
        label = "Откровения и улики"
        sec = self.require_section(label, "откровен")
        if sec is None:
            return
        table = self.table(sec, label)
        if table is None:
            return
        columns = {
            "id": ("id",),
            "revelation": ("откровен",),
            "clue1": ("след 1",),
            "clue2": ("след 2",),
            "clue3": ("след 3",),
            "effect": ("меняет",),
        }
        idx = self.get_cols(table, label, columns)
        if idx is None:
            return
        good = self.check_rows(table, label, idx, [k for k in columns if k != "id"])
        if len(good) < 2:
            self.err(f"[{label}] Нужно минимум 2 откровения на акт (сейчас {len(good)}).")
        if len(good) > 9:
            self.warn(f"[{label}] {len(good)} откровений — много. Оставь ключевые (3–7), остальное — детали.")
        for _, cells, rid in good:
            cleaned = [clean_cell(cells[idx[k]]).lower() for k in ("clue1", "clue2", "clue3")]
            if any(is_missing_trace(c) for c in cleaned):
                self.err(
                    f"[{label}] {rid}: один из трёх следов пуст или «нет». "
                    "На каждое откровение нужно три независимых следа."
                )
                continue
            if len(set(cleaned)) < 3:
                self.err(f"[{label}] {rid}: три следа должны быть разными — это три пути к одному выводу.")

    def check_romance(self) -> None:
        label = "Романтические линии"
        sec = self.require_section(label, "романтическ")
        if sec is None:
            return
        sec_text = " ".join(line for _, line in sec["lines"]).lower()
        if "не в фокусе" in sec_text:
            return
        table = self.table(sec, label)
        if table is None:
            return
        columns = {
            "id": ("id",),
            "who": ("кто",),
            "goal": ("своя цель",),
            "attracts": ("влюбляет",),
            "line": ("красная линия",),
            "threshold": ("порог",),
            "crisis": ("кризис",),
            "outcomes": ("исход",),
            "not_scripted": ("не назначаем",),
        }
        idx = self.get_cols(table, label, columns)
        if idx is None:
            return
        good = self.check_rows(table, label, idx, [k for k in columns if k != "id"])
        if len(good) < 1:
            self.err(f"[{label}] Нужна хотя бы одна романтическая линия или фраза «Романтика в этом акте не в фокусе».")
        for _, cells, rid in good:
            outcomes = self.split_multi(cells[idx["outcomes"]])
            if len(outcomes) < 2:
                self.err(
                    f"[{label}] {rid}: в «{table['header'][idx['outcomes']]}» нужно 2+ исхода через «;» "
                    f"(например: любовь; дружба; уход)."
                )
            if "гарем" in clean_cell(cells[idx["not_scripted"]]).lower() or "гарем" in clean_cell(cells[idx["who"]]).lower():
                if "соглас" not in getattr(self, "passport_text", ""):
                    self.warn(
                        f"[{label}] {rid}: упомянут гарем, но в «Границах стола» нет явного согласия/границ. "
                        "Гарем — только по согласию стола."
                    )

    def check_endings(self) -> None:
        label = "Условия финалов"
        sec = self.require_section(label, "финал")
        if sec is None:
            return
        table = self.table(sec, label)
        if table is None:
            return
        columns = {
            "id": ("id",),
            "ending": ("финал",),
            "conditions": ("условия",),
            "price": ("цена",),
            "open": ("остаётся",),
        }
        idx = self.get_cols(table, label, columns)
        if idx is None:
            return
        good = self.check_rows(table, label, idx, [k for k in columns if k != "id"])
        if len(good) < 2:
            self.err(f"[{label}] Нужно минимум 2 возможных финала (сейчас {len(good)}).")
        text_all = " ".join(
            (clean_cell(c[idx["ending"]]) + " " + clean_cell(c[idx["conditions"]])).lower()
            for _, c, _ in good
        )
        hard_words = ("провал", "поражен", "трагед", "смерт", "потер", "неудач", "разор", "плен", "горьк", "ценой", "отказ")
        if good and not any(w in text_all for w in hard_words):
            self.warn(f"[{label}] Среди финалов нет явно сложного/нежелательного (провал, трагедия, потеря). Проверь, что план не обещает только победу.")

    def check_red_flags(self) -> None:
        patterns: list[tuple[re.Pattern, str]] = [
            (re.compile(r"игрок\s+(?:обязательно|непременно|всегда)\s+(?:выберет|выбирает|пойдёт|пойдет|сделает|решит)", re.I),
             "назначает выбор игрока"),
            (re.compile(r"(?:единственный|один)\s+(?:правильный|верный)\s+(?:путь|вариант|выбор)", re.I),
             "«единственный правильный» путь"),
            (re.compile(r"независимо\s+от\s+(?:выбора|решений|действий)\s+игрока", re.I),
             "исход не зависит от игрока"),
            (re.compile(r"игрок\s+не\s+может\s+(?:отказаться|уйти|выбрать|поступить иначе)", re.I),
             "запрещает игроку отказ/уход"),
            (re.compile(r"(?:все|всё|все героини|каждая героиня)\s+(?:обязательно\s+)?(?:влюбятся|влюбится|согласятся|согласится)", re.I),
             "назначает чувства/согласие всех героинь"),
            (re.compile(r"не\s+может\s+(?:ему\s+)?отказать", re.I),
             "отменяет право НПС на отказ"),
            (re.compile(r"обязательно\s+(?:погибнет|умрёт|умрет|предаст|влюбится)", re.I),
             "назначает смерть/предательство/любовь"),
            (re.compile(r"рояль\s+из-за\s+угла\s+(?:разрешён|разрешен|допустим|можно)", re.I),
             "разрешает рояль"),
        ]
        for ln, line in enumerate(self.lines, 1):
            for rx, why in patterns:
                m = rx.search(line)
                if m:
                    frag = m.group(0)
                    self.err(f"[запрет] строка {ln}: «{frag}» — {why}. Перепиши как условие, цену или последствие.")

    def run(self) -> None:
        self.passport_text = ""
        self.check_passport()
        self.check_layers()
        self.check_frame()
        self.check_branches()
        self.check_twists()
        self.check_seeds()
        self.check_arc()
        self.check_revelations()
        self.check_romance()
        self.check_endings()
        self.check_red_flags()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Проверка библии сюжета D&D (шаблон templates/plot-bible.md).")
    parser.add_argument("--file", "-f", required=True, help="Путь к заполненной библии сюжета (Markdown).")
    parser.add_argument("--strict", action="store_true", help="Считать предупреждения ошибками.")
    args = parser.parse_args(argv)

    path = Path(args.file)
    if not path.exists():
        print(f"plot_check: файл не найден: {path}")
        return 2
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        print(f"plot_check: файл не в UTF-8: {path}")
        return 2

    checker = Checker(text)
    checker.run()

    errors = list(checker.errors)
    warnings = checker.warnings
    failed = bool(errors) or (args.strict and bool(warnings))

    status = "FAIL" if failed else ("OK (с предупреждениями)" if warnings else "OK")
    print(f"plot_check: {status} — ошибок: {len(errors)}, предупреждений: {len(warnings)}")
    for e in errors:
        print(f"  ✗ {e}")
    for w in warnings:
        print(f"  ! {w}")
    if not failed:
        print("  Библия сюжета прошла проверку. Дальше — главы и сцены; помни: выбор игрока и броски не назначены.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
