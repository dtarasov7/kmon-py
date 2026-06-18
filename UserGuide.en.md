# kmon_py User Guide (EN)

## 1. What this tool does

`kmon_py` is a Python 3 utility for:

- managing Linux kernel modules
- monitoring kernel activity (`dmesg`)
- inspecting module metadata (`modinfo`)

The entire implementation is a single file:

- [`kmon_py.py`](/home/devuser/kmonpy/kmon_py.py)

## 2. Installation and prerequisites

No package installation is required if Python 3 is already present.

Requirements:

- Linux
- Python 3.8+
- available commands in `PATH`: `dmesg`, `modprobe`, `insmod`, `rmmod`, `modinfo`

Optional:

- root privileges (needed for most write operations on kernel/module state)

Quick check:

```bash
python3 /home/devuser/kmonpy/kmon_py.py --help
```

## 3. Running modes

### 3.1 Interactive mode (TUI)

```bash
python3 /home/devuser/kmonpy/kmon_py.py tui
```

The screen has 3 panels:

- modules list
- module info
- kernel logs

### 3.2 Non-interactive mode (CLI)

Useful for scripting and automation.

```bash
python3 /home/devuser/kmonpy/kmon_py.py list --sort name
python3 /home/devuser/kmonpy/kmon_py.py info nf_conntrack
```

## 4. Global options

These options are accepted in top-level mode and for `tui`/`list` subcommands.

| Option | Description | Default |
|---|---|---|
| `-t, --tickrate <ms>` | TUI refresh interval in milliseconds | `500` |
| `--sort {none,name,size,dependent}` | Module sorting mode | `none` |
| `-r, --reverse` | Reverse sorted order | `false` |
| `-E, --regex` | Treat query as regex | `false` |
| `-q, --query <text>` | Initial module filter query | empty |
| `-c, --color <value>` | Main UI color (name or hex RGB) | `darkgray` |
| `-a, --accent-color <value>` | Accent UI color (name or hex RGB) | `white` |
| `-u, --unicode` | Enable Unicode symbols in block titles | `false` |

Examples:

```bash
python3 /home/devuser/kmonpy/kmon_py.py tui --sort size -r
python3 /home/devuser/kmonpy/kmon_py.py list -E -q '^nf'
python3 /home/devuser/kmonpy/kmon_py.py tui -c 4a7da7 -a ffcc00 -u
```

## 5. CLI command reference

### 5.1 List modules

```bash
python3 /home/devuser/kmonpy/kmon_py.py list [--sort ...] [-r] [-E] [-q ...]
```

Example:

```bash
python3 /home/devuser/kmonpy/kmon_py.py list --sort dependent
```

### 5.2 Show module metadata

```bash
python3 /home/devuser/kmonpy/kmon_py.py info <module_or_ko_path>
```

Example:

```bash
python3 /home/devuser/kmonpy/kmon_py.py info nf_conntrack
```

### 5.3 Load module

```bash
python3 /home/devuser/kmonpy/kmon_py.py load <module_or_ko_path>
```

Behavior:

- if input looks like `.ko` file/path -> uses `insmod`
- otherwise -> tries `modprobe`, fallback to `insmod <name>.ko`

### 5.4 Unload module

```bash
python3 /home/devuser/kmonpy/kmon_py.py unload <module_name>
```

Behavior:

- tries `modprobe -r`
- fallback to `rmmod`

### 5.5 Reload module

```bash
python3 /home/devuser/kmonpy/kmon_py.py reload <module_name>
```

Sequence:

- unload
- load

### 5.6 Blacklist module

```bash
python3 /home/devuser/kmonpy/kmon_py.py blacklist <module_name> [--file <path>]
```

Default file:

- `/etc/modprobe.d/blacklist-kmonpy.conf`

Added lines:

- `blacklist <module>`
- `install <module> /bin/false`

### 5.7 Show or follow logs

```bash
python3 /home/devuser/kmonpy/kmon_py.py logs [-n <lines>] [--follow] [--clear]
```

Examples:

```bash
python3 /home/devuser/kmonpy/kmon_py.py logs -n 100
python3 /home/devuser/kmonpy/kmon_py.py logs --follow
python3 /home/devuser/kmonpy/kmon_py.py logs --clear -n 20
```

### 5.8 Clear kernel ring buffer

```bash
python3 /home/devuser/kmonpy/kmon_py.py clear-logs
```

### 5.9 Compatibility sort command

```bash
python3 /home/devuser/kmonpy/kmon_py.py sort -n
python3 /home/devuser/kmonpy/kmon_py.py sort -s
python3 /home/devuser/kmonpy/kmon_py.py sort -d
```

## 6. TUI key bindings

| Key | Action |
|---|---|
| `q`, `Esc` | Quit |
| `?`, `F1` | Help popup |
| `h/l`, `Left/Right` | Switch between blocks |
| `j/k`, `Up/Down` | Scroll selected block |
| `alt-j/alt-k` | Smooth scroll selected block |
| `alt-h/alt-l` | Scroll logs left/right |
| `g`, `ctrl-t`, `Home` | Jump to top of module list |
| `G`, `ctrl-b`, `End` | Jump to bottom of module list |
| `/`, `s`, `Enter` | Set search query |
| `E` | Toggle regex search mode |
| `S` | Cycle sort mode |
| `R` | Toggle reverse order |
| `+`, `i`, `Insert` | Schedule load command |
| `-`, `u`, `Backspace` | Schedule unload command |
| `ctrl-r`, `alt-r` | Schedule reload command |
| `x`, `b`, `Delete` | Schedule blacklist command |
| `ctrl-l`, `ctrl-u`, `alt-c` | Schedule ring buffer clear |
| `y / n` | Execute or cancel pending command |
| `d`, `alt-d` | Show dependent modules in info panel |
| `1..9` | Jump to dependent module index |
| `m`, `o` | Open options menu |
| `c / v` | Copy or paste |
| `alt-e / alt-s` | Expand/shrink selected block |
| `ctrl-x` | Rotate block positions |
| `\`, `Tab`, `BackTab` | Switch kernel info field |
| `PgUp/PgDn` | Scroll logs |
| `<`, `>` | Scroll module info |
| `r` | Manual refresh |

## 7. Typical workflows

Inspect all modules sorted by memory usage:

```bash
python3 /home/devuser/kmonpy/kmon_py.py list --sort size
```

Find netfilter-related modules:

```bash
python3 /home/devuser/kmonpy/kmon_py.py list -E -q '^nf'
```

Check metadata before unload:

```bash
python3 /home/devuser/kmonpy/kmon_py.py info <module_name>
python3 /home/devuser/kmonpy/kmon_py.py unload <module_name>
```

## 8. Permissions and safety

- Loading/unloading/reloading and blacklisting usually require root.
- `dmesg` read access can be restricted (`Operation not permitted`).
- In TUI mode, command failures are shown in the status line.
- In CLI mode, errors are printed to `stderr` and command exits non-zero.

## 9. Troubleshooting

`dmesg` permission error:

- run command as root
- or change kernel logging access policy according to your security requirements

`modprobe`/`insmod` command not found:

- install `kmod` package for your distribution

TUI does not start:

- ensure your terminal is interactive (`isatty`)
- run in a standard shell terminal, not in a non-interactive pipeline
