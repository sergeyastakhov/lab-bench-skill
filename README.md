# lab-bench — навык лабораторного стенда

[![ci](https://github.com/sergeyastakhov/lab-bench-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/sergeyastakhov/lab-bench-skill/actions/workflows/ci.yml)

Навык для агента: управление лабораторным стендом по SCPI — источники питания Rigol DP800/DP800A,
электронные нагрузки DL3000, осциллографы MSO5000 и LCR-метры UNI-T UT622, плюс чтение эталонного
мультиметра APPA 107N/109N по оптическому кабелю (протокол WinDMM 100). Внутри — драйверы по
семействам, справочники команд, инвентарь приборов и рецепты прогонов: вольт-амперная
характеристика, поведение на ограничении тока, ступенчатая нагрузка, калибровка и поверка сенсора,
осциллограмма, длительный лог, измерение L/C/R/Z с D/Q/ESR и отбраковка по допуску.

Навык не привязан к платформе или экосистеме: ему нужны Python, PyVISA и связь с приборами —
сеть, USB или последовательный порт.

## Приборы

Навык работает с семействами: драйверы и их особенности не зависят от того, какие экземпляры стоят
у вас. Состав конкретного стенда — адреса, модели, прошивки, роли, мультиметр и пробники — описан в
`config/instruments.json` (раздел `bench`); другой стенд — это другой экземпляр этого файла.

| | Семейство | Что делает |
|---|---|---|
| ![Rigol DP832](docs/instruments/thumbs/dp800.png) | **Rigol DP800 / DP800A**, на авторском стенде DP832: 3 канала 30/30/5 В, 3 А | Питание испытуемого устройства, ВАХ, поведение на ограничении тока и напряжения, OVP/OCP, развёртки |
| ![Rigol DL3031A](docs/instruments/thumbs/dl3000.png) | **Rigol DL3000**, на авторском стенде DL3031A: 150 В / 60 А / 350 Вт | CC/CV/CR/CW, ступенчатая нагрузка, LIST, динамические профили, Von |
| ![Rigol MSO5074](docs/instruments/thumbs/mso5000.png) | **Rigol MSO5000**, на авторском стенде MSO5074: 4 канала, 70 МГц, 8 GSa/s | Осциллограммы, измерения, скриншоты; AWG и логический анализатор — опции |
| ![UNI-T UT622C](docs/instruments/thumbs/ut622.png) | **UNI-T UT622**, на авторском стенде UT622C: 100 Гц — 100 кГц, 0.1/0.3/1.0 В | L, C, R, Z с D/Q/X/Θ/ESR, развёртка по частоте, отбраковка по допуску |
| ![Micsig CP2100B](docs/instruments/thumbs/cp2100.png) | **Micsig CP2100**, на авторском стенде CP2100B: клещи DC–2,5 МГц, 10 А / 100 А, DC ±(3 % + 50 мА) | Ток в проводе без разрыва цепи. Не SCPI: BNC в канал осциллографа, питание USB, выход на режим ~30 с |
| ![Micsig DP10007](docs/instruments/thumbs/dp10007.png) | **Micsig DP**, на авторском стенде DP10007: 10X/100X, ±70 В / ±700 В, 100 МГц, усиление ±2 % | Дифференциальное напряжение плавающих цепей, RS485, шунты. Не SCPI: BNC, питание USB |
| ![APPA 109N](docs/instruments/thumbs/appa.png) | **APPA 107 / 109**, на авторском стенде 109N: 20 000 отсчётов, DC V ±0,06 % | Эталон напряжения и тока. Не SCPI: 19-байтный кадр WinDMM 100 по оптическому кабелю; новый предел встаёт в AC |
| ![RJ711 LS](docs/instruments/thumbs/rj711.png) | **RJ711 LS**, 0,25 Вт, ±0,01 %, ±5 ppm/°C | Эталон сопротивления: 100, 120, 150 Ом, 1, 10, 100 кОм; проверка LCR и сверка шунтов |

Пределы моделей, адреса приборов и ловушки — в `SKILL.md`; что проверено на живых приборах —
`references/bench-facts.md` и `references/ut622-facts.md`. Про эталоны — `references/standards.md`
(правило «точнее в 3–10 раз», типы, семейство RJ711). Увеличенные изображения — `docs/instruments/`.

К осциллографу прилагаются два пробника из таблицы — клещи **Micsig CP2100B** и дифференциальный
**Micsig DP10007**. Это насадки на канал, а не самостоятельные приборы: подключаются к BNC, питаются от
USB, команд у них нет. Правила и пределы — в разделе «Пробники осциллографа» файла `SKILL.md`,
руководства — `docs/micsig/`. Клещи при этом **выходят на режим около 30 секунд** после включения и
после каждой смены тока: отсчёт «сразу» занижен на 10–25 % и выглядит как неисправность прибора.

Порядок разбора, когда измерение не сходится с ожиданием, — раздел «Прежде чем объявить прибор
неисправным» в `SKILL.md`: сначала скрипт (единицы, знак, очистка), потом переходные процессы, потом
воспроизводимость, потом питание и подключение, и только затем версия про сломанный прибор.

Эталоном постоянного напряжения и тока на авторском стенде служит ручной мультиметр **APPA 109N**: 20 000
отсчётов, DC ±0,06 %. К нему нашёлся оптический кабель RS-232 из комплекта WinDMM 100, поэтому отсчёты
читаются автоматически: `dmm-read` отдаёт значение, режим и предел, `dmm-log` пишет серию в CSV.
Управления по-прежнему нет — функцию, предел и DC/AC выбирают панелью; когда его погрешности хватает,
а когда нужен обход через падение на шунте — в разделе «Мультиметр APPA 109N» файла `SKILL.md`,
протокол и ловушки кабеля — `references/appa-facts.md`, руководство — `docs/appa/`.

## Установка по ссылке

Корень этого репозитория — корень навыка: `SKILL.md` лежит в корне, рядом `scripts/`, `references/`,
`config/` и `docs/`. Поэтому подключение в новой рабочей области — одна команда, которая клонирует
репозиторий прямо в каталог навыков проекта:

```powershell
git clone https://github.com/sergeyastakhov/lab-bench-skill.git .agents/skills/lab-bench
```

То же для Linux и macOS:

```bash
git clone https://github.com/sergeyastakhov/lab-bench-skill.git .agents/skills/lab-bench
```

Навык на весь пользователь, а не на один проект:

```powershell
git clone https://github.com/sergeyastakhov/lab-bench-skill.git "$HOME\.agents\skills\lab-bench"
```

```bash
git clone https://github.com/sergeyastakhov/lab-bench-skill.git ~/.agents/skills/lab-bench
```

После клонирования навык виден агенту в каталоге навыков сессии; в новой сессии его можно загрузить
по имени `lab-bench`. Проверить, что файлы на месте, не подключаясь к приборам:

```powershell
python .agents/skills/lab-bench/scripts/lab_bench.py list
```

Обновление — обычный `git pull`, история не переписывается:

```powershell
git -C .agents/skills/lab-bench pull --ff-only
```

Установка агентом: достаточно дать ссылку — «подключи навык из
https://github.com/sergeyastakhov/lab-bench-skill». Агент выполняет ту же команду `git clone`,
проверяет `SKILL.md` в корне и наличие `scripts/lab_bench.py`.

Имя навыка берётся из frontmatter `SKILL.md` (`name: lab-bench`), а не из имени папки, поэтому
клонирование в каталог с другим именем навык не ломает. Каталог `lab-bench` выбран для единообразия:
по нему проще находить файлы и обновлять навык.

## Требования

- Python 3.11 и новее.
- `pyvisa`, `pyvisa-py` и `pyserial` (последовательные приборы) — из `requirements.txt`:

  ```powershell
  pip install -r .agents/skills/lab-bench/requirements.txt
  ```

- Связь с приборами: raw socket `TCPIP0::<ip>::5555::SOCKET`, VXI-11 `INSTR`, USB-TMC или
  последовательный порт `ASRL<n>::INSTR` — SCPI-драйверы работают через PyVISA и не содержат
  собственного сокета. Мультиметр — исключение: у него собственный кадровый протокол, и он читается
  через `pyserial` по имени порта (`COM8`, `/dev/ttyUSB0`).
- Сами приборы: без них работают только офлайн-тесты и просмотр инвентаря (`lab_bench.py list`).

## Инвентарь приборов

`config/instruments.json` — единственное место, где записаны **состав стенда** и адреса. Драйверы
адресов и моделей не содержат, поэтому один и тот же код обслуживает разные стенды.

```json
{
  "bench": {
    "name": "Стенд разработки",
    "equipment": [
      {"role": "scope-probe-current", "model": "Micsig CP2100B", "channel": 2}
    ],
    "notes": ["источник и нагрузка в одной подсети"]
  },
  "defaults": {"psu": "dp832", "load": "dl3031a", "scope": "mso5074", "lcr": "ut622c", "dmm": "appa109n"},
  "instruments": {
    "dp832": {
      "driver": "dp800",
      "model": "DP832",
      "resource": "TCPIP0::192.168.1.90::5555::SOCKET",
      "timeout": 3.0,
      "role": "питание испытуемого устройства",
      "firmware": "00.01.22",
      "serial": "DP8C204905416",
      "description": "Rigol DP832"
    },
    "ut622c": {
      "driver": "ut622",
      "model": "UT622C",
      "resource": "ASRL7::INSTR",
      "timeout": 5.0,
      "description": "UNI-T UT622C LCR meter"
    },
    "appa109n": {
      "driver": "appa100",
      "model": "APPA 109N",
      "resource": "COM8",
      "timeout": 1.5,
      "description": "APPA 109N over the optical RS-232 cable"
    }
  }
}
```

`bench` — про этот стенд: имя, приборы без драйвера (пробники, переходники, эталоны) и заметки.
`instruments` — приборы с драйвером, включая мультиметр; `role`, `firmware` и `serial` описывают
экземпляр и на работу драйвера не влияют. Всё, кроме `instruments`, необязательно.

`resource` — адрес прибора, и он разный по природе: у SCPI-приборов это строка PyVISA
(`TCPIP0::…::SOCKET`, `ASRL7::INSTR`), а у мультиметра — имя порта операционной системы (`COM8`, на
Linux `/dev/ttyUSB0`), потому что он читается через `pyserial`, а не через PyVISA. `COM8` в примере —
порт авторского стенда, как и адреса `192.168.1.90` выше: на своём стенде подставьте свой.

Перед первым запуском на своём стенде замените `resource` и `model` на свои, а `bench` — на свой
набор. Поля и порядок добавления нового прибора — `config/README.md`.

## Быстрый старт

```python
import sys

sys.path.insert(0, r".agents/skills/lab-bench/scripts")  # из корня рабочей области

from drivers.dp800 import Dp800

with Dp800("TCPIP0::192.168.1.90::5555::SOCKET", "DP832") as psu:
    print(psu.idn)
    with psu.outputs_disabled():
        psu.set_voltage(1, 5.0)
        psu.set_current(1, 0.2)
        psu.output(1, True)
        print(psu.measure(1))
```

CLI для разовых действий:

```powershell
cd .agents/skills/lab-bench/scripts
python lab_bench.py list
python lab_bench.py id
python lab_bench.py psu-set --channel 1 --volts 5 --amps 0.2
python lab_bench.py sweep --channel 1 --start 0 --stop 5 --step 1
python lab_bench.py lcr-read --primary C --secondary D --freq 1k --level 1 --speed FAST
python lab_bench.py dmm-read
python lab_bench.py dmm-log --seconds 30 --interval 1 --csv dmm.csv
```

LCR-метр отдельно:

```python
from drivers.ut622 import Ut622

with Ut622("ASRL7::INSTR", "UT622C") as meter:
    print(meter.idn, meter.frequencies)
    print(meter.measure(primary="C", secondary="D", frequency=1e3, level=1.0))
    meter.set_compare(True)
    meter.set_nominal(100e-9)
    meter.set_tolerance(5)
    print(meter.trigger())        # третье поле: N / 0 / 1
```

Мультиметр:

```python
from drivers.appa100 import Appa100

with Appa100("COM8", "APPA 109N") as dmm:
    reading = dmm.read()
    print(reading.mode.name, reading.value, reading.unit, reading.range_name)
```

Полный набор команд, режимов и ловушек — в `SKILL.md`; рецепты прогонов — в
`references/workflows.md`; команды LCR-метра — в `references/ut622-commands.md`, проверенные на
живом приборе наблюдения — в `references/ut622-facts.md`, `references/bench-facts.md` и
`references/appa-facts.md`; что проверено, а что нет — в разделе «Что проверено, а что нет» самого
`SKILL.md`.

## Что внутри

| Путь | Назначение |
|---|---|
| `SKILL.md` | Сам навык: правила, инвентарь, быстрый старт, ловушки, карта справочников |
| `scripts/transport.py` | PyVISA-транспорт, ошибки, нормализация ресурса, переподключение |
| `scripts/serial_link.py` | Байтовый канал через `pyserial`: чтение ровно N байт, обход отказа CH340 |
| `scripts/base.py` | `Instrument` (цикл жизни) и `ScpiDevice`: идентификация, статусы, `*SAV`/`*RCL` |
| `scripts/drivers/dp800.py` | Семейство DP800/DP800A |
| `scripts/drivers/dl3000.py` | Семейство DL3000 |
| `scripts/drivers/mso5000.py` | Семейство MSO5000 |
| `scripts/drivers/ut622.py` | Семейство UT622 (LCR-метры) |
| `scripts/drivers/appa100.py` | Семейство APPA 100 (мультиметры 107N/109N) |
| `scripts/bench.py` | Развёртка с гарантированным выключением выходов, `power_cycle` |
| `scripts/lab_bench.py` | CLI: `list`, `id`, `state`, `psu-set`, `load-set`, `sweep`, осциллограф, `lcr-*`, `dmm-*` |
| `scripts/psu_idle_probe.py` | Проверка устойчивости сетевого интерфейса источника после простоя (регресс для DP832) |
| `references/*.md` | Команды и факты по семействам, рецепты, сценарии, покрытие |
| `config/instruments.json` | Инвентарь приборов стенда |
| `docs/` | Оригинальные руководства производителей (PDF), сводка моделей, фотографии приборов, руководства пробников и мультиметра |
| `.github/workflows/ci.yml` | Офлайн-тесты и ruff при каждом push |

## Проверки

Тесты офлайновые: поднимается фейковый SCPI-сервер, а кадры мультиметра разбираются из записанных
с живого прибора ответов; железо, сеть и порты не нужны.

```powershell
cd .agents/skills/lab-bench
python -m unittest discover -s scripts -p "test_*.py" -v
```

Те же тесты и проверка раскладки навыка (`SKILL.md` в корне, frontmatter, существование
справочников, на которые ссылается навык) выполняются в CI на каждый push и pull request.

## Безопасность

Навык управляет реальным питанием испытуемого устройства, поэтому правила жёсткие:

- выход включается последним и выключается первым; сценарий оборачивается в
  `with psu.outputs_disabled():` и `with load.input_disabled():`;
- диапазон проверяется драйвером до отправки команды: DP832 молча игнорирует выход за пределы,
  DL3031A отвечает ошибкой, но уставку тоже не меняет;
- OVP/OCP по умолчанию выключены — пока они не включены, канал отдаст весь ток, на который способен;
- уставка подтверждается чтением: методы возвращают фактическое значение.

Подробности — в разделе «Жёсткие правила» файла `SKILL.md`.

## Документация производителя

В `docs/` лежат оригинальные руководства производителей: Rigol — `DP800_UserGuide.pdf`,
`DP800A_UserGuide.pdf`, `DP800_Programming_Guide.pdf`, `DL3000_User_Guide.pdf`,
`DL3000_Programming_Guide.pdf`, `MSO5000_UserGuide.pdf`, `MSO5000_ProgrammingGuide.pdf`;
для DP800 там же лежат текстовые `dp800/DP800_Release_Notes.txt` и
`dp800/DP800_Version_Instruction.txt` — история прошивок, включая замену LAN-библиотеки в
v00.01.16 (она объясняет прежние обрывы сети стендового DP832);
UNI-T — `ut622/UT622_User_Manual.pdf` (скан без текстового слоя, протокол в главе 4); Micsig —
`micsig/CP2100_User_Manual.pdf` (токовые клещи) и `micsig/DP_Series_User_Manual.pdf`
(дифференциальные пробники DP10007/DP10013/DP20003); APPA — `appa/APPA_107N_109N_User_Manual.pdf`
(ручные мультиметры 107/107N/109/109N, руководство на русском). Права на них
принадлежат производителям; в репозитории они лежат как справочник к драйверам. Сводка моделей и
семейств — `docs/README.md`.

## Лицензия

MIT, см. [LICENSE](LICENSE). Руководства производителя в `docs/` под лицензию MIT не попадают.
