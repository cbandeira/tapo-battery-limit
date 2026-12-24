"""Tray icon that keeps the battery at a chosen limit using a Tapo smart plug."""

import asyncio
import json
import os
import signal
import threading

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("AyatanaAppIndicator3", "0.1")
gi.require_version("Secret", "1")
gi.require_version("Notify", "0.7")
from gi.repository import AyatanaAppIndicator3 as AI, Gio, GLib, Gtk, Notify, Secret

from controller import Config, Controller, Plug, read_system_power
from sound import mute, unmute
from texts import LANGUAGES, system_language, translate

INTERVAL = 30
KEYRING = Secret.Schema.new(
    "io.github.cbandeira.tapo-battery-limit",
    Secret.SchemaFlags.NONE,
    {"app": Secret.SchemaAttributeType.STRING},
)
ATTRIBUTES = {"app": "tapo-battery-limit"}


def load_login():
    text = Secret.password_lookup_sync(KEYRING, ATTRIBUTES, None)
    return tuple(json.loads(text)) if text else None


def save_login(cred, label):
    Secret.password_store_sync(
        KEYRING, ATTRIBUTES, Secret.COLLECTION_DEFAULT, label, json.dumps(cred), None
    )


class App:
    def __init__(self):
        self.cfg = Config.load()
        self.loop = asyncio.new_event_loop()
        self.wake = asyncio.Event()
        self.ctl = Controller(self.cfg, Plug(self.cfg.mac), self.notify)
        self.inhibitor = None
        self.refreshing = False
        self.build_menu()
        self.watch_suspend()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        try:
            cred = load_login()
        except GLib.Error as e:
            cred = None
            print(e.message, flush=True)
            self.notify("keyring")
        if cred:
            self.ctl.set_credentials(cred)
        else:
            GLib.idle_add(self.ask_login)
        asyncio.run_coroutine_threadsafe(self.cycle(), self.loop)

    @property
    def language(self):
        return self.cfg.language or system_language(GLib.get_language_names())

    def t(self, key, **values):
        return translate(self.language, key, **values)

    # --- control loop (asyncio thread) ---
    async def cycle(self):
        while True:
            self.wake.clear()
            try:
                await self.ctl.step()
            except Exception as e:
                self.ctl.error, self.ctl.state = True, "internal_error"
                print(f"{self.t('log_error')}: {e!r}", flush=True)
            GLib.idle_add(self.refresh)
            try:
                await asyncio.wait_for(self.wake.wait(), INTERVAL)
            except asyncio.TimeoutError:
                pass

    def in_loop(self, func, *args):
        def run():
            func(*args)
            self.wake.set()

        self.loop.call_soon_threadsafe(run)

    def notify(self, key, **values):
        if "state" in values:
            values["state"] = self.t(values["state"])
        title, text = self.t(f"{key}_title"), self.t(key, **values)
        print(f"{title}: {text}", flush=True)

        def show():
            try:
                Notify.set_app_name(self.t("app"))
                Notify.Notification.new(title, text, "battery").show()
            except GLib.Error:
                pass

        GLib.idle_add(show)

    # --- menu ---
    def build_menu(self):
        self.ind = AI.Indicator.new(
            "tapo-battery-limit", "battery-missing-symbolic", AI.IndicatorCategory.HARDWARE
        )
        self.ind.set_status(AI.IndicatorStatus.ACTIVE)
        menu = Gtk.Menu()
        self.status_item = Gtk.MenuItem(sensitive=False)
        self.limit_option = Gtk.RadioMenuItem(label="")
        self.full_option = Gtk.RadioMenuItem.new_with_label_from_widget(self.limit_option, "")
        (self.limit_option if self.cfg.enabled else self.full_option).set_active(True)
        self.limit_option.connect("toggled", self.on_toggle)
        set_limit = Gtk.MenuItem(label="")
        set_limit.connect("activate", lambda _: self.ask_limit())
        login = Gtk.MenuItem(label="")
        login.connect("activate", lambda _: self.ask_login())
        quit = Gtk.MenuItem(label="")
        quit.connect("activate", lambda _: self.quit())
        language = Gtk.MenuItem(label="")
        submenu, group = Gtk.Menu(), None
        for code, name in LANGUAGES.items():
            group = Gtk.RadioMenuItem.new_with_label_from_widget(group, name)
            group.set_active(code == self.language)
            group.connect("toggled", self.on_language, code)
            submenu.append(group)
        language.set_submenu(submenu)
        self.labels = {
            "charge_full": self.full_option,
            "set_limit": set_limit,
            "account": login,
            "language": language,
            "quit": quit,
        }
        for item in (
            self.status_item,
            Gtk.SeparatorMenuItem(),
            self.limit_option,
            self.full_option,
            Gtk.SeparatorMenuItem(),
            set_limit,
            login,
            language,
            Gtk.SeparatorMenuItem(),
            quit,
        ):
            menu.append(item)
        menu.show_all()
        self.ind.set_menu(menu)
        self.refresh()

    def refresh(self):
        for key, item in self.labels.items():
            item.set_label(self.t(key))
        self.ind.set_title(self.t("app"))
        level, powered = read_system_power()
        plug = {True: self.t("plug_on"), False: self.t("plug_off"), None: None}[self.ctl.plug_on]
        self.status_item.set_label(
            " · ".join(filter(None, (f"{level}%", plug, self.t(self.ctl.state))))
        )
        self.limit_option.set_label(self.t("limit_to", limit=self.cfg.limit))
        self.refreshing = True
        (self.limit_option if self.cfg.enabled else self.full_option).set_active(True)
        self.refreshing = False
        if self.ctl.error:
            icon = "dialog-warning-symbolic"
        else:
            suffix = "-plugged-in" if self.cfg.enabled else "-charging" if powered else ""
            icon = f"battery-level-{level // 10 * 10}{suffix}-symbolic"
        self.ind.set_icon_full(icon, self.t("app"))
        self.ind.set_label(f"≤{self.cfg.limit}%" if self.cfg.enabled else "100%", "100%")
        return False

    def on_toggle(self, item):
        if not self.refreshing:
            self.in_loop(self.ctl.set_enabled, item.get_active())

    def on_language(self, item, code):
        if item.get_active():
            self.cfg.language = code
            self.cfg.save()
            self.refresh()
            if self.inhibitor is not None:  # the reason is shown by "systemd-inhibit --list"
                old = self.inhibitor
                self.inhibit()
                if self.inhibitor != old:
                    os.close(old)

    def dialog(self, title):
        d = Gtk.Dialog(title=self.t(title))
        d.add_buttons(
            self.t("cancel"), Gtk.ResponseType.CANCEL, self.t("save"), Gtk.ResponseType.OK
        )
        return d

    def ask_limit(self):
        d = self.dialog("limit_title")
        d.set_default_response(Gtk.ResponseType.OK)
        field = Gtk.SpinButton.new_with_range(30, 95, 1)
        field.set_value(self.cfg.limit)
        field.set_activates_default(True)
        self.fill(d, [(self.t("limit_field"), field)], self.t("limit_note", margin=self.cfg.margin))
        if d.run() == Gtk.ResponseType.OK:
            field.update()
            self.cfg.limit = field.get_value_as_int()
            self.cfg.save()
            self.loop.call_soon_threadsafe(self.wake.set)
            self.refresh()
        d.destroy()

    def ask_login(self):
        d = self.dialog("account_title")
        d.set_default_response(Gtk.ResponseType.OK)
        email = Gtk.Entry(activates_default=True, width_chars=32)
        password = Gtk.Entry(
            activates_default=True, visibility=False, input_purpose=Gtk.InputPurpose.PASSWORD
        )
        self.fill(
            d, [(self.t("email"), email), (self.t("password"), password)], self.t("account_note")
        )
        if d.run() == Gtk.ResponseType.OK and email.get_text().strip() and password.get_text():
            cred = (email.get_text().strip(), password.get_text())
            try:
                save_login(cred, self.t("keyring_label"))
            except GLib.Error as e:
                print(e.message, flush=True)
                self.notify("not_saved")
            self.in_loop(self.ctl.set_credentials, cred)
        d.destroy()
        return False

    @staticmethod
    def fill(dialog, rows, note):
        grid = Gtk.Grid(row_spacing=10, column_spacing=12, margin=16)
        for i, (label, field) in enumerate(rows):
            grid.attach(Gtk.Label(label=label, xalign=0), 0, i, 1, 1)
            grid.attach(field, 1, i, 1, 1)
        grid.attach(Gtk.Label(label=note, xalign=0), 0, len(rows), 2, 1)
        dialog.get_content_area().add(grid)
        dialog.show_all()

    def quit(self):
        # Nothing turns the plug back on without the app: restore power before quitting.
        async def restore_power():
            if self.ctl.plug_on is False:
                await self.ctl.plug.switch(True)

        try:
            asyncio.run_coroutine_threadsafe(restore_power(), self.loop).result(20)
        except Exception:
            self.notify("left_off")
        Gtk.main_quit()

    # --- suspend/shutdown: hold the system for up to ~4 s to turn the plug off ---
    def watch_suspend(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        for signal_name in ("PrepareForSleep", "PrepareForShutdown"):
            self.bus.signal_subscribe(
                "org.freedesktop.login1",
                "org.freedesktop.login1.Manager",
                signal_name,
                "/org/freedesktop/login1",
                None,
                Gio.DBusSignalFlags.NONE,
                self.on_stop,
            )
        self.inhibit()

    def inhibit(self):
        try:
            _, fds = self.bus.call_with_unix_fd_list_sync(
                "org.freedesktop.login1",
                "/org/freedesktop/login1",
                "org.freedesktop.login1.Manager",
                "Inhibit",
                GLib.Variant(
                    "(ssss)", ("sleep:shutdown", self.t("app"), self.t("inhibitor"), "delay")
                ),
                GLib.VariantType("(h)"),
                Gio.DBusCallFlags.NONE,
                -1,
                None,
                None,
            )
            self.inhibitor = fds.steal_fds()[0]
        except GLib.Error as e:
            print(f"{self.t('log_error')}: {e.message}", flush=True)

    def on_stop(self, _c, _s, _p, _i, _signal, params):
        if params.unpack()[0]:
            try:
                asyncio.run_coroutine_threadsafe(self.ctl.before_stop(), self.loop).result(4)
            except Exception as e:
                print(f"{self.t('log_error')}: {e!r}", flush=True)
            if self.inhibitor is not None:
                os.close(self.inhibitor)
                self.inhibitor = None
        else:
            if self.inhibitor is None:
                self.inhibit()
            self.loop.call_soon_threadsafe(self.wake.set)


if __name__ == "__main__":
    Notify.init("tapo-battery-limit")
    theme = Gio.Settings.new("org.gnome.desktop.sound").get_string("theme-name")
    sounds = os.path.join(GLib.get_user_data_dir(), "sounds")

    def on_signal(*_):  # systemd stops the app with SIGTERM
        unmute(theme, sounds)
        os._exit(0)

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    try:
        mute(theme, sounds)
    except OSError as e:
        print(repr(e), flush=True)
    try:
        App()
        Gtk.main()
    finally:
        unmute(theme, sounds)
