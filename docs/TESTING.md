# Check it on your own PC

The tests in `tests/` run against a stand-in for the game. They can't notice that a game update moved a button or a stand. This list can.
Each check takes a few minutes. Do them in this order: a later one builds on an earlier one.

## Before you begin

1. Windows scale 100%, Roblox full screen (F11), in your own private server.
2. **Troubleshooting > Health check**: every line should have a green check mark.
3. **Troubleshooting > Health check > Record what it does**: on. FouMacro then keeps a small picture about three times a second of every step, in
   `%LOCALAPPDATA%\FouMacro\recording`. The name of each picture says the time and the step. They stay on your PC and only show Roblox. The oldest are
   thrown away after about five minutes, so copy the folder right after something went wrong.
4. Turn on **only the task you are checking**, under **Tasks**. **Turn everything off** at the bottom of the list helps.

## The checks

| Task | Do this | It works if | If not, keep these pictures |
| --- | --- | --- | --- |
| Stay in the game | Set it to 1 minute, press F1, wait 2 minutes | The character jumps | none needed |
| **Strange Controller** | Turn on *Change the biome*, switch the Biome Randomizer off on that page, press *Forget the waits*, F1 | *Item timers* on Home says "Used, again in 20 min" and *Just now* says what it rolled | the inventory with the search filled in; the item picked with its Use button; one second after Use |
| **Biome Randomizer** | The same with the Strange Controller off | "Used, again in 35 min" | the same three |
| **Both together** | Both on, *Forget the waits*, F1 | The Controller goes first, the Randomizer about a minute later | the log |
| **Fishing** | F1, watch the first 5 minutes | It resets, looks from above, walks to the water and casts | the first and last picture of each walk |
| **Fishing and selling** | *Sell after a number of fish* at 5 | It walks to Flarg, sells, and is back at the water without going near Jake's shop | first and last picture of both walks; Flarg's window |
| **Memory Match** | F1 | It stops at the stand, the cards open, and it plays | the last three pictures of the walk; the first picture with the cards |
| Crafting | Pick one cheap item | It opens the cauldron and presses Craft or Auto | the cauldron's window |
| Merchants | Wait for one, *Go there and buy* on, one cheap item on the list | A Discord message, then the item is bought | the chat with the merchant's line; the shop |
| Quest Board | F1 | Finished quests are claimed, your kinds are accepted | the board |
| Fischl's daily shop | F1 once a day | Cards are bought with Coins and nothing asks for Robux | the shop |
| Chalice boost, Potions, Pick a biome | Give it a biome that is common | It offers, drinks or uses what you chose | the window it had open |
| Keep my aura on | Wear another aura, then roll | Your aura is back after about 90 seconds | Aura Storage with the search filled in |
| Rejoin | **Settings > Private server > Test it now** | You're back in your server | the title screen |
| Discord | **Reports > Discord messages > Send a test**, then a run of 10 minutes | One card that changes, and one message with small updates | a screenshot of the channel |

## When you ask for help

Right after it went wrong: **Troubleshooting > Health check > Make the help file**. That saves one zip of at most 9 MB with:

- `pictures/`: the moments around whatever got stuck, and then the newest ones
- `log.txt`: what FouMacro did
- `about.txt`: version, screen, VIP or not, which tasks are on, and what went wrong
- `settings.json`: your settings

Your webhook, server link, Discord ID and Windows user name are left out. The pictures can show player names and chat, so send it to someone you trust
rather than posting it in public.

Never send your `config.json`: your webhook and server link are in there.
