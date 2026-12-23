"""Every user-facing string, in Portuguese and English."""
IDIOMAS = {"pt": "Português", "en": "English"}

TEXTOS = {
    # key: (Portuguese, English)
    "app": ("Limite de bateria", "Battery limit"),
    "iniciando": ("iniciando", "starting"),
    "tomada_ligada": ("tomada ligada", "plug on"),
    "tomada_desligada": ("tomada desligada", "plug off"),
    # menu
    "limitar": ("Limitar a {limite}%", "Limit to {limite}%"),
    "livre": ("Carregar até 100%", "Charge to 100%"),
    "ajustar": ("Ajustar limite…", "Set limit…"),
    "conta": ("Conta Tapo…", "Tapo account…"),
    "idioma": ("Idioma", "Language"),
    "sair": ("Sair", "Quit"),
    # dialogs
    "cancelar": ("Cancelar", "Cancel"),
    "salvar": ("Salvar", "Save"),
    "limite_titulo": ("Limite de carga", "Charge limit"),
    "limite_campo": ("Parar de carregar em (%)", "Stop charging at (%)"),
    "limite_nota": ("Volta a carregar {margem} pontos abaixo do limite.",
                    "Charging resumes {margem} points below the limit."),
    "conta_titulo": ("Conta Tapo", "Tapo account"),
    "email": ("E-mail", "Email"),
    "senha": ("Senha", "Password"),
    "conta_nota": ("O mesmo login do app Tapo. Fica guardado no chaveiro do GNOME\n"
                   "e só é usado para falar com a tomada na rede local.",
                   "The same login as the Tapo app. It is stored in the GNOME keyring\n"
                   "and only used to talk to the plug on your local network."),
    "chaveiro_rotulo": ("Limite de bateria (conta Tapo)", "Battery limit (Tapo account)"),
    # states
    "sem_limite": ("sem limite", "no limit"),
    "carregando": ("carregando", "charging"),
    "desconectado": ("carregador desconectado", "charger unplugged"),
    "outro_carregador": ("em outro carregador, sem controle", "on another charger, no control"),
    "na_bateria": ("usando a bateria", "running on battery"),
    "fora_da_tomada": ("o carregador não está nesta tomada", "the charger is not on this plug"),
    "ausente": ("tomada não encontrada nesta rede", "plug not found on this network"),
    "sem_resposta": ("a tomada não respondeu", "the plug did not respond"),
    "sem_login": ("falta o login da conta Tapo", "Tapo account login missing"),
    "login_recusado": ("login da conta Tapo recusado", "Tapo account login rejected"),
    "erro_interno": ("erro interno, veja os registros", "internal error, see the logs"),
    # notifications
    "baixa_titulo": ("Bateria baixa", "Low battery"),
    "baixa": ("{nivel}% e sem energia no carregador: {estado}.",
              "{nivel}% and no power from the charger: {estado}."),
    "desativado_titulo": ("Limite desativado", "Limit turned off"),
    "desativado": ("O carregador do notebook não está ligado na tomada inteligente.",
                   "The laptop charger is not connected to the smart plug."),
    "chaveiro_titulo": ("Chaveiro indisponível", "Keyring unavailable"),
    "chaveiro": ("Não consegui ler o login da conta Tapo.",
                 "Could not read the Tapo account login."),
    "guardar_titulo": ("Login não guardado", "Login not saved"),
    "guardar": ("Vou usá-lo só até o app ser fechado.",
                "It will only be used until the app is closed."),
    "ficou_desligada_titulo": ("A tomada ficou desligada", "The plug is still off"),
    "ficou_desligada": ("Ligue pelo app Tapo ou pelo botão dela.",
                        "Turn it on in the Tapo app or with its button."),
    # system and logs
    "inibidor": ("Desligar a tomada do carregador", "Turn off the charger plug"),
    "log_erro": ("erro", "error"),
}


def idioma_do_sistema(nomes):
    """nomes: OS language preferences in order, e.g. ['pt_BR.UTF-8', 'pt', 'C']."""
    return "pt" if nomes and nomes[0].lower().startswith("pt") else "en"


def traduzir(idioma, chave, **valores):
    return TEXTOS[chave][0 if idioma == "pt" else 1].format(**valores)
