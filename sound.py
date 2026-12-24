"""Mutes the sound GNOME plays when the charger gets power, while the app is running.

GNOME plays it even with system sounds turned off. The sound theme specification lets a
"<sound>.disabled" file in the user's folder mute a single sound of a theme.
"""

from pathlib import Path

MARK = "Created by tapo-battery-limit; removed when it closes.\n"


def _file(theme, sounds):
    return Path(sounds) / theme / "stereo/power-plug.disabled"


def mute(theme, sounds):
    path = _file(theme, sounds)
    if not path.exists():  # the user may have muted it already: leave their file alone
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(MARK)


def unmute(theme, sounds):
    path = _file(theme, sounds)
    if path.is_file() and path.read_text(errors="replace") == MARK:
        path.unlink()
