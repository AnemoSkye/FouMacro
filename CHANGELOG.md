# Changelog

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
