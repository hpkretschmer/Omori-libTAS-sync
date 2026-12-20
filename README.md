# libTAS for OMORI

Makes OMORI deterministic when TASing it with [libTAS](https://github.com/clementgallet/libTAS) on Linux, so that movies don't desync, without changing the game's files: libTAS injects one script, `libtas_web.js`, into the game when it starts it. No mods are needed.

The script knows nothing about OMORI or RPG Maker. It should also work for other games running on NW.js, such as other RPG Maker MV and MZ games. [games/](games/README.md) describes how to set up other RPG Maker games, with one file per game tested so far.

## What the script does

Outside of libTAS, nothing. Under libTAS, it changes how the game sees its surroundings (time, inputs, loading), not the game's logic:

- **Frames are signaled to libTAS.** The browser presents images on its own schedule, sometimes without a new frame from the game, so libTAS can't tell game frames apart by itself. The script tells libTAS when the game starts an animation frame (`requestAnimationFrame`), and changes an invisible pixel every frame, so that each frame is presented.
- **Time advances exactly one frame duration per frame.** The game decides from the elapsed time how many logic steps to run each frame. The page's clock (`performance.now()`, `Date.now()` and the time of animation frames) advances by exactly one frame duration per frame, at the framerate set in libTAS, like on a perfectly steady screen. At 60 fps, the game runs one logic step per frame; at 120 fps, one step every other frame, at normal speed.
- **Inputs apply on the frame they are entered.** The browser delivers keyboard and mouse events at an undefined time, so an input could reach the game one frame late, or a one-frame press could get lost, depending on timing (e.g. when frame advancing). The script ignores these events, and gets the inputs of each frame from libTAS instead.
- **Fast-forward is fast.** When libTAS fast-forwards with rendering skipped, the game doesn't draw on screen, and its frames run right after each other instead of at the browser's own frame rate. What the game computes is the same as when playing normally.
- **Frames without drawing are non-draw frames.** Frames in which the game doesn't draw on screen are non-draw frames in libTAS (red in the input editor), the same with and without fast-forward.
- **Videos end on the same frame every run.** For the game, a playing video advances by one frame duration per frame, and its end is reported on that frame, also when fast-forwarding. The picture and sound still come from the browser. A video also counts as loading until it has data. This needs the libTAS fork from commit [b33b5528](https://github.com/hpkretschmer/libTAS/commit/b33b5528) or later.
- **Loading takes no frames.** Loading files takes a different time every run. While images, data files or audio are loading (also the files that mod loaders such as OneLoader read through Node.js), the script holds back the game's animation frames, as if loading was instant.

## Requirements

See [SETUP.md](SETUP.md) for the complete setup. In short:

- OMORI (tested with 1.0.0 and 1.0.6) running on Linux with the Linux build of NW.js 0.29.0, with the Steam integration stubbed. OMORI only ships for Windows, so this needs some setup.
- libTAS with support for page frames and case-insensitive file names. This is currently on the [`nwjs-support` branch](https://github.com/hpkretschmer/libTAS/tree/nwjs-support) of a libTAS fork, not in upstream libTAS.

## Installation

In libTAS (File → Executable Options), set the environment variables `LIBTAS_PAGE_FRAMES` = `1`, `LIBTAS_CASE_INSENSITIVE` = `1` and `LIBTAS_CHROMIUM_ARGS` = `--single-process --in-process-gpu --no-sandbox --no-zygote --disable-gpu`, and give NW.js only the game folder and the Steam key as arguments: `/path/to/omori --6bdb2e585882fbd48826ef9cffd4c511`. libTAS adds the Chromium options of `LIBTAS_CHROMIUM_ARGS` to the game's manifest. This needs the libTAS fork from commit [41b6eec2](https://github.com/hpkretschmer/libTAS/commit/41b6eec2) or later, which also makes the game exit properly after Stop. Nothing has to be added to the game.

OMORI 1.0.6 and later decrypt their plugins with the Steam key, and take all the arguments as the key: with any other argument (e.g. Chromium options from an earlier version of this guide), they show a black screen. They also need the current Steam stub (`linux/greenworks.js`), which reports Steam as available, and the normal NW.js build, not the SDK.

The script is part of the libTAS fork ([`src/library/web/libtas_web.js`](https://github.com/hpkretschmer/libTAS/blob/nwjs-support/src/library/web/libtas_web.js)), which builds it into `libtas.so`. With `LIBTAS_PAGE_FRAMES=1`, libTAS gives NW.js the game's `package.json` with `"inject_js_start"` added, so that NW.js runs the script before any script of the game. The game's files stay unchanged.

If you added the script to `index.html` with an earlier version of this guide, remove that line and `www/libtas_web.js`: the old script would run a second time.

Earlier versions of the script, for loading it from `index.html`, are in the [releases](https://github.com/hpkretschmer/Omori-libTAS-sync/releases) and the git history of this repository.

## TAS display mod

[`mods/tasdisplay`](mods/tasdisplay) is a OneLoader mod that shows information for TASing on top of the game, in boxes with a monospace font. It has six components, which the digit keys show and hide:

| Key | Component | Place |
|---|---|---|
| 1 | general information | top left |
| 2 | RNG tracer | top right |
| 3 | timers | top left, below the general information |
| 4 | changes of switches and variables | bottom left |
| 5 | battle forecast | bottom left, above the changes |
| 6 | see-through fades | top left, below the timers |

**0** shows or hides all of them. After a key, the keys are shown for 3 seconds, with the shown components in brackets. The keys are inputs of the game, so they are recorded in the movie, and loading a savestate also restores which components are shown. The game does not use the digit keys, except to type a name. The environment variable `TAS_DISPLAY` sets the components that are shown at first, e.g. `TAS_DISPLAY=info,rng` (default: all; names `info`, `rng`, `timers`, `changes`, `battle`, `fades`).

The boxes stay clear of the on-screen display of libTAS: the frame counter and the menu bar at the top left, RAM watches at the top right, the inputs at the bottom left and the messages at the bottom right (80 pixels of the window at the top, 50 at the bottom).

To install it, zip the files of the folder (`mod.json` and the `.js` files) into `www/mods/tasdisplay.zip`, and enable "TAS Display" in OneLoader's mod list (the change applies when the game restarts). It replaces the separate RNG tracer, timer display, battle forecast and change tracker mods of earlier versions of this repository, and shows what the Temporary Variable Displayer mod shows, so those should be disabled. It does not change the random numbers or anything in the game (except the RNG tracer's Shift+G; the see-through fades only change how fades are drawn), so movies sync with and without it.

### General information (key 1)

```
map 151 -- JUNKYARD (X)
pos 12,13  real 12.00,13.00  down  dash moving
click 8,44  dest 8,44
control yes
front ev 12 action  here ev 4 touch
#1001 8  #1002 16  #1003 3  S1607 off
Scene_Map  lag 2 here, 6 total
```

The map's id, its name in the editor and the name that the game shows; the tile of the player, its exact position (between tiles while it moves), direction and state; the last tile clicked with the mouse and the destination that the player walks to; whether the player has control (can move and interact; `Game_Player.canMove` with the game's plugins, an active map scene, no transfer), and if not why (`control no (event 12 running, message)`; also `move route`, `character tag`, `movement stopped`, `transfer`, `scene not active`); the events in front of and under the player, with their trigger; the temporary variables 1001 to 1003 and switch 1607 (as the Temporary Variable Displayer mod); the scene, and the lag: frames of libTAS in which the scene did not update (e.g. while a new scene prepares), in this scene and in total. Frames that libTAS holds back while the game loads files are not frames at all, so they are not lag. In battles, the troop and the turn are shown instead of the map lines. With the environment variable `INFO_LOG` set to a file, each change of the control line is written there with the libTAS frame (`frame 5935 control yes`).

### RNG tracer (key 2)

For planning RNG manipulation. All randomness of OMORI comes from `Math.random`, which the libTAS fork seeds with the initial time of the movie (see below). It shows on the right of the screen how many times the game called it in the current frame, the total since boot, and for each source of calls the number of calls, the values they got (the first 6) and the source, e.g. `2 [0.4721 0.0913] text ev 34,2,7 Game_System.getMessageSound`. Sources are:

| Source | Meaning |
|---|---|
| `ev 12,1,23` | map event 12, page 1, line 23 |
| `CE 104,7` | common event 104, line 7 |
| `ev 3,1,5 > CE 104,7` | common event 104, called at line 5 of event 3, page 1 |
| `troop 5,2,3` | battle event of troop 5, page 2, line 3 |
| `text ev 34,2,7` | the message added at `ev 34,2,7`, e.g. its letter sounds |
| `ev 4 move` | autonomous movement of event 4, e.g. random movement |
| `ev 13 route 7` | command 7 of a move route of event 13 (also `player`, `follower N`) |

Each source is followed by the function that called `Math.random`, e.g. `Game_System.getMessageSound`. The same total at the same point means the same random numbers from there on.

With the environment variable `RNG_TRACE_LOG` set to a file path, each frame with calls is also written to that file, with the index, value and source of each call.

#### Predicting the random numbers

The libTAS fork (from commit [2f35cd90](https://github.com/hpkretschmer/libTAS/commit/2f35cd90)) gives NW.js games the V8 flag `--random-seed=<initial time>` (in the `js-flags` of the manifest that it gives NW.js, together with the injected script). Otherwise V8 would seed `Math.random` from `/dev/urandom`, through a generator that it also uses for other things (e.g. identity hashes of objects), so the random numbers would depend on the timing of the game's threads. With the flag, they only depend on the initial time in the movie settings (1 by default), and the value of each call follows from its index (the total of the RNG tracer).

`Math.random` of NW.js 0.29 (V8 6.5, `Runtime_GenerateRandomNumbers` in `src/runtime/runtime-maths.cc`) is xorshift128+ from the state `(seed, seed)`: each value is the low 52 bits of `state0 + state1`, divided by 2^52, so the values are multiples of 2^-52 from 0 to 1 - 2^-52. V8 keeps a cache of 64 doubles: it generates 62 values into it and returns them from the end, so each block of 62 values comes in reverse order, and the last 2 entries hold `state0` and `state1` as doubles. Storing a double replaces any NaN by the canonical NaN (`FixedDoubleArray::set`), so a state whose bits are a NaN becomes `0x7FF8000000000000` after its block, and the sequence continues from there (about once every 1000 blocks).

[`tools/rngtool.py`](tools/rngtool.py) computes the values without calling `Math.random`:

- `rngtool.py search --seed 1 --from 2481 --where "v < 0.01"`: the next indices whose value matches a condition (any Python condition on the value `v` and its index `i`), and how many calls away they are,
- `rngtool.py dump --seed 1 --from 2481 --count 100000 -o values.txt`: the values, one `index value` per line.

`--seed` is the initial time of the movie. The sequence starts at index 0, and OMORI calls `Math.random` twice before the TAS Display loads, so the tracer's `#N` is rngtool's index N + 1.

The RNG tracer reads the seed from the manifest, shows it next to the total and the next 5 values below, and checks every call against the prediction: if one differs, it shows `prediction wrong at #N`.

#### Hotkey G

**G** writes the next 100000 values (`RNG_DUMP_COUNT`) to `rng_dump.txt` in the game folder (`RNG_DUMP_FILE`), one `index value` per line, as `rngtool.py dump`. The values are computed, so the game's random numbers stay the same: no savestate is needed. **Shift+G** calls `Math.random` for real instead: make a savestate before and load it after. The key press is recorded in the movie, but the game does not use G (except to type a name, or if a control is bound to G in the options, which the RNG tracer warns about).

### Timers (key 3)

Shows on the left of the screen, below the general information, the timers that count down in the current frame, one per line as `left/total kind source`, e.g.

```
    45/60 Wait       ev 12,1,23
    12/30 route wait ev 5 route 4
     8/24 Fadeout    ev 3,1,5 > CE 104,7
waits for route player 3/7  ev 58,3,6
```

`left` is the game's own counter: the waiting ends in the frame after it shows 0, and that frame is shown too. Sources are named as in the RNG tracer (`ev 12,1,23`, `CE 104,7`, `troop 5,2,3`, `ev 5 route 4` for command 4 of a move route of event 5, `auto route` for an event's own custom movement). It shows:

| Kind | Timer |
|---|---|
| `Wait`, `Fadeout`, `Fadein`, `Tint Screen`, `Flash`, `Shake`, `Move Picture`, `Tint Picture`, `Weather`, `Plugin cmd` | the wait of that event command (e.g. "Wait for Completion"); plugin commands are e.g. the waits of SRD_WaitOptions |
| `waits for ...` | what an event waits for without a counter: a message, a move route (with the character and its progress), an animation, a balloon, images, a video, or a wait of a plugin (`se`, `me`, `pictureAnimation`, ...) |
| `route wait` | a Wait command in a move route, also the random waits of GALV_MoveRouteExtras (`?` instead of the line if it started before a save was loaded) |
| `jump` | a jump of a character |
| `next step` | when an event with random, approaching or custom autonomous movement takes its next step (its movement frequency) |
| screen | fades, tints, flashes, shakes, zooms and weather of the screen, moving and tinting pictures, the countdown timer, scene fades and the encounter effect |
| `text wait`, `message waits for input` | waits in the text of a message (`\.`, `\|`), and waiting for a key |
| `battle wait`, `battle waits for ...` | waits of the battle log, e.g. of action sequences |
| `animation`, `balloon`, `video` | animations (with their target), balloons and videos that are playing |

1-frame waits (e.g. in the loops of parallel events) are not shown. Events and characters are only shown on the map, where they run. With the environment variable `TIMER_LOG` set to a file path, each frame with timers is also written to that file.

### Changes (key 4)

Shows at the bottom left of the screen which switches, variables and self switches changed, with the old and new value and the source of the change:

```
changes 3 frames ago
V 1073 Watering_Decay   24 > 25    ev 21,3,150 > CE 31,31 > CE 422,21 Control Variables
S 1140 [BREAKTIME CHAT] off > on   ev 16,2,4 Control Switches
self 164,11,A           off > on   ev 11,2,2 Control Self Switch
```

Only the changes of one frame are shown: the latest frame in which something changed. The first line says how many frames ago that was (`now` for the current frame); when something changes in a later frame, the list is replaced. Sources are named as in the RNG tracer, followed by the event command (`Control Switches`, `Control Variables`, `Control Self Switch`, `Script`) or the function that changed the value. The values are also compared at the end of every frame, so changes that a plugin writes directly into the game's arrays are found too, with the source `?`.

With the environment variable `CHANGE_LOG` set to a file path, every change is written to that file. `CHANGE_IGNORE` hides switches and variables that change too often, e.g. `CHANGE_IGNORE=V12,S500` (they are still logged).

### Battle forecast (key 5)

Shows in battles, at the bottom left, what the random numbers will do to an action, from the values that the RNG tracer predicts (also while the RNG tracer is hidden). Without a prediction (without libTAS, or before the first random number of the game), it still shows the chances and the damage ranges, without the outcomes, and a line `no outcomes: ...` with the reason.

While an action runs, from its start until its end, it shows for each target, in the order the game rolls them, the chances, the minimum and maximum damage with and without a critical hit, and the outcome at the index of the random number where its rolls start:

```
OMORI ATTACK > DOWNLOAD WINDOW (HP 160/200)  hit 100%  crit 5%  dmg 17-25  crit 27-39
  #118  HIT 21
```

The target shows its current and maximum HP. A SAD target loses part of the damage in JUICE instead of HP (`<Custom React Effect>` of the SAD states, with the final damage after the variance and critical hit): JUICE lost = min(floor(damage × rate), its JUICE), HP lost = damage − JUICE lost, with rate 0.3 for SAD, 0.5 for DEPRESSED and 1 for MISERABLE (all of it, while the JUICE lasts). The forecast then shows the target's JUICE and both parts of the damage (`HIT 14 +5 JUICE`, or `14+5J` while choosing a command), and the damage ranges as HP and JUICE (`dmg 14-18 +5-7J`). Other states that change the damage when hit (e.g. SECOND CHANCE, MINION BARRIER) are not predicted, and named in the line (`not predicted: ...`).

While a command is chosen, the action has not started, so it shows the outcome if the action started at each of the next 10 random numbers, for each possible target: `from #118: 21 21 C33 M 24 ...`, with the damage of a hit (HP, `+5J` for JUICE), `C` for a critical hit, `M` for a miss, `E` for an evasion, `R` for a magic reflection and `X` for a counter attack. Enemy AI and the turn order may roll random numbers before the first action of the turn.

The rolls are those of the game: magic reflection and counter attack (`BattleManager.invokeAction` of YEP_BattleEngineCore), hit, evasion and critical hit (`Game_Action.apply`), the damage (`Game_Action.makeDamageValue` with its variance), then one random number per state to add or remove and per debuff of the skill. The damage is computed by the game's own functions (so with emotions, elements, states and the damage steps of YEP_DamageCore), with `Math.random` returning the predicted values and a copy of the target's result. Damage formulas that change the game, e.g. `$gameVariables.setValue(...)`, are not run: their damage shows as `?`.

After an action hits a target, it compares the forecast with the result, and shows a wrong forecast (`forecast was ..., result ...`). With the environment variable `BATTLE_LOG` set to a file path, each hit target is written to that file with the forecast and the result, and so is the forecast while commands are chosen.

### See-through fades (key 6)

For glitches that keep a fade from ending, or to see what happens during one: while this component is on (like the others, it is on at first), screen fades are drawn at 50% of their strength (`FADE_OPACITY=30` for 30%, `0` hides them). That covers the screen brightness (Fadeout/Fadein Screen, e.g. the fade from black when entering map 194 the first time), the fades of scenes (transfers with a black or white fade) and the screen tint (Tint Screen; OMORI's white transfer fade tints to 255,255,255, e.g. from map 198 to 211): the tint's red, green and blue are scaled, its gray is not. Pictures used as overlays and screen flashes are not changed. While a fade is active, the box shows it, e.g. `fade: brightness 0/255, tint 255,255,255,0 (shown at 50%)`.

Only the drawing changes: the game's brightness, tint and fade opacity keep their values, so movies sync with and without it.

## Seeds for the BOSS fight

[`tools/bossseed.py`](tools/bossseed.py) looks for initial times (seeds) with which the fight against BOSS in the Forest Playground ends in as few attacks as possible, without manipulating the random numbers in the game. BOSS does his body slam, which ends the fight, as soon as his HP is 15 or less, so the party has to deal 135 damage: 5 attacks need 4 critical hits (about 1 seed in 15 million), 6 attacks about 1 seed in 40000.

- `bossseed.py predict --seed 927 --timeline ref1.log`: the fight with one seed, with each random number and what it decides (hits, critical hits, damage, BOSS's AI, the text boxes at 80% and 40% HP).
- `bossseed.py search --timeline ref1.log --to 100000000`: tries the seeds in order (about 36000 per second with gcc, which it uses to compute the random numbers, much slower without) and keeps those with the fewest attacks in `bossseeds.txt`, with the frames they lose (see below), the number of critical hits, BOSS's actions and the damage of each attack. A new search continues where the last one stopped.

The number of random numbers before the fight also depends on the seed: the encounter counter is rolled on each map transfer (and again when the steps run out), and a few random waits of BERLY on the Forest Playground are sometimes cut short. So a seed moves the start of the fight (seed 927: total 9244 instead of 9238). `--timeline` takes the log of [`tools/bossprobe`](tools/bossprobe), a mod that records these in a run of the movie up to the fight (zip `mod.json` and `bossprobe.js` into `www/mods`, enable it next to the TAS Display; it writes `bossprobe.log` into the game folder). `--total` is the RNG tracer's total when the fight starts in that run (default 9238). Make a new log when the movie changes before the fight.

Seeds with the same number of attacks are sorted by the frames they lose: 17 per critical hit (the line "IT HIT RIGHT IN THE HEART!" in the battle log), 17 when BOSS attacks instead of doing nothing (one line more; 17 more if he crits), about 80 for his ATTACK TWICE (an estimate, marked), and one of BERLY's waits, 30 to 44 frames before the hide and seek game goes on (map 92, event 39, command 29; 41 with seed 1). These were measured with the battle log speed option 0. The fight does not end with the slam: BOSS gets 2 HP back, KOs everyone but OMORI, and the fight ends at the end of the next turn if OMORI's attack brings him to 1 HP or less. At 14 HP or less when the slam starts, OMORI's attack (15 to 21 damage) is always enough; the search puts seeds with BOSS at 15 HP after the others. Which random numbers OMORI's attack after the slam gets depends on when the "BODY SLAM!!" text is closed (its letter effects call `Math.random` 40 times per frame), so the tool does not predict it: wait a frame longer if it would be a critical hit (17 frames) or too little damage.

### Textbox manips
Some textboxes before the fight can be completed or closed a few frames later without losing time, which changes the number of random numbers before the fight. [`tools/bossmanips.txt`](tools/bossmanips.txt) lists the ones found in the any% movie, measured with savestates (each frame of the z/x mash cleared in turn), with the calls each delay adds and the frames it loses:

- Textboxes with `\com[2]` (a 15-frame screen shake that the event waits for) followed by a Wait or a move route: the event goes on when the shake ends, not when the textbox closes. Completing the text (the press on the frame before the textbox starts) 1-3 frames later adds one letter sound (+2 calls), 4 frames later two (+4); closing it (the press 10 frames after the start) up to 4 frames later changes nothing; 5 frames later loses time. 6 textboxes up to the fight, e.g. "Hey, wait a sec!", BERLY's "TEN-HUT!", BOSS's "HWEHWEHWE!!".
- "AND YOU'RE NOT INVITED!!" before the fight: its 21 letters shake (`\quake`, 4 calls per letter and frame) until the battle starts, whether the textbox is open or not, so completing it 1-4 frames later means 82, 166, 250, 332 calls fewer, for free.
- Textboxes followed by another message lose a frame per frame of delay (the next one comes after the window closes and opens again), so they are listed as 1-frame manips (+2).

`bossseed.py search --timeline ref1.log --manips tools/bossmanips.txt` simulates the fight at every total that a combination of the free manips reaches, with the encounter counter and BERLY's waits after each choice, and saves the best for each seed with the manips to use (`bossseeds-manips.txt`, e.g. `hey-wait-a-sec+2 cmon-basil+4`: complete "Hey, wait a sec!" 1 frame later, "C'mon, BASIL!" 4 frames later). `--manip-frames 1` also uses the manips that lose 1 frame. With the free manips, about 1 seed in 300000 ends the fight in 5 attacks (1 in 15 million without), and about 1 in 20 million in the fastest way (4 critical hits, BOSS does nothing, BERLY waits 30 frames: 68 frames lost, e.g. 49864743).

[`tools/bossmanips-w2.txt`](tools/bossmanips-w2.txt) has more of them, measured the same way: the textboxes before the fight completed 1-4 frames late (+2 calls for 1 frame, +4 for 4, where the movie stays in sync; `pre-<frame>`), the textboxes before map 89 (`early-<frame>`), and the White Space timesave: the second "Meow?" textbox (map 87), opened at frame 6360 and held open until 6641 instead of "Something fell nearby", adds +2 (mashed) to +28 (both sentences typed) calls, every even number (press z at the right frame), and the route without it is 10 frames slower (`white-space 139 0:10 2:0 ... 28:0`: an explicit `0:FRAMES` replaces the free reference option). `--wtf 1,3` keeps only the fights where WTF (variable 143, `Math.randomInt(13) + 1` when map 89 is entered the first time; tracer index #304 in the reference run, moved by the encounter rolls and the manips before it) is 1 to 3; `--all FRAMES` keeps every fight (seed and total) with at most FRAMES frames lost instead of each seed's best, and `--window LO,HI` limits the totals searched. For example `bossseed.py search --timeline ref1.log --manips bossmanips-w2.txt --manip-frames 4 --window=-400,200 --all 150 --wtf 1,3`.

### Testing input variants with savestates
[`tools/variants`](tools/variants) plays a movie once up to a frame, saves a state there, and then replays variants of the movie from it, each with some frames of the z/x mash cleared, empty frames inserted (`+FRAME:N` in a plan line: N empty frames before that frame of the movie, the rest of the movie N frames later) or z pressed on a frame (`zFRAME`), so that testing a few frames of inputs takes seconds instead of replaying the whole movie. It is how the textbox manips were measured.

- `variants.py sweep --save 28652 --end 28760 --from 28654 --to 28661 --max 12 > box.plan`: a plan that clears 1 to 12 consecutive frames starting at each frame from 28654 to 28661 (plan lines: `save FRAME`, `variant ID END FRAMES...`, `quit`).
- `MOVIE=movie.ltm NW=/path/to/nw GAME=/path/to/omori NESTED=:5 runvariants.sh box.plan out`: runs libTAS with `variants.lua` (fast-forward, in a nested X server with `NESTED`). The RNG tracer of the TAS Display has to be enabled in the game: the script sets `RNG_TRACE_LOG`, and the Lua script writes the libTAS frame numbers into that log. A session that hangs is restarted, and the variants done are skipped. Savestates need libTAS with its file capability (as installed).
- `variants.py report out --start 28655`: for each variant, how many frames later the next textbox (or the battle) starts than without changes, and the difference of the RNG tracer's total there.

The movie file is not changed: libTAS writes inputs changed by a Lua script into the movie in memory, so the script sets every frame's whole input (keys and mouse) from the movie file, also outside the variants.

### Seeds and manips for the tutorial mole fights
[`tools/moles`](tools/moles) continues from the BOSS seeds to the three SPROUT MOLE fights in the Vast Forest (map 95): for each seed of a `bossseed.py search --manips` file it computes where the random numbers are when the party arrives on map 95, simulates the map and the fights, and tries textbox manips on the way. It looks for the fast routes: the ANGRY mole dies to OMORI and KEL before it acts (2 attacks), the HAPPY mole to OMORI and AUBREY while KEL guards (both must crit) or to three attacks, and the SAD mole to OMORI, KEL's ANNOY and AUBREY (3 actions, which needs two critical hits).

- `molesearch.py --seeds bossseeds.txt --happy both --manips manips2.json --angry2 --sad3 --max-map 3,3,3 --tofu any --wtf=`: sorted by the frames lost: the BOSS fight's, the manips', 17 per critical hit, 56 for a 3-attack HAPPY fight (against KEL guarding), 17 for no TOFU drop and 33 per drop after the second, 148 for a 3-attack ANGRY fight (`--angry2` searches only 2-attack ones, 0). Lower bounds on the fights' crits (measured with `minfight.py`) prune routes that cannot stay within `--max-loss`; set it a little above the best route found so far. `--boss-actions nothing,attack,attack+crit,twice` takes the BOSS fights where BOSS acts too (they are scored by the BOSS tool), `--post-boss post92.json` adds the textbox manips between the BOSS fight and map 95, `--hs-budget 3` limits the manips before the HAPPY and SAD fights together on 3-attack HAPPY routes, `--wtf LO,HI` filters seeds by WTF without manips (use `--wtf=` with a list made with `bossseed.py --wtf`, which already checks it). The output lists the manips as `movie frame:variant`: `k4` completes the textbox 4 frames later (insert 4 empty frames before the completing press), `d4` the same for a later press of the textbox (the one after a `\!` pause, or the closing press: the butterflies move on, no letter sounds), `c1` clears the completing press (0 frames).
- `--shard K/N` searches only the seeds with seed % N == K (to split the work between machines), `--skip-done FILES` skips the arrivals that other result files searched without results, `--jobs` the number of processes (a heavy arrival is split by the states after the ANGRY fight). `--arr-shard K/N` searches only every N-th arrival (to split one heavy seed list between machines). The search writes its progress (sub-jobs done, simulations, a rough remaining time) to `OUT.progress` every 10 seconds, and continues where it stopped when it is started again with the same `--out`.
- `check.py`: the simulation gives the movie's own fights (seed 49864743, with its manips) and the C engine the Python results. `reachall.py TROOP N` measures how far the manips before a fight can move its start (all combinations, for N states); the search uses these reaches to skip states and arrivals that cannot get a good fight. `pauseplan.py` makes the savestate plan for the later presses of the textboxes (`d`). `maketable.py RESULT.json BOSSROWS.txt` prints the manip table of a search result (one json line of the `.jsonl` output, and the `bossseed.py` list it came from): what to do for each manip, its frame in the original movie (movie-v3) and in the new movie (with the White Space timesave, the frames inserted by the manips before it, BERLY's wait and the BOSS fight's length; the mole fights' lengths are not included), the text of the textbox, each attack of the BOSS fight and the mole fights (damage, critical hit and the index of its roll, HP left), and the RNG checkpoints. The texts come from `boxtexts.json`, which `boxtexts.py` makes from walkprobe runs of the movie.

The search is depth first over the textboxes of each map stage, so that the combinations with the same first manips share their simulation, and it skips a combination that reaches a state another one reached with the same manips still to come. It runs in C (`molesim_c.c`, compiled by `cmolesim.py` when needed): only the combinations whose fight can succeed go back to Python. Once a combination's last manip has stopped taking effect, the rest of its run to the fight depends on the state only, so each process remembers these runs (about 0.5 GB at most) and reuses them; the results are the same, about twice as fast. `--py-dfs` runs the old Python search, and `MOLE_SUFFIX=0` turns the reuse off (both for checks).

The simulation is exact for the movie it was made from (the any% movie of 2026-12-07): the three butterflies on map 95 (events 4, 8 and 12, which move at random) are simulated frame by frame, the encounter counter and the fights call by call, and the result was checked in the game, also with other seeds' random numbers. The data comes from runs of that movie with [`tools/moles/walkprobe`](tools/moles/walkprobe) (a test mod that logs the butterflies, the textboxes and the fights) and from savestate variants of every textbox (completed 1 to 10 frames later, the later presses delayed, or the press cleared): `base.tl.json` (the map's frames), `manips.json` and `manips2.json` (what each manip adds, where the movie stays in sync; `manips2.json` with the later presses), `tables.json` (every attack's damage table), `seg92.json` and `post92.json` (map 92 after the BOSS fight). When the movie changes before the SAD fight, they have to be made again. The map simulation runs in C (`molesim_c.c`, built with gcc on first use; `--engine python` for the Python version).

## Choosing battle outcomes (Battle Control)

[`mods/battlecontrol`](mods/battlecontrol) is a OneLoader mod for testing battle routes: it lets you plan what each action does, from what the game can actually do. Zip `mod.json` and `battlecontrol.js` into `www/mods/battlecontrol.zip` and enable "Battle Control" (disable it for the real movie: movies made with it don't sync without it).

The battle never waits for it: you plan while the battle runs (e.g. while choosing commands, or during the previous action's animation), and the plan is used when the game makes the decision. The keys are not used by the game and only need frames that happen anyway (also together with the game's inputs), so planning doesn't change the frame counts: with plans made during the Download Window fight, the battle's random calls happened on the same frames as without the mod.

In battle, **B** turns it on (or `BATTLE_CONTROL=1` from the start). A box shows one battler's next action:

```
BATTLE CONTROL  I/K line  J/L option  U/O 10 options  N natural  C clear all  B off
  who: KEL (next)   (3/5)
  action: natural   (1/2)
> DOWNLOAD WINDOW (HP 579/600): HIT 12   (3/14)
      1 natural
      2 HIT 11
    > 3 HIT 12
      4 HIT 13
      ...
plan KEL: DOWNLOAD WINDOW HIT 12
```

- **I / K** choose the line, **J / L** the option, **U / O** go 10 options back or forward (the lists wrap around, so J on the first option goes to the last), **N** sets the line back to natural, **C** clears all plans. Shift and Ctrl are not used: with the Enable Debugger mod, YEP_Debugger multiplies damage by 10 or 100 while they are held (also real hits), so the options are computed without that. Each line shows its chosen option; the options of the selected line are listed below it, up to 10 around the chosen one.
- **who**: the battler; after each action the box switches to the battler who acts next.
- **action**: for an enemy, each skill and target list its AI can choose now (with its HP, states, the turn count, switches, ...); for a party member, its chosen action, with the targets if the game picks them at random.
- One line per target: `natural` (the random numbers decide) or an outcome: `REFLECTED`, `COUNTERED`, `MISS`, `EVADED`, `HIT n`, `CRIT n` (HP damage, `+nJ` for the JUICE a SAD target loses; `JUICE-n` / `JUICE+n` for skills and items that take or give JUICE), each only if its chance isn't 0 (or, for avoiding it, 100%).

**Follow-ups**: a follow-up (ATTACK AGAIN, TRIP, RELEASE ENERGY, LOOK AT ..., PASS TO ..., CALL ...) is queued as the battler's next action while its attack plays, and the box switches to it. Its `... CHECK` skill deals no damage: its common event forces the real follow-up, of level 1, 2 or 3 depending on switches 994 and 1021. The box names that skill (`follow-up: ATTACK AGAIN (2) (forced by ATTACK AGAIN CHECK)`), and its target lines are that skill's outcomes, which the plan sets when the forced follow-up hits.

The options are computed from the battle as it is, and again when the game decides (the enemy's AI when it acts, the outcome when the action hits the target). A plan is used if it is still possible then; if an earlier action made it impossible (e.g. by changing HP or states), the game decides, and the box says so. A plan is for the battler's next action and is cleared after it.

The options come from the game's own code, run with chosen values for `Math.random`, so only what some random numbers make the game do is listed. For enemy actions, the AI (YEP Battle AI Core's `<AI Priority>` list, or the database ratings) and the target choice are run with values covering both sides of every chance and each index of a random pick from up to 12, without using the game's random numbers. For the outcomes, the rolls of `BattleManager.invokeAction` and `Game_Action.apply` (reflection, counter attack, hit, evasion, critical hit, the two variance rolls) are set, and the damage of each variance value is computed with the game's functions; equal damages are one option. When a plan is used, the chosen values replace the results of the game's own `Math.random` calls, which are still made, so the random numbers after the action are as without the mod, apart from what the different outcome changes.

Not controlled: damage formulas that change the game (`HIT ?`, without a choice of damage), the random numbers of added states and debuffs, and forced actions (battle events).

With `BATTLE_CONTROL_LOG` set to a file, each used plan is written to it with the options at that moment, and each planned outcome with the result (`WRONG` if the game did something else). Checked: in a battle, for all 762 enemies with an AI list, 1000 runs of each one's AI with random numbers all gave one of its listed options, and random rolls of up to 3 of its skills on each party member always gave a listed outcome; planned outcomes and enemy actions came out as planned.

## In-game savestates (TAS Snap)
libTAS savestates only live as long as the game process, so working on a part of the TAS late in the game means replaying the movie up to it each time. The TAS Snap mod ([`mods/tassnap`](mods/tassnap)) saves the game's own state at each map transfer of the TAS, and a short test movie starts the game from such a state instead: it boots, goes straight to the map of the transfer and plays on from there like the full movie. When the test movie is done, [`tools/tassnap.py`](tools/tassnap.py) copies its inputs into the full movie, at the right frames.

A snapshot is taken when the map scene of a transfer is created: the old map is gone, the transfer itself is still to do. It holds the save contents (as a save file has them, including the running event that made the transfer), the number of Math.random calls so far, `Graphics.frameCount`, the input state, `$gameTemp`, `$gameMessage`, the music, and which images and sounds the game has cached. Loading it restores all that (and calls Math.random until the count matches, with the same seed: the test movie keeps the full movie's settings), and the map scene then does the transfer itself as in the full movie: the map's events are set up from the map data, the fade, autorun and parallel events start, and the running event goes on. While recording, the mod changes nothing in the game.

Setup: zip `mod.json` and `tassnap.js` into `www/mods/tassnap.zip`, enable "TAS Snap" next to the TAS Display, and create `tassnap/config.json` in the game folder (next to `www`):

```json
{
  "record": "full",
  "trace": "full.trace",
  "load": "full/0006-f34414-m92-m95.snap.gz"
}
```

- Play the full movie once: the mod writes a snapshot per transfer into `tassnap/full` (`NNNN-fF-mA-mB.snap.gz`: transfer NNNN at frame F, from map A to map B; `tassnap.py list tassnap/full` lists them) and a trace (one line per frame with a fingerprint of the state: RNG count, player, events, running events, switches, variables, ...) into `full.trace`.
- `tassnap.py make movie.ltm tassnap/full/0006-f34414-m92-m95.snap.gz test.ltm --config tassnap` writes the test movie: while the game boots, Scroll Lock on every other frame (that tells the mod to load the snapshot of `"load"`, which `--config` sets; without it, the game starts normally, so the config can stay as it is for the full movie), then from frame 21 the full movie's inputs from frame 34414 on. Frame 21 + i of the test movie is frame 34414 + i of the full movie.
- Play and edit `test.ltm` in libTAS like any movie (libTAS savestates work in it as usual). A test run records into `tassnap/test` and traces into `tassnap/test.trace` (`"test_record"`, `"test_trace"` in the config).
- `tassnap.py compare tassnap/full.trace tassnap/test.trace` checks that the test run plays like the full movie (it aligns the traces at the load and prints the first frames where a field differs). Do this once for a snapshot before relying on it.
- `tassnap.py splice movie.ltm test.ltm out.ltm --full tassnap/full --test tassnap/test --test-trace tassnap/test.trace --to 8` writes the full movie with the test movie's inputs from the snapshot's transfer up to transfer 8, and the full movie's inputs from its transfer 8 on (it warns if the RNG differs there between the two). With `--rest` instead of `--to`, the full movie goes on right after the test movie's last frame (for edits that change nothing in the timing); with neither, the test movie's inputs replace the rest.

Environment variables override the config: `TASSNAP_DIR` (instead of `<game>/tassnap`), `TASSNAP_RECORD`, `TASSNAP_TRACE`, and `TASSNAP_LOAD` (load this snapshot, also without Scroll Lock).

Checked: from the transfer to the Lost Forest map 95 (frame 34414 of an any% movie), a test movie played 2984 frames exactly like the full movie (every frame's fingerprint the same: RNG count, player, events, running events, switches, variables), through the random walkers, the first tutorial mole fight and up to the second; from the first transfer into OMORI's room (frame 4923), 1078 frames. The caches matter: without them, the test movie's first battle ran 1 frame late (the attack animations had to be loaded, which the full movie had cached since the BOSS fight).

Limits:
- Snapshots are only taken at map transfers (not in battles or menus). A test movie starts at one and can go on as far as needed.
- Images of atlases are not put back into the image cache; the game makes them again from their atlas without loading anything.
- Recording and test runs need the same mods (the RNG count is the RNG tracer's when the TAS Display is enabled, otherwise the mod's own: snapshots of one don't load in the other).
- A snapshot belongs to a version of the mod; after an update, record the full movie again.
- Compare a snapshot's test run with the full movie once before relying on it: if something is not restored, `compare` shows the first frame and field that differ.

## Technical details

The frame signal is a call to `fs.readlinkSync('/libtas/page_frame')`, which libTAS intercepts in its `readlink()` hook and answers with the inputs of the frame. At the end of each frame, the script calls `fs.accessSync()` on `/libtas/page_frame_end` or `/libtas/page_frame_end_nodraw`. This is documented in `src/library/PageFrame.h` of the libTAS fork, and the injection in `src/library/PageScript.h`.

For debugging, a page can set `window.__libtasAfterFrame` to a function, which the script calls with the frame number after each frame.

## History

Before `libtas_web.js`, this repository contained the libTAS Sync mod, a OneLoader mod for OMORI that changed the game's main loop instead (release [v1.0.0](https://github.com/hpkretschmer/Omori-libTAS-sync/releases/tag/v1.0.0), and in the git history). Movies made with it don't sync with `libtas_web.js`.
