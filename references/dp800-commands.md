# DP800 — справочник SCPI-команд (Rigol DP800)

Источник: `dp800-programming.txt` = DP800 Programming Guide (PGH03108-1110, ПО 00.01.14), глава 2 «Command System» + IEEE 488.2.
Колонка «Стр.» — номер маркера `===== PAGE n/218 =====` (он же номер страницы в PDF-вьюере). Печатная страница главы 2 = n − 24 (n=33 → 2-9).
Прибор: `RIGOL TECHNOLOGIES,DP832,DP8C204905416,00.01.22` (обновлён с 00.01.14), опции `DP8-ACCURACY,DP8-ANALYZER,DP8-MONITOR,DP8-LAN,DP8-RS232,DP8-TRIGGER` (то есть DP832 с high-resolution → ведёт себя как DP832A: шаг 1 мВ / 1 мА). Справочник составлен по Programming Guide для ПО 00.01.14: команды, появившиеся в более поздних прошивках, здесь не разобраны (в Release Notes упомянуты клавиатурный самотест и UltraLab).

## Как читать

- `{}` — выбор одного из значений, `[]` — необязательная часть (можно опустить), `|` — альтернатива, `<>` — подставить значение. Сами символы в прибор не отправляются.
- Команды регистронезависимы; в сокращённой форме обязательны все ЗАГЛАВНЫЕ буквы (`:ANALyzer:ANALyze` → `:ANAL:ANAL`).
- `MINimum`/`MAXimum`/`DEFault` — крайние/заводские значения; `UP`/`DOWN` (только для `:VOLTage`/`:CURRent`) — шаг `STEP`.
- Единицы можно дописывать: время `s` (DEF s), напряжение `V`/`mV` (DEF V), ток `A`/`mA` (DEF A), мощность `W`/`mW` (DEF W). Исключение: `:TRIGger:OUT:PERIod` — `s|ms|us`, DEF s.
- Канал: `[:SOURce[<n>]]`/`[<n>]` = 1|2|3, DEF 1; если префикс опущен — действует на **текущий выбранный** канал (`:INSTrument:NSELect`). Вместо `CH1|CH2|CH3` можно писать диапазоны: DP832 → CH1=`P30V`, CH2=`P30V2`, CH3=`P5V` (PG 34).
- Все запросы, возвращающие числа, отдают их с фиксированным форматом (`5.000`, `1.0000`), т.е. строкой, а не «сырым» float.

## :ANALyzer — анализатор записи (опция DP8-ANALYZER)

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :ANALyzer:ANALyze | `:ANALyzer:ANALyze` / — | — | Работает только при открытом валидном файле записи (`.ROF`); результат читать `:ANALyzer:RESult?` | 26 |
| :ANALyzer:CURRTime | `:ANALyzer:CURRTime <value>` / `?` | целое, от START до END; DEF = start time | Только при открытом файле; возвращает целое (с) | 27 |
| :ANALyzer:ENDTime | `{<value>\|MIN\|MAX}` / `? [MIN\|MAX]` | groups ≤ 2048: до groups×period; groups > 2048: до period×2048; DEF = этот максимум | Ограничение 2048 точек на анализ — жёсткое | 28 |
| :ANALyzer:FILE? | — / `:ANALyzer:FILE?` | — | Путь открытого файла (`C:\REC 10:test.ROF`) либо `NULL` | 28 |
| :ANALyzer:MEMory | `{1\|2\|…\|10}` / — | 1–10 | Открыть файл из внутренней памяти (C:); без файла команда недействительна | 29 |
| :ANALyzer:MMEMory | `<dest>` / — | ASCII-путь на D: | Нужен USB-накопитель | 29 |
| :ANALyzer:OBJect | `{V\|C\|P}` / `?` | V (напр.), C (ток), P (мощность); DEF V | — | 30 |
| :ANALyzer:RESult? | — / `?` | — | `Group:85,Median:41.9994V,Mode:0.0000V,Average:…,Variance:…,Range:…,Min:…,Max:…,Mean:…` | 30 |
| :ANALyzer:STARTTime | `{<value>\|MIN\|MAX}` / `?` | целое, от периода записи до END; DEF = период записи | — | 31 |
| :ANALyzer:VALue? | — / `:ANALyzer:VALue? <time>` | целое, время внутри файла | `Volt:1.2817V,Curr:0.0485A,Power:0.0622W` | 31 |

## :APPLy — канал + U + I одной командой

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :APPLy | `:APPLy {CH1\|CH2\|CH3}[,<volt>[,<curr>]]` или `:APPLy [<volt>[,<curr>]]` / `:APPLy? [CH1\|CH2\|CH3[,CURRent\|VOLTage]]` | DP832: CH1/CH2 0–32 В / 0–3.2 А, CH3 0–5.3 В / 0–3.2 А; DEF 00.000 В / 3.000 А (CH1/CH2), 0.000 В / 3.000 А (CH3) | Меняет и текущий канал, и уставки сразу. Один параметр = только напряжение. `:APPLy? CH1` → `CH1:30V/3A,5.000,1.0000`; `:APPLy?` → `5.000,1.0000`. Нельзя опустить только канал при наличии `CURRent/VOLTage` | 33 |

## :DELAY — «дёргание» выхода по времени (delayer)

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :DELAY:CYCLEs | `{N\|I}[,<value>]` / `?` | N = конечное, I = бесконечно; 1–99999; DEF N,1 | Всего групп = GROUPs × CYCLEs | 36 |
| :DELAY:ENDState | `{ON\|OFF\|LAST}` / `?` | DEF OFF | Состояние выхода после останова (по концу групп или по STOP) | 37 |
| :DELAY:GROUPs | `<value>` / `?` | 1–2048; DEF 1 | — | 38 |
| :DELAY:PARAmeter | `<secnum>,{ON\|OFF},<time>` / `:DELAY:PARAmeter? <firnum>[,<timercount>]` | secnum 0–2047; time 1–99999 с, DEF 1 с; состояние DEF: OFF для чётных групп, ON для нечётных | Ответ — блок `#9NNNNNNNNN` с данными `номер,состояние,время;…` (нужно разбирать заголовок блока!) | 39 |
| :DELAY[:STATe] | `{ON\|OFF}` / `?` | DEF OFF | Включение **меняет состояние выхода**. Параметры нельзя менять при ON. Взаимоисключима с `:TIMEr[:STATe]` | 40 |
| :DELAY:STATe:GEN | `{01P\|10P}` / `?` | DEF 01P | Автогенерация состояний: 01P = Off/On/Off…, 10P = On/Off/On… | 40 |
| :DELAY:STOP | `{NONE\|<V\|>V\|<C\|>C\|<P\|>P}[,<value>\|MIN\|MAX]` / `?` | value 0…max канала; DEF NONE / 0 | Останов досрочно по U/I/P; состояние после — по ENDState | 41 |
| :DELAY:TIME:GEN | `{FIX\|INC\|DEC}[,<value0>[,<value1>]]` / `?` | FIX: on/off delay 1–99999 с; INC/DEC: база 1…(99999−groups×step), шаг 1…(99999−база)/groups; DEF FIX,1,1 | Ответ `INC,2,5` | 42 |

## :DISPlay — экран

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :DISPlay:MODE | `{NORMal\|WAVE\|DIAL\|CLAS}` / `?` | DEF NORMal | `CLAS` только у DP832A/DP831A; у DP832 — 3 режима. Ответ: NORMAL/WAVE/DIAL/CLASSIC | 43 |
| :DISPlay[:WINDow][:STATe] | `{OFF\|ON}` / `?` | DEF ON | OFF действует только в remote; при возврате в local экран включается сам | 44 |
| :DISPlay[:WINDow]:TEXT:CLEar | `:DISPlay[:WINDow]:TEXT:CLEar` / — | — | — | 44 |
| :DISPlay[:WINDow]:TEXT[:DATA] | `"<строка>"[,<X>[,<Y>]]` / `?` | строка ≤ 45 символов (иначе команда игнорируется); X 0–320 (факт. 2–315), Y 0–240 (факт. ≤230); DEF (5,110) | Текст не переносится — обрезается по строке экрана | 45 |

## IEEE 488.2 Common Commands

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| *CLS | `*CLS` / — | — | Очищает event-регистры (не enable!). `*RST` и device clear регистры **не** чистят | 46 |
| *ESE | `*ESE <enable value>` / `*ESE?` | десятичная сумма весов бит (напр. 20 = QYE+EXE) | 0 очищает enable-регистр стандартных событий | 47 |
| *ESR? | — / `*ESR?` | — | Чтение очищает регистр; биты: 0 OPC, 2 QYE, 3 DDE, 4 EXE, 5 CME, 7 PON | 48 |
| *IDN? | — / `*IDN?` | — | 4 поля через запятую: производитель, модель, серийник, версия платы | 48 |
| *OPC / *OPC? | `*OPC` / `*OPC?` | — | `*OPC?` возвращает `1` в output-буфер по завершении очереди — штатный способ синхронизации | 49 |
| *OPT? | — / `*OPT?` | — | Список установленных опций через запятую; неустановленная = `0` | 49 |
| *PSC | `{0\|1}` / `?` | DEF 0 | 1 = при следующем включении очищать enable-регистры STB и ESE | 50 |
| *RCL | `{1\|2\|…\|10}` / — | 1–10 | Только если в ячейке есть файл состояния (`RIGOLn.RSF`) | 50 |
| *RST | `*RST` / — | — | Заводские установки (Appendix B) + очистка очереди ошибок | 51 |
| *SAV | `{1\|2\|…\|10}` / — | 1–10 | Имя по умолчанию `RIGOLn.RSF`; **заблокированную** ячейку не перезаписывает | 51 |
| *SRE | `*SRE <enable value>` / `*SRE?` | сумма весов бит STB (напр. 24 = QUES+MAV) | 0 очищает enable-регистр STB | 52 |
| *STB? | — / `*STB?` | — | Читает summary STB **без** очистки | 52 |
| *TRG | `*TRG` / — | — | Только при `:TRIGger[:SEQuence]:SOURce BUS`; срабатывает после `:INITiate`, с задержкой `:TRIGger[:SEQuence]:DELay` | 53 |
| *TST? | — / `*TST?` | — | `TopBoard:PASS,BottomBoard:PASS,Fan:PASS` | 53 |
| *WAI | `*WAI` / — | — | Блокирует выполнение следующих команд до завершения текущих операций | 53 |

## :INITiate

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :INITiate | `:INITiate[:IMMediate]` / — | — | IMM: триггер сразу; BUS: только инициализация, дальше `*TRG` | 54 |

## :INSTrument — выбор канала и связывание триггера

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :INSTrument:COUPle[:TRIGger] | `{ALL\|NONE\|<list>}` / `?` | список ≥ 2 каналов: `CH1,CH2`, `CH1,CH3`, `CH2,CH3`, `CH1,CH2,CH3` | Связанные каналы срабатывают одновременно, но **выходы должны быть включены** | 55 |
| :INSTrument:NSELect | `{1\|2\|3}` / `?` | DEF 1 | Только multi-channel; 1/2/3 = CH1/CH2/CH3. Запрос → `1\|2\|3` | 56 |
| :INSTrument[:SELEct] / [:SELect] | `{CH1\|CH2\|CH3}` / `?` | DEF CH1 | Синонимы NSELect; запрос → `CH1:30V/3A` (у DP832) | 56 |

## :LIC — установка опций (только DP832/DP831/DP821/DP811)

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :LIC:SET | `:LIC:SET <license>` | 28 символов, только A–Z и 0–9 | Лицензия уникальна для прибора (ключ + серийник + идентификационный код на сайте Rigol) | 57 |

## :MEASure — измерение на клеммах

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :MEASure:ALL[:DC]? | — / `:MEASure:ALL[:DC]? [CH1\|CH2\|CH3]` | — | `2.0000,0.0500,0.100` = U,I,P. Без канала — текущий канал | 58 |
| :MEASure:CURRent[:DC]? | — / `? [CH1\|CH2\|CH3]` | — | `0.0500` | 59 |
| :MEASure:POWEr[:DC]? | — / `? [CH1\|CH2\|CH3]` | — | `0.100` | 59 |
| :MEASure[:VOLTage][:DC]? | — / `:MEASure? [CH1\|CH2\|CH3]` | — | `2.0000`; допустимы 4 формы: `:MEAS?`, `:MEAS:DC?`, `:MEAS:VOLT?`, `:MEAS:VOLT:DC?` | 60 |

## :MEMory — файлы во внутренней памяти (C:)

Типы файлов: RSF (состояние), ROF (запись рекордера), RTF (таймер), RDF (задержка). По 10 ячеек каждого типа.

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :MEMory[:STATe]:DELete | `{RSF\|ROF\|RTF\|RDF},{1\|…\|10}` / — | — | Нельзя удалить заблокированный файл | 61 |
| :MEMory[:STATe]:LOAD | `{RSF\|RTF\|RDF},{1\|…\|10}` / — | — | ROF не загружается этой командой | 62 |
| :MEMory[:STATe]:LOCK | `{RSF\|ROF\|RTF\|RDF},{1\|…\|10},{ON\|OFF}` / `? {тип},{ячейка}` | DEF OFF | Заблокированный файл нельзя сохранить/удалить, но можно читать; запрос → `YES`/`NO` (нет файла → `NO`) | 62 |
| :MEMory[:STATe]:STORe | `{RSF\|RTF\|RDF},{1\|…\|10}` / — | — | Перезаписывает ячейку (кроме заблокированной). ROF пишется рекордером сам | 63 |
| :MEMory[:STATe]:VALid? | — / `? {RSF\|ROF\|RTF\|RDF},{1\|…\|10}` | — | `YES`/`NO` — проверять перед LOAD/DELETE/LOCK | 63 |

## :MMEMory — внешняя память (USB, D:)

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :MMEMory:CATalog? | — / `?` | — | Список файлов и папок через запятую (`RIGOL0.BMP,cc.RSF,RIGOL`) | 64 |
| :MMEMory:CDIRectory | `<directory_name>` / `?` | существующий каталог на D: | Задаёт «текущий» каталог для DELete/LOAD/STORe; несуществующий → `Invalid directory` | 65 |
| :MMEMory:DELete | `<file_name>` | имя с расширением (`STA.RSF`) или пустая папка | Только в текущем каталоге | 66 |
| :MMEMory:DISK? | — / `?` | — | `D:\` | 66 |
| :MMEMory:LOAD | `<file_name>` | RSF/RTF/RDF | ROF не читается | 67 |
| :MMEMory:MDIRectory | `<dir_name>` | ≤ 9 символов | Одноимённая папка → ошибка | 67 |
| :MMEMory:STORe | `<file_name>` | ≤ 17 символов, тип RSF/RTF/RDF | Существующий файл **не** перезаписывает — команда игнорируется | 68 |

## :MONItor — сторож по U/I/P (опция DP8-MONITOR)

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :MONItor:CURRent:CONDition | `{<C\|>C\|NONE},{AND\|OR\|NONE}` / `?` | DEF NONE | Логика комбинируется с условиями по U и P | 70 |
| :MONItor:CURRent[:VALue] | `{<value>\|MIN\|MAX}` / `? [MIN\|MAX]` | 0…max тока канала; DEF 0.5 × номинал | — | 71 |
| :MONItor:POWER:CONDition | `{<P\|>P\|NONE}` / `?` | DEF NONE | — | 71 |
| :MONItor:POWER[:VALue] | `{<value>\|MIN\|MAX}` / `?` | 0…max мощности; DEF 0.25 × номинал | — | 72 |
| :MONItor[:STATe] | `{ON\|OFF}` / `?` | DEF OFF | При срабатывании: выход OFF / сообщение / бипер — по `:MONItor:STOPway` | 72 |
| :MONItor:STOPway | `{OUTOFF\|WARN\|BEEPER},{ON\|OFF}` / `?` | DEF ON | Можно включить несколько; запрос → `OutputOff:ON,Warn:ON,Beep:ON` | 73 |
| :MONItor:VOLTage:CONDition | `{<V\|>V\|NONE},{AND\|OR\|NONE}` / `?` | DEF NONE | — | 74 |
| :MONItor:VOLTage[:VALue] | `{<value>\|MIN\|MAX}` / `?` | 0…max напряжения; DEF 0.5 × номинал | — | 75 |

## :OUTPut — выход, защиты, sense, track

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :OUTPut:CVCC? / :OUTPut:MODE? | — / `? [CH1\|CH2\|CH3]` | — | `CV`, `CC` или `UR` (нерегулируемый, между CV и CC) | 77 |
| :OUTPut:OCP:ALAR? / :OUTPut:OCP:QUES? | — / `? [CH1\|CH2\|CH3]` | — | `YES`/`NO`: сработала ли OCP. Синонимы | 78 |
| :OUTPut:OCP:CLEAR | `:OUTPut:OCP:CLEAR [CH1\|CH2\|CH3]` / — | — | Снимает только **флаг**; выход остаётся выключенным. Сначала убрать причину (снизить ток / поднять OCP), иначе команда бесполезна | 79 |
| :OUTPut:OCP[:STATe] | `[CH1\|CH2\|CH3,]{ON\|OFF}` / `? [CH1\|CH2\|CH3]` | DEF OFF | При ON выход выключается сам, когда I > OCP | 80 |
| :OUTPut:OCP:VALue | `[CH1\|CH2\|CH3,]{<value>\|MIN\|MAX}` / `? {CH1\|CH2\|CH3}[,MIN\|MAX]` или `? [MIN\|MAX]` | DP832: 1 мВ…33 В / 1 мА…3.3 А (CH1/CH2), 1 мВ…5.5 В / 1 мА…3.3 А (CH3); DEF 33.000 В / 3.300 А, CH3 5.500 В / 3.300 А | Таблица 2-2 (PG 76) | 81 |
| :OUTPut:OVP:ALAR? / :OUTPut:OVP:QUES? | — / `? [CH1\|CH2\|CH3]` | — | `YES`/`NO` | 82 |
| :OUTPut:OVP:CLEAR | `:OUTPut:OVP:CLEAR [CH1\|CH2\|CH3]` / — | — | Снимает только флаг (аналог OCP) | 83 |
| :OUTPut:OVP[:STATe] | `[CH1\|CH2\|CH3,]{ON\|OFF}` / `? [CH1\|CH2\|CH3]` | DEF OFF | При ON выход выключается сам, когда U > OVP | 84 |
| :OUTPut:OVP:VALue | `[CH1\|CH2\|CH3,]{<value>\|MIN\|MAX}` / `? …` | см. OCP (диапазоны те же) | — | 85 |
| :OUTPut:RANGe | `{P20V\|P40V\|LOW\|HIGH}` / `?` | DEF P20V | **Только DP811**; у DP832 нет диапазонов | 86 |
| :OUTPut:SENSe | `[CH1\|CH2\|CH3,]{ON\|OFF}` / `? [CH1\|CH2\|CH3]` | DEF OFF | **Только DP821 CH2 и DP811**; у DP832 на всех каналах запрос вернёт `NONE` | 87 |
| :OUTPut[:STATe] | `[CH1\|CH2\|CH3,]{ON\|OFF}` / `? [CH1\|CH2\|CH3]` | DEF OFF | Без канала — текущий канал | 87 |
| :OUTPut:TIMEr | `{P8V\|P30V\|N30V},<secnum>,<volt>,<curr>,<time>` / `? {…}` | secnum 0–2047; volt в диапазоне канала (DEF 1 В); curr (DEF 1 А); time 1–99999 с (DEF 1 с) | Запрос отдаёт только первые 5 групп (`0,…,4`) строкой `номер,U,I,t;…`. Для DP832 подставлять `P30V`/`P30V2`/`P5V` | 88 |
| :OUTPut:TIMEr:STATe | `{P8V\|P30V\|N30V},{ON\|OFF}` / `? {…}` | DEF OFF | Таймер работает только при включённом выходе канала; параметры при ON не меняются | 89 |
| :OUTPut:TRACk | `[CH1\|CH2\|CH3,]{ON\|OFF}` / `? [CH1\|CH2\|CH3]` | DEF OFF | DP832: только CH1 и CH2; трекинг — **только уставка напряжения**, реальный выход не трогает; не поддерживающий канал → `NONE` | 90 |

## :PRESet — заводские/пользовательские наборы

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :PRESet[:APPLy] | `:PRESet[:APPLy]` / — | — | = нажатие Preset: recall DEFAULT или USERn по `:PRESet:KEY` | 92 |
| :PRESet:KEY | `{DEFAULT\|USER1\|USER2\|USER3\|USER4}` / `?` | DEF DEFAULT | Определяет, что вообще будет делать Preset | 93 |
| :PRESet:USER[<n>]:SET:CURRent | `{<current>\|MIN\|MAX}` / `? [MIN\|MAX]` | диапазон тока канала; DEF по табл. 2-3 (USER1: 1.000 А для CH1/CH2, 1.000 А CH3) | `<n>`=1…4, без `<n>` — текущий набор; канал — текущий | 94 |
| :PRESet:USER[<n>]:SET:DEFault | `:PRESet:USER[<n>]:SET:DEFault` / — | — | Сброс набора; OVP/OCP при этом = максимум канала | 95 |
| :PRESet:USER[<n>]:SET:OCP | `{ON\|OFF}[,<current>\|MIN\|MAX]` / `? [MIN\|MAX]` | DEF OFF + заводское значение OCP | Запрос → `ON,1.5000` | 96 |
| :PRESet:USER[<n>]:SET:OTP | `{ON\|OFF}` / `?` | DEF ON | OTP — общий для прибора, но хранится в наборе | 97 |
| :PRESet:USER[<n>]:SET:OVP | `{ON\|OFF}[,<voltage>\|MIN\|MAX]` / `?` | DEF OFF + заводское OVP | — | 98 |
| :PRESet:USER[<n>]:SET:SURE | `:PRESet:USER[<n>]:SET:SURE` / — | — | Фиксирует набор: U, I, OVP/OCP (значения и состояния), track, OTP | 99 |
| :PRESet:USER[<n>]:SET:TRACk | `{ON\|OFF}` / `?` | DEF OFF | Только CH1/CH2 у DP832 | 99 |
| :PRESet:USER[<n>]:SET:VOLTage | `{<voltage>\|MIN\|MAX}` / `? [MIN\|MAX]` | диапазон напряжения канала; DEF по табл. 2-3 (USER1 CH1/CH2 3.300 В, CH3 1.500 В) | — | 100 |

## :RECAll — recall состояния

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :RECAll:LOCal | `{1\|2\|…\|10}` / — | 1–10 | Внутренняя память; синонимы `*RCL`, `:MEMory[:STATe]:LOAD` | 101 |
| :RECAll:EXTErnal | `<file_name>` | имя **без** `.RSF` | Корень внешней памяти (D:) | 101 |

## :RECorder — фоновый рекордер

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :RECorder:DESTination? | — / `?` | — | Текущий путь записи, напр. `C:\REC 10:RIGOL.ROF` | 102 |
| :RECorder:MEMory | `{1\|2\|…\|10},<filename>` | DEF 10, `RIGOL.ROF`; имя ≤ 9 символов, `.ROF` можно опустить | Задавать **до** включения рекордера | 103 |
| :RECorder:MMEMory | `<dest>` | путь на D:, суффикс `.ROF` обязателен | Нужен USB-накопитель | 104 |
| :RECorder:PERIod | `<value>` / `?` | 1–99999 с; DEF 1 с | При включённом рекордере не меняется | 104 |
| :RECorder[:STATe] | `{ON\|OFF}` / `?` | DEF OFF | При OFF файл сохраняется в место назначения. Выключенный канал пишется нулями. Внутр. память ≤ 2048 точек, внешняя ≤ 614400 (UG 68) | 105 |

## :SOURce — уставки, шаг, триггерные значения, защиты

`[:SOURce[<n>]]`/`[<n>]` = 1|2|3, DEF 1; без префикса — текущий канал. Значения — по таблице 2-1 (DP832: CH1/CH2 0–32 В, 0–3.2 А; CH3 0–5.3 В, 0–3.2 А).

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| [:SOURce[<n>]]:CURRent[:LEVel][:IMMediate][:AMPLitude] | `[:SOURce[<n>]]:CURRent {<current>\|MIN\|MAX\|UP\|DOWN}` / `? [{MIN\|MAX}]` | 0–3.2 А (DP832); ответ `1.5000` | `UP/DOWN` — на шаг `STEP` | 107 |
| [:SOURce[<n>]]:CURRent[:LEVel][:IMMediate]:STEP[:INCRement] | `{<numeric value>\|DEFault}` / `? [{DEFault}]` | 0…max тока; DEF у DP832 без hi-res 0.001 А, с DP8-ACCURACY — 0.0001 А (как DP832A) | Только для `UP/DOWN` | 108 |
| [:SOURce[<n>]]:CURRent[:LEVel]:TRIGgered[:AMPLitude] | `{<current>\|MIN\|MAX}` / `?` | 0…max тока; DEF 0.1 А | Срабатывает по `:INITiate` (IMM) или `*TRG` (BUS) | 109 |
| [:SOURce[<n>]]:CURRent:PROTection:CLEar | `…:CLEar` / — | — | Снимает флаг OCP **и включает выход**; при неубранной причине — недействительна | 110 |
| [:SOURce[<n>]]:CURRent:PROTection[:LEVel] | `{<current>\|MIN\|MAX}` / `? [{MIN\|MAX}]` | как `:OUTPut:OCP:VALue` (табл. 2-2) | Синоним по смыслу | 111 |
| [:SOURce[<n>]]:CURRent:PROTection:STATe | `{ON\|OFF}` / `?` | DEF OFF | Синоним `:OUTPut:OCP[:STATe]` | 112 |
| [:SOURce[<n>]]:CURRent:PROTection:TRIPped? | — / `?` | — | `YES`/`NO` | 113 |
| [:SOURce[<n>]]:VOLTage[:LEVel][:IMMediate][:AMPLitude] | `:VOLTage {<voltage>\|MIN\|MAX\|UP\|DOWN}` / `? [{MIN\|MAX}]` | 0–32 В (DP832 CH1/CH2), 0–5.3 В (CH3) | — | 114 |
| [:SOURce[<n>]]:VOLTage[:LEVel][:IMMediate]:STEP[:INCRement] | `{<numeric value>\|DEFault}` / `? [{DEFault}]` | 0…max напряжения; DEF 0.01 В у DP832 без hi-res, 0.001 В с DP8-ACCURACY | — | 115 |
| [:SOURce[<n>]]:VOLTage[:LEVel]:TRIGgered[:AMPLitude] | `{<voltage>\|MIN\|MAX}` / `?` | 0…max; DEF 0 В | — | 116 |
| [:SOURce[<n>]]:VOLTage:PROTection:CLEar | `…:CLEar` / — | — | Снимает флаг OVP **и включает выход** | 117 |
| [:SOURce[<n>]]:VOLTage:PROTection[:LEVel] | `{<voltage>\|MIN\|MAX}` / `?` | как `:OUTPut:OVP:VALue` | — | 118 |
| [:SOURce[<n>]]:VOLTage:PROTection:STATe | `{ON\|OFF}` / `?` | DEF OFF | — | 119 |
| [:SOURce[<n>]]:VOLTage:PROTection:TRIPped? | — / `?` | — | `YES`/`NO` | 120 |
| [:SOURce[<n>]]:VOLTage:RANGe | `{P20V\|P40V\|LOW\|HIGH}` / `?` | `<n>` только 1; DEF P20V | Только DP811 | 121 |

## :STATus — регистры questionable

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :STATus:QUEStionable:CONDition? | — / `?` | — | Только single-channel (DP811). 0 = выход выкл./UR, 1 = CC, 2 = CV, 3 = сбой | 122 |
| :STATus:QUEStionable:ENABle | `<enable value>` / `?` | сумма весов; 0 — очистка | Для multi-channel маска: 16 (Temperature), 2048 (FAN), 8192 (INSTrument summary) | 123 |
| :STATus:QUEStionable[:EVENt]? | — / `?` | — | Чтение очищает; маска бит — табл. 1-1 (PG 19) | 124 |
| :STATus:QUEStionable:INSTrument:ENABle | `<enable value>` / `?` | 2/4/8 = CH1/CH2/CH3 | Только multi-channel; без этого бит 13 (ISUM) не поднимется | 125 |
| :STATus:QUEStionable:INSTrument[:EVENt]? | — / `?` | — | `10` = события на CH1 и CH3 | 126 |
| :STATus:QUEStionable:INSTrument:ISUMmary[<n>]:COND? | — / `? [1\|2\|3]` | 0 = выход выкл, 1 = CC (бит VOLTage), 2 = CV (бит CURRent), 3 = обе нестабильны | «Инвертированная» логика имён бит — легко ошибиться | 126 |
| :STATus:QUEStionable:INSTrument:ISUMmary[<n>]:ENABle | `<enable value>` / `?` | 1 (VOLTage), 2 (CURRent), 4 (OVP), 8 (OCP) | — | 127 |
| :STATus:QUEStionable:INSTrument:ISUMmary[<n>][:EVENt]? | — / `?` | — | Ловит переход CV→CC: возвращает 1 | 128 |

## :STORe — сохранение состояния

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :STORe:LOCal | `{1\|2\|…\|10},<file_name>` | имя ≤ 9 байт, без `.RSF` | Перезаписывает ячейку, если она не заблокирована | 129 |
| :STORe:EXTErnal | `<file_name>` | имя ≤ 17 байт, без `.RSF` | Существующий файл не перезаписывает | 130 |

## :SYSTem

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :SYSTem:BEEPer:IMMediate | `:SYSTem:BEEPer:IMMediate` / — | — | Немедленный звук | 132 |
| :SYSTem:BEEPer[:STATe] | `{ON\|OFF}` / `?` | DEF ON | Бипер при ошибках панели и remote | 132 |
| :SYSTem:BRIGhtness | `{<brightness>\|MIN\|MAX}` / `?` | 1–100; DEF 50 | — | 132 |
| :SYSTem:COMMunicate:GPIB:ADDRess | `<gpibaddress>` / `?` | 0–30; DEF 2 | Только через USB-GPIB конвертер | 133 |
| :SYSTem:COMMunicate:LAN:APPLy | `:SYSTem:COMMunicate:LAN:APPLy` / — | — | **Обязательна** после смены LAN-параметров, иначе они не вступят в силу | 133 |
| :SYSTem:COMMunicate:LAN:AUTOip[:STATe] | `{ON\|OFF}` / `?` | DEF ON | Приоритет: DHCP > AutoIP > Manual | 134 |
| :SYSTem:COMMunicate:LAN:DHCP[:STATe] | `{ON\|OFF}` / `?` | DEF ON | — | 135 |
| :SYSTem:COMMunicate:LAN:DNS | `<dns>` / `?` | `nnn.nnn.nnn.nnn`, 1-е поле 1–223 (кроме 127) | Только при Manual IP | 136 |
| :SYSTem:COMMunicate:LAN:GATEway | `<gateway>` / `?` | те же правила | Только при Manual IP | 137 |
| :SYSTem:COMMunicate:LAN:IPADdress | `<ip>` / `?` | те же правила | Только при Manual IP | 138 |
| :SYSTem:COMMunicate:LAN:MAC? | — / `?` | — | `00-2A-A0-AA-E0-56` | 138 |
| :SYSTem:COMMunicate:LAN:MANualip[:STATe] | `{ON\|OFF}` / `?` | DEF ON | Чтобы включить, надо выключить DHCP и AutoIP | 139 |
| :SYSTem:COMMunicate:LAN:SMASK | `<submask>` / `?` | 0–255 в каждом поле | Только при Manual IP | 140 |
| :SYSTem:COMMunicate:RS232:BAUD | `{4800\|7200\|9600\|14400\|19200\|38400\|57600\|115200\|128000}` / `?` | DEF 9600 | — | 140 |
| :SYSTem:COMMunicate:RS232:DATABit | `{5\|6\|7\|8}` / `?` | DEF 8 | — | 141 |
| :SYSTem:COMMunicate:RS232:FLOWCrl | `{ON\|OFF}` / `?` | DEF OFF | RTS/CTS | 141 |
| :SYSTem:COMMunicate:RS232:PARItybit | `{NONE\|ODD\|EVEN}` / `?` | DEF NONE | — | 141 |
| :SYSTem:COMMunicate:RS232:STOPBit | `{1\|2}` / `?` | DEF 1 | — | 142 |
| :SYSTem:CONTrast | `{<value>\|MIN\|MAX}` / `?` | 1–100; DEF 25 | — | 142 |
| :SYSTem:ERRor? | — / `?` | — | Читает **и удаляет** одну запись: `-113,"Undefined header; keyword cannot be found"`. Читать в цикле до `0,"No error"` | 142 |
| :SYSTem:KLOCk | `<key>,{ON\|OFF\|1\|0}` / `? <key>` | ключи: `DISPLAY\|STORAGE\|UTILITY\|HELP\|TIMER\|ADVANCE\|PRESET`, `CH1\|CH2\|CH3`, `M1…M5`, `NUM0…NUM9\|DOT`, `LEFT\|RIGHT\|UP\|DOWN`, `OUTPUT1\|OUTPUT2\|OUTPUT3\|OUTPUTALL`, `KNOB\|OK\|BACK\|DIAL`, `ALL` | Запрос → `1`/`0` | 143 |
| :SYSTem:KLOCk:STATe | `{ON\|OFF}` / `?` | DEF OFF | Remote lock: панель заблокирована (кроме кнопок выхода и питания) | 144 |
| :SYSTem:LANGuage:TYPE | `{EN\|CH\|JAP\|KOR\|GER\|POR\|POL\|CHT\|RUS}` / `?` | DEF CH | Ответ — полное слово: `English`, `Russian`… | 144 |
| :SYSTem:LOCal | `:SYSTem:LOCal` / — | — | Выход из remote в local | 145 |
| :SYSTem:LOCK | `{ON\|OFF}` / `?` | DEF OFF | Блокировка панели + переход в remote; Back снимает remote, но не блокировку | 145 |
| :SYSTem:ONOFFSync | `{ON\|OFF}` / `?` | DEF OFF | Вкл/выкл слежение за состоянием выходов (для track-каналов DP832/DP831) | 146 |
| :SYSTem:OTP | `{ON\|OFF}` / `?` | DEF ON | При перегреве выход выключается сам | 146 |
| :SYSTem:POWEron | `{DEFault\|LAST}` / `?` | DEF DEFault | LAST = состояние на момент выключения **без** состояний выходов | 147 |
| :SYSTem:REMote | `:SYSTem:REMote` / — | — | Вход в remote | 147 |
| :SYSTem:RGBBrightness | `{<RGBbrightness>\|MIN\|MAX}` / `?` | 1–100; DEF 50 | — | 148 |
| :SYSTem:RWLock | `[:STATe] [ON\|OFF]` / — | DEF OFF | Без параметра — включает remote lock | 148 |
| :SYSTem:SAVer | `{ON\|OFF}` / `?` | DEF OFF | Через 25 мин скринсейвер, ещё через 12.5 мин — чёрный экран | 149 |
| :SYSTem:SELF:TEST:BOARD? | — / `? [{TOP\|BOTTOM}]` | — | `PASS`/`FAIL`, без параметра — `PASS,PASS` | 149 |
| :SYSTem:SELF:TEST:FAN? | — / `?` | — | `PASS`/`FAIL` | 150 |
| :SYSTem:SELF:TEST:TEMP? | — / `?` | — | Температура внутри, °C (`23.67`) | 150 |
| :SYSTem:TRACKMode | `{SYNC\|INDE}` / `?` | DEF SYNC | SYNC — включение/выключение track сразу на двух каналах | 150 |
| :SYSTem:VERSion? | — / `?` | — | Версия SCPI `1999.0` | 151 |

## :TIMEr — программный профиль U/I по времени

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :TIMEr:CYCLEs | `{N\|I}[,<value>]` / `?` | 1–99999; DEF N,1 | Всего групп = GROUPs × CYCLEs | 153 |
| :TIMEr:ENDState | `{OFF\|LAST}` / `?` | DEF OFF | Только для конечного числа циклов | 154 |
| :TIMEr:GROUPs | `<value>` / `?` | 1–2048; DEF 1 | — | 155 |
| :TIMEr:PARAmeter | `<secnum>,<volt>,<curr>,<time>` / `? <firnum>[,<timercount>]` | secnum 0–2047; volt — диапазон канала (DEF 1 В, для CH3 DP831 −1 В); curr (DEF 1 А); time 1–99999 с (DEF 1 с) | Ответ — блок `#9NNNNNNNNN` + `номер,U,I,t;…` | 156 |
| :TIMEr[:STATe] | `{ON\|OFF}` / `?` | DEF OFF | Включение меняет выход; параметры при ON не меняются; с `:DELAY[:STATe]` взаимоисключим | 156 |
| :TIMEr:TEMPlet:CONSTruct | `:TIMEr:TEMPlet:CONSTruct` / — | — | Сгенерировать параметры по выбранному шаблону | 157 |
| :TIMEr:TEMPlet:FALLRate | `<value>` / `?` | 0–10; DEF 0 | Показатель экспоненты для ExpFall | 158 |
| :TIMEr:TEMPlet:INTErval | `<value>` / `?` | 1–99999 с; DEF 1 с | Не поддерживается шаблоном Pulse | 158 |
| :TIMEr:TEMPlet:INVErt | `{ON\|OFF}` / `?` | DEF OFF | Только Sine/Pulse/Ramp | 159 |
| :TIMEr:TEMPlet:MAXValue | `{<value>\|MIN\|MAX}` / `?` | диапазон канала; DEF по шаблону (обычно 1 В / 1 А) | У Pulse — верхний уровень | 160 |
| :TIMEr:TEMPlet:MINValue | `{<value>\|MIN\|MAX}` / `?` | диапазон канала; DEF 0 | У Pulse — нижний уровень | 161 |
| :TIMEr:TEMPlet:OBJect | `{V\|C},{<value>\|MIN\|MAX}` / `? [MIN\|MAX]` | DEF V, 0 | `V,<value>` — правится напряжение, `<value>` задаёт **ток**; `C,<value>` — наоборот. Ответ `V,2.0000` | 162 |
| :TIMEr:TEMPlet:PERIod | `<value>` / `?` | 2–99999 с; DEF 10 с; факт. от (ширина+1 с) | Только Pulse | 163 |
| :TIMEr:TEMPlet:POINTs | `<value>` / `?` | 10–2048; DEF 10 | После генерации число групп становится равным P | 163 |
| :TIMEr:TEMPlet:RISERate | `<value>` / `?` | 0–10; DEF 0 | Показатель экспоненты для ExpRise | 164 |
| :TIMEr:TEMPlet:SELect | `{SINE\|SQUARE\|RAMP\|UP\|DN\|UPDN\|RISE\|FALL}` / `?` | DEF SINE | — | 164 |
| :TIMEr:TEMPlet:SYMMetry | `<value>` / `?` | 0–100; DEF 50 | Только RAMP | 165 |
| :TIMEr:TEMPlet:WIDTh | `<value>` / `?` | 1–99998 с; DEF 5 с; факт. 1…(period−1 с) | Только Pulse | 165 |

## :TRIGger — цифровой вход/выход (опция DP8-TRIGGER)

| Команда | Синтаксис (запись / запрос) | Параметры и диапазон | Примечания | Стр. |
|---|---|---|---|---|
| :TRIGger:IN:CHTYpe | `{BUS\|IMM}` / `?` | DEF BUS | BUS: `:INITiate` → `*TRG`; синхронизация `*WAI`/`*OPC?` | 167 |
| :TRIGger:IN:CURRent | `{CH1\|CH2\|CH3},<current>` / — | 0…max тока канала; DEF 0.1 А | Запись без запроса | 168 |
| :TRIGger:IN[:ENABle] | `[D0\|D1\|D2\|D3,]{ON\|OFF}` / `? [D0…D3]` | DEF D0, OFF | Ответ `D1,ON` | 169 |
| :TRIGger:IN:IMMEdiate | `:TRIGger:IN:IMMEdiate` / — | — | = `:INITiate` | 170 |
| :TRIGger:IN:RESPonse | `[D0…D3,]{ON\|OFF\|ALTER}` / `?` | DEF OFF | ALTER — инверсия состояния выхода | 171 |
| :TRIGger:IN:SENSitivity | `[D0…D3,]{LOW\|MID\|HIGH}` / `?` | DEF LOW | — | 172 |
| :TRIGger:IN:SOURce | `[D0…D3,][CH1[,CH2[,CH3]]]` / `?` | DEF CH1 | Имена диапазонов (`P30V`) здесь **нельзя** | 172 |
| :TRIGger:IN:TYPE | `[D0…D3,]{RISE\|FALL\|HIGH\|LOW}` / `?` | DEF RISE | Вход: high 2.5–3.3 В, low 0–0.8 В, помехоустойчивость 0.4 В | 173 |
| :TRIGger:IN:VOLTage | `{CH1\|CH2\|CH3},<voltage>` / — | 0…max напряжения; DEF 0 В | Запись без запроса | 174 |
| :TRIGger:OUT:CONDition | `[D0…D3,]{OUTOFF\|OUTON\|>V\|<V\|=V\|>C\|<C\|=C\|>P\|<P\|=P\|AUTO}[,<value>\|MIN\|MAX]` | DEF OUTOFF; value — диапазон канала | Порог нужен только для `>\|<\|=`; ответ `>V,8.800` | 175 |
| :TRIGger:OUT:DUTY | `[D0…D3,]<value>` / `?` | 10–90 %; DEF 50 | Только для SQUARE | 176 |
| :TRIGger:OUT[:ENABle] | `[D0…D3,]{ON\|OFF}` / `?` | DEF OFF | Ответ `D1,ON` | 177 |
| :TRIGger:OUT:PERIod | `[D0…D3,]<value>` / `?` | 0.000100–2.500000 с; DEF 1 с; единицы `s\|ms\|us` | Только для SQUARE | 178 |
| :TRIGger:OUT:POLArity | `[D0…D3,]{POSItive\|NEGAtive}` / `?` | DEF POSItive | NEGative инвертирует сигнал | 179 |
| :TRIGger:OUT:SIGNal | `[D0…D3,]{LEVEL\|SQUARE}` / `?` | DEF LEVEL | LEVEL: high 2.6–3.5 В, low 0–0.4 В | 180 |
| :TRIGger:OUT:SOURce | `[D0…D3,]{CH1\|CH2\|CH3}` / `?` | DEF CH1 | Диапазоны (`P30V`) не принимаются | 180 |
| :TRIGger[:SEQuence]:DELay | `{<seconds>\|MIN\|MAX}` / `?` | 0–3600 с; DEF 0 | Действует только при BUS; общая для всех связанных каналов | 181 |
| :TRIGger[:SEQuence]:SOURce | `{BUS\|IMM}` / `?` | DEF BUS | Синоним `:TRIGger:IN:CHTYpe` | 182 |

## Семейства, которых в руководстве нет

- `:CALibration` / `:CAL*` / `*CAL?` — **отсутствуют полностью** (глава 2 и Appendix A, PG 207-212). Калибровка только с панели (UG 95).
- `:CHANnel` (как в DP800A/DL3000-стиле `:CHANnel<n>:...`) — нет; роль играют `[:SOURce[<n>]]` и `:INSTrument:NSELect`.
- `:MEASure:VOLTage:AC`/`:MEASure:RESistance` и прочие величины — нет, только U/I/P (DC).
- `:OUTPut:OVP:TRIPped?`/`:STATus:OPERation` — нет; OVP-флаг берётся из `:SOURce:VOLTage:PROTection:TRIPped?` или `:OUTPut:OVP:QUES?`.
- `:VOLTage`/`:CURRent` как корневые формы **есть** — это сокращение `[:SOURce[<n>]]:VOLTage…` (примеры `:VOLT 7.5` PG 114, `:CURR 1.5` PG 107).
- `:SYSTem:COMMunicate:LAN:PORT` / настройки raw-сокета — нет; порт 5555 в руководствах не упоминается вообще.

## Замеченные дефекты/расхождения в самом руководстве

- `:APPLy` для DP832 CH3 напечатано `0V to -5.3V` (PG 32) — отрицательного плеча у DP832 CH3 нет (UG 123: 0…5 В, OVP до 5.5 В). Читать как 0…5.3 В.
- `:OUTPut:TIMEr` / `:TIMEr:PARAmeter`: в таблице параметров `<volt>` для CH1/CH2 указано DEF 1 В, для CH3 −1 В — значение −1 В относится к DP831 CH3, у DP832 CH3 минимум 0 В.
- `:TIMEr:TEMPlet:OBJect` — семантика неочевидная, но внутренне согласованная: `V,<value>` = редактируется напряжение, а `<value>` задаёт **ток**; `C,<value>` = редактируется ток, `<value>` задаёт **напряжение** (PG 162, пример `:TIME:TEMP:OBJ V,2` → «объект = напряжение, ток = 2 А»).
- `:STATus:QUEStionable:CONDition?` документирован только для одноканальных моделей, но `:STATus:QUEStionable[:EVENt]?` — общий.
- `*OPT?` возвращает `0` вместо имени отсутствующей опции (PG 49).
