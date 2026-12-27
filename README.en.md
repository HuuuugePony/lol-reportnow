# lol-reportnow

[简体中文](README.md) | English

A read-only League of Legends live match dashboard and post-match review tool. View both teams at a glance on your phone or desktop, track trends, and review locally recorded matches.

## Features

- Team and champion statistics: K/D/A, levels, CS, vision, estimated item value and rankings.
- Live charts, key events and local match history stored in SQLite.
- Compact mobile-friendly web dashboard on a trusted local network.
- Optional Pengu companion plugin and Windows background match watcher.

## Quick start

Install Python 3 with Tk on Windows. No additional pip packages are required.

~~~powershell
git clone https://github.com/HuuuugePony/lol-reportnow.git
cd lol-reportnow
python lol_panel.py --lan
~~~

Connect your phone to the same trusted local network, open the URL printed in the terminal, and enter the four-digit session PIN.

| Mode | Command |
| --- | --- |
| Desktop | `python lol_panel.py` |
| Local browser | `python lol_panel.py --web` |
| Phone browser | `python lol_panel.py --lan` |

The dashboard interface is currently in Chinese.

## Optional Pengu companion

Download the [phone-report plugin ZIP](https://github.com/HuuuugePony/lol-reportnow/releases/download/v1.5.2/phone-report-v1.5.2.zip). Extract the `phone-report` folder into Pengu Loader's `plugins` directory. The plugin is only a companion; it requires the Python watcher from this project.

From the project root, run the following commands (replace the example path with the actual plugin directory):

~~~powershell
python -m launcher.panel_watcher --plugin-dir "C:\path\to\Pengu\plugins\phone-report"
pythonw.exe -m launcher.panel_settings --plugin-dir "C:\path\to\Pengu\plugins\phone-report"
~~~

Enable automatic startup and select a trusted LAN access mode in the settings panel. With the watcher running, the report starts when a match begins and remains available for five minutes after the match ends. For login startup, multi-adapter networking and other options, see the [detailed usage guide (Chinese)](docs/USAGE.md).

## Data and limitations

Uses Riot's [Live Client Data API](https://developer.riotgames.com/docs/lol#live-client-data-api) and the official Data Dragon item catalog. Item value is an estimate, not actual team gold; CS and other statistics are limited to the fields exposed by the API. No game input automation, hidden data collection or upload of match data.

Keep the service on a trusted local network. If explicitly using guest access (`--lan --no-pin`), other devices on that network can read the report and local history. Do not expose the service to the Internet. Local match history and personal settings are excluded from Git.

This is an unofficial personal project, not affiliated with or endorsed by Riot Games.

## Project structure

- `lol_panel.py`: command-line entry point.
- `app/`: dashboard, data, web and match history.
- `launcher/`: background watcher and Windows settings.
- `pengu/`: companion plugin.
- `docs/`: detailed usage guide.
- `tests/`: simulated tests.

Run tests from the project root: `python -m unittest -v`.
