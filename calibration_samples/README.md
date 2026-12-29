# Pictures of the game

Small PNGs of the game that FouMacro looks for. The easiest way to make them is in the app: **Options > Screen > More pictures**. Those
are kept in `%LOCALAPPDATA%\FouMacro\samples` and win over the ones here.

To add them by hand, put PNGs with these names in this folder. Crop them tightly from a 1920x1080 screenshot at 100% Windows
scale. PNGs here are ignored by git.

| File | What it shows | Without it |
| --- | --- | --- |
| `start_button.png` | Start / Play button on the title screen | Found by its green lettering |
| `disconnect_modal.png` | Roblox's Disconnected message | Disconnects are read from Roblox's log |
| `hud.png` | The side buttons, in the game | "In the game" is read from Roblox's log |
| `auto_roll_off.png` | Auto Roll button while it is **off** | The button is read as text |
| `auto_roll_on.png` | Auto Roll button while it is on | Optional, makes a wrong click less likely |
| `crafting_menu.png` | Buttons under the picked recipe | Read as text |
| `crafting_slot.png` | A recipe in the list | Read as text |
| `crafting_add_button.png` | Add Everything button | Clicked at its usual place |
| `crafting_close.png` | The menu's X | Clicked at its usual place |
| `merchant_prompt.png` | The E prompt beside a merchant | Not checked before talking |
| `merchant_dialog.png` | The dialogue choices | Found by colour |
| `merchant_slot.png` | An item slot in the shop | Read as text |
| `merchant_buy_button.png` | Purchase button | Clicked at its usual place |
| `fishing_cast.png` | Fish button, ready to cast | Found by colour |
| `fishing_bobber.png` | Exit button, line out | Found by colour |
| `fishing_bite.png` | Bite icon lit up | Found by brightness |
| `biome_<name>.png` | A biome's name on screen, e.g. `biome_sand_storm.png` | Biomes are read from Roblox's log |
