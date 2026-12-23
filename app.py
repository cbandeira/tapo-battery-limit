"""Tray icon that keeps the battery at a chosen limit using a Tapo smart plug."""
import asyncio
import json
import os
import threading

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("AyatanaAppIndicator3", "0.1")
gi.require_version("Secret", "1")
gi.require_version("Notify", "0.7")
from gi.repository import AyatanaAppIndicator3 as AI, Gio, GLib, Gtk, Notify, Secret

from controle import Config, Controle, Tomada, ler_energia
from textos import IDIOMAS, idioma_do_sistema, traduzir

INTERVALO = 30
CHAVEIRO = Secret.Schema.new("br.limite-bateria", Secret.SchemaFlags.NONE,
                             {"app": Secret.SchemaAttributeType.STRING})
ATRIBUTOS = {"app": "limite-bateria"}


def ler_login():
    texto = Secret.password_lookup_sync(CHAVEIRO, ATRIBUTOS, None)
    return tuple(json.loads(texto)) if texto else None


def salvar_login(cred, rotulo):
    Secret.password_store_sync(CHAVEIRO, ATRIBUTOS, Secret.COLLECTION_DEFAULT,
                               rotulo, json.dumps(cred), None)


class App:
    def __init__(self):
        self.cfg = Config.ler()
        self.loop = asyncio.new_event_loop()
        self.acordar = asyncio.Event()
        self.ctl = Controle(self.cfg, Tomada(self.cfg.mac), self.avisar)
        self.inibidor = None
        self.atualizando = False
        self.montar_menu()
        self.vigiar_suspensao()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        try:
            cred = ler_login()
        except GLib.Error as e:
            cred = None
            print(e.message, flush=True)
            self.avisar("chaveiro")
        if cred:
            self.ctl.novas_credenciais(cred)
        else:
            GLib.idle_add(self.pedir_login)
        asyncio.run_coroutine_threadsafe(self.ciclo(), self.loop)

    @property
    def idioma(self):
        return self.cfg.idioma or idioma_do_sistema(GLib.get_language_names())

    def t(self, chave, **valores):
        return traduzir(self.idioma, chave, **valores)

    # --- control loop (asyncio thread) ---
    async def ciclo(self):
        while True:
            self.acordar.clear()
            try:
                await self.ctl.passo()
            except Exception as e:
                self.ctl.erro, self.ctl.estado = True, "erro_interno"
                print(f"{self.t('log_erro')}: {e!r}", flush=True)
            GLib.idle_add(self.atualizar)
            try:
                await asyncio.wait_for(self.acordar.wait(), INTERVALO)
            except asyncio.TimeoutError:
                pass

    def no_laco(self, func, *args):
        def executar():
            func(*args)
            self.acordar.set()
        self.loop.call_soon_threadsafe(executar)

    def avisar(self, chave, **valores):
        if "estado" in valores:
            valores["estado"] = self.t(valores["estado"])
        titulo, texto = self.t(f"{chave}_titulo"), self.t(chave, **valores)
        print(f"{titulo}: {texto}", flush=True)
        def mostrar():
            try:
                Notify.set_app_name(self.t("app"))
                Notify.Notification.new(titulo, texto, "battery").show()
            except GLib.Error:
                pass
        GLib.idle_add(mostrar)

    # --- menu ---
    def montar_menu(self):
        self.ind = AI.Indicator.new("limite-bateria", "battery-missing-symbolic",
                                    AI.IndicatorCategory.HARDWARE)
        self.ind.set_status(AI.IndicatorStatus.ACTIVE)
        menu = Gtk.Menu()
        self.linha = Gtk.MenuItem(sensitive=False)
        self.op_limite = Gtk.RadioMenuItem(label="")
        self.op_livre = Gtk.RadioMenuItem.new_with_label_from_widget(
            self.op_limite, "")
        (self.op_limite if self.cfg.ativo else self.op_livre).set_active(True)
        self.op_limite.connect("toggled", self.ao_alternar)
        ajustar = Gtk.MenuItem(label="")
        ajustar.connect("activate", lambda _: self.pedir_limite())
        login = Gtk.MenuItem(label="")
        login.connect("activate", lambda _: self.pedir_login())
        sair = Gtk.MenuItem(label="")
        sair.connect("activate", lambda _: self.sair())
        idioma = Gtk.MenuItem(label="")
        submenu, grupo = Gtk.Menu(), None
        for codigo, nome in IDIOMAS.items():
            grupo = Gtk.RadioMenuItem.new_with_label_from_widget(grupo, nome)
            grupo.set_active(codigo == self.idioma)
            grupo.connect("toggled", self.ao_mudar_idioma, codigo)
            submenu.append(grupo)
        idioma.set_submenu(submenu)
        self.rotulos = {"livre": self.op_livre, "ajustar": ajustar, "conta": login,
                        "idioma": idioma, "sair": sair}
        for item in (self.linha, Gtk.SeparatorMenuItem(), self.op_limite, self.op_livre,
                     Gtk.SeparatorMenuItem(), ajustar, login, idioma, Gtk.SeparatorMenuItem(), sair):
            menu.append(item)
        menu.show_all()
        self.ind.set_menu(menu)
        self.atualizar()

    def atualizar(self):
        for chave, item in self.rotulos.items():
            item.set_label(self.t(chave))
        self.ind.set_title(self.t("app"))
        nivel, na_energia = ler_energia()
        tomada = {True: self.t("tomada_ligada"), False: self.t("tomada_desligada"),
                  None: None}[self.ctl.tomada_ligada]
        self.linha.set_label(" · ".join(filter(None, (f"{nivel}%", tomada, self.t(self.ctl.estado)))))
        self.op_limite.set_label(self.t("limitar", limite=self.cfg.limite))
        self.atualizando = True
        (self.op_limite if self.cfg.ativo else self.op_livre).set_active(True)
        self.atualizando = False
        if self.ctl.erro:
            icone = "dialog-warning-symbolic"
        else:
            sufixo = "-plugged-in" if self.cfg.ativo else "-charging" if na_energia else ""
            icone = f"battery-level-{nivel // 10 * 10}{sufixo}-symbolic"
        self.ind.set_icon_full(icone, self.t("app"))
        self.ind.set_label(f"≤{self.cfg.limite}%" if self.cfg.ativo else "100%", "100%")
        return False

    def ao_alternar(self, item):
        if not self.atualizando:
            self.no_laco(self.ctl.definir_ativo, item.get_active())

    def ao_mudar_idioma(self, item, codigo):
        if item.get_active():
            self.cfg.idioma = codigo
            self.cfg.salvar()
            self.atualizar()
            if self.inibidor is not None:  # the reason is shown by "systemd-inhibit --list"
                antigo = self.inibidor
                self.inibir()
                if self.inibidor != antigo:
                    os.close(antigo)

    def dialogo(self, titulo):
        d = Gtk.Dialog(title=self.t(titulo))
        d.add_buttons(self.t("cancelar"), Gtk.ResponseType.CANCEL,
                      self.t("salvar"), Gtk.ResponseType.OK)
        return d

    def pedir_limite(self):
        d = self.dialogo("limite_titulo")
        d.set_default_response(Gtk.ResponseType.OK)
        campo = Gtk.SpinButton.new_with_range(30, 95, 1)
        campo.set_value(self.cfg.limite)
        campo.set_activates_default(True)
        self.preencher(d, [(self.t("limite_campo"), campo)],
                       self.t("limite_nota", margem=self.cfg.margem))
        if d.run() == Gtk.ResponseType.OK:
            campo.update()
            self.cfg.limite = campo.get_value_as_int()
            self.cfg.salvar()
            self.loop.call_soon_threadsafe(self.acordar.set)
            self.atualizar()
        d.destroy()

    def pedir_login(self):
        d = self.dialogo("conta_titulo")
        d.set_default_response(Gtk.ResponseType.OK)
        email = Gtk.Entry(activates_default=True, width_chars=32)
        senha = Gtk.Entry(activates_default=True, visibility=False,
                          input_purpose=Gtk.InputPurpose.PASSWORD)
        self.preencher(d, [(self.t("email"), email), (self.t("senha"), senha)],
                       self.t("conta_nota"))
        if d.run() == Gtk.ResponseType.OK and email.get_text().strip() and senha.get_text():
            cred = (email.get_text().strip(), senha.get_text())
            try:
                salvar_login(cred, self.t("chaveiro_rotulo"))
            except GLib.Error as e:
                print(e.message, flush=True)
                self.avisar("guardar")
            self.no_laco(self.ctl.novas_credenciais, cred)
        d.destroy()
        return False

    @staticmethod
    def preencher(dialogo, campos, nota):
        grade = Gtk.Grid(row_spacing=10, column_spacing=12, margin=16)
        for i, (rotulo, campo) in enumerate(campos):
            grade.attach(Gtk.Label(label=rotulo, xalign=0), 0, i, 1, 1)
            grade.attach(campo, 1, i, 1, 1)
        grade.attach(Gtk.Label(label=nota, xalign=0), 0, len(campos), 2, 1)
        dialogo.get_content_area().add(grade)
        dialogo.show_all()

    def sair(self):
        # Nothing turns the plug back on without the app: restore power before quitting.
        async def encerrar():
            if self.ctl.tomada_ligada is False:
                await self.ctl.tomada.acionar(True)
        try:
            asyncio.run_coroutine_threadsafe(encerrar(), self.loop).result(20)
        except Exception:
            self.avisar("ficou_desligada")
        Gtk.main_quit()

    # --- suspend/shutdown: hold the system for up to ~4 s to turn the plug off ---
    def vigiar_suspensao(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        for sinal in ("PrepareForSleep", "PrepareForShutdown"):
            self.bus.signal_subscribe("org.freedesktop.login1", "org.freedesktop.login1.Manager",
                                      sinal, "/org/freedesktop/login1", None,
                                      Gio.DBusSignalFlags.NONE, self.ao_parar)
        self.inibir()

    def inibir(self):
        try:
            _, fds = self.bus.call_with_unix_fd_list_sync(
                "org.freedesktop.login1", "/org/freedesktop/login1",
                "org.freedesktop.login1.Manager", "Inhibit",
                GLib.Variant("(ssss)", ("sleep:shutdown", self.t("app"),
                                        self.t("inibidor"), "delay")),
                GLib.VariantType("(h)"), Gio.DBusCallFlags.NONE, -1, None, None)
            self.inibidor = fds.steal_fds()[0]
        except GLib.Error as e:
            print(f"{self.t('log_erro')}: {e.message}", flush=True)

    def ao_parar(self, _c, _s, _p, _i, _sinal, parametros):
        if parametros.unpack()[0]:
            try:
                asyncio.run_coroutine_threadsafe(self.ctl.antes_de_parar(), self.loop).result(4)
            except Exception as e:
                print(f"{self.t('log_erro')}: {e!r}", flush=True)
            if self.inibidor is not None:
                os.close(self.inibidor)
                self.inibidor = None
        else:
            if self.inibidor is None:
                self.inibir()
            self.loop.call_soon_threadsafe(self.acordar.set)


if __name__ == "__main__":
    Notify.init("limite-bateria")
    App()
    Gtk.main()
