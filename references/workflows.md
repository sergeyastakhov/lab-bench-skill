# Рабочие сценарии стенда

Рецепты для задач, ради которых стенд существует: проверка поведения устройства под разными
напряжениями и токами, ступенчатая нагрузка, калибровка и поверка сенсоров, длительные прогоны.
Код рассчитан на `scripts/drivers/*.py` (pyvisa-py) и `config/instruments.json`. В примерах ниже
короткий адрес `Dp800("192.168.1.90", "DP832")` допустим: драйвер превращает его в
`TCPIP0::192.168.1.90::5555::SOCKET`; в новом коде лучше брать ресурс из инвентаря.

## 0. Инварианты, которые не обсуждаются

1. **Выход включается последним, выключается первым.** Любой сценарий — в
   `with psu.outputs_disabled():` и `with load.input_disabled():`, чтобы исключение или Ctrl+C
   не оставили стенд под напряжением.
2. **Диапазон проверяет драйвер, а не прибор.** DP832 молча игнорирует выход за диапазон, поэтому
   `set_voltage`/`set_current` бросают `ValueError` до отправки команды.
3. **Уставка подтверждается чтением.** `set_voltage` возвращает фактическое значение; расхождение —
   `InstrumentError`.
4. **Перед измерением — пауза.** ≥ 50 мс после смены уставки, 0.3–0.5 с для точных опытов:
   выход DP832 догоняет уставку до 400 мс.
5. **Один процесс — одно соединение на прибор.** Не открывайте второй драйвер к тому же адресу
   в параллельном потоке.
6. **Эталон — не блок питания.** Точность DP832 0.05 % + 20 мВ; для калибровки сенсора нужен
   внешний мультиметр, а блок питания — источник возбуждения.

## 1. Подключение и проверка

```python
from drivers.dl3000 import Dl3000
from drivers.dp800 import Dp800

with Dp800("192.168.1.90", "DP832") as psu, Dl3000("192.168.1.98", "DL3031A") as load:
    print(psu.idn, psu.options)
    print(load.idn, load.options)
    print("outputs:", [psu.output_state(ch) for ch in psu.CHANNELS])
    print("load input:", load.input_state(), "mode:", load.mode(), "func:", load.function_mode())
```

Если `load.function_mode()` вернул не `FIX`, это **не повод останавливаться**: на живом DL3031A запрос
всегда отвечает `WAV`, даже когда вход держит статическую уставку CC. Проверяется поведение: задайте
уровень, включите вход и посмотрите на измеренный ток нагрузки. Панель, действительно стоящая на
экране осциллограммы, видна глазами, команда этого не исправляет.

## 2. Уставка канала и проверка

```python
with Dp800("192.168.1.90", "DP832") as psu, psu.outputs_disabled():
    psu.set_voltage(1, 5.0)
    psu.set_current(1, 0.2)
    psu.set_ovp(1, 5.5)          # включает OVP: по умолчанию защиты выключены
    psu.set_ocp(1, 0.3)
    psu.output(1, True)
    print(psu.measure(1))        # Measurement(voltage=..., current=..., power=...)
```

`psu.mode(1)` показывает, какой контур регулирует сейчас: `CV` — держит напряжение, `CC` — ушёл
в ограничение тока.

## 3. Развёртка напряжения (возбуждение сенсора)

```python
import csv
from bench import sweep_supply
from drivers.dp800 import Dp800

points = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 4.0, 3.0, 2.0, 1.0, 0.0]   # вниз — проверка гистерезиса

with Dp800("192.168.1.90", "DP832") as psu:
    rows = sweep_supply(psu, channel=1, voltages=points, settle=0.4)

with open("sweep.csv", "w", newline="", encoding="utf-8") as handle:
    writer = csv.writer(handle)
    writer.writerow(["set_v", "measured_v", "measured_a", "measured_w", "timestamp"])
    for row in rows:
        writer.writerow([row.setpoint, row.measured.voltage, row.measured.current,
                         row.measured.power, row.timestamp])
```

`sweep_supply` сам выключает выход на каждом шаге и гарантированно гасит канал на выходе.
Если сенсор — токовая петля 4–20 мА, поставьте в цепь образцовый резистор и меряйте падение
внешним вольтметром: встроенный амперметр DP832 имеет точность 0.15 % + 5 мА, для 4 мА это много.

## 4. Поведение на ограничении тока

Цель — увидеть переход CV → CC и убедиться, что ток не превышает уставку.

```python
import time
from drivers.dl3000 import Dl3000
from drivers.dp800 import Dp800

with Dp800("192.168.1.90", "DP832") as psu, Dl3000("192.168.1.98", "DL3031A") as load:
    with psu.outputs_disabled(), load.input_disabled():
        psu.set_voltage(1, 12.0)
        psu.set_current(1, 0.25)          # предел, который проверяем
        psu.output(1, True)

        load.set_mode("CC")
        for step in (0.05, 0.10, 0.15, 0.20, 0.25, 0.30):
            load.set_level(step, "CC")
            load.input(True)
            time.sleep(0.4)
            source = psu.measure(1)
            sink = load.measure()
            print(f"load {step:.2f} A -> psu {source.voltage:.3f} V {source.current:.3f} A "
                  f"mode={psu.mode(1)} load {sink.voltage:.3f} V {sink.current:.3f} A")
            load.input(False)
```

Ожидаемое: пока ток ниже уставки — `mode=CV`, напряжение 12 В; после перехода — `mode=CC`,
напряжение падает, ток держится около 0.25 А. Если при `mode=CC` ток заметно выше уставки,
проверьте, что канал не в другом диапазоне и OCP выключен (он выключен по умолчанию).

## 5. Ступенчатая нагрузка и отклик источника

```python
import time
from drivers.dl3000 import Dl3000
from drivers.dp800 import Dp800

profile = [(0.0, 1.0), (0.5, 1.0), (1.0, 2.0), (0.0, 1.0)]   # (ток, выдержка, с)

with Dp800("192.168.1.90", "DP832") as psu, Dl3000("192.168.1.98", "DL3031A") as load:
    with psu.outputs_disabled(), load.input_disabled():
        psu.set_voltage(1, 5.0)
        psu.set_current(1, 3.0)
        psu.output(1, True)

        load.set_mode("CC")
        for amps, dwell in profile:
            load.set_level(amps, "CC")
            load.input(amps > 0)
            end = time.time() + dwell
            while time.time() < end:
                sample = psu.measure(1)
                print(f"{time.time():.3f} {amps:.2f} A -> {sample.voltage:.4f} V "
                      f"{sample.current:.4f} A mode={psu.mode(1)}")
                time.sleep(0.1)
```

Для быстрых переходов (единицы миллисекунд) этот путь не годится: TCP-запрос стоит 4–8 мс,
а запись в LIST у DL3031A идёт с шагом не меньше секунды у DP832. Быстрые фронты снимайте
осциллографом, а приборы используйте как источник и нагрузку.

## 6. Калибровка сенсора по внешнему эталону

Схема: DP832 задаёт возбуждение, эталонный мультиметр меряет выход сенсора, снимается прямая
и обратная ветвь, считается линейность и гистерезис.

```python
import time
from collections.abc import Callable

from drivers.appa100 import Appa100
from drivers.dp800 import Dp800
from transport import Measurement

Point = tuple[float, float, Measurement]   # (уставка, показание эталона, показание DP832)


def read_reference(dmm: Appa100) -> float:
    """Отсчёт эталона по оптическому кабелю, в вольтах."""
    reading = dmm.read()
    if reading.mode.is_ac:
        raise ValueError(f"мультиметр в режиме {reading.mode.name}: переключите на DC")
    if reading.overload:
        raise ValueError("мультиметр на перегрузке: выберите предел панелью")
    return reading.value_si


def take_branch(psu: Dp800, channel: int, points: list[float],
                read_reference: Callable[[], float], settle: float) -> list[Point]:
    rows: list[Point] = []
    with psu.outputs_disabled():
        for volts in points:
            psu.set_voltage(channel, volts)
            psu.output(channel, True)
            time.sleep(settle)                 # прогрев сенсора именно в этой точке
            rows.append((volts, read_reference(), psu.measure(channel)))
            psu.output(channel, False)
    return rows


def linear_fit(points: list[Point]) -> tuple[float, float, float]:
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    n = len(xs)
    mean_x, mean_y = sum(xs) / n, sum(ys) / n
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / sum((x - mean_x) ** 2 for x in xs)
    offset = mean_y - slope * mean_x
    residual = max(abs(y - (slope * x + offset)) for x, y in zip(xs, ys))
    return slope, offset, residual


up = [1.0, 2.0, 3.0, 4.0, 5.0]
with (
    Dp800("192.168.1.90", "DP832") as psu,
    Appa100("COM8", "APPA 109N") as dmm,
):
    forward = take_branch(psu, 1, up, read_reference=lambda: read_reference(dmm), settle=1.0)
    backward = take_branch(psu, 1, up[::-1], read_reference=lambda: read_reference(dmm), settle=1.0)

slope, offset, residual = linear_fit(forward)
back = {volts: reference for volts, reference, _ in backward}
hysteresis = max(abs(reference - back[volts]) for volts, reference, _ in forward)
print(f"y = {slope:.6f}*x + {offset:.6f}; остаток {residual:.6f}; гистерезис {hysteresis:.6f}")
```

`read_reference` читает эталон и сразу отказывается работать в AC и на перегрузке: молчаливая подмена
DC на AC уже давала вывод «ток идёт мимо шунта». Каждый отсчёт занимает около полусекунды (столько
прибор отвечает), это входит в `settle`. Показание DP832 в третьем элементе точки нужно для
перекрёстной проверки: если оно расходится с эталоном сильнее паспортной точности, виновата проводка
или прогрев.

Что писать в отчёт: диапазон возбуждения, число точек, наклон и смещение, максимальный остаток,
гистерезис, температуру, время прогрева, погрешность эталона. Без этого «калибровка» — это
подгонка коэффициентов под неизвестную точность.

## 7. Проверка защиты по напряжению (OVP)

```python
from drivers.dp800 import Dp800

with Dp800("192.168.1.90", "DP832") as psu, psu.outputs_disabled():
    psu.set_voltage(1, 5.0)
    psu.set_current(1, 0.1)
    psu.set_ovp(1, 5.5, enable=True)
    psu.output(1, True)
    psu.set_voltage(1, 6.0)                    # должно сработать OVP
    import time; time.sleep(0.5)
    print("tripped:", psu.protection_tripped(1), "output:", psu.output_state(1))
    assert psu.protection_tripped(1)[0] is True
    assert psu.output_state(1) is False        # защита гасит канал
    psu.clear_protection(1)                    # снимает флаг, выход остаётся выключенным
```

Не используйте `[:SOURce]:VOLTage:PROTection:CLEar`: он снимает флаг **и включает выход**.

## 8. Длительный прогон

```python
import csv, time
from drivers.dp800 import Dp800

with Dp800("192.168.1.90", "DP832") as psu, psu.outputs_disabled(), open("log.csv", "w", newline="") as handle:
    writer = csv.writer(handle)
    writer.writerow(["t", "v", "i", "p", "mode"])
    psu.set_voltage(1, 5.0)
    psu.set_current(1, 0.5)
    psu.output(1, True)
    start = time.time()
    while time.time() - start < 3600:
        sample = psu.measure(1)
        writer.writerow([f"{time.time() - start:.1f}", sample.voltage, sample.current,
                         sample.power, psu.mode(1)])
        handle.flush()
        time.sleep(1.0)
```

При часовом прогоне держите таймаут VISA-сессии не меньше 3 с и логируйте `psu.errors()` раз в
минуту: очередь ошибок читается с удалением, поэтому она же служит счётчиком сбоев.

## 9. Ряд отсчётов эталонным мультиметром

```python
import csv
import time

from drivers.appa100 import Appa100

with Appa100("COM8", "APPA 109N") as dmm, open("dmm.csv", "w", newline="", encoding="utf-8") as handle:
    writer = csv.writer(handle)
    writer.writerow(["t", "mode", "range", "value", "unit", "value_si", "overload"])
    start = time.time()
    while time.time() - start < 60:
        reading = dmm.read()
        writer.writerow([f"{time.time() - start:.2f}", reading.mode.name, reading.range_name,
                         reading.value, reading.unit, reading.value_si, reading.overload])
        handle.flush()
        time.sleep(0.5)
```

Прибор отвечает около 0,4 с, поэтому интервал меньше половины секунды смысла не имеет: получится
очередь опросов, а не более частые отсчёты. Два первых кадра после ступени напряжения могут быть
переходными — автопредел переключается; для точных точек читайте два кадра и берите второй. Тот же
ряд одной командой: `python scripts/lab_bench.py dmm-log --seconds 60 --interval 1 --csv dmm.csv`.
