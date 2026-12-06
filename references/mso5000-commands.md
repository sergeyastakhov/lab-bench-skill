# MSO5000 — карта команд

Источник: `docs/mso5000/MSO5000_ProgrammingGuide.pdf`, глава 2. Команды семейства общие;
различаются полоса и число аналоговых каналов (`MSO5072/5102` — 2, остальные — 4).

## Запуск и захват

| Команда | Смысл |
|---|---|
| `:RUN` / `:STOP` | пуск / стоп |
| `:SINGle` | одиночный захват |
| `:AUToscale` | автоустановка |
| `:ACQuire:TYPE {NORMal\|AVERages\|PEAK\|ULTRA}` | режим захвата |
| `:ACQuire:MDEPth <points>` | глубина памяти |
| `:ACQuire:SRATe?` | фактическая частота дискретизации |

## Каналы

`<n>` = 1…4 (для 2-канальных моделей — 1…2).

| Команда | Смысл |
|---|---|
| `:CHANnel<n>:DISPlay {ON\|OFF}` | показ канала |
| `:CHANnel<n>:SCALe <V/div>` | масштаб |
| `:CHANnel<n>:OFFSet <V>` | смещение |
| `:CHANnel<n>:COUPling {AC\|DC\|GND}` | связь |
| `:CHANnel<n>:PROBe <ratio>` | коэффициент пробника |
| `:CHANnel<n>:INVert {ON\|OFF}` | инверсия |
| `:CHANnel<n>:BWLimit {20M\|100M\|200M\|OFF}` | ограничение полосы |
| `:CHANnel<n>:UNITs {VOLT\|AMP\|WATT\|UNKN}` | единицы |

## Развёртка и триггер

| Команда | Смысл |
|---|---|
| `:TIMebase:MAIN:SCALe <s/div>` | время/деление |
| `:TIMebase:MAIN:OFFSet <s>` | положение окна |
| `:TRIGger:STATus?` | `AUTO`, `TRIG`, `STOP`, `WAIT` |
| `:TRIGger:MODE <mode>` | тип триггера |
| `:TRIGger:EDGE:SOURce <CHANnel1…4\|D0…D15\|ACLine>` | источник |
| `:TRIGger:EDGE:SLOPe {POSitive\|NEGative\|RFALl}` | фронт |
| `:TRIGger:EDGE:LEVel <V>` | уровень |
| `:TRIGger:SWEep {AUTO\|NORMal\|SINGle}` | режим запуска |

## Измерения

`:MEASure:ITEM? <item>[,<src>[,<src>]]`

Типовые `item`: `VMAX`, `VMIN`, `VPP`, `VTOP`, `VBASe`, `VAMP`, `VAVG`, `VRMS`,
`OVERshoot`, `PREShoot`, `PERIod`, `FREQuency`, `RTIMe`, `FTIMe`, `PWIDth`, `NWIDth`,
`PDUTy`, `NDUTy`.

Пример: `:MEASure:ITEM? VPP,CHANnel1`.

## Осциллограмма

| Команда | Смысл |
|---|---|
| `:WAVeform:SOURce <CHANnel1…4\|MATH1…4\|D0…D15>` | источник |
| `:WAVeform:MODE {NORMal\|MAXimum\|RAW}` | что читать |
| `:WAVeform:FORMat {WORD\|BYTE\|ASCii}` | формат |
| `:WAVeform:POINts <n>` | число точек |
| `:WAVeform:DATA?` | блок данных |
| `:WAVeform:XINCrement?`, `XORigin?`, `XREFerence?` | время |
| `:WAVeform:YINCrement?`, `YORigin?`, `YREFerence?` | напряжение |

Пересчёт: `V = (raw - YORigin - YREFerence) * YINCrement`,
`t = (i - XREFerence) * XINCrement + XORigin`.

## Встроенный генератор (опция AWG)

`<n>` = 1 или 2.

| Команда | Смысл |
|---|---|
| `:SOURce<n>:FUNCtion {SINusoid\|SQUare\|RAMP\|PULSe\|NOISe\|DC\|USER}` | форма |
| `:SOURce<n>:FREQuency <Hz>` | частота |
| `:SOURce<n>:VOLTage <Vpp>` | амплитуда |
| `:SOURce<n>:VOLTage:OFFSet <V>` | смещение |
| `:SOURce<n>:OUTPut {ON\|OFF}` | выход |
| `:SOURce<n>:APPLy:SINusoid <freq>,<amp>,<offset>` | применить синус |

## Логический анализатор и PLA2216

| Команда | Смысл |
|---|---|
| `:LA:STATe {ON\|OFF}` | включить анализ |
| `:LA:DIGital:DISPlay D<n>,{ON\|OFF}` | показ цифрового канала |
| `:LA:DIGital:LABel D<n>,"<label>"` | метка |
| `:LA:DIGital:POSition D<n>,<pos>` | положение |
| `:LA:POD<n>:THReshold <V>` | порог POD |
| `:LA:SIZE {SMALL\|MEDium\|LARGe}` | размер отображения |

`PLA2216` — активный логический пробник; без него цифровые каналы физически не подключены,
но команды `:LA` отвечают.

## Опции

`:SYSTem:OPTion:STATus? <type>` возвращает `0/1` по документации. На живом MSO5074 все типы
вернули `0`, хотя AWG и LA работают. Источник правды — `options` в инвентаре;
`:SYSTem:OPTion:INSTall/UNINstall` не используйте без лицензионного ключа.

## Экран и прочее

- `:DISPlay:DATA?` — снимок экрана в BMP (бинарный блок).
- `:DISPlay:CLEar`, `:DISPlay:TYPE`, `:DISPlay:GRID` — оформление.
- `:MATH`, `:DECode`, `:COUNter`, `:DVM`, `:HISTogram`, `:POWer`, `:TRACe` — отдельные
  подсистемы; доступны через `write`/`query`.

## Полный перечень подсистем документации

| Подсистема | Доступ |
|---|---|
| `:AUToscale`, `:RUN`, `:STOP`, `:SINGle` | методы + raw |
| `:ACQuire` | методы `sample_rate`, `memory_depth`, `set_acquire_type`; остальное raw |
| `:BUS` (decode) | методы `bus_mode`, `set_bus_mode`, `bus_display`; данные/события raw |
| `:BODeplot` | raw |
| `:CHANnel` | методы `channel`, `set_channel` |
| `:COUNter` | raw |
| `:CURSor` | raw |
| `:DISPlay` | `screenshot`; оформление raw |
| `:DVM` | raw |
| `:HISTogram` | raw |
| `:LA` | методы `logic_analyzer_state`, `set_logic_analyzer`, `digital_channel`, `set_digital_channel`, порог/размер |
| `:MASK` (pass/fail) | raw |
| `:MATH` | raw |
| `:MEASure` | `measure`, `measure_many` |
| `:POWer` | raw |
| `:REFerence` | raw |
| `:SEARch` | raw |
| `:SOURce` (AWG) | `awg_state`, `set_awg`, `set_awg_output` |
| `:SYSTem` | `option_status`, `errors`, `opc`; остальное raw |
| `:TIMebase` | `timebase`, `set_timebase` |
| `:TRACe` | raw |
| `:TRIGger` | `edge_trigger`, `trigger_source`, `trigger_status`; остальные типы raw |
| `:WAVeform` | `waveform`; точки/режимы raw |
