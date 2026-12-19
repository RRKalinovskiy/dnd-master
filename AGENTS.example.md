# AGENTS.md — пример подключения навыка dnd-master

- Рабочий язык — русский.
- Перед каждым ходом и перед сценой загружай навык `dnd-master` (`.opencode/skills/dnd-master/SKILL.md`).
- Вес сцены — до первой реплики (`references/scene-weight.md`): обычный ход 120–350 слов (1–4 реплики, один микро-сдвиг и выбор), важный бит 350–700, ключевая сцена 700–1500 (босс, любовь/близость, смерть, великое откровение, финал; 1–2 на главу/сессию). Сомневаешься — бери меньший вес; игрок сам развернул сцену — поддержи, просит короче — сожми.
- Смежные навыки опциональны и не копируются в `dnd-master`: `py -3 .opencode/skills/dnd-master/scripts/ecosystem.py handshake --root .` (алиас `connect`; `doctor` — полная диагностика) находит `second-brain`, команды `/dnd-*` и `/brain*`, плагин автожурнала и алиасы. Если найден `second-brain` (`brain/brain.py`) — проектные/научные задачи и сохранение вести по его навыку; в игровом ходу контекст — `state/`/`story.py`, `brain.py pack` — только если мало; если `second-brain` нет — шаги с `brain/` пропускать. Подробности — `references/ecosystem.md`.
- Состояние кампании: `state/campaign.json` (`DND_STATE`), досье НПС: `campaign/` (`CAMPAIGN_DIR`).
- Перед сценой: `py -3 state/campaign.py show --brief` (полный `show` — на границе главы/сохранении); при необходимости `py -3 .opencode/skills/dnd-master/scripts/npc.py pack <id...> --scene "..."` — лучше одним вызовом оболочки через `;`.
- После сцены: 1–3 короткие записи в досье/главу; числа — только через `campaign.py` (день, деньги, опыт, отношения, репутация, события).
- Если в сцене были соперник/сватовство, маска чувств, живой слой или новая среда — обновить `npc.py tempt/mask/growth/life`.
- Развитие мира (стройки, дела, обучение героя, ученики, решения) — `py -3 .opencode/skills/dnd-master/scripts/world.py brief | show [id] | check`; треки только по решению игрока, авто по дням кампании, ворота — `resolve`, эффект — факт мира; не завязывать на сюжет и не менять `campaign.json`.
- Перед актом/сезоном: библия сюжета по `templates/plot-bible.md` (включая арку героя и откровения с тремя следами); одну схему каркаса взять из `references/story-schemes.md`; жанр и его двигатель — `references/genre-atlas.md` (один основной жанр + 1–2 приправы); проверка — `py -3 .opencode/skills/dnd-master/scripts/plot_check.py --file "<путь>"`. Для тёмного тона или хоррора — согласие стола и `references/dark-fantasy.md`.
- Ключевая сцена: определить вес (`references/scene-weight.md`), заполнить `state/drafts/scene_card.md` (включая вес, эмоциональный подстрочник и живой слой НПС), сохранить текст в `state/drafts/scene.md`, прогнать `py -3 state/scene_check.py --file state/drafts/scene.md --mode dialogue` (обычный ход — `--mode short`). Глубина и эмоции — `references/dialogue-depth.md`; ворота — `references/quality-gates.md`.
- Проверка состояния: `py -3 .opencode/skills/dnd-master/scripts/npc.py lint`, `py -3 state/campaign.py validate` и `py -3 .opencode/skills/dnd-master/scripts/world.py check`.
- Решения — за игроком: 2–4 варианта с ценой и «свой вариант»; футер — `Сроки` и `Деньги`.
- Мастер не раскрывает игроку тайны из мастерских файлов; броски открытые, без подкруток.
- После финала главы — пауза и предупреждение; следующую главу запускать по слову игрока.
