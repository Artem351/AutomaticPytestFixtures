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


### Docstrings and code check
Run
```sh
tox -e lint 
```
