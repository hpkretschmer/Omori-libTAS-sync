//=============================================================================
// Battle Forecast
//-----------------------------------------------------------------------------
// Shows in battles what the random numbers will do to an action: whether it
// hits, misses, is evaded or crits, and its damage, from the values that the
// RNG tracer mod predicts. Also the chances and the minimum and maximum
// damage, with and without a critical hit.
//
// Needs the RNG tracer mod (rngtracer), which predicts Math.random from the
// seed that the libTAS fork gives V8.
//
// While an action runs (from its start until its end), each line is the
// outcome for one target, in the order the game rolls them, e.g.
//     OMORI Attack > SPROUT MOLE  hit 95% eva 5% crit 5%
//       #132  HIT 19   dmg 17-21  crit 27-32
// After the action hits a target, the forecast is compared with the result:
// a wrong forecast is shown ("forecast was ..."), and written to the log.
//
// While a command is chosen, the action is not started yet, and enemy AI and
// turn order roll random numbers first, so the forecast shows the outcome if
// the action started at each of the next random numbers, from the next one:
//       from #132: 19 C28 M 16 E 18 ...
// with the damage of a hit, C for a critical hit, M for a miss, E for an
// evasion, R for a magic reflection and X for a counter attack.
//
// The rolls are those of the game: magic reflection and counter attack
// (BattleManager.invokeAction of YEP_BattleEngineCore), hit, evasion and
// critical hit (Game_Action.apply), then the damage (Game_Action.
// makeDamageValue with its variance), then the random numbers of the effects
// (adding and removing states, debuffs). The damage is computed by the
// game's own functions, with Math.random returning the predicted values, and
// a copy of the target's result. Damage formulas that change the game (e.g.
// "$gameVariables.setValue(...)") are not run: their damage shows as "?".
//
// The plugin does not change the random numbers or the game, so movies sync
// with and without it.
//
// Environment variable:
//   BATTLE_LOG   file to which each hit target is written, with the
//                forecast and the result, and the forecast while commands
//                are chosen (when it changes), and errors of the page
//=============================================================================

(function() {
    'use strict';

    /* Outcomes shown for the next random numbers while choosing commands */
    var OFFSETS = 10;

    /* Bottom of the display, as a part of the screen height: above the
     * energy bar and the portraits of the battle screen, below the displays
     * of the other mods at the top */
    var BOTTOM = 0.76;

    //-------------------------------------------------------------------------
    // Files
    //-------------------------------------------------------------------------

    var fs = null;
    try {
        fs = process.mainModule.require('fs');
    } catch (e) {
        fs = null;
    }

    var logFd = null;
    try {
        var logFile = (typeof process !== 'undefined') ? process.env.BATTLE_LOG : undefined;
        if (fs && logFile)
            logFd = fs.openSync(logFile, 'a');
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

    if (logFd !== null) {
        window.addEventListener('error', function(event) {
            log('page error: ' + event.message + ' at ' + event.filename + ':' + event.lineno +
                (event.error && event.error.stack ? '\n' + event.error.stack : ''));
        });
    }

    //-------------------------------------------------------------------------
    // Random numbers
    //-------------------------------------------------------------------------

    function tracer() {
        return window.RngTracer || null;
    }

    /* A cursor on the predicted values from `index` */
    function Rolls(index) {
        this.start = index;
        this.index = index;
        this.values = [];
    }

    Rolls.prototype.next = function() {
        var i = this.index - this.start;
        if (i >= this.values.length) {
            var more = tracer().predict(this.start + this.values.length, 64);
            if (!more)
                throw new Error('no prediction');
            this.values = this.values.concat(more);
        }
        this.index++;
        return this.values[i];
    };

    /* A cursor that always returns the same value, for the minimum and
     * maximum damage */
    function FixedRolls(value) {
        this.value = value;
    }

    FixedRolls.prototype.next = function() {
        return this.value;
    };

    //-------------------------------------------------------------------------
    // Damage
    //-------------------------------------------------------------------------

    /* Functions that damage formulas may call without changing the game */
    var safeCalls = {
        'if': true, isStateAffected: true, isAnyEmotionAffected: true, actorId: true,
        actor: true, enemyId: true, isActor: true, isEnemy: true, value: true,
        param: true, elementRate: true, hpRate: true, mpRate: true, isDead: true,
        isAlive: true, contains: true, floor: true, ceil: true, round: true,
        max: true, min: true, abs: true, random: true, randomInt: true
    };

    var formulaSafety = new Map();

    /* Whether the damage formula only computes. Custom formulas (YEP
     * notetags) may assign `value` and their own variables. */
    function formulaIsSafe(item) {
        var formula = item.damage.formula || '';
        var safe = formulaSafety.get(formula);
        if (safe !== undefined)
            return safe;
        safe = !/\+\+|--/.test(formula);
        var call = /([A-Za-z_$][\w$]*)\s*\(/g;
        var match;
        while (safe && (match = call.exec(formula)))
            safe = !!safeCalls[match[1]];
        /* Assignments, without comparisons */
        var assignment = /([\w$.\]\[]*)\s*([+\-*\/%]?)=(?!=)/g;
        var rest = formula.replace(/[=!<>]==?/g, '  ');
        while (safe && (match = assignment.exec(rest))) {
            var name = match[1];
            safe = (name === 'value') || /^var\s/.test(rest.substring(Math.max(0, match.index - 4), match.index + name.length));
        }
        formulaSafety.set(formula, safe);
        return safe;
    }

    /* Errors of formulas, logged once per item */
    var loggedErrors = new Set();
    function logError(item, e) {
        var key = item.name + ':' + e.message;
        if (loggedErrors.has(key))
            return;
        loggedErrors.add(key);
        log('error in the damage of ' + item.name + ': ' + e.message + '  formula: ' + item.damage.formula);
    }

    /* Damage of `action` on `target` with the random numbers of `rolls`, or
     * null if the formula is not run. Returns [damage, critical], as the
     * game may force or forbid a critical hit. */
    function damageWith(action, target, critical, rolls) {
        var item = action.item();
        if (!formulaIsSafe(item))
            return null;
        var random = Math.random;
        var result = target._result;
        var copy = Object.create(Game_ActionResult.prototype);
        if (result)
            Object.assign(copy, result);
        target._result = copy;
        Math.random = function() {
            return rolls.next();
        };
        /* YEP shows errors of formulas by opening the developer tools */
        var util = window.Yanfly && Yanfly.Util;
        var displayError = util ? util.displayError : null;
        if (util) {
            util.displayError = function(e) {
                throw e;
            };
        }
        try {
            var damage = action.makeDamageValue(target, critical);
            return [damage, !!copy.critical];
        } catch (e) {
            if (e.message === 'no prediction')
                throw e;
            logError(item, e);
            return null;
        } finally {
            Math.random = random;
            target._result = result;
            if (util)
                util.displayError = displayError;
        }
    }

    /* Minimum and maximum damage, as text */
    function damageRange(action, target, critical) {
        var low = damageWith(action, target, critical, new FixedRolls(0));
        var high = damageWith(action, target, critical, new FixedRolls(1 - Math.pow(2, -52)));
        if (!low || !high)
            return '?';
        var min = Math.min(low[0], high[0]);
        var max = Math.max(low[0], high[0]);
        return min === max ? String(min) : min + '-' + max;
    }

    //-------------------------------------------------------------------------
    // Outcomes
    //-------------------------------------------------------------------------

    /* Number of random numbers that the effects of the item roll on a hit
     * target: each state to add (with the attack states of the subject for
     * "Normal Attack"), state to remove and debuff */
    function effectRolls(action) {
        var count = 0;
        action.item().effects.forEach(function(effect) {
            if (effect.code === Game_Action.EFFECT_ADD_STATE) {
                if (effect.dataId === 0)
                    count += action.subject().attackStates().length;
                else
                    count += 1;
            } else if (effect.code === Game_Action.EFFECT_REMOVE_STATE ||
                       effect.code === Game_Action.EFFECT_ADD_DEBUFF) {
                count += 1;
            }
        });
        return count;
    }

    /* Outcome of `action` on `target` with the random numbers of `rolls`
     * (which it advances): { kind, damage, critical } with kind 'hit',
     * 'miss', 'evade', 'reflect', 'counter' or 'none' (no effect) */
    function outcome(action, target, rolls) {
        if (rolls.next() < action.itemMrf(target))
            return { kind: 'reflect' };
        if (rolls.next() < action.itemCnt(target))
            return { kind: 'counter' };
        if (!action.testApply(target))
            return { kind: 'none' };
        if (rolls.next() >= action.itemHit(target))
            return { kind: 'miss' };
        if (rolls.next() < action.itemEva(target))
            return { kind: 'evade' };
        var result = { kind: 'hit', damage: null, critical: false };
        if (action.item().damage.type > 0) {
            result.critical = rolls.next() < action.itemCri(target);
            var damage = damageWith(action, target, result.critical, rolls);
            if (damage) {
                result.damage = damage[0];
                result.critical = damage[1];
            } else {
                result.unknown = true;
            }
        }
        for (var i = effectRolls(action); i > 0; i--)
            rolls.next();
        return result;
    }

    function outcomeText(o) {
        switch (o.kind) {
            case 'reflect': return 'REFLECTED';
            case 'counter': return 'COUNTERED';
            case 'none': return 'NO EFFECT';
            case 'miss': return 'MISS';
            case 'evade': return 'EVADED';
        }
        var text = o.critical ? 'CRIT' : 'HIT';
        if (o.damage !== null && o.damage !== undefined)
            text += ' ' + o.damage;
        else if (o.unknown)
            text += ' ?';
        return text;
    }

    function shortText(o) {
        switch (o.kind) {
            case 'reflect': return 'R';
            case 'counter': return 'X';
            case 'none': return '-';
            case 'miss': return 'M';
            case 'evade': return 'E';
        }
        var damage = (o.damage !== null && o.damage !== undefined) ? String(o.damage) : (o.unknown ? '?' : 'hit');
        return (o.critical ? 'C' : '') + damage;
    }

    function percent(rate) {
        return Math.round(Math.max(0, Math.min(1, rate)) * 100) + '%';
    }

    /* Chances and damage of `action` on `target` */
    function statsText(action, target) {
        var parts = ['hit ' + percent(action.itemHit(target))];
        var eva = action.itemEva(target);
        if (eva > 0)
            parts.push('eva ' + percent(eva));
        if (action.item().damage.type > 0) {
            parts.push('crit ' + percent(action.itemCri(target)));
            parts.push('dmg ' + damageRange(action, target, false));
            if (action.item().damage.critical)
                parts.push('crit ' + damageRange(action, target, true));
        }
        if (action.itemCnt(target) > 0)
            parts.push('counter ' + percent(action.itemCnt(target)));
        if (action.itemMrf(target) > 0)
            parts.push('reflect ' + percent(action.itemMrf(target)));
        return parts.join('  ');
    }

    function battlerName(battler) {
        return battler && battler.name ? battler.name() : '?';
    }

    function actionTitle(action) {
        var item = action.item();
        return battlerName(action.subject()) + ' ' + (item ? item.name : '?');
    }

    //-------------------------------------------------------------------------
    // The running action
    //-------------------------------------------------------------------------

    /* Targets of the running action that were not hit yet */
    var running = null;

    /* Last wrong forecast, shown for a while */
    var wrongText = '';
    var wrongUntil = 0;
    var frameCount = 0;

    var startAction = BattleManager.startAction;
    BattleManager.startAction = function() {
        startAction.apply(this, arguments);
        running = null;
        if (this._action && this._action.item() && this._targets)
            running = { action: this._action, targets: this._targets.slice() };
    };

    var endAction = BattleManager.endAction;
    BattleManager.endAction = function() {
        running = null;
        return endAction.apply(this, arguments);
    };

    /* Each hit target: compare the forecast with the result */
    var invokeAction = BattleManager.invokeAction;
    BattleManager.invokeAction = function(subject, target) {
        var action = this._action;
        var forecast = null;
        var index = 0;
        var rng = tracer();
        if (rng && action && action.item() && !rng.status()) {
            index = rng.nextIndex();
            try {
                forecast = outcome(action, target, new Rolls(index));
            } catch (e) {
                forecast = null;
            }
        }
        var result = invokeAction.apply(this, arguments);
        if (running) {
            var i = running.targets.indexOf(target);
            if (i >= 0)
                running.targets.splice(i, 1);
        }
        if (forecast)
            checkForecast(action, target, forecast, index);
        return result;
    };

    /* The result of the target, as an outcome, or null if unknown (e.g. a
     * magic reflection or counter attack, whose result is the subject's) */
    function actualOutcome(forecast, target) {
        if (forecast.kind === 'reflect' || forecast.kind === 'counter' || forecast.kind === 'none')
            return null;
        var result = target.result();
        if (!result || !result.used)
            return null;
        if (result.missed)
            return { kind: 'miss' };
        if (result.evaded)
            return { kind: 'evade' };
        return { kind: 'hit', critical: !!result.critical,
                 damage: forecast.damage !== null && forecast.damage !== undefined ? result.hpDamage : null };
    }

    function checkForecast(action, target, forecast, index) {
        var actual = actualOutcome(forecast, target);
        var forecastText = outcomeText(forecast);
        var actualText = actual ? outcomeText(actual) : '-';
        var wrong = actual && (actual.kind !== forecast.kind || !!actual.critical !== !!forecast.critical ||
            (actual.damage !== null && actual.damage !== undefined && actual.damage !== forecast.damage));
        log('#' + index + ' ' + actionTitle(action) + ' > ' + battlerName(target) + ': forecast ' +
            forecastText + ', result ' + actualText + (wrong ? '  WRONG' : ''));
        if (wrong) {
            wrongText = 'forecast was ' + forecastText + ', result ' + actualText + ' (#' + index + ')';
            wrongUntil = frameCount + 600;
        }
    }

    //-------------------------------------------------------------------------
    // Display
    //-------------------------------------------------------------------------

    /* Lines for the running action: the outcome on each target in turn */
    function runningLines(rng) {
        var lines = [];
        var action = running.action;
        var rolls = new Rolls(rng.nextIndex());
        running.targets.forEach(function(target) {
            var index = rolls.index;
            var o = outcome(action, target, rolls);
            lines.push(actionTitle(action) + ' > ' + battlerName(target) + '  ' + statsText(action, target));
            lines.push('  #' + index + '  ' + outcomeText(o));
        });
        return lines;
    }

    /* The action of the actor choosing a command, or an attack */
    function inputAction() {
        var actor = BattleManager.actor ? BattleManager.actor() : null;
        if (!actor)
            return null;
        var action = actor.inputtingAction ? actor.inputtingAction() : null;
        if (action && action.item())
            return action;
        action = new Game_Action(actor);
        action.setAttack();
        return action;
    }

    /* Lines while choosing a command: the outcome on each possible target,
     * if the action started at each of the next random numbers */
    function inputLines(rng) {
        var action = inputAction();
        if (!action || !action.item())
            return [];
        var targets = action.isForOpponent() ? action.opponentsUnit().aliveMembers() : action.friendsUnit().aliveMembers();
        var lines = [];
        var index = rng.nextIndex();
        targets.forEach(function(target) {
            lines.push(actionTitle(action) + ' > ' + battlerName(target) + '  ' + statsText(action, target));
            var outcomes = [];
            for (var k = 0; k < OFFSETS; k++)
                outcomes.push(shortText(outcome(action, target, new Rolls(index + k))));
            lines.push('  from #' + index + ': ' + outcomes.join(' '));
        });
        return lines;
    }

    function inBattle() {
        return window.Scene_Battle && SceneManager._scene instanceof Scene_Battle;
    }

    var loggedInput = '';

    function frameLines() {
        if (!inBattle())
            return [];
        var rng = tracer();
        if (!rng)
            return ['battle forecast: needs the RNG tracer mod'];
        if (rng.status())
            return ['battle forecast: ' + rng.status()];
        var lines;
        try {
            if (running && running.targets.length > 0)
                lines = runningLines(rng);
            else if (BattleManager.isInputting && BattleManager.isInputting()) {
                lines = inputLines(rng);
                /* Logged when the actor or its command changes */
                var key = lines.join('\n');
                if (key !== loggedInput) {
                    log(lines.join('\n'));
                    loggedInput = key;
                }
            }
            else
                lines = [];
        } catch (e) {
            lines = ['battle forecast: ' + e.message];
        }
        if (wrongText && frameCount < wrongUntil)
            lines.push(wrongText);
        return lines;
    }

    var overlay = null;
    var shownText = null;

    function createOverlay() {
        overlay = document.createElement('div');
        overlay.id = 'BattleForecast';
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
        style.maxWidth = '600px';
        style.overflow = 'hidden';
        style.transform = 'translate(-50%, -100%)';
        document.body.appendChild(overlay);
    }

    function showFrame(text) {
        var canvas = Graphics._canvas;
        if (!canvas)
            return;
        if (!overlay)
            createOverlay();
        overlay.style.top = (canvas.offsetTop + canvas.offsetHeight * BOTTOM) + 'px';
        overlay.style.left = (canvas.offsetLeft + canvas.offsetWidth / 2) + 'px';
        overlay.style.display = text ? '' : 'none';
        if (text !== shownText) {
            overlay.textContent = text;
            shownText = text;
        }
    }

    var sceneManagerUpdate = SceneManager.update;
    SceneManager.update = function() {
        sceneManagerUpdate.apply(this, arguments);
        frameCount++;
        showFrame(frameLines().join('\n'));
    };
})();
