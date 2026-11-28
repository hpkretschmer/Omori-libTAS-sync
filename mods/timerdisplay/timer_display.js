//=============================================================================
// Timer Display
//-----------------------------------------------------------------------------
// Shows on screen the timers that are counting down in the current frame:
// what events, move routes, the screen, messages, animations and battles are
// waiting for, with how many frames are left, the total and the source.
//
// Each line is "left/total kind source", e.g.
//     45/60 Wait       ev 12,1,23
//     12/30 route wait ev 5 route 4
//      8/24 Fadeout    CE 104,7
// "left" is the game's own counter: the waiting ends in the frame after it
// shows 0 (that frame is shown too). Sources are named as in the RNG
// tracer mod:
//   ev 12,1,23        map event 12, page 1, line 23 of its commands
//   CE 104,7          common event 104, line 7
//   troop 5,2,3       battle event of troop 5, page 2, line 3
//   ev 3,1,5 > CE 104,7  common event 104 called at ev 3,1,5
//   ev 5 route 4      command 4 of a move route of event 5 (also "player",
//                     "follower N"); "auto route" for the event's own
//                     custom movement
// Lines are numbered as in the editor, from 1.
//
// Timers:
//   - waits of event commands: Wait, and the waits of Fadeout, Fadein, Tint
//     Screen, Flash Screen, Shake Screen, Move/Tint Picture, Set Weather and
//     plugin commands (e.g. SRD_WaitOptions), and what an event waits for
//     without a counter ("waits for" message, route, animation, balloon,
//     images, video, ...), with the move route it waits for;
//   - move routes: Wait commands (also random waits of GALV_MoveRouteExtras),
//     jumps, and when autonomous events move next ("next step");
//   - the screen: fades, tints, flashes, shakes, zooms, weather, moving and
//     tinting pictures, the timer, scene fades and the encounter effect;
//   - messages: waits in the text (\. \|), and waiting for input;
//   - battles: waits of the battle log (action sequences);
//   - animations and balloons, and videos.
//
// Waits of 1 frame (e.g. in loops of parallel events) are not shown, and
// events and characters only in the map scene, where they run.
//
// The plugin only reads the game, so movies sync with and without it.
//
// Environment variable:
//   TIMER_LOG    file to which every frame with timers is written
//=============================================================================

(function() {
    'use strict';

    var MAX_LINES = 20;

    /* Distance of the display from the top of the screen, below the display
     * of the temporary variables mod. The RNG tracer is on the right. */
    var TOP = 90;

    //-------------------------------------------------------------------------
    // Files
    //-------------------------------------------------------------------------

    /* Node's own fs: OneLoader gives plugins a require of its own, with a
     * fs that only reads the game files */
    var fs = null;
    try {
        fs = process.mainModule.require('fs');
    } catch (e) {
        fs = null;
    }

    var logFd = null;
    try {
        var logFile = (typeof process !== 'undefined') ? process.env.TIMER_LOG : undefined;
        if (fs && logFile)
            logFd = fs.openSync(logFile, 'a');
    } catch (e) {
        logFd = null;
    }

    //-------------------------------------------------------------------------
    // Totals
    //-------------------------------------------------------------------------

    /* For each counter of a game object, its total and its value in the
     * previous frame. Kept here, not in the game objects, which are saved. */
    var counters = new WeakMap();

    function counterInfo(object, field) {
        var fields = counters.get(object);
        if (!fields) {
            fields = {};
            counters.set(object, fields);
        }
        return fields[field];
    }

    /* Called where a timer starts: its total and source */
    function startCounter(object, field, total, source, kind) {
        var fields = counters.get(object);
        if (!fields) {
            fields = {};
            counters.set(object, fields);
        }
        fields[field] = { total: total, last: total, source: source || '', kind: kind || '' };
    }

    /* Reads a counter for the display: null if it is not running, or its
     * info. A counter that went up without startCounter() started again, with
     * its value as total. A counter that just reached 0 is still shown. */
    function readCounter(object, field) {
        var value = object[field];
        if (typeof value !== 'number')
            return null;
        var info = counterInfo(object, field);
        if (value <= 0) {
            if (info && info.last > 0) {
                info.last = 0;
                return { value: 0, info: info };
            }
            if (info)
                info.last = 0;
            return null;
        }
        if (!info || value > info.last) {
            startCounter(object, field, value);
            info = counterInfo(object, field);
        }
        info.last = value;
        return { value: value, info: info };
    }

    //-------------------------------------------------------------------------
    // Sources
    //-------------------------------------------------------------------------

    /* Command lists are found by identity, or else by content: the
     * interpreters of a loaded save have copies of their lists. The owner
     * of each list is cached, '' if it has none (e.g. lists of plugins). */
    var listOwners = new WeakMap();

    function sameList(a, b) {
        if (a === b)
            return true;
        if (!a || !b || a.length !== b.length)
            return false;
        return JSON.stringify(a) === JSON.stringify(b);
    }

    /* Owner of `list` ("CE 104", "ev 12,1", "troop 5,2"), or '' */
    function listOwner(interpreter, list) {
        var owner = listOwners.get(list);
        if (owner !== undefined)
            return owner;

        owner = '';
        var candidates = [];
        if (window.$dataCommonEvents) {
            $dataCommonEvents.forEach(function(ce) {
                if (ce)
                    candidates.push(['CE ' + ce.id, ce.list]);
            });
        }
        /* $dataMap is null while a map is loading */
        if (interpreter._eventId > 0 && window.$gameMap && window.$dataMap && interpreter._mapId === $gameMap.mapId()) {
            var event = $gameMap.event(interpreter._eventId);
            var pages = event ? event.event().pages : [];
            pages.forEach(function(page, i) {
                candidates.unshift(['ev ' + interpreter._eventId + ',' + (i + 1), page.list]);
            });
        }
        if (window.$gameParty && $gameParty.inBattle() && window.$dataTroops && window.$gameTroop) {
            var troop = $dataTroops[$gameTroop._troopId];
            if (troop) {
                troop.pages.forEach(function(page, i) {
                    candidates.unshift(['troop ' + troop.id + ',' + (i + 1), page.list]);
                });
            }
        }
        for (var pass = 0; pass < 2 && !owner; pass++) {
            for (var i = 0; i < candidates.length; i++) {
                if (pass === 0 ? (candidates[i][1] === list) : sameList(candidates[i][1], list)) {
                    owner = candidates[i][0];
                    break;
                }
            }
        }
        listOwners.set(list, owner);
        return owner;
    }

    /* `line` is the line of the command, from 1 */
    function interpreterLabel(interpreter, line) {
        var list = interpreter._list;
        if (!list)
            return 'script ' + line;
        var owner = listOwner(interpreter, list);
        if (owner)
            return owner + ',' + line;
        if (interpreter._eventId > 0)
            return 'ev ' + interpreter._eventId + ',?,' + line;
        return 'script ' + line;
    }

    function characterLabel(character) {
        if (!character)
            return '?';
        if (window.Game_Event && character instanceof Game_Event)
            return 'ev ' + character.eventId();
        if (window.Game_Follower && character instanceof Game_Follower)
            return 'follower ' + character._memberIndex;
        if (window.Game_Player && character instanceof Game_Player)
            return 'player';
        return character.constructor ? character.constructor.name : 'character';
    }

    /* Label of the target sprite of an animation or balloon. Animations of
     * battlers target a child of the battler's sprite, and those of actors in
     * OMORI a layer of their status window. */
    function spriteLabel(sprite) {
        for (var depth = 0; sprite && depth < 5; depth++, sprite = sprite.parent) {
            if (sprite._character)
                return characterLabel(sprite._character);
            if (sprite._battler && sprite._battler.name)
                return sprite._battler.name();
            if (typeof sprite.actor === 'function' && sprite.actor() && sprite.actor().name)
                return sprite.actor().name();
            if (sprite._pictureId)
                return 'picture ' + sprite._pictureId;
        }
        return '';
    }

    /* Names of the commands that wait with the counter of the interpreter */
    var commandNames = {
        205: 'route', 221: 'Fadeout', 222: 'Fadein', 223: 'Tint Screen',
        224: 'Flash', 225: 'Shake', 230: 'Wait', 232: 'Move Picture',
        234: 'Tint Picture', 236: 'Weather', 355: 'Script', 655: 'Script',
        356: 'Plugin cmd', 357: 'Plugin cmd'
    };

    //-------------------------------------------------------------------------
    // Hooks: where timers start
    //-------------------------------------------------------------------------

    /* Running command of an interpreter: [label, command name] */
    function runningCommand(interpreter) {
        var command = interpreter._list ? interpreter._list[interpreter._index] : null;
        var name = command ? (commandNames[command.code] || ('cmd ' + command.code)) : 'wait';
        return [interpreterLabel(interpreter, interpreter._index + 1), name];
    }

    /* Waits of event commands */
    var interpreterWait = Game_Interpreter.prototype.wait;
    Game_Interpreter.prototype.wait = function(duration) {
        interpreterWait.apply(this, arguments);
        var command = runningCommand(this);
        startCounter(this, '_waitCount', this._waitCount, command[0], command[1]);
    };

    /* What an event waits for without a counter, and where */
    var waitModes = new WeakMap();
    var interpreterSetWaitMode = Game_Interpreter.prototype.setWaitMode;
    Game_Interpreter.prototype.setWaitMode = function(waitMode) {
        interpreterSetWaitMode.apply(this, arguments);
        if (waitMode)
            waitModes.set(this, runningCommand(this)[0]);
    };

    /* Waits of move routes. The wait counter of a route is one less than its
     * parameter, and goes down in the following frames. */
    var processMoveCommand = Game_Character.prototype.processMoveCommand;
    Game_Character.prototype.processMoveCommand = function(command) {
        var before = this._waitCount;
        var line = this._moveRouteIndex + 1;
        processMoveCommand.apply(this, arguments);
        if (this._waitCount > 0 && (command.code === Game_Character.ROUTE_WAIT || this._waitCount !== before)) {
            /* E.g. the random wait of GALV_MoveRouteExtras in a script
             * command, which waits as long as a Wait one more */
            var total = (command.code === Game_Character.ROUTE_WAIT) ? command.parameters[0] : this._waitCount + 1;
            startCounter(this, '_waitCount', total, characterLabel(this) + ' ' + routeName(this) + ' ' + line, 'route wait');
            /* The counter starts lower than the total */
            counterInfo(this, '_waitCount').last = this._waitCount;
        }
    };

    function routeName(character) {
        return character._moveRouteForcing ? 'route' : 'auto route';
    }

    var characterJump = Game_CharacterBase.prototype.jump;
    Game_CharacterBase.prototype.jump = function() {
        characterJump.apply(this, arguments);
        startCounter(this, '_jumpCount', this._jumpCount, characterLabel(this), 'jump');
    };

    /* Animations and balloons are sprites: they are listed while they play */
    var playingSprites = new Set();

    var animationSetup = Sprite_Animation.prototype.setup;
    Sprite_Animation.prototype.setup = function(target, animation) {
        animationSetup.apply(this, arguments);
        var label = spriteLabel(target);
        startCounter(this, '_duration', this._duration,
            'anim ' + (animation ? animation.id : '?') + (label ? ' ' + label : ''), 'animation');
        playingSprites.add(this);
    };

    var balloonSetup = Sprite_Balloon.prototype.setup;
    Sprite_Balloon.prototype.setup = function(balloonId) {
        balloonSetup.apply(this, arguments);
        startCounter(this, '_duration', this._duration, 'balloon ' + balloonId, 'balloon');
        playingSprites.add(this);
    };

    /* The target of a balloon is only known to the character sprite */
    var startBalloon = Sprite_Character.prototype.startBalloon;
    Sprite_Character.prototype.startBalloon = function() {
        startBalloon.apply(this, arguments);
        var balloon = this._balloonSprite;
        var info = balloon ? counterInfo(balloon, '_duration') : null;
        if (info)
            info.source += ' ' + characterLabel(this._character);
    };

    //-------------------------------------------------------------------------
    // Collecting the timers of a frame
    //-------------------------------------------------------------------------

    /* Lines of the frame: [left, total, kind, source], or [null, null, text]
     * for waits without a counter */
    var lines = [];

    function addCounter(object, field, kind, source) {
        if (!object)
            return;
        var counter = readCounter(object, field);
        if (!counter || counter.info.total <= 1)
            return;
        lines.push([counter.value, counter.info.total, counter.info.kind || kind,
            counter.info.source || source || '']);
    }

    function addText(text) {
        lines.push([null, null, text]);
    }

    function inBattle() {
        return window.Scene_Battle && SceneManager._scene instanceof Scene_Battle;
    }

    /* Events and characters of the map only run in the map scene */
    function onMap() {
        return window.Scene_Map && SceneManager._scene instanceof Scene_Map;
    }

    /* Root interpreters that run in this scene: [label prefix, interpreter] */
    function rootInterpreters() {
        var list = [];
        if (inBattle()) {
            if (window.$gameTroop && $gameTroop._interpreter)
                list.push($gameTroop._interpreter);
            return list;
        }
        if (!window.$gameMap || !onMap())
            return list;
        if ($gameMap._interpreter)
            list.push($gameMap._interpreter);
        $gameMap.events().forEach(function(event) {
            if (event._interpreter)
                list.push(event._interpreter);
        });
        ($gameMap._commonEvents || []).forEach(function(commonEvent) {
            if (commonEvent && commonEvent._interpreter)
                list.push(commonEvent._interpreter);
        });
        return list;
    }

    function waitModeText(interpreter) {
        var mode = interpreter._waitMode;
        var character = interpreter._character;
        if (mode === 'route' && character) {
            var route = character._moveRoute;
            var count = route ? route.list.length - 1 : 0;
            return 'route ' + characterLabel(character) + ' ' + Math.min(character._moveRouteIndex + 1, count) + '/' + count;
        }
        if ((mode === 'animation' || mode === 'balloon') && character)
            return mode + ' ' + characterLabel(character);
        if (mode === 'scroll' && window.$gameMap)
            return 'scroll ' + (Math.round($gameMap._scrollRest * 100) / 100) + ' tiles';
        if (mode === 'image')
            return 'images to load';
        return mode;
    }

    function collectInterpreters() {
        rootInterpreters().forEach(function(root) {
            if (!root.isRunning())
                return;
            /* A called common event runs in a child interpreter */
            var interpreter = root;
            var chain = '';
            while (interpreter._childInterpreter && interpreter._childInterpreter.isRunning()) {
                chain += interpreterLabel(interpreter, interpreter._index) + ' > ';
                interpreter = interpreter._childInterpreter;
            }
            /* Waits of 1 frame (e.g. in loops of parallel events) are not
             * shown */
            var counter = readCounter(interpreter, '_waitCount');
            if (counter && counter.info.total > 1) {
                var info = counter.info;
                lines.push([counter.value, info.total, info.kind || 'wait',
                    chain + (info.source || interpreterLabel(interpreter, interpreter._index))]);
            }
            if (interpreter._waitMode) {
                var where = waitModes.get(interpreter) || interpreterLabel(interpreter, interpreter._index);
                addText('waits for ' + waitModeText(interpreter) + '  ' + chain + where);
            }
        });
    }

    function characters() {
        var list = [];
        /* $dataMap is null while a map is loading */
        if (!window.$gamePlayer || !window.$gameMap || !window.$dataMap || !onMap())
            return list;
        list.push($gamePlayer);
        if ($gamePlayer.followers)
            list = list.concat($gamePlayer.followers()._data || []);
        return list.concat($gameMap.events());
    }

    function collectCharacters() {
        var steps = [];
        characters().forEach(function(character) {
            /* The line of a wait that started before loading a save is unknown */
            addCounter(character, '_waitCount', 'route wait', characterLabel(character) + ' ' + routeName(character) + ' ?');
            addCounter(character, '_jumpCount', 'jump', characterLabel(character));

            /* Autonomous movement: the next step of a random, approaching or
             * custom movement, when its frequency makes the event wait */
            if (window.Game_Event && character instanceof Game_Event && character._moveType > 0 &&
                !character._moveRouteForcing && !character._locked && !character.isMoving() &&
                !character.isJumping() && character.isNearTheScreen()) {
                var threshold = character.stopCountThreshold();
                if (threshold > 0) {
                    var left = Math.max(0, Math.floor(threshold - character._stopCount));
                    steps.push([left, threshold, 'next step', characterLabel(character) +
                        (character._moveType === 1 ? ' random' : character._moveType === 2 ? ' approach' : ' auto route')]);
                }
            }
        });
        steps.sort(function(a, b) { return a[0] - b[0]; });
        lines = lines.concat(steps);
    }

    function collectScreen() {
        var screen = window.$gameScreen;
        if (!screen)
            return;
        addCounter(screen, '_fadeOutDuration', 'Fadeout', 'screen');
        addCounter(screen, '_fadeInDuration', 'Fadein', 'screen');
        addCounter(screen, '_toneDuration', 'Tint Screen', 'screen');
        addCounter(screen, '_flashDuration', 'Flash', 'screen');
        addCounter(screen, '_shakeDuration', 'Shake', 'screen');
        addCounter(screen, '_zoomDuration', 'Zoom', 'screen');
        addCounter(screen, '_weatherDuration', 'Weather', 'screen');
        (screen._pictures || []).forEach(function(picture, i) {
            if (!picture)
                return;
            var id = (i > screen.maxPictures()) ? i - screen.maxPictures() : i;
            addCounter(picture, '_duration', 'Move Picture', 'picture ' + id);
            addCounter(picture, '_toneDuration', 'Tint Picture', 'picture ' + id);
        });
        if (window.$gameTimer && $gameTimer.isWorking())
            lines.push([$gameTimer._frames, null, 'Timer', Math.ceil($gameTimer._frames / 60) + ' s']);
    }

    function collectScene() {
        var scene = SceneManager._scene;
        if (!scene)
            return;
        addCounter(scene, '_fadeDuration', 'scene fade', scene.constructor.name);
        addCounter(scene, '_encounterEffectDuration', 'encounter', '');

        var message = scene._messageWindow;
        if (message && window.$gameMessage && $gameMessage.isBusy()) {
            addCounter(message, '_waitCount', 'text wait', 'message');
            if (message.pause)
                addText('message waits for input');
        }

        var log = scene._logWindow;
        if (log) {
            addCounter(log, '_waitCount', 'battle wait', 'battle log');
            if (log._waitMode)
                addText('battle waits for ' + log._waitMode);
        }

        if (window.Graphics && Graphics.isVideoPlaying && Graphics.isVideoPlaying() && Graphics._video) {
            var video = Graphics._video;
            lines.push([Math.round((video.duration - video.currentTime) * 60), Math.round(video.duration * 60), 'video', '']);
        }
    }

    function collectSprites() {
        playingSprites.forEach(function(sprite) {
            if (!sprite.isPlaying() || !sprite.parent) {
                playingSprites.delete(sprite);
                return;
            }
            addCounter(sprite, '_duration', '', '');
        });
    }

    function collect() {
        lines = [];
        collectInterpreters();
        collectScreen();
        collectScene();
        collectSprites();
        collectCharacters();
        return lines;
    }

    //-------------------------------------------------------------------------
    // Display
    //-------------------------------------------------------------------------

    function pad(text, width) {
        text = String(text);
        while (text.length < width)
            text = ' ' + text;
        return text;
    }

    function formatLine(line) {
        if (line[0] === null)
            return line[2];
        var count = pad(line[0], 4) + (line[1] !== null ? '/' + line[1] : '');
        var kind = line[2];
        while (kind.length < 10)
            kind += ' ';
        return pad(count, 9) + ' ' + kind + ' ' + line[3];
    }

    var overlay = null;
    var shownText = null;

    function createOverlay() {
        overlay = document.createElement('div');
        overlay.id = 'TimerDisplay';
        var style = overlay.style;
        style.position = 'absolute';
        style.zIndex = 20;
        style.pointerEvents = 'none';
        style.whiteSpace = 'pre';
        style.font = '11px monospace';
        style.lineHeight = '13px';
        style.color = '#fff';
        style.background = 'rgba(0, 0, 0, 0.6)';
        style.padding = '2px 4px';
        style.maxWidth = '380px';
        style.overflow = 'hidden';
        document.body.appendChild(overlay);
    }

    function showFrame(text) {
        var canvas = Graphics._canvas;
        if (!canvas)
            return;
        if (!overlay)
            createOverlay();
        overlay.style.top = (canvas.offsetTop + TOP) + 'px';
        overlay.style.left = canvas.offsetLeft + 'px';
        overlay.style.display = text ? '' : 'none';
        if (text !== shownText) {
            overlay.textContent = text;
            shownText = text;
        }
    }

    //-------------------------------------------------------------------------
    // Frames
    //-------------------------------------------------------------------------

    var frameCount = 0;

    function logFrame(formatted) {
        if (logFd === null || formatted.length === 0)
            return;
        var scene = SceneManager._scene ? SceneManager._scene.constructor.name : '-';
        var map = window.$gameMap ? $gameMap.mapId() : 0;
        var text = 'update ' + frameCount + ' ' + scene + ' map ' + map + '\n  ' + formatted.join('\n  ') + '\n';
        try {
            fs.writeSync(logFd, text);
        } catch (e) {
        }
    }

    /* One call of SceneManager.update per frame: the display shows the
     * timers at the end of it */
    var sceneManagerUpdate = SceneManager.update;
    SceneManager.update = function() {
        sceneManagerUpdate.apply(this, arguments);
        frameCount++;
        var formatted;
        try {
            formatted = collect().map(formatLine);
        } catch (e) {
            formatted = ['timer display error: ' + e.message];
        }
        logFrame(formatted);
        var shown = formatted.slice(0, MAX_LINES);
        if (formatted.length > MAX_LINES)
            shown.push('+' + (formatted.length - MAX_LINES) + ' more');
        showFrame(shown.join('\n'));
    };
})();
