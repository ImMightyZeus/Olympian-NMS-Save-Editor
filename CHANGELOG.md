# Changelog

## 0.11.0 — 2026-12-06 — freighter, Xbox / Game Pass, journey and settlements like the game

### Freighter (new section)
- **Card:** its inventories first (technology and cargo, with open cells and expand to the max), then name (rename),
  kind, captain, location, seed and the rooms of the freighter base.
- **Squadron:** each pilot's "Pilot information" as the game shows it (two skills, a virtue and a quirk with their
  grade, confirmed kills and a note about the ship). The game builds it from the pilot's seed and rank; checked in
  game. **Move** (swap places), **copy** and **dismiss** pilots, staged with preview.
- **Ship storage:** stored ships with their screen values (damage, shield, hyperdrive, manoeuvrability). **Store a
  ship** (first free place, technology kept, cargo lost as in the game or moved to another active ship; the next
  active ship becomes primary) and **take it out** (the next stored ships move up one place).
- **Frigates:** stats as bars, traits with the game's names and colours, and a ring with the share of successful
  events (green ≥ 80 %, orange 50–79 %, red < 50 %).
- **Staff:** each specialist's missions listed like the Missions view (the game's names, the step saved, missions
  that share a title grouped).
- **Refiners:** what each refiner holds, idle / working / done, and when it last finished (checked in game).
- **Stellar extractor:** what it holds in each slot (what it produces depends on the system).
- **Expeditions:** each event as ✔ / ✖ / pending, with a note when it asked for your intervention.

- **Card in two columns:** on the left the freighter, its stats, its storage rooms (shown as the game's storage
  containers with their number, with the name you gave each one or "Storage 0…9", each opening its container in
  Inventories) and the rooms of the freighter base; on the right its technology and cargo grids, the same windows,
  with the same tools, as in Inventories.
- **Frigates:** the specialty is shown as its icon; **rename** a frigate (empty = the game's name).
- **Expeditions** in three columns; each frigate shows its specialty icon, number and class.
- **Staff:** each specialist with the marker the game shows when they have a mission for you.
- **Stellar extractor:** an estimate of what it gathered since the last save (about 15.9 per hour, from the game's
  data; not confirmed in game yet).

- **Freighter stats** like the game's freighter screen: hyperdrive range, warp efficiency, storage space and fleet
  coordination, worked out with the game's own rules (checked against seven in-game screenshots).
- **Squadron:** bring in a pilot from another save (another slot, an imported save or an Xbox slot), copied exactly
  as the game stored it.

### Xbox / Game Pass
- A save going to another account ("To Xbox…", or "To Steam…" from an imported save) loses every base except
  the freighter and the corvettes, and the original owner's settlements.
- **The receiving account becomes the owner** of what the save keeps (freighter, corvettes; on your own transfers,
  every base and settlement), read from that account's own saves on the PC; it also goes first in the save's
  identities. Discoveries stay in the name of whoever made them. With no save of that account on the PC, nothing
  changes and the preview says so. Not tested in game yet.
- The slot switcher at the top also lists the other slots of the same Xbox account.
- **Copy or move a ship between Game Pass saves** (other slots of the same Xbox account), as between Steam saves:
  each slot is written back into the Game Pass folder (whole-folder backup first, read back).
- **"To Steam…" on an Xbox save** also makes a folder for another PC (a Game Pass-only PC has no Steam folder):
  on the Steam PC it is imported in Olympian and written with "To Steam…" from its card (bases of the original
  owner removed, as for any save that changes account).
- Open and edit the player's own Game Pass saves directly from Start (working copy, whole-folder backup before
  every write, read back, refused if the game saved that slot meanwhile; refreshed when the game saved).
- Start asks which platform first when both are on the PC.
- **Back up** an account's whole save folder, **copy** one slot over another and **restore** a slot from a backup
  (backup first, never with the game open, read back; only slots the game already created).

- **Delete** an Xbox slot (whole-folder backup first; the slot is marked deleted in the index, as the game's
  format does, so the cloud removes it too) and restore it from Start.
- **Export** a save (an Xbox slot or an imported save) to a free Steam slot, with its manifest. Loading it in game
  is not tested yet.
- The check that the game is open also covers the Game Pass build.
- **Steam → Xbox:** write a Steam slot (as saved on disk) into a free Xbox / Game Pass slot, creating the slot the
  way the Xbox save system does (new random folders, marked as created so the cloud uploads it). Whole-folder
  backup first. Checked in game (a Steam save loaded on a friend's Game Pass account).
- **Steam → Xbox on another PC:** the same button packs a Steam slot into a folder with the steps; on the PC with
  the Xbox / Game Pass game it is imported and written into a free slot with "To Xbox…" from its card.

### Inventories
- **Select all** and **Delete selected** in every inventory window; each one acts only on its own window (the
  general delete button at the top is gone).
- Storage containers show their 50 cells, without the closed sixth row the game never opens.
- The ✎ rename pencil looks the same everywhere (no background).
- **Auto-sort only offers technology a supercharged cell improves**: no cloaking device, gravitino coil, terrain
  manipulator, survey device, combat scope, forcefield, analysis visor, translators or other technology with no stat
  to raise (they are still placed by the auto-sort).
- **Copy the technology of one multi-tool into another.** Each tool keeps its own core technology (Mining Beam, the sentinel tools' Hijacked Laser, the Atlantid Runic Lens, damaged-slot parts); the rest replaces the same kind in the target.
- Install lists only offer what each grid can hold: on ships, what that kind of ship takes (standard, sentinel interceptor, living), the same rule as copying modules; in the exosuit, freighter and multi-tool grids, their own technology and never the core technology the equipment comes with; never the parts the game puts on damaged slots.
- Supercharged cells are marked in every technology grid (exosuit, freighter, multi-tools), not only in Ships, with a golden ring that stays visible next to the adjacency frames.
- **Technology grids like the game's** in every inventory: a coloured frame around each group that gets the
  adjacency bonus, the class badge of each upgrade and the charge only on technology that is charged.
- **Corvette storage** takes only building and customisation parts (dragging, both move buttons and adding).
- **Treasures and other seeded products** (fossils, samples, salvage…): their real name, rarity, value, age and
  description in the tooltip, generated from the seed the way the game does (checked in game).
- **Exosuit, freighter and multi-tool grids:** auto-sort technology (choose up to two technologies to favour),
  repair everything, recharge everything, open closed cells and expand to the largest size the game allows.
- **Dragging several selected items** drops them where you let go, keeping their shape; the preview says when they
  do not fit there.

### Ships
- Auto-sort shows the real name of a weapon that has only an upgrade installed (not its raw id).
- **Damage potential** now matches the game for corvettes too: weapon damage, fire rate, shots and heat get no
  adjacency bonus (range does). Corvette manoeuvrability is still hidden.
- **Fix technology** is now a ⚠ button beside auto-sort; its tooltip lists what each unsupported technology becomes.
- **Auto-sort, your priorities:** the four stats are tiles you click to pick (up to two; with two picked, clicking
  another swaps it for the last one picked). With two picks and 3 or more supercharged slots, a slider (25–75 %)
  shares the supercharged slots between them; then both come first for adjacency, and lastly everything else.
  With fewer supercharged slots they are shared out automatically. A stat with fewer modules than its share gives
  the rest to the other one, and the result says so.
- **Auto-sort in every grid:** the exosuit, freighter and multi-tool get the same tiles and supercharged split as
  ships.
- **Auto-sort, tidier families:** modules of a family no longer stay in a row when a block fits (for example four
  shields in a line become a 2×2 block plus one); this also applies to the exosuit, freighter and multi-tool.

### Summary
- **Journey like the game:** each medal with the game's icon inside a ring of 10 stars, the level's name in gold,
  the total, and either "Highest Medal Achieved" or the next goal ("3,993.5/4,500 minutes survived on extreme worlds").
- **Reputation:** every faction of the journey page, now also the Arena League and the Autophage, with the title
  you hold shown (e.g. "Trade Lord"); details stay in the tooltip.

### Settlements
- **Each lot's building and its name, worked out like the game.** The save keeps neither: the game lays the
  settlement out from its seed and one of its layouts, and picks each name from the building's own seed. Olympian
  does the same, so lot tooltips, the advisor plan and "Ready to collect" show the game's full names and "type not
  identified yet" goes away. The layout is pinned by the lot the game offers next and by any lot you taught; until
  then (some autophage settlements) the lots the layouts disagree on stay as before. Checked against six names seen
  in game; names of class A and S buildings ("upgraded" names) match every case seen so far but were not read in the
  game's code.
- The advisor plan uses each building's full name from the game; ✎ only next to a lot still unnamed.
- **Pending decision:** the request with its options and what each one does (stats, possible traits, rewards), and
  which one helps the settlement's weak stats most. When the save keeps only the type of decision, every request of
  that type is listed.
- **Exact building names:** when you tell Olympian a lot's building, you can also pick its name in the game (the game
  chooses one of several names and the save does not keep which).
- **Ready to collect:** upgrades and building stages whose timer has run out, across all settlements, and what
  finishes next.
- **Tell Olympian a lot's building** (click the lot) so it can work out when its timers end.
- **Advisor with a plan:** debt first, then happiness and security, from the game's own building data.

### Missions
- The stage label reads "At stage N", with a plainer explanation: it is where the save left the mission, not a
  percentage.

### Other
- **Import a save in two clicks:** "Find saves" opens the system's window to choose the .zip; the button becomes
  "Import save" and imports it (a choice only when it holds several saves). Pasting a path still works.
- **Choose folder…** next to the export fields, the folders for another PC and the save folder (the system's own
  window: Windows, macOS; Linux with zenity or kdialog).
- Russian: the project's standard texts (stance on mods, acknowledgements, AI disclosure) in README.ru and About.

## 0.10.0 — 2026-11-27 — exact values, auto-sort, imported saves, Russian, Linux/macOS

### Values like the game
- **Exact value of each procedural upgrade** in its tooltip (instead of the possible range), rounded and shown the
  way the game does (supercharged, no adjacency): ships, exosuit, freighter, multi-tools and exocraft.
- **Real ship values:** Damage Potential, Shield Strength, Hyperdrive Range and Manoeuvrability as on the game's
  ship screen (base + modules + upgrades + adjacency + supercharged + class). Each value has a tooltip with what its
  upgrades add. Corvettes show shield and hyperdrive (both match the game); their damage and manoeuvrability are
  left out until they match too.
- Stat names come from the game's own language tables (English, Spanish, Russian).

### Ships
- **Auto-sort technology** (⇅ beside "Supercharged cells"): choose one or two priorities for the supercharged cells
  (damage, hyperdrive, shield, pulse engine); the rest is placed for adjacency. Table before → after, preview of the
  moves. With "damage" it recommends the weapon that gains the most. Also for corvettes, of any class.
- **Cargo "Sort by…"** (⇅ beside the cargo grid): whatever recharges the installed shield goes first (explained the
  first time).
- **Copy modules from another ship** now brings only technology the destination type accepts: sentinel and living
  ship technology becomes its equivalent (Sentinel Cannon → Photon Cannon…) or stays out when the ship already has it
  or there is none. The preview lists both.
- **Fix technology:** a ship that already holds technology its type does not accept (for example after copying
  modules from a sentinel with an earlier version) shows a warning and a button that corrects it the same way.
- **Delete selected** (click items of the open ship to select them), with the preview as confirmation.
- **Corvettes:** rename, repair, recharge, enable cells, **expand to the S maximum** (cargo 120, technology 60 once
  its 4 supercharged cells are there, identical to what the game does), auto-sort, and **delete as the game does**
  (the corvette, its inventory and its build base go; the editor index is left as the game leaves it).
- The bonus table and the class-bonus box were removed from the ship card (the compact class bonus stays in the list).

### Inventories
- **"📥 Move here all"** (right-click an item): every stack with exactly that ID (procedural ones with their seed)
  comes from all other inventories, within the game's stack limits.
- **Expand all / Collapse all** beside the search box.
- **Delete selected:** the selected items of one or several inventories in one change; core and corvette technology
  stay. Items in technology grids can be selected too.
- **Drag several items:** dragging one of several selected items moves them all to the other inventory.

### Settlements
- Class shown as a game-style shield (C green … S); the class a building will have while it is built.
- **Green check when the upgrade or construction timer has finished** (start time + the game's building time);
  the gear moves to the bottom-right corner at double size; half-built lots show as "under construction" or "next
  stage ready".

### Summary, Travel and look
- Reputation as banners (rank and the three medals); **medals and milestones** from the game's journey tables
  (read only); pending changes and history in their own full-width box; rename pencil in the header.
- Travel: portal glyphs with the game's icons; **✔ on galaxies you have visited** (deduced from discoveries,
  portals, teleporters and bases).
- Game-style tooltips everywhere (mouse and keyboard) and a look closer to the game; "I live alone" is more visible.
- **Undo / redo** per pending change (buttons and Ctrl+Z / Ctrl+Y).

### Imported saves
- Their own space for saves of other players (Steam folder or .zip, Xbox/Game Pass `wgs` folder), apart from
  yours; open, view only or allow changes, export in Steam format with install instructions, and **write back to
  Xbox / Game Pass** for its owner (backup of the `wgs` folder first, refused if the game saved that slot since).

### Platforms and languages
- **Russian** interface and game content; README and FAQ in Russian.
- **Linux** (Steam/Proton, Flatpak, Steam Deck) and **macOS** save folders, settings and launchers
  (`run_olympian_nmsse.sh`, `.command`). Not yet tested on a real machine with the game.
- `tools/gamedata_check.bat`: checks the game data tools (.NET, MBINCompiler, HGPAKtool, Pillow) against their latest
  releases, optionally downloads what is missing (MBINCompiler verified by SHA-256), and times a full rebuild of the
  game data and icons in a temporary folder. Nothing in the game or in `olympian/data` is changed.
- `tools/build_gamedata.py` reports the time of each step and also reads shield recharge items, journey/medal
  tables, building times and the roll tables used for exact values.

### Fixes
- Techstats no longer needs `numpy` (the first preview failed on Windows).
- "State when loaded" showed untranslated states (aboard the fleet, Nexus, vehicle).

## 0.9.0 — 2026-11-20 — protection, backups, ships overhaul, richer summary, settlement lots

### Safety
- **Protection (optional):** PIN + time-based code (TOTP, RFC 6238) from any authenticator app, asked when the app
  opens and again before destructive actions (delete a save or a ship, copy or restore over an occupied slot, move
  a ship to another save, purge backups). Offline; the PIN is kept only as a PBKDF2 verifier, the secret is
  encrypted with a key derived from the PIN; eight one-time recovery codes; 30-second pause after five wrong
  attempts. Offered the first time the app opens, saying which features stay disabled without it; Settings can
  turn it on or off at any time.
- **"I live alone"** (Settings, with confirmation): deleting a save and copying over an occupied slot work without
  PIN or code. Without protection or this option, both stay disabled. The backup first, the preview and the
  closed-game check always apply.
- **Manual save first:** every slot has an autosave and a manual save (written when leaving the ship or at a save
  point). The views show the manual save and every edit goes to it; the autosave is edited too only when it holds
  the same data, otherwise it is left as it was and the preview says so. Cell order no longer counts as a
  difference. Applies to Inventories, Ships and Settlements.

### Start and backups
- **Delete a save** (both files of the slot; a full backup first; `accountdata.hg` never touched).
- Disk space used by backups and **purge**, which always keeps the newest 10 automatic backups and never touches
  restore points made by hand.
- Optional **extra backup folder** outside the save folder; every backup and restore point is also copied there,
  and Start lists the copies that only exist there (they can be restored too).
- **Top bar:** a button with the game's base computer icon goes back to Start, asking about pending changes first.

### Summary
- The save card lists its details with icons (the game's own where it has them): location, state, ships, play
  time, race chosen at the Appearance Modifier, units, nanites, quicksilver and reputation (races, guilds,
  outlaws, Autophage).
- A "Ships and gear" row: primary ship, freighter, primary exocraft, corvettes and the multi-tool in hand; ships,
  freighter and exocraft open their view.

### Ships
- **One header** for the open ship: emblem, name, type and class, a pencil to rename and the actions as icons with
  tooltips (repair, enable cells, recharge, expand), greyed out when they do not apply.
- **Repair** one module (right-click, also in exosuit, freighter and multi-tool grids) or all of them, setting what
  the game's own repair sets (no damage, fully installed) and nothing else. **Damaged cells** of salvaged or
  crashed ships are repaired as in the game: the damaged component goes away and the cell is left free. Damaged
  technology is marked with a red frame and "!"; damaged cells are no longer drawn as supercharged.
- **Enable closed cells** is a separate action. **Expand** grows cargo to the class maximum, and technology to 60
  cells when the ship already has its 4 supercharged cells (they stay where the game put them).
- **Charge** of each technology in its cell (percentage and bar); partly charged ones are marked and named, and the
  recharge preview lists every cell it fills.
- **Adjacency:** technologies of the same family that touch are framed in one colour, as in the game; two
  different groups that touch never share a colour. On a supercharged cell both the frame and the gold ring show.
  Warp drive modules (cadmium, emerald, indium) are not linked to the hyperdrive, as in the game.
- **Technology tooltips:** subtitle, class, the game's description and, for upgrades, the stats they can improve
  with the game's range (the exact value of each module is not stored in the save).
- **Copy or move a ship to other saves** (pick the destination, then Copy or Move), with everything in its
  inventories, into the first free ship slot of each destination; byte for byte and verified, with a backup first.
  Corvettes and ships with a custom look kept apart are not copied; the primary ship cannot be moved.
- **Seed:** copy the seed of another ship of the same model; **seed history** per ship (original first, in
  `%APPDATA%\OlympianNMS\seeds.json`): one click goes back to any of them, ◀ ▶ rotate between them.
- Corvette technology cannot be uninstalled (it comes from its parts). Right-click on ship cells works like in
  Inventories.

### Inventories
- "Move here all the…" also into the freighter and exocraft.

### Layout
- Ship and inventory grids are proportional: cells grow and shrink with the window. The technology text sits under
  its grid and the cargo grid carries its own cell count; settlement lots fill their column.

### Settlements
- A grid of the 48 lots: buildings with their class, a gold cog on upgrades in progress, a green check on upgrades
  whose timer ran out and wait to be completed in the game, new buildings under construction with their start
  time, "not activated yet" for lots the game has not granted. States deduced from real saves.
- The type of each lot is learned when the game names it in its next upgrade, also reading the older copies in
  backups and restore points once (kept in `%APPDATA%\OlympianNMS\lots.json`). Read only.

### Missions
- Missions that share a title are grouped; the stage the save keeps is shown as "saved stage N", since a finished
  mission can stay at any stage. Settlement routes count as finished only with the game's mark.

### Languages and game data
- The game's sentences (advisor, judgements, objectives) follow the interface language; names of items,
  buildings, perks and missions keep following the game-terms language.
- Game data regenerated with technology subtitles, descriptions and upgrade ranges.

### Package and docs
- Credits, AI disclosure and "What Olympian NMS Save Editor does and doesn't do" follow the MightyZeus standard 1.3
  (README in English and Spanish, Settings → About, source header). README lists the other MightyZeus projects for
  No Man's Sky.
- The zip's folder carries the version in its name. README: what's new, what Olympian does and does not do, how
  to update; FAQ: sync conflicts, protection, recovery, updating.

## 0.8.0 — first public release
- The program is now `olympian` everywhere (it started as "Zeus"). Folders and files use English names:
  `_OlympianBackups`, `_OlympianRestorePoints`, `history.json`, `%APPDATA%\OlympianNMS`. Folders and settings of
  earlier versions (`_ZeusRespaldos`, `_ZeusPuntos`, `historial.json`, `%APPDATA%\ZeusNMS`) are migrated
  automatically; no backup is lost.
- README, FAQ (English and Spanish), screenshots, GPL-3.0 license.

## 0.7.0 — settlements, exocraft, technology grids, JSON expert mode
- **Settlements**: only the player's own (by owner ID). Rename, remove existing perks, dismiss the pending
  decision. Stats and constructions are never edited. Production is shown, not collected (the save keeps no
  accumulated amount).
- **Advisor** from the game's settlement data: debt with the game's own message and tip, stats at a poor level by
  the game's thresholds and which perks cause them, negative perks, pending decision, construction in progress.
  Settlement mission routes (A Trace of Metal, The Harmonic Seal…) with the player's progress.
- **Inventories**: exocraft cargo; technology of the exosuit, freighter and every multi-tool (install,
  uninstall, move). The multi-tool in hand is written to both of its copies in the save. Core technology cannot
  be removed, as in the game.
- Upgrade modules use their template technology's icon, as the game does (corvette modules included).
- **JSON viewer expert mode**: change one text / number / yes-no value, same type, one file, verified.

## 0.6.x — missions
- Every mission with its in-game name, group and state; reset (with the rest of its series), delete, change stage
  (experimental). Resetting the active mission switches the game to a neutral one first.
- "What to do now / next" from the game's own objective texts.
- 0.6.3: application icon, desktop shortcut created by the launcher.

## 0.5.0 — JSON viewer
- The whole save as a tree with readable key names, item names, search, notes, dependencies and export.

## 0.4.x — game data and inventories
- Game data read from the player's own game files: item names, icons, rechargeable technology, stack limits.
- Unified inventories view: drag between inventories, merge stacks, sort by name / rarity / value, "move here all
  the…", search with totals, rename containers, split / fill / duplicate / delete stacks, add items with the
  game's rules (ship technology included). Stored upgrade modules with binary IDs are decoded.

## 0.1 – 0.3 — foundation and ships
- Safe read/write of the PC save format, automatic backups, restore into any slot, copy slots, editing session
  with pending changes and Save, galaxy travel, ship order and primary ship, interface and game-term languages.
- Ship options: rename, repair, recharge, expand cargo, seed, copy modules, duplicate, delete; supercharged slots
  map; base stats. Corvettes and living ships protected.
