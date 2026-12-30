
# PyLZR

**Version:** 0.7.0

PyLZR is a Python-based sound-reactive DMX laser light controller, leveraging PyQt5 for the GUI, NumPy for FFT audio processing, MIDI output via `python-rtmidi`, and direct DMX output over Art-Net. In addition to manual control, PyLZR reacts in real-time to audio input, converting sound frequencies into commands that control DMX-compatible laser systems through third party lighting software over MIDI or straight to an Art-Net node.

**Runs on macOS, Linux and Windows** (Windows needs the free [loopMIDI](https://www.tobias-erichsen.de/software/loopmidi.html) driver — see [MIDI Output](#midi-output)).

## Features

- **Real-time audio input and FFT analysis** using PyAudio and NumPy.
- **Dynamic GUI** with waveform and spectrum visualization powered by PyQtGraph.
- **Real-time MIDI output** to control DMX devices via virtual or hardware MIDI ports.
- **Direct DMX output over Art-Net** to a network DMX node (e.g. Pknight CR011R), with a channel tester for exploring a fixture's channels. PyLZR finds the nodes on your network and shows whether yours is answering.
- **Fixture profiles and patterns**: PyLZR knows what each of your laser's channels does (a profile in the Open Fixture Library format, plus a binding), so you can patch lasers at their addresses, try them attribute by attribute (size, colour, position, …), and tag their patterns by category and feel. Ships with the Gruolin RGB Beam (36ch).
- **Scenes in DMX mode**: Sound Mode and the keyboard play named looks on every patched laser, with fades, and with no other lighting software. Make them, and choose which cue plays which, in the tester.
- **Customizable spectral threshold sliders** to fine-tune audio responsiveness.
- **Dual-mode functionality** for varied DMX outputs.

## Project Structure

```
pylzr/
├── pyproject.toml           # Project metadata, minimum dependency versions, uv settings
├── uv.lock                  # Exact dependency versions tested in CI (all OSes)
├── requirements.txt         # The same versions exported from uv.lock, for pip
├── .python-version          # Python version uv uses (3.12)
├── install.ps1              # Automatic installer for Windows
├── install.sh               # Automatic installer for macOS/Linux
├── ROADMAP.md               # Phases, their order, and the standing decisions
├── docs/                    # Fixture file reference, design notes, task plans, the audit, the v0.3 README
├── tests/                   # pytest suite (fake audio/MIDI/network, runs offscreen)
├── src/
│   └── pylzr/
│       ├── __main__.py      # Entry point for console
│       ├── app.py           # App: owns the subsystems, settings and emergency stop (no widgets)
│       ├── engine.py        # Audio → FFT → averages → sound mode pipeline (no GUI)
│       ├── audio/           # PyAudio capture stream (callback mode)
│       ├── analysis/        # Frequency bands, FFT worker, windowed averages, sound modes
│       ├── midi/            # MIDI output port + keyboard mapping
│       ├── dmx/             # Art-Net packets, DMX universe, UDP sockets, node discovery, DMX output
│       ├── fixtures/        # Profiles, bindings, patterns, patch and rendering (no GUI); shipped files in data/
│       ├── show/            # The scene player: cues → looks → DMX frames (no GUI)
│       ├── gui/             # Main window, panels, plots, the tester and its tabs, saved settings
│       └── core/            # Config constants, logging, shared interfaces, output switch
└── README.md
```

## Installation

There are two ways to install PyLZR, and both give you the same thing: the exact package versions tested in CI, set up by **[uv](https://docs.astral.sh/uv/)** (a tool that installs the right Python version and PyLZR's packages into a private `.venv` folder).

- **[Automatic install](#automatic-install)**: one command installs everything, adds PyLZR to your app menu and Desktop, and updates it later. Recommended if you just want to use PyLZR.
- **[Manual install](#manual-install)**: the same steps by hand. Useful for development, or if you'd rather see each step. (Prefer plain `pip`? See [Without uv](#without-uv-pip).)

### Automatic install

Open a terminal and paste the line for your system:

- **Windows** (PowerShell):
  ```powershell
  irm https://raw.githubusercontent.com/oh-ok-i-get-it/PyLZR/main/install.ps1 | iex
  ```
- **macOS / Linux** (Terminal):
  ```bash
  curl -LsSf https://raw.githubusercontent.com/oh-ok-i-get-it/PyLZR/main/install.sh | bash
  ```

The installer:
1. **Installs what's missing, after asking you once:** uv and Python 3.12 on Windows; Xcode Command Line Tools, Homebrew, PortAudio and uv on macOS; PortAudio, a C compiler and uv on Linux (apt or dnf; you may be asked for your password).
2. **Downloads PyLZR** (with Git if you have it, otherwise as an archive) into a per-user folder: `%LOCALAPPDATA%\PyLZR` on Windows, `~/Library/Application Support/PyLZR` on macOS, `~/.local/share/pylzr` on Linux.
3. **Installs PyLZR's packages** with `uv sync --locked`.
4. **Adds launchers:** a **PyLZR** entry in the Start Menu / Applications / app menu, a **Desktop** shortcut, and a **`pylzr`** command for new terminals (Windows adds `%LOCALAPPDATA%\PyLZR\bin` to your user PATH; macOS/Linux link `~/.local/bin/pylzr`). On Windows, PyLZR opens without a console window; on macOS, the PyLZR app asks for microphone access in its own name.

**Update:** run the same command again. **Uninstall:** run it with the uninstall option (below). This removes the launchers and the downloaded copy; uv, Python, system packages and your saved settings are kept.

To pass options to the one-liner (`-Uninstall`, `-Yes` to skip the question, `-NoLaunchers` to skip the menu entry, Desktop shortcut and command):

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/oh-ok-i-get-it/PyLZR/main/install.ps1))) -Uninstall
```
```bash
curl -LsSf https://raw.githubusercontent.com/oh-ok-i-get-it/PyLZR/main/install.sh | bash -s -- --uninstall
```
(macOS/Linux options: `--uninstall`, `--yes`, `--no-launchers`.)

**Already cloned PyLZR?** Run the installer from your clone instead (`powershell -ExecutionPolicy Bypass -File install.ps1` or `bash install.sh`). It then uses your clone rather than downloading a copy, and keeps any extra packages (like the dev tools) in your `.venv`.

These one-liners run a script straight from GitHub. You can read exactly what they do first: [`install.ps1`](install.ps1) (Windows), [`install.sh`](install.sh) (macOS/Linux).

### Manual install

#### 1. Install the prerequisites

- **Windows** (PowerShell or Command Prompt):
  ```powershell
  winget install --id=astral-sh.uv -e
  py install 3.12
  ```
  Then open a **new** terminal so `uv` is found. No winget? Use `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"` for uv, and the Python 3.12 installer from [python.org](https://www.python.org/downloads/windows/) for Python. Python 3.12 is installed up front because many PCs (Smart App Control, school or work policies) block the Python builds uv would otherwise download; uv then uses the python.org one instead. For MIDI mode you'll also want [loopMIDI](#midi-output).
- **macOS** ([Homebrew](https://brew.sh) required):
  ```bash
  xcode-select --install          # C compiler, if not installed yet
  brew install portaudio uv
  ```
- **Linux** (Debian/Ubuntu; use your distribution's equivalents elsewhere):
  ```bash
  sudo apt install portaudio19-dev build-essential
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

On macOS and Linux, PyAudio (audio input) is compiled on first install, which is why PortAudio and a C compiler are needed. On Windows it comes ready-made.

#### 2. Get PyLZR

```bash
git clone https://github.com/oh-ok-i-get-it/PyLZR.git
cd PyLZR
```

No Git? Use **Code → Download ZIP** on the GitHub page, unzip it, and open a terminal in that folder.

#### 3. Run it

```bash
uv run pylzr
```

The first run takes a minute: uv picks Python 3.12 (see `.python-version`), creates `.venv`, and installs the exact package versions tested in CI (`uv.lock`). Later runs start straight away.

- **Updating:** `git pull`, then `uv run pylzr`. uv installs any changed packages automatically.
- **Starting fresh:** delete the `.venv` folder and run `uv run pylzr` again.

### First launch

- **macOS** asks whether your terminal may use the microphone. Allow it (or later: System Settings → Privacy & Security → Microphone).
- **Windows:** if the level meter in Settings (⚙) stays empty, turn on Settings → Privacy & security → Microphone → *Let desktop apps access your microphone*.
- Pick your input in Settings (⚙) → **Device**. PyLZR remembers it.

### Without uv (pip)

<details>
<summary>Install with Python's own <code>venv</code> and <code>pip</code> instead</summary>

You need **Python 3.11 or 3.12** (3.13 and newer can't install PyLZR's MIDI library). Install the prerequisites from step 1 except uv. On Debian/Ubuntu also install `python3.12-venv`. These commands use the environment's Python directly, so there's nothing to activate.

**Windows** (PowerShell or Command Prompt):
```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -e .
.venv\Scripts\python -m pylzr
```

**macOS / Linux:**
```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -e .
.venv/bin/python -m pylzr
```
On Apple Silicon Macs, if the install fails with `portaudio.h` not found, point the build at Homebrew and run the install line again:
```bash
CFLAGS="-I$(brew --prefix)/include" LDFLAGS="-L$(brew --prefix)/lib" .venv/bin/python -m pip install -r requirements.txt -e .
```

`requirements.txt` holds the same tested versions as `uv.lock`. To update later: `git pull`, then rerun the install line.
</details>

### Troubleshooting installation

| Message | Fix |
|---|---|
| `requires a different Python: 3.13…` (or newer) | PyLZR needs Python 3.11 or 3.12. With uv this is automatic; with pip, create `.venv` with 3.12 as shown above. |
| `An Application Control policy has blocked this file` (Windows) | Your PC blocks uv's downloaded Python. Install Python 3.12 from python.org (or `py install 3.12`), run `uv python uninstall 3.12`, then `uv run pylzr` again. |
| `invalid peer certificate: UnknownIssuer` | Your network (school/work) inspects HTTPS. Run `uv run --system-certs pylzr`, or set the environment variable `UV_SYSTEM_CERTS=1`. |
| Installer: `... was installed but is not on PATH yet` | Open a new terminal and run the installer again; it carries on where it stopped. |
| `portaudio.h` file not found | Install PortAudio and a C compiler (step 1), then run again. |
| Linux: `Could not load the Qt platform plugin "xcb"` | `sudo apt install libxcb-xinerama0 libxkbcommon-x11-0` |

## MIDI Output

PyLZR sends its MIDI notes to a port named **`PyLZR-MIDI`**, which lighting software (e.g. SoundSwitch) listens to.

- **macOS / Linux:** PyLZR creates the `PyLZR-MIDI` virtual port itself. Nothing to set up.
- **Windows:** Windows can't create virtual MIDI ports, so a loopback driver provides it:
  1. Install [loopMIDI](https://www.tobias-erichsen.de/software/loopmidi.html).
  2. In loopMIDI, type `PyLZR-MIDI` as the new port name and click **+**.
  3. Keep loopMIDI running, then start PyLZR. It finds the port automatically (it appears as `PyLZR-MIDI 1`).

  If loopMIDI wasn't running when PyLZR started, the MIDI indicator in Settings (⚙) shows red. Create the port, then open Settings again and PyLZR connects.

On any OS, the **MIDI Out** dropdown in Settings lets you send to a different port instead, such as a hardware MIDI interface or a macOS IAC bus.

## DMX Output (Art-Net)

Instead of going through lighting software, PyLZR can send DMX itself to an **Art-Net node**: a small box that receives DMX over Ethernet and outputs it on an XLR cable to your fixtures:

```
PyLZR ──Ethernet (Art-Net)──▶ Art-Net node ──DMX cable──▶ laser
```

Choose where PyLZR's cues go with **Control Mode** in Settings (⚙): **MIDI** (default, as above) or **DMX (Art-Net)**. Only one is active at a time. PyLZR sends DMX only while DMX is chosen; switching back to MIDI (or closing PyLZR) sends one blackout frame first, so the fixtures go dark rather than freezing on their last look.

In DMX mode, Sound Mode and the keyboard play **scenes** on your patched lasers (see [Scenes](#scenes) below).

### 1. Set up the node (Pknight CR011R)

On the node's own menu (see its manual):
- **Transmit mode:** Art-Net → DMX (the node is bidirectional; this is the direction you need).
- **IP address:** factory default `10.201.6.100`, subnet mask `255.0.0.0`. Leave it, or change it — PyLZR just needs to know it.
- **Net / SubNet / Universe:** factory default `0 / 0 / 0`. PyLZR's **Net / Sub / Uni** boxes must match.

### 2. Connect the computer

Use a **direct Ethernet cable** from the computer to the node (Wi-Fi is less reliable and adds timing jitter). The computer's Ethernet port then needs a fixed address on the node's network. With the node's default address, use `10.201.6.50` / `255.0.0.0` (any `10.x.x.x` address the node isn't using works):

- **Windows 11:** Settings → Network & internet → Ethernet → *IP assignment* → **Edit** → **Manual** → turn on **IPv4** → IP address `10.201.6.50`, Subnet mask `255.0.0.0`, leave Gateway and DNS empty → **Save**.
- **macOS:** System Settings → Network → your Ethernet / USB Ethernet adapter → **Details…** → **TCP/IP** → Configure IPv4: **Manually** → IP Address `10.201.6.50`, Subnet Mask `255.0.0.0`, leave Router empty → **OK**.

Wi-Fi stays connected for internet; only the Ethernet port changes. (Undo it later by setting the Ethernet port back to automatic/DHCP.)

### 3. Point PyLZR at the node

In Settings (⚙) → **DMX (ART-NET)**, click **Find**. After 2 seconds a list drops down with every Art-Net node that answered, as *name · IP · Net:Sub:Uni* (e.g. `CR011R · 10.201.6.100 · 0:0:0`). Pick yours and **Node IP** and **Net / Sub / Uni** are filled in. You can also type them yourself, e.g. for a node that doesn't answer (some don't). Then set **Control Mode** to **DMX (Art-Net)**. These are saved with your other settings.

- The first time, your computer's firewall may ask whether to let Python receive network traffic. On Windows, allow **Private and Public** networks. See [Firewall](#firewall).
- A node listed greyed out with *no DMX outputs* answered, but is set to the other direction: set its transmit mode to Art-Net → DMX (step 1).
- *No Art-Net nodes answered*: see [Troubleshooting](#troubleshooting).

The **DMX** indicator at the top of Settings shows what's happening. While DMX is on, PyLZR asks the node "are you there?" (an Art-Net *ArtPoll*) every 3 seconds:

| Indicator | Meaning |
|---|---|
| ⚫ grey — `Off` | Not sending (Control Mode is MIDI). |
| 🟢 green — `CR011R answered · via 10.201.6.50` | Sending, and the node answered within the last 10 seconds, so it's there and reachable. |
| 🔵 blue — `via 10.201.6.50` | Sending from the computer address shown, on the node's network, but no answer. Normal for nodes that never answer; DMX still goes out. Otherwise check the firewall and the Node IP. If it was green before, the log says the node stopped answering: check it's on and cabled. |
| 🟡 amber — `via 192.168.… — check cable / IP` | Packets are leaving from a *different* network (usually Wi-Fi), so they're going to your router, not the node. Check the Ethernet cable is plugged in and step 2 is done. Rechecked every second. |
| 🔴 red — e.g. `network unreachable` | The computer couldn't send at all — no network route to that address. |

Green means the node itself is answering; it doesn't check the cable from the node to the fixture. If green but nothing happens, check that the node's Net/SubNet/Universe match PyLZR's, its data light/screen, and the DMX cable to the fixture.

### The tester

With Control Mode on DMX, **Channel tester…** opens a window with five tabs: **Channels** (raw DMX values, below), and **Attributes**, **Patterns**, **Scenes** and **Cues**, which work through your patched lasers (see [Fixtures and patterns](#fixtures-and-patterns)). Only the tab in front sends (Scenes only while **Try** is on; Cues never does, so the show plays).

**Channels** has a slider (and a box to type an exact value, 0–255) for each DMX channel. Choose the **start channel** and how many **channels** to show (up to 32). Values go out **live**: use it to find out what each of your fixture's channels does, e.g. which value ranges select which colour or pattern.

- Changing the start channel puts every slider back to 0, so values never jump onto channels you haven't looked at. **All 0** zeroes the shown channels.
- Closing the window (or leaving DMX mode) releases the channels and resets every tab; it reopens at 0, with Power off.

> ⚠️ **Laser safety:** a laser responds the moment a slider moves. Aim it safely (never at people or reflective surfaces) and keep it covered or off while you explore.

### Scenes

In DMX mode, Sound Mode and the keyboard play **scenes**: named looks kept in `scenes.json`, in your [fixtures folder](#your-fixtures-folder). Each cue (Sound Mode's LOW/HIGH pair, or a key) plays the scene mapped to it, on every patched laser; a cue with no scene leaves the look as it is. The console shows each change, e.g. `Scene: Red tunnel (L2H0)`.

**Your first show:**
1. Patch your lasers ([Patch your lasers](#patch-your-lasers)).
2. Tag a few patterns ([the Patterns tab](#tag-patterns-the-patterns-tab)): scenes ask for patterns by tag.
3. Make scenes ([the Scenes tab](#make-scenes-the-scenes-tab)).
4. Map them to cues ([the Cues tab](#map-cues-the-cues-tab)): at least the quiet cell, and a few mode cells or keys.
5. Close the tester, set Control Mode to DMX and turn Sound Mode on (Shift).

- Make scenes in the tester's [Scenes tab](#make-scenes-the-scenes-tab), and choose which cue plays which in its [Cues tab](#map-cues-the-cues-tab); or write `scenes.json` by hand: the format and an example are in [docs/fixtures.md §9](docs/fixtures.md). PyLZR reads it at start and each time you open Settings (⚙), so the scene playing shows your edit as soon as you open Settings; what you save in the tester shows at once.
- Without a `scenes.json`, PyLZR uses one scene, **Blackout**, on the quiet cue and SPACE. Your file replaces it, so map those cues yourself.
- If the audio input stops (unplugged, or its driver stopped) while Sound Mode is on, Sound Mode sends its quiet cue (LOW 0 / HIGH 0), so the quiet cue's scene plays: dark by default, or a calm look if you map one.
- Entering DMX mode starts dark; with Sound Mode on, the current cue's scene plays straight away. Leaving DMX mode blacks out, as before.
- A scene's `fade` (seconds) glides its numbers (size, position, speeds) from the look on the laser; patterns, colours and power switch at the start. See [docs/fixtures.md §9](docs/fixtures.md).
- The keyboard plays scenes only while Sound Mode is off, as in MIDI mode.
- **Blackout** in the Cues tab darkens the show until the next cue: with Sound Mode on, the next mode change; with it off, the next key.
- The tester's values win over the scene while a tab other than Scenes is in front (or Scenes with **Try** on); closing it brings the scene back.

> ⚠️ **Laser safety:** a scene lights the lasers the moment its cue comes. Aim them safely before you switch to DMX mode with Sound Mode on.

### Troubleshooting

- **Amber indicator:** see the table above; almost always the cable or the computer's IP address.
- **Find lists nothing, or the indicator stays blue:** in order of likelihood:
  1. The firewall blocks the answers (see [Firewall](#firewall)).
  2. The cable isn't plugged in, or the computer's IP address isn't set (step 2).
  3. The node doesn't answer ArtPoll at all: type its IP address in yourself; DMX output works the same.
- **Another Art-Net program** (e.g. QLC+, Resolume) can run at the same time: PyLZR shares the Art-Net port (6454) with it. If it can't, the log says so and some nodes may not be found; close the other program and click Find again.
- **See the packets:** [Wireshark](https://www.wireshark.org/) with the display filter `artnet` shows every Art-Net packet:
  - PyLZR's DMX data (*ArtDmx*, about 40 per second)
  - its "are you there?" (*ArtPoll*: every 3 seconds while DMX is on, and when you click Find)
  - the node's answer (*ArtPollReply*)

### Firewall

Sending DMX needs no firewall changes. Finding nodes and showing whether yours answers does: the answers come *in* to PyLZR on UDP port 6454. The first time PyLZR listens (when you click **Find** or switch Control Mode to DMX), your firewall may ask about **Python**:

- **Windows:** tick **both Private networks and Public networks**, then **Allow access**. A direct cable to the node has no router, so Windows calls it an *Unidentified network* and treats it as Public.
  - **If you clicked Cancel or allowed only Private:** Windows Security → Firewall & network protection → **Allow an app through firewall** → **Change settings** → tick **Private** and **Public** for every **Python** entry → **OK**.
- **macOS:** only if the firewall is on (System Settings → Network → Firewall). When asked whether Python may accept incoming network connections, click **Allow**.
- **Linux:** desktops usually have no firewall running. If `ufw` is on, run `sudo ufw allow 6454/udp`.

If the answers stay blocked, PyLZR still sends DMX normally; you just won't see nodes in Find or the green indicator.

## Fixtures and patterns

PyLZR describes a laser in two files: a **profile**, which says what every DMX value of every channel does (in the [Open Fixture Library](https://open-fixture-library.org) format), and a **binding**, which maps PyLZR's *attributes* (size, colour, position, …) onto that profile and holds the laser's pattern tags. Together they're a **fixture type**. Scenes (see [Scenes](#scenes)) and shows are written in attributes only, so another laser needs only its own binding, not a new show. The **Gruolin RGB Beam (36ch)** ships with PyLZR.

### Patch your lasers

In Settings (⚙) → **DMX** → **FIXTURES**, click **Add** for each laser: it gets a name, a type and the next free start address (1–512), all of which you can change in its row. Set the address to the one set on the laser itself.

A laser that overlaps another, runs past channel 512, or whose type is missing is kept, with the problem shown under its row, and gets nothing until it's fixed. The patch is saved in your fixtures folder (below).

### Try a laser: the Attributes tab

**Channel tester…** → **Attributes** drives one patched laser through its binding:

- Pick the **Fixture**. **Power** starts OFF each time; nothing lights until you turn it on.
- One row per attribute the laser has, with a column per pattern output (the Gruolin has two, **A** and **B**). A control showing **—** is untouched: the laser stays at its default there.
- **THIS LASER** lists the laser's own extra features (e.g. the Gruolin's flowing-water colours).
- **Pattern**: **Untagged** picks a pattern by its raw group and number; **By category** and **By name** use the patterns you've tagged (next).

### Tag patterns: the Patterns tab

Scenes and shows ask for "a tunnel, energy 4", never for a pattern number. Tagging is how PyLZR learns which pattern is which. **Channel tester…** → **Patterns**:

1. Pick the **Fixture** and turn **Power** on.
2. **BROWSE** with the group and number. Each change goes out live on output A (B stays dark, everything else at the laser's defaults). The line below says whether the pattern is tagged yet.
3. In **TAGS**, give it a **Name** (leave it empty to take the suggestion, e.g. "tunnel 4"), a **Category** (or **New category…** to add your own), and a 1–5 rating on each scale (energy, sharpness, complexity). Click a lit rating again to clear it.
4. **Save**. It's added to the **TAGGED** list. Click a row there to go back to that pattern, then change it and **Save** again, or **Delete** it (you're asked first).

Browsing on to an untagged pattern keeps the category and ratings in the form, so a run of similar patterns is quick to tag. Changes you haven't saved are dropped when you browse away.

Tags belong to the fixture *type*: every Gruolin you patch shares them. They're saved as your own copy of the binding, which PyLZR updates never overwrite.

### Make scenes: the Scenes tab

A scene is a look for every patched laser, played by a cue (see [Scenes](#scenes)). **Channel tester…** → **Scenes**:

1. Build the look in **Attributes** (only what you touch there goes into the scene). A pattern must be chosen **By category** or **By name**: tag it in **Patterns** first.
2. In **Scenes**, click **New**, then **Capture**, **for every fixture** (one look on every laser) or **for this fixture only** (that laser's own settings, which win over every fixture's). Capture again from another laser to give it its own.
3. The contents show what the scene sets, by fixture and layer. Select a setting, a layer or a fixture and click **Remove** to take it out.
4. Choose what happens to what the scene doesn't set (**Keep**): **Whole look** (the laser's defaults), **Keep untouched layers**, or **Keep everything unset** (a change on top of the look playing, e.g. "all white").
5. Give it a **Name** (or take the suggestion) and a **Fade** (seconds; **cut** is 0), and **Save**. Choose a scene in the list to change it, then **Save changes** (a new name renames it and keeps its cues), or **Delete** it (you're asked first; its cues then play nothing).

**Try** shows the scene on the lasers as its cue would, over the look playing (a cut; fades play from cues). With Try off, the tab sends nothing and the show plays. **Won't play here** lists what your patch can't use. The scene playing now is in bold in the list.

### Map cues: the Cues tab

**Channel tester…** → **Cues** chooses which cue plays which scene. Each cell is a dropdown: pick a scene, or **—** for none. A change is saved to `scenes.json` at once, and plays the next time its cue comes.

- **Sound Mode**: a cell per LOW × HIGH mode. **Dual** shows the cues Sound Mode sends while dual mode is on instead; one with no scene of its own plays its plain cell's, shown greyed in brackets. The quiet cell (LOW 0 × HIGH 0, dashed) also plays when the audio input stops, and has no dual version.
- **Keys**: a cell per keyboard key, in order. Keys play while Sound Mode is off.
- A cell in blue plays a scene that keeps what it doesn't set (a change on top of the look playing).
- The line at the top says what's playing (e.g. `Playing: Red tunnel (L2H0)`), and the cue playing is outlined in green, live. The tab never sends values, so you watch the show while you map it.
- **Blackout** darkens the show until the next cue.

> ⚠️ **Laser safety:** these tabs send the moment you change something (Scenes while Try is on). Aim the laser safely (never at people or reflective surfaces) before you start.

### Your fixtures folder

PyLZR keeps your fixture files in a `fixtures` folder next to its settings: `%APPDATA%\PyLZR\fixtures` on Windows, `~/.config/PyLZR/fixtures` on macOS and Linux. **Open fixtures folder** (in Settings → DMX, under FIXTURES) opens it.

- `patch.json`: your patched lasers.
- `vocabulary.json`: the categories and scales you've added.
- `scenes.json`: your scenes, and which cue plays which.
- `bindings/…`: your copy of a binding, made the first time you tag a pattern. It's used instead of the shipped one.
- `profiles/…`: profiles for other lasers. Download one from the Open Fixture Library, then write a binding for it.

A file PyLZR can't read is listed in Settings → DMX with the exact place of the problem (e.g. `mappings[2]: unknown key "limt"`), and the shipped one is used instead if there is one. The formats are in [docs/fixtures.md](docs/fixtures.md).

## Dependencies

PyLZR requires:
- Python 3.11 or 3.12 (`python-rtmidi` has no prebuilt packages for newer versions). uv uses 3.12 automatically.
- PortAudio and a C compiler (macOS/Linux only; see [Installation](#1-install-the-prerequisites))
- NumPy
- PyAudio
- PyQt5
- pyqtgraph
- python-rtmidi

[`pyproject.toml`](pyproject.toml) lists the minimum versions; [`uv.lock`](uv.lock) pins the exact versions tested in CI, and [`requirements.txt`](requirements.txt) is exported from it for pip.

## Usage Instructions

- **GUI Sliders:** Adjust spectral frequency cutoff thresholds directly within the GUI.
- **Sound Mode Toggle:** Activate or deactivate cue triggering based on audio analysis via [SHIFT]: MIDI notes, or scenes in DMX mode. Turning it on sends the cue for the current audio straight away. Sound Mode always starts off.
- **Keyboard Controls:** Each mapped key sends a cue: a MIDI note, or its scene in DMX mode. Holding a key sends it once.
- **Saved Settings:** Cutoffs, averaging rate, gain, input device, MIDI port, FFT window, smoothing, log level, Control Mode and the DMX node (IP, Net/SubNet/Universe) are remembered between launches. Use **Reset to defaults** in Settings (⚙) to start over. They're stored in `PyLZR/PyLZR.ini` in your user config folder (`%APPDATA%` on Windows, `~/.config` on macOS/Linux). Your patch, pattern tags, categories and scenes are kept in a `fixtures` folder next to it (see [Your fixtures folder](#your-fixtures-folder)).
- **New audio inputs:** Plugged in a microphone or interface after starting PyLZR? Click **↻** next to the input device in Settings to rescan. Audio pauses for a moment. If the input stops (unplugged, or its driver stops), PyLZR says so in the console after 2 s, the Audio In dot in Settings turns red and Sound Mode goes to its quiet cue. Plug it back in and click **↻**.
- **No microphone?** PyLZR starts without an input device: Settings shows "No input device" and the console says why. Keyboard cues, MIDI and DMX work as usual. Plug one in (or free it from the program using it), then click **↻** or choose it in the Device list.
- **Spectrum:** Plotted against true frequencies. Yellow = low band (0–172 Hz, drives LOW), blue = mid, magenta = high band (5.5–11 kHz, drives HIGH), grey = 11–22 kHz (shown only).
- **Performance → Overflow:** Counts audio chunks lost because the computer couldn't keep up. It should stay at 0.
- **Performance → DMX Late:** Counts DMX frames sent late since DMX mode started, because working out the look took longer than 10 ms. It should stay at 0, fades included.

## Development and Contribution

1. Fork the project repository.
2. Create your feature branch (`git checkout -b feature/your-feature`).
3. Commit changes (`git commit -am 'Add some feature'`).
4. Push to your branch (`git push origin feature/your-feature`).
5. Open a Pull Request.

Ensure adherence to the existing coding style and provide meaningful commit messages.

### Running Tests

```bash
uv run --extra dev pytest
```

(With pip: `.venv/bin/python -m pip install -e ".[dev]"` once, then `.venv/bin/python -m pytest`; on Windows use `.venv\Scripts\python`.) Lint with `uv run --extra dev ruff check .`.

The tests replace audio, MIDI and the network with in-memory fakes and run Qt offscreen, so they need no microphone, MIDI port, Art-Net node or display, and they behave the same on every OS. (They never send Art-Net onto your network; the few real-socket tests use 127.0.0.1 only.) GitHub Actions runs them on Windows, macOS and Linux for every push.

`tests/test_pipeline_golden.py` feeds fixed synthetic audio through the whole app and compares every FFT frame, average and MIDI note with `tests/golden/pipeline.json`. If a change is *meant* to alter that output, regenerate the file with `PYLZR_UPDATE_GOLDEN=1 uv run --extra dev pytest tests/test_pipeline_golden.py` (PowerShell: `$env:PYLZR_UPDATE_GOLDEN=1; uv run --extra dev pytest tests/test_pipeline_golden.py`) and review its diff.

### Changing Dependencies

Edit the `dependencies` in [`pyproject.toml`](pyproject.toml), then update the lock and its pip export, and commit all three files:

```bash
uv lock
uv export --frozen --no-hashes --no-emit-project -o requirements.txt
```

CI fails if `uv.lock` or `requirements.txt` are out of date. To move every package to its newest allowed version, use `uv lock --upgrade` instead of `uv lock`.

## Creator's Commentary

This project grew from a hobby. I needed an inexpensive, entry-level budget tool to expand what I could do with a DMX laser that I couldn't find much support for in other software. My hopes are that PyLZR helps others who would like to get into laser lighting as a solid base to jump off of or offers some inspiration for others' projects. 

PyLZR is a continuous work in progress. Recent version have:
- added Windows support (via loopMIDI) alongside macOS and Linux, with the automated tests running on all three for every change
- restructured the code into a GUI-free audio engine with separate audio, analysis, MIDI and DMX packages, so it's easier to extend and reuse
- added saved settings, a spectrum plotted at true frequencies, and audio capture that no longer drops sound when the window is busy
- taken the first step towards standalone DMX: PyLZR can now send DMX straight to an Art-Net node, with a channel tester for exploring a fixture's channels.
- added fixture profiles (in the Open Fixture Library format): PyLZR now knows what each of a laser's channels does, so you can patch lasers, drive them by attribute, and tag their patterns by category and feel.
- added scenes: in DMX mode, Sound Mode and the keyboard now play named looks on the lasers directly, with fades, made and mapped to cues in the tester

For shows, I still recommend MIDI mode for now: map PyLZR's MIDI notes to scenes in software that works as a MIDI-controlled lighting desk (such as SoundSwitch and its "static looks").

What I'm working on next in development (roughly in this order):
- **A more dynamic sound-reactive mode**: small changes in the music smoothly nudge things like speed, size or position, while big changes switch scenes
- **Timecoded shows**: program looks against an audio file (or import them from a DAW) and play them back
- **Machine learning**: training PyLZR on those shows so its live, sound-reactive output reacts the way I would program it by hand

The full plan, with what's done and the decisions behind it, is in [ROADMAP.md](ROADMAP.md).

An earlier plan for a C++ version is shelved: the time-critical parts measured at well under a millisecond in Python, and the latency that matters comes from the audio chunk size and the averaging window, which the dynamic sound mode work fixes directly.

Keep in mind, I've personally only tested this application on macOS 12.7.6 and Windows 11. The automated tests run on macOS, Windows, and Linux, but they use simulated audio, MIDI, and network devices so real hardware may still turn up issues. Please open an issue if you run into one. Contributions are welcome! If you have ideas or questions, feel free to message me on any platform as I would be more than happy to answer, talk, discuss, brainstorm, or whatever. I'll never complain about having more minds, perspectives, and ideas on this, and I'm always open to learning more from others.

Again, this project grew from a hobby. I found a need for an inexpensive tool to expand the functionality for a DMX laser light machine that I couldn't find much support for in other software applications, and as a broke college student at the time I was working within an extremely tight budget. If you find yourself in a similar situation, I hope this project helps you or gives you some inspiration for your own projects! 

## License

PyLZR is licensed under the MIT License. See the [LICENSE](LICENSE) file for more details.
