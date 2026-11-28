//=============================================================================
// TAS Display: changes (key 4)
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
// Environment variables:
//   CHANGE_LOG      file to which every change is written
//   CHANGE_IGNORE   switches and variables not to show (still logged), e.g.
//                   "V12,V13,S500"
//=============================================================================

(function() {
    'use strict';

    var MAX_LINES = 12;

    var log = TasDisplay.logger('CHANGE_LOG');

    var ignored = {};
    (TasDisplay.env('CHANGE_IGNORE', '')).split(',').forEach(function(key) {
        key = key.trim().toUpperCase();
        if (key)
            ignored[key] = true;
    });

    //-------------------------------------------------------------------------
    // Sources
    //-------------------------------------------------------------------------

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
        var sites = TasDisplay.callerSites(skip);
        var i = 0;
        while (i < sites.length && skippedFunctions[sites[i].getFunctionName()])
            i++;
        if (i >= sites.length)
            return '?';
        /* Code of a Script command runs in eval() */
        var name = TasDisplay.siteName(sites[i]);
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
        var chain = TasDisplay.contextChain();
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

    /* The changes are compared also while hidden */
    function update(shown) {
        frameCount++;
        compareFrame();
        return shown ? frameLines() : [];
    }

    TasDisplay.register({ id: 'changes', key: 4, title: 'changes', area: 'bottom', update: update });
})();
