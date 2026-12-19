# Черновик импорта НПС

> Часть `dnd-master`. Используется с `.opencode/skills/dnd-master/scripts/npc.py import`.

Формат: блок начинается с `### id | Имя | тир | кто`.
Тир — `A`, `B` или `C`. Кто — `npc` или `companion`.
Списки разделяются `;` (у якорей можно `|`).

Правило: писать только наблюдаемое — что сказал, что сделал, что о нём известно.
Мотивы не выдумывать: если не следует из поступков, это портрет со состоянием `не проверено`.

### gorm | Горм Пепел | A | npc
role: соляной пристав, знает всех в городе
voice: медленно, любит уточнять
never: не отвечает на вопросы о Гильдии; не угрожает вслух
anchors: Всё в порядке. Пока. | Я записываю.
wants: выслужиться перед Гильдией
secrets: берёт взятки с контрабандистов
fears: потерять место и угодить под суд Гильдии
knows: кто платит у ворот; где хранится журнал пристава
not_knows: что Тесса собирается уехать
calls: Арен=караванщик
attitude: Арен=+1: заплатил за пропуск
trigger: упомянули Герцога => уходит по делам
episode: s1: остановил их у ворот и отпустил за монету
portrait: держит слово = не проверено

### tessa | Тесса | B | companion
role: служанка в «Соли»
voice: тихо, короткими фразами
never: не смотрит в глаза
anchors: Я только принесла. | Не здесь.
wants: уехать из города
clock: уехать | 1 | 5
now_wants: понять, кто убил её брата
unprompted: приносит воду без просьбы
idle: стоит у стены
cant_stand: когда её торопят
order_conflict: выполнит, но с ценой
romance: интерес | 2 | 1

# Поля
# role, voice, never, tics, calls, anchors, wants, fears, worldview,
# secrets, knows, not_knows, not_saying, trigger, attitude, episode,
# now_wants, cant_stand, order_conflict, clock, unprompted, idle,
# romance (стадия | тяга | доверие), attraction_profile, criteria,
# will_not_forgive, promise (текст = статус);
# portrait (утверждение = состояние) — общий портрет НПС, не romance.
# mask, temptation, growth, life — не в тексте черновика; ставятся командами mask / tempt / growth / life.
