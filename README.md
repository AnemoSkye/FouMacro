# FouMacro

Automation for Sol's RNG (Roblox) on Windows: fishing, biome items, crafting, merchants, quests, biome trips and Discord reports.
It runs on your PC only, and sends nothing unless you switch it on.

![Overview, while it runs](docs/overview.png)

> Version 0.5.0 ([what changed](CHANGELOG.md)). The engine, reconnect flow and safety parts are covered by tests against a stand-in game. The steps inside the
> game follow MMacro's positions and timings and still need a try on the live game: start with **Practice mode** and one job at a time.
>
> Macros can be against a game's or Roblox's rules. Using one is at your own risk.

## Install

1. Download **FouMacro.zip** from the *Releases* section of this page (on the right), not the green Code button.
2. Unzip the whole folder somewhere, for example in Documents. Keep `FouMacro.exe` and `_internal` together.
3. Double-click **FouMacro.exe**. You don't need Python or anything else. Windows may say the publisher is unknown: the program
   isn't signed, because that costs money every year.
4. The setup guide asks for your server link and webhook, and both can wait.

To run it from the source code instead (`source.zip`):

1. You need Python 3.9, 3.10, 3.11 or 3.12. If you have none, install [Python 3.12](https://www.python.org/downloads/) (not 3.13: the
   text reader isn't made for it).
2. Double-click `run.bat`. The first time it installs what it needs in a private folder inside this one, which takes a few minutes.

`setup.bat` installs everything again, in case something is broken.

## Finding your way

| Place | What you do there |
| --- | --- |
| **Overview** | Choose what you'd like it to do, see what is still missing, and follow along while it runs |
| **Farming & Items** | Every job with its switch: fishing, biome items, potions, auras, merchants, crafting, quests |
| **FouSnipe** | Trips to other servers with a rare biome |
| **Webhooks & Reports** | Hourly report, stats, and what is sent to Discord |
| **Profiles** | Saved setups, private server, keys, and how FouMacro behaves |
| **Diagnostics** | Health check, performance, your screen, and the log |

Press **Ctrl+K** and type a word to find any setting. **Status** opens a panel at the side with the next jobs and item timers.

## Set up your screen

- **Windows scale 100%**: Settings > System > Display > Scale. At another scale, Roblox draws its menus at another size and
  clicks miss.
- **1920x1080, fullscreen**: press F11 in Roblox. FouMacro does this itself after a rejoin.
- Another 16:9 size, such as 2560x1440, should fit without changes. On other shapes, buttons have to be shown to it by hand.

**Diagnostics > Screen** shows whether they are right.

## Keys

| Key | Does |
| --- | --- |
| **F1** | Start, from the beginning |
| **F2** | Stop right away: lets go of every key and mouse button |
| **F3** | Continue after a stop |
| **F4** | Terminate: ends the run, lets go of everything and clears the queue |

All of them can be changed under Profiles > Keys.

## What it can and can't do in the background

A normal Roblox window **ignores key presses while it is behind another window**. No setting gets around that.

| Carries on with Roblox behind other windows | Needs Roblox in front |
| --- | --- |
| Biomes, auras and disconnects (from Roblox's own log) | Fishing, crafting, buying, using items, walking |
| Merchants, the first visit of each per Roblox start | Merchants from chat |
| Discord alerts, stats, planning, the watchdog | Keep rolling, Look for Eden, Stay in the game (a second at a time) |

While you use the PC, steps that need the front wait until you pause for 6 seconds. You can change that under Profiles > General.

To play and work at the same time, give Roblox a desktop of its own: run **FouMacro and Roblox together inside a virtual machine
or a second Windows session**, and set Profiles > General > *Where Roblox is running* to *In its own virtual machine*. FouMacro does not set the
session up for you, and it never asks for your Windows password.

## Staying light

The game needs your PC more than FouMacro does. So it:

- copies only the parts of the screen it needs, and nothing at all while Roblox is behind another window
- reads the chat only after a line was added, and frees the text reader's memory when there is nothing left to read
- remembers the Roblox window instead of searching through every program again and again
- draws its window without a built-in web browser, opens each page only when you click it, and stops drawing when minimised
- gives its background work a lower priority than the game

What it uses is always shown at the bottom left, next to the **Eco mode** switch. **Diagnostics > Performance** shows what each part
costs: how often it runs, how long it takes, and its share of a processor core.

`python tools/bench.py` measures it against a stand-in for the game. On a Linux machine, in per cent of one core, between two jobs:

| | 0.4.2 | 0.5.0 | 0.5.0 Eco |
| --- | --- | --- | --- |
| Open, not started | 1.5 | 1.0 | 0.9 |
| Running, quiet chat | 2.6 | 1.6 | 1.4 |
| Running, a new chat line every 4 s | 10.6 | 13.9 | 3.2 |
| Running, chat reading off | 2.6 | 1.6 | 1.3 |
| The same, window minimised | 1.6 | 0.9 | 0.7 |
| Screen copied each second, quiet chat | 8.3 MB | 0.3 MB | 0.1 MB |

A busy chat is the one thing that got no lighter outside Eco, because reading words is the dear part. Turn off *Watch the chat* under
Merchants if you don't need it. Taking a picture of the screen works differently on Windows, so your own numbers will differ.

## Strange Controller and Biome Randomizer

- At most one Strange Controller every 20 minutes and one Biome Randomizer every 35. You can make it longer, not shorter.
- The times are kept on disk. Stopping, starting, a crash or a rejoin never makes one go early.
- It only counts as used once the biome really changed. If nothing happened it waits 5 minutes, then 10, then 20.
- Nothing is used during the *Biomes to keep*, in someone else's server, or outside *Only during these* if you picked any.

## FouSnipe

FouSnipe reads posts such as "Glitched! (link)", checks that they hold a private server link and a biome you picked, leaves out what is
old, doubtful or seen before, and then asks you, goes by itself, or only tells you. After the biome it brings you back.

**It never signs in to Discord as you.** Tools that do need your account token, which breaks Discord's rules and can cost you the
account. FouMacro refuses to store one. Posts come from a source that somebody allowed:

| Source | What it is |
| --- | --- |
| **Bot relay** | A Discord bot of your own hands messages over on this PC. See [examples/relay_bot.py](examples/relay_bot.py) |
| **Web feed** | An https address that a server owner or a friend keeps up to date |
| **File** | A text file that another program adds lines to |
| **Paste** | A link from a friend, pasted under Finds |

Most big public servers don't let you add a bot. Ask their owner for a feed, or share a server with friends.

One line of a feed or file is either plain text or JSON like this. `at` and `ends` are Unix times and may be left out:

```json
{"biome": "GLITCHED", "link": "https://www.roblox.com/share?code=...&type=Server", "at": 1767000000, "ends": 1767000164}
```

A trip waits for items, crafts, purchases and talks to finish, never starts while your own server has a biome you picked, and keeps to a
rest between trips and a most per hour.

![Finds](docs/fousnipe.png)

## Hourly report

![Hourly report](docs/report.png)

Biomes, items and whether they worked, fish, trips, merchants, reconnects and what it got stuck on. Only what was really seen and
done is counted, and only while the macro was working. Switch it on under **Webhooks & Reports**.

## When it gets stuck

If nothing on screen moves for 35 seconds, it lets go of every key and looks: is Roblox open, responding and in front, is a key still
down, is the game loading or disconnected, is a window of the game open, and what was it doing? Then it takes the smallest fix that fits
that cause, and a stronger one with a longer wait if it comes back: bring Roblox to the front, close what is open, reset the character,
load the settings again, rejoin. After too many fixes in half an hour it stops, tells you why, and tries again later. After the third time
it waits for you. Every cause and fix is under **Diagnostics > Health check** and in the log.

## Reconnecting

1. In Roblox, open the game's page > Servers > your private server > Configure, and copy its link.
2. Paste it under **Profiles > Private server**. Both kinds work: `roblox.com/share?code=...&type=Server` and
   `roblox.com/games/...?privateServerLinkCode=...`. A public game link is refused, since it would put you in a random server.
3. Press **Test it now**. The first time, your browser asks whether to open Roblox: tick **Always allow**, or every rejoin will
   wait at that question.

After a disconnect, crash or freeze it lets go of all keys, gives Roblox 10 seconds to come back by itself, closes it, opens
your link, waits for the window, goes fullscreen, presses Start and carries on with the queue from a fresh state.

If the browser is in the way, set *Open the link with* to *The Roblox app*. With the browser, each rejoin leaves a tab open:
FouMacro doesn't press keys in your browser to close it.

You have to be signed in to Roblox already. FouMacro never asks for a password and never reads cookies or tokens.

## The two pictures, and clicks that miss

Do this once: under **Diagnostics > Screen**, step 2 takes a picture of the *Start button* and one of the *side buttons*. They make coming
back after a disconnect much surer.

Step 3 is only for when a click misses, or your screen isn't 16:9:

1. Press **Take a picture in 4 s**, then open the menu you want in the game. *Open a screenshot* works too.
2. Pick the button on the left and drag a new box over it. Arrow keys nudge it, Shift + arrow resizes it.
3. To save a picture of a button, pick it under **More pictures**, press **Save from the picture above**, then **Check match**.

The file names of all pictures are in
[calibration_samples/README.md](calibration_samples/README.md).

If a **walk** misses, check the VIP switch first. The walks are timed for the VIP pass or for none. You can also import your own
from an AutoHotkey file under Farming & Items > Walking routes.

## Sharing with friends

- [ ] Send the original zip, not your own used folder.
- [ ] To pass on your settings: *Profiles > Send your settings*. It leaves out your webhook, server links and
      Discord IDs.
- [ ] Never send `%LOCALAPPDATA%\FouMacro`. Your webhook and link are in there.
- [ ] Each friend makes their **own webhook**. Anyone who has a webhook's address can post to that channel.
- [ ] Each friend uses their **own private server link**, or one you gave them on purpose.
- [ ] *Include my server link* under Webhooks & Reports > Discord messages is off unless everyone in the channel may join.
- [ ] An exported log is safe to send: tokens and server codes are taken out before it is written.
- [ ] Keep `LICENSE`, `NOTICE` and `source.zip` in the folder.

## Privacy

- All settings, stats and logs stay in `%LOCALAPPDATA%\FouMacro`. An optional `.env` there can hold the webhook and link instead.
- Two files use the network, both off until you switch them on. `alerts/webhook.py` posts to your discord.com webhook.
  `snipe/sources.py` reads the feed address you entered, and listens on 127.0.0.1 for your own bot, which only programs on this PC
  can reach, with a key. A test fails if any other file starts to. There is no update check and no telemetry.
- Webhook tokens, bot tokens, keys and server codes are taken out of the log before it is written.
- It reads two things of Roblox's, and changes neither: its log, and the time a merchant's model was last loaded.
- It does not read the game's memory or put anything into it. Input is ordinary Windows key and mouse input.

## Not included

- **Many accounts at once.** MMacro does it with `.ROBLOSECURITY` cookies, which FouMacro does not touch.
- **Setting up a background session.** MMacro can, and needs your Windows password for it.
- **Quest Board deliveries, Resonance and Player Hunt.** Quests that finish by themselves are taken and claimed.
- **A built-in recorder.** Rare rolls press your own recorder's shortcut.

## How it is built

```
foumacro/
  core/       state machine, task queue, runner, cooldowns, health, watchdog, settings, log, stats, reports, profiler
  input/      the input guard, window lease, cursor, hotkeys, Windows calls
  vision/     regions, samples, colours, text, Roblox's log, the detector
  reconnect/  links and the rejoin flow
  alerts/     rules, the webhook sender, the reporter and its picture
  snipe/      FouSnipe: sources, parser, dedup and filter, service
  routines/   what it does in the game
  ui/         the window (PySide6)
tests/        runs without Roblox or Windows
```

- One **worker** thread runs one task at a time and is the only one that sends input. A **monitor** thread looks at the screen
  and the log. Alerts and hotkeys have threads of their own.
- Every press goes through `input/guard.py`. It is written down before it is sent, needs a live token and Roblox in front, and
  is let go when the step ends, however it ends. A step that was called off can't press anything afterwards.
- The queue holds one task per kind, so a retry never stacks a second copy.
- The **watchdog** calls a step off after 35 s without a change in the picture or the game state. `core/health.py` then finds the
  cause and picks the fix.

Tests:

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

`run.bat --dry-run` or `FouMacro.exe --dry-run` opens it with input switched off. It stays off until you switch *Practice mode* off under Profiles > General.

## License

GPL-3.0, because it builds on [MMacro](https://github.com/ManasAarohi1/MMacro) by Manas. See `NOTICE`.
