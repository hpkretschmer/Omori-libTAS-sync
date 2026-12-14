//=============================================================================
// TAS Display: general information (key 1)
//-----------------------------------------------------------------------------
//   map 124 NEIGHBOR'S ROOM "Neighbor's Room"   (id, editor name, name shown
//                                                 by the game)
//   pos 35,53  real 35.00,53.00  up  dash moving  (tile and exact position of
//                                                 the player, direction)
//   click 8,44  dest 8,44                         (tile clicked with the
//                                                 mouse, destination)
//   front ev 12 action  here ev 5 touch           (events in front of and
//                                                 under the player, trigger)
//   control yes / control no (event 12 running)   (whether the player can
//                                                 move and interact now:
//                                                 Game_Player.canMove with
//                                                 the game's plugins, an
//                                                 active map scene, no
//                                                 transfer; else the reason)
//   #1001 4  #1002 1  #1003 2  S1607 off          (temporary variables)
//   Scene_Map  lag 37 here, 712 total             (lag: frames of libTAS in
//                                                 which the scene did not
//                                                 update, e.g. while it
//                                                 prepares)
// In battles: the turn, instead of the map lines.
// INFO_LOG=file: logs each change of the control line ("frame F control ..."),
// F the libTAS frame.
//=============================================================================

(function() {
    'use strict';

    var directions = { 2: 'down', 4: 'left', 6: 'right', 8: 'up' };
    var triggers = ['action', 'touch', 'ev touch', 'autorun', 'parallel'];

    /* Last map tile clicked (or dragged over) with the mouse, null if none */
    var clickedTile = null;

    //-------------------------------------------------------------------------
    // Lag
    //-------------------------------------------------------------------------

    /* Whether the scene updated in the current frame of libTAS */
    var sceneUpdated = false;
    var lagTotal = 0;
    var lagHere = 0;
    var lagScene = null;

    var updateScene = SceneManager.updateScene;
    SceneManager.updateScene = function() {
        var scene = this._scene;
        updateScene.apply(this, arguments);
        if (scene && scene === this._scene && this.isCurrentSceneStarted())
            sceneUpdated = true;
    };

    /* libtas_web.js calls this at the end of each frame of libTAS (frames
     * that it holds back while files load are not frames of libTAS) */
    var afterFrame = window.__libtasAfterFrame;
    var haveFrames = false;
    var log = TasDisplay.logger('INFO_LOG');
    var lastControl = null;
    window.__libtasAfterFrame = function(frame) {
        haveFrames = true;
        if (log.enabled && window.Scene_Map && SceneManager._scene instanceof Scene_Map && window.$gamePlayer) {
            var c = controlText();
            if (c !== lastControl) {
                lastControl = c;
                log('frame ' + frame + ' ' + c);
            }
        }
        var scene = SceneManager._scene;
        if (scene !== lagScene) {
            lagScene = scene;
            lagHere = 0;
        }
        if (!sceneUpdated) {
            lagTotal++;
            lagHere++;
        }
        sceneUpdated = false;
        if (afterFrame)
            afterFrame.apply(this, arguments);
    };

    //-------------------------------------------------------------------------
    // Lines
    //-------------------------------------------------------------------------

    function round2(value) {
        return (Math.round(value * 100) / 100).toFixed(2);
    }

    function eventsText(x, y) {
        return $gameMap.eventsXy(x, y).filter(function(event) {
            return event.page() && !event._erased;
        }).map(function(event) {
            return 'ev ' + event.eventId() + ' ' + (triggers[event._trigger] || event._trigger);
        }).join(', ');
    }

    function valueText(value) {
        if (value === true)
            return 'on';
        if (value === false)
            return 'off';
        return String(value);
    }

    /* Whether the player has control (can move and interact) and, if not, why: the conditions under which
     * Scene_Map.updateMain passes an active scene to Game_Player.update and moveByInput/triggerAction run
     * (Game_Player.canMove includes the plugins' changes: character tag, stop movement, region events) */
    function controlText() {
        var scene = SceneManager._scene;
        var p = $gamePlayer;
        var why = [];
        if (SceneManager.isSceneChanging() || !scene.isActive())
            why.push('scene not active');
        if (p.isTransferring())
            why.push('transfer');
        var can = false;
        try { can = p.canMove(); } catch (e) { why.push('canMove error'); }
        if (!can) {
            if ($gameMap.isEventRunning()) {
                var it = $gameMap._interpreter;
                var id = it && it.eventId ? it.eventId() : 0;
                why.push(id ? 'event ' + id + ' running' : 'common event running');
            }
            if ($gameMessage.isBusy())
                why.push('message');
            if (p.isMoveRouteForcing())
                why.push('move route');
            if (p.areFollowersGathering())
                why.push('followers gathering');
            if (scene._mapCharacterTag && scene._mapCharacterTag.opacity > 0)
                why.push('character tag');
            if ($gameTemp.isStopMapPlayerMovement && $gameTemp.isStopMapPlayerMovement())
                why.push('movement stopped');
            if (!why.length)
                why.push('canMove false');
        }
        return why.length ? 'control no (' + why.join(', ') + ')' : 'control yes';
    }

    function mapLines() {
        var lines = [];
        var id = $gameMap.mapId();
        var info = window.$dataMapInfos ? $dataMapInfos[id] : null;
        var display = $gameMap.displayName ? $gameMap.displayName() : '';
        lines.push('map ' + id + (info ? ' ' + info.name : '') + (display ? ' "' + display + '"' : ''));

        var p = $gamePlayer;
        var state = [];
        if (p.isDashing())
            state.push('dash');
        if (p.isMoving())
            state.push('moving');
        if (p.isJumping())
            state.push('jump');
        lines.push('pos ' + p.x + ',' + p.y + '  real ' + round2(p._realX) + ',' + round2(p._realY) + '  ' +
            (directions[p.direction()] || p.direction()) + (state.length ? '  ' + state.join(' ') : ''));

        var dest = $gameTemp.isDestinationValid() ? $gameTemp.destinationX() + ',' + $gameTemp.destinationY() : '-';
        lines.push('click ' + (clickedTile ? clickedTile.x + ',' + clickedTile.y : '-') + '  dest ' + dest);

        lines.push(controlText());

        if (window.$dataMap) {
            var d = p.direction();
            var front = eventsText($gameMap.roundXWithDirection(p.x, d), $gameMap.roundYWithDirection(p.y, d));
            var here = eventsText(p.x, p.y);
            if (front || here)
                lines.push((front ? 'front ' + front : '') + (front && here ? '  ' : '') + (here ? 'here ' + here : ''));
        }
        return lines;
    }

    function update(shown) {
        var onMap = window.Scene_Map && SceneManager._scene instanceof Scene_Map && window.$gameMap && window.$gamePlayer;
        /* While the mouse button is held, the game moves to the tile under
         * the mouse, also when dragging */
        if (onMap && TouchInput.isPressed()) {
            clickedTile = {
                x: $gameMap.canvasToMapX(TouchInput.x),
                y: $gameMap.canvasToMapY(TouchInput.y)
            };
        }
        if (!shown)
            return [];

        var lines = [];
        if (onMap)
            lines = mapLines();
        else if (window.Scene_Battle && SceneManager._scene instanceof Scene_Battle && window.$gameTroop)
            lines.push('battle troop ' + $gameTroop._troopId + '  turn ' + $gameTroop.turnCount());
        if (window.$gameVariables && window.$gameSwitches) {
            lines.push('#1001 ' + valueText($gameVariables.value(1001)) + '  #1002 ' + valueText($gameVariables.value(1002)) +
                '  #1003 ' + valueText($gameVariables.value(1003)) + '  S1607 ' + valueText($gameSwitches.value(1607)));
        }
        var scene = SceneManager._scene ? SceneManager._scene.constructor.name : '-';
        lines.push(scene + (haveFrames ? '  lag ' + lagHere + ' here, ' + lagTotal + ' total' : ''));
        return lines;
    }

    TasDisplay.register({ id: 'info', key: 1, title: 'info', area: 'left', update: update });
})();
