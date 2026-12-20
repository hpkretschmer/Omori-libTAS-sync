//=============================================================================
// Battle Control: choose the outcome of each battle action
//-----------------------------------------------------------------------------
// For testing battle routes: plan what a battler's next action does, from
// what the game can actually do. The battle never waits: plans are made
// while the battle runs (e.g. while choosing commands, or during the
// previous action's animation), and used when the game makes the decision.
//
// With control on (key B), a box shows one battler's next action:
//   who      the battler (J/L: the other party members and enemies; after
//            each action, it switches to the battler who acts next)
//   action   for an enemy, natural (its AI decides) or one of the skills and
//            targets its AI can choose now (with its HP, states, turn count,
//            switches, ...); for a party member, its chosen action, with the
//            targets if the game picks them at random
//   targets  one line per target: natural (the random numbers decide), or an
//            outcome: REFLECTED, COUNTERED, MISS, EVADED, HIT n, CRIT n (HP
//            damage, +nJ for the JUICE that a SAD target loses; JUICE-n or
//            JUICE+n for skills and items that take or give JUICE), each
//            only if possible
// Follow-ups: their CHECK skill (e.g. ATTACK AGAIN CHECK) deals no damage;
// its common event forces the real follow-up (e.g. ATTACK AGAIN (2), chosen
// by switches). The box shows that skill and its outcomes, and the plan is
// used when the forced follow-up hits. A follow-up queued during an attack
// is the acting battler's next action, and the box switches to it.
//
// The options are computed from the battle as it is now, and again when the
// game decides: the enemy's AI when it acts, the outcome when the action
// hits the target. A plan is used if it is still possible then (an earlier
// action may change HP, states, ...); otherwise the game decides, and the box
// and the log say so. A plan is used for the battler's next action, then
// cleared.
//
// Keys (not used by the game; one frame each, on frames that happen anyway,
// also together with the game's inputs):
//   B        control on/off (in battle)
//   I / K    previous / next line
//   J / L    previous / next option (the lists wrap around: J on the first
//            option goes to the last)
//   U / O    10 options back / forward (also wrapping around)
//   N        natural (the line's first option)
//   C        clear all plans
// (Shift and Ctrl are not used: with the Enable Debugger mod, YEP_Debugger
// multiplies the damage while they are held.)
//
// How the options are found: everything comes from the game's own code,
// run with chosen values for Math.random, so an option is only listed if
// some random numbers make the game do it.
//   - Enemy actions: the AI (YEP Battle AI Core's setAIPattern, or the
//     database action ratings) and makeTargets are run again and again
//     without changing the game's random numbers, with values for each of
//     their Math.random calls that cover both sides of a chance (0 and just
//     below 1) and each index of a random pick from up to 12 (the middle of
//     each 1/n); runs whose next calls behave the same are merged. Each
//     different skill and target list is an option.
//   - Outcomes on a target: the rolls of BattleManager.invokeAction and
//     Game_Action.apply in their order (magic reflection, counter attack,
//     hit, evasion, critical hit, the two variance rolls), as in the TAS
//     Display's battle forecast. A chance of 0 can't be chosen, nor 100%
//     avoided. The damage of each variance value is computed with the
//     game's functions (with emotions, elements, states, guard, YEP's
//     damage steps); equal damages are one option.
// When the plan is used, the chosen values replace those of the game's
// Math.random calls (which are still made, so the random numbers after the
// action are as without the mod, apart from what the different outcome
// changes). For an enemy, its AI is run once more with the chosen values,
// without using random numbers (the game already ran it for real).
//
// Damage formulas that change the game (not just compute) are not run:
// their hits show as "HIT ?" (the variance is then not chosen). The random
// numbers of added states and debuffs, and forced actions (battle events),
// stay natural.
//
// Environment variables:
//   BATTLE_CONTROL=1      control on from the start
//   BATTLE_CONTROL_LOG    file to which each used plan is written (the
//                         options when the game decides, and the choice),
//                         and the result of each chosen outcome, with
//                         "WRONG" if the game did something else
//   BATTLE_CONTROL_AUTO=N for testing the mod: plan each action by itself
//                         when the game decides (a different pattern for
//                         each N)
//
// Only for testing: a movie made with it does not sync without it.
//=============================================================================

(function() {
    'use strict';

    var env = (typeof process !== 'undefined') ? process.env : {};

    /* The largest number below 1: the "high" side of every chance */
    var HIGH = 1 - Math.pow(2, -53);

    /* Values tried for each random call while exploring: both ends, and the
     * middle of each index of a random pick from n elements, n <= 12 */
    var PROBES = (function() {
        var values = [0, HIGH];
        for (var n = 2; n <= 12; n++)
            for (var i = 0; i < n; i++)
                values.push((i + 0.5) / n);
        values.sort(function(a, b) { return a - b; });
        return values.filter(function(v, i) { return i === 0 || v !== values[i - 1]; });
    })();

    /* Most runs for exploring one decision */
    var RUN_BUDGET = 30000;

    var KEY = { toggle: 66, prevLine: 73, nextLine: 75, prevOption: 74, nextOption: 76, back10: 85, forward10: 79,
                natural: 78, clear: 67 };

    var AUTO = env.BATTLE_CONTROL_AUTO ? parseInt(env.BATTLE_CONTROL_AUTO, 10) || 1 : 0;
    var enabled = env.BATTLE_CONTROL === '1' || AUTO > 0;

    var log = (function() {
        var file = env.BATTLE_CONTROL_LOG;
        var fs = null;
        try {
            /* Node's own fs (OneLoader gives plugins a require of its own) */
            fs = file ? process.mainModule.require('fs') : null;
        } catch (e) {
            fs = null;
        }
        if (!fs)
            return function() {};
        return function(text) {
            try {
                fs.appendFileSync(file, text + '\n');
            } catch (e) {
                /* ignore */
            }
        };
    })();

    //-------------------------------------------------------------------------
    // Math.random
    //-------------------------------------------------------------------------

    /* Runs fn with Math.random replaced by source */
    function withRandom(source, fn) {
        var saved = Math.random;
        Math.random = source;
        try {
            return fn();
        } finally {
            Math.random = saved;
        }
    }

    /* A source that returns `values` (then `fill`) without calling the
     * game's Math.random */
    function virtualSource(values, fill) {
        var returned = [];
        var source = function() {
            var v = returned.length < values.length ? values[returned.length] : fill;
            returned.push(v);
            return v;
        };
        source.returned = returned;
        return source;
    }

    /* A source that calls the game's Math.random each time (so the random
     * numbers advance as without the mod) and returns `values` instead of
     * its first results */
    function substituteSource(values) {
        var real = Math.random;
        var i = 0;
        return function() {
            var v = real();
            if (i < values.length)
                v = values[i];
            i++;
            return v;
        };
    }

    /* Where Math.random was called from: the first frames of the stack
     * outside this file */
    function callSite() {
        var lines = (new Error().stack || '').split('\n');
        var out = [];
        for (var i = 1; i < lines.length && out.length < 3; i++) {
            if (lines[i].indexOf('battlecontrol') < 0)
                out.push(lines[i].trim());
        }
        return out.join('<');
    }

    /* Number of Math.random calls so far in the current exploration run */
    var callCounter = null;
    function currentCalls() {
        return callCounter ? callCounter() : 0;
    }

    /* All different results of run(), which makes Math.random calls, over
     * the values they can take. run() returns { key, ... } (or null).
     * Returns { results: [{ result, values }], complete } */
    function explore(run) {
        var found = new Map();
        var runs = 0;
        var complete = true;

        function once(prefix) {
            runs++;
            var calls = 0;
            var sites = [];
            var source = function() {
                var v = calls < prefix.length ? prefix[calls] : 0;
                calls++;
                if (calls > prefix.length && sites.length < 40)
                    sites.push(callSite());
                return v;
            };
            var result;
            var savedCounter = callCounter;
            callCounter = function() { return calls; };
            try {
                result = withRandom(source, run);
            } catch (e) {
                result = { key: 'error: ' + e.message, error: e.message };
            } finally {
                callCounter = savedCounter;
            }
            return { result: result, calls: calls,
                     signature: (result ? result.key : '-') + '|' + calls + '|' + sites.join('|') };
        }

        function go(prefix) {
            if (runs > RUN_BUDGET || prefix.length > 60) {
                complete = false;
                return;
            }
            var r = once(prefix);
            if (r.calls <= prefix.length) {
                if (r.result && !found.has(r.result.key))
                    found.set(r.result.key, { result: r.result, values: prefix.slice(0, r.calls) });
                return;
            }
            /* Branch on the next call: values whose runs behave the same
             * (same result, number of calls and call sites) are one branch */
            var branches = new Map();
            PROBES.forEach(function(v) {
                var p = prefix.concat([v]);
                var s = once(p);
                if (!branches.has(s.signature))
                    branches.set(s.signature, p);
            });
            branches.forEach(function(p) {
                go(p);
            });
        }

        var limit = Error.stackTraceLimit;
        Error.stackTraceLimit = 6;
        try {
            go([]);
        } finally {
            Error.stackTraceLimit = limit;
        }
        return { results: Array.from(found.values()), complete: complete, runs: runs };
    }

    //-------------------------------------------------------------------------
    // Damage (as in the TAS Display's battle forecast)
    //-------------------------------------------------------------------------

    var safeCalls = {
        'if': true, isStateAffected: true, isAnyEmotionAffected: true, actorId: true,
        actor: true, enemyId: true, isActor: true, isEnemy: true, value: true,
        param: true, elementRate: true, hpRate: true, mpRate: true, isDead: true,
        isAlive: true, contains: true, floor: true, ceil: true, round: true,
        max: true, min: true, abs: true, random: true, randomInt: true
    };
    var formulaSafety = new Map();

    /* Whether the damage formula only computes */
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
        var assignment = /([\w$.\]\[]*)\s*([+\-*\/%]?)=(?!=)/g;
        var rest = formula.replace(/[=!<>]==?/g, '  ');
        while (safe && (match = assignment.exec(rest))) {
            var name = match[1];
            safe = (name === 'value') || /^var\s/.test(rest.substring(Math.max(0, match.index - 4), match.index + name.length));
        }
        formulaSafety.set(formula, safe);
        return safe;
    }

    /* Damage of `action` on `target` (with the current Math.random), or null
     * if the formula is not run: { damage, critical, amp } with amp the
     * variance amplitude */
    function simulateDamage(action, target, critical) {
        var item = action.item();
        if (!formulaIsSafe(item))
            return null;
        var result = target._result;
        var copy = Object.create(Game_ActionResult.prototype);
        if (result)
            Object.assign(copy, result);
        target._result = copy;
        var amp = 0;
        var hadOwn = Object.prototype.hasOwnProperty.call(action, 'applyVariance');
        var ownVariance = action.applyVariance;
        action.applyVariance = function(damage, variance) {
            amp = Math.floor(Math.max(Math.abs(damage) * variance / 100, 0));
            return ownVariance.call(this, damage, variance);
        };
        var util = window.Yanfly && Yanfly.Util;
        var displayError = util ? util.displayError : null;
        if (util)
            util.displayError = function(e) { throw e; };
        /* YEP_Debugger (with the Enable Debugger mod) multiplies the damage
         * while Shift or Ctrl is held: the options are without */
        var isPressed = Input.isPressed;
        Input.isPressed = function(name) {
            return name === 'shift' || name === 'control' ? false : isPressed.apply(this, arguments);
        };
        try {
            var damage = action.makeDamageValue(target, critical);
            return { damage: damage, critical: !!copy.critical, amp: amp };
        } catch (e) {
            return null;
        } finally {
            Input.isPressed = isPressed;
            target._result = result;
            if (hadOwn)
                action.applyVariance = ownVariance;
            else
                delete action.applyVariance;
            if (util)
                util.displayError = displayError;
        }
    }

    var JUICE_EFFECT = /<Custom React Effect>[\s\S]*?Math\.floor\(\s*value\s*\*\s*([\d.]+)\s*\)[\s\S]*?gainMp\(\s*-\s*mpDmg\s*\)[\s\S]*?<\/Custom React Effect>/i;

    function juiceRate(target) {
        var rate = 0;
        target.states().forEach(function(state) {
            var m = JUICE_EFFECT.exec(state.note || '');
            if (m)
                rate = Math.max(rate, parseFloat(m[1]));
        });
        return rate;
    }

    function splitDamage(action, target, damage) {
        var rate = juiceRate(target);
        if (!rate || !(damage > 0) || !action.isHpEffect())
            return { hp: damage, juice: 0 };
        var juice = Math.min(Math.floor(damage * rate), target.mp);
        return { hp: damage - juice, juice: juice };
    }

    //-------------------------------------------------------------------------
    // Outcomes on a target
    //-------------------------------------------------------------------------

    /* The outcome of `action` on `target` with the rolls of `values` (then
     * HIGH): { label, values } with the values of the rolls up to the
     * damage, or null */
    function simulateOutcome(action, target, values) {
        var source = virtualSource(values, HIGH);
        return withRandom(source, function() {
            var used = function() { return source.returned.slice(); };
            if (Math.random() < action.itemMrf(target))
                return { label: 'REFLECTED', values: used() };
            if (Math.random() < action.itemCnt(target))
                return { label: 'COUNTERED', values: used() };
            if (!action.testApply(target))
                return null;
            if (Math.random() >= action.itemHit(target))
                return { label: 'MISS', values: used() };
            if (Math.random() < action.itemEva(target))
                return { label: 'EVADED', values: used() };
            if (!(action.item().damage.type > 0))
                return { label: 'HIT', values: used() };
            var critical = Math.random() < action.itemCri(target);
            var d = simulateDamage(action, target, critical);
            if (!d)
                return { label: (critical ? 'CRIT' : 'HIT') + ' ?', values: used(), unknownDamage: true };
            var text = d.critical ? 'CRIT' : 'HIT';
            if (action.isMpEffect()) {
                /* JUICE damage (or recovery) */
                text += ' JUICE' + (d.damage < 0 ? '+' + (-d.damage) : '-' + d.damage);
                return { label: text, values: used(), amp: d.amp, damage: d.damage };
            }
            var split = splitDamage(action, target, d.damage);
            if (split.hp < 0)
                text += ' heal ' + (-split.hp);
            else
                text += ' ' + split.hp;
            if (split.juice)
                text += '+' + split.juice + 'J';
            return { label: text, values: used(), amp: d.amp, damage: split.hp };
        });
    }

    /* All possible outcomes of `action` on `target` */
    function targetOutcomes(action, target) {
        var list = [];
        var seen = {};
        function add(values) {
            var o = simulateOutcome(action, target, values);
            if (o && !seen[o.label]) {
                seen[o.label] = true;
                list.push(o);
            }
            return o;
        }
        add([0]);
        add([HIGH, 0]);
        add([HIGH, HIGH, HIGH]);
        add([HIGH, HIGH, 0, 0]);
        [HIGH, 0].forEach(function(critRoll) {
            var base = [HIGH, HIGH, 0, HIGH, critRoll];
            var first = simulateOutcome(action, target, base.concat([0, 0]));
            if (!first || first.unknownDamage || first.amp === undefined) {
                if (first)
                    add(base);
                return;
            }
            var amp = first.amp;
            for (var v = -amp; v <= amp; v++) {
                var a = Math.min(amp, v + amp);
                var b = v + amp - a;
                add(base.concat([(a + 0.5) / (amp + 1), (b + 0.5) / (amp + 1)]));
            }
        });
        /* Misses first, then hits by damage, then critical hits by damage */
        var order = ['REFLECTED', 'COUNTERED', 'MISS', 'EVADED', 'HIT', 'CRIT'];
        list.forEach(function(o, i) { o.order = i; });
        list.sort(function(x, y) {
            var kx = order.indexOf(x.label.split(' ')[0]), ky = order.indexOf(y.label.split(' ')[0]);
            if (kx !== ky)
                return kx - ky;
            var dx = x.damage === undefined ? 0 : x.damage, dy = y.damage === undefined ? 0 : y.damage;
            return dx !== dy ? dx - dy : x.order - y.order;
        });
        return list;
    }

    //-------------------------------------------------------------------------
    // Actions: the enemy's AI and the targets
    //-------------------------------------------------------------------------

    function battlerName(battler) {
        return battler && battler.name ? battler.name() : '?';
    }

    function itemOf(action) {
        return action && action.item ? action.item() : null;
    }

    function actionKey(action, targets) {
        var item = itemOf(action);
        var kind = !item ? '-' : (DataManager.isSkill(item) ? 's' : 'i') + item.id;
        return kind + '>' + targets.map(function(t) {
            return (t.isActor() ? 'a' : 'e') + t.index();
        }).join(',');
    }

    function actionLabel(action, targets) {
        var item = itemOf(action);
        var counts = {};
        targets.forEach(function(t) { counts[battlerName(t)] = (counts[battlerName(t)] || 0) + 1; });
        var names = Object.keys(counts).map(function(n) { return counts[n] > 1 ? n + ' x' + counts[n] : n; });
        return (item ? item.name : '?') + ' > ' + (names.join(', ') || '-');
    }

    /* The options of the subject's next action: for an enemy, its AI with
     * the targets; for a party member, the targets of its action */
    function actionOptions(subject) {
        var isEnemy = subject.isEnemy();
        var run = function() {
            var savedActions = subject._actions;
            var savedState = subject._actionState;
            try {
                if (isEnemy)
                    subject.setAIPattern();
                var split = currentCalls();
                var action = subject.currentAction();
                if (!itemOf(action))
                    return null;
                var targets = action.makeTargets();
                return { key: actionKey(action, targets), label: actionLabel(action, targets),
                         split: split, itemId: action.item().id, isSkill: DataManager.isSkill(action.item()),
                         targets: targets };
            } finally {
                subject._actions = savedActions;
                subject._actionState = savedState;
            }
        };
        return explore(run);
    }

    //-------------------------------------------------------------------------
    // Plans
    //-------------------------------------------------------------------------

    function inBattle() {
        return window.Scene_Battle && SceneManager._scene instanceof Scene_Battle;
    }

    function battlerKey(battler) {
        return (battler.isActor() ? 'a' : 'e') + battler.index();
    }

    /* Plans by battler: { action: key or null, actionLabel, outcomes: {
     * targetKey: label } } */
    var plans = new Map();

    function planOf(battler, create) {
        var plan = plans.get(battler);
        if (!plan && create) {
            plan = { action: null, actionLabel: '', outcomes: {}, names: {} };
            plans.set(battler, plan);
        }
        return plan || null;
    }

    function cleanPlan(battler) {
        var plan = plans.get(battler);
        if (plan && !plan.action && Object.keys(plan.outcomes).length === 0)
            plans.delete(battler);
    }

    /* Messages about used and impossible plans, shown for a while */
    var notes = [];
    function note(text) {
        log('  ' + text);
        notes.push({ text: text, until: Date.now() + 6000 });
        if (notes.length > 4)
            notes.shift();
    }

    //-------------------------------------------------------------------------
    // Follow-ups: the CHECK skills of OMORI's follow-ups (ATTACK AGAIN CHECK,
    // ...) deal no damage; their common event forces the real follow-up
    // (e.g. ATTACK AGAIN (2)), chosen by switches. The plan is for that one.
    //-------------------------------------------------------------------------

    /* The common events an item runs: its effects, and "common event: N"
     * in its action sequences */
    function commonEventsOf(item) {
        var ids = [];
        item.effects.forEach(function(e) {
            if (e.code === Game_Action.EFFECT_COMMON_EVENT)
                ids.push(e.dataId);
        });
        var re = /common event:\s*(\d+)/gi;
        var m;
        while ((m = re.exec(item.note || '')))
            ids.push(parseInt(m[1], 10));
        return ids;
    }

    /* The skill that the item's common event forces on `subject` now, or
     * null: its commands are followed with the current switches (only
     * switch conditions are understood; anything else gives null) */
    function forcedSkillOf(item, subject) {
        if (!item || !DataManager.isSkill(item) || !subject.isActor())
            return null;
        var ids = commonEventsOf(item);
        for (var k = 0; k < ids.length; k++) {
            var ce = $dataCommonEvents[ids[k]];
            if (!ce)
                continue;
            var list = ce.list;
            var skipTo = function(i, codes) {
                var indent = list[i].indent;
                for (var j = i + 1; j < list.length; j++) {
                    if (list[j].indent === indent && codes.indexOf(list[j].code) >= 0)
                        return j;
                }
                return list.length;
            };
            for (var i = 0; i < list.length; i++) {
                var c = list[i];
                var p = c.parameters;
                if (c.code === 111) {
                    if (p[0] !== 0)
                        return null;
                    if ($gameSwitches.value(p[1]) !== (p[2] === 0))
                        i = skipTo(i, [411, 412]);
                } else if (c.code === 411) {
                    i = skipTo(i, [412]);
                } else if (c.code === 339) {
                    if (p[0] === 1 && p[1] === subject.actorId() && $dataSkills[p[2]])
                        return $dataSkills[p[2]];
                } else if (c.code === 115 || c.code === 119) {
                    break;
                }
            }
        }
        return null;
    }

    //-------------------------------------------------------------------------
    // The view: the lines of the shown battler, computed again when the
    // battle changes
    //-------------------------------------------------------------------------

    /* auto: the shown battler follows who acts next (until J/L on who) */
    var view = { battler: null, line: 1, signature: '', lines: [], auto: true };

    function members() {
        return $gameParty.battleMembers().concat($gameTroop.members()).filter(function(b) {
            return b.isAppeared ? b.isAppeared() && b.isAlive() : b.isAlive();
        });
    }

    /* Changes when anything the options depend on may have changed */
    function battleSignature() {
        var parts = [$gameTroop.turnCount(), BattleManager._phase, view.battler ? battlerKey(view.battler) : '-'];
        members().forEach(function(b) {
            var a = b.currentAction ? b.currentAction() : null;
            parts.push(battlerKey(b), b.hp, b.mp, b.states().map(function(s) { return s.id; }).join('.'),
                       a && a.item() ? a.item().id + ':' + a._targetIndex : '-');
        });
        return parts.join(',');
    }

    function targetTitle(target) {
        return battlerName(target) + ' (HP ' + target.hp + '/' + target.mhp +
            (juiceRate(target) ? ', JUICE ' + target.mp + '/' + target.mmp : '') + ')';
    }

    /* The Game_Action of an action option */
    function optionAction(subject, option) {
        var action = new Game_Action(subject);
        if (option.isSkill)
            action.setSkill(option.itemId);
        else
            action.setItem(option.itemId);
        return action;
    }

    /* Searches of the current battle state, by battler (and by action and
     * target), reused until the state changes */
    var cache = { state: null, actions: new Map(), outcomes: new Map() };

    function stateKey() {
        var parts = [$gameTroop.turnCount()];
        $gameParty.battleMembers().concat($gameTroop.members()).forEach(function(b) {
            var a = b.currentAction ? b.currentAction() : null;
            parts.push(b.hp, b.mp, b.tp, b.isAlive() ? 1 : 0, b.states().map(function(st) { return st.id; }).join('.'),
                       b._buffs ? b._buffs.join('.') : '', a && a.item() ? a.item().id + ':' + a._targetIndex : '-');
        });
        parts.push($gameSwitches._data.join(''), $gameVariables._data.join(','));
        return parts.join('|');
    }

    function cachedActionOptions(battler) {
        var key = battlerKey(battler);
        if (!cache.actions.has(key)) {
            var explored = actionOptions(battler);
            log('search ' + battlerName(battler) + ': ' + explored.results.length + ' options, ' + explored.runs + ' runs');
            cache.actions.set(key, explored);
        }
        return cache.actions.get(key);
    }

    function cachedTargetOutcomes(subject, option, target, action) {
        var key = battlerKey(subject) + '|' + option.itemId + ':' + option.isSkill + '|' + battlerKey(target);
        if (!cache.outcomes.has(key))
            cache.outcomes.set(key, targetOutcomes(action || optionAction(subject, option), target));
        return cache.outcomes.get(key);
    }

    function checkCache() {
        var state = stateKey();
        if (state !== cache.state)
            cache = { state: state, actions: new Map(), outcomes: new Map() };
    }

    function buildLines() {
        var battler = view.battler;
        var lines = [];
        var all = members();
        lines.push({ kind: 'who', title: 'who', options: all.map(function(b) {
            return { label: battlerName(b) + (b === nextSubject() ? ' (next)' : ''), battler: b };
        }), index: Math.max(0, all.indexOf(battler)) });
        if (!battler) {
            view.lines = lines;
            return;
        }
        var plan = planOf(battler, false);
        checkCache();
        var explored = cachedActionOptions(battler);
        var options = explored.results.filter(function(r) { return r.result && !r.result.error; }).map(function(r) {
            var o = r.result;
            o.values = r.values;
            return o;
        });
        var actionLine = { kind: 'action', title: 'action', options: [{ label: 'natural', key: null }].concat(options),
                           index: 0, complete: explored.complete };
        if (plan && plan.action) {
            var i = actionLine.options.findIndex(function(o) { return o.key === plan.action; });
            if (i >= 0)
                actionLine.index = i;
            else
                actionLine.missing = plan.actionLabel;
        }
        lines.push(actionLine);
        /* The targets: those of the chosen action, or with natural, those of
         * all options if they are of the same skill */
        var chosen = actionLine.options[actionLine.index];
        var targetOptions = chosen.key ? [chosen] : options;
        var item = targetOptions.length ? targetOptions[0].itemId + ':' + targetOptions[0].isSkill : null;
        var sameItem = targetOptions.every(function(o) { return o.itemId + ':' + o.isSkill === item; });
        if (!targetOptions.length || !sameItem) {
            if (options.length)
                lines.push({ kind: 'info', title: 'choose an action to plan its outcomes', options: [] });
            view.lines = lines;
            return;
        }
        var targets = [];
        targetOptions.forEach(function(o) {
            o.targets.forEach(function(t) {
                if (targets.indexOf(t) < 0)
                    targets.push(t);
            });
        });
        /* A follow-up: the outcomes of the skill its common event forces */
        var outcomeOption = targetOptions[0];
        var follow = forcedSkillOf(targetOptions[0].isSkill ? $dataSkills[targetOptions[0].itemId] : null, battler);
        if (follow) {
            outcomeOption = { itemId: follow.id, isSkill: true };
            var followAction = optionAction(battler, outcomeOption);
            if (!followAction.isForOne()) {
                targets = withRandom(virtualSource([], 0), function() { return followAction.makeTargets(); })
                    .filter(function(t, i, a) { return a.indexOf(t) === i; });
            }
            lines.push({ kind: 'info', title: 'follow-up: ' + follow.name + ' (forced by ' + targetOptions[0].label.split(' > ')[0] + ')', options: [] });
        }
        targets.forEach(function(target) {
            var outcomes = [{ label: 'natural' }].concat(cachedTargetOutcomes(battler, outcomeOption, target));
            var line = { kind: 'target', title: targetTitle(target), target: target, options: outcomes, index: 0 };
            var planned = plan && plan.outcomes[battlerKey(target)];
            if (planned) {
                var k = outcomes.findIndex(function(o) { return o.label === planned; });
                if (k >= 0)
                    line.index = k;
                else
                    line.missing = planned;
            }
            lines.push(line);
        });
        view.lines = lines;
    }

    function refreshView(force) {
        if (!enabled || !inBattle() || !$gameParty.inBattle())
            return;
        if (view.battler && (!view.battler.isAlive() || members().indexOf(view.battler) < 0))
            view.battler = null;
        if (view.auto) {
            var next = nextSubject();
            if (next && next !== view.battler) {
                view.battler = next;
                view.line = 1;
            }
        }
        if (!view.battler)
            view.battler = nextSubject() || members()[0] || null;
        var signature = battleSignature();
        if (!force && signature === view.signature)
            return;
        view.signature = signature;
        try {
            buildLines();
        } catch (e) {
            view.lines = [{ kind: 'info', title: 'error: ' + e.message, options: [] }];
        }
        if (view.line >= view.lines.length)
            view.line = view.lines.length - 1;
    }

    /* The battler who acts next, if known */
    function nextSubject() {
        var bm = BattleManager;
        if (bm._phase === 'input' || bm._phase === 'start' || !bm._actionBattlers)
            return bm.actor ? (bm.actor() || null) : null;
        /* The acting battler's next action, e.g. a follow-up queued during
         * its attack */
        var subject = bm._subject;
        if (subject && subject.isAlive() && subject.currentAction && itemOf(subject.currentAction()) &&
            !subject.currentAction()._battleControlDone)
            return subject;
        var performed = bm._performedBattlers || [];
        var list = bm._actionBattlers.filter(function(b) {
            return performed.indexOf(b) < 0 && b.isAlive() && b !== bm._subject;
        });
        return list[0] || null;
    }

    /* Stores the shown choice of a line in the plan */
    function storeLine(line) {
        var battler = view.battler;
        if (!battler)
            return;
        var plan = planOf(battler, true);
        var o = line.options[line.index];
        if (line.kind === 'action') {
            plan.action = o.key;
            plan.actionLabel = o.key ? o.label : '';
            /* Outcomes of other targets don't apply any more */
            if (o.key) {
                var keys = o.targets.map(battlerKey);
                Object.keys(plan.outcomes).forEach(function(k) {
                    if (keys.indexOf(k) < 0)
                        delete plan.outcomes[k];
                });
            }
        } else if (line.kind === 'target') {
            if (o.values) {
                plan.outcomes[battlerKey(line.target)] = o.label;
                plan.names[battlerKey(line.target)] = battlerName(line.target);
            }
            else
                delete plan.outcomes[battlerKey(line.target)];
        }
        cleanPlan(battler);
    }

    //-------------------------------------------------------------------------
    // Using the plans when the game decides
    //-------------------------------------------------------------------------

    /* The outcomes planned for the running action: { subject, outcomes } */
    var running = null;

    /* Test mode: a plan for the subject */
    var autoCount = 0;
    function autoPlan(subject) {
        var explored = actionOptions(subject);
        var options = explored.results.filter(function(r) { return r.result && !r.result.error; }).map(function(r) { return r.result; });
        if (!options.length)
            return;
        autoCount++;
        var option = options[(autoCount * (2 * AUTO + 1)) % options.length];
        var plan = { action: option.key, actionLabel: option.label, outcomes: {} };
        var action = optionAction(subject, option);
        var follow = forcedSkillOf(action.item(), subject);
        var targets = option.targets;
        if (follow) {
            action = optionAction(subject, { itemId: follow.id, isSkill: true });
            if (!action.isForOne())
                targets = withRandom(virtualSource([], 0), function() { return action.makeTargets(); });
        }
        targets.forEach(function(target, k) {
            var outcomes = targetOutcomes(action, target);
            if (outcomes.length) {
                autoCount++;
                plan.outcomes[battlerKey(target)] = outcomes[(autoCount * 7 + k * 3) % outcomes.length].label;
            }
        });
        plans.set(subject, plan);
    }

    /* At the subject's turn: its planned action */
    function usePlan(subject, action) {
        if (AUTO)
            autoPlan(subject);
        var plan = planOf(subject, false);
        var follow = forcedSkillOf(itemOf(action), subject);
        running = { subject: subject, outcomes: plan ? plan.outcomes : {}, followUp: follow ? follow.id : null };
        if (!plan || !plan.action)
            return;
        checkCache();
        var explored = cachedActionOptions(subject);
        var options = explored.results.filter(function(r) { return r.result && !r.result.error; });
        log('decision: ' + battlerName(subject) + ', turn ' + $gameTroop.turnCount() + ': ' +
            options.map(function(r) { return (r.result.key === plan.action ? '[' + r.result.label + ']' : r.result.label); }).join(' | '));
        var found = options.find(function(r) { return r.result.key === plan.action; });
        if (!found) {
            note(battlerName(subject) + ': ' + plan.actionLabel + ' is not possible now, the game decides');
            return;
        }
        var option = found.result;
        var values = found.values;
        if (subject.isEnemy())
            withRandom(virtualSource(values.slice(0, option.split), 0), function() { subject.setAIPattern(); });
        var current = subject.currentAction();
        if (!itemOf(current) || itemOf(current).id !== option.itemId) {
            note('WRONG: ' + battlerName(subject) + "'s AI chose " + (itemOf(current) ? itemOf(current).name : 'nothing') + ' with the planned values');
            return;
        }
        current._battleControlTargets = values.slice(option.split);
        current._battleControlKey = option.key;
        current._battleControlLabel = option.label;
    }

    var processTurn = BattleManager.processTurn;
    BattleManager.processTurn = function() {
        var subject = this._subject;
        var action = subject && subject.currentAction();
        if (enabled && action && itemOf(action) && !action._battleControlDone && !this._processingForcedAction) {
            action._battleControlDone = true;
            try {
                usePlan(subject, action);
            } catch (e) {
                console.error(e);
                note('error: ' + e.message);
            }
            plans.delete(subject);
        }
        return processTurn.apply(this, arguments);
    };

    var makeTargets = Game_Action.prototype.makeTargets;
    Game_Action.prototype.makeTargets = function() {
        var values = this._battleControlTargets;
        if (values) {
            delete this._battleControlTargets;
            var self = this, args = arguments;
            var targets = withRandom(substituteSource(values), function() {
                return makeTargets.apply(self, args);
            });
            if (actionKey(this, targets) !== this._battleControlKey)
                note('WRONG: planned ' + this._battleControlLabel + ', the action is ' + actionLabel(this, targets));
            return targets;
        }
        return makeTargets.apply(this, arguments);
    };

    /* The result on a target as an option label, or null where it is not
     * the target's (reflection, counter attack) */
    function resultLabel(label, target) {
        if (label === 'REFLECTED' || label === 'COUNTERED')
            return null;
        var r = target.result();
        if (!r || !r.used)
            return '-';
        if (r.missed)
            return 'MISS';
        if (r.evaded)
            return 'EVADED';
        if (label === 'HIT')
            return r.critical ? 'CRIT' : 'HIT';
        if (/ \?$/.test(label))
            return r.critical ? 'CRIT ?' : 'HIT ?';
        var text = r.critical ? 'CRIT' : 'HIT';
        if (/ JUICE[+-]\d+$/.test(label))
            return text + ' JUICE' + (r.mpDamage < 0 ? '+' + (-r.mpDamage) : '-' + r.mpDamage);
        if (r.hpDamage < 0)
            text += ' heal ' + (-r.hpDamage);
        else
            text += ' ' + r.hpDamage;
        if (r.mpDamage > 0 && /J$/.test(label))
            text += '+' + r.mpDamage + 'J';
        return text;
    }

    /* When the action hits a target: its planned outcome, from the outcomes
     * possible now */
    var invokeAction = BattleManager.invokeAction;
    BattleManager.invokeAction = function(subject, target) {
        var label = enabled && running && running.subject === subject ? running.outcomes[battlerKey(target)] : null;
        if (!label || !this._action)
            return invokeAction.apply(this, arguments);
        /* A follow-up's CHECK skill: the plan is for the forced follow-up */
        if (running.followUp && this._action.item() && this._action.item().id !== running.followUp)
            return invokeAction.apply(this, arguments);
        checkCache();
        var item = this._action.item();
        var outcomes = cachedTargetOutcomes(subject, { itemId: item.id, isSkill: DataManager.isSkill(item) }, target, this._action);
        log('outcome: ' + battlerName(subject) + ' ' + item.name + ' > ' + battlerName(target) + ': ' +
            outcomes.map(function(o) { return o.label === label ? '[' + o.label + ']' : o.label; }).join(' | '));
        var chosen = outcomes.find(function(o) { return o.label === label; });
        if (!chosen) {
            note(battlerName(subject) + ' > ' + battlerName(target) + ': ' + label + ' is not possible now, the game decides');
            return invokeAction.apply(this, arguments);
        }
        var self = this, args = arguments;
        var value = withRandom(substituteSource(chosen.values), function() {
            return invokeAction.apply(self, args);
        });
        var actual = resultLabel(label, target);
        log('  ' + battlerName(subject) + ' > ' + battlerName(target) + ': chosen ' + label + ', result ' + actual +
            (actual !== null && actual !== label ? '  WRONG' : ''));
        if (actual !== null && actual !== label)
            note('WRONG: ' + battlerName(subject) + ' > ' + battlerName(target) + ': planned ' + label + ', result ' + actual);
        return value;
    };

    /* After an action: show the battler who acts next */
    var endAction = BattleManager.endAction;
    BattleManager.endAction = function() {
        /* The end of a forced action (a follow-up forced by its CHECK skill)
         * is not the end of the planned action */
        var forced = !!this._processingForcedAction;
        var value = endAction.apply(this, arguments);
        if (forced)
            return value;
        running = null;
        var next = nextSubject();
        if (next) {
            view.battler = next;
            view.line = 1;
        }
        view.auto = true;
        return value;
    };

    var startInput = BattleManager.startInput;
    BattleManager.startInput = function() {
        var value = startInput.apply(this, arguments);
        running = null;
        return value;
    };

    var setupBattle = BattleManager.setup;
    BattleManager.setup = function() {
        plans = new Map();
        running = null;
        view = { battler: null, line: 1, signature: '', lines: [], auto: true };
        return setupBattle.apply(this, arguments);
    };

    //-------------------------------------------------------------------------
    // Keys
    //-------------------------------------------------------------------------

    document.addEventListener('keydown', function(event) {
        if (event.repeat || event.ctrlKey || event.altKey || event.metaKey || event.shiftKey)
            return;
        if (!inBattle())
            return;
        var code = event.keyCode;
        if (code === KEY.toggle) {
            if (AUTO)
                return;
            enabled = !enabled;
            view.signature = '';
            message = 'Battle Control ' + (enabled ? 'on' : 'off');
            messageUntil = Date.now() + 3000;
            return;
        }
        if (!enabled)
            return;
        refreshView(false);
        var n = view.lines.length;
        if (!n)
            return;
        var line = view.lines[view.line];
        var step = 0;
        switch (code) {
            case KEY.prevLine:
                view.line = (view.line + n - 1) % n;
                return;
            case KEY.nextLine:
                view.line = (view.line + 1) % n;
                return;
            case KEY.prevOption:
            case KEY.nextOption:
            case KEY.back10:
            case KEY.forward10:
                if (!line || !line.options.length)
                    return;
                step = { 74: -1, 76: 1, 85: -10, 79: 10 }[code];
                /* Wrap around: J from the first option goes to the last */
                var count = line.options.length;
                line.index = ((line.index + step) % count + count) % count;
                break;
            case KEY.clear:
                plans = new Map();
                message = 'all plans cleared';
                messageUntil = Date.now() + 3000;
                refreshView(true);
                return;
            case KEY.natural:
                if (!line || !line.options.length)
                    return;
                line.index = 0;
                break;
            default:
                return;
        }
        if (line.kind === 'who') {
            view.battler = line.options[line.index].battler;
            view.auto = false;
        } else {
            storeLine(line);
        }
        refreshView(true);
    }, true);

    //-------------------------------------------------------------------------
    // Display
    //-------------------------------------------------------------------------

    var box = null;
    var shownText = null;
    var message = '';
    var messageUntil = 0;

    function createBox() {
        box = document.createElement('div');
        var s = box.style;
        s.position = 'absolute';
        s.zIndex = 30;
        s.pointerEvents = 'none';
        s.whiteSpace = 'pre';
        s.font = '12px monospace';
        s.lineHeight = '14px';
        s.color = '#fff';
        s.background = 'rgba(0, 0, 40, 0.75)';
        s.padding = '3px 6px';
        s.display = 'none';
        document.body.appendChild(box);
    }

    /* The options around the chosen one */
    /* Characters per line of the box: as many as fit on the game screen */
    var boxChars = 120;

    function fit(text) {
        return text.length > boxChars ? text.slice(0, boxChars - 1) + '\u2026' : text;
    }

    /* The chosen option of a line, with its number */
    function chosenText(line) {
        return line.options[line.index].label + '   (' + (line.index + 1) + '/' + line.options.length + ')';
    }

    /* The options of the selected line, one per line, up to 10 around the
     * chosen one */
    var SHOWN_OPTIONS = 10;
    function optionLines(line) {
        var n = line.options.length;
        var from = Math.max(0, Math.min(line.index - Math.floor(SHOWN_OPTIONS / 2), n - SHOWN_OPTIONS));
        var to = Math.min(n, from + SHOWN_OPTIONS);
        var out = [];
        if (from > 0)
            out.push('      ... ' + from + ' more');
        for (var i = from; i < to; i++)
            out.push((i === line.index ? '    > ' : '      ') + (i + 1) + ' ' + line.options[i].label);
        if (to < n)
            out.push('      ... ' + (n - to) + ' more');
        return out;
    }

    /* One line per battler with a plan */
    function planLines() {
        var out = [];
        plans.forEach(function(plan, battler) {
            var what = [];
            if (plan.action)
                what.push(plan.actionLabel);
            Object.keys(plan.outcomes).forEach(function(k) {
                what.push(((plan.names || {})[k] || k) + ' ' + plan.outcomes[k]);
            });
            out.push('plan ' + battlerName(battler) + ': ' + what.join(', '));
        });
        return out;
    }

    function boxText() {
        var lines = [];
        var now = Date.now();
        if (enabled && inBattle()) {
            lines.push('BATTLE CONTROL  I/K line  J/L option  U/O 10 options  N natural  C clear all  B off');
            view.lines.forEach(function(line, i) {
                var selected = i === view.line;
                var mark = selected ? '> ' : '  ';
                if (!line.options.length) {
                    lines.push(mark + line.title + (line.kind === 'action' ? ': (no action yet)' : ''));
                    return;
                }
                var text = mark + line.title + ': ' + chosenText(line);
                if (line.missing)
                    text += '  planned ' + line.missing + ': not possible now';
                if (line.kind === 'action' && !line.complete)
                    text += '  (options may be incomplete)';
                lines.push(text);
                if (selected && line.options.length > 1)
                    lines = lines.concat(optionLines(line));
            });
            lines = lines.concat(planLines());
        }
        if (message && now < messageUntil)
            lines.push(message);
        notes = notes.filter(function(n) { return now < n.until; });
        notes.forEach(function(n) { lines.push(n.text); });
        return lines.map(fit).join('\n');
    }

    function updateBox() {
        var canvas = Graphics._canvas;
        if (!canvas)
            return;
        if (!box)
            createBox();
        refreshView(false);
        /* About 7.2 pixels per character of the 12px monospace font */
        boxChars = Math.max(40, Math.floor((canvas.offsetWidth - 28) / 7.3));
        var text = boxText();
        if (text !== shownText) {
            box.textContent = text;
            box.style.display = text ? '' : 'none';
            shownText = text;
        }
        box.style.left = (canvas.offsetLeft + 8) + 'px';
        /* At 35% of the screen's height, higher if it would go past the
         * bottom */
        var top = Math.round(canvas.offsetHeight * 0.35);
        top = Math.max(0, Math.min(top, canvas.offsetHeight - box.offsetHeight - 4));
        box.style.top = (canvas.offsetTop + top) + 'px';
        box.style.maxWidth = (canvas.offsetWidth - 16) + 'px';
    }

    /* For tests of the mod */
    window.BattleControl = {
        explore: explore, actionOptions: actionOptions, targetOutcomes: targetOutcomes,
        simulateOutcome: simulateOutcome, withRandom: withRandom, virtualSource: virtualSource
    };

    var sceneManagerUpdate = SceneManager.update;
    SceneManager.update = function() {
        sceneManagerUpdate.apply(this, arguments);
        updateBox();
    };
})();
