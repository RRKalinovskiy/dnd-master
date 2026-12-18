#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка сцены на деградацию описаний и диалогов.

Не оценивает художественность. Ловит измеримые признаки: короткие реплики,
малую долю диалога, служебные обмены, повторяющиеся зачины и ИИ-обороты.

Запуск:
    py -3 state/scene_check.py --file state/drafts/scene.md
    py -3 state/scene_check.py --file scene.md --mode combat
    py -3 state/scene_check.py --file scene.md --mode description
"""

from __future__ import annotations

import argparse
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

MODES = {
    "dialogue": {
        "min_words": 500,
        "min_replies": 4,
        "min_long": 3,
        "max_short_share": 0.75,
        "max_consecutive_short": 3,
        "min_share": 0.30,
    },
    "combat": {
        "min_words": 300,
        "min_replies": 2,
        "min_long": 1,
        "max_short_share": 0.90,
        "max_consecutive_short": 4,
        "min_share": 0.10,
    },
    "description": {
        "min_words": 400,
        "min_replies": 0,
        "min_long": 0,
        "max_short_share": 1.0,
        "max_consecutive_short": 99,
        "min_share": 0.0,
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
    }


def main() -> int:
    setup_stdout()
    parser = argparse.ArgumentParser(description="Проверка сцены на деградацию.")
    parser.add_argument("--file", required=True, help="Путь к черновику сцены.")
    parser.add_argument("--mode", choices=sorted(MODES), default="dialogue")
    parser.add_argument("--min-words", type=int)
    args = parser.parse_args()

    path = Path(args.file)
    if not path.exists():
        print(f"Ошибка: файл не найден: {path}", file=sys.stderr)
        return 2
    text = path.read_text(encoding="utf-8-sig")
    metrics = analyze(text)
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

    print("# Проверка сцены")
    print(f"Файл: {path}")
    print(f"Режим: {args.mode}")
    print("")
    print(f"Слов: {metrics['total_words']}")
    print(f"Реплик: {metrics['reply_count']} (коротких <12: {len(metrics['short'])}, длинных >25: {len(metrics['long'])}, средняя: {metrics['avg_reply']:.1f})")
    print(f"Доля диалога: {metrics['dialogue_share']:.0%}")
    print(f"Абзацев: {metrics['paragraphs']}; предложений: {metrics['sentences']}")
    if metrics["reply_count"]:
        print("Длины реплик: " + ", ".join(str(reply["words"]) for reply in metrics["replies"]))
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
