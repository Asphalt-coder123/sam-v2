import platform
import shutil
import subprocess
import psutil
from config import THERMAL_WARN_C, THERMAL_CRITICAL_C

def get_battery_info() -> dict:
    try:
        b = psutil.sensors_battery()
        if b is None:
            return {"percent": None, "plugged": None, "summary": "AC / No battery sensor"}
        pct = round(b.percent)
        state = "charging/plugged" if b.power_plugged else "on battery"
        return {"percent": pct, "plugged": b.power_plugged, "summary": f"{pct}% ({state})"}
    except Exception:
        return {"percent": None, "plugged": None, "summary": "Unavailable"}

def get_temperature_c() -> float | None:
    try:
        temps = psutil.sensors_temperatures()
        if temps:
            for entries in temps.values():
                for item in entries:
                    if item.current and item.current > 0:
                        return round(float(item.current), 1)
    except Exception:
        pass

    if platform.system().lower() == "windows":
        try:
            cmd = [
                "powershell", "-NoProfile", "-Command",
                "(Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction SilentlyContinue | "
                "Select-Object -First 1 -ExpandProperty CurrentTemperature)"
            ]
            out = subprocess.check_output(cmd, text=True, timeout=3, stderr=subprocess.DEVNULL).strip()
            if out and out.isdigit():
                c = (int(out) / 10.0) - 273.15
                if 10.0 <= c <= 120.0:
                    return round(c, 1)
        except Exception:
            pass
    return None

def run_diagnostic(persona: str = "jarvis") -> dict:
    honorific = "sir" if persona == "jarvis" else "boss"
    cpu_pct = psutil.cpu_percent(interval=0.25)
    mem = psutil.virtual_memory()
    disk = shutil.disk_usage("C:\\" if platform.system().lower() == "windows" else "/")
    disk_used_pct = round(((disk.total - disk.free) / disk.total) * 100, 1)
    batt = get_battery_info()
    temp_c = get_temperature_c()
    temp_str = f"{temp_c}C" if temp_c is not None else "nominal (sensor unexposed)"

    spoken = (
        f"Suit check complete, {honorific}. CPU is at {cpu_pct} percent, "
        f"memory is at {mem.percent} percent of {round(mem.total / (1024**3), 1)} gigabytes, "
        f"storage is {disk_used_pct} percent full, core temperature reads {temp_str}, "
        f"and battery is {batt['summary']}."
    )
    return {
        "cpu_percent": cpu_pct,
        "ram_percent": mem.percent,
        "ram_used_gb": round(mem.used / (1024**3), 1),
        "ram_total_gb": round(mem.total / (1024**3), 1),
        "disk_used_pct": disk_used_pct,
        "temp_c": temp_c,
        "battery": batt["summary"],
        "spoken": spoken,
    }

def check_thermal_guard(persona: str = "jarvis") -> tuple[str, str | None]:
    honorific = "sir" if persona == "jarvis" else "boss"
    temp_c = get_temperature_c()
    if temp_c is None:
        return "ok", None
    if temp_c >= THERMAL_CRITICAL_C:
        return "critical", f"Warning, {honorific}: laptop temperature has hit {temp_c} degrees Celsius. Pausing heavy tasks to protect the hardware."
    if temp_c >= THERMAL_WARN_C:
        return "warm", f"Heads up, {honorific}: the laptop is getting warm at {temp_c} degrees Celsius. Throttling background load."
    return "ok", None

def list_open_windows_or_apps() -> list[str]:
    items = []
    if platform.system().lower() == "windows":
        try:
            cmd = [
                "powershell", "-NoProfile", "-Command",
                "Get-Process | Where-Object { $_.MainWindowTitle -ne '' } | Select-Object -ExpandProperty MainWindowTitle -Unique"
            ]
            out = subprocess.check_output(cmd, text=True, timeout=3, stderr=subprocess.DEVNULL)
            items = [line.strip() for line in out.splitlines() if line.strip()]
        except Exception:
            pass
    if not items:
        seen = set()
        for p in psutil.process_iter(["name"]):
            name = (p.info.get("name") or "").strip()
            if name and name.lower() not in seen and not name.lower().startswith(("svchost", "conhost", "runtimebroker")):
                seen.add(name.lower())
                items.append(name)
            if len(items) >= 12:
                break
    return items[:15]