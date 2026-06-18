# Руководство пользователя kmon_py (RU)

## 1. Назначение утилиты

`kmon_py` это утилита на Python 3 для:

- управления модулями ядра Linux
- мониторинга активности ядра (`dmesg`)
- просмотра метаданных модулей (`modinfo`)

Весь код находится в одном файле:

- [`kmon_py.py`](/home/devuser/kmonpy/kmon_py.py)

## 2. Установка и требования

Отдельная установка не нужна, если уже есть Python 3.

Требования:

- Linux
- Python 3.8+
- доступные команды в `PATH`: `dmesg`, `modprobe`, `insmod`, `rmmod`, `modinfo`

Опционально:

- root-права (обычно нужны для операций изменения состояния модулей/ядра)

Быстрая проверка:

```bash
python3 /home/devuser/kmonpy/kmon_py.py --help
```

## 3. Режимы работы

### 3.1 Интерактивный режим (TUI)

```bash
python3 /home/devuser/kmonpy/kmon_py.py tui
```

На экране три панели:

- список модулей
- информация о модуле
- логи ядра

### 3.2 Неинтерактивный режим (CLI)

Подходит для скриптов и автоматизации.

```bash
python3 /home/devuser/kmonpy/kmon_py.py list --sort name
python3 /home/devuser/kmonpy/kmon_py.py info nf_conntrack
```

## 4. Глобальные опции

Эти опции поддерживаются в верхнем уровне и для подкоманд `tui`/`list`.

| Опция | Описание | По умолчанию |
|---|---|---|
| `-t, --tickrate <ms>` | Интервал обновления TUI в миллисекундах | `500` |
| `--sort {none,name,size,dependent}` | Режим сортировки списка модулей | `none` |
| `-r, --reverse` | Реверс сортированного списка | `false` |
| `-E, --regex` | Интерпретировать запрос как regex | `false` |
| `-q, --query <text>` | Начальный фильтр по имени модуля | пусто |
| `-c, --color <value>` | Основной цвет UI (имя или hex RGB) | `darkgray` |
| `-a, --accent-color <value>` | Акцентный цвет UI (имя или hex RGB) | `white` |
| `-u, --unicode` | Включить Unicode-символы в заголовках | `false` |

Примеры:

```bash
python3 /home/devuser/kmonpy/kmon_py.py tui --sort size -r
python3 /home/devuser/kmonpy/kmon_py.py list -E -q '^nf'
python3 /home/devuser/kmonpy/kmon_py.py tui -c 4a7da7 -a ffcc00 -u
```

## 5. Справка по CLI-командам

### 5.1 Список модулей

```bash
python3 /home/devuser/kmonpy/kmon_py.py list [--sort ...] [-r] [-E] [-q ...]
```

Пример:

```bash
python3 /home/devuser/kmonpy/kmon_py.py list --sort dependent
```

### 5.2 Информация о модуле

```bash
python3 /home/devuser/kmonpy/kmon_py.py info <module_or_ko_path>
```

Пример:

```bash
python3 /home/devuser/kmonpy/kmon_py.py info nf_conntrack
```

### 5.3 Загрузка модуля

```bash
python3 /home/devuser/kmonpy/kmon_py.py load <module_or_ko_path>
```

Поведение:

- если аргумент похож на `.ko` файл/путь -> используется `insmod`
- иначе -> сначала `modprobe`, при ошибке fallback на `insmod <name>.ko`

### 5.4 Выгрузка модуля

```bash
python3 /home/devuser/kmonpy/kmon_py.py unload <module_name>
```

Поведение:

- сначала `modprobe -r`
- fallback на `rmmod`

### 5.5 Перезагрузка модуля

```bash
python3 /home/devuser/kmonpy/kmon_py.py reload <module_name>
```

Последовательность:

- выгрузка
- загрузка

### 5.6 Blacklist модуля

```bash
python3 /home/devuser/kmonpy/kmon_py.py blacklist <module_name> [--file <path>]
```

Файл по умолчанию:

- `/etc/modprobe.d/blacklist-kmonpy.conf`

Добавляемые строки:

- `blacklist <module>`
- `install <module> /bin/false`

### 5.7 Просмотр и слежение за логами

```bash
python3 /home/devuser/kmonpy/kmon_py.py logs [-n <lines>] [--follow] [--clear]
```

Примеры:

```bash
python3 /home/devuser/kmonpy/kmon_py.py logs -n 100
python3 /home/devuser/kmonpy/kmon_py.py logs --follow
python3 /home/devuser/kmonpy/kmon_py.py logs --clear -n 20
```

### 5.8 Очистка ring buffer

```bash
python3 /home/devuser/kmonpy/kmon_py.py clear-logs
```

### 5.9 Совместимая команда сортировки

```bash
python3 /home/devuser/kmonpy/kmon_py.py sort -n
python3 /home/devuser/kmonpy/kmon_py.py sort -s
python3 /home/devuser/kmonpy/kmon_py.py sort -d
```

## 6. Горячие клавиши TUI

| Клавиша | Действие |
|---|---|
| `q`, `Esc` | Выход |
| `?`, `F1` | Окно помощи |
| `h/l`, `Left/Right` | Переключение между блоками |
| `j/k`, `Up/Down` | Прокрутка выбранного блока |
| `alt-j/alt-k` | Плавная прокрутка выбранного блока |
| `alt-h/alt-l` | Горизонтальная прокрутка логов |
| `g`, `ctrl-t`, `Home` | Переход к началу списка модулей |
| `G`, `ctrl-b`, `End` | Переход к концу списка модулей |
| `/`, `s`, `Enter` | Ввод строки поиска |
| `E` | Включить/выключить regex-поиск |
| `S` | Переключить режим сортировки |
| `R` | Включить/выключить реверс порядка |
| `+`, `i`, `Insert` | Поставить загрузку модуля в очередь |
| `-`, `u`, `Backspace` | Поставить выгрузку модуля в очередь |
| `ctrl-r`, `alt-r` | Поставить перезагрузку модуля в очередь |
| `x`, `b`, `Delete` | Поставить blacklist в очередь |
| `ctrl-l`, `ctrl-u`, `alt-c` | Поставить очистку ring buffer в очередь |
| `y / n` | Выполнить или отменить отложенную команду |
| `d`, `alt-d` | Показать зависимые модули в панели информации |
| `1..9` | Перейти к зависимому модулю по индексу |
| `m`, `o` | Открыть меню опций |
| `c / v` | Копировать или вставить |
| `alt-e / alt-s` | Расширить/сузить выбранный блок |
| `ctrl-x` | Ротация позиций блоков |
| `\`, `Tab`, `BackTab` | Переключение поля информации о ядре |
| `PgUp/PgDn` | Прокрутка панели логов |
| `<`, `>` | Прокрутка панели информации о модуле |
| `r` | Ручное обновление всех панелей |

## 7. Типовые сценарии

Показать модули, отсортированные по объему памяти:

```bash
python3 /home/devuser/kmonpy/kmon_py.py list --sort size
```

Найти модули netfilter:

```bash
python3 /home/devuser/kmonpy/kmon_py.py list -E -q '^nf'
```

Проверить метаданные перед выгрузкой:

```bash
python3 /home/devuser/kmonpy/kmon_py.py info <module_name>
python3 /home/devuser/kmonpy/kmon_py.py unload <module_name>
```

## 8. Права и безопасность

- Для загрузки/выгрузки/перезагрузки и blacklist обычно нужны root-права.
- Чтение `dmesg` может быть ограничено (`Operation not permitted`).
- В TUI ошибки показываются в строке статуса.
- В CLI ошибки выводятся в `stderr`, код возврата неуспешный.

## 9. Диагностика проблем

Ошибка прав при `dmesg`:

- запустите команду от root
- или скорректируйте политику доступа к журналу ядра по требованиям безопасности

`modprobe`/`insmod` не найден:

- установите пакет `kmod` в вашей системе

TUI не запускается:

- убедитесь, что терминал интерактивный (`isatty`)
- запускайте в обычной shell-сессии, а не в неинтерактивном пайплайне
