"""What the tip bar says when nothing is being pointed at, for each page or tab. Short, and each one is worth knowing."""

GENERAL = [
    "Point at any setting and its explanation shows up here.",
    "Looking for a setting? Press Ctrl+K and type a word of it.",
    "F2 stops right away and F3 continues. F4 terminates: it ends the run and clears the waiting jobs.",
    "The Status button at the top opens a side panel with the next jobs and item timers.",
]
JOBS = [
    "You can turn on several jobs. FouMacro does them one at a time, the most urgent one first.",
    "Try a new job on its own first. Once it runs well, turn on the next one.",
]
PAGES = {
    "overview": [
        "First time here? Turn on Practice mode under Profiles, General. You'll see every step without a key being pressed.",
        "Need your PC for a moment? F2 stops and F3 continues.",
        "Fishing, crafting and shopping need Roblox in front. Biomes and messages also work with Roblox in the background.",
    ],
    "farm": JOBS,
    "farm/fishing": [
        "Ending up in the wrong spot? Nine times out of ten it's the VIP setting.",
        "Fishing goes well with every other job except Eden. It simply fills the time in between.",
    ],
    "farm/sc_br": ["Your rare biomes are safe: pick them under Biomes to keep, and no item is used while one is active.", *JOBS],
    "farm/aura": ["Lost your favourite aura to a new roll? This puts it back for you.", *JOBS],
    "farm/merchants": ["Your chat has to be open for FouMacro to notice a merchant in it.", *JOBS],
    "reports/hour": ["The picture is drawn on your PC. The triangles above the strip show when an item changed the biome."],
    "reports/stats": ["All of this is counted on your PC. Nobody else can see it."],
    "reports/discord": [
        "Keep your webhook to yourself. Anyone who has it can post in your channel.",
        "Is your channel getting too busy? Choose Rare biomes only.",
    ],
    "profiles/setups": ["Friends can use your settings without seeing your webhook or server link."],
    "profiles/server": [
        "Do the test once. It takes a minute, and you'll know it works before you leave it on overnight.",
        "Is your browser asking whether to open Roblox? Tick Always allow, or every rejoin will wait for your answer.",
        "Anyone with this link can join your server, so only share it with friends.",
    ],
    "diagnostics/health": ["Something keeps going wrong? Turn on Record what it does under Profiles, General, and look at the pictures afterwards."],
    "diagnostics/performance": [
        "Minimise this window while you're away. FouMacro keeps working and stops drawing.",
        "Is your chat very busy? Turning off Watch the chat under Farming, Merchants saves the most.",
    ],
    "diagnostics/screen": [
        "Windows has to be at 100% scale. At any other scale, every button is somewhere else.",
        "Draw the box close around the button. The arrow keys move it one pixel at a time.",
    ],
    "diagnostics/log": ["Asking someone for help? Save the log as a file and send it. Your webhook and server link are left out."],
}


def for_page(route: str) -> list[str]:
    """The tab's own tips, else its page's, and then the general ones."""
    return (PAGES.get(route) or PAGES.get(route.partition("/")[0], [])) + GENERAL
