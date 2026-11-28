//=============================================================================
// Change Tracker
//-----------------------------------------------------------------------------
// Shows on screen which switches, variables and self switches changed, with
// the old and new value and the source of the change, named as in the RNG
// tracer mod:
//   ev 12,1,23        map event 12, page 1, line 23 of its commands
//   CE 104,7          common event 104, line 7
//   troop 5,2,3       battle event of troop 5, page 2, line 3
//   ev 3,1,5 > CE 104,7  common event 104 called at ev 3,1,5
//   text ev 12,1,23   message added by the command at ev 12,1,23
//   ev 12 move        autonomous movement of map event 12
//   ev 12 route 4     command 4 of a move route of event 12
// followed by the event command that changed the value ("Control
// Switches", "Control Variables", "Control Self Switch", "Script") or else
// the name of the function, e.g. "Game_Party.gainItem". A change without a
// source ("?") was written without setValue(), e.g. by a plugin.
//
// The changes of the current frame are shown first, marked "now", then the
// latest earlier changes, with how many frames ago ("-12f"). A switch or
// variable that changed several times shows once, with its latest change
// and how many times it changed ("x37").
//
// Lines look like
//   now    V 1073 Watering_Decay   24 > 25    ev 21,3,150 > CE 422,21 Control Variables
//   -12f   S 1140 [BREAKTIME CHAT] off > on   ev 34,2,4 Control Switches
//   -40f   self 124,34,A           off > on   ev 34,2,22 Control Self Switch
//
// The plugin only reads the game, so movies sync with and without it.
//
// Environment variables:
//   CHANGE_LOG      file to which every change is written
//   CHANGE_IGNORE   switches and variables not to show (still logged), e.g.
//                   "V12,V13,S500"
//=============================================================================

(function() {
    'use strict';

    var MAX_LINES = 14;

    /* Distance of the display from the bottom of the screen, as a part of
     * the screen height */
    var BOTTOM = 0.98;

    //-------------------------------------------------------------------------
    // Files
    //-------------------------------------------------------------------------

    var fs = null;
    try {
        fs = process.mainModule.require('fs');
    } catch (e) {
        fs = null;
    }

    function env(name) {
        return (typeof process !== 'undefined') ? process.env[name] : undefined;
    }

    var logFd = null;
    try {
        if (fs && env('CHANGE_LOG'))
            logFd = fs.openSync(env('CHANGE_LOG'), 'a');
    } catch (e) {
        logFd = null;
    }

    function log(text) {
        if (logFd === null)
            return;
        try {
            fs.writeSync(logFd, text + '\n');
        } catch (e) {
        }
    }

    var ignored = {};
    (env('CHANGE_IGNORE') || '').split(',').forEach(function(key) {
        key = key.trim().toUpperCase();
        if (key)
            ignored[key] = true;
    });

    //-------------------------------------------------------------------------
    // Sources
    //-------------------------------------------------------------------------

    /* Context of the changes: a stack of labels for the interpreter commands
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

    /* Messages run after the command that added their text */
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

    /* Name of the function that changed the value, skipping the setters
     * and the helpers that only call them */
    var skippedFunctions = {
        'Game_Switches.setValue': true, 'Game_Variables.setValue': true,
        'Game_SelfSwitches.setValue': true, 'Game_Interpreter.operateVariable': true
    };
    /* The event commands that change switches and variables */
    var commandNames = {
        'Game_Interpreter.command121': 'Control Switches',
        'Game_Interpreter.command122': 'Control Variables',
        'Game_Interpreter.command123': 'Control Self Switch'
    };

    function callerName(skip) {
        var prepare = Error.prepareStackTrace;
        var limit = Error.stackTraceLimit;
        var sites;
        try {
            Error.prepareStackTrace = function(error, s) { return s; };
            Error.stackTraceLimit = 12;
            var holder = {};
            Error.captureStackTrace(holder, skip);
            sites = holder.stack;
        } finally {
            Error.prepareStackTrace = prepare;
            Error.stackTraceLimit = limit;
        }
        if (!Array.isArray(sites))
            return '?';
        var i = 0;
        while (i < sites.length && skippedFunctions[sites[i].getFunctionName()])
            i++;
        if (i >= sites.length)
            return '?';
        /* Code of a Script command runs in eval() */
        var name = siteName(sites[i]);
        if (name === 'eval')
            return 'Script';
        return commandNames[name] || name;
    }

    //-------------------------------------------------------------------------
    // Changes
    //-------------------------------------------------------------------------

    var frameCount = 0;

    /* Latest change of each switch, variable or self switch, by key ("S 25",
     * "V 341", "self 124,5,A"): { key, name, from, to, source, frame, count } */
    var changes = new Map();

    /* Source of the changes made through setValue() since the last frame, by
     * key: the comparison of the values at the end of the frame finds the
     * change, and takes its source from here */
    var pendingSources = new Map();

    function valueText(value) {
        if (value === true)
            return 'on';
        if (value === false || value === undefined || value === null)
            return (value === false || value === undefined) ? 'off' : 'null';
        if (typeof value === 'number')
            return String(Math.round(value * 1000) / 1000);
        if (typeof value === 'string')
            return JSON.stringify(value.length > 20 ? value.substring(0, 20) + '...' : value);
        try {
            var text = JSON.stringify(value);
            return text.length > 24 ? text.substring(0, 24) + '...' : text;
        } catch (e) {
            return String(value);
        }
    }

    function recordSource(key) {
        var chain = contextChain();
        var name = callerName(recordSource);
        pendingSources.set(key, (chain ? chain + ' ' : '') + name);
    }

    var switchesSetValue = Game_Switches.prototype.setValue;
    Game_Switches.prototype.setValue = function(switchId) {
        if (this === window.$gameSwitches)
            recordSource('S ' + switchId);
        return switchesSetValue.apply(this, arguments);
    };

    var variablesSetValue = Game_Variables.prototype.setValue;
    Game_Variables.prototype.setValue = function(variableId) {
        if (this === window.$gameVariables)
            recordSource('V ' + variableId);
        return variablesSetValue.apply(this, arguments);
    };

    var selfSwitchesSetValue = Game_SelfSwitches.prototype.setValue;
    Game_SelfSwitches.prototype.setValue = function(key) {
        if (this === window.$gameSelfSwitches)
            recordSource('self ' + key.join(','));
        return selfSwitchesSetValue.apply(this, arguments);
    };

    function addChange(key, name, from, to) {
        var source = pendingSources.get(key) || '?';
        var change = changes.get(key);
        var count = change ? change.count + 1 : 1;
        /* The original value of a change that was undone in the same
         * frame stays */
        changes.set(key, { key: key, name: name, from: from, to: to, source: source, frame: frameCount, count: count });
        log('update ' + frameCount + ' ' + key + (name ? ' ' + name : '') + ': ' + valueText(from) + ' > ' + valueText(to) + '  ' + source);
    }

    /* Values at the end of the previous frame, and the objects they belong
     * to: loading a save replaces them */
    var snapshot = null;

    function takeSnapshot() {
        return {
            switches: window.$gameSwitches,
            variables: window.$gameVariables,
            selfSwitches: window.$gameSelfSwitches,
            switchData: $gameSwitches._data.slice(),
            variableData: $gameVariables._data.slice(),
            selfData: Object.assign({}, $gameSelfSwitches._data)
        };
    }

    function switchName(id) {
        return (window.$dataSystem && $dataSystem.switches[id]) || '';
    }

    function variableName(id) {
        return (window.$dataSystem && $dataSystem.variables[id]) || '';
    }

    function compareArrays(before, after, prefix, nameOf, empty) {
        var length = Math.max(before.length, after.length);
        for (var id = 1; id < length; id++) {
            var from = before[id];
            var to = after[id];
            if (from === to)
                continue;
            /* An entry that was never set is false or 0 to the game */
            if ((from === undefined || from === null) && to === empty)
                continue;
            if ((to === undefined || to === null) && from === empty)
                continue;
            addChange(prefix + ' ' + id, nameOf(id), (from === undefined || from === null) ? empty : from,
                (to === undefined || to === null) ? empty : to);
        }
    }

    function compareFrame() {
        if (!window.$gameSwitches || !window.$gameVariables || !window.$gameSelfSwitches) {
            snapshot = null;
            return;
        }
        if (!snapshot || snapshot.switches !== $gameSwitches || snapshot.variables !== $gameVariables ||
            snapshot.selfSwitches !== $gameSelfSwitches) {
            /* New game or loaded save: everything is new */
            if (snapshot)
                log('update ' + frameCount + ' new game or loaded save');
            snapshot = takeSnapshot();
            pendingSources.clear();
            return;
        }
        compareArrays(snapshot.switchData, $gameSwitches._data, 'S', switchName, false);
        compareArrays(snapshot.variableData, $gameVariables._data, 'V', variableName, 0);
        var before = snapshot.selfData;
        var after = $gameSelfSwitches._data;
        var keys = {};
        Object.keys(before).forEach(function(k) { keys[k] = true; });
        Object.keys(after).forEach(function(k) { keys[k] = true; });
        Object.keys(keys).forEach(function(k) {
            if (!!before[k] !== !!after[k])
                addChange('self ' + k, '', !!before[k], !!after[k]);
        });
        pendingSources.clear();
        snapshot = takeSnapshot();
    }

    //-------------------------------------------------------------------------
    // Display
    //-------------------------------------------------------------------------

    function pad(text, width) {
        text = String(text);
        while (text.length < width)
            text += ' ';
        return text;
    }

    function ignoredKey(key) {
        return !!ignored[key.replace(' ', '').toUpperCase()];
    }

    function frameLines() {
        var list = Array.from(changes.values()).filter(function(change) {
            return !ignoredKey(change.key);
        });
        list.sort(function(a, b) { return b.frame - a.frame; });
        var lines = list.slice(0, MAX_LINES).map(function(change) {
            var age = frameCount - change.frame;
            var when = (age === 0) ? 'now' : '-' + age + 'f';
            var label = change.key + (change.name ? ' ' + change.name : '');
            if (label.length > 26)
                label = label.substring(0, 25) + '~';
            var values = valueText(change.from) + ' > ' + valueText(change.to);
            if (change.count > 1)
                values += ' x' + change.count;
            return pad(when, 7) + pad(label, 27) + pad(values, 14) + ' ' + change.source;
        });
        if (list.length > MAX_LINES)
            lines.push('+' + (list.length - MAX_LINES) + ' older changes');
        return lines;
    }

    var overlay = null;
    var shownText = null;

    function createOverlay() {
        overlay = document.createElement('div');
        overlay.id = 'ChangeTracker';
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
        style.maxWidth = '620px';
        style.overflow = 'hidden';
        style.transform = 'translateY(-100%)';
        document.body.appendChild(overlay);
    }

    function showFrame(text) {
        var canvas = Graphics._canvas;
        if (!canvas)
            return;
        if (!overlay)
            createOverlay();
        overlay.style.top = (canvas.offsetTop + canvas.offsetHeight * BOTTOM) + 'px';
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

    /* One call of SceneManager.update per frame: the changes of that update,
     * and of what ran since the previous one */
    var sceneManagerUpdate = SceneManager.update;
    SceneManager.update = function() {
        sceneManagerUpdate.apply(this, arguments);
        frameCount++;
        var text;
        try {
            compareFrame();
            text = frameLines().join('\n');
        } catch (e) {
            text = 'change tracker error: ' + e.message;
        }
        showFrame(text);
    };
})();
