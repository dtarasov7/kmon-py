# kmon_py

`kmon_py` is a Python 3 analogue of `kmon` for managing Linux kernel modules and monitoring kernel activity.

The implementation is intentionally delivered as a single file:

- [`kmon_py.py`](/home/devuser/kmonpy/kmon_py.py)

## Main capabilities

- Interactive terminal UI (TUI) with modules, `modinfo`, and `dmesg` panels.
- Block-focused navigation (`h/l`, arrows), block resize (`alt-e/alt-s`), and block position rotation (`ctrl-x`).
- Options menu (`m/o`) and pending command execution flow with `y/n`.
- Module list from `/proc/modules` with search, regex mode, sorting, and reverse ordering.
- Module operations: load, unload, reload, and blacklist.
- Kernel ring buffer management (`dmesg --clear`).
- Copy/paste support with internal clipboard and external clipboard fallback.
- UI color customization (`--color`, `--accent-color`) and Unicode symbols (`--unicode`).
- Automation-friendly CLI subcommands: `list`, `info`, `load`, `unload`, `reload`, `blacklist`, `logs`, `clear-logs`.

## Requirements

- Linux system
- Python 3.8+ (works with standard library only)
- Utilities in `PATH`: `dmesg`, `modprobe`, `insmod`, `rmmod`, `modinfo`

## Quick start

```bash
cd /home/devuser/kmonpy
python3 kmon_py.py --help
python3 kmon_py.py tui
```

Examples:

```bash
python3 kmon_py.py list --sort size
python3 kmon_py.py list -E -q '^nf'
python3 kmon_py.py info nf_conntrack
python3 kmon_py.py load dummy
python3 kmon_py.py unload dummy
python3 kmon_py.py logs -n 50
python3 kmon_py.py logs --follow
```

## Documentation

- Detailed user guide (English): [`UserGuide.en.md`](/home/devuser/kmonpy/UserGuide.en.md)
- Подробное руководство (Русский): [`UserGuide.ru.md`](/home/devuser/kmonpy/UserGuide.ru.md)

## Notes

- Most module-changing operations require root privileges.
- On many systems, reading `dmesg` also requires elevated privileges.
- If an operation fails because of permissions, run the command as root (or with `sudo`).
