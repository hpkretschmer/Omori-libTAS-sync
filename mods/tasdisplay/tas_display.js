//=============================================================================
// TAS Display: core
//-----------------------------------------------------------------------------
// Shows information for TASing on top of the game, in boxes that each
// component of the mod fills:
//   1  general information (map, position, click, temporary variables, lag)
//   2  RNG tracer (calls of Math.random and their sources, prediction)
//   3  timers (waits of events, move routes, the screen, messages, battles)
//   4  changes (switches, variables and self switches, with their sources)
//   5  battle forecast (hit, crit and damage of actions)
//   6  see-through fades (draws screen fades at part of their strength)
// The digit keys toggle the components, 0 toggles all of them. The keys are
// inputs of the game, so they are recorded in the movie, and loading a
// savestate also restores which components are shown. The game does not
// use the digit keys, except to type a name.
//
// The environment variable TAS_DISPLAY sets which components are shown at
// first, e.g. "info,rng,timers" (default: all), by their names:
// info, rng, timers, changes, battle, fades.
//
// The boxes stay clear of the on-screen display of libTAS: the frame
// counter (top left), RAM watches (top right), inputs (bottom left) and
// messages (bottom right).
//
// This file has what the components share: the frame update, the layout,
// the hotkeys, files, and the names of the sources of changes ("ev
// 12,1,23", "CE 104,7", ...). The mod only reads the game (except the
// hotkey of the RNG tracer that calls Math.random, Shift+G; the see-through
// fades only change how fades are drawn), so movies sync with and without
// it.
//=============================================================================

window.TasDisplay = (function() {
    'use strict';

    /* Space kept free for the OSD of libTAS, in pixels of the window: the
     * frame counter with the menu bar (top) and the inputs (bottom) */
    var OSD_TOP = 80;
    var OSD_BOTTOM = 50;

    /* Part of the space between them for the top boxes, the rest is for the
     * bottom boxes */
    var TOP_PART = 0.55;

    var GAP = 4;

    //-------------------------------------------------------------------------
    // Files
    //-------------------------------------------------------------------------

    /* Node's own fs: OneLoader gives plugins a require of its own, with a
     * fs that only reads the game files */
    var fs = null;
    var path = null;
    var gameFolder = '.';
    try {
        fs = process.mainModule.require('fs');
        path = process.mainModule.require('path');
        /* The main module is www/index.html */
        gameFolder = path.dirname(path.dirname(process.mainModule.filename));
    } catch (e) {
        fs = null;
    }

    function env(name, defaultValue) {
        var value = (typeof process !== 'undefined') ? process.env[name] : undefined;
        return value ? value : defaultValue;
    }

    /* A function that appends lines to the file in the environment variable
     * `name`, or that does nothing without it */
    function logger(name) {
        var fd = null;
        try {
            if (fs && env(name))
                fd = fs.openSync(env(name), 'a');
        } catch (e) {
            fd = null;
        }
        var write = function(text) {
            if (fd === null)
                return;
            try {
                fs.writeSync(fd, text + '\n');
            } catch (e) {
            }
        };
        write.enabled = (fd !== null);
        return write;
    }

    //-------------------------------------------------------------------------
    // Sources
    //-------------------------------------------------------------------------

    /* Context of what runs: a stack of labels for the interpreter commands
     * and movements that are running */
    var contexts = [];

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

    function contextChain() {
        return contexts.join(' > ');
    }

    /* Runs `fn` with the label of `labelOf(self)` as context */
    function withContext(owner, name, labelOf) {
        var original = owner[name];
        owner[name] = function() {
            contexts.push(labelOf(this));
            try {
                return original.apply(this, arguments);
            } finally {
                contexts.pop();
            }
        };
    }

    withContext(Game_Interpreter.prototype, 'executeCommand', function(interpreter) {
        return interpreterLabel(interpreter, interpreter._index + 1);
    });

    /* A common event called by an event runs in a child interpreter, after
     * the line of the call, so it shows as "ev 12,1,5 > CE 104,7" */
    withContext(Game_Interpreter.prototype, 'updateChild', function(interpreter) {
        return interpreterLabel(interpreter, interpreter._index);
    });

    /* Messages run after the command that added their text, as "text"
     * with the source of that command (kept here, not in the game objects,
     * which are saved) */
    var textSource = '';
    var gameMessageAdd = Game_Message.prototype.add;
    Game_Message.prototype.add = function() {
        textSource = contextChain();
        return gameMessageAdd.apply(this, arguments);
    };
    withContext(Window_Message.prototype, 'update', function() {
        return 'text' + (textSource ? ' ' + textSource : '');
    });
    withContext(Game_Event.prototype, 'updateSelfMovement', function(event) {
        return characterLabel(event) + ' move';
    });
    withContext(Game_Character.prototype, 'processMoveCommand', function(character) {
        return characterLabel(character) + ' route ' + (character._moveRouteIndex + 1);
    });

    /* Name of a stack frame, with the file and line if it has no name */
    function siteName(site) {
        var name = site.getFunctionName();
        if (name)
            return name;
        var file = site.getFileName() || '';
        file = decodeURIComponent(file.substring(file.lastIndexOf('/') + 1));
        return '(anonymous) ' + file + ':' + site.getLineNumber();
    }

    /* The stack frames of the callers of `below` (a function on the stack) */
    function callerSites(below) {
        var prepare = Error.prepareStackTrace;
        var limit = Error.stackTraceLimit;
        var sites;
        try {
            Error.prepareStackTrace = function(error, s) { return s; };
            Error.stackTraceLimit = 12;
            var holder = {};
            Error.captureStackTrace(holder, below);
            sites = holder.stack;
        } finally {
            Error.prepareStackTrace = prepare;
            Error.stackTraceLimit = limit;
        }
        return Array.isArray(sites) ? sites : [];
    }

    //-------------------------------------------------------------------------
    // Components and hotkeys
    //-------------------------------------------------------------------------

    /* Components in the order of their update, which is also their order in
     * their area of the screen: { id, key, title, area ('left', 'right' or
     * 'bottom'), update(), lines() } */
    var components = [];

    var shownIds = {};
    var initial = env('TAS_DISPLAY', '');
    var showAll = !initial;
    initial.split(',').forEach(function(id) {
        id = id.trim().toLowerCase();
        if (id)
            shownIds[id] = true;
    });

    function register(component) {
        component.shown = showAll || !!shownIds[component.id];
        components.push(component);
    }

    /* Message about the hotkeys, shown for a while after one is pressed */
    var notice = '';
    var noticeUntil = 0;
    var frameCount = 0;

    /* The keys, with the shown components in brackets */
    function legend() {
        var sorted = components.slice().sort(function(a, b) { return a.key - b.key; });
        return sorted.map(function(c) {
            var text = c.key + ' ' + c.title;
            return c.shown ? '[' + text + ']' : text;
        }).join(' ') + ' 0 all';
    }

    document.addEventListener('keydown', function(event) {
        if (event.repeat || event.ctrlKey || event.altKey || event.metaKey || event.shiftKey)
            return;
        var key = event.keyCode - 48;
        if (key < 0 || key > 9)
            return;
        if (key === 0) {
            var anyShown = components.some(function(c) { return c.shown; });
            components.forEach(function(c) { c.shown = !anyShown; });
        } else {
            var component = components.find(function(c) { return c.key === key; });
            if (!component)
                return;
            component.shown = !component.shown;
        }
        notice = legend();
        noticeUntil = frameCount + 180;
    });

    //-------------------------------------------------------------------------
    // Display
    //-------------------------------------------------------------------------

    var areas = null;

    function createArea(name) {
        var area = document.createElement('div');
        area.id = 'TasDisplay_' + name;
        var style = area.style;
        style.position = 'absolute';
        style.zIndex = 20;
        style.pointerEvents = 'none';
        style.display = 'flex';
        style.flexDirection = 'column';
        style.gap = GAP + 'px';
        style.overflow = 'hidden';
        if (name === 'right')
            style.alignItems = 'flex-end';
        else
            style.alignItems = 'flex-start';
        if (name === 'bottom')
            style.justifyContent = 'flex-end';
        document.body.appendChild(area);
        return area;
    }

    function createBox() {
        var box = document.createElement('div');
        var style = box.style;
        style.whiteSpace = 'pre';
        style.font = '11px monospace';
        style.lineHeight = '13px';
        style.color = '#fff';
        style.background = 'rgba(0, 0, 0, 0.6)';
        style.padding = '2px 4px';
        style.overflow = 'hidden';
        /* Not wider than its area: long lines are cut at the right end
         * (a right-aligned box would otherwise lose the start of its lines) */
        style.maxWidth = '100%';
        style.boxSizing = 'border-box';
        style.textOverflow = 'ellipsis';
        style.flexShrink = '0';
        box.shownText = null;
        return box;
    }

    /* Places the areas in the canvas, clear of the OSD of libTAS (which is
     * in pixels of the window) */
    function placeAreas() {
        var canvas = Graphics._canvas;
        if (!canvas)
            return false;
        if (!areas)
            areas = { left: createArea('left'), right: createArea('right'), bottom: createArea('bottom') };
        var height = window.innerHeight;
        var top = Math.max(OSD_TOP, canvas.offsetTop);
        var bottom = Math.min(height - OSD_BOTTOM, canvas.offsetTop + canvas.offsetHeight);
        var split = Math.round(top + (bottom - top) * TOP_PART);
        var left = canvas.offsetLeft;
        var width = canvas.offsetWidth;

        var l = areas.left.style;
        l.left = left + 'px';
        l.top = top + 'px';
        l.maxHeight = (split - top - GAP) + 'px';
        l.maxWidth = Math.round(width * 0.62) + 'px';

        var r = areas.right.style;
        r.right = (window.innerWidth - left - width) + 'px';
        r.top = top + 'px';
        r.maxHeight = (split - top - GAP) + 'px';
        r.maxWidth = Math.round(width * 0.62) + 'px';

        var b = areas.bottom.style;
        b.left = left + 'px';
        b.top = split + 'px';
        b.height = (bottom - split) + 'px';
        b.maxWidth = width + 'px';
        return true;
    }

    function showComponent(component, lines) {
        if (!component.box) {
            component.box = createBox();
            areas[component.area].appendChild(component.box);
        }
        var box = component.box;
        var text = lines.join('\n');
        box.style.display = text ? '' : 'none';
        if (text !== box.shownText) {
            box.textContent = text;
            box.shownText = text;
        }
    }

    /* One call of SceneManager.update per frame: the components show what
     * happened in that update, and since the previous one */
    var sceneManagerUpdate = SceneManager.update;
    SceneManager.update = function() {
        sceneManagerUpdate.apply(this, arguments);
        frameCount++;
        var placed = placeAreas();
        components.forEach(function(component) {
            var lines;
            try {
                /* Components update also while hidden (e.g. to count) */
                lines = component.update(component.shown) || [];
            } catch (e) {
                lines = [component.title + ' error: ' + e.message];
            }
            if (component.id === 'info' && notice && frameCount < noticeUntil)
                lines = [notice].concat(lines);
            if (placed)
                showComponent(component, component.shown ? lines : []);
        });
        /* The legend, while all components are hidden */
        if (placed && notice && frameCount < noticeUntil && !components[0].shown)
            showComponent(components[0], [notice]);
    };

    return {
        fs: fs,
        path: path,
        gameFolder: gameFolder,
        env: env,
        logger: logger,
        contexts: contexts,
        contextChain: contextChain,
        interpreterLabel: interpreterLabel,
        characterLabel: characterLabel,
        siteName: siteName,
        callerSites: callerSites,
        register: register,
        frameCount: function() { return frameCount; }
    };
})();
