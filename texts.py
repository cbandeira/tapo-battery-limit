"""Every user-facing string, in Portuguese and English."""

LANGUAGES = {"pt": "Português", "en": "English"}

TEXTS = {
    # key: (Portuguese, English)
    "app": ("Limite de bateria", "Battery limit"),
    "starting": ("iniciando", "starting"),
    "plug_on": ("tomada ligada", "plug on"),
    "plug_off": ("tomada desligada", "plug off"),
    # menu
    "limit_to": ("Limitar a {limit}%", "Limit to {limit}%"),
    "charge_full": ("Carregar até 100%", "Charge to 100%"),
    "set_limit": ("Ajustar limite…", "Set limit…"),
    "account": ("Conta Tapo…", "Tapo account…"),
    "language": ("Idioma", "Language"),
    "quit": ("Sair", "Quit"),
    # dialogs
    "cancel": ("Cancelar", "Cancel"),
    "save": ("Salvar", "Save"),
    "limit_title": ("Limite de carga", "Charge limit"),
    "limit_field": ("Parar de carregar em (%)", "Stop charging at (%)"),
    "limit_note": (
        "Volta a carregar {margin} pontos abaixo do limite.",
        "Charging resumes {margin} points below the limit.",
    ),
    "account_title": ("Conta Tapo", "Tapo account"),
    "email": ("E-mail", "Email"),
    "password": ("Senha", "Password"),
    "account_note": (
        "O mesmo login do app Tapo. Fica guardado no chaveiro do GNOME\n"
        "e só é usado para falar com a tomada na rede local.",
        "The same login as the Tapo app. It is stored in the GNOME keyring\n"
        "and only used to talk to the plug on your local network.",
    ),
    "keyring_label": ("Limite de bateria (conta Tapo)", "Battery limit (Tapo account)"),
    # states
    "no_limit": ("sem limite", "no limit"),
    "charging": ("carregando", "charging"),
    "unplugged": ("carregador desconectado", "charger unplugged"),
    "other_charger": ("em outro carregador, sem controle", "on another charger, no control"),
    "on_battery": ("usando a bateria", "running on battery"),
    "not_on_plug": ("o carregador não está nesta tomada", "the charger is not on this plug"),
    "plug_missing": ("tomada não encontrada nesta rede", "plug not found on this network"),
    "no_response": ("a tomada não respondeu", "the plug did not respond"),
    "login_missing": ("falta o login da conta Tapo", "Tapo account login missing"),
    "login_rejected": ("login da conta Tapo recusado", "Tapo account login rejected"),
    "internal_error": ("erro interno, veja os registros", "internal error, see the logs"),
    # notifications
    "low_title": ("Bateria baixa", "Low battery"),
    "low": (
        "{level}% e sem energia no carregador: {state}.",
        "{level}% and no power from the charger: {state}.",
    ),
    "disabled_title": ("Limite desativado", "Limit turned off"),
    "disabled": (
        "O carregador do notebook não está ligado na tomada inteligente.",
        "The laptop charger is not connected to the smart plug.",
    ),
    "keyring_title": ("Chaveiro indisponível", "Keyring unavailable"),
    "keyring": (
        "Não consegui ler o login da conta Tapo.",
        "Could not read the Tapo account login.",
    ),
    "not_saved_title": ("Login não guardado", "Login not saved"),
    "not_saved": (
        "Vou usá-lo só até o app ser fechado.",
        "It will only be used until the app is closed.",
    ),
    "left_off_title": ("A tomada ficou desligada", "The plug is still off"),
    "left_off": (
        "Ligue pelo app Tapo ou pelo botão dela.",
        "Turn it on in the Tapo app or with its button.",
    ),
    # system and logs
    "inhibitor": ("Desligar a tomada do carregador", "Turn off the charger plug"),
    "log_error": ("erro", "error"),
}


def system_language(names):
    """names: OS language preferences in order, e.g. ['pt_BR.UTF-8', 'pt', 'C']."""
    return "pt" if names and names[0].lower().startswith("pt") else "en"


def translate(language, key, **values):
    return TEXTS[key][0 if language == "pt" else 1].format(**values)
