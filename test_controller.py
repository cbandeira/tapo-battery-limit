import re
import tempfile
import unittest
from pathlib import Path
import controller
from controller import Config, Controller, LoginRejected, PlugMissing, decide
from sound import mute, unmute
from texts import TEXTS, system_language

controller.CONFIG = Path(tempfile.mkdtemp()) / "config.json"


class FakePlug:
    def __init__(self, on=True, on_charger=True):
        self.on, self.on_charger, self.level, self.ac = on, on_charger, 60, True
        self.actions, self.error, self.calls = [], None, 0

    def read_power(self):
        return self.level, (self.on if self.on_charger else self.ac)

    async def is_on(self):
        self.calls += 1
        if self.error:
            raise self.error
        return self.on

    async def switch(self, v):
        self.on = v
        self.actions.append(v)


def make(t, **kw):
    notices = []
    c = Controller(
        Config(**{"enabled": True, **kw}),
        t,
        lambda *a, **k: notices.append((a, k)),
        t.read_power,
        0.05,
    )
    return c, notices


class Tests(unittest.IsolatedAsyncioTestCase):
    def test_decide(self):
        for args, expected in [
            ((60, True, True), False),
            ((59, True, True), None),
            ((56, False, False), None),
            ((55, False, False), True),
            ((100, False, True), None),
            ((40, True, False), None),
        ]:
            self.assertIs(decide(*args, 60, 5), expected, args)

    async def test_full_cycle(self):
        t = FakePlug()
        c, _ = make(t)
        for n in (59, 60, 58, 56, 55, 57, 60):
            t.level = n
            await c.step()
        self.assertEqual(t.actions, [False, True, False])
        self.assertTrue(c.confirmed)

    async def test_other_device_gets_power_back(self):
        t = FakePlug(on_charger=False)
        c, notices = make(t)
        await c.step()
        await c.step()
        self.assertEqual(t.actions, [False, True])
        self.assertFalse(c.cfg.enabled)
        self.assertEqual(len(notices), 1)

    async def test_disabled_leaves_plug_alone(self):
        t = FakePlug()
        t.level = 100
        c, _ = make(t, enabled=False)
        await c.step()
        await c.before_stop()
        self.assertEqual(t.actions, [])

    async def test_release_to_100(self):
        t = FakePlug(on=False)
        t.level = 58
        c, _ = make(t)
        c.set_enabled(False)
        t.error = PlugMissing("x")
        await c.step()
        t.error = None
        c._next_try = 0
        await c.step()
        self.assertEqual(t.actions, [True])

    async def test_rejected_login_is_not_retried(self):
        t = FakePlug()
        t.error = LoginRejected("x")
        c, _ = make(t)
        for _ in range(5):
            await c.step()
        self.assertEqual(t.calls, 1)

    async def test_missing_plug_backs_off_and_warns_low_battery_once(self):
        t = FakePlug(on=False)
        t.level = 18
        t.error = PlugMissing("x")
        c, notices = make(t)
        for _ in range(3):
            await c.step()
        self.assertEqual((t.calls, len(notices)), (1, 1))

    async def test_suspend(self):
        t = FakePlug()
        t.level = 58
        c, _ = make(t)
        await c.step()
        await c.before_stop()
        self.assertEqual(t.actions, [])  # not confirmed yet
        c.confirmed = True
        await c.before_stop()
        self.assertEqual(t.actions, [False])
        t.on, c.plug_on, t.level = True, True, 40
        await c.before_stop()
        self.assertEqual(t.actions, [False])  # low battery: keep charging

    async def test_every_state_and_notice_is_translated(self):
        used = set(
            re.findall(
                r'(?:self\.t|state =|else|Rejected|Missing)\(?\s*"(\w+)"',
                Path("app.py").read_text() + Path("controller.py").read_text(),
            )
        )
        for key in re.findall(
            r'notify\("(\w+)"', Path("app.py").read_text() + Path("controller.py").read_text()
        ):
            used |= {key, key + "_title"}
        self.assertEqual({c for c in used if c not in TEXTS and c != "off"}, set())
        for c, (pt, en) in TEXTS.items():
            self.assertEqual(re.findall(r"{\w+}", pt), re.findall(r"{\w+}", en), c)

    def test_sound_is_muted_and_restored(self):
        with tempfile.TemporaryDirectory() as sounds:
            path = Path(sounds) / "Yaru/stereo/power-plug.disabled"
            mute("Yaru", sounds)
            mute("Yaru", sounds)  # e.g. left behind by a crash
            self.assertTrue(path.exists())
            unmute("Yaru", sounds)
            unmute("Yaru", sounds)
            self.assertFalse(path.exists())
            path.touch()  # muted by the user
            mute("Yaru", sounds)
            unmute("Yaru", sounds)
            self.assertTrue(path.exists())

    def test_system_language(self):
        for names, expected in [
            (["pt_BR.UTF-8", "pt"], "pt"),
            (["pt_PT"], "pt"),
            (["en_US"], "en"),
            (["fr_FR"], "en"),
            (["C"], "en"),
            ([], "en"),
        ]:
            self.assertEqual(system_language(names), expected)


unittest.main()
