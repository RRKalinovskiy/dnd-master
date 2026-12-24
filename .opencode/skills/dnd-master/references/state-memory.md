# СОСТОЯНИЕ, ПАМЯТЬ И СКОРОСТЬ

Как вести учёт, не терять данные и не задыхаться от контекста. Включает прежние правила состояния и дополняет `templates/`.

## 1. Три слоя памяти

| Слой | Что | Где | Когда читать |
|---|---|---|---|
| **Горячее** | дашборд, досье участников сцены, карта сцены, текущая глава | `campaign.py show --brief`, `npc.py pack`, `scene_card.md`, `chapter` | каждый ход |
| **Тёплое** | сюжетный индекс, эпизоды досье, итоги сессии, план главы | `story.py pack`, `npcs/*.json`, `brain/sessions/`, `СЮЖЕТ — Глава N` | по запросу, точечно |
| **Холодное** | полные сцены, хроники, корневые документы, журнал | `state/drafts/`, `ХРОНИКА`, `КАЛЕНДАРЬ`, `ЖУРНАЛ — Мидзуки.md`, `КНИГА/` | только нужный фрагмент |

**Главное правило:** чат — не канон. Канон — файлы. Если сессия длинная или контекст сжимается, сначала сохранить итоги в файлы, потом продолжать. Опираться на `show`/`pack`/досье, а не на «помню, вроде было».

**Смежные навыки опциональны.** `second-brain` (`brain/brain.py`, плагин автожурнала), команды `/dnd-*`, `/brain*` и алиасы старых навыков подключаются по ссылкам и не копируются в `dnd-master`; проверка — `scripts/ecosystem.py handshake --root .` / `doctor`, протокол — `references/ecosystem.md`. Если `second-brain` нет, все шаги с `brain/` и `brain.py` пропускаются: состояние, `story.py`, `npc.py` и документы проекта остаются самодостаточными.

## 2. Что где хранится

| Что | Источник истины | Кэш / представление |
|---|---|---|
| День, события, деньги, партия, дела, отношения, репутация, глава, цель, бой | `campaign.json` (Дом Эха — `state/`, Стеклянный трон — `isekai/state/`) через `campaign.py` | `DASHBOARD.md`, `NPCS.md` — только чтение, генерируются |
| Живые досье НПС (пол, голос, тяга, доверие, портрет, часы, обещания) | `isekai/campaign/npcs/*.json` через `npc.py` | `npc.py pack` (строка «Пол: …») |
| Фронты | `isekai/campaign/fronts.json` | `npc.py front list` |
| Развитие мира (стройки, обучение, ученики, решения) | `world.json` рядом с `campaign.json` (`state/world.json` у «Дома Эха») | `world.py brief` — автосинк по календарю; `show`/`check` по запросу |
| Карта и переходы | `map.json` рядом с `campaign.json` (`state/map.json`, `isekai/state/map.json`, `kromka/state/map.json`): точки, рёбра, время в днях пути, текущая точка | `scripts/map.py route/go/show`; читаемая выжимка — `templates/map-atlas.md` |
| Связи мира (родня, дружба, наставничество, союзы, свадьбы) | `relations.json` рядом с `campaign.json` (`state/relations.json`, `isekai/state/relations.json`, `kromka/state/relations.json` и др.); граф людей, ролей и союзов | `scripts/relations.py link/wedding/for/check`; `npc.py pack` и `show` подмешивают строки «Связи (граф)» / «Союзы (граф)» |
| Короткие факты, линии, сцены «Дома Эха» | `state/story_index.jsonl` (+ авто-записи из `campaign.json`) | `state/story.db` — кэш, пересобирается `story.py build` |
| План главы и сюжет | `isekai/СЮЖЕТ — 12 глав.md`, `isekai/СЮЖЕТ — Глава N.md`, `campaign.json#story.chapter` | — |
| Канон мира «Дома Эха» | `ХРОНИКА`, `КАЛЕНДАРЬ`, `ПЕРСОНАЖИ`, `ПАМЯТЬ ПЕРСОНАЖЕЙ`, `ДЕЛА И БИЗНЕС`, `ЖУРНАЛ ОПЫТА`, `ГАЙД МАСТЕРА`, `⛔ КОНТРОЛЬ` | `brain/areas/*.md` — ссылки и выводы |
| Канон «Стеклянного трона» | `isekai/МИР`, `НПС — героини`, `НПС — двор и враги`, `ОТНОШЕНИЯ`, `КЛАСС`, `КАЛЕНДАРЬ И ДЕНЬГИ`, `СПОЙЛЕРЫ` | `brain/areas/isekai.md` |
| Черновики сцен | `state/drafts/` / `isekai/state/drafts/` | не канон, пока факты не записаны в индекс/досье/главу |
| Итоги сессий (если подключён `second-brain`) | `brain/sessions/YYYY-MM-DD.md` (≤80 строк) | `brain/sessions/auto/` — черновик плагина, не источник истины |
| Знания о проекте (если подключён `second-brain`) | `brain/STATE.md`, `brain/areas/`, `brain/DECISIONS.md` | `brain.py pack/search` |

Правило: **один факт — одно место.** Не дублировать большие тексты; в brain — ссылка + вывод + дата. Числа — только через `campaign.py`; не править `campaign.json`, `DASHBOARD.md`, `NPCS.md` вручную, если есть команда.

## 3. Календарь и плановые события

- `day` — целое число, только вперёд. Откат — с `--allow-back` и объяснением.
- Событие: `day`, `title`, `kind`, `status`, `stakes`. `kind`: `plot`, `business`, `relationship`, `combat`, `other`. `status`: `planned`, `due`, `done`, `missed`, `cancelled`.
- При переводе дня `day` показывает наступившие события; закрывать их через `event done`.
- Плановое событие должно иметь ставку: что игрок потеряет или получит. Не держать «когда-нибудь»: либо дата, либо открытая нить без даты.

## 4. Дела: пассивный тик

- Тик — каждые 30 игровых дней, отдельно по каждому активному делу. Это пассивное развитие, а не активный бросок. Риск/событие — пассивная проверка `10 + manager_skill` против DC.
- `income = (turnover − expenses) × share`. Если Тео в отъезде: `income × 0.9`.
- Если управляющий с навыком <5 и Тео в отъезде: репутация дела −1.
- `months_active += 1`; каждый 6-й месяц — уровень +1 (до 5) или крупное событие. Репутация дела — 1–10.
- После тика обязателен отчёт в чате: сколько пришло, что изменилось, кто вырос.
- Новое дело: `business add --name ... --turnover ... --expenses ... --share ... --manager ...`. Закрытое: `active: false`, не тикает.

### 4.1. Развитие мира (`world.py`)

- `world.json` рядом с `campaign.json`; инструмент — `scripts/world.py`; подробности и примеры — `references/world-development.md`.
- Трек (`build`, `project`, `learn`, `student`) стартует **только по явному решению игрока**; мастер не заводит треки от имени НПС и не привязывает к ним сюжет.
- `pace_days > 0` — авто по дням кампании: догоняется при вызове `brief/show/advance/...`, отдельный ежедневный тик не нужен. `pace_days = 0` — только вручную (`advance ... --reason`).
- Ворота (`gate --at N`) останавливают рост; `resolve --choice` фиксирует выбор игрока, пишет решение и сбрасывает счёт дней. `advance` на воротах запрещён; больше 3 учеников у одного учителя — предупреждение.
- `show <id>` — карточка трека с воротами, журналом шагов и решениями; `show --all` — все завершённые треки и решения.
- `training add`/`student add --npc <id>` — привязать трек к досье в `campaign/npcs/<id>.json`: на воротах, решении и завершении `world.py` мягко допишет эпизод в досье (нужен `CAMPAIGN_DIR` или `campaign/` рядом с `state/`).
- `effect` — факт мира, не автоматический уровень/бонус. Золото, опыт, репутация и дела — только через `campaign.py`; `world.py` не меняет `campaign.json`. После завершения «дела» его можно оформить через `business add`.
- `decide` — журнал решений игрока о мире (закон, союз, назначение, налог), не сюжетный флаг. `pause`/`resume`/`abandon` — нормальные исходы.
- Проверка: `world.py check`. `campaign.py show --brief` сам показывает строку «Развитие: …» (и подтягивает `world.json` по дню), если `world.json` есть рядом с `campaign.json`.

## 5. Отношения

Шкала `−10…+10`:

| Значение | Стадия |
|---|---|
| −10…−8 | враг |
| −7…−4 | враждебный |
| −3…−1 | настороженный |
| 0…2 | знакомый |
| 3…4 | союзник |
| 5…6 | друг |
| 7…8 | близкий |
| 9…10 | семья / возлюбленная |

Размер изменения:

| Событие | Δ |
|---|---|
| мелкая услуга, подарок, вежливость | +1 |
| сдержанное обещание, помощь с ценой | +1…2 |
| спасение, защита, крупная жертва | +2…4 |
| нарушенное обещание | −2…3 |
| предательство, угроза, публичное унижение | −3…5 |
| любовный интерес, признание, предложение | прыжок к +8…10 |
| заклятый враг, кровная месть | прыжок к −8…−10 |

- Решение, которое меняет отношение: обычное ±1, значимое ±2, крупное ±3…5. Не меняет — не трогать.
- Задело нескольких — обновить каждого с своей причиной.
- Прыжок — не арифметика, а событие; стадия меняется вручную (`--stage`).
- Автоматика обновляет только общие стадии; `невеста`, `супруга`, `ребёнок`, `приёмная дочь` не перезаписываются.
- Один и тот же поступок не даёт бесконечный плюс: повторение слабее первого раза.
- Отношение не заменяет характер: даже при +9 НПС может отказать, если это противоречит его цели.
- История изменений хранится в `history`: день, Δ, итог, причина.
- Соперничество, маска и среда — в досье (`references/characters-romance.md` §6.1–6.3). Это не общая шкала `attitude`: `romance.*` — чувства, `mask` — показное, `temptation` — давление на отношения.

### Семья и дети

- Предложение: сцена, явный выбор игрока, согласие НПС. Не бросок и не автоматика.
- Брак: событие в календаре, обновление стадии, общий дом/быт.
- Ребёнок: только по явному согласию обеих сторон; срок — 9 игровых месяцев; событие в календаре; после рождения — новая запись НПС с ролью `ребёнок`.
- Дети растут по игровому времени; не превращать их в аксессуар. Никаких решений о семье за игрока.

## 6. Таблица НПС

Поля `campaign.json`: `name`, `role`, `attitude`, `stage`, `family`, `voice`, `goal`, `fear`, `secret`, `notes`, `history`.

- `voice` — короткий паспорт голоса; `goal` — чего хочет сейчас; `fear` — чего боится; `secret` — что скрывает и как протекает в речи; `notes` — обещания, долги, статус.
- `romance.stage/pull/trust` — **настоящие** чувства; `romance.mask` — показное, если НПС притворяется; `romance.temptation` — активное сватовство/соблазн (`who`, `offer`, `stakes`, `value/max`, `why`). Полное колебание требует сцены выбора, а не автоматического увода.
- `growth` — влияние среды (`id`, `source`, `direction`, `step_days` ≥ 14, `days`, `value/max`); тикает только за реальные игровые дни в этой среде, по одной мелочи за ступень.
- `life` — живой слой НПС: `routine` (рутина/где искать/занят), `state` (временное тело и настроение), `tastes`, `ties` (связи и долг), `memory` (субъективная память), `self_story`/`blind_spot`, `conflict`, `code_switch`, `rumors`. Настоящие чувства и отношение от временного `state` не прыгают.
- Новый НПС: `npc add`. Смена: `npc set`. Отношение: `npc delta`. Полная таблица: `state/NPCS.md` (генерируется).
- Перед сценой читать только тех НПС, кто в ней участвует. Живые досье — `npc.py` (см. `references/characters-romance.md`).

## 7. Репутация по городам

Шкала `−10…+10`: −10…−8 враг города; −7…−4 изгнанник/преступник; −3…−1 недоверие; 0 неизвестен; 1…3 заметный; 4…6 уважаемый; 7…9 герой; 10 легенда.

- Публичный поступок: ±1…3. Преступление при свидетелях: −2…4. Крупное событие: ±3…5.
- Слух до соседнего города: половина изменения, с задержкой. Репутация не растёт без свидетелей.

## 8. Золото

- `gold` — наличные; `bank` — счёт; `debts` — долги; `obligations` — обязательства.
- Каждая транзакция: `gold +120 --reason "..."` / `gold -35 --reason "..."`.
- Отрицательные наличные запрещены без `--allow-negative`; долг — отдельная запись.
- Нельзя «забыть» трату: постой, еда, ремонт, пошлины, взятки, лошади, снаряжение.
- Крупные покупки — с ценой, продавцом и риском. В футере — только наличные и долги, если игрок не спросил про вклад/имущество.

## 9. Опыт и уровни

- `xp --who "..." --amount N` — начислить; при переходе порога уровень поднимается автоматически.
- `level --who "..." --level N` — ручной уровень (Мисо, сюжетный рост).
- Пороги 5e: 300, 900, 2 700, 6 500, 14 000, 23 000, 34 000, 48 000, 64 000, 85 000, 100 000, 120 000, 140 000, 165 000, 195 000, 225 000, 265 000, 305 000, 355 000.
- Опыт — после сцен/боя, не в середине. За бой — по КР, делённый на полноценных участников. За сюжет — 100–2 000; за социалку/расследование — 100–500. За квест — 1 000–3 000; за главу — 2 000–5 000.
- Спутники получают опыт, если участвовали; иначе — только сюжетные вехи. Уровень спутника влияет на бой и проверки.

## 10. Бой (учёт)

- `combat start --location "..."`, `combat add` (имя, сторона `party|enemy|neutral`, инициатива, КД, ХП, максимум ХП).
- `combat damage`, `combat heal`, `combat condition`, `combat next`, `combat status`, `combat end`.
- Раунд — полный цикл ходов, а не суммарный обмен. После боя: лут, опыт, последствия, закрытие боя. Подробности — `references/combat.md`.

## 11. Частота обновления

| Когда | Что |
|---|---|
| Каждая сцена | Время, золото, отношения, репутация, обещания; 1–3 записи в индекс/досье |
| Связи / свадьба / разрыв | `relations.py link` / `wedding` (союз + супруги) / `union-end` / `unlink` — сразу после сцены, затем `relations.py check`; родство не стирается |
| Каждый бой | Раунды, ХП, состояния, ресурсы, лут, опыт |
| Каждый месяц | Тик дел и отчёт |
| Стройки/обучение/ученики | При смене дня или таймскипе — `world.py brief`; при вложении/уроке/решении — `advance`/`resolve`/`decide`; не каждый ход |
| Каждые 2–4 недели | Влияние среды: `growth tick --days N`; проверка колебания/маски по событиям |
| По событиям | Живой слой: `life state/taste/tie/memory/rumor/...`; снимать отработавшее, менять `busy`/`where` |
| Каждая глава | Цель игрока, глава, семена, последствия |
| Финал / открытый мир | `chapter end`; при закрытии стержня — `chapter open-world --note "…"`; факты и последствия — `story.py add` / `npc.py log`; продолжение — только по выбору игрока (`chapter new`, `after-the-end.md`) |
| Конец сессии | `validate`/`lint`, `DASHBOARD.md`, корневые документы, `brain/sessions/`, `brain/STATE.md` |

## 12. Не потерять данные

1. **После сцены — записать, а не надеяться на память.** 1–3 короткие записи (`story.py add` для «Дома Эха»; `npc.py log/feel/att`, `campaign.py npc delta`, `chapter beat` для «Стеклянного трона»). Числа — через `campaign.py`.
2. **Сначала факт, потом вывод.** В индекс — короткий факт и ссылку на источник; в `brain/areas` — вывод и дату, не копию.
3. **Перед рискованным изменением** состояния или досье — `npc.py snapshot <имя>`; откат — `restore`.
4. **Не запускать `campaign.py` параллельно** — две записи в `campaign.json` дают гонку и портят файл. Только последовательно.
5. **После записи — проверить:** `campaign.py validate`, `npc.py lint`, `world.py check`; если подключён `second-brain` — ещё `brain.py lint`. Ошибки исправить.
6. **При расхождении:** источники в порядке приоритета — сыгранная сцена/канон → `campaign.json`/досье → индекс/дашборд. Сверить, поправить трекер, устойчивый факт перенести в корневой документ.
7. **Долгая сессия:** если контекст разрастается, сначала сохранить итоги (state, story, npc, `brain/sessions/`), затем продолжать; старые сцены читать только точечно.
8. **Черновик сцены — не канон**, пока факты из него не записаны в индекс/досье/главу. Автожурнал `sessions/auto/` — черновик.

## 13. Команды

**`state/campaign.py`** (для «Стеклянного трона» — с `DND_STATE`):
```bash
py -3 state/campaign.py show --brief   # обычный ход: кратко, без перезаписи дашборда; строка «Развитие» из world.json
py -3 state/campaign.py show           # полный дашборд + DASHBOARD.md (граница главы, сохранение)
py -3 state/campaign.py validate
py -3 state/campaign.py init --campaign "Название" --season "Сезон"
py -3 state/campaign.py meta set --campaign "Название" --season "Сезон"
py -3 state/campaign.py world show
py -3 state/campaign.py day 237
py -3 state/campaign.py event list
py -3 state/campaign.py event add --day 240 --title "Суд" --kind plot --stakes "..."
py -3 state/campaign.py event done e1
py -3 state/campaign.py gold +120 --reason "продажа жемчужины"
py -3 state/campaign.py xp --who "Тео Свист" --amount 300
py -3 state/campaign.py party add --name "Тео" --class Бард --gender м
py -3 state/campaign.py party gender --name "Тео" м        # пол героя/спутника для сцен
py -3 state/campaign.py npc add --name "Лира" --role капитан --gender ж
py -3 state/campaign.py npc set --name "Лира" --gender ж
py -3 state/campaign.py npc list
py -3 state/campaign.py npc show --name "Лираэль"
py -3 state/campaign.py npc delta --name "Лираэль" +1 --reason "сдержал обещание"
py -3 state/campaign.py rep delta --city "Сильвермун" +1 --reason "концерт"
py -3 state/campaign.py business tick
py -3 state/campaign.py chapter show
py -3 state/campaign.py chapter new --title "..." --goal "..."
py -3 state/campaign.py chapter end
py -3 state/campaign.py chapter open-world --note "чем закрыт стержень"   # финал: открытый мир, show --brief покажет режим
py -3 state/campaign.py chapter beat --text "..."
# связи между персонажами (родня, дружба, свадьбы, триады):
py -3 .opencode/skills/dnd-master/scripts/relations.py init --scan
py -3 .opencode/skills/dnd-master/scripts/relations.py for "Лираэль"
py -3 .opencode/skills/dnd-master/scripts/relations.py wedding --members teo lirrael selina --kind triad --day 1240
py -3 .opencode/skills/dnd-master/scripts/relations.py check
py -3 state/campaign.py goal --text "..." --confidence "гипотеза|подтверждено|изменилась" --evidence "..."
py -3 state/campaign.py combat start --location "..."
```

**`.../scripts/world.py`** (развитие мира; `DND_STATE` — как у кампании, `world.json` ложится рядом с `campaign.json`):
```bash
py -3 .opencode/skills/dnd-master/scripts/world.py brief        # коротко, автосинк по дню
py -3 .opencode/skills/dnd-master/scripts/world.py show [id] [--all]
py -3 .opencode/skills/dnd-master/scripts/world.py project add forge --title "..." --segments 4 --pace-days 7 --effect "..."
py -3 .opencode/skills/dnd-master/scripts/world.py training add smith --who "Тео" --skill "Кузнечное дело" --teacher "Брон" [--npc id]
py -3 .opencode/skills/dnd-master/scripts/world.py student add marta --name "Марта" --skill "Кузнечное дело" --teacher "Брон" [--npc id]
py -3 .opencode/skills/dnd-master/scripts/world.py advance <id> [n] --reason "..."
py -3 .opencode/skills/dnd-master/scripts/world.py gate <id> --at 2 --text "..."
py -3 .opencode/skills/dnd-master/scripts/world.py resolve <id> --choice "..." --effect "..."
py -3 .opencode/skills/dnd-master/scripts/world.py decide --title "..." --choice "..." --effect "..." --cost "..."
py -3 .opencode/skills/dnd-master/scripts/world.py pause|resume|abandon <id> --reason "..."
py -3 .opencode/skills/dnd-master/scripts/world.py check
```

**`state/story.py`** (только «Дом Эха»; в «Стеклянном троне» не настроен):
```bash
py -3 state/story.py pack "Селвин Мисо Тим" --budget 2500
py -3 state/story.py search "термин"
py -3 state/story.py add --day 333 --type fact --title "..." --summary "..." --tags "..." --source "..." --status done
py -3 state/story.py close "Кто испортил масло?"
py -3 state/story.py threads
py -3 state/story.py build
```
Типы записей: `fact`, `thread`, `scene`, `decision`, `event`, `npc`, `pc`. `add` дописывает запись в JSONL и инкрементально обновляет FTS (полная пересборка — только `build` или первый запуск/старая схема); `close` закрывает ручную линию/запись по `uid` или названию. Метрика до оптимизации: `story pack` ~3,4 тыс. символов; `brain pack` ~12 тыс. — предпочитать `story pack`.

**`state/scene_check.py`**:
```bash
py -3 state/scene_check.py --file state/drafts/scene.md --mode dialogue
py -3 state/scene_check.py --file state/drafts/scene.md --mode combat
py -3 state/scene_check.py --file state/drafts/scene.md --mode description
py -3 state/scene_check.py --file state/drafts/scene.md --mode short --state path/to/campaign.json   # пол/согласование с кампанией
```

**`brain/brain.py`** (только если `second-brain` подключён; иначе шаг пропускается):
```bash
py -3 brain/brain.py brief
py -3 brain/brain.py pack "задача"
py -3 brain/brain.py search "термин"
py -3 brain/brain.py lint
```

**`scripts/ecosystem.py`** (проверка и подключение смежных навыков; ничего не копирует):
```bash
py -3 .opencode/skills/dnd-master/scripts/ecosystem.py handshake --root .   # короткая инструкция для модели
py -3 .opencode/skills/dnd-master/scripts/ecosystem.py doctor --root .      # полная диагностика
```

**Прочее:** `world.py` — развитие мира (стройки, обучение, ученики, решения; `references/world-development.md`); `state/troupe.py` — известность труппы; `state/bond.py` — отношения между НПС (bond ≥ 2 для трио); `npc.py` — `log/feel/att/mask/tempt/growth/front/…` (см. `references/characters-romance.md`). Смежные навыки и обвязка — `references/ecosystem.md`.

## 14. Скорость хода и экономия контекста

- **Вес сцены — не ритуал:** по умолчанию короткий обычный ход (120–350 слов) — без классификации, без открытия `scene-weight.md` и без `scene_check`; вес (и полный контекст под ключевую сцену) — только по триггеру (`references/scene-weight.md`). Контекст под обычный ход — 1–2 вызова.
- **Обычный ход — 2 вызова:** одним вызовом `campaign.py show --brief` + `npc.py pack` на присутствующих (или `story.py pack --budget 2500`); при необходимости — один точечный `read`/`grep`. Полный `show` — только на границе главы/сохранении. Не перечитывать журнал, календарь и досье целиком.
- Перед обычным ходом не нужно открывать все reference-файлы: ядро `SKILL.md` содержит обязательные правила; reference открывается по маршрутизатору (1–2 максимум).
- `scene_check.py` — для ключевой сцены (`dialogue|combat|description`) и при сомнении для обычного хода (`--mode short`), не для каждой короткой реплики.
- `map.py route/go` — для перехода: время берётся из `map.json`, не пересчитывается «на глаз»; новый маршрут — `map.py link`; день после перехода — `campaign.py day N` (`references/map-atlas.md`).
- `world.py brief` — только когда есть активные треки и день сдвинулся/таймскип/игрок вложился; если треков нет, вызов не нужен.
- Не выводить сцену повторно, если она уже показана. Не пересказывать игроку служебные проверки. В тексте ответа — только финальная сцена: без reasoning, черновиков, английских заметок (`Let me…`, `Final…`), `[hmm]` и тегов `...`; всё до `</think` включительно отбрасывать. Начал ответ — не перезапускай его внутри того же сообщения; ошибку правь точечно, дубль сцены не выводи.
- `story.py pack --budget 2500`; `brain.py pack` — только если этого мало и `second-brain` подключён. Большие документы — `read` с `offset`/`limit` или `grep`.
- В ответе игроку — сцена, варианты, футер. В рабочем ответе (сохранение, анализ) — только результат, изменённые файлы и следующий шаг.
- Если задача — не игровой ход, а работа над проектом: при подключённом `second-brain` — его протокол (`AGENTS.md`, `brain/playbooks/work.md`, `references/ecosystem.md`); без него — обычный анализ по файлам проекта без шагов `brain/`.

## 15. Конец сессии — сохранить всё

1. Просмотреть `DASHBOARD.md`; если подключён `second-brain` — ещё `brain/sessions/auto/` за сегодня (черновик).
2. Обновить `campaign.json` только реально изменившимся (день, события, золото, опыт, уровни, отношения/стадии, репутация, тик дел, глава, цель).
3. `npc.py session end`, `log/feel/att/front tick/clock`, `lint` — для «Стеклянного трона».
4. `campaign.py validate`; исправить ошибки.
5. Устойчивые факты — в корневые документы («Дом Эха»): `ХРОНИКА`, `КАЛЕНДАРЬ`, `ДЕЛА И БИЗНЕС`, `ЖУРНАЛ ОПЫТА`, `ПЕРСОНАЖИ`, `ПАМЯТЬ ПЕРСОНАЖЕЙ`; для «Стеклянного трона» — в соответствующие `isekai/*.md` и `isekai/state/ЖУРНАЛ — Мидзуки.md` при необходимости.
6. **Если `second-brain` подключён:** дописать `brain/sessions/YYYY-MM-DD.md`: задача, сделано, найдено, решения, следующие шаги (≤80 строк).
7. **Если `second-brain` подключён:** обновить `brain/STATE.md` и релевантные `brain/areas/*.md`.
8. **Если `second-brain` подключён:** `py -3 brain/brain.py lint`.
