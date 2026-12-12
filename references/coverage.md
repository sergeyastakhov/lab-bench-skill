# Полнота возможностей

Драйверы не прячут команды: любой документированный запрос доступен через `psu.write(...)` /
`psu.query(...)`. Ниже — что уже обёрнуто в методы, а что делается прямой командой.

## DP800

| Возможность | Как вызвать |
|---|---|
| Уставки, `:APPLy`, выход, OVP/OCP, измерение | `set_voltage`, `set_current`, `apply`, `output`, `measure`, `set_ovp`, `set_ocp` |
| Смещение каналов, число каналов, пределы | `channels`, `limits`, `set_voltage` принимает отрицательный CH3 |
| Sense | `sense` (проверяет модель: DP821 CH2, DP811) |
| Диапазон DP811 | `set_output_range("P20V"/"P40V")` |
| Таймер, задержка, анализатор, монитор, триггер, трек, дисплей | `write`/`query` по руководству; например `write(":OUTPut:TIMEr:STATe P30V,ON")` |
| Память, сброс, статусы | `save_state`, `recall_state`, `reset`, `errors`, `opc` |
| Максимум/минимум измерений | `query(":MEASure:VOLTage:MAX?")` и аналоги |

## DL3000

| Возможность | Как вызвать |
|---|---|
| CC/CV/CR/CW, уровень, вход | `set_mode`, `set_level`, `input` |
| Пределы, Von, измерения | `set_limits`, `set_von`, `measure` |
| Диапазоны тока/напряжения | `set_current_range`, `set_voltage_range` |
| LIST, Battery, Transient | `write`/`query` по руководству (например `:SOURce:LIST:...`) |
| OCP/OPP-тест, триггер, slew | `write`/`query` |
| Максимум/минимум, Wh, время разряда, waveform | `query(":MEASure:...")` |

## MSO5000

| Возможность | Как вызвать |
|---|---|
| Пуск/стоп/одиночный/автомасштаб | `run`, `stop`, `single`, `autoscale`, `trigger_status` |
| Каналы | `channel`, `set_channel` (display/scale/offset/coupling/probe) |
| Развёртка | `timebase`, `set_timebase` |
| Триггер | `edge_trigger`, `trigger_source`; остальные типы — `write`/`query` |
| Измерения | `measure`, `measure_many`; `MEASURE_ITEMS` |
| AWG | `awg_state`, `set_awg`, `set_awg_output` |
| Логический анализатор / PLA2216 | `logic_analyzer_state`, `set_logic_analyzer`, `digital_channel`, `set_digital_channel`, порог/размер |
| Decode | `bus_mode`, `set_bus_mode`, `bus_display`; содержимое — raw |
| Опции | `has_option`, `options` из инвентаря; `option_status` — только диагностика |
| Осциллограмма | `waveform(channel)` → время/напряжение (BYTE/WORD/ASCII) |
| Скриншот | `screenshot(path)` → BMP |
| MATH, decode, DVM, histogram, power, counter | `write`/`query` по руководству |
| Цифровые каналы/AWG | опции прибора; `write`/`query` |

## UT622

| Возможность | Как вызвать |
|---|---|
| Первичный и вторичный параметр | `primary`, `set_primary` (L/C/R/Z/DCR), `secondary`, `set_secondary` (D/Q/X/DEG/RAD/ESR) |
| Частота, уровень, скорость | `frequency`, `set_frequency`, `level`, `set_level`, `speed`, `set_speed` |
| Диапазон | `range_index`, `range_ohm`, `set_range`, `auto_range`, `set_auto_range` |
| Схема замещения | `equivalent`, `set_equivalent` |
| Измерение | `reading` (`:FETC?`), `trigger` (`*TRG`), `measure(...)` — настройки и свежий результат |
| Запуск | `trigger_source`, `set_trigger_source` (AUTO/MAN) |
| Допусковый контроль | `compare_state`, `set_compare`, `nominal`, `set_nominal`, `tolerance`, `set_tolerance`, `alarm`, `set_alarm`, `alarm_sound`, `set_alarm_sound`, `counter`, `set_counter` |
| Автовыдача результата | `write(":FETC:AUTO ON")`, `query(":FETC:AUTO?")` — в методы не вынесена: мешает синхронной работе |

## APPA 100 (мультиметр)

| Возможность | Как вызвать |
|---|---|
| Один отсчёт с режимом и пределом | `read()` → `Reading`: `value`, `unit`, `value_si`, `mode.name`, `range_name`, `auto_range`, `overload`, `sub_value`, `sub_unit` |
| Серия отсчётов | CLI `dmm-log --seconds --interval --csv` или цикл `read()` в сценарии |
| Что измеряется и на каком пределе | приходит в кадре: `mode_code`, `mode.name`, `range_name` |
| Переключить функцию, предел, DC/AC | нельзя: только панелью, команд в протоколе нет |
| Чтение памяти и регистратора | не разобрано; WinDMM это умеет, набор команд в драйвере не реализован |
| Проверка связи без прибора | петля 2–3 в разъёме переходника: `write` + `read_exactly` через `SerialLink` |

## Почему так

Сложные подсистемы (LIST, Battery, Transient, анализатор DP800) имеют десятки взаимозависимых
параметров и файловые операции. Обёртка «на все команды» стала бы вторым протоколом, который
пришлось бы сопровождать. Прямой `write`/`query` оставляет доступными все команды, а методы
покрывают безопасные типовые операции; ограничения моделей при этом проверяются до отправки.
