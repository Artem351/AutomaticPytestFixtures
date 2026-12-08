# AutomaticPytestFixtures

pip install -e .

pytest                                              # тесты плагина

pytest examples --stands-config examples/stand.yaml # демо на моках, лог в artifacts/

## QEMU и последовательная консоль

Для запуска нужен Linux-хост с `qemu-system-x86_64` и `qemu-img` в `PATH`.
Подготовьте загрузочный образ x86-64 Linux с выводом на `ttyS0` (например, с
параметром ядра `console=ttyS0`). В `examples/qemu/stand.yaml` укажите путь
к образу и его формат (`raw` или `qcow2`). Относительный путь отсчитывается
от рабочего каталога pytest.

Из корня репозитория запустите:

```sh
pytest examples/qemu --stands-config examples/qemu/stand.yaml
```

Pytest проверяет конфиг до старта виртуальной машины. Этап `qemu` создаёт
`qemu-work.qcow2` поверх исходного образа и запускает гостя с рабочим диском.
После успешной сессии pytest удаляет рабочий диск. При ошибке диск сохраняется
в каталоге прогона вместе с `qemu.stderr.log`.

Фикстура `stands` даёт доступ к `stands["qemu"].transport`. Используйте
`read(size, timeout=...)` и `write(data, timeout=...)` для обмена байтами.
Тайм-ауты задаются в секундах. При истечении срока транспорт выдаёт
`TimeoutError`. Пустой результат чтения означает конец потока.
Пример проверяет, что гостевая система выдаёт данные в последовательную консоль.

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

### Docstrings and code check
Run
```sh
tox -e lint 
```
