"""Charge limit logic: decides when to turn the plug on or off. No UI."""

import asyncio
import json
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path

CONFIG = Path.home() / ".config/tapo-battery-limit/config.json"
SYS = Path("/sys/class/power_supply")
LOW_BATTERY = 20
CHARGER_TIMEOUT = 15  # s for the laptop to notice that the charger lost or gained power


@dataclass
class Config:
    limit: int = 60
    margin: int = 5
    enabled: bool = False  # starts off: the plug is not touched until the user enables the limit
    mac: str = ""
    language: str = ""  # "pt", "en" or empty = system language

    @classmethod
    def load(cls):
        try:
            data = json.loads(CONFIG.read_text())
        except (OSError, ValueError):
            return cls()
        return cls(**{f.name: data[f.name] for f in fields(cls) if f.name in data})

    def save(self):
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2))
        tmp.replace(CONFIG)


def read_system_power():
    """(percentage, is the charger powered?)"""
    return (
        int((SYS / "BAT0/capacity").read_text()),
        (SYS / "ADP1/online").read_text().strip() == "1",
    )


def decide(level, powered, plug_on, limit, margin):
    """True = turn the plug on, False = turn it off, None = leave it alone."""
    if plug_on and powered and level >= limit:
        return False
    if not plug_on and not powered and level <= limit - margin:
        return True
    return None


# states and notifications are texts.py keys, translated when displayed
class LoginRejected(Exception):
    pass


class PlugMissing(Exception):
    pass


class Plug:
    """P110 on the local network. The login is only sent to the device with the known MAC."""

    def __init__(self, mac):
        self.mac = mac
        self.credentials = None
        self._dev = None

    async def _find_ip(self):
        from tapo import ApiClient

        for _ in range(3):  # Wi-Fi broadcasts sometimes get lost
            found = await ApiClient.discover_devices_raw("255.255.255.255", 3)
            async for item in found:
                try:
                    r = item.get()
                    if r.message["result"]["mac"].replace("-", ":").lower() == self.mac.lower():
                        return r.ip
                except Exception:
                    continue
        raise PlugMissing("plug_missing")

    async def _connect(self):
        from tapo import ApiClient

        if not self.credentials:
            raise LoginRejected("login_missing")
        ip = await self._find_ip()
        try:
            self._dev = await asyncio.wait_for(ApiClient(*self.credentials).p110(ip), 15)
        except Exception as e:
            if any(
                p in repr(e).lower() for p in ("credential", "unauthorized", "password", "-1501")
            ):
                raise LoginRejected("login_rejected") from e
            raise

    async def _call(self, method):
        for attempt in (1, 2):  # sessions expire; reconnect once
            if self._dev is None:
                await self._connect()
            try:
                return await asyncio.wait_for(getattr(self._dev, method)(), 8)
            except Exception:
                self._dev = None
                if attempt == 2:
                    raise

    async def is_on(self):
        return (await self._call("get_device_info")).device_on

    async def switch(self, turn_on):
        await self._call("on" if turn_on else "off")


class Controller:
    def __init__(self, cfg, plug, notify, read_power=read_system_power, timeout=CHARGER_TIMEOUT):
        self.cfg, self.plug, self.notify = cfg, plug, notify
        self.read_power, self.timeout = read_power, timeout
        self.state = "starting"
        self.error = False
        self.plug_on = None
        self.confirmed = False  # have we seen the charger react to this plug?
        self.release = False  # turn the plug on as soon as possible (100% mode)
        self.login_rejected = False  # do not retry: the plug locks out after repeated failures
        self._failures = 0
        self._next_try = 0.0
        self._low_notified = False
        self._lock = asyncio.Lock()

    async def _wait_charger(self, value):
        deadline = time.monotonic() + self.timeout
        while True:
            if self.read_power()[1] == value:
                return True
            if time.monotonic() >= deadline:
                return False
            await asyncio.sleep(min(1, self.timeout / 5))

    def set_enabled(self, enabled):
        self.cfg.enabled = enabled
        self.cfg.save()
        self.release = not enabled
        self._next_try = 0

    def set_credentials(self, cred):
        self.plug.credentials = cred
        self.plug._dev = None
        self.login_rejected, self._failures, self._next_try = False, 0, 0

    async def step(self):
        async with self._lock:
            level, powered = self.read_power()
            if powered or level > LOW_BATTERY + 5:
                self._low_notified = False
            if not self.login_rejected and time.monotonic() >= self._next_try:
                try:
                    await self._control(level, powered)
                    self.error, self._failures = False, 0
                except LoginRejected as e:
                    self.login_rejected = self.error = True
                    self.plug_on = None
                    self.state = str(e)
                except Exception as e:
                    self._failures += 1
                    self._next_try = time.monotonic() + min(30 * 2 ** (self._failures - 1), 300)
                    self.plug_on = None
                    self.error = not isinstance(e, PlugMissing)
                    self.state = "no_response" if self.error else "plug_missing"
                    if self.error:
                        print(repr(e), flush=True)
            level, powered = self.read_power()
            if level <= LOW_BATTERY and not powered and not self._low_notified:
                self._low_notified = True
                self.notify("low", level=level, state=self.state)

    async def _control(self, level, powered):
        self.plug_on = await self.plug.is_on()
        if self.release:
            if not self.plug_on:
                await self.plug.switch(True)
                self.plug_on = True
            self.release = False
        if not self.cfg.enabled:
            self.state = "no_limit"
            return
        action = decide(level, powered, self.plug_on, self.cfg.limit, self.cfg.margin)
        if action is not None:
            await self.plug.switch(action)
            self.plug_on = action
            reacted = await self._wait_charger(action)
            if action is False and not reacted:
                # We cut power to something else (e.g. a monitor): restore it and stop.
                await self.plug.switch(True)
                self.plug_on, self.confirmed = True, False
                self.cfg.enabled = False
                self.cfg.save()
                self.notify("disabled")
                self.state = "not_on_plug"
                return
            self.confirmed = reacted
        if self.plug_on:
            self.state = "charging" if self.read_power()[1] else "unplugged"
        elif self.read_power()[1]:
            self.state = "other_charger"
        else:
            self.state = "on_battery"

    async def before_stop(self):
        """Suspend/shutdown: avoid charging to 100% while the app is not running."""
        if not (self.cfg.enabled and self.confirmed and self.plug_on):
            return
        if self.read_power()[0] > self.cfg.limit - self.cfg.margin:
            await self.plug.switch(False)
            self.plug_on = False


async def list_plugs():
    from tapo import ApiClient

    async for item in await ApiClient.discover_devices_raw("255.255.255.255", 5):
        try:
            r = item.get()
            d = r.message["result"]
            print(d["mac"].replace("-", ":"), d["device_model"], r.ip)
        except Exception as e:
            print("skipped:", e)


if __name__ == "__main__":
    asyncio.run(list_plugs())
