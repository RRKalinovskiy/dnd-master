# ЭКОСИСТЕМА DND-MASTER: КАК ПОДКЛЮЧАТЬ СМЕЖНЫЕ НАВЫКИ

Надстройка к `SKILL.md` и `state-memory.md`. Здесь — карта пачки: **`dnd-master` + необязательные смежные навыки и обвязка** (`second-brain`, команды, плагин, алиасы, `AGENTS.md`, слой `state/`). Ничего из смежных навыков не копируется внутрь `dnd-master`: только ссылки, проверка и протокол для модели.

## 0. Быстрый ответ для модели

1. В новом проекте или при подключении пачки выполни:

```bash
py -3 .opencode/skills/dnd-master/scripts/ecosystem.py handshake --root .
# алиас: connect; полная диагностика: doctor; машинный вывод: --json
```

2. Если в handshake есть **second-brain** — прочитай навык по указанному пути (`.opencode/skills/second-brain/SKILL.md` или где он найден) и следуй ему в проектных/научных задачах и сохранении итогов. В игровом ходу сначала работает `dnd-master` (`campaign.py show --brief`, `story.py pack`/`npc.py pack`), а `brain.py pack` — только если этого контекста мало.
3. Если **second-brain не найден** — это нормально: работай в fallback-режиме (`dnd-master` + `state/` + файлы проекта), шаги с `brain/` и `brain.py` пропускай.
4. **Не копируй** чужие `SKILL.md`, плагины и команды в `dnd-master` и не пересказывай их содержимое в ядре — только ссылки и вызовы.
5. Канон игры — `state/campaign.json` и корневые документы проекта; `brain/` — знания о проекте, а `brain/sessions/auto/` — черновик автожурнала, не канон.

## 1. Карта пачки

| Компонент | Где обычно лежит | Роль | Обязателен? | Если отсутствует |
|---|---|---|---|---|
| **`dnd-master`** | `.opencode/skills/dnd-master/` (или другой skill-каталог рантайма) | Ядро: сюжет, НПС, сцены, бой, мир, состояние, шаблоны и скрипты | Да | — |
| **`second-brain` (навык)** | `.opencode/skills/second-brain/SKILL.md` (или `~/.config/opencode/skills/`, `.claude/skills/`) | Протокол работы с файловой базой знаний `brain/`: `pack/brief/search`, запись итогов, `lint` | Нет | Работать без `brain/`; сессионные выводы — в `state/`/документах проекта |
| **`brain/brain.py`** | `brain/brain.py`, `brain/STATE.md`, `brain/INDEX.md`, `brain/sessions/`, `brain/areas/`, `brain/DECISIONS.md` | Исполняемая часть второго мозга | Нет (но без него не работает навык/плагин) | Пропустить шаги с `brain.py`; в `state-memory.md` есть fallback |
| **Плагин `second-brain`** | `.opencode/plugins/second-brain/` | Автожурнал: после ответа пишет последний запрос и текст в `brain/sessions/auto/YYYY-MM-DD.md`; секреты режет | Нет | Вести журнал вручную; автожурнал не нужен |
| **Команды D&D** | `.opencode/commands/dnd-*.md` | Обёртки: `/dnd-start`, `/dnd-turn`, `/dnd-chapter`, `/dnd-combat`, `/dnd-state`, `/dnd-save` | Нет | Вызывать команды навыка напрямую по `SKILL.md` |
| **Команды второго мозга** | `.opencode/commands/brain*.md` | `/brain`, `/brain-save`, `/brain-search` — обёртки вокруг `brain.py` | Нет | Вызывать `brain.py` напрямую |
| **Алиасы старых навыков** | `.opencode/skills/{dnd-campaign,dnd-gm,isekai-campaign,dialogue-quality,living-prose,intimate-scenes}/SKILL.md` | Указатели на `dnd-master` для старых ссылок | Нет | Загружать только `dnd-master`; алиасы не нужны |
| **`AGENTS.md`** | корень проекта | Постоянные правила для моделей/рантайма; связывает `dnd-master`, `second-brain`, команды и путь к `state/` | Желателен | Взять `AGENTS.example.md` или блок из §5 |
| **Слой `state/`** | `state/campaign.py`, `state/story.py`, `state/scene_check.py`, `campaign.json` | Учёт кампании, сюжетный индекс, проверка сцены | Для игры — да; в шаблоне репо есть | Установить/скопировать из репозитория; без него скрипты состояния не работают |

**Не входят в пачку:** общие плагины и навыки среды (например, Postman или другие API-инструменты). `ecosystem.py` их не перечисляет и не подключает.

## 2. Команда подключения

```bash
py -3 .opencode/skills/dnd-master/scripts/ecosystem.py handshake --root .
py -3 .opencode/skills/dnd-master/scripts/ecosystem.py doctor --root .
py -3 .opencode/skills/dnd-master/scripts/ecosystem.py handshake --root . --json
```

- **`handshake`** (алиас `connect`) — короткая инструкция для модели: что найдено, какие пути и команды использовать, что делать при отсутствии. Её удобно вставить в начало работы другой модели или вызвать перед проектной задачей.
- **`doctor`** — полная карта: ядро, `second-brain`, плагин, команды, алиасы, `AGENTS.md`, слой `state/`, рекомендации. Код возврата `1`, если неполное ядро `dnd-master`, иначе `0`.
- **`--json`** — тот же отчёт в JSON (плюс поле `handshake` у `handshake`).
- Скрипт **только читает** файлы и ничего не устанавливает и не копирует; работает на стандартном Python 3 без зависимостей.
- `--root` можно указать на любой проект, даже если сам навык лежит в другом месте: ядро проверяется по фактическому пути скрипта, а смежные компоненты ищутся в `--root`.

## 3. Контракт со `second-brain`

### 3.1 Что делает каждая сторона

- **`dnd-master`** отвечает за игру: сцены, НПС, правила, состояние кампании, сюжетный индекс, развитие мира.
- **`second-brain`** отвечает за знания о проекте: архитектурные решения, исследования, дизайн навыка, книгу, долгие заметки, историю разработки. Его навык описывает `pack/brief/search`, запись в `sessions/`, `STATE.md`, `areas/`, `DECISIONS.md` и `lint`.
- Они **не заменяют друг друга**: `state/campaign.json` — источник чисел и текущего состояния игры; `brain/STATE.md` — фокус разработки и знания; `state/story.db` — быстрый сюжетный индекс; `brain/INDEX.md` — карта базы знаний.

### 3.2 Когда что вызывать

| Ситуация | Сначала | Потом / при необходимости |
|---|---|---|
| Обычный игровой ход | `campaign.py show --brief` + `story.py pack` / `npc.py pack` | `brain.py pack` — только если не хватило правил/контекста проекта |
| Подготовка главы/акта | `campaign.py show --brief`, `chapter show`, `plot-bible` | `brain.py search/pack` по прошлым решениям, если глава опирается на старые договорённости |
| Проектная/научная задача (дизайн навыка, исследование, книга, аудит) | `brain.py pack "<задача>"` (или `brief`, если задача не сформулирована) | `brain.py search`, чтение 1–3 файлов; `brain.py lint` после записи |
| Конец сессии | state → корневые документы (`state/campaign.py`, `story.py`/`npc.py`, `world.py`, хроника) | `brain/sessions/auto/` просмотреть как черновик → `brain/sessions/YYYY-MM-DD.md`; `brain/STATE.md`; устойчивые факты в `areas/`; решения в `DECISIONS.md`; `brain.py lint` |
| Долгая сессия/контекст раздувается | Сохранить итоги в state/story/досье | При необходимости `brain.py pack` для проектного контекста; не тащить весь `brain/` |

### 3.3 Если `second-brain` найден частично

- **Есть навык, нет `brain.py`:** прочитай навык, но команды `brain.py` не выполняются; веди записи в доступные Markdown-файлы `brain/` вручную либо попроси владельца восстановить `brain.py`.
- **Есть `brain.py`, нет навыка:** запусти `py -3 brain/brain.py --help` и `brief`, но не выдумывай правила второго мозга; считай это ограниченным режимом.
- **Есть только плагин:** без `brain/brain.py` он молчит; ничего не делать.
- **Ничего нет:** fallback; `dnd-master` продолжает работать, `state-memory.md` не требует `brain/`.

### 3.4 Автожурнал

Плагин `.opencode/plugins/second-brain` — необязательный ускоритель. Он пишет **черновик** (последний запрос и последний текст ассистента, без tool calls) в `brain/sessions/auto/YYYY-MM-DD.md`; проверять его и переносить выводы в ручной журнал. Не считать `sessions/auto/` источником истины и не заменять им `state/`/`story`.

## 4. Команды, плагин, алиасы, AGENTS.md

- **Команды D&D** (`.opencode/commands/dnd-*.md`) — опциональные обёртки для OpenCode: `dnd-start` (контракт и опрос), `dnd-turn` (ход), `dnd-chapter` (глава), `dnd-combat` (бой), `dnd-state` (состояние), `dnd-save` (сохранение + второй мозг). Если команды есть — использовать их как ярлык; если нет или другая модель не поддерживает слэш-команды — идти по `SKILL.md` и `references/`.
- **Команды второго мозга** (`brain`, `brain-save`, `brain-search`) — обёртки вокруг `brain.py`; использовать, если установлены, иначе вызывать `brain.py` напрямую.
- **Плагин `second-brain`** — автожурнал; проверять наличие `.opencode/plugins/second-brain`, но не требовать его для игры.
- **Алиасы старых навыков** (`dnd-campaign`, `dnd-gm`, `isekai-campaign`, `dialogue-quality`, `living-prose`, `intimate-scenes`) — только указатели на `dnd-master`. Если они есть, не загружать их как отдельные правила; `doctor` проверяет, что они действительно ссылаются на `dnd-master`.
- **`AGENTS.md`** — постоянный контракт рантайма. Если в проекте его нет, `handshake`/`doctor` подскажут; можно взять `AGENTS.example.md` из репозитория или блок из §5. Если `AGENTS.md` не упоминает `dnd-master`/`second-brain`, модель всё равно должна опираться на handshake и `SKILL.md`.

## 5. Блок для `AGENTS.md` (для другого проекта/модели)

```markdown
## D&D-пачка
- Игра: навык `dnd-master` (`.opencode/skills/dnd-master/SKILL.md`) — сюжет, НПС, сцены, бой, мир, состояние.
- Смежные навыки опциональны. Проверка: `py -3 .opencode/skills/dnd-master/scripts/ecosystem.py handshake --root .`.
- Если найден `second-brain` (`brain/brain.py`): проектные/научные задачи и сохранение — по его навыку; в игровом ходу контекст — `campaign.py show --brief` + `story.py`/`npc.py pack`; в конце сессии — state → корневые документы → `brain/sessions/`, `brain/STATE.md`, `areas/`, `DECISIONS.md` → `brain.py lint`.
- Если `second-brain` нет: шаги с `brain/` пропускать; работать через `state/` и документы проекта.
- Смежные навыки не копировать в `dnd-master`; канон игры — `state/campaign.json` и файлы проекта.
```

## 6. Другая модель или другой рантайм

1. Прочитай `SKILL.md` (или загрузи его как skill, если рантайм это умеет), затем выполни `ecosystem.py handshake --root .` — это даст фактическую карту установленных рядом компонентов.
2. Если рантайм поддерживает навыки — загрузи `second-brain` по найденной ссылке; если нет — просто прочитай его `SKILL.md` как обычный файл (не копируя в `dnd-master`) и следуй командам.
3. Если нет shell/Python — используй `references/ecosystem.md` как чек-лист: проверь наличие `.opencode/skills/second-brain/SKILL.md`, `brain/brain.py`, `.opencode/commands/dnd-*.md`, `.opencode/plugins/second-brain`, `AGENTS.md`, `state/campaign.py`; вызовы `brain.py` заменяй ручным чтением/записью файлов `brain/` по протоколу second-brain.
4. Если навык установлен в другом рантайме (например, `.claude/skills/` или `~/.config/opencode/skills/`), `ecosystem.py` найдёт его в стандартных каталогах; для нестандартного пути положи/скопируй только `dnd-master` в поддерживаемый каталог и передай `--root` проекта.
5. Никакие данные из `second-brain`, команды или плагин не «вшиваются» в `dnd-master`; при обновлении `dnd-master` смежные компоненты не перезаписываются.

## 7. Проверка и источники

- Проверено на рабочей пачке: `dnd-master` + `second-brain` (навык, `brain/brain.py`, плагин автожурнала) + 6 команд `/dnd-*` + 3 команды `/brain*` + 6 алиасов + `AGENTS.md`.
- Проверено на публичном репозитории без `second-brain`: handshake показывает fallback и не падает.
- Внутри навыка: `scripts/ecosystem.py`, `references/state-memory.md`, `SKILL.md`, `AGENTS.example.md`, `README.md`.
- Внешние интерфейсы, на которые ссылается протокол (не копируются): `.opencode/skills/second-brain/SKILL.md`, `brain/brain.py --help`, `.opencode/plugins/second-brain/`, `.opencode/commands/dnd-*.md`, `.opencode/commands/brain*.md`, `brain/playbooks/work.md`.
