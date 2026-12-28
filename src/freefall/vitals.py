"""How this Mac is doing: memory, processor, graphics, battery and disk.

"Check my computer vitals", "how much battery do I have": answered on this Mac
in half a second, with no model and no screenshot (`asked`, `sentence`). A
longer request that mentions them ("check my RAM and tell Claude") goes to the
model with the same numbers (`mentioned`, `sentence`). macOS only, and only
for the app that started the brain: another client may be another computer.
"""

import ctypes
import re
import shutil
import subprocess
import sys
import time

PARTS = {
    "memory": {"ram", "memory"},
    "processor": {"cpu", "processor"},
    "graphics": {"gpu", "graphics"},
    "battery": {"battery", "charge"},
    "disk": {"disk", "storage", "ssd"},
}
_MAC = {"computer", "computer's", "mac", "mac's", "macbook", "laptop", "laptop's", "system", "machine", "pc"}
_ALL = {"vitals", "vital", "stats", "health", "status"}
# With one of these a single part is a question about now, not about the word ("what is RAM").
_NOW = {"my", "much", "usage", "used", "using", "left", "free", "percent", "percentage", "level", "now", "check", "full"}
_FILL = set(
    "tell me give show read say what what's whats is are how how's hows many the this your of on in at for with and please can could "
    "you uh um ah oh so just like right today have do does i it its doing going running usage out loud all every everything "
    "me about a an there got get any".split()
)
_WORDS = _MAC | _ALL | _NOW | _FILL | {"space"} | set().union(*PARTS.values())


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z']+", text.lower().replace("’", "'"))


def asked(text: str) -> str | None:
    """The parts the whole request asks about ("memory battery", "all"), or
    None when it asks for anything else too."""
    words = _words(text)
    if not words or len(words) > 24 or words[0] in ("free", "charge") or any(w not in _WORDS for w in words):
        return None
    have = set(words)
    parts = [p for p, names in PARTS.items() if names & have]
    if "space" in have and "disk" not in parts and have & (_MAC | {"left", "free"}):
        parts.append("disk")
    if parts and have & (_NOW | _MAC):
        return " ".join(parts) if not have & {"vitals", "vital", "everything"} else "all"
    if have & {"vitals", "vital"} or (have & _MAC and (have & _ALL or {"how", "doing"} <= have or {"how's", "doing"} <= have)):
        return "all"
    return None


def mentioned(text: str) -> bool:
    """A longer request that needs the numbers."""
    have = set(_words(text))
    return bool(have & {"vitals", "ram", "cpu", "gpu"} or have & {"battery", "memory", "storage"} and have & (_MAC | {"my"}))


def _run(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=2, stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _number(pattern: str, text: str) -> int | None:
    m = re.search(pattern, text)
    return int(m[1]) if m else None


def _memory() -> int | None:
    """Used, as Activity Monitor counts it: apps, wired and compressed."""
    text, total = _run("/usr/bin/vm_stat"), _number(r"(\d+)", _run("/usr/sbin/sysctl", "-n", "hw.memsize"))
    page = _number(r"page size of (\d+)", text)
    counts = [_number(rf"{name}:\s+(\d+)", text) for name in
              ("Anonymous pages", "Pages wired down", "Pages occupied by compressor", "Pages purgeable")]
    if not total or not page or None in counts:
        return None
    app, wired, compressed, purgeable = counts
    return round(100 * (app - purgeable + wired + compressed) * page / total)


def _ticks() -> list[int] | None:
    try:
        lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        lib.mach_host_self.restype = ctypes.c_uint
        load, count = (ctypes.c_uint * 4)(), ctypes.c_uint(4)
        return list(load) if lib.host_statistics(lib.mach_host_self(), 3, load, ctypes.byref(count)) == 0 else None
    except (OSError, AttributeError):
        return None


def _processor(wait_s: float = 0.4, tries: int = 4) -> int | None:
    before = after = _ticks()
    while before and after == before and tries:
        # macOS answers a second ask within the same second with the old counts.
        time.sleep(wait_s)
        after, tries = _ticks(), tries - 1
    if not before or not after:
        return None
    user, system, idle, nice = ((b - a) % 2**32 for a, b in zip(before, after, strict=True))
    total = user + system + idle + nice
    return round(100 * (total - idle) / total) if total else None


def read(parts: str = "all") -> dict[str, int | bool]:
    """The numbers asked for; what could not be read is left out."""
    want = set(PARTS) if parts == "all" else set(parts.split())
    out: dict[str, int | bool | None] = {}
    if sys.platform != "darwin":
        return {}
    if "memory" in want:
        out["memory"] = _memory()
    if "processor" in want:
        out["processor"] = _processor()
    if "graphics" in want:
        out["graphics"] = _number(r'"Device Utilization %"=(\d+)', _run("/usr/sbin/ioreg", "-r", "-d", "1", "-w", "0", "-c", "IOAccelerator"))
    if "battery" in want:
        text = _run("/usr/bin/pmset", "-g", "batt")
        out["battery"] = _number(r"(\d+)%", text)
        out["plugged"] = "AC Power" in text
    if "disk" in want:
        try:
            out["disk"] = shutil.disk_usage("/System/Volumes/Data").free // 10**9
        except OSError:
            pass
    return {k: v for k, v in out.items() if v is not None}


def words(v: dict[str, int | bool], whole: bool = True) -> str:
    """`v` as one says it. `whole`: how the Mac is doing comes first."""
    use = [f"{name} {'is ' if name == 'memory' else ''}at {v[name]} percent" for name in ("memory", "processor", "graphics") if name in v]
    said = [", ".join(use[:-1]) + (" and " if len(use) > 1 else "") + use[-1]] if use else []
    if "battery" in v:
        said.append(f"battery is at {v['battery']} percent" + (" and plugged in" if v.get("plugged") else ""))
    if "disk" in v:
        said.append(f"you have {v['disk']} gigabytes of disk space free")
    if not said:
        return "I couldn't read that on this Mac."
    warn = []
    if v.get("battery", 100) <= 20 and not v.get("plugged"):
        warn.append("plug it in soon")
    if v.get("memory", 0) >= 90:
        warn.append("memory is nearly full, so close an app you don't need")
    if v.get("processor", 0) >= 85:
        warn.append("something is keeping the processor very busy")
    if v.get("disk", 100) < 15:
        warn.append("the disk is nearly full")
    if warn:
        said.append(" and ".join(warn))
    elif whole:
        said.insert(0, "your Mac is doing fine")
    return " ".join(s[0].upper() + s[1:] + "." for s in said)


def sentence(parts: str = "all") -> str:
    return words(read(parts), whole=parts == "all")
