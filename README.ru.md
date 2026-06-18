# kmon_py

`kmon_py` это аналог `kmon` на Python 3 для управления модулями ядра Linux и мониторинга активности ядра.

Реализация специально сделана одним файлом:

- [`kmon_py.py`](/home/devuser/kmonpy/kmon_py.py)

## Основные возможности

- Интерактивный TUI-режим с панелями модулей, `modinfo` и `dmesg`.
- Навигация по фокусу блоков (`h/l`, стрелки), изменение размеров (`alt-e/alt-s`) и ротация блоков (`ctrl-x`).
- Меню опций (`m/o`) и подтверждение отложенных команд через `y/n`.
- Список модулей из `/proc/modules` с поиском, regex-поиском, сортировкой и реверсом.
- Операции с модулями: загрузка, выгрузка, перезагрузка и blacklist.
- Очистка ring buffer ядра (`dmesg --clear`).
- Copy/paste с внутренним буфером и fallback на системный буфер обмена.
- Настройка цветов UI (`--color`, `--accent-color`) и Unicode-символов (`--unicode`).
- CLI-подкоманды для автоматизации: `list`, `info`, `load`, `unload`, `reload`, `blacklist`, `logs`, `clear-logs`.

## Требования

- Linux
- Python 3.8+ (используется только стандартная библиотека)
- Утилиты в `PATH`: `dmesg`, `modprobe`, `insmod`, `rmmod`, `modinfo`

## Быстрый старт

```bash
cd /home/devuser/kmonpy
python3 kmon_py.py --help
python3 kmon_py.py tui
```

Примеры:

```bash
python3 kmon_py.py list --sort size
python3 kmon_py.py list -E -q '^nf'
python3 kmon_py.py info nf_conntrack
python3 kmon_py.py load dummy
python3 kmon_py.py unload dummy
python3 kmon_py.py logs -n 50
python3 kmon_py.py logs --follow
```

## Документация

- Подробное руководство (EN): [`UserGuide.en.md`](/home/devuser/kmonpy/UserGuide.en.md)
- Подробное руководство (RU): [`UserGuide.ru.md`](/home/devuser/kmonpy/UserGuide.ru.md)

## Важные замечания

- Большинство операций изменения модулей требуют root-права.
- На многих системах чтение `dmesg` также ограничено правами.
- Если команда завершилась ошибкой прав доступа, запустите ее от root (или через `sudo`).
