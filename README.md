# lab-bench — навык лабораторного стенда

[![ci](https://github.com/sergeyastakhov/lab-bench-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/sergeyastakhov/lab-bench-skill/actions/workflows/ci.yml)

Навык для агента: управление лабораторным стендом по SCPI — источники питания Rigol DP800/DP800A,
электронные нагрузки DL3000 и осциллографы MSO5000. Внутри — драйверы по семействам, справочники
команд, инвентарь приборов и рецепты прогонов: вольт-амперная характеристика, поведение на
ограничении тока, ступенчатая нагрузка, калибровка и поверка сенсора, осциллограмма и длительный лог.

К Home Assistant навык отношения не имеет: это стендовое оборудование, а не устройства умного дома.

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
- `pyvisa` и `pyvisa-py` — из `requirements.txt`:

  ```powershell
  pip install -r .agents/skills/lab-bench/requirements.txt
  ```

- Сеть до приборов: raw socket `TCPIP0::<ip>::5555::SOCKET`, VXI-11 `INSTR`, USB-TMC или serial —
  драйвер работает через PyVISA и не содержит собственного сокета.
- Сами приборы: без них работают только офлайн-тесты и просмотр инвентаря (`lab_bench.py list`).

## Инвентарь приборов

`config/instruments.json` — единственное место, где записаны адреса и модели. Драйверы адресов не
содержат, поэтому один и тот же код обслуживает разные стенды.

```json
{
  "defaults": {"psu": "dp832", "load": "dl3031a", "scope": "mso5074"},
  "instruments": {
    "dp832": {
      "driver": "dp800",
      "model": "DP832",
      "resource": "TCPIP0::192.168.1.90::5555::SOCKET",
      "timeout": 3.0,
      "description": "Rigol DP832"
    }
  }
}
```

Перед первым запуском на своём стенде замените `resource` и `model` на свои. Поля и порядок
добавления нового прибора — `config/README.md`.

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
```

Полный набор команд, режимов и ловушек — в `SKILL.md`; рецепты прогонов — в
`references/workflows.md`; что проверено на живых приборах, а что нет — в
`references/bench-facts.md` и в разделе «Что проверено, а что нет» самого `SKILL.md`.

## Что внутри

| Путь | Назначение |
|---|---|
| `SKILL.md` | Сам навык: правила, инвентарь, быстрый старт, ловушки, карта справочников |
| `scripts/transport.py` | PyVISA-транспорт, ошибки, нормализация ресурса, переподключение |
| `scripts/base.py` | `ScpiDevice`: идентификация, статусы, `*SAV`/`*RCL` |
| `scripts/drivers/dp800.py` | Семейство DP800/DP800A |
| `scripts/drivers/dl3000.py` | Семейство DL3000 |
| `scripts/drivers/mso5000.py` | Семейство MSO5000 |
| `scripts/bench.py` | Развёртка с гарантированным выключением выходов, `power_cycle` |
| `scripts/lab_bench.py` | CLI: `list`, `id`, `state`, `psu-set`, `load-set`, `sweep`, осциллограф |
| `scripts/psu_idle_probe.py` | Через сколько секунд простоя пропадает сетевой интерфейс источника |
| `references/*.md` | Команды и факты по семействам, рецепты, сценарии, покрытие |
| `config/instruments.json` | Инвентарь приборов стенда |
| `docs/` | Оригинальные руководства Rigol (PDF) и сводка моделей |
| `.github/workflows/ci.yml` | Офлайн-тесты и ruff при каждом push |

## Проверки

Тесты офлайновые: поднимается фейковый SCPI-сервер, железо и сеть не нужны.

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

В `docs/` лежат оригинальные руководства Rigol: `DP800_UserGuide.pdf`, `DP800A_UserGuide.pdf`,
`DP800_Programming_Guide.pdf`, `DL3000_User_Guide.pdf`, `DL3000_Programming_Guide.pdf`,
`MSO5000_UserGuide.pdf`, `MSO5000_ProgrammingGuide.pdf`. Права на них принадлежат производителю;
в репозитории они лежат как справочник к драйверам. Сводка моделей и семейств — `docs/README.md`.

## Лицензия

MIT, см. [LICENSE](LICENSE). Руководства производителя в `docs/` под лицензию MIT не попадают.
