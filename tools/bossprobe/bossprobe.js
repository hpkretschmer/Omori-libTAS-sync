//=============================================================================
// Boss probe: logs what tools/bossseed.py needs to simulate the random numbers
// before the BOSS fight in the Forest Playground (its --timeline):
//   R index kind steps count map id list n   the encounter counter was rolled
//   S index value count                      a step lowered it
//   X index running                          an encounter check (1: an event runs)
//   B index troop                            a battle starts (the log ends at 547)
//   M update index ev39 route i code c ...   BERLY's move route commands (map 92)
//   I update index evN line l code c         commands of events 38 and 39 (map 92)
// index: the RNG tracer's index of the next Math.random call, so it needs the
// TAS Display mod. update: map updates since the start.
// The log goes to the file in the environment variable BOSSPROBE_LOG, or to
// bossprobe.log in the game folder. Play the movie up to the fight with the
// probe; it does not change the game or its random numbers.
//=============================================================================

(function() {
    var fs = process.mainModule.require('fs');
    var path = process.mainModule.require('path');
    var FILE = process.env.BOSSPROBE_LOG || process.env.ENC_LOG ||
        path.join(window.TasDisplay ? TasDisplay.gameFolder : path.dirname(path.dirname(process.mainModule.filename)),
                  'bossprobe.log');
    var out = [];
    function log(s) { if (s[0] !== 'X') lastX = ''; out.push(s); if (out.length >= 200) flush(); }
    function flush() { if (out.length) { fs.appendFileSync(FILE, out.join('\n') + '\n'); out = []; } }
    window.addEventListener('beforeunload', flush);
    setInterval(flush, 2000);
    function idx() { return window.TasDisplay && TasDisplay.rng ? TasDisplay.rng.nextIndex() : -1; }
    var inExecute = false;
    var updates = 0;
    var mapUpdate = Game_Map.prototype.update;
    Game_Map.prototype.update = function() { updates++; return mapUpdate.apply(this, arguments); };
    var lastX = '';
    var make = Game_Player.prototype.makeEncounterCount;
    Game_Player.prototype.makeEncounterCount = function() {
        var i = idx();
        make.apply(this, arguments);
        log('R ' + i + ' ' + (inExecute ? 'expire' : 'transfer') + ' ' + $gameMap.encounterStep() + ' ' + this._encounterCount +
            ' map ' + $gameMap.mapId() + ' list ' + $gameMap.encounterList().length);
    };
    var update = Game_Player.prototype.updateEncounterCount;
    Game_Player.prototype.updateEncounterCount = function() {
        if (this.canEncounter())
            log('S ' + idx() + ' ' + this.encounterProgressValue() + ' ' + this._encounterCount);
        return update.apply(this, arguments);
    };
    var execute = Game_Player.prototype.executeEncounter;
    Game_Player.prototype.executeEncounter = function() {
        var key = idx() + ' ' + ($gameMap.isEventRunning() ? 1 : 0);
        if (key !== lastX) { log('X ' + key); lastX = key; }
        inExecute = true;
        try { return execute.apply(this, arguments); } finally { inExecute = false; }
    };
    var setup = BattleManager.setup;
    BattleManager.setup = function(troopId) {
        log('B ' + idx() + ' ' + troopId);
        setup.apply(this, arguments);
        if (troopId === 547) flush();
    };
    // timing of the cutscenes with random waits on map 92 (events 38 and 39)
    var processMove = Game_Character.prototype.processMoveCommand;
    Game_Character.prototype.processMoveCommand = function(command) {
        if ($gameMap.mapId() === 92 && this === $gameMap.event(39))
            log('M ' + updates + ' ' + idx() + ' ev39 route ' + this._moveRouteIndex + ' code ' + command.code +
                (command.parameters ? ' ' + JSON.stringify(command.parameters) : ''));
        return processMove.apply(this, arguments);
    };
    var executeCommand = Game_Interpreter.prototype.executeCommand;
    Game_Interpreter.prototype.executeCommand = function() {
        var c = this.currentCommand();
        if (c && $gameMap.mapId() === 92 && (this._eventId === 38 || this._eventId === 39) && c.code !== 505)
            log('I ' + updates + ' ' + idx() + ' ev' + this._eventId + ' line ' + (this._index + 1) + ' code ' + c.code);
        return executeCommand.apply(this, arguments);
    };
})();
