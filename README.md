# tapo-battery-limit

A Linux tray icon that keeps your laptop battery at a charge limit you choose, by switching a
**TP-Link Tapo P110** smart plug over the local network. It is meant for laptops whose firmware
has no charge limit of its own.

If `/sys/class/power_supply/BAT0/charge_control_end_threshold` exists on your laptop, you don't
need this: the hardware can already do it.

## How it works

Plug the laptop charger into the smart plug. The app checks the battery every 30 seconds:

- At the limit (60% by default) it turns the plug off, and the laptop runs on battery.
- 5 points below the limit it turns the plug back on.
- **Charge to 100%** in the menu turns the plug on and suspends the limit until you re-enable it.

Safeguards:

- **Wrong device on the plug:** if the charger doesn't react when the plug turns off, power is
  restored after about 15 seconds and the limit is turned off.
- **Suspend and shutdown:** the plug is turned off first, so the battery doesn't charge to 100%
  while the app isn't running. If the battery is already at or below the resume level, it is left
  charging. This only applies once the app has seen the charger react to the plug.
- **Away from home:** if the plug isn't found on the network, the app does nothing.
- **Low battery:** you get a notification at 20% if the charger has no power.
- **Quitting** from the menu turns the plug back on.

GNOME plays a sound whenever the charger gets power, even with system sounds turned off. The app
mutes that one sound while it is running and restores it when it closes.

The interface is available in English and Portuguese. It follows the system language, and you can
change it in the **Language** menu.

## Requirements

- Python 3.11 or later, with systemd and a tray that supports AppIndicator (on GNOME, the
  AppIndicator extension, which Ubuntu enables by default)
- A battery named `BAT0` and a charger named `ADP1` in `/sys/class/power_supply`. If yours have
  other names, such as `AC`, change `read_system_power()` in `controller.py`.
- A Tapo P110 already set up in the Tapo app, on the same network as the laptop

It has been tested on one machine only: Ubuntu with GNOME on Wayland, and a P110 (BR).

On Ubuntu or Debian:

```bash
sudo apt install python3-venv python3-gi gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1 gir1.2-secret-1 gir1.2-notify-0.7
```

## Install

```bash
git clone https://github.com/cbandeira/tapo-battery-limit.git
cd tapo-battery-limit
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt
```

Find the MAC address of your plug:

```bash
.venv/bin/python controller.py
```

Save it in the configuration file, replacing the example address:

```bash
mkdir -p ~/.config/tapo-battery-limit
echo '{"mac": "AA:BB:CC:DD:EE:FF"}' > ~/.config/tapo-battery-limit/config.json
```

Start the app now and at every login:

```bash
mkdir -p ~/.config/systemd/user
sed "s|@DIR@|$PWD|" tapo-battery-limit.service > ~/.config/systemd/user/tapo-battery-limit.service
systemctl --user daemon-reload
systemctl --user enable --now tapo-battery-limit
```

The app asks for your Tapo account on first run. The limit starts off; turn it on from the menu.

## Configuration

`~/.config/tapo-battery-limit/config.json`. Restart the app after editing it by hand.

| Key | Meaning | Default |
|---|---|---|
| `limit` | Charge limit, in % | `60` |
| `margin` | How many points below the limit charging resumes | `5` |
| `enabled` | Whether the limit is on | `false` |
| `mac` | MAC address of the plug | none |
| `language` | `"pt"`, `"en"`, or empty to follow the system | empty |

## Privacy

The Tapo login is stored in the GNOME keyring, not in a file. The app only sends it to the device
whose MAC address you configured, over the local network. Control doesn't go through the cloud.

## Troubleshooting

```bash
systemctl --user restart tapo-battery-limit
journalctl --user -u tapo-battery-limit -f
.venv/bin/python test_controller.py
```

The plug's newer firmware uses the TPAP protocol, which the `tapo` library supports, so
"Third-Party Compatibility" doesn't need to be enabled in the Tapo app.

## Credits

Uses [tapo](https://github.com/mihai-dinculescu/tapo) by Mihai Dinculescu. This project is not
affiliated with TP-Link.

## License

[MIT](LICENSE)
