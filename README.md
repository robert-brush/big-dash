# BIG DASH

**Life after death: phone now, dashboard later.**

BIG DASH turns old iPhones and Android phones into wall dashboards for your
home network. A small server on an Ubuntu machine reads SNMP from your
router, NAS, servers and other devices, then serves a big-text, dark web page.
Each phone just opens that page in its built-in browser. You don't install an
app on the phone.

![BIG DASH in demo mode on a phone in landscape](docs/screenshots/landscape-iphone6.png)

- Shows each device's **up/down status, uptime, network traffic (in/out),
  CPU and memory** where the device reports them.
- **Read-only.** BIG DASH only sends SNMP GET/WALK requests and ping. It never
  changes anything on a device. The web server answers GET and HEAD only.
- **Local network only.** No cloud service, no accounts, no tracking. By
  default only private home-network addresses may open the page.
- **Light on old phones.** A small page, plain ES3 JavaScript, no frameworks,
  no web fonts. It still works with JavaScript turned off (the page reloads
  itself).
- **No pip packages.** It needs only Python 3 and Ubuntu's own Net-SNMP tools.

---

## Contents

1. [Quick start: install, run, remove](#quick-start-install-run-remove)
2. [Set up a phone](#set-up-a-phone)
3. [Configure your devices](#configure-your-devices)
4. [Turn on SNMP on your devices](#turn-on-snmp-on-your-devices)
5. [Keep it running (optional service)](#keep-it-running-optional-service)
6. [Phone compatibility log](#phone-compatibility-log)
7. [How it works (enough to rebuild it)](#how-it-works-enough-to-rebuild-it)
8. [Adding a board (plumbing, electricity, assets...)](#adding-a-board)
9. [Security and privacy](#security-and-privacy)
10. [Testing](#testing)
11. [Troubleshooting](#troubleshooting)
12. [License and dependencies](#license-and-dependencies)

---

## Quick start: install, run, remove

You need an always-on Ubuntu machine on the same network as your devices
and phones. Ubuntu 24.04 was used for testing; 22.04 should work (see
[Testing](#testing) for exactly what was run).

Get the code into `~/Projects/big-dash`:

```bash
git clone <this-repository's-URL> ~/Projects/big-dash
```

(Or download the ZIP and run `./big-dash install` from wherever you unpacked
it. It copies itself into `~/Projects/big-dash`.)

### 1. Install

```bash
~/Projects/big-dash/big-dash install
```

What it does:

1. If you ran it from a copy somewhere else, it copies the files into
   `~/Projects/big-dash`.
2. Checks for the Ubuntu packages `python3`, `snmp` (Net-SNMP command-line
   tools) and `iputils-ping`. It installs any that are missing with
   `sudo apt-get install` (apt, never snap). It writes down which ones it
   added so `remove` can take away only those. This is the only step that
   uses `sudo`.
3. Creates `~/Projects/big-dash/config.ini` from `config.example.ini`,
   readable only by you (mode 600). An existing `config.ini` is kept.
4. Runs a quick self-check.

Run it as your normal user, not as root.

### 2. Run

```bash
~/Projects/big-dash/big-dash run --demo
```

What it does: it starts the web server in the terminal, on port 8088 by
default. Open `http://<this-machine's-IP>:8088/` on a phone on the same
network. `--demo` shows six made-up devices and touches no real network.
Stop it with **Ctrl+C**.

Once you've edited `config.ini` with your devices, run without `--demo`:

```bash
~/Projects/big-dash/big-dash run
```

Other options, passed straight through: `--port 9000`, `--host 192.168.1.10`,
`--verbose` (log every request). To find the machine's IP address, run
`hostname -I`.

To keep it running after you close the terminal and after reboots, see
[Keep it running](#keep-it-running-optional-service).

### 3. Remove

```bash
~/Projects/big-dash/big-dash remove
```

What it does: first it lists everything it will do and asks `[y/N]`. Then it:

1. Stops and deletes the background service, if you turned it on, and turns
   off "linger" if BIG DASH turned it on.
2. Removes the Ubuntu packages that `install` added (only those; never
   `python3`). Packages you already had stay.
3. Deletes `~/Projects/big-dash`, **including `config.ini`** (your device
   list and SNMP passwords).

It refuses to delete `~/Projects/big-dash` if that folder doesn't look like
BIG DASH. To skip the question, add `--yes`.

---

## Set up a phone

1. Connect the phone to your home Wi-Fi.
2. Open Safari (iPhone) or Chrome / the stock browser (Android) and go to
   `http://<server-IP>:8088/`.
3. Optional: add it to the home screen ("Add to Home Screen") so it opens
   full-screen without browser bars.
4. Stop the screen from sleeping:
   - **iPhone:** Settings → Display & Brightness → Auto-Lock → Never.
     (On very old iOS: Settings → General → Auto-Lock.) Guided Access
     (Settings → Accessibility) can lock the phone to this one page.
   - **Android:** Settings → Display → Screen timeout → longest. Or turn on
     Developer options → "Stay awake" (screen stays on while charging).
5. Keep it plugged in. Turn brightness down. Old batteries can swell, so
   check on them now and then. If the battery looks puffy, stop using the
   phone.

The page scales its text to fill the screen and picks the number of columns
that gives the biggest text. It refreshes every 5 seconds. If it loses the
server it shows a red **NO CONNECTION TO BIG DASH SERVER** bar and keeps
trying. Every 3 minutes it shifts the page by a few pixels to reduce screen
burn-in.

![Lost connection banner](docs/screenshots/server-unreachable.png)

### Page options (add to the URL)

| Option | Example | What it does |
|---|---|---|
| `only` | `/?only=router,nas` | Show only these device ids (the part after `device:` in config). Best way to get really big text: 2–4 devices per phone. |
| `cols` | `/?cols=2` | Force 1, 2, 3 or 4 columns instead of auto. |
| `scale` | `/?scale=0.9` | Make text smaller (or bigger, up to 3) than the automatic fit. |

Combine with `&`: `/?only=router,nas&cols=1`.

| Two devices, landscape | Two devices, portrait | Six devices, portrait |
|---|---|---|
| ![](docs/screenshots/landscape-two-devices.png) | ![](docs/screenshots/portrait-two-devices.png) | ![](docs/screenshots/portrait-iphone6.png) |

More screenshots are in [`docs/screenshots/`](docs/screenshots/): a small
480×320 screen (`landscape-iphone4s.png`) and a tablet
(`tablet-landscape.png`).

### Other URLs

| URL | What it returns |
|---|---|
| `/` | The dashboard (or a list of boards if you have more than one) |
| `/b/network` | The network board |
| `/b/network/live` | Just the changing part of the page (used by the refresh script) |
| `/api/network.json` | The same data as JSON, for scripts |
| `/healthz` | `ok` if the server is running |

---

## Configure your devices

Edit `~/Projects/big-dash/config.ini`. It starts as a copy of
[`config.example.ini`](config.example.ini), which explains every line. The
example uses `192.0.2.x` addresses, which are reserved for documentation
and don't exist on any real network. After editing, restart BIG DASH
(Ctrl+C and `run` again, or `big-dash service on` again if you use the
service).

`config.ini` is in `.gitignore`. **Never commit it.** It holds your
addresses and passwords.

### `[server]` settings

| Key | Default | Meaning |
|---|---|---|
| `host` | `0.0.0.0` | Address to listen on. `0.0.0.0` = all network cards. |
| `port` | `8088` | Web port. |
| `poll_seconds` | `10` | How often devices are asked for new numbers. |
| `refresh_seconds` | `5` | How often phones fetch the page update. |
| `clock` | `24h` | `24h` or `12h`. |
| `boards` | `network` | Boards to serve, in order, comma separated. |
| `allowed_networks` | private ranges | Who may open the page. Default: 127.0.0.0/8, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 169.254.0.0/16, ::1, fc00::/7, fe80::/10. |
| `allowed_hosts` | (none) | Extra host names phones may use in the URL. IP addresses, bare names (`mybox`) and `.local`/`.lan`/`.home.arpa` names always work. |

### `[device:<id>]` settings (one section per device)

| Key | Default | Meaning |
|---|---|---|
| `name` | the id | Name shown on the card. |
| `address` | required | IP address or host name. |
| `check` | `snmp` | `snmp` for full stats, or `ping` for up/down only. |
| `port` | `161` | SNMP port. |
| `version` | `2c` | `2c` or `3`. (SNMP v1 is not supported.) |
| `community` | – | v2c: the read-only community string. |
| `username` | – | v3: user name. |
| `auth_protocol` | `SHA` | v3: `MD5`, `SHA`, `SHA-224`, `SHA-256`, `SHA-384`, `SHA-512`. |
| `auth_password` | – | v3: at least 8 characters. |
| `priv_protocol` | `AES` | v3: `DES` or `AES` (AES-192/256 if your Net-SNMP supports it). |
| `priv_password` | – | v3: at least 8 characters. |
| `security_level` | auto | v3: `noAuthNoPriv`, `authNoPriv` or `authPriv`. If you leave it out, it's worked out from which passwords are set. |
| `interface` | busiest | Interface to show traffic for (e.g. `wan`, `eth0`, `pppoe-wan`). If you leave it out, the busiest non-loopback interface since boot is used. On a router that's usually the internet port. |
| `timeout` | `2` | Seconds to wait for an answer. |
| `retries` | `1` | Extra tries before calling it down. |

Devices are shown in the order they appear in the file.

---

## Turn on SNMP on your devices

BIG DASH needs SNMP v2c or v3 turned on, read-only, on each device you want
full stats for. Anything without SNMP can use `check = ping`.

- **Routers, NAS boxes, managed switches, access points:** look for "SNMP"
  in the web admin (often under Network, Services, or Administration).
  Choose read-only. Prefer v3 if offered. If you can, limit access to your
  BIG DASH server's IP address.
- **Ubuntu / Debian / Raspberry Pi OS:** install the agent and allow
  read-only access from your BIG DASH server only:

  ```bash
  sudo apt install snmpd
  ```

  In `/etc/snmp/snmpd.conf`, change `agentaddress` so it listens on the
  network (e.g. `agentaddress udp:161`). Then add one of these lines (use
  your own values):

  ```
  # v2c: read-only, only from the BIG DASH server
  rocommunity my-readonly-community 192.168.1.10
  ```

  ```bash
  # v3 instead (recommended). Stop the agent, create the user, start it again:
  sudo systemctl stop snmpd
  sudo net-snmp-create-v3-user -ro -A 'auth-password-here' -a SHA -X 'priv-password-here' -x AES my-user
  sudo systemctl start snmpd
  ```

  Then run `sudo systemctl restart snmpd`. Test it from the BIG DASH server:

  ```bash
  snmpget -v2c -c my-readonly-community 192.168.1.20 .1.3.6.1.2.1.1.3.0
  ```

  CPU load shows up about a minute after `snmpd` starts.

---

## Keep it running (optional service)

`big-dash run` stops when you close the terminal. To run BIG DASH in the
background and start it at boot:

```bash
~/Projects/big-dash/big-dash service on
```

This writes a systemd **user** service (`~/.config/systemd/user/big-dash.service`),
enables and starts it, and turns on "linger" for your user so it starts at
boot without anyone logging in. That last part may ask for `sudo`.

- Status / recent log: `~/Projects/big-dash/big-dash service status`, or
  `journalctl --user -u big-dash`
- Turn it off: `~/Projects/big-dash/big-dash service off`
- After editing `config.ini`: `systemctl --user restart big-dash`

`big-dash remove` turns the service off for you.

---

## Phone compatibility log

Please add a row when you try a phone. Say what worked and what didn't. The
page is written for browsers as old as iOS 6 Safari and Android 4 stock
browser, but **no real phone has been tested yet** (see [Testing](#testing)).

| Phone model | OS version | Browser | Date | Works? | Notes (layout, refresh, screen-on tricks, battery) |
|---|---|---|---|---|---|
| *example: iPhone 5s* | *iOS 12.5* | *Safari* | *YYYY-MM-DD* | *yes / partly / no* | *e.g. "fits 4 devices in landscape; used Guided Access"* |
| | | | | | |
| | | | | | |
| | | | | | |

---

## How it works (enough to rebuild it)

### Big picture

```
 devices (router, NAS, ...)            Ubuntu server                          old phones
 ┌──────────────┐  SNMP GET/WALK  ┌───────────────────────────┐  HTTP GET  ┌────────────┐
 │ snmpd / SNMP │ <────────────── │ poller thread (every 10s) │            │  browser   │
 │ agent        │ ──────────────> │   -> latest numbers in RAM│ <───────── │  page +    │
 └──────────────┘   UDP 161       │ web server (port 8088)    │ ─────────> │  dash.js   │
        ping ───────────────────> │   renders HTML fragments  │  every 5s  └────────────┘
                                  └───────────────────────────┘
```

- **One Python process**, standard library only (Python 3.8+).
- A **background thread** polls all devices every `poll_seconds`, up to 8
  devices in parallel, and keeps only the latest sample in memory. Nothing is
  written to disk and no history is kept.
- The **web server** (`http.server.ThreadingHTTPServer`) renders HTML on the
  server. The phone's script fetches `/b/network/live` every few seconds and
  swaps it in with `innerHTML`. Rendering on the server keeps the phone side
  tiny and means there's no JavaScript templating to break on old browsers.

### Files

| Path | Role |
|---|---|
| `big-dash` | Bash script: `install`, `run`, `remove`, `service on/off/status`. |
| `config.example.ini` | Example settings with made-up values. Copied to `config.ini` (ignored by git). |
| `bigdash/cli.py` | Parses arguments, loads config, builds boards, starts the server. `python3 -m bigdash` runs this. |
| `bigdash/config.py` | Reads the INI file (`configparser`) and checks every value. |
| `bigdash/snmp.py` | Runs Net-SNMP's `snmpget` / `snmpbulkwalk` and parses their output. |
| `bigdash/collectors.py` | `SnmpCollector`, `PingCollector`, `DemoCollector`: each returns one raw sample. The OID list is here. |
| `bigdash/boards/__init__.py` | `Board` base class and the board registry. |
| `bigdash/boards/network.py` | Network board: polling loop, rate maths, card HTML. |
| `bigdash/boards/_template.py` | Starting point for future boards (not loaded). |
| `bigdash/server.py` | HTTP handler, page shell, access checks, security headers. |
| `bigdash/fmt.py` | Formatting: durations, bits/s, HTML escaping. |
| `bigdash/static/dash.css` | Styles (no flexbox/grid/variables/calc; everything in `em`). |
| `bigdash/static/dash.js` | Refresh, auto-fit, burn-in nudge, lost-connection banner (ES3). |
| `tests/` | `unittest` tests. `test_snmp_live.py` starts a real `snmpd` if installed. |
| `docs/screenshots/` | Demo-mode screenshots. |

### SNMP details

The Net-SNMP command-line tools are called with
`-m "" -On -Oq -Ot -Oe` (no MIB files, numeric OIDs, value only, raw
timeticks, numeric enums). **Credentials never go on the command line.**
For each device, BIG DASH writes an `snmp.conf` (`defVersion`,
`defCommunity` or `defSecurityName`/`defAuthPassphrase`/...) into a private
temp folder (folder mode 700, file mode 600). It points the tools at it with
the `SNMPCONFPATH` environment variable. The folder is deleted when BIG DASH
stops.

Per poll, for each SNMP device:

| What | OID(s) | Notes |
|---|---|---|
| Up/down | any answer to the first GET | Timeout or error = DOWN. |
| Uptime | `hrSystemUptime` .1.3.6.1.2.1.25.1.1.0, else `sysUpTime` .1.3.6.1.2.1.1.3.0 | Hundredths of a second. hrSystemUptime is the machine's uptime; sysUpTime is the agent's. |
| Name | `sysName` .1.3.6.1.2.1.1.5.0 | Stored in the JSON API only. |
| Interface names | `ifName` .1.3.6.1.2.1.31.1.1.1.1, else `ifDescr` .1.3.6.1.2.1.2.2.1.2 | Cached for 5 minutes. |
| Traffic counters | `ifHCInOctets` .1.3.6.1.2.1.31.1.1.1.6 / `ifHCOutOctets` .1.3.6.1.2.1.31.1.1.1.10 (64-bit), else `ifInOctets` .1.3.6.1.2.1.2.2.1.10 / `ifOutOctets` .1.3.6.1.2.1.2.2.1.16 (32-bit) | One interface: the one named in config, or the busiest non-loopback one. |
| CPU | average of `hrProcessorLoad` .1.3.6.1.2.1.25.3.3.1.2, else 100 − `ssCpuIdle` .1.3.6.1.4.1.2021.11.11.0 | Percent. |
| Memory | UCD `memTotalReal` .1.3.6.1.4.1.2021.4.5.0 and `memAvailReal` .4.6.0 + `memBuffer` .4.14.0 + `memCached` .4.15.0; else the `hrStorage` row whose type is `hrStorageRam` .1.3.6.1.2.1.25.2.1.2 | Used = total − (available + buffers + cache), like `free`. |

Traffic rate = (counter now − counter before) × 8 ÷ seconds between polls.
A 32-bit counter that wraps past 2³² is handled. If a counter goes backwards
for any other reason (the device rebooted), that one reading is skipped. The
first reading after start shows `-` until there are two samples.

If a device is missing a part (no CPU table, say), that line is just left off
its card. The device still shows UP.

### The phone page

- `render_page()` sends a full HTML page with the first data already in it,
  so something shows even before JavaScript runs. A `<noscript>` meta refresh
  reloads the page when JavaScript is off.
- `dash.js` (ES3: `XMLHttpRequest`, no `fetch`/`const`/arrow functions/`classList`)
  does this:
  - **Refresh:** every `refresh_seconds` it GETs the live fragment, with an
    8-second timeout. After 3 failures in a row it shows the red banner.
  - **Auto-fit:** it binary-searches the `<body>` font size (all CSS is in
    `em`) for the biggest size where the page fits the screen height and no
    text marked `nw` (names, numbers) is clipped. It tries 1–4 columns, with
    IN/OUT side by side or stacked, and keeps the layout with the biggest
    text. It uses 95% of that for headroom. It refits only when the number of
    elements, the screen size, or clipping changes, and once every 10 minutes
    so text can grow back.
  - **Burn-in:** every 3 minutes it moves the page 0–4 px.
  - **Memory:** every 6 hours it does a full reload (only after a successful
    fetch, so it never reloads into an error page).
- The CSS uses `inline-block` and `display: table` only. No flexbox, grid,
  CSS variables or `calc()`.

### Demo mode

`--demo` replaces the device list with six made-up devices
(`DEMO_DEVICES` in `collectors.py`). Their counters grow along smooth waves,
and the numbers go through exactly the same rate maths as real devices. One
device is always down and one is ping-only, so every card style is visible.
Demo mode never sends any network traffic to devices.

---

## Adding a board

BIG DASH is built so plumbing, electricity and asset dashboards can be added
later as more **boards** (pages). None of them exist yet.

1. Copy `bigdash/boards/_template.py` to, say, `bigdash/boards/plumbing.py`.
   Set `slug = "plumbing"` and `title = "Plumbing"`.
2. Implement:
   - `start()` / `stop()`: begin and end any polling (use a daemon thread,
     like `network.py`).
   - `snapshot()`: current values as plain dicts and numbers. This becomes
     `/api/plumbing.json`.
   - `summary()`: `("text", "ok"|"warn"|"bad")` for the header.
   - `render(options)`: an HTML fragment. Reuse the `cards`/`card`/`in`/
     `line`/`metric` classes and the page will look the same and auto-fit.
     Add class `nw` to text that must never be cut off. Escape every value
     with `bigdash.fmt.esc`.
3. Register the class in `registry()` in `bigdash/boards/__init__.py`.
4. Turn it on: `[server] boards = network, plumbing`. Board settings go in a
   `[plumbing]` section and are available as `config.sections["plumbing"]`.
5. With more than one board, `/` lists them, each has `/b/<slug>`, and the
   header shows links between them.

Keep future boards **read-only** (read sensors, never switch valves or
relays) and **local** (no cloud APIs), like the network board.

---

## Security and privacy

- **Read-only:** only SNMP GET/GETBULK and ICMP ping go out. The web server
  answers `GET`/`HEAD` only. Other methods get `405`.
- **Local only:** requests from addresses outside `allowed_networks`
  (private ranges by default) get `403`. The `Host` header must be an IP
  address, a bare or local host name, or listed in `allowed_hosts`. This
  blocks "DNS rebinding", where a website tricks a browser on your network
  into reading the dashboard.
- **Secrets:** SNMP passwords live only in `config.ini` (mode 600, ignored by
  git) and in per-device temp files (mode 600) that are deleted on shutdown.
  They are never put on a command line, in a log, in the web page, or in the
  JSON API.
- **Headers:** a strict `Content-Security-Policy` (scripts from this server
  only), `X-Frame-Options: DENY`, `nosniff`, `no-referrer`, `no-store` on
  live data.
- **Plain HTTP:** the page isn't encrypted on your Wi-Fi. It shows device
  names and stats, never passwords. Don't forward port 8088 on your router.
  BIG DASH is not meant to be reached from the internet.
- Device addresses are not shown on the page. They appear only in
  `config.ini`.

---

## Testing

Run the tests from the project folder:

```bash
python3 -m unittest discover -s tests -v
```

- `tests/test_units.py`: config checks, SNMP output parsing, counter
  wrap/reset maths, interface choice, formatting, and a guard that
  `dash.js`/`dash.css` avoid modern syntax.
- `tests/test_server.py`: starts the server in demo mode and checks pages,
  JSON, filters, static files, path tricks, the read-only rule, the Host
  check and the local-network check.
- `tests/test_snmp_live.py`: if `snmpd` is installed
  (`sudo apt install snmpd`), it starts a private agent on 127.0.0.1 and
  polls it with v2c, v3 (SHA/AES), a wrong community and a wrong v3 password.
  Otherwise it's skipped.

### What was tested for this first version

| Check | Result |
|---|---|
| Unit + server tests (29 tests) on Ubuntu 24.04, Python 3.13 | PASS |
| Live SNMP against a real Net-SNMP 5.9.4 `snmpd`: v2c and v3 authPriv return uptime, traffic, CPU, memory; wrong community / wrong v3 password show DOWN | PASS |
| SNMP passwords never appear in any process's command line (about 19,500 `snmpget`/`snmpbulkwalk` processes sampled) | PASS |
| Temp credential files are mode 600 in a mode-700 folder and deleted on stop | PASS |
| Demo mode in desktop Chromium at phone sizes 480×320, 667×375, 375×667, 1024×768 (screenshots above) | PASS |
| `dash.js` parses as ECMAScript 3 (acorn, `ecmaVersion: 3`) | PASS |
| `big-dash install` as a fresh non-root user with sudo: copies to `~/Projects/big-dash`, installs missing `snmp` + `iputils-ping` via apt, creates config.ini mode 600; running it again is safe | PASS |
| `big-dash run` and `run --demo` after install | PASS |
| `big-dash remove`: "n" changes nothing; `--yes` deletes the folder, the service file and only the packages install added; leaves the source copy | PASS |
| Installing from a clone already at `~/Projects/big-dash` | PASS |
| `shellcheck big-dash`, `pyflakes`, Python 3.8 syntax check | PASS |
| `big-dash service on` (systemd user service) | **NOT TESTED**: the test container has no systemd user session. The unit file passes `systemd-analyze verify`. |
| Real old phones (Safari/Chrome on old iOS/Android) | **NOT TESTED**: only desktop Chromium at phone screen sizes |
| Real routers, NAS boxes, switches, printers on a home network | **NOT TESTED**: only a local Net-SNMP agent |
| `check = ping` to a real device | **NOT TESTED** on a LAN (container has no ICMP to other hosts) |
| Ubuntu 22.04 / Python 3.10 | **NOT TESTED** (code avoids 3.9+ features; syntax checked for 3.8) |

---

## Troubleshooting

| Symptom | Try |
|---|---|
| Phone can't open the page | Same Wi-Fi? Right IP (`hostname -I`)? Firewall: `sudo ufw allow from 192.168.0.0/16 to any port 8088 proto tcp` (use your own range). |
| `BIG DASH is for the local network only` | The phone's address isn't in `allowed_networks`. Add your range. |
| `Unknown host name` | You used a host name with a dot that isn't `.local`/`.lan`. Add it to `allowed_hosts`. |
| Device always DOWN | Test from the server: `snmpget -v2c -c <community> <address> .1.3.6.1.2.1.1.3.0`. Check the community/user, that SNMP is on, and that the device allows the server's IP. |
| UP but no CPU or memory | The device doesn't publish HOST-RESOURCES or UCD-SNMP data. Nothing to fix. Right after `snmpd` starts, CPU takes about a minute to appear. |
| Traffic shows the wrong port | Set `interface =` to the name shown on the card, or the name from `snmpbulkwalk ... .1.3.6.1.2.1.31.1.1.1.1`. |
| Traffic shows `-` | Normal for the first poll. Stays `-` if the device has no interface counters. |
| Text too small | Show fewer devices per phone: `/?only=router,nas`. |
| `SNMP tools missing` | `sudo apt install snmp` (or re-run `big-dash install`). |

---

## License and dependencies

BIG DASH is under the [Apache License 2.0](LICENSE).

It doesn't bundle any third-party code. At run time it uses:

| Dependency | How it's used | License |
|---|---|---|
| Python 3 (standard library only) | Runs BIG DASH | PSF License (Apache-2.0 compatible) |
| Net-SNMP command-line tools (`snmp` package) | Called as separate programs | BSD-style Net-SNMP license (Apache-2.0 compatible) |
| iputils `ping` | Called as a separate program for `check = ping` | iputils (BSD-3-Clause and GPL parts); only run as a separate program, never linked or bundled |

Only for development: Playwright/Chromium (screenshots), `snmpd` (live
tests), `shellcheck`, `pyflakes` and `acorn` (checks). None of these are
needed to install or run BIG DASH.
