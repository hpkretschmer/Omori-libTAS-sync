// Test mod: on map 95 logs to $WALK_LOG, per frame, the state of the random walkers (events 4, 8, 12) before and
// after their update, the camera, the map tag's opacity; the player's steps, encounter checks and encounter count
// rolls; and once the passability of every tile for event 4 (canPass, which for these "above characters" events
// only depends on the map). Index = the RNG tracer's index of the next Math.random call.
(function() {
    var fs = process.mainModule.require('fs');
    var LOG = process.env.WALK_LOG;
    if (!LOG) return;
    var buf = [];
    function log(s) { buf.push(s); if (buf.length >= 200) flush(); }
    function flush() { if (buf.length) { fs.appendFileSync(LOG, buf.join('\n') + '\n'); buf = []; } }
    function idx() { return (window.TasDisplay && TasDisplay.rng) ? TasDisplay.rng.nextIndex() : -1; }
    var frame = 0;
    // WALK_PATCH="index:value,...": Math.random returns these values at these tracer indices (tests)
    var PATCH = {};
    (process.env.WALK_PATCH || '').split(',').forEach(function(p) { var kv = p.split(':'); if (kv.length === 2) PATCH[parseInt(kv[0], 10)] = parseFloat(kv[1]); });
    var patched = false;
    var smu = SceneManager.update;
    SceneManager.update = function() {
        frame++;
        if (!patched && Object.keys(PATCH).length && window.TasDisplay && TasDisplay.rng) {
            patched = true;
            var inner = Math.random;
            Math.random = function() { var i = idx(), r = inner(); if (PATCH[i] !== undefined) { log('PATCH ' + frame + ' ' + i + ' ' + r + ' > ' + PATCH[i]); return PATCH[i]; } return r; };
        }
        var r = smu.apply(this, arguments);
        if (buf.length) flush();
        return r;
    };
    var WALKERS = { 4: 1, 8: 1, 12: 1 };
    // Test mode (WALK_STREAM = {"first": index, "values": [...]}): on map 95 Math.random returns that stream's value
    // of the tracer index; in the mole battles (from BattleManager.setup to the next map update) the reference run's
    // value (WALK_REF, moles/values.json) of the same call in the reference, so the battles play as in the movie.
    var STREAM = null, REFV = null, mode = null, off = 0, traced = null;
    var REFB = { 541: 28362, 542: 28568, 543: 28765 };
    try { STREAM = JSON.parse(fs.readFileSync(process.env.WALK_STREAM, 'utf8')); REFV = JSON.parse(fs.readFileSync(process.env.WALK_REF, 'utf8')); } catch (e) { STREAM = null; }
    function streamed() {
        var i = idx(), real = traced(), t;
        if (mode === 'map') t = STREAM.values[i - STREAM.first];
        else if (mode === 'battle') t = REFV.values[i + off - REFV.first];
        return t === undefined ? real : t;
    }
    var NOFORCE = !!process.env.WALK_NOFORCE, COUNT = process.env.WALK_COUNT ? parseInt(process.env.WALK_COUNT, 10) : null;
    function setMode(m) {
        if (m === 'battle' && NOFORCE) return;
        if (m === 'map' && mode === null && COUNT !== null && $gamePlayer) { $gamePlayer._encounterCount = COUNT; log('V count ' + COUNT); }
        if (!STREAM || mode === m) return;
        if (!traced) { traced = Math.random; Math.random = streamed; }
        mode = m;
        log('V ' + frame + ' ' + m + ' ' + idx() + ' off ' + off);
    }
    var dumped = false;
    function on95() { return $gameMap && $gameMap.mapId() === 95; }
    function tagOpacity() {
        var s = SceneManager._scene;
        return (s && s._mapCharacterTag) ? s._mapCharacterTag.opacity : -1;
    }
    function st(e) {
        return [e.x, e.y, e._realX, e._realY, e._direction, e._stopCount, e._moveType, e._pageIndex,
                e.isMoving() ? 1 : 0, e._locked ? 1 : 0, e.isMoveRouteForcing() ? 1 : 0, e._moveSpeed, e._moveFrequency,
                e._erased ? 1 : 0, e._staggerCount || 0].join(',');
    }
    var mapUpdate = Game_Map.prototype.update;
    Game_Map.prototype.update = function(sceneActive) {
        if (on95()) {
            setMode('map');
            if (!dumped) {
                dumped = true;
                var ev = this.event(4), w = this.width(), h = this.height(), rows = [];
                for (var y = 0; y < h; y++) {
                    var row = '';
                    for (var x = 0; x < w; x++) {
                        var bits = 0;
                        [2, 4, 6, 8].forEach(function(d, k) { if (ev.canPass(x, y, d)) bits |= 1 << k; });
                        row += bits.toString(16);
                    }
                    rows.push(row);
                }
                log('P ' + w + ' ' + h + ' ' + rows.join(' '));
            }
            log('M ' + frame + ' ' + idx() + ' ' + (sceneActive ? 1 : 0) + ' ' + this._displayX + ',' + this._displayY +
                ' tag ' + tagOpacity() + ' run ' + (this.isEventRunning() ? 1 : 0));
        }
        return mapUpdate.apply(this, arguments);
    };
    var evUpdate = Game_Event.prototype.update;
    Game_Event.prototype.update = function() {
        if (!on95() || !WALKERS[this._eventId]) return evUpdate.apply(this, arguments);
        var before = st(this), i0 = idx();
        var near = this.isNearTheScreen() ? 1 : 0;
        var disp = $gameMap._displayX + ',' + $gameMap._displayY;
        var r = evUpdate.apply(this, arguments);
        log('E ' + frame + ' ' + this._eventId + ' ' + i0 + ' ' + (idx() - i0) + ' near ' + near + ' disp ' + disp +
            ' tag ' + tagOpacity() + ' ' + before + ' > ' + st(this));
        return r;
    };
    var inc = Game_Player.prototype.increaseSteps;
    Game_Player.prototype.increaseSteps = function() {
        var c0 = this._encounterCount;
        var r = inc.apply(this, arguments);
        if (on95() || ($gameMap && $gameMap.mapId() === 92)) log('S ' + frame + ' ' + $gameMap.mapId() + ' ' + idx() + ' ' + c0 + ' > ' + this._encounterCount + ' at ' + this.x + ',' + this.y);
        return r;
    };
    var exe = Game_Player.prototype.executeEncounter;
    Game_Player.prototype.executeEncounter = function() {
        var c0 = this._encounterCount, run = $gameMap.isEventRunning() ? 1 : 0;
        var r = exe.apply(this, arguments);
        log('X ' + frame + ' ' + $gameMap.mapId() + ' ' + idx() + ' run ' + run + ' ' + c0 + ' > ' + this._encounterCount);
        return r;
    };
    var uec = Game_Player.prototype.updateEncounterCount;
    Game_Player.prototype.updateEncounterCount = function() {
        var c0 = this._encounterCount;
        var r = uec.apply(this, arguments);
        log('U ' + frame + ' ' + $gameMap.mapId() + ' ' + idx() + ' ' + c0 + ' > ' + this._encounterCount);
        return r;
    };
    // the damage tables of every party member's ATTACK against the mole, in the mole's states now and with
    // SAD or ANGRY instead of its emotion: dmg[i][j] for the variance rolls randomInt(amp+1) = i, j
    function table(action, target, critical) {
        var random = Math.random, randomInt = Math.randomInt, result = target._result, amp = null, seq = [];
        var copy = Object.create(Game_ActionResult.prototype); if (result) Object.assign(copy, result);
        target._result = copy;
        Math.randomInt = function(n) { if (amp === null) amp = n - 1; return randomInt.call(Math, n); };
        Math.random = function() { return seq.length ? seq.shift() : 0; };
        try {
            action.makeDamageValue(target, critical);
            var rows = [];
            for (var i = 0; i <= amp; i++) {
                var row = [];
                for (var j = 0; j <= amp; j++) {
                    seq = [(i + 0.5) / (amp + 1), (j + 0.5) / (amp + 1)];
                    row.push(action.makeDamageValue(target, critical));
                }
                rows.push(row.join(' '));
            }
            return 'amp ' + amp + ' [' + rows.join(' | ') + ']';
        } catch (e) { return 'err ' + e; }
        finally { Math.random = random; Math.randomInt = randomInt; target._result = result; }
    }
    function withEmotion(enemy, emotion) {
        var e = Object.create(Object.getPrototypeOf(enemy));
        Object.assign(e, enemy);
        var ids = { SAD: 10, ANGRY: 14, HAPPY: 6 };
        e._states = enemy._states.filter(function(id) { return [6, 10, 14].indexOf(id) < 0; });
        if (emotion) e._states.push(ids[emotion]);
        e._stateTurns = Object.assign({}, enemy._stateTurns);
        return e;
    }
    var apply = Game_Action.prototype.apply;
    Game_Action.prototype.apply = function(target) {
        var troop = $gameTroop._troopId;
        if (!(troop >= 541 && troop <= 543)) return apply.apply(this, arguments);
        var i0 = idx(), hp0 = target.hp, mp0 = target.mp, item = this.item();
        var r = apply.apply(this, arguments);
        var res = target.result();
        log('A ' + frame + ' ' + troop + ' ' + this.subject().name() + ' item ' + (item ? item.id : 0) + ' > ' + target.name() + ' at ' + i0 +
            ' calls ' + (idx() - i0) + ' hp ' + hp0 + '>' + target.hp + ' mp ' + mp0 + '>' + target.mp + ' ' +
            (res.missed ? 'MISS' : res.evaded ? 'EVADE' : res.critical ? 'CRIT' : 'HIT') + ' ' + res.hpDamage + ' ' + res.mpDamage +
            ' states ' + target.states().map(function(s) { return s.id; }).join(','));
        return r;
    };
    var bstart = BattleManager.startTurn;
    BattleManager.startTurn = function() {
        try {
            var troop = $gameTroop._troopId;
            if (troop >= 541 && troop <= 543 && $gameTroop.turnCount() === 0) {
                var mole = $gameTroop.members()[0];
                log('T ' + frame + ' troop ' + troop + ' mole hp ' + mole.hp + '/' + mole.mhp + ' mp ' + mole.mp + ' states ' +
                    mole.states().map(function(s) { return s.id + ':' + s.name; }).join(','));
                $gameParty.members().forEach(function(actor) {
                    ['', 'SAD', 'ANGRY'].forEach(function(emo) {
                        var target = emo ? withEmotion(mole, emo) : mole;
                        var SK = { OMORI: 21, KEL: 103, AUBREY: 64, HERO: 143 }; var act = new Game_Action(actor); act.setSkill(SK[actor.name()] || 21);
                        log('D ' + troop + ' ' + actor.name() + ' skill ' + act.item().id + ' ' + (emo || 'now') + ' hit ' + act.itemHit(target) +
                            ' cri ' + act.itemCri(target) + ' normal ' + table(act, target, false) + ' crit ' + table(act, target, true));
                    });
                });
            }
        } catch (e) { log('T error ' + e); }
        return bstart.apply(this, arguments);
    };
    var mec = Game_Player.prototype.makeEncounterCount;
    Game_Player.prototype.makeEncounterCount = function() {
        var i0 = idx();
        var r = mec.apply(this, arguments);
        log('R ' + frame + ' ' + ($gameMap ? $gameMap.mapId() : 0) + ' ' + i0 + ' ' + this._encounterCount + ' step ' + ($gameMap ? $gameMap.encounterStep() : 0));
        return r;
    };
    var setup = BattleManager.setup;
    BattleManager.setup = function(troopId) {
        log('B ' + frame + ' ' + troopId + ' ' + idx());
        if (STREAM && REFB[troopId] && !NOFORCE) { off = REFB[troopId] - idx(); mode = null; setMode('battle'); }
        return setup.apply(this, arguments);
    };
    // message boxes: start (with the event and text), the frame the rest of the text is shown at once (a press),
    // the frame typing ends, close; with the letter sound counter
    var wmUpdate = Window_Message.prototype.update;
    Window_Message.prototype.update = function() {
        var fast0 = !!this._showFast, ts0 = this._textState, sc0 = this._soundCount, i0 = idx();
        var r = wmUpdate.apply(this, arguments);
        var ts = this._textState;
        if (ts && ts !== this._wpLastTs) {
            this._wpLastTs = ts;
            log('W text ' + frame + ' ' + i0 + ' ' + ($gameParty.inBattle() ? 'battle' : 'map') + ' ' + JSON.stringify(ts.text));
        }
        if (ts && !ts0) {
            var it = $gameMap && $gameMap._interpreter, ref = '';
            try { var inner = it; while (inner && inner._childInterpreter && inner._childInterpreter.isRunning()) inner = inner._childInterpreter; ref = inner ? inner._eventId + ',' + inner._index : ''; } catch (e) {}
            if ($gameParty.inBattle()) ref = 'troop ' + $gameTroop._troopId + ',' + ($gameTroop._interpreter ? $gameTroop._interpreter._index : '');
            log('W start ' + frame + ' ' + i0 + ' ' + ref + ' len ' + ts.text.length + ' ' + JSON.stringify(ts.text.slice(0, 60)));
        }
        if (ts && this._showFast && !fast0) log('W fast ' + frame + ' ' + i0 + ' at ' + ts.index + '/' + ts.text.length + ' sc ' + sc0 + '>' + this._soundCount);
        if (ts0 && !ts) log('W end ' + frame + ' ' + i0 + ' sc ' + this._soundCount);
        if (ts) log('W t ' + frame + ' ' + ts.index + ' sc ' + this._soundCount + ' calls ' + (idx() - i0) + ' in ' + Input.isTriggered('ok') + Input.isTriggered('cancel') + ' wait ' + this._waitCount + ' p ' + (this.pause ? 1 : 0) + ' f ' + (this._showFast ? 1 : 0) + ' l ' + (this._lineShowFast ? 1 : 0));
        return r;
    };
    var term = Window_Message.prototype.terminateMessage;
    Window_Message.prototype.terminateMessage = function() {
        log('W close ' + frame + ' ' + idx());
        return term.apply(this, arguments);
    };
    var sinp = BattleManager.startInput;
    BattleManager.startInput = function() {
        log('I ' + frame + ' turn ' + $gameTroop.turnCount() + ' ' + idx());
        return sinp.apply(this, arguments);
    };
    var gs = SceneManager.goto;
    SceneManager.goto = function(sceneClass) {
        log('G ' + frame + ' ' + (sceneClass ? sceneClass.name : '-') + ' ' + idx());
        return gs.apply(this, arguments);
    };
})();
