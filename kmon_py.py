#!/usr/bin/env python3
"""
kmon_py: Python utility for managing Linux kernel modules and monitoring kernel
activities.

The script provides:
1) Interactive terminal UI (TUI) based on curses.
2) CLI subcommands for automation-friendly workflows.
"""

from __future__ import annotations

import argparse
import curses
import re
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Sequence

__VERSION__ = "1.0.0"
__AUTHOR__ = "Tarasov Dmitry"


SORT_CHOICES = ("none", "name", "size", "dependent")
DEFAULT_TICKRATE_MS = 500
DEFAULT_LOG_LINES = 200
DEFAULT_BLACKLIST_FILE = "/etc/modprobe.d/blacklist-kmonpy.conf"

DMESG_READ_COMMANDS = (
    ("dmesg", "--kernel", "--human", "--ctime", "--color=never"),
    ("dmesg", "--kernel", "--ctime"),
    ("dmesg",),
)

DMESG_FOLLOW_COMMANDS = (
    ("dmesg", "--follow", "--human", "--ctime", "--color=never"),
    ("dmesg", "--follow", "--ctime"),
    ("dmesg", "-w"),
)

HELP_LINES = (
    "right/left, h/l  Switch between blocks",
    "up/down, j/k     Scroll current block",
    "alt-j/alt-k      Smooth scroll current block",
    "alt-h/alt-l      Scroll logs left/right",
    "ctrl-t/b,home/end Jump to top/bottom module",
    "/, s, enter      Search modules",
    "+, i, insert     Load module (then y/n)",
    "-, u, backspace  Unload selected module",
    "x, b, delete     Blacklist selected module",
    "ctrl-r, alt-r    Reload selected module",
    "ctrl-l/u, alt-c  Clear ring buffer",
    "m, o             Open options menu",
    "y/n              Execute/cancel pending command",
    "c/v              Copy or paste (internal clipboard)",
    "\\, tab, backtab  Switch kernel info field",
    "alt-e/alt-s      Expand or shrink selected block",
    "ctrl-x           Rotate block positions",
    "r, F5            Refresh all panels now",
    "q or Esc         Quit",
)

BLOCK_IDS = ("modules", "info", "logs")

OPTIONS_MENU = (
    ("unload", "Unload the selected module"),
    ("reload", "Reload the selected module"),
    ("blacklist", "Blacklist the selected module"),
    ("dependent", "Show dependent modules"),
    ("copy", "Copy selected module name"),
    ("load", "Load a module by name/path"),
    ("clear", "Clear the kernel ring buffer"),
)

COLOR_NAME_TO_RGB = {
    "black": (0, 0, 0),
    "red": (205, 49, 49),
    "green": (13, 188, 121),
    "yellow": (229, 229, 16),
    "blue": (36, 114, 200),
    "magenta": (188, 63, 188),
    "cyan": (17, 168, 205),
    "gray": (229, 229, 229),
    "darkgray": (102, 102, 102),
    "lightred": (241, 76, 76),
    "lightgreen": (35, 209, 139),
    "lightyellow": (245, 245, 67),
    "lightblue": (59, 142, 234),
    "lightmagenta": (214, 112, 214),
    "lightcyan": (41, 184, 219),
    "white": (255, 255, 255),
}

KEYBOARD_LAYOUT_RU_MAP = {
    "q": "й",
    "w": "ц",
    "e": "у",
    "r": "к",
    "t": "е",
    "y": "н",
    "u": "г",
    "i": "ш",
    "o": "щ",
    "p": "з",
    "a": "ф",
    "s": "ы",
    "d": "в",
    "f": "а",
    "g": "п",
    "h": "р",
    "j": "о",
    "k": "л",
    "l": "д",
    "z": "я",
    "x": "ч",
    "c": "с",
    "v": "м",
    "b": "и",
    "n": "т",
    "m": "ь",
}

BASE_CURSES_COLORS = (
    (curses.COLOR_BLACK, (0, 0, 0)),
    (curses.COLOR_RED, (205, 0, 0)),
    (curses.COLOR_GREEN, (0, 205, 0)),
    (curses.COLOR_YELLOW, (205, 205, 0)),
    (curses.COLOR_BLUE, (0, 0, 205)),
    (curses.COLOR_MAGENTA, (205, 0, 205)),
    (curses.COLOR_CYAN, (0, 205, 205)),
    (curses.COLOR_WHITE, (229, 229, 229)),
)


@dataclass
class ModuleEntry:
    """Parsed row from /proc/modules."""

    name: str
    size_bytes: int
    used_count: int
    used_by: list[str]
    state: str = "-"
    address: str = "-"


@dataclass
class TuiState:
    """Current state of the interactive terminal UI."""

    sort_mode: str = "none"
    reverse: bool = False
    regex_mode: bool = False
    use_unicode: bool = False
    tickrate_ms: int = DEFAULT_TICKRATE_MS
    query: str = ""
    color_name: str = "darkgray"
    accent_color_name: str = "white"

    selected_block: str = "modules"
    block_order: list[str] = field(default_factory=lambda: list(BLOCK_IDS))
    info_width_percent: int = 40
    logs_height_percent: int = 25

    modules: list[ModuleEntry] = field(default_factory=list)
    visible_modules: list[ModuleEntry] = field(default_factory=list)
    selected_index: int = 0
    module_scroll: int = 0

    info_lines: list[str] = field(default_factory=list)
    info_module_name: str = ""
    info_override_lines: list[str] = field(default_factory=list)
    info_override_title: str = ""
    info_scroll: int = 0

    log_lines: list[str] = field(default_factory=list)
    log_scroll: int = 0
    log_crop_offset: int = 0

    kernel_info: list[tuple[str, str]] = field(default_factory=list)
    kernel_info_index: int = 0

    show_options: bool = False
    option_index: int = 0
    clipboard_text: str = ""
    pending_command: Optional["PendingCommand"] = None

    main_attr: int = 0
    accent_attr: int = curses.A_BOLD
    selected_attr: int = curses.A_REVERSE
    error_attr: int = curses.A_BOLD
    dim_attr: int = curses.A_DIM

    status_message: str = "Ready."
    status_is_error: bool = False

    last_modules_refresh: float = 0.0
    last_logs_refresh: float = 0.0
    last_kernel_info_refresh: float = 0.0


@dataclass
class PendingCommand:
    """Pending command waiting for y/n confirmation."""

    action: str
    target: str
    preview: str
    description: str


def command_to_string(command: Sequence[str]) -> str:
    """Render command to a safe human-readable shell form."""
    try:
        return shlex.join(list(command))
    except Exception:
        return " ".join(command)


def key_matches_char(key: int, char: str, case_sensitive: bool = False) -> bool:
    """Check key code against latin key and its Russian-layout equivalent."""
    if len(char) != 1:
        return False

    variants: set[str] = {char}
    mapped = KEYBOARD_LAYOUT_RU_MAP.get(char.lower())
    if mapped:
        variants.add(mapped.upper() if char.isupper() else mapped)

    if not case_sensitive:
        # In non-case-sensitive mode, support both lower/upper variants.
        variants |= {item.lower() for item in variants}
        variants |= {item.upper() for item in variants}

    for variant in variants:
        if len(variant) == 1 and key == ord(variant):
            return True
    return False


def key_in_chars(key: int, chars: Sequence[str], case_sensitive: bool = False) -> bool:
    """Check whether key code matches any char in a sequence."""
    return any(key_matches_char(key, char, case_sensitive=case_sensitive) for char in chars)


def run_command(command: Sequence[str], timeout: Optional[float] = None) -> tuple[bool, str]:
    """Execute a command and return (success, output_or_error)."""
    try:
        result = subprocess.run(
            list(command),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        return False, f"command not found: {command[0]}"
    except subprocess.TimeoutExpired:
        return False, f"command timed out: {command_to_string(command)}"
    except OSError as exc:
        return False, str(exc)

    if result.returncode == 0:
        return True, (result.stdout or "").strip()

    message = (result.stderr or "").strip() or (result.stdout or "").strip()
    if not message:
        message = f"command failed with exit code {result.returncode}"
    return False, message


def run_with_fallback(commands: Sequence[Sequence[str]]) -> tuple[bool, str, str]:
    """Run commands sequentially and return first success."""
    errors: list[str] = []
    last_command = ""
    for command in commands:
        command_str = command_to_string(command)
        last_command = command_str
        ok, message = run_command(command)
        if ok:
            return True, message, command_str
        errors.append(f"{command_str}: {message}")
    return False, " | ".join(errors), last_command


def clip_text(text: str, width: int) -> str:
    """Clip text to fit into a terminal area."""
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    if width <= 3:
        return text[:width]
    return f"{text[: width - 3]}..."


def format_bytes(size_bytes: int) -> str:
    """Format integer bytes to human-readable value."""
    value = float(max(0, size_bytes))
    units = ("B", "KiB", "MiB", "GiB", "TiB")
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            if unit == "B":
                return f"{int(value)}{unit}"
            if value >= 100:
                return f"{value:.0f}{unit}"
            if value >= 10:
                return f"{value:.1f}{unit}"
            return f"{value:.2f}{unit}"
        value /= 1024.0
    return f"{int(size_bytes)}B"


def parse_proc_modules(content: str) -> list[ModuleEntry]:
    """Parse /proc/modules content into ModuleEntry list."""
    modules: list[ModuleEntry] = []
    for line in content.splitlines():
        columns = line.split()
        if len(columns) < 3:
            continue
        name = columns[0]
        try:
            size_bytes = int(columns[1])
        except ValueError:
            size_bytes = 0
        try:
            used_count = int(columns[2])
        except ValueError:
            used_count = 0

        used_by_raw = columns[3] if len(columns) >= 4 else "-"
        used_by = []
        if used_by_raw and used_by_raw != "-":
            used_by = [item for item in used_by_raw.rstrip(",").split(",") if item]

        state = columns[4] if len(columns) >= 5 else "-"
        address = columns[5] if len(columns) >= 6 else "-"
        modules.append(
            ModuleEntry(
                name=name,
                size_bytes=size_bytes,
                used_count=used_count,
                used_by=used_by,
                state=state,
                address=address,
            )
        )
    return modules


def sort_modules(modules: list[ModuleEntry], sort_mode: str, reverse: bool) -> list[ModuleEntry]:
    """Sort modules according to selected mode."""
    sorted_modules = list(modules)
    if sort_mode == "name":
        sorted_modules.sort(key=lambda item: item.name.lower())
    elif sort_mode == "size":
        sorted_modules.sort(key=lambda item: item.size_bytes, reverse=True)
    elif sort_mode == "dependent":
        sorted_modules.sort(key=lambda item: item.used_count, reverse=True)

    if reverse:
        sorted_modules.reverse()
    return sorted_modules


def read_modules(sort_mode: str, reverse: bool) -> tuple[list[ModuleEntry], str]:
    """Read modules from /proc/modules and apply sorting."""
    try:
        content = Path("/proc/modules").read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return [], str(exc)

    parsed = parse_proc_modules(content)
    sorted_modules = sort_modules(parsed, sort_mode=sort_mode, reverse=reverse)
    return sorted_modules, ""


def filter_modules(modules: list[ModuleEntry], query: str, regex_mode: bool) -> tuple[list[ModuleEntry], str]:
    """Filter modules by name with plain text or regular expression."""
    if not query:
        return list(modules), ""

    if regex_mode:
        try:
            pattern = re.compile(query, re.IGNORECASE)
        except re.error as exc:
            return [], f"invalid regular expression: {exc}"
        return [item for item in modules if pattern.search(item.name)], ""

    lowered = query.lower()
    return [item for item in modules if lowered in item.name.lower()], ""


def is_module_filename(module_or_path: str) -> bool:
    """Check if input looks like a kernel object file path."""
    return module_or_path.endswith(".ko") or "/" in module_or_path


def load_module(module_or_path: str) -> tuple[bool, str]:
    """Load module via modprobe or insmod."""
    if is_module_filename(module_or_path):
        commands = (( "insmod", module_or_path),)
    else:
        commands = (
            ("modprobe", module_or_path),
            ("insmod", f"{module_or_path}.ko"),
        )

    ok, message, used_command = run_with_fallback(commands)
    if ok:
        return True, f"module loaded using: {used_command}"
    return False, message


def unload_module(module_name: str) -> tuple[bool, str]:
    """Unload module via modprobe -r or rmmod."""
    commands = (
        ("modprobe", "-r", module_name),
        ("rmmod", module_name),
    )
    ok, message, used_command = run_with_fallback(commands)
    if ok:
        return True, f"module unloaded using: {used_command}"
    return False, message


def reload_module(module_name: str) -> tuple[bool, str]:
    """Reload module by unload + load sequence."""
    ok, message = unload_module(module_name)
    if not ok:
        return False, f"reload failed while unloading: {message}"
    ok, message = load_module(module_name)
    if not ok:
        return False, f"reload failed while loading: {message}"
    return True, f"module reloaded: {module_name}"


def blacklist_module(module_name: str, blacklist_file: str = DEFAULT_BLACKLIST_FILE) -> tuple[bool, str]:
    """Blacklist module in modprobe config file."""
    path = Path(blacklist_file)
    required_lines = (
        f"blacklist {module_name}",
        f"install {module_name} /bin/false",
    )
    try:
        existing_text = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
    except PermissionError:
        return False, f"permission denied reading {blacklist_file}; try running as root"
    except OSError as exc:
        return False, str(exc)

    existing_lines = {line.strip() for line in existing_text.splitlines() if line.strip()}
    missing_lines = [line for line in required_lines if line not in existing_lines]

    if not missing_lines:
        return True, f"module '{module_name}' is already blacklisted in {blacklist_file}"

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as file:
            if existing_text and not existing_text.endswith("\n"):
                file.write("\n")
            for line in missing_lines:
                file.write(f"{line}\n")
    except PermissionError:
        return False, f"permission denied writing {blacklist_file}; try running as root"
    except OSError as exc:
        return False, str(exc)

    return True, f"blacklisted '{module_name}' in {blacklist_file}"


def get_module_info(module_name: str) -> str:
    """Return modinfo output or explanation if unavailable."""
    ok, message = run_command(("modinfo", module_name))
    if ok:
        return message or f"modinfo output is empty for '{module_name}'"
    return f"module information not available: {message}"


def clear_kernel_logs() -> tuple[bool, str]:
    """Clear kernel ring buffer."""
    ok, message, used_command = run_with_fallback((("dmesg", "--clear"), ("dmesg", "-C")))
    if ok:
        return True, f"kernel ring buffer cleared using: {used_command}"
    return False, message


def read_kernel_logs(limit: int = DEFAULT_LOG_LINES) -> tuple[list[str], str]:
    """Read kernel logs with command fallback logic."""
    errors: list[str] = []
    for command in DMESG_READ_COMMANDS:
        ok, message = run_command(command)
        if ok:
            lines = message.splitlines()
            if limit > 0:
                lines = lines[-limit:]
            return lines, ""
        errors.append(f"{command_to_string(command)}: {message}")
    return [], " | ".join(errors)


def start_dmesg_follow() -> tuple[Optional[subprocess.Popen[str]], str, str]:
    """Start follow mode for kernel logs, return process + command string."""
    errors: list[str] = []
    for command in DMESG_FOLLOW_COMMANDS:
        command_str = command_to_string(command)
        try:
            process = subprocess.Popen(
                list(command),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
        except FileNotFoundError:
            errors.append(f"{command_str}: command not found")
            continue
        except OSError as exc:
            errors.append(f"{command_str}: {exc}")
            continue

        time.sleep(0.1)
        if process.poll() is not None:
            error_text = ""
            if process.stderr is not None:
                try:
                    error_text = process.stderr.read().strip()
                except OSError:
                    error_text = ""
            errors.append(f"{command_str}: {error_text or 'failed to start'}")
            continue

        return process, command_str, ""

    return None, "", " | ".join(errors)


def get_kernel_info() -> list[tuple[str, str]]:
    """Collect kernel/system info similar to kmon info block."""
    def uname(flag: str) -> str:
        ok, output = run_command(("uname", flag))
        return output if ok and output else "?"

    return [
        ("Kernel Release", uname("-srn")),
        ("Kernel Version", uname("-v")),
        ("Kernel Platform", uname("-om")),
    ]


def print_module_table(modules: list[ModuleEntry]) -> None:
    """Render module list as a simple terminal table."""
    if not modules:
        print("No modules found.")
        return

    name_width = min(34, max(10, max(len(item.name) for item in modules)))
    size_width = 10
    used_width = 5
    header = (
        f"{'Module':<{name_width}} "
        f"{'Size':>{size_width}} "
        f"{'Used':>{used_width}} "
        "Dependent modules"
    )
    print(header)
    print("-" * len(header))

    for item in modules:
        dependent = ",".join(item.used_by) if item.used_by else "-"
        print(
            f"{clip_text(item.name, name_width):<{name_width}} "
            f"{format_bytes(item.size_bytes):>{size_width}} "
            f"{item.used_count:>{used_width}} "
            f"{dependent}"
        )


def set_status(state: TuiState, message: str, is_error: bool = False) -> None:
    """Update status line for TUI."""
    state.status_message = message.strip() if message else ("Error." if is_error else "Done.")
    state.status_is_error = is_error


def selected_module(state: TuiState) -> Optional[ModuleEntry]:
    """Return selected module in filtered list."""
    if not state.visible_modules:
        return None
    state.selected_index = max(0, min(state.selected_index, len(state.visible_modules) - 1))
    return state.visible_modules[state.selected_index]


def normalize_selection(state: TuiState) -> None:
    """Keep selected index and scrolling offsets in valid range."""
    if not state.visible_modules:
        state.selected_index = 0
        state.module_scroll = 0
        return
    state.selected_index = max(0, min(state.selected_index, len(state.visible_modules) - 1))
    state.module_scroll = max(0, min(state.module_scroll, max(0, len(state.visible_modules) - 1)))


def clear_info_override(state: TuiState) -> None:
    """Clear temporary information view shown in info panel."""
    state.info_override_lines = []
    state.info_override_title = ""


def get_info_panel_content(state: TuiState) -> tuple[str, list[str]]:
    """Return title and lines currently visible in info panel."""
    if state.pending_command is not None:
        return state.info_override_title or "Pending command", state.info_override_lines
    if state.info_override_lines:
        return state.info_override_title or "Information", state.info_override_lines
    module = selected_module(state)
    title = f"Module info: {module.name}" if module is not None else "Module info"
    lines = state.info_lines if state.info_lines else ["No module selected."]
    return title, lines


def update_module_info(state: TuiState, force: bool = False) -> None:
    """Update modinfo panel according to current selection."""
    if (state.pending_command is not None or state.info_override_lines) and not force:
        return

    module = selected_module(state)
    if module is None:
        state.info_lines = ["No module selected."]
        state.info_module_name = ""
        state.info_scroll = 0
        return

    if not force and module.name == state.info_module_name and state.info_lines:
        return

    info = get_module_info(module.name)
    state.info_lines = info.splitlines() if info else [f"No info available for {module.name}"]
    state.info_module_name = module.name
    state.info_scroll = 0


def command_preview_description(action: str, target: str) -> tuple[str, str]:
    """Build command preview and short description for confirmation panel."""
    if action == "load":
        if is_module_filename(target):
            return (
                f"insmod {target}",
                "Insert a kernel object file into the kernel.",
            )
        return (
            f"modprobe {target} || insmod {target}.ko",
            "Load module using modprobe and fallback to insmod.",
        )
    if action == "unload":
        return (
            f"modprobe -r {target} || rmmod {target}",
            "Unload module using modprobe and fallback to rmmod.",
        )
    if action == "reload":
        return (
            f"modprobe -r {target} || rmmod {target} && modprobe {target} || insmod {target}.ko",
            "Reload module by removing and inserting it again.",
        )
    if action == "blacklist":
        return (
            (
                f"append to {DEFAULT_BLACKLIST_FILE}:\n"
                f"blacklist {target}\n"
                f"install {target} /bin/false"
            ),
            "Prevent module from loading automatically.",
        )
    if action == "clear":
        return (
            "dmesg --clear",
            "Clear kernel ring buffer.",
        )
    return ("", "No description.")


def schedule_pending_command(state: TuiState, action: str, target: str = "") -> bool:
    """Schedule a pending command and show it in info panel."""
    if action in {"unload", "reload", "blacklist"} and not target:
        module = selected_module(state)
        if module is None:
            set_status(state, "No module selected.", True)
            return False
        target = module.name
    if action == "load" and not target:
        set_status(state, "Empty module name/path.", True)
        return False

    preview, description = command_preview_description(action, target)
    state.pending_command = PendingCommand(
        action=action,
        target=target,
        preview=preview,
        description=description,
    )
    state.info_override_title = f"{action.title()} command"
    state.info_override_lines = [
        "Execute the following command? [y/N]:",
        preview,
        "",
        description,
    ]
    state.info_scroll = 0
    state.selected_block = "info"
    set_status(state, f"Pending command: {action}. Press y to execute or n to cancel.", False)
    return True


def execute_pending_command(state: TuiState) -> None:
    """Execute pending command if present."""
    if state.pending_command is None:
        set_status(state, "No pending command.", True)
        return

    pending = state.pending_command
    if pending.action == "load":
        result = load_module(pending.target)
    elif pending.action == "unload":
        result = unload_module(pending.target)
    elif pending.action == "reload":
        result = reload_module(pending.target)
    elif pending.action == "blacklist":
        result = blacklist_module(pending.target)
    elif pending.action == "clear":
        result = clear_kernel_logs()
    else:
        result = (False, f"Unknown action: {pending.action}")

    state.pending_command = None
    clear_info_override(state)
    ok, message = result
    if ok:
        set_status(state, f"{pending.action.title()}: {message}", False)
    else:
        set_status(state, f"{pending.action.title()} failed: {message}", True)
    refresh_all_state(state, force_info=True)


def cancel_pending_command(state: TuiState) -> bool:
    """Cancel pending command if present."""
    if state.pending_command is None:
        return False
    state.pending_command = None
    clear_info_override(state)
    update_module_info(state, force=True)
    set_status(state, "Pending command canceled.", False)
    return True


def refresh_modules_state(state: TuiState, force_info: bool = False) -> None:
    """Refresh module list and selection."""
    selected = selected_module(state)
    previous_name = selected.name if selected is not None else ""
    modules, error = read_modules(state.sort_mode, state.reverse)
    if error:
        state.modules = []
        state.visible_modules = []
        state.info_lines = [f"Failed to read /proc/modules: {error}"]
        state.info_module_name = ""
        set_status(state, f"Failed to read modules: {error}", True)
        return

    visible, filter_error = filter_modules(modules, state.query, state.regex_mode)
    state.modules = modules
    state.visible_modules = visible

    if filter_error:
        state.visible_modules = []
        state.info_lines = [filter_error]
        state.info_module_name = ""
        set_status(state, filter_error, True)
    else:
        if previous_name:
            for index, item in enumerate(state.visible_modules):
                if item.name == previous_name:
                    state.selected_index = index
                    break
        normalize_selection(state)
        update_module_info(state, force=force_info)

    state.last_modules_refresh = time.monotonic()


def refresh_logs_state(state: TuiState, limit: int = DEFAULT_LOG_LINES) -> None:
    """Refresh dmesg panel."""
    lines, error = read_kernel_logs(limit=limit)
    if lines:
        state.log_lines = lines
    else:
        state.log_lines = [f"Failed to retrieve logs: {error}"]
    max_scroll = max(0, len(state.log_lines) - 1)
    state.log_scroll = max(0, min(state.log_scroll, max_scroll))
    state.last_logs_refresh = time.monotonic()


def refresh_kernel_info_state(state: TuiState) -> None:
    """Refresh uname information shown in TUI header."""
    state.kernel_info = get_kernel_info()
    state.last_kernel_info_refresh = time.monotonic()


def refresh_all_state(state: TuiState, force_info: bool = False) -> None:
    """Refresh all TUI panels."""
    refresh_kernel_info_state(state)
    refresh_modules_state(state, force_info=force_info)
    refresh_logs_state(state, limit=DEFAULT_LOG_LINES)


def parse_color_spec(color_spec: str, default_rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    """Parse named color or RGB hex value."""
    if not color_spec:
        return default_rgb
    spec = color_spec.strip().lower()
    if spec in COLOR_NAME_TO_RGB:
        return COLOR_NAME_TO_RGB[spec]
    if spec.startswith("#"):
        spec = spec[1:]
    if len(spec) == 6 and all(char in "0123456789abcdef" for char in spec):
        return (int(spec[0:2], 16), int(spec[2:4], 16), int(spec[4:6], 16))
    return default_rgb


def named_color_to_curses(color_name: str) -> tuple[Optional[int], int]:
    """Map named color to curses base color and extra attributes."""
    name = color_name.strip().lower()
    if name == "black":
        return curses.COLOR_BLACK, 0
    if name == "red":
        return curses.COLOR_RED, 0
    if name == "green":
        return curses.COLOR_GREEN, 0
    if name == "yellow":
        return curses.COLOR_YELLOW, 0
    if name == "blue":
        return curses.COLOR_BLUE, 0
    if name == "magenta":
        return curses.COLOR_MAGENTA, 0
    if name == "cyan":
        return curses.COLOR_CYAN, 0
    if name == "darkgray":
        # In many 8-color terminals "darkgray" would degrade to black and vanish
        # on black background; use dim white as high-contrast approximation.
        return curses.COLOR_WHITE, curses.A_DIM
    if name == "gray":
        return curses.COLOR_WHITE, 0
    if name == "lightred":
        return curses.COLOR_RED, curses.A_BOLD
    if name == "lightgreen":
        return curses.COLOR_GREEN, curses.A_BOLD
    if name == "lightyellow":
        return curses.COLOR_YELLOW, curses.A_BOLD
    if name == "lightblue":
        return curses.COLOR_BLUE, curses.A_BOLD
    if name == "lightmagenta":
        return curses.COLOR_MAGENTA, curses.A_BOLD
    if name == "lightcyan":
        return curses.COLOR_CYAN, curses.A_BOLD
    if name == "white":
        return curses.COLOR_WHITE, curses.A_BOLD
    return None, 0


def nearest_curses_color(rgb: tuple[int, int, int]) -> int:
    """Map RGB color to nearest base curses color."""
    best_id = curses.COLOR_WHITE
    best_distance: Optional[int] = None
    for color_id, base_rgb in BASE_CURSES_COLORS:
        distance = (
            (rgb[0] - base_rgb[0]) ** 2
            + (rgb[1] - base_rgb[1]) ** 2
            + (rgb[2] - base_rgb[2]) ** 2
        )
        if best_distance is None or distance < best_distance:
            best_distance = distance
            best_id = color_id
    return best_id


def setup_tui_colors(state: TuiState) -> None:
    """Initialize color pairs and style attributes for TUI."""
    state.main_attr = curses.A_NORMAL
    state.accent_attr = curses.A_BOLD
    state.selected_attr = curses.A_REVERSE | curses.A_BOLD
    state.error_attr = curses.A_BOLD | curses.A_REVERSE
    state.dim_attr = curses.A_DIM

    if not curses.has_colors():
        return
    try:
        curses.start_color()
    except curses.error:
        return
    try:
        curses.use_default_colors()
    except curses.error:
        pass

    main_named, main_extra = named_color_to_curses(state.color_name)
    accent_named, accent_extra = named_color_to_curses(state.accent_color_name)

    if main_named is None:
        main_rgb = parse_color_spec(state.color_name, COLOR_NAME_TO_RGB["darkgray"])
        main_color = nearest_curses_color(main_rgb)
        main_extra = 0
    else:
        main_color = main_named

    if accent_named is None:
        accent_rgb = parse_color_spec(state.accent_color_name, COLOR_NAME_TO_RGB["white"])
        accent_color = nearest_curses_color(accent_rgb)
        accent_extra = 0
    else:
        accent_color = accent_named

    # Avoid invisible black-on-black UI in low-color terminals.
    if main_color == curses.COLOR_BLACK:
        main_color = curses.COLOR_WHITE
        if main_extra == 0:
            main_extra = curses.A_DIM
    if accent_color == curses.COLOR_BLACK:
        accent_color = curses.COLOR_WHITE
        accent_extra |= curses.A_BOLD

    try:
        curses.init_pair(1, main_color, -1)
        curses.init_pair(2, accent_color, -1)
        curses.init_pair(3, curses.COLOR_RED, -1)
    except curses.error:
        return

    state.main_attr = curses.color_pair(1) | main_extra
    state.accent_attr = curses.color_pair(2) | curses.A_BOLD | accent_extra
    state.selected_attr = curses.color_pair(2) | curses.A_REVERSE | curses.A_BOLD
    state.error_attr = curses.color_pair(3) | curses.A_BOLD
    state.dim_attr = curses.color_pair(1) | curses.A_DIM | main_extra


def symbol(state: TuiState, unicode_char: str, fallback: str = "") -> str:
    """Return unicode symbol for titles if enabled."""
    return unicode_char if state.use_unicode else fallback


def add_line(window: curses.window, y: int, x: int, text: str, width: int, attributes: int = 0) -> None:
    """Safely add a clipped line to curses window."""
    if width <= 0:
        return
    try:
        window.addnstr(y, x, text, width, attributes)
    except curses.error:
        return


def draw_box(window: curses.window, title: str, border_attr: int, title_attr: int) -> None:
    """Draw bordered panel with title."""
    window.erase()
    height, width = window.getmaxyx()
    if height < 2 or width < 2:
        return

    # Use box-drawing semigraphics for continuous borders with ASCII fallback.
    if sys.stdout.encoding and "utf" in sys.stdout.encoding.lower():
        tl, tr, bl, br, hz, vt = ("┌", "┐", "└", "┘", "─", "│")
    else:
        tl, tr, bl, br, hz, vt = ("+", "+", "+", "+", "-", "|")

    horizontal = hz * max(0, width - 2)
    top = f"{tl}{horizontal}{tr}"
    bottom = f"{bl}{horizontal}{br}"
    add_line(window, 0, 0, top, width, border_attr)
    for row in range(1, height - 1):
        add_line(window, row, 0, vt, 1, border_attr)
        add_line(window, row, width - 1, vt, 1, border_attr)
    if height > 1:
        add_line(window, height - 1, 0, bottom, width, border_attr)

    if width > 4 and title:
        title_text = clip_text(title, width - 4)
        add_line(window, 0, 2, f" {title_text} ", width - 4, title_attr)


def draw_modules_panel(window: curses.window, state: TuiState, selected: bool) -> None:
    """Render left panel containing module list."""
    border_attr = state.accent_attr if selected else state.main_attr
    title_attr = state.accent_attr if selected else state.main_attr
    position = 0
    if state.visible_modules:
        position = state.selected_index + 1
    percent = int((position / max(1, len(state.visible_modules))) * 100)
    title = (
        f"Loaded Kernel Modules ({position}/{len(state.visible_modules)}) ({percent}%) "
        f"| sort:{state.sort_mode} reverse:{'on' if state.reverse else 'off'} "
        f"regex:{'on' if state.regex_mode else 'off'}"
    )
    draw_box(window, title, border_attr=border_attr, title_attr=title_attr)
    height, width = window.getmaxyx()
    if height < 4 or width < 20:
        return

    name_width = max(8, min(28, width - 25))
    size_width = 9
    used_width = 4
    deps_width = max(5, width - name_width - size_width - used_width - 5)
    header = (
        f"{'Module':<{name_width}} "
        f"{'Size':>{size_width}} "
        f"{'Used':>{used_width}} "
        f"{'Deps':<{deps_width}}"
    )
    add_line(window, 1, 1, header, width - 2, state.accent_attr | curses.A_UNDERLINE)

    available_rows = max(0, height - 3)
    if not state.visible_modules:
        add_line(window, 2, 1, "No modules to display.", width - 2)
        return

    if state.selected_index < state.module_scroll:
        state.module_scroll = state.selected_index
    if state.selected_index >= state.module_scroll + available_rows:
        state.module_scroll = state.selected_index - available_rows + 1

    max_scroll = max(0, len(state.visible_modules) - available_rows)
    state.module_scroll = max(0, min(state.module_scroll, max_scroll))
    start = state.module_scroll
    end = min(len(state.visible_modules), start + available_rows)

    for row, index in enumerate(range(start, end), start=2):
        module = state.visible_modules[index]
        deps = ",".join(module.used_by) if module.used_by else "-"
        line = (
            f"{clip_text(module.name, name_width):<{name_width}} "
            f"{format_bytes(module.size_bytes):>{size_width}} "
            f"{module.used_count:>{used_width}} "
            f"{clip_text(deps, deps_width):<{deps_width}}"
        )
        attrs = state.selected_attr if index == state.selected_index else state.main_attr
        add_line(window, row, 1, line, width - 2, attrs)


def draw_info_panel(window: curses.window, state: TuiState, selected: bool) -> None:
    """Render panel containing modinfo output."""
    border_attr = state.accent_attr if selected else state.main_attr
    title_attr = state.accent_attr if selected else state.main_attr
    title, lines = get_info_panel_content(state)
    draw_box(window, title, border_attr=border_attr, title_attr=title_attr)
    height, width = window.getmaxyx()
    if height < 3 or width < 3:
        return

    rows = height - 2
    lines = lines if lines else ["No module selected."]
    max_scroll = max(0, len(lines) - rows)
    state.info_scroll = max(0, min(state.info_scroll, max_scroll))
    start = state.info_scroll
    view = lines[start : start + rows]
    for row, line in enumerate(view, start=1):
        attr = state.main_attr
        if state.pending_command is not None and row == 1:
            attr = state.accent_attr
        add_line(window, row, 1, clip_text(line, width - 2), width - 2, attr)


def draw_logs_panel(window: curses.window, state: TuiState, selected: bool) -> None:
    """Render panel containing kernel activity logs."""
    border_attr = state.accent_attr if selected else state.main_attr
    title_attr = state.accent_attr if selected else state.main_attr
    draw_box(window, f"Kernel Activities{symbol(state, ' ⚡')}", border_attr=border_attr, title_attr=title_attr)
    height, width = window.getmaxyx()
    if height < 3 or width < 3:
        return

    rows = height - 2
    lines = state.log_lines if state.log_lines else ["No kernel logs."]
    max_scroll = max(0, len(lines) - rows)
    state.log_scroll = max(0, min(state.log_scroll, max_scroll))
    start = max(0, len(lines) - rows - state.log_scroll)
    view = lines[start : start + rows]

    for row, line in enumerate(view, start=1):
        cropped = line[state.log_crop_offset :] if state.log_crop_offset < len(line) else ""
        add_line(window, row, 1, clip_text(cropped, width - 2), width - 2, state.main_attr)


def draw_search_panel(window: curses.window, state: TuiState) -> None:
    """Render top-left search panel."""
    selected = state.selected_block == "modules"
    border_attr = state.accent_attr if selected else state.main_attr
    title_attr = state.accent_attr if selected else state.main_attr
    draw_box(window, f"Search {symbol(state, ' 🔍')}", border_attr=border_attr, title_attr=title_attr)
    _, width = window.getmaxyx()
    query_text = state.query if state.query else "<empty>"
    add_line(window, 1, 1, clip_text(query_text, width - 2), width - 2, state.main_attr)


def draw_kernel_info_panel(window: curses.window, state: TuiState) -> None:
    """Render top-middle kernel info panel."""
    border_attr = state.main_attr
    title_attr = state.main_attr
    if state.kernel_info:
        state.kernel_info_index %= len(state.kernel_info)
        label, value = state.kernel_info[state.kernel_info_index]
    else:
        label, value = "Kernel Info", "?"
    draw_box(window, label, border_attr=border_attr, title_attr=title_attr)
    _, width = window.getmaxyx()
    add_line(window, 1, 1, clip_text(value, width - 2), width - 2, state.accent_attr)


def draw_footer(stdscr: curses.window, state: TuiState) -> None:
    """Draw key hints and status lines."""
    height, width = stdscr.getmaxyx()
    hints = (
        "q quit | arrows/hjkl focus+scroll | / search | m options | y/n confirm | "
        "c/v copy/paste | ctrl-x rotate | alt-e/s resize | \\ tab switch info | ? help"
    )
    add_line(stdscr, height - 2, 0, clip_text(hints, width - 1), width - 1, state.dim_attr)
    status_prefix = "ERROR: " if state.status_is_error else "Status: "
    status = (
        f"{status_prefix}{state.status_message} | block:{state.selected_block} "
        f"| query:{state.query or '-'} | crop:{state.log_crop_offset}"
    )
    status_attrs = state.error_attr if state.status_is_error else state.main_attr
    add_line(stdscr, height - 1, 0, clip_text(status, width - 1), width - 1, status_attrs)


def draw_header(stdscr: curses.window, state: TuiState) -> None:
    """Draw top header with current kernel information."""
    _, width = stdscr.getmaxyx()
    if not state.kernel_info:
        return
    state.kernel_info_index %= len(state.kernel_info)
    label, value = state.kernel_info[state.kernel_info_index]
    header = f"kmon_py | {label}: {value}"
    add_line(stdscr, 0, 0, clip_text(header, width - 1), width - 1, state.accent_attr)


def draw_options_popup(stdscr: curses.window, state: TuiState) -> None:
    """Render centered options popup."""
    if not state.show_options:
        return
    height, width = stdscr.getmaxyx()
    popup_height = min(len(OPTIONS_MENU) + 4, height - 2)
    popup_width = min(max(len(text) for _, text in OPTIONS_MENU) + 10, width - 2)
    start_y = max(0, (height - popup_height) // 2)
    start_x = max(0, (width - popup_width) // 2)

    # Draw modal via a derived window so it becomes part of stdscr refresh cycle.
    # This avoids backend-specific issues where a separate window refresh is lost.
    popup = stdscr.derwin(popup_height, popup_width, start_y, start_x)
    popup.erase()
    draw_box(popup, "Options Menu", border_attr=state.accent_attr, title_attr=state.accent_attr)
    for index, (_, text) in enumerate(OPTIONS_MENU[: popup_height - 3], start=1):
        attr = state.selected_attr if index - 1 == state.option_index else state.main_attr
        add_line(popup, index, 1, clip_text(text, popup_width - 2), popup_width - 2, attr)
    add_line(
        popup,
        popup_height - 2,
        1,
        clip_text("Enter=select, Esc=q close", popup_width - 2),
        popup_width - 2,
        state.dim_attr,
    )


def draw_tui(stdscr: curses.window, state: TuiState) -> None:
    """Render full TUI frame."""
    stdscr.erase()
    height, width = stdscr.getmaxyx()

    if height < 18 or width < 100:
        warning = "Terminal too small. Resize to at least 100x18."
        add_line(stdscr, 0, 0, clip_text(warning, width - 1), width - 1, state.error_attr)
        draw_footer(stdscr, state)
        stdscr.refresh()
        return

    body_y = 0
    body_height = height - 3
    right_width = int(width * (state.info_width_percent / 100.0))
    right_width = max(32, min(width - 35, right_width))
    left_width = width - right_width
    right_width = width - left_width

    logs_height = int(body_height * (state.logs_height_percent / 100.0))
    logs_height = max(6, min(body_height - 8, logs_height))
    upper_height = body_height - logs_height
    top_height = 3
    module_height = upper_height - top_height

    left_top_kernel_width = max(24, min(38, left_width // 3))
    left_top_search_width = left_width - left_top_kernel_width

    search_window = stdscr.derwin(top_height, left_top_search_width, body_y, 0)
    kernel_info_window = stdscr.derwin(top_height, left_top_kernel_width, body_y, left_top_search_width)

    slot_windows = [
        stdscr.derwin(module_height, left_width, body_y + top_height, 0),
        stdscr.derwin(upper_height, right_width, body_y, left_width),
        stdscr.derwin(logs_height, width, body_y + upper_height, 0),
    ]
    normalized_order: list[str] = []
    for item in state.block_order:
        if item in BLOCK_IDS and item not in normalized_order:
            normalized_order.append(item)
    for item in BLOCK_IDS:
        if item not in normalized_order:
            normalized_order.append(item)
    state.block_order = normalized_order

    for window, panel_id in zip(slot_windows, state.block_order):
        if panel_id == "modules":
            draw_modules_panel(window, state, selected=state.selected_block == "modules")
        elif panel_id == "info":
            draw_info_panel(window, state, selected=state.selected_block == "info")
        else:
            draw_logs_panel(window, state, selected=state.selected_block == "logs")

    draw_search_panel(search_window, state)
    draw_kernel_info_panel(kernel_info_window, state)
    draw_footer(stdscr, state)
    draw_options_popup(stdscr, state)
    stdscr.refresh()


def prompt_text(stdscr: curses.window, prompt: str) -> Optional[str]:
    """Read a line of text from the status line."""
    height, width = stdscr.getmaxyx()
    display_prompt = clip_text(prompt, max(1, width - 1))
    start_column = min(len(display_prompt), max(0, width - 1))
    max_length = max(1, width - start_column - 1)

    stdscr.nodelay(False)
    curses.echo()
    try:
        curses.curs_set(1)
    except curses.error:
        pass

    try:
        stdscr.move(height - 1, 0)
        stdscr.clrtoeol()
        add_line(stdscr, height - 1, 0, display_prompt, width - 1, curses.A_BOLD)
        stdscr.refresh()
        raw = stdscr.getstr(height - 1, start_column, max_length)
    except KeyboardInterrupt:
        return None
    except curses.error:
        return None
    finally:
        curses.noecho()
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        stdscr.nodelay(True)

    if raw is None:
        return None
    return raw.decode("utf-8", errors="replace").strip()


def prompt_confirm(stdscr: curses.window, question: str) -> bool:
    """Prompt confirmation from user."""
    answer = prompt_text(stdscr, f"{question} [y/N]: ")
    if answer is None:
        return False
    return answer.strip().lower() in {"y", "yes", "д", "да"}


def show_help_popup(stdscr: curses.window) -> None:
    """Display key bindings in a centered popup."""
    height, width = stdscr.getmaxyx()
    popup_height = min(len(HELP_LINES) + 4, height - 2)
    popup_width = min(max(len(line) for line in HELP_LINES) + 4, width - 2)
    start_y = max(0, (height - popup_height) // 2)
    start_x = max(0, (width - popup_width) // 2)

    popup = curses.newwin(popup_height, popup_width, start_y, start_x)
    popup.keypad(True)
    popup.nodelay(False)
    draw_box(popup, "Help", border_attr=curses.A_BOLD, title_attr=curses.A_BOLD)

    for index, line in enumerate(HELP_LINES[: popup_height - 3], start=1):
        add_line(popup, index, 1, clip_text(line, popup_width - 2), popup_width - 2)
    add_line(
        popup,
        popup_height - 2,
        1,
        clip_text("Press any key to close.", popup_width - 2),
        popup_width - 2,
        curses.A_DIM,
    )
    popup.refresh()
    popup.getch()
    stdscr.nodelay(True)


def move_selection(state: TuiState, delta: int) -> None:
    """Move module cursor and refresh info panel."""
    if not state.visible_modules:
        return
    count = len(state.visible_modules)
    state.selected_index = (state.selected_index + delta) % count
    clear_info_override(state)
    update_module_info(state, force=True)


def set_selection_to_module(state: TuiState, module_name: str) -> bool:
    """Select module by name in current filtered list."""
    for index, item in enumerate(state.visible_modules):
        if item.name == module_name:
            state.selected_index = index
            clear_info_override(state)
            update_module_info(state, force=True)
            return True
    return False


def cycle_sort_mode(current_mode: str) -> str:
    """Return the next sort mode."""
    try:
        index = SORT_CHOICES.index(current_mode)
    except ValueError:
        return SORT_CHOICES[0]
    return SORT_CHOICES[(index + 1) % len(SORT_CHOICES)]


def scroll_selected_block(state: TuiState, direction: int, smooth: bool = False) -> None:
    """Scroll the currently selected block."""
    if state.selected_block == "modules":
        move_selection(state, -1 if direction < 0 else 1)
        return

    step = 1 if smooth else 2
    if state.selected_block == "info":
        if direction < 0:
            state.info_scroll = max(0, state.info_scroll - step)
        else:
            state.info_scroll += step
        return

    # logs
    step = 1 if smooth else 3
    if direction < 0:
        state.log_scroll = min(state.log_scroll + step, max(0, len(state.log_lines) - 1))
    else:
        state.log_scroll = max(0, state.log_scroll - step)


def page_scroll_selected_block(state: TuiState, up: bool) -> None:
    """Page scroll the currently selected block without changing focus."""
    page_step_modules = 12
    page_step_info = 12
    page_step_logs = 12

    if state.selected_block == "modules":
        if not state.visible_modules:
            return
        delta = -page_step_modules if up else page_step_modules
        count = len(state.visible_modules)
        state.selected_index = max(0, min(count - 1, state.selected_index + delta))
        clear_info_override(state)
        update_module_info(state, force=True)
        return

    if state.selected_block == "info":
        if up:
            state.info_scroll = max(0, state.info_scroll - page_step_info)
        else:
            state.info_scroll += page_step_info
        return

    # logs
    if up:
        state.log_scroll = min(state.log_scroll + page_step_logs, max(0, len(state.log_lines) - 1))
    else:
        state.log_scroll = max(0, state.log_scroll - page_step_logs)


def jump_selected_block_edge(state: TuiState, to_start: bool) -> None:
    """Jump to start/end in the currently selected block."""
    if state.selected_block == "modules":
        if not state.visible_modules:
            return
        state.selected_index = 0 if to_start else len(state.visible_modules) - 1
        clear_info_override(state)
        update_module_info(state, force=True)
        return

    if state.selected_block == "info":
        if to_start:
            state.info_scroll = 0
        else:
            _, lines = get_info_panel_content(state)
            state.info_scroll = max(0, len(lines) - 1)
        return

    # logs
    state.log_scroll = max(0, len(state.log_lines) - 1) if to_start else 0


def select_adjacent_block(state: TuiState, move_right: bool) -> None:
    """Move focus between blocks according to current block layout."""
    if state.selected_block not in state.block_order:
        state.selected_block = "modules"
        return
    index = state.block_order.index(state.selected_block)
    delta = 1 if move_right else -1
    state.selected_block = state.block_order[(index + delta) % len(state.block_order)]


def adjust_selected_block_size(state: TuiState, expand: bool) -> None:
    """Expand or shrink selected block."""
    step = 5
    if state.selected_block == "logs":
        if expand:
            state.logs_height_percent = min(90, state.logs_height_percent + step)
        else:
            state.logs_height_percent = max(10, state.logs_height_percent - step)
        set_status(state, f"Logs block size: {state.logs_height_percent}%", False)
        return

    if state.selected_block == "info":
        if expand:
            state.info_width_percent = min(80, state.info_width_percent + step)
        else:
            state.info_width_percent = max(20, state.info_width_percent - step)
    else:
        if expand:
            state.info_width_percent = max(20, state.info_width_percent - step)
        else:
            state.info_width_percent = min(80, state.info_width_percent + step)
    set_status(state, f"Right column size: {state.info_width_percent}%", False)


def rotate_block_positions(state: TuiState) -> None:
    """Rotate block positions (similar to ctrl-x behavior in kmon)."""
    if len(state.block_order) != 3:
        state.block_order = list(BLOCK_IDS)
    state.block_order = [state.block_order[2], state.block_order[0], state.block_order[1]]
    set_status(state, f"Block order: {' > '.join(state.block_order)}", False)


def copy_to_clipboard(state: TuiState, text: str) -> None:
    """Copy text to internal clipboard and try external clipboard providers."""
    state.clipboard_text = text
    commands = [
        ("wl-copy",),
        ("xclip", "-selection", "clipboard"),
        ("xsel", "--clipboard", "--input"),
        ("pbcopy",),
    ]
    for command in commands:
        try:
            result = subprocess.run(
                command,
                input=text,
                capture_output=True,
                text=True,
                check=False,
                timeout=0.7,
            )
        except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0:
            break


def paste_from_clipboard(state: TuiState) -> str:
    """Get clipboard text from external provider if available, fallback to internal."""
    commands = [
        ("wl-paste", "-n"),
        ("xclip", "-selection", "clipboard", "-o"),
        ("xsel", "--clipboard", "--output"),
        ("pbpaste",),
    ]
    for command in commands:
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
                timeout=0.7,
            )
        except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0 and result.stdout:
            return result.stdout.strip()
    return state.clipboard_text.strip()


def show_dependent_modules_in_info(state: TuiState) -> None:
    """Show dependent modules in info panel."""
    module = selected_module(state)
    if module is None:
        set_status(state, "No module selected.", True)
        return
    dependent = module.used_by if module.used_by else ["-"]
    state.info_override_title = f"Dependent modules of {module.name}"
    state.info_override_lines = [f"- {item}" for item in dependent]
    state.info_scroll = 0
    state.selected_block = "info"
    set_status(state, f"Showing dependent modules for {module.name}.", False)


def run_search_prompt(stdscr: curses.window, state: TuiState) -> None:
    """Prompt for module search query."""
    query = prompt_text(stdscr, "Search query (empty = clear): ")
    if query is None:
        return
    state.query = query
    clear_info_override(state)
    refresh_modules_state(state, force_info=True)
    set_status(state, f"Search query set to '{query}'" if query else "Search query cleared.", False)


def run_load_prompt(stdscr: curses.window, state: TuiState) -> None:
    """Prompt for module name/path and schedule load command."""
    target = prompt_text(stdscr, "Load module name or .ko path: ")
    if not target:
        set_status(state, "Load canceled.", False)
        return
    schedule_pending_command(state, "load", target)


def run_copy_action(state: TuiState) -> None:
    """Copy block-specific content."""
    if state.selected_block == "modules":
        module = selected_module(state)
        text = module.name if module else ""
    elif state.selected_block == "info":
        _, lines = get_info_panel_content(state)
        text = "\n".join(lines)
    else:
        text = "\n".join(state.log_lines)
    if not text.strip():
        set_status(state, "Nothing to copy.", True)
        return
    copy_to_clipboard(state, text)
    set_status(state, "Copied to clipboard.", False)


def run_paste_action(state: TuiState) -> None:
    """Paste clipboard text into search query."""
    pasted = paste_from_clipboard(state)
    if not pasted:
        set_status(state, "Clipboard is empty.", True)
        return
    state.query = f"{state.query}{pasted}".strip()
    clear_info_override(state)
    refresh_modules_state(state, force_info=True)
    set_status(state, "Pasted clipboard text into search query.", False)


def execute_option_menu_action(stdscr: curses.window, state: TuiState) -> None:
    """Run selected action from options menu."""
    if not OPTIONS_MENU:
        return
    state.option_index %= len(OPTIONS_MENU)
    action = OPTIONS_MENU[state.option_index][0]
    if action == "load":
        run_load_prompt(stdscr, state)
        return
    if action == "copy":
        run_copy_action(state)
        return
    if action == "dependent":
        show_dependent_modules_in_info(state)
        return
    if action == "clear":
        schedule_pending_command(state, "clear")
        return
    schedule_pending_command(state, action)


def handle_number_shortcut(state: TuiState, key: int) -> bool:
    """Jump to dependent module by index."""
    if state.selected_block != "modules":
        return True
    module = selected_module(state)
    if module is None:
        set_status(state, "No module selected.", True)
        return True
    index = int(chr(key)) - 1
    if index < 0:
        return True
    if not module.used_by:
        set_status(state, f"Module '{module.name}' has no dependent modules.", True)
        return True
    if index >= len(module.used_by):
        set_status(state, f"Dependent module #{index + 1} does not exist.", True)
        return True
    target_module = module.used_by[index]
    if not set_selection_to_module(state, target_module):
        set_status(state, f"Dependent module '{target_module}' is hidden by current filter.", True)
    else:
        set_status(state, f"Jumped to dependent module '{target_module}'.", False)
    return True


def handle_key(stdscr: curses.window, key: int, state: TuiState, alt: bool = False) -> bool:
    """Process one key event. Return False to quit event loop."""
    ctrl_c = ord("c") & 0x1F
    ctrl_d = ord("d") & 0x1F
    ctrl_l = ord("l") & 0x1F
    ctrl_u = ord("u") & 0x1F
    ctrl_r = ord("r") & 0x1F
    ctrl_t = ord("t") & 0x1F
    ctrl_b = ord("b") & 0x1F
    ctrl_x = ord("x") & 0x1F
    ctrl_v = ord("v") & 0x1F

    def match(*chars: str, case_sensitive: bool = False) -> bool:
        return key_in_chars(key, chars, case_sensitive=case_sensitive)

    # Options menu has top priority when opened.
    if state.show_options:
        if key in (27, ctrl_c, ctrl_d) or match("q"):
            state.show_options = False
            set_status(state, "Options menu closed.", False)
            return True
        if match("m", "o"):
            # Keep menu open to avoid immediate close on key repeat.
            return True
        if key == curses.KEY_UP or match("k"):
            state.option_index = (state.option_index - 1) % len(OPTIONS_MENU)
            return True
        if key == curses.KEY_DOWN or match("j"):
            state.option_index = (state.option_index + 1) % len(OPTIONS_MENU)
            return True
        if key in (10, 13):
            state.show_options = False
            execute_option_menu_action(stdscr, state)
            return True
        return True

    if alt:
        if match("h"):
            state.selected_block = "logs"
            state.log_crop_offset = max(0, state.log_crop_offset - 10)
            return True
        if match("l"):
            state.selected_block = "logs"
            state.log_crop_offset += 10
            return True
        if match("j"):
            scroll_selected_block(state, direction=1, smooth=True)
            return True
        if match("k"):
            scroll_selected_block(state, direction=-1, smooth=True)
            return True
        if match("d"):
            show_dependent_modules_in_info(state)
            return True
        if match("c"):
            schedule_pending_command(state, "clear")
            return True
        if match("r"):
            schedule_pending_command(state, "reload")
            return True
        if match("e"):
            adjust_selected_block_size(state, expand=True)
            return True
        if match("s"):
            adjust_selected_block_size(state, expand=False)
            return True

    if key in (ctrl_c, ctrl_d, 27) or match("q"):
        return False

    if key in (ord("?"), curses.KEY_F1):
        show_help_popup(stdscr)
        return True

    if match("y"):
        execute_pending_command(state)
        return True

    if match("n"):
        if not cancel_pending_command(state):
            set_status(state, "No pending command.", False)
        return True

    if match("m", "o"):
        state.show_options = True
        state.option_index = 0
        set_status(state, "Options menu opened.", False)
        return True

    if key == curses.KEY_LEFT or match("h"):
        select_adjacent_block(state, move_right=False)
        return True

    if key == curses.KEY_RIGHT or match("l"):
        select_adjacent_block(state, move_right=True)
        return True

    if key == curses.KEY_UP or match("k"):
        scroll_selected_block(state, direction=-1, smooth=False)
        return True

    if key == curses.KEY_DOWN or match("j"):
        scroll_selected_block(state, direction=1, smooth=False)
        return True

    if key == curses.KEY_HOME:
        jump_selected_block_edge(state, to_start=True)
        return True

    if key == curses.KEY_END:
        jump_selected_block_edge(state, to_start=False)
        return True

    if key == ctrl_t or match("g", case_sensitive=True):
        state.selected_block = "modules"
        jump_selected_block_edge(state, to_start=True)
        return True

    if key == ctrl_b or match("G", case_sensitive=True):
        state.selected_block = "modules"
        jump_selected_block_edge(state, to_start=False)
        return True

    if key in (curses.KEY_PPAGE,):
        page_scroll_selected_block(state, up=True)
        return True

    if key in (curses.KEY_NPAGE,):
        page_scroll_selected_block(state, up=False)
        return True

    if key in (ord("<"),):
        state.selected_block = "info"
        state.info_scroll = max(0, state.info_scroll - 2)
        return True

    if key in (ord(">"),):
        state.selected_block = "info"
        state.info_scroll += 2
        return True

    if key in (ord("\\"), 9, curses.KEY_BTAB):
        if state.kernel_info:
            delta = -1 if key == curses.KEY_BTAB else 1
            state.kernel_info_index = (state.kernel_info_index + delta) % len(state.kernel_info)
        return True

    if key == curses.KEY_F5 or match("r", case_sensitive=True):
        refresh_all_state(state, force_info=True)
        set_status(state, "Refreshed modules, logs, and kernel info.", False)
        return True

    if match("E", case_sensitive=True):
        state.regex_mode = not state.regex_mode
        refresh_modules_state(state, force_info=True)
        set_status(state, f"Regex search mode: {'on' if state.regex_mode else 'off'}", False)
        return True

    if match("R", case_sensitive=True):
        state.reverse = not state.reverse
        refresh_modules_state(state, force_info=True)
        set_status(state, f"Reverse order: {'on' if state.reverse else 'off'}", False)
        return True

    if match("S", case_sensitive=True):
        state.sort_mode = cycle_sort_mode(state.sort_mode)
        refresh_modules_state(state, force_info=True)
        set_status(state, f"Sort mode: {state.sort_mode}", False)
        return True

    if key in (ctrl_x,):
        rotate_block_positions(state)
        return True

    if key in (ord("/"), 10, 13) or match("s"):
        run_search_prompt(stdscr, state)
        return True

    if key in (ord("+"), curses.KEY_IC) or match("i"):
        run_load_prompt(stdscr, state)
        return True

    if key in (ord("-"), curses.KEY_BACKSPACE, 127, 8) or match("u"):
        schedule_pending_command(state, "unload")
        return True

    if key == curses.KEY_DC or match("x", "b"):
        schedule_pending_command(state, "blacklist")
        return True

    if key in (ctrl_r,):
        schedule_pending_command(state, "reload")
        return True

    if key in (ctrl_l, ctrl_u):
        schedule_pending_command(state, "clear")
        return True

    if match("d"):
        show_dependent_modules_in_info(state)
        return True

    if ord("1") <= key <= ord("9"):
        return handle_number_shortcut(state, key)

    if match("c"):
        run_copy_action(state)
        return True

    if key == ctrl_v or match("v"):
        run_paste_action(state)
        return True

    return True


def read_key_event(stdscr: curses.window) -> tuple[int, bool]:
    """Read key and parse escape sequences for special keys and Alt chords."""
    key = stdscr.getch()
    if key != 27:
        return key, False

    # Collect remaining bytes of an escape sequence.
    sequence: list[int] = []
    deadline = time.monotonic() + 0.03
    while time.monotonic() < deadline:
        next_key = stdscr.getch()
        if next_key == -1:
            curses.napms(1)
            continue
        sequence.append(next_key)
        # Drain quickly available bytes.
        while True:
            tail_key = stdscr.getch()
            if tail_key == -1:
                break
            sequence.append(tail_key)
        break

    if not sequence:
        # Bare Esc key.
        return 27, False

    # Decode ANSI sequence when possible.
    seq_text = "".join(chr(item) for item in sequence if 0 <= item < 256)
    direct_map = {
        "[A": curses.KEY_UP,
        "[B": curses.KEY_DOWN,
        "[C": curses.KEY_RIGHT,
        "[D": curses.KEY_LEFT,
        "[H": curses.KEY_HOME,
        "[F": curses.KEY_END,
        "[Z": curses.KEY_BTAB,
        "OH": curses.KEY_HOME,
        "OF": curses.KEY_END,
    }
    if seq_text in direct_map:
        return direct_map[seq_text], False

    if seq_text.startswith("[") and seq_text.endswith("~"):
        param = seq_text[1:-1]
        param_map = {
            "1": curses.KEY_HOME,
            "2": curses.KEY_IC,
            "3": curses.KEY_DC,
            "4": curses.KEY_END,
            "5": curses.KEY_PPAGE,
            "6": curses.KEY_NPAGE,
            "7": curses.KEY_HOME,
            "8": curses.KEY_END,
        }
        if param in param_map:
            return param_map[param], False

    # Alt+<key> is usually ESC followed by one printable key.
    if len(sequence) == 1:
        return sequence[0], True

    # Unknown escape sequence: swallow it to avoid accidental hotkey triggers.
    return -1, False


def tui_main(stdscr: curses.window, state: TuiState) -> int:
    """Run interactive curses main loop."""
    try:
        curses.use_default_colors()
    except curses.error:
        pass
    stdscr.keypad(True)
    stdscr.nodelay(True)
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    setup_tui_colors(state)

    refresh_all_state(state, force_info=True)
    set_status(
        state,
        "Press '?' for key bindings. Root privileges may be required for module operations.",
        False,
    )

    tick_seconds = max(0.05, state.tickrate_ms / 1000.0)
    needs_redraw = True

    while True:
        updated = False
        now = time.monotonic()
        if not state.show_options:
            if now - state.last_modules_refresh >= tick_seconds:
                refresh_modules_state(state, force_info=False)
                updated = True
            if now - state.last_logs_refresh >= max(1.0, tick_seconds):
                refresh_logs_state(state, limit=DEFAULT_LOG_LINES)
                updated = True
            if now - state.last_kernel_info_refresh >= 10.0:
                refresh_kernel_info_state(state)
                updated = True

        if updated:
            needs_redraw = True

        if needs_redraw:
            draw_tui(stdscr, state)
            needs_redraw = False

        key, alt = read_key_event(stdscr)
        if key == -1:
            time.sleep(0.02)
            continue
        if not handle_key(stdscr, key, state, alt=alt):
            break
        needs_redraw = True

    return 0


def run_tui(args: argparse.Namespace) -> int:
    """Initialize TUI and run it inside curses wrapper."""
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("TUI mode requires an interactive terminal.", file=sys.stderr)
        return 2

    tickrate = max(50, int(args.tickrate))
    state = TuiState(
        sort_mode=args.sort,
        reverse=args.reverse,
        regex_mode=args.regex,
        use_unicode=bool(args.unicode),
        tickrate_ms=tickrate,
        query=args.query or "",
        color_name=args.color,
        accent_color_name=args.accent_color,
    )
    try:
        return curses.wrapper(lambda stdscr: tui_main(stdscr, state))
    except curses.error as exc:
        print(f"Failed to start TUI: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


def command_list(args: argparse.Namespace) -> int:
    """List loaded modules."""
    modules, error = read_modules(args.sort, args.reverse)
    if error:
        print(f"Error reading modules: {error}", file=sys.stderr)
        return 1

    modules, filter_error = filter_modules(modules, args.query, args.regex)
    if filter_error:
        print(f"Error filtering modules: {filter_error}", file=sys.stderr)
        return 1

    print_module_table(modules)
    return 0


def command_info(args: argparse.Namespace) -> int:
    """Show module information."""
    print(get_module_info(args.module))
    return 0


def command_load(args: argparse.Namespace) -> int:
    """Load module command."""
    ok, message = load_module(args.module)
    if ok:
        print(message)
        return 0
    print(f"Error: {message}", file=sys.stderr)
    return 1


def command_unload(args: argparse.Namespace) -> int:
    """Unload module command."""
    ok, message = unload_module(args.module)
    if ok:
        print(message)
        return 0
    print(f"Error: {message}", file=sys.stderr)
    return 1


def command_reload(args: argparse.Namespace) -> int:
    """Reload module command."""
    ok, message = reload_module(args.module)
    if ok:
        print(message)
        return 0
    print(f"Error: {message}", file=sys.stderr)
    return 1


def command_blacklist(args: argparse.Namespace) -> int:
    """Blacklist module command."""
    ok, message = blacklist_module(args.module, blacklist_file=args.file)
    if ok:
        print(message)
        return 0
    print(f"Error: {message}", file=sys.stderr)
    return 1


def command_logs(args: argparse.Namespace) -> int:
    """Print logs, clear logs, or follow logs."""
    if args.clear:
        ok, message = clear_kernel_logs()
        if ok:
            print(message)
        else:
            print(f"Error: {message}", file=sys.stderr)
            return 1

    if args.follow:
        process, command_str, error = start_dmesg_follow()
        if process is None:
            print(f"Error: {error}", file=sys.stderr)
            return 1
        print(f"# Following kernel logs with '{command_str}'. Press Ctrl+C to stop.", file=sys.stderr)
        assert process.stdout is not None
        try:
            for line in process.stdout:
                print(line.rstrip())
        except KeyboardInterrupt:
            pass
        finally:
            process.terminate()
            try:
                process.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                process.kill()
        return 0

    lines, error = read_kernel_logs(limit=max(0, int(args.lines)))
    if not lines:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    for line in lines:
        print(line)
    return 0


def command_clear_logs(_args: argparse.Namespace) -> int:
    """Clear kernel ring buffer."""
    ok, message = clear_kernel_logs()
    if ok:
        print(message)
        return 0
    print(f"Error: {message}", file=sys.stderr)
    return 1


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser."""
    def add_common_module_options(target: argparse.ArgumentParser, include_tickrate: bool = False) -> None:
        """Attach common filtering/sorting options to a subcommand parser."""
        if include_tickrate:
            target.add_argument(
                "-t",
                "--tickrate",
                type=int,
                default=DEFAULT_TICKRATE_MS,
                help="TUI refresh interval in milliseconds (default: 500)",
            )
        target.add_argument(
            "--sort",
            choices=SORT_CHOICES,
            default="none",
            help="Sort module list by selected field (default: none)",
        )
        target.add_argument(
            "-r",
            "--reverse",
            action="store_true",
            help="Reverse module order after sorting",
        )
        target.add_argument(
            "-E",
            "--regex",
            action="store_true",
            help="Interpret search query as a regular expression",
        )
        target.add_argument(
            "-q",
            "--query",
            default="",
            help="Filter module names by query",
        )
        target.add_argument(
            "-a",
            "--accent-color",
            default="white",
            help="Set accent color (name or hex RGB like ffcc00)",
        )
        target.add_argument(
            "-c",
            "--color",
            default="darkgray",
            help="Set main color (name or hex RGB like 4a7da7)",
        )
        target.add_argument(
            "-u",
            "--unicode",
            action="store_true",
            help="Show Unicode symbols in block titles",
        )

    parser = argparse.ArgumentParser(
        prog="kmon_py.py",
        description=(
            "Python utility for managing Linux kernel modules and monitoring "
            "kernel activities."
        ),
    )
    parser.add_argument(
        "-t",
        "--tickrate",
        type=int,
        default=DEFAULT_TICKRATE_MS,
        help="TUI refresh interval in milliseconds (default: 500)",
    )
    parser.add_argument(
        "--sort",
        choices=SORT_CHOICES,
        default="none",
        help="Sort module list by selected field (default: none)",
    )
    parser.add_argument(
        "-r",
        "--reverse",
        action="store_true",
        help="Reverse module order after sorting",
    )
    parser.add_argument(
        "-E",
        "--regex",
        action="store_true",
        help="Interpret search query as a regular expression",
    )
    parser.add_argument(
        "-q",
        "--query",
        default="",
        help="Filter module names by query",
    )
    parser.add_argument(
        "-a",
        "--accent-color",
        default="white",
        help="Set accent color (name or hex RGB like ffcc00)",
    )
    parser.add_argument(
        "-c",
        "--color",
        default="darkgray",
        help="Set main color (name or hex RGB like 4a7da7)",
    )
    parser.add_argument(
        "-u",
        "--unicode",
        action="store_true",
        help="Show Unicode symbols in block titles",
    )

    subparsers = parser.add_subparsers(dest="command")
    tui_parser = subparsers.add_parser("tui", help="Run interactive terminal UI")
    add_common_module_options(tui_parser, include_tickrate=True)

    list_parser = subparsers.add_parser("list", help="List loaded kernel modules")
    add_common_module_options(list_parser, include_tickrate=False)

    sort_parser = subparsers.add_parser("sort", help="Compatibility command to sort modules")
    sort_group = sort_parser.add_mutually_exclusive_group()
    sort_group.add_argument("-s", "--size", action="store_true", help="Sort modules by size")
    sort_group.add_argument("-n", "--name", action="store_true", help="Sort modules by name")
    sort_group.add_argument(
        "-d",
        "--dependent",
        action="store_true",
        help="Sort modules by dependent module count",
    )

    info_parser = subparsers.add_parser("info", help="Show module information via modinfo")
    info_parser.add_argument("module", help="Module name or .ko file path")

    load_parser = subparsers.add_parser("load", help="Load module")
    load_parser.add_argument("module", help="Module name or .ko file path")

    unload_parser = subparsers.add_parser("unload", help="Unload module")
    unload_parser.add_argument("module", help="Module name")

    reload_parser = subparsers.add_parser("reload", help="Reload module")
    reload_parser.add_argument("module", help="Module name")

    blacklist_parser = subparsers.add_parser("blacklist", help="Blacklist module")
    blacklist_parser.add_argument("module", help="Module name")
    blacklist_parser.add_argument(
        "--file",
        default=DEFAULT_BLACKLIST_FILE,
        help=f"Blacklist file path (default: {DEFAULT_BLACKLIST_FILE})",
    )

    logs_parser = subparsers.add_parser("logs", help="Show or follow kernel logs")
    logs_parser.add_argument(
        "-n",
        "--lines",
        default=DEFAULT_LOG_LINES,
        type=int,
        help=f"Number of lines to show (default: {DEFAULT_LOG_LINES})",
    )
    logs_parser.add_argument(
        "-f",
        "--follow",
        action="store_true",
        help="Follow kernel logs in real time",
    )
    logs_parser.add_argument(
        "--clear",
        action="store_true",
        help="Clear ring buffer before showing/following logs",
    )

    subparsers.add_parser("clear-logs", help="Clear kernel ring buffer")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Program entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "sort":
        if args.size:
            args.sort = "size"
        elif args.dependent:
            args.sort = "dependent"
        else:
            args.sort = "name"
        args.command = "list"

    if args.command is None or args.command == "tui":
        return run_tui(args)
    if args.command == "list":
        return command_list(args)
    if args.command == "info":
        return command_info(args)
    if args.command == "load":
        return command_load(args)
    if args.command == "unload":
        return command_unload(args)
    if args.command == "reload":
        return command_reload(args)
    if args.command == "blacklist":
        return command_blacklist(args)
    if args.command == "logs":
        return command_logs(args)
    if args.command == "clear-logs":
        return command_clear_logs(args)

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
