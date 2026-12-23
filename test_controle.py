import asyncio, re, tempfile, unittest
from pathlib import Path
import controle
from controle import Config, Controle, LoginRecusado, TomadaAusente, decidir
from textos import TEXTOS, idioma_do_sistema

controle.CONFIG = Path(tempfile.mkdtemp()) / "config.json"


class Falsa:
    def __init__(self, on=True, no_carregador=True):
        self.on, self.no_carregador, self.nivel, self.ac = on, no_carregador, 60, True
        self.acoes, self.erro, self.chamadas = [], None, 0

    def energia(self):
        return self.nivel, (self.on if self.no_carregador else self.ac)

    async def ligada(self):
        self.chamadas += 1
        if self.erro:
            raise self.erro
        return self.on

    async def acionar(self, v):
        self.on = v
        self.acoes.append(v)


def novo(t, **kw):
    avisos = []
    c = Controle(Config(**{"ativo": True, **kw}), t, lambda *a, **k: avisos.append((a, k)), t.energia, 0.05)
    return c, avisos


class Testes(unittest.IsolatedAsyncioTestCase):
    def test_decidir(self):
        for args, esperado in [((60, True, True), False), ((59, True, True), None),
                               ((56, False, False), None), ((55, False, False), True),
                               ((100, False, True), None), ((40, True, False), None)]:
            self.assertIs(decidir(*args, 60, 5), esperado, args)

    async def test_ciclo_completo(self):
        t = Falsa(); c, _ = novo(t)
        for n in (59, 60, 58, 56, 55, 57, 60):
            t.nivel = n
            await c.passo()
        self.assertEqual(t.acoes, [False, True, False])
        self.assertTrue(c.confirmada)

    async def test_monitor_na_tomada_recebe_energia_de_volta(self):
        t = Falsa(no_carregador=False); c, avisos = novo(t)
        await c.passo(); await c.passo()
        self.assertEqual(t.acoes, [False, True])
        self.assertFalse(c.cfg.ativo)
        self.assertEqual(len(avisos), 1)

    async def test_desativado_nao_mexe(self):
        t = Falsa(); t.nivel = 100; c, _ = novo(t, ativo=False)
        await c.passo(); await c.antes_de_parar()
        self.assertEqual(t.acoes, [])

    async def test_liberar_100(self):
        t = Falsa(on=False); t.nivel = 58; c, _ = novo(t)
        c.definir_ativo(False)
        t.erro = TomadaAusente("x"); await c.passo()
        t.erro = None; c._proxima = 0; await c.passo()
        self.assertEqual(t.acoes, [True])

    async def test_login_recusado_nao_insiste(self):
        t = Falsa(); t.erro = LoginRecusado("x"); c, _ = novo(t)
        for _ in range(5):
            await c.passo()
        self.assertEqual(t.chamadas, 1)

    async def test_ausente_espera_e_avisa_bateria_baixa_uma_vez(self):
        t = Falsa(on=False); t.nivel = 18; t.erro = TomadaAusente("x"); c, avisos = novo(t)
        for _ in range(3):
            await c.passo()
        self.assertEqual((t.chamadas, len(avisos)), (1, 1))

    async def test_suspender(self):
        t = Falsa(); t.nivel = 58; c, _ = novo(t)
        await c.passo(); await c.antes_de_parar()
        self.assertEqual(t.acoes, [])          # not confirmed yet
        c.confirmada = True
        await c.antes_de_parar()
        self.assertEqual(t.acoes, [False])
        t.on, c.tomada_ligada, t.nivel = True, True, 40
        await c.antes_de_parar()
        self.assertEqual(t.acoes, [False])     # low battery: keep charging


    async def test_todo_estado_e_aviso_tem_traducao(self):
        usadas = set(re.findall(r'(?:self\.t|estado =|else|Recusado|Ausente)\(?\s*"(\w+)"',
                                Path("app.py").read_text() + Path("controle.py").read_text()))
        for chave in re.findall(r'avisar\("(\w+)"', Path("app.py").read_text() + Path("controle.py").read_text()):
            usadas |= {chave, chave + "_titulo"}
        self.assertEqual({c for c in usadas if c not in TEXTOS and c != "off"}, set())
        for c, (pt, en) in TEXTOS.items():
            self.assertEqual(re.findall(r"{\w+}", pt), re.findall(r"{\w+}", en), c)

    def test_idioma_do_sistema(self):
        for nomes, esperado in [(["pt_BR.UTF-8", "pt"], "pt"), (["pt_PT"], "pt"), (["en_US"], "en"),
                                (["fr_FR"], "en"), (["C"], "en"), ([], "en")]:
            self.assertEqual(idioma_do_sistema(nomes), esperado)


unittest.main()
