# Installing SDR WebHeat, step by step

In a hurry? The [short version](../README.md#install) is one command. This page explains each step.

**On this page:** [What you need](#1-what-you-need) · [Plug in the dongle](#2-plug-in-the-dongle) · [Run the script](#3-run-the-script) · [Your first map](#4-your-first-map) · [Add a tool](#add-a-tool-later) · [Update](#update) · [When something goes wrong](#when-something-goes-wrong) · [Special situations](#special-situations) · [Remove](#remove)

## 1. What you need

| | |
| --- | --- |
| A dongle | An RTL-SDR USB dongle, for example from RTL-SDR Blog or Nooelec, with an antenna. |
| A computer that stays on | A small PC, a Raspberry Pi, a home server or a virtual machine. It must run Debian 13, Raspberry Pi OS 13 or Ubuntu 24.04. |
| Room | At least 5 GB of free disk space. A full day of raw logs is about 60 MB. When less than 2 GB is free, the app deletes the oldest raw logs. The pictures stay. |
| Internet | Only for the installation. After that, the app works without it, unless you let it look for newer versions of tools. |

Windows and macOS do not work. You can open the page from any computer or phone.

**Which system do I have?** Open a terminal on the computer and type `cat /etc/os-release`. The first line shows the name and the version.

## 2. Plug in the dongle

Screw the antenna on the dongle and plug the dongle in. Put the antenna as high as you can, near a window or outside, away from computers and chargers.

You can also install first and plug in the dongle later.

## 3. Run the script

1. Open a terminal on the computer that has the dongle. If it is another computer in your house, connect to it first, for example with `ssh`.
2. Copy this line, paste it and press Enter:

   ```sh
   curl -fsSL https://raw.githubusercontent.com/ReyvanZA/sdr-webheat/main/install.sh | sudo bash
   ```

3. Type your password if it asks for it. You do not see anything while you type. That is normal.
4. Answer the questions. **Press Enter if you are not sure.** You can change everything later.

| Question | Good answer for most people |
| --- | --- |
| Add extra tools now? | no. You can add them later, one by one |
| Port of the web page? | 80. If another program uses it, the script suggests 8080 |
| How many days to keep the raw logs? | 180. The pictures stay, also after that |

5. Wait a few minutes. At the end you see the address of your page, such as `http://192.0.2.10/`.

"curl: command not found"? Type `sudo apt install curl` first.

<details>
<summary>I want to read the script before I run it</summary>

A good habit. Get a copy, read it, and run that copy:

```sh
git clone https://github.com/ReyvanZA/sdr-webheat
cd sdr-webheat
less install.sh
sudo ./install.sh
```

The script installs packages, makes a user `sdrscan` without a password, and puts the app in `/opt/sdr-scan` and your maps in `/var/lib/sdr-scan`. It runs as a service that starts with the computer.

</details>

## 4. Your first map

1. Open the address in your browser, from any computer or phone in your house.
2. Choose **Scans**, then **Scan now**, and then **Start scan**. The first picture appears after about a minute.
3. Try **FM radio** if you see little. Every antenna picks up something there.
4. Choose **Scans**, then **Daily scan**, and then **Change the plan** to scan every day. Fill in the length of your antenna.

[Using the page](using.md) explains the rest.

## Add a tool later

Open **Tools** in the page and choose **Open** at the tool you want. You see the command to copy. The script asks nothing and keeps the rest as it is. For example:

```sh
curl -fsSL https://raw.githubusercontent.com/ReyvanZA/sdr-webheat/main/install.sh | sudo bash -s -- --with-rtl433
```

| Option | Adds | Good to know |
| --- | --- | --- |
| `--with-openwebrx` | OpenWebRX+, live receiver | The biggest one. It has its own page, on port 8073 |
| `--with-rtl433` | rtl_433, sensors and remotes | |
| `--with-dump1090` | dump1090, aircraft | |
| `--with-acarsdec` | acarsdec, aircraft messages | |
| `--with-ais-catcher` | AIS-catcher, ships | Comes from its makers, not from your system |
| `--with-multimon-ng` | multimon-ng, pagers and data | |
| `--with-radiosonde` | radiosonde_auto_rx, weather balloons | Is built on your computer, in a few minutes |
| `--with-wmbusmeters` | wmbusmeters, water and heat meters | Is built on your computer. This can take 15 minutes |
| `--with-redsea` | redsea, radio station text | |
| `--with-dumpvdl2` | dumpvdl2, aircraft data link | |
| `--with-dumphfdl` | dumphfdl, long-range aircraft | Needs an RTL-SDR Blog V3 and an aerial for shortwave |
| `--with-direwolf` | Dire Wolf, amateur radio positions | |
| `--with-satdump` | SatDump, satellites: weather pictures, Orbcomm, and messages for ships and aircraft | About 350 MB. Not on Ubuntu 24.04, which does not have it |
| `--with-gr-satellites` | gr-satellites, amateur satellites | Needs up to 1 GB of disk space, and at least 4 GB free before you start. Much of it is shared with Mobile masts |
| `--with-gnss-sdr` | GNSS-SDR, GPS and Galileo | Needs an aerial for GPS that sees the sky |
| `--with-rxx-lora` | rxx_lora, LoRa packets | Is built on your computer |
| `--with-waving-z` | waving-z, smart home devices | Is built on your computer |
| `--with-dec406` | dec406, emergency beacons | Is built on your computer. Works with one dongle only |
| `--with-dsd-fme` | DSD-FME, digital voice | Is built on your computer. Read the [patent notice](https://github.com/lwvmobile/mbelib#readme) of its makers first |
| `--with-voracious` | voracious, navigation beacons | Is built on your computer. Needs 1 GB of free disk space while it builds. Not for 32-bit computers |
| `--with-dump978` | dump978, small aircraft | Is built on your computer. For North America, where small aircraft use 978 MHz |
| `--with-dump1030` | dump1030, questions of radar | Is built on your computer |
| `--with-stdcdec` | stdcdec, ship safety messages | Is built on your computer, in about a minute. Needs an aerial for 1.5 GHz with an amplifier |
| `--with-channels` | RTLSDR-Airband, fixed channels | Is built on your computer |
| `--with-masts` | LTE-Cell-Scanner and gr-gsm, mobile masts | Needs about 1 GB of disk space, far more than the other tools, and at least 4 GB free before you start. A part is built on your computer |

What is only needed for building is removed again.

### Your responsibility

People use SDR WebHeat all over the world, and rules about receiving radio signals differ from place to place. Some tools can pick up messages that are meant for others. Find out what is allowed where you live, both for receiving and for sharing what you receive. This is your own responsibility.

## Update

Run the first command again. It keeps your maps, your plan and your choices. The scan stops for a few seconds and then goes on.

Tools that were built on your computer are built again when SDR WebHeat uses a newer version of them. That can take a few minutes for each. If it fails, the tool that you have stays. The other tools come with the updates of your system: `sudo apt update && sudo apt upgrade`. AIS-catcher stays as it is.

**Back to an earlier version.** Your maps stay:

```sh
git clone https://github.com/ReyvanZA/sdr-webheat
cd sdr-webheat
git log --oneline          # find the version you want
git checkout THE_VERSION
sudo ./install.sh --yes
```

## When something goes wrong

The script stops at the step that did not work and shows the reason. The full story is in `/var/log/sdr-webheat-install.log`. You can always run the command again: it does not do any harm.

| What you see | What to do |
| --- | --- |
| "This needs administrator rights" | Put `sudo` in front of `bash`, as in the command above. |
| "This script supports Debian 13, ..." | Your system is another one, or older. Update it, or use another computer. |
| "Another program uses port 80" | Run it with another port: put `-s -- --port 8080` behind `sudo bash`. Your page is then at `http://...:8080/`. |
| "No RTL-SDR dongle found" | Plug it in directly, not through a hub. Then run the script again, or choose **Settings** and **Look for dongles** in the page. |
| "The dongle is in use by another program or a TV driver" | Restart the computer once. The system first sees the dongle as a TV receiver, and that stops after a restart. |
| The page does not open | Type `sudo systemctl status sdr-scan`. If it does not say "active (running)", type `journalctl -u sdr-scan -n 30` to see why. |
| The page opens, but the map stays dark | Check the antenna. Try **Scan now** with FM radio. |
| The list of tools says "Not installed" | Choose **Open** at the tool and run the command that it shows. |
| "Is the dongle plugged in?" in the log of a tool | Another program has the dongle, for example a second receiver. Stop that program. |

Still stuck? [Open an issue](https://github.com/ReyvanZA/sdr-webheat/issues) and add the last lines of the log. Remove anything private first.

## Special situations

### Install without questions

```sh
sudo ./install.sh --yes --with-openwebrx --port 8080 --keep-days 90
```

| Option | Meaning |
| --- | --- |
| `--port N` | Port of the web page. Default: 80 |
| `--keep-days N` | Days to keep the raw logs. Default: 180 |
| `--live-url URL` | Address of a live receiver. Default: `:8073` if OpenWebRX+ is on the same computer, else none |
| `--without-openwebrx` | No live receiver. This is the default |
| `--yes` | Ask nothing |
| `--help` | Show all options |

### A Proxmox container

Pass the USB device of the dongle through to the container first. The script cannot do this, because it is a setting of the host. The app does not need Docker.

### Behind a reverse proxy

The page works under a path such as `/heatmaps/`, if the proxy removes that path before it passes the request on. If OpenWebRX+ is at the top of the same site, use `--live-url /`.

### Settings of the computer

These are in `/etc/default/sdr-scan`. After a change, run `sudo systemctl restart sdr-scan`.

| Name | Default | Meaning |
| --- | --- | --- |
| `SDR_PORT` | `80` | Port of the web page |
| `SDR_KEEP_DAYS` | `180` | Days to keep the raw logs. The last choice counts: this one, or the one in the page |
| `SDR_LIVE` | `:8073` or empty | Address of the live receiver. Empty: none |
| `SDR_RELEASE` | restart OpenWebRX+ | Command to run after each scan. Empty: none |
| `SDR_DATA` | `/var/lib/sdr-scan` | Where scans and pictures are kept |

### Security

The page has no login. It is made for your own computer or home network. Anyone who can open it can start and stop scans and change the dongle settings. Do not open it to the internet, unless you put a login in front of it. A bad website that someone visits on your network could in theory reach the page too (this is called DNS rebinding). A login, or a router that blocks this, prevents it.

The page can only start the tools in its list, with fixed choices. It cannot install software or run other commands.

The app itself contacts no other computers, unless you turn on **Look once a month for newer versions of tools**. Then it asks GitHub about the versions.

## Remove

```sh
curl -fsSL https://raw.githubusercontent.com/ReyvanZA/sdr-webheat/main/install.sh | sudo bash -s -- --uninstall
```

This keeps your maps and settings, and the tools. The script shows the command to delete the maps and settings too.
