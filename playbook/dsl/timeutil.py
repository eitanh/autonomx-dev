from datetime import timedelta
import re

def parse_iso_duration(s: str) -> timedelta:
    """
    Supports PT#H#M#S (e.g., PT10M, PT30S, PT1H15M).
    Raises ValueError on unsupported formats.
    """
    if not s or not s.startswith("PT"):
        raise ValueError(f"Unsupported duration: {s!r}")
    h = m = sec = 0
    for num, unit in re.findall(r"(\d+)([HMS])", s):
        n = int(num)
        if unit == "H":
            h = n
        elif unit == "M":
            m = n
        elif unit == "S":
            sec = n
    return timedelta(hours=h, minutes=m, seconds=sec)
