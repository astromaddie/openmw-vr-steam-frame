# Saves from the Steam game

OpenMW Frame keeps its own saves, and saves from the original Morrowind come in by themselves. If you've
been playing on a PC:

1. On the PC, quit Morrowind and let Steam finish syncing.
2. On the Frame, start the original Morrowind from your library once, and quit when you're at its menu.
   Steam only brings cloud saves down when that game is installed or started, so do this again whenever
   you've played on the PC.
3. Start OpenMW Frame and open Load. Your character is there as "Steam: Name".

Your Steam saves are only ever read. Playing on in VR and saving makes a VR save, and those stay on the
Frame. "Copy Steam Saves" in VR Settings, under HUD & Menus, turns the copying off.

A copy of Morrowind from GOG or from a disc works the same way: the saves in the `Saves` folder beside the
`Data Files` that the game plays from come in too.

## What carries over

I converted three saves of my own, from early in the game with Tribunal and Bloodmoon, loaded them in this
engine on a PC and compared them with the originals. These are there:

- Where you are, the time and date, health, magicka and fatigue.
- Level, attributes, skills and the progress towards the next ones, and birthsign.
- What you're carrying and wearing, with its condition and charge, and your gold.
- Spells and powers, with the ones from your race and birthsign and the ones you started with.
- Quests with their stage, the journal with its dates, and what people have told you about each topic.
- Factions with rank and reputation, and bounty.
- What's in containers and on people in the places you've been, doors and chests you've unlocked, things
  you've taken, and the dead.
- People's level, behaviour, spells and position. Someone who follows you goes on following you.
- The world map, and the map of the places outdoors that you've explored.

Saving in VR, loading that and going to other places works from there.

## What gets lost

- Spells and potions that are working on you or anyone else when you save. They've stopped after loading.
- Damage to your attributes and skills. You get them back in full.
- The maps of places indoors. They start unexplored.
- Quick keys. They're empty, so set them again.
- When you last used a power that works once a day. You can use it again right away.
- An answer in the topics now and then, when the converter can't work out a name in it. In my saves that
  was 1 in 151. It doesn't change what people say to you.
- Weather that a script has changed, and the time you've played.

What I haven't been able to try, because none of my saves have it: characters late in the game, vampires
and werewolves, diseases, summoned creatures, worn items with a lasting effect, and saves with mods. If something like that is
wrong after loading, go on with the original and please tell me.

The original save stays as it was, so you can always go back to it.

## Saves that don't come in

These stay where they are, and `~/.config/openmw-frame/steam-saves.log` has a line about each:

- Saves made with a plugin that isn't in `~/.config/openmw-frame/openmw.cfg`. That includes Tribunal and
  Bloodmoon if you don't have them. They come in once the plugin is there. The order of the plugins can
  differ.
- Damaged files, files that aren't saves, and saves over 64 MB.

## How the copying works

The launcher runs `steam_saves.py` before the game. It looks in every Steam library for the original, and
beside the `Data Files` in `openmw.cfg`. New and changed saves go through `openmw-essimporter`, each from a
private copy. The newest go first. A save gets 20 seconds and all of them together get 30, so the menu
never waits much longer than that. Whatever isn't done by then is tried again at the next start. A save
that takes too long at three starts is only tried once a day from then on.

A save becomes `saves/Steam_<character>/Steam_<file>.omwsave`, with its date and picture.
`saves/steam_saves.json` lists what has come in:

- The same save comes in once. If you delete the copy it stays deleted.
- A save that has changed in the original's folder replaces its copy, unless the copy has changed too. Then
  it gets a new name.
- A save that couldn't be converted isn't tried again until the importer or your plugins change.
