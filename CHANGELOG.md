# Changelog

## 1.1.1

### Fixed

| What went wrong | Now |
| --- | --- |
| **Strange Controller** looked like it never worked. It often rolls the biome that is already there, and that was counted as a failure. | Rolling the same biome again counts as used. So does the game's full waiting time on the screen. |
| One misread letter in the inventory made it wait 40 minutes. | It looks four times, accepts a name with a letter or two misread, and says "none left" only after two searches. The wait after that starts at 10 minutes. |
| It went after the Biome Randomizer and rolled away what that had just made. | The Strange Controller goes first. |
| **Walks started without their first key.** A menu that was still closing swallowed it, so the whole route was off. That is how it ended up near Jake's shop. | It checks that the scenery moves, presses again if not, and times the walk from the press that worked. |
| A walk began while the camera was still turning. | It waits until the camera stands still. |
| A reset that didn't happen went unnoticed, and the next walk started from the wrong place. | It checks that Roblox's menu came up and went away again, and tries up to three times. |
| **Memory Match**: a step or two beside the stand meant no game. | It feels its way around the stand until the game answers. |
| Fishing went back and forth forever with a full bag and selling off. | It stops and says why. |

### New look

- One flat, quiet window: a menu, one line that says what is going on, and only the buttons you can use right now
- **Home** shows the run, what's next, the biomes, what just happened and the item timers in one place. The side panel and the tip bar are gone
- Plainer words: jobs are **tasks**, and the menu says Home, Tasks, Reports, Settings and Troubleshooting
- One type scale, more space, and a small **?** where a setting needs explaining
- **Credits**
- **A help file** for when something goes wrong: one zip with the log, your settings and the last pictures, small enough for Discord. Your webhook, server
  link and Discord ID are left out. It's under Troubleshooting > Health check, and it is never sent by itself

CPU and memory use, Eco mode, F1 to F4, search and the health check are all still there.

### Discord

- A biome, a merchant and a disconnect each keep to one message, which changes as things go on
- One card per run that keeps itself up to date and ends as a summary
- Items, crafting, quests and getting unstuck come together every 10 minutes
- Quiet messages arrive without a sound, and Normal no longer gets one
- A calmer report picture, with the outcome in one sentence above it

### Lighter

- Only the new lines of the chat are read. A busy chat costs about 40% less processor time
- Memory goes back to Windows when the text reader rests and when you minimise the window
- On a PC with 8 GB of memory or up to 4 processor cores, the setup guide starts in Eco mode

## 1.0.1

The first official version.

### Removed

**FouSnipe**, the part that looked for other people's servers. FouMacro now only plays in your own private server. Its settings are left out by
themselves, and everything else stays as you had it.

### Fixed

| What went wrong | Now |
| --- | --- |
| The Play button on the title screen was only recognised in green, so a rejoin could wait there. | The blue lettering of the newer title screen is recognised as well. The colour rule comes from [PSniper](https://github.com/Yuzuteio/PSniper) by **Prae**. |
| A rejoin opened your browser, which asked "Open Roblox?" and waited for an answer. | The Roblox app gets every second try, and every try once that worked. |
| Roblox opens over the whole screen and then falls back to a window, so buttons were missed. | Full screen is checked again after joining. |
| On a busy PC, a rejoin gave up when Roblox was slow to come to the front. | It waits longer and tries a second way. |
| A link opened while Roblox was running left a second, short log. Following that one hid the join. | Such logs are left alone. |
| Right after joining, fishing sometimes thought it was still at the water. | It always walks there first. |

### New

- *Keep the PC awake while it runs*, under Profiles > General
- The **Aurora** biome

### Corrected

The advice to run Roblox in a virtual machine was wrong: Roblox won't start in one.

## 0.5.0

### What was wrong with the Strange Controller and Biome Randomizer

They went off about every 60 seconds instead of every 20 and 35 minutes. Four things together caused it:

| Cause | Fix |
| --- | --- |
| "Did it work?" was answered by the item's number going down. These two are never used up, so the answer was always no. | It now waits for the biome to change in Roblox's own log, for the cutscene, or for the game to say "recharging". |
| A failed try went back in the general queue, which tried again after 15 and 30 seconds. | These jobs get one try. Only `CooldownManager` decides when the next one is. |
| The timers lived in memory and began at zero with every Start, restart and rejoin. | They are kept in `cooldowns.json` with real clock times. |
| A stop or a stall right after the press left no trace of it. | The press is written down before it is made. |

Without proof the wait is 5 minutes, then 10, then 20, up to the full time. One lock covers all items, so two threads can't press
at once, and two different items keep 45 seconds between them. The same kind of leak was fixed for potions: a job that was cut
off no longer drinks the ones it already drank.

### Architecture: before and after

| Part | 0.4.2 | 0.5.0 |
| --- | --- | --- |
| Item timers | in each routine, in memory | `core/cooldowns.py`, one manager, on disk |
| Waiting | looked every 20 to 100 ms whether to go on | sleeps on an event and wakes the moment something changes |
| Screen | whole picture at every look | whole picture only while a step runs, small parts otherwise, fewer looks while Roblox is covered or loading |
| Costs | one number for the whole program | `core/profiler.py`, per part, under Diagnostics |
| Getting unstuck | fixed order: popups, reset, rejoin | `core/health.py`: scan, name the cause, smallest fix, longer waits, circuit breaker |
| Stats | counters | counters, item outcomes, trips, causes and pauses, added up by `core/report.py` |
| Discord | first in, first out, 3 tries | important first, keeps to Discord's limits, 6 tries with growing waits |
| Mouse | two jumps | `input/cursor.py`: one gliding move that ends exactly on the spot |
| Window | a list of 15 jobs and 8 pages | 6 places, search (Ctrl+K), status drawer |
| FouSnipe | not there | `snipe/`: sources, parser, dedup, filter, service |

### New

- **FouSnipe**: finds posted servers with a rare biome, takes you there and brings you back
- **Hourly report** with a drawn picture, milestones, and livelier Discord messages
- **Eco mode**, one switch at the bottom left
- **Health check** page with every cause and fix so far
- *Only during these* for the biome items, next to *Biomes to keep*

### Settings from older versions

They are taken over as they are. A Strange Controller time under 20 minutes or a Biome Randomizer time under 35 counts as 20 and 35.
