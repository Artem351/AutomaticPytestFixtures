# AutomaticPytestFixtures

Плагин `pytest-stands` готовит один стенд на группу тестов, выполняет проверки
в порядке YAML и освобождает ресурсы в обратном порядке. Один и тот же тест
работает с Linux в QEMU и на плате с UART.

```python
def test_kernel_is_linux(shell):
    assert shell.run("uname -s").check().output.strip() == "Linux"
```

## Быстрый старт

Из корня проекта на Python 3.10+ выполните

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[serial]'
python -m pytest examples -v --stands-config examples/stand.yaml
```

Ожидаются два успешных теста. Чтобы проверить привязки и увидеть список тестов
до обращения к оборудованию, добавьте `--collect-only`. В заголовке pytest
покажет DUT, этапы по порядку и каталог артефактов. Оборудование не требуется. Без
`--stands-config` плагин не поднимает стенд. Тесты самого пакета запускаются
командой `python -m pytest`.

## Сценарии

Подставьте путь из таблицы в команду
`python -m pytest examples -v -s --stands-config ПУТЬ`.
Собирайте весь каталог `examples`, поскольку часть сценариев использует тесты из разных подкаталогов.

| Конфигурация | Что показывает |
| --- | --- |
| [stand.yaml](examples/stand.yaml) | Питание, развёртывание, запуск сервиса и очистка на моках |
| [failure.yaml](examples/demo/failure.yaml) | Запланированная ошибка запуска сервиса, пропуск второго теста и очистка. Код выхода 1 |
| [invalid.yaml](examples/demo/invalid.yaml) | Неверная привязка оболочки. Отказ до запуска стенда, код выхода 4 |
| [QEMU с паролем](examples/qemu/stand.yaml) | Рабочий диск, вход, проверка Linux, файла и кода возврата |
| [QEMU с автовходом](examples/qemu/autologin.yaml) | Задайте образ и замените `ready_text` на точный фрагмент приглашения оболочки после загрузки |
| [UART с открытой оболочкой](examples/riscv/smoke.yaml) | Те же четыре проверки, что при автовходе QEMU |
| [UART с паролем](examples/riscv/login.yaml) | Те же проверки с входом через `console_login`. После открытия порта должно появиться приглашение `login:` |
| [Нагрузка RISC-V](examples/riscv/stand.yaml) | Проверка архитектуры и 15 секунд нагрузки через stress-ng |

Для сравнения платформ запустите `autologin.yaml` и `smoke.yaml`.
В обоих случаях работают одни и те же Python-функции. Сравните `inventory.txt`
в каталогах двух прогонов. Там записаны версия ядра, архитектура, номера активных
CPU, объём памяти и блочные устройства. Нужны Linux с procfs, sysfs, доступ на
запись в /tmp и стандартные команды shell.

## Демо stress-ng на Banana Pi и QEMU

Один и тот же `test_cpu_smoke` выводит архитектуру и запускает один CPU-воркер
с целевой нагрузкой 10% на 2 секунды. Загрузка гостя занимает дополнительное время.
Это быстрая проверка запуска нагрузки. Для сравнения производительности она не подходит.

До демонстрации выполните `stress-ng --version` на плате и внутри гостевого Linux.
Если нужно, установите пакет заранее (Debian/Ubuntu: `sudo apt install stress-ng`).
Для QEMU сохраните пакет в базовом образе до запуска теста. Плагин создаёт временный
диск без сети. Команды ниже запускайте из корня проекта после установки плагина.

**Banana Pi, PowerShell.** Укажите фактический COM-порт в копии YAML.
Оставьте оболочку Linux открытой, закройте PuTTY, чтобы освободить порт.

```powershell
python -m serial.tools.list_ports
Copy-Item examples/demo/stress-banana-pi.yaml "$env:TEMP/banana-demo.yaml"
notepad "$env:TEMP/banana-demo.yaml"
python -m pytest examples/demo/test_cpu_smoke.py -v -s --stands-config "$env:TEMP/banana-demo.yaml"
```

**QEMU, Linux или WSL.** Нужны qemu-system-x86_64, qemu-img и образ
`linux.qcow2` с консолью на ttyS0. Для входа под root в Bash выполните

```bash
read -rsp 'DUT password: ' DUT_PASSWORD
export DUT_PASSWORD
python -m pytest examples/demo/test_cpu_smoke.py -v -s --stands-config examples/demo/stress-qemu.yaml
unset DUT_PASSWORD
```

Для образа с автовходом используйте `examples/demo/stress-qemu-autologin.yaml`
и подставьте в `ready_text` приглашение оболочки гостя. Пароль не нужен.
Метрики и код возврата смотрите в `stress-ng.log` в каталоге прогона.

## Как составить YAML

```yaml
dut: {type: bpi-f3}
stages:
  - layer: hardware
    type: serial_console
    name: uart
    params: {port: /dev/ttyUSB0, baudrate: 115200}
    retries: 1
  - layer: linux
    type: console_login
    inputs: {console: uart}
    params: {user: root, password_env: DUT_PASSWORD}
bindings: {shell: console_login}
tests:
  - examples/qemu/test_console.py::test_kernel_is_linux
  - nodeid: examples/tests/test_inventory.py::test_inventory
    bindings: {shell: console_login}
timeouts: {command: 30, step: 360, cleanup: 60}
```

1. Выберите `dut.type` и перечислите этапы в порядке подготовки. Сначала
   `hardware`, затем `linux`. Имя этапа по умолчанию совпадает с типом.
   Для двух экземпляров одного типа задайте разные `name`.
2. В `params` укажите параметры адаптера. В `inputs` свяжите вход этапа с
   именем уже подготовленного поставщика. Например, `console: uart` передаёт
   этапу входа именно эту консоль.
3. В `bindings.shell` задайте источник оболочки для тестов. При открытой
   оболочке удалите этап входа и привяжите `shell` напрямую к `uart`.
   Фикстура `stands` возвращает этапы по именам, `artifacts_dir` — путь для файлов теста.
4. В `tests` перечислите идентификаторы pytest. Запись с `nodeid` позволяет
   выбрать другой источник оболочки для одного теста. В примере явно повторён
   выбор группы. При пересечении селекторов действует первое совпадение.
5. Все интервалы задаются в секундах. Параметр этапа `command_timeout` имеет
   приоритет над `timeouts.command`. Бюджет `step` включает повторы. Этап
   `serial_console` поддерживает от 0 до 3 дополнительных попыток открытия
   порта. По умолчанию повторов нет. Пароль повторно не отправляется.
   У каждого завершающего этапа отдельный бюджет `cleanup`. Блокирующий код
   должен сам учитывать оставшееся время.

## Диагностика

Каждый запуск получает каталог в `artifacts/`. Другой путь можно указать через
`--stands-artifacts`. При ошибке подготовки или теста оставшиеся тесты группы
пропускаются. Проверьте события очистки в конце `run.log`.

| Файл | Содержимое |
| --- | --- |
| `config.applied.yaml` | Копия исходной конфигурации |
| `run.log` | Этапы, повторы, тесты, команды, коды возврата и очистка |
| `console.log` | Команды TX и полученный вывод RX, включая частичный при обрыве связи с временем UTC и именем консоли |
| `inventory.txt`, `stress-ng.log` | Данные соответствующих тестов |

```text
2026-12-16T05:30:01.123Z [uart] TX > uname -s
2026-12-16T05:30:01.145Z [uart] RX < Linux
```

Журнал консоли содержит обмен на уровне shell. Ввод пароля, загрузочный поток
и сырые байты порта туда не записываются. Не передавайте секреты аргументами
команд. Перед передачей артефактов проверьте файлы, которые создают сами тесты.


## QEMU и последовательная консоль

Для запуска нужен Linux-хост с `qemu-system-x86_64` и `qemu-img` в `PATH`.
Подготовьте загрузочный образ x86-64 Linux с выводом на `ttyS0` (например, с
параметром ядра `console=ttyS0`). В `examples/qemu/stand.yaml` укажите путь
к образу и его формат (`raw` или `qcow2`). Относительный путь отсчитывается
от рабочего каталога pytest.

Пароль в YAML не пишется. Этап `console_login` берёт его из переменной
окружения, имя которой указано в `password_env`, и маскирует его в логах.
Из корня репозитория запустите:

```sh
read -rs DUT_PASSWORD
export DUT_PASSWORD
pytest examples/qemu --stands-config examples/qemu/stand.yaml
```

Pytest проверяет конфиг до старта виртуальной машины, в том числе что
переменная с паролем задана. Этап `qemu` создаёт
`qemu-work.qcow2` поверх исходного образа и запускает гостя с рабочим диском.
После успешной сессии pytest удаляет рабочий диск. При ошибке диск сохраняется
в каталоге прогона вместе с `qemu.stderr.log`.

Консоль гостя подключена через PTY. Этап `console_login` ждёт приглашение
`login:` (не дольше `boot_timeout`, по умолчанию 300 с), вводит `user` и пароль
и проверяет, что shell отвечает. Если войти не удалось, этап завершается
ошибкой `LoginError`. Фикстура `stands` даёт:

- `stands["console_login"].shell` (тот же объект, что `stands["qemu"].shell`)
  выполняет команды: `shell.run("uname -a").output`. Тайм-аут команды задаётся
  параметром `command_timeout` этапа `qemu` (по умолчанию 30 с), при истечении
  бросается `CommandTimeout`.
- `stands["qemu"].transport` даёт сырые байты консоли: `read(timeout=...)`,
  `read_until(pattern, timeout=...)`, `write(data)`. Если данные не пришли,
  бросается `TtyTimeout`, если QEMU закрыл консоль, то `TtyClosed`.

Тесты примера проверяют ядро гостя, запись и чтение файла и код возврата команды.

Сквозные проверки готовности первого этапа лежат в `tests/test_qemu_e2e.py`.
Без QEMU они пропускаются. Для запуска на настоящей машине задайте:

```sh
export STANDS_QEMU_IMAGE=/путь/к/образу.qcow2  # консоль на ttyS0
export STANDS_QEMU_FORMAT=qcow2                # или raw
export STANDS_QEMU_USER=root
read -rs DUT_PASSWORD
export DUT_PASSWORD
pytest tests/test_qemu_e2e.py -v
```

## RISC-V и stress-ng через UART

Пример в `examples/riscv` рассчитан на Linux RISC-V 64-bit, например на Banana Pi BPI-F3.
Плату включают отдельно. Подключите USB–TTL адаптер к Mac через USB-C → USB-A, если у Mac только USB-C.
Для UART нужны GND, RX и TX с уровнем 3,3 В. Питание платы от USB–TTL не подключайте.

1. На Mac найдите устройство через `ls /dev/cu.*` после подключения адаптера.
   Откройте его командой `screen /dev/cu.usbserial-0001 115200`, подставив свой порт.
   Нажмите Enter и войдите в Linux платы.
2. На плате выполните `uname -m` и `command -v stress-ng`.
   Ожидается `riscv64` и путь до утилиты. Если утилиты нет и система на microSD,
   установите её через пакетный менеджер установленного образа.
   Для Debian или совместимого образа с доступным пакетом используйте
   `sudo apt update && sudo apt install stress-ng`.
   Проверьте носитель корневой ФС командами `findmnt -no SOURCE /` и `lsblk` перед установкой.
3. Закройте `screen` комбинацией Ctrl+A, затем строчной `k` и подтвердите закрытие.
   Оставьте плату включённой и не выходите из оболочки командой `exit`.
4. В корне проекта на Mac с Python 3.10+ выполните:

   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install -e '.[serial]'
   cp examples/riscv/stand.yaml /tmp/riscv-stand.yaml
   nano /tmp/riscv-stand.yaml
   python -m pytest -v -s examples/riscv --stands-config /tmp/riscv-stand.yaml
   ```

   В копии YAML укажите свой `params.port`. Скорость и тайм-аут команды также задаются в YAML.

При успехе pytest покажет две проверки `PASSED` и метрики короткого прогона stress-ng
с двумя CPU-воркерами. Вывод команды и её код завершения сохраняются в
`artifacts/<время>/stress-ng.log`. Другую Linux RISC-V плату с UART можно подключить к тому же
сценарию, указав её тип и параметры порта в YAML. Тесты получают Shell от этапа
с именем `dut_shell` и не открывают порт сами.


## Как добавить плату и собственный этап

Если на плате уже есть последовательная консоль, скопируйте
`examples/riscv/smoke.yaml`, укажите модель в `dut.type`, порт и скорость.
Для нового способа подключения опишите адаптер в отдельном установленном пакете.
Ниже приведён пример платы, консоль которой доступна через локальный TCP-мост.
Мост должен быть запущен заранее, а Linux должен быть готов к приёму команд.

```python
# lab_stages.py
from pydantic import Field

from pytest_stands.config.models import Layer
from pytest_stands.layers.base import Stage, StageParams
from pytest_stands.shell import TtyShell
from pytest_stands.transport import SocketTty


class BridgeParams(StageParams):
    port: int = Field(strict=True, ge=1, le=65535)


class Bridge(Stage):
    layer = Layer.hardware
    dut_types = ("lab-board",)
    params_model = BridgeParams
    provides = ("console", "shell")
    tty = None

    def setup(self):
        self.tty = SocketTty("127.0.0.1", self.params.port, connect_timeout=self.remaining(5))
        self.tty.open()
        self.shell = TtyShell(self.tty, log=self.log, source=self.instance_name)

    def teardown(self):
        if self.tty is not None:
            self.tty.close()


class CheckKernel(Stage):
    layer = Layer.linux
    needs = ("shell",)

    def setup(self):
        shell = self.inputs["shell"].shell
        kernel = shell.run("uname -s", timeout=self.remaining(5)).check()
        if kernel.output.strip() != "Linux":
            raise RuntimeError("Ожидался Linux")

    def teardown(self):
        pass  # Проверка не меняет состояние платы.
```

Добавьте в `pyproject.toml` пакета адаптеров и установите его в то же окружение.

```toml
[project.entry-points."pytest_stands.stages"]
bridge = "lab_stages:Bridge"
check_kernel = "lab_stages:CheckKernel"
```

Теперь этапы доступны по именам из entry points.

```yaml
dut: {type: lab-board}
stages:
  - {layer: hardware, type: bridge, params: {port: 4555}}
  - {layer: linux, type: check_kernel, inputs: {shell: bridge}}
bindings: {shell: bridge}
tests: [examples/tests/test_inventory.py::test_inventory]
```

`provides` объявляет интерфейсы адаптера, `needs` перечисляет обязательные входы.
Для `shell` нужен объект с методом `run`, для `console` этап входа ожидает
`stage.shell.tty`. Проверка YAML сверяет имена интерфейсов. Реализацию методов
проверяйте на адаптере. Освобождайте только свои ресурсы и учитывайте, что
`teardown` вызывается и при частично выполненном `setup`.
