"""Charge limit logic: decides when to turn the plug on or off. No UI."""
import asyncio
import json
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path

CONFIG = Path.home() / ".config/limite-bateria/config.json"
SYS = Path("/sys/class/power_supply")
BATERIA_BAIXA = 20
ESPERA_CARREGADOR = 15  # s for the laptop to notice that the charger lost or gained power


@dataclass
class Config:
    limite: int = 60
    margem: int = 5
    ativo: bool = False  # starts off: the plug is not touched until the user enables the limit
    mac: str = ""
    idioma: str = ""  # "pt", "en" or empty = system language

    @classmethod
    def ler(cls):
        try:
            dados = json.loads(CONFIG.read_text())
        except (OSError, ValueError):
            return cls()
        return cls(**{f.name: dados[f.name] for f in fields(cls) if f.name in dados})

    def salvar(self):
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2))
        tmp.replace(CONFIG)


def ler_energia():
    """(percentage, is the charger powered?)"""
    return (int((SYS / "BAT0/capacity").read_text()),
            (SYS / "ADP1/online").read_text().strip() == "1")


def decidir(nivel, na_energia, tomada_ligada, limite, margem):
    """True = turn the plug on, False = turn it off, None = leave it alone."""
    if tomada_ligada and na_energia and nivel >= limite:
        return False
    if not tomada_ligada and not na_energia and nivel <= limite - margem:
        return True
    return None


# states and notifications are textos.py keys, translated when displayed
class LoginRecusado(Exception):
    pass


class TomadaAusente(Exception):
    pass


class Tomada:
    """P110 on the local network. The login is only sent to the device with the known MAC."""

    def __init__(self, mac):
        self.mac = mac
        self.credenciais = None
        self._dev = None

    async def _achar_ip(self):
        from tapo import ApiClient
        for _ in range(3):  # Wi-Fi broadcasts sometimes get lost
            achadas = await ApiClient.discover_devices_raw("255.255.255.255", 3)
            async for item in achadas:
                try:
                    r = item.get()
                    if r.message["result"]["mac"].replace("-", ":").lower() == self.mac.lower():
                        return r.ip
                except Exception:
                    continue
        raise TomadaAusente("ausente")

    async def _conectar(self):
        from tapo import ApiClient
        if not self.credenciais:
            raise LoginRecusado("sem_login")
        ip = await self._achar_ip()
        try:
            self._dev = await asyncio.wait_for(ApiClient(*self.credenciais).p110(ip), 15)
        except Exception as e:
            if any(p in repr(e).lower() for p in ("credential", "unauthorized", "password", "-1501")):
                raise LoginRecusado("login_recusado") from e
            raise

    async def _chamar(self, metodo):
        for tentativa in (1, 2):  # sessions expire; reconnect once
            if self._dev is None:
                await self._conectar()
            try:
                return await asyncio.wait_for(getattr(self._dev, metodo)(), 8)
            except Exception:
                self._dev = None
                if tentativa == 2:
                    raise

    async def ligada(self):
        return (await self._chamar("get_device_info")).device_on

    async def acionar(self, ligar):
        await self._chamar("on" if ligar else "off")


class Controle:
    def __init__(self, cfg, tomada, avisar, energia=ler_energia, espera=ESPERA_CARREGADOR):
        self.cfg, self.tomada, self.avisar = cfg, tomada, avisar
        self.energia, self.espera = energia, espera
        self.estado = "iniciando"
        self.erro = False
        self.tomada_ligada = None
        self.confirmada = False       # have we seen the charger react to this plug?
        self.liberar = False          # turn the plug on as soon as possible (100% mode)
        self.login_recusado = False   # do not retry: the plug locks out after repeated failures
        self._falhas = 0
        self._proxima = 0.0
        self._avisou_baixa = False
        self._trava = asyncio.Lock()

    async def _esperar_carregador(self, valor):
        fim = time.monotonic() + self.espera
        while True:
            if self.energia()[1] == valor:
                return True
            if time.monotonic() >= fim:
                return False
            await asyncio.sleep(min(1, self.espera / 5))

    def definir_ativo(self, ativo):
        self.cfg.ativo = ativo
        self.cfg.salvar()
        self.liberar = not ativo
        self._proxima = 0

    def novas_credenciais(self, cred):
        self.tomada.credenciais = cred
        self.tomada._dev = None
        self.login_recusado, self._falhas, self._proxima = False, 0, 0

    async def passo(self):
        async with self._trava:
            nivel, na_energia = self.energia()
            if na_energia or nivel > BATERIA_BAIXA + 5:
                self._avisou_baixa = False
            if not self.login_recusado and time.monotonic() >= self._proxima:
                try:
                    await self._controlar(nivel, na_energia)
                    self.erro, self._falhas = False, 0
                except LoginRecusado as e:
                    self.login_recusado = self.erro = True
                    self.tomada_ligada = None
                    self.estado = str(e)
                except Exception as e:
                    self._falhas += 1
                    self._proxima = time.monotonic() + min(30 * 2 ** (self._falhas - 1), 300)
                    self.tomada_ligada = None
                    self.erro = not isinstance(e, TomadaAusente)
                    self.estado = "sem_resposta" if self.erro else "ausente"
                    if self.erro:
                        print(repr(e), flush=True)
            nivel, na_energia = self.energia()
            if nivel <= BATERIA_BAIXA and not na_energia and not self._avisou_baixa:
                self._avisou_baixa = True
                self.avisar("baixa", nivel=nivel, estado=self.estado)

    async def _controlar(self, nivel, na_energia):
        self.tomada_ligada = await self.tomada.ligada()
        if self.liberar:
            if not self.tomada_ligada:
                await self.tomada.acionar(True)
                self.tomada_ligada = True
            self.liberar = False
        if not self.cfg.ativo:
            self.estado = "sem_limite"
            return
        acao = decidir(nivel, na_energia, self.tomada_ligada, self.cfg.limite, self.cfg.margem)
        if acao is not None:
            await self.tomada.acionar(acao)
            self.tomada_ligada = acao
            reagiu = await self._esperar_carregador(acao)
            if acao is False and not reagiu:
                # We cut power to something else (e.g. a monitor): restore it and stop.
                await self.tomada.acionar(True)
                self.tomada_ligada, self.confirmada = True, False
                self.cfg.ativo = False
                self.cfg.salvar()
                self.avisar("desativado")
                self.estado = "fora_da_tomada"
                return
            self.confirmada = reagiu
        if self.tomada_ligada:
            self.estado = "carregando" if self.energia()[1] else "desconectado"
        elif self.energia()[1]:
            self.estado = "outro_carregador"
        else:
            self.estado = "na_bateria"

    async def antes_de_parar(self):
        """Suspend/shutdown: avoid charging to 100% while the app is not running."""
        if not (self.cfg.ativo and self.confirmada and self.tomada_ligada):
            return
        if self.energia()[0] > self.cfg.limite - self.cfg.margem:
            await self.tomada.acionar(False)
            self.tomada_ligada = False


async def listar():
    from tapo import ApiClient
    async for item in await ApiClient.discover_devices_raw("255.255.255.255", 5):
        try:
            r = item.get()
            d = r.message["result"]
            print(d["mac"].replace("-", ":"), d["device_model"], r.ip)
        except Exception as e:
            print("skipped:", e)


if __name__ == "__main__":
    asyncio.run(listar())
