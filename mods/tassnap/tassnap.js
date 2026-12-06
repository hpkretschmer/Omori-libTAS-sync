//=============================================================================
// TAS Snap: in-game savestates at map transfers
//=============================================================================
// Two kinds of runs, set up in <game folder>/tassnap/config.json (paths in it
// are relative to that folder) or with environment variables:
//
// Full runs (the TAS movie): with "record": "<folder>", at each map transfer,
// when the new map scene is created (the old map is gone, the transfer is still
// to do), the mod writes the game state into <folder>/NNNN-fF-mA-mB.snap.gz
// (transfer NNNN at frame F from map A to map B): the save contents (as a save
// file has them, with the running event that made the transfer), the number of
// Math.random calls so far, Graphics.frameCount, the input state, $gameTemp,
// $gameMessage and the music. <folder>/index.tsv lists them.
//
// Test runs (movies made by tools/tassnap.py make, which press Scroll Lock on
// every other frame while the game boots): the game goes from the boot to the map scene of the snapshot
// "load": "<file>" instead of the title screen, with that state: the scene does
// the transfer as in the full run (fade, autorun and parallel events, the rest
// of the running event), and Math.random is called until it has been called as
// many times as in the full run. A test run records into "test_record" (default
// "test") and traces into "test_trace" (default "test.trace").
//
// Trace ("trace": "<file>"): one line per frame with a fingerprint of the game
// state, to compare a test run with the full run (tools/tassnap.py compare).
//
// Environment variables override config.json: TASSNAP_DIR (instead of
// <game folder>/tassnap), TASSNAP_RECORD, TASSNAP_TRACE (for the run, full or
// test) and TASSNAP_LOAD (makes the run a test run, also without Scroll Lock).
//
// Frames are the page frames of libtas_web.js (window.__libtasAfterFrame),
// which are the movie's frames. The mod does not call Math.random or change the
// game in full runs, so movies sync with and without it.
//=============================================================================
(function() {
    var fs = null, path = null, zlib = null, gameFolder = '.';
    try {
        fs = process.mainModule.require('fs');
        path = process.mainModule.require('path');
        zlib = process.mainModule.require('zlib');
        gameFolder = path.dirname(path.dirname(process.mainModule.filename));
    } catch (e) {
        return;
    }
    var env = process.env;
    var baseDir = env.TASSNAP_DIR || path.join(gameFolder, 'tassnap');
    var config = {};
    try {
        config = JSON.parse(fs.readFileSync(path.join(baseDir, 'config.json'), 'utf8'));
    } catch (e) {
        config = {};
    }
    function resolve(value) {
        return value ? path.resolve(baseDir, String(value)) : '';
    }
    function setting(envName, key, defaultValue) {
        if (env[envName] !== undefined)
            return resolve(env[envName]);
        return resolve(config[key] !== undefined ? config[key] : defaultValue);
    }

    /* Scroll Lock while the game boots: a test movie */
    var SCROLL_LOCK = 145;
    var marker = false;
    var markerFrame = 0;
    function onKey(event) {
        if (event.keyCode === SCROLL_LOCK && !marker) {
            marker = true;
            markerFrame = currentFrame();
        }
    }
    document.addEventListener('keydown', onKey, true);

    /* Set when the game has booted (Scene_Boot.start) */
    var recordDir = '', loadFile = '', traceFile = '';
    function chooseMode() {
        document.removeEventListener('keydown', onKey, true);
        if (env.TASSNAP_LOAD || (marker && config.load)) {
            loadFile = setting('TASSNAP_LOAD', 'load', '');
            recordDir = setting('TASSNAP_RECORD', 'test_record', 'test');
            traceFile = setting('TASSNAP_TRACE', 'test_trace', 'test.trace');
        } else {
            if (marker)
                notice('Scroll Lock held while booting, but no "load" in ' + path.join(baseDir, 'config.json'));
            recordDir = setting('TASSNAP_RECORD', 'record', '');
            traceFile = setting('TASSNAP_TRACE', 'trace', '');
        }
    }

    /* Format of the snapshots */
    var SNAP_VERSION = 3;

    var notices = [];
    function notice(text) {
        notices.push(text);
        console.log('TAS Snap: ' + text);
    }

    //-------------------------------------------------------------------------
    // Frames
    //-------------------------------------------------------------------------

    /* The last page frame that ended; the frame in progress is the next one */
    var lastFrame = 0;
    /* first frame that ended after this mod was loaded */
    var loadedFrame = 0;
    function currentFrame() {
        return lastFrame + 1;
    }

    //-------------------------------------------------------------------------
    // Math.random calls
    //-------------------------------------------------------------------------

    /* With the RNG tracer of the TAS Display (loaded before this mod), its
     * total; otherwise the calls counted by a wrapper (when the tracer comes
     * after this mod, it wraps the wrapper, so that its sources stay right) */
    var tracer = (window.TasDisplay && TasDisplay.rng && TasDisplay.rng.advance) ? TasDisplay.rng : null;
    var ownCount = 0;
    if (!tracer) {
        var innerRandom = Math.random;
        Math.random = function() {
            ownCount++;
            return innerRandom.apply(this, arguments);
        };
    }
    var countKind = tracer ? 'tracer' : 'own';
    function rngCount() {
        return tracer ? tracer.nextIndex() - 1 : ownCount;
    }
    function advanceRng(count) {
        if (tracer) {
            tracer.advance(count, 'TAS Snap load');
        } else {
            for (var i = 0; i < count; i++)
                Math.random();
        }
    }

    //-------------------------------------------------------------------------
    // State
    //-------------------------------------------------------------------------

    /* Own fields of `object` that JSON keeps as they are (no functions, no
     * objects with a class), as a plain copy; JSON.stringify does not change
     * the object, unlike JsonEx */
    function plainFields(object) {
        var fields = {};
        if (!object)
            return fields;
        Object.keys(object).forEach(function(key) {
            var value = object[key];
            if (!isPlain(value, 0))
                return;
            fields[key] = JSON.parse(JSON.stringify(value === undefined ? null : value));
        });
        return fields;
    }
    function isPlain(value, depth) {
        if (value === null || value === undefined)
            return true;
        var type = typeof value;
        if (type === 'number' || type === 'string' || type === 'boolean')
            return true;
        if (type !== 'object' || depth > 6)
            return false;
        var proto = Object.getPrototypeOf(value);
        if (proto !== Object.prototype && proto !== Array.prototype)
            return false;
        return Object.keys(value).every(function(key) {
            return isPlain(value[key], depth + 1);
        });
    }
    function setFields(object, fields) {
        if (!object || !fields)
            return;
        Object.keys(fields).forEach(function(key) {
            object[key] = fields[key];
        });
    }

    var INPUT_FIELDS = ['_currentState', '_previousState', '_latestButton', '_pressedTime',
                        '_dir4', '_dir8', '_preferredAxis'];
    function inputState() {
        var state = {};
        INPUT_FIELDS.forEach(function(key) {
            state[key] = JSON.parse(JSON.stringify(Input[key] === undefined ? null : Input[key]));
        });
        return state;
    }

    /* Items of a cache of ImageManager or AudioManager, the least recently
     * used first: [key, ms since last use, reservation id, state]. The state is
     * "ready" (loaded), "request" (an image only requested, loaded when first
     * drawn, possibly a file that does not exist) or "other" (loading, error).
     * A test run loads (or requests) the same files when it loads the state and
     * gives them the same age and reservation, so that the game later finds
     * them in its caches, and drops the same ones, as in the full run (a file
     * that is not cached can take frames to load, e.g. battle animations) */
    function cacheItems(cache, isImage) {
        if (!cache || !cache._items)
            return [];
        var items = cache._items;
        var now = Date.now();
        return Object.keys(items).sort(function(a, b) {
            return (items[a].touch - items[b].touch) || (a < b ? -1 : a > b ? 1 : 0);
        }).map(function(key) {
            var item = items[key];
            var state = 'other';
            if (isImage) {
                var bitmap = item.bitmap;
                if (bitmap.isError && bitmap.isError())
                    state = 'other';
                else if (bitmap.isReady())
                    state = 'ready';
                else if (bitmap._loadingState === 'pending')
                    state = 'request';
            } else if (item.buffer && item.buffer.isReady() && !item.buffer.isError()) {
                state = 'ready';
            }
            return [key, now - item.touch, item.reservationId === undefined ? null : item.reservationId, state];
        });
    }
    function restoreItem(cache, item, now) {
        var entry = cache && cache._items && cache._items[item[0]];
        if (!entry)
            return false;
        entry.touch = now - item[1];
        if (item[2] !== null)
            entry.reservationId = item[2];
        return true;
    }
    function loadCaches(snap) {
        var now = Date.now();
        /* the Atlas Loader gives images of atlases from the atlas: the
         * original functions cache the file itself, as the full run had it */
        var atlas = window._TDS_ && _TDS_.AtlasLoader;
        var loadImage = (atlas && atlas.ImageManager_loadNormalBitmap) || ImageManager.loadNormalBitmap;
        var requestImage = (atlas && atlas.ImageManager_requestNormalBitmap) || ImageManager.requestNormalBitmap;
        var missing = [];
        (snap.images || []).forEach(function(item) {
            var key = item[0], state = item[3];
            var colon = key.lastIndexOf(':');
            if (key === 'empty') {
                ImageManager.loadEmptyBitmap();
            } else if (colon < 0) {
                /* an image of an atlas (the Atlas Loader caches it under its
                 * path, without a hue): left out, the game makes it again from
                 * its atlas (which is cached) without loading anything, and
                 * making it here loads more at once (libTAS hung on that) */
                return;
            } else if (colon > 0 && (state === 'ready' || state === 'request')) {
                var file = key.slice(0, colon), hue = Number(key.slice(colon + 1)) || 0;
                (state === 'ready' ? loadImage : requestImage).call(ImageManager, file, hue);
            }
            if (!restoreItem(ImageManager._imageCache, item, now))
                missing.push(key + ' (' + state + ')');
        });
        if (AudioManager.loadAudio) {
            (snap.audio || []).forEach(function(item) {
                if (item[3] === 'ready')
                    AudioManager.loadAudio(item[0]);
                if (!restoreItem(AudioManager._cache, item, now))
                    missing.push(item[0] + ' (' + item[3] + ')');
            });
        }
        if (missing.length)
            trace('## not cached after loading: ' + missing.join(' '));
    }

    function snapshot(seq) {
        return {
            version: SNAP_VERSION,
            seq: seq,
            frame: currentFrame(),
            fromMap: $gameMap.mapId(),
            toMap: $gamePlayer.newMapId(),
            rng: rngCount(),
            rngKind: countKind,
            frameCount: Graphics.frameCount,
            previousScene: SceneManager._previousClass ? SceneManager._previousClass.name : null,
            input: inputState(),
            temp: plainFields($gameTemp),
            message: plainFields($gameMessage),
            bgm: AudioManager.saveBgm(),
            bgs: AudioManager.saveBgs(),
            images: cacheItems(ImageManager._imageCache, true),
            audio: cacheItems(AudioManager._cache, false),
            contents: JsonEx.stringify(DataManager.makeSaveContents())
        };
    }

    //-------------------------------------------------------------------------
    // Recording
    //-------------------------------------------------------------------------

    var seq = 0;
    function setupRecording() {
        if (!recordDir)
            return;
        try {
            fs.mkdirSync(recordDir);
        } catch (e) {
        }
        try {
            fs.readdirSync(recordDir).forEach(function(name) {
                if (/^\d{4}-.*\.snap\.gz$/.test(name))
                    fs.unlinkSync(path.join(recordDir, name));
            });
            fs.writeFileSync(path.join(recordDir, 'index.tsv'),
                             'seq\tframe\tfrom\tto\trng\tfile\n');
        } catch (e) {
            notice('cannot write ' + recordDir + ': ' + e.message);
            recordDir = '';
        }
        notice('records into ' + recordDir);
    }

    function record() {
        seq++;
        var snap = snapshot(seq);
        var name = ('000' + seq).slice(-4) + '-f' + snap.frame + '-m' + snap.fromMap + '-m' + snap.toMap + '.snap.gz';
        try {
            fs.writeFileSync(path.join(recordDir, name), zlib.gzipSync(Buffer.from(JSON.stringify(snap))));
            fs.appendFileSync(path.join(recordDir, 'index.tsv'),
                              [seq, snap.frame, snap.fromMap, snap.toMap, snap.rng, name].join('\t') + '\n');
        } catch (e) {
            notice('cannot write ' + name + ': ' + e.message);
        }
        trace('## snap ' + seq + ' frame ' + snap.frame + ' map ' + snap.fromMap + ' > ' + snap.toMap + ' rng ' + snap.rng);
    }

    //-------------------------------------------------------------------------
    // Loading
    //-------------------------------------------------------------------------

    var pending = null;
    function setupLoad() {
        if (!loadFile)
            return;
        try {
            pending = JSON.parse(zlib.gunzipSync(fs.readFileSync(loadFile)).toString('utf8'));
        } catch (e) {
            notice('cannot read ' + loadFile + ': ' + e.message);
            pending = null;
        }
        if (pending && pending.version !== SNAP_VERSION) {
            notice(loadFile + ' was written by another version of this mod: record it again');
            pending = null;
        }
        if (pending && pending.rngKind !== countKind) {
            notice(loadFile + ' counts Math.random with "' + pending.rngKind + '", this run with "' + countKind +
                   '": enable the TAS Display in both runs or in neither');
            pending = null;
        }
        if (pending)
            notice('loads ' + loadFile + ' (transfer ' + pending.seq + ', frame ' + pending.frame + ')');
    }

    /* Restores the state into the new game objects, right before the map
     * scene of the transfer is created */
    function restore(snap) {
        loadCaches(snap);
        DataManager.createGameObjects();
        DataManager.extractSaveContents(JsonEx.parse(snap.contents));
        setFields($gameTemp, snap.temp);
        setFields($gameMessage, snap.message);
        INPUT_FIELDS.forEach(function(key) {
            Input[key] = snap.input[key];
        });
        if (snap.bgm && snap.bgm.name)
            AudioManager.playBgm(snap.bgm, snap.bgm.pos);
        else
            AudioManager.stopBgm();
        if (snap.bgs && snap.bgs.name)
            AudioManager.playBgs(snap.bgs, snap.bgs.pos);
        else
            AudioManager.stopBgs();
        AudioManager.stopMe();
        var behind = snap.rng - rngCount();
        if (behind < 0)
            notice('the RNG is already ' + (-behind) + ' calls past the state (it cannot go back)');
        advanceRng(behind);
        Graphics.frameCount = snap.frameCount;
        var previous = snap.previousScene && window[snap.previousScene];
        SceneManager._previousClass = (typeof previous === 'function') ? previous : Scene_Map;
        seq = snap.seq;
    }

    var bootStart = Scene_Boot.prototype.start;
    var booted = false;
    Scene_Boot.prototype.start = function() {
        if (booted)
            return bootStart.apply(this, arguments);
        booted = true;
        chooseMode();
        setupTrace();
        trace('## boot frame ' + currentFrame() + ' loaded at ' + loadedFrame + ' marker ' + marker +
              (markerFrame ? ' at ' + markerFrame : '') + (loadFile ? ' load ' + loadFile : ''));
        setupRecording();
        setupLoad();
        bootStart.apply(this, arguments);
        if (pending && !DataManager.isBattleTest() && !DataManager.isEventTest()) {
            /* the splash screens plugin turns the first scene change into the splash screens */
            if (window.Galv && Galv.ASPLASH)
                Galv.ASPLASH.splashed = true;
            SceneManager.goto(Scene_Map);
        }
    };

    var mapCreate = Scene_Map.prototype.create;
    Scene_Map.prototype.create = function() {
        if (pending) {
            var snap = pending;
            pending = null;
            restore(snap);
            trace('## load ' + path.basename(loadFile) + ' seq ' + snap.seq + ' frame ' + currentFrame() +
                  ' (recorded at ' + snap.frame + ') rng ' + rngCount());
        } else if (recordDir && $gamePlayer.isTransferring()) {
            record();
        }
        mapCreate.apply(this, arguments);
    };

    //-------------------------------------------------------------------------
    // Trace
    //-------------------------------------------------------------------------

    var traceFd = null;
    function setupTrace() {
        if (!traceFile)
            return;
        try {
            fs.writeFileSync(traceFile, '');
            traceFd = fs.openSync(traceFile, 'a');
        } catch (e) {
            notice('cannot write ' + traceFile + ': ' + e.message);
        }
    }
    function trace(line) {
        if (traceFd !== null)
            fs.writeSync(traceFd, line + '\n');
    }

    /* FNV-1a of a string, as 8 hex digits */
    function hash(text) {
        var h = 0x811c9dc5;
        for (var i = 0; i < text.length; i++) {
            h ^= text.charCodeAt(i);
            h = Math.imul(h, 0x01000193) >>> 0;
        }
        return ('0000000' + h.toString(16)).slice(-8);
    }

    function interpreterText(interpreter) {
        var parts = [];
        while (interpreter) {
            parts.push(interpreter._eventId + ':' + interpreter._index + ':' + interpreter._waitCount + ':' +
                       (interpreter._waitMode || '') + ':' + (interpreter._list ? interpreter._list.length : '-'));
            interpreter = interpreter._childInterpreter;
        }
        return parts.join('>');
    }

    function eventsText() {
        return $gameMap.events().map(function(event) {
            return [event.eventId(), event._x, event._y, event._realX, event._realY, event._direction,
                    event._stopCount, event._moveRouteIndex, event._waitCount, event._pageIndex,
                    event._erased ? 1 : 0, event._locked ? 1 : 0, event._opacity,
                    interpreterText(event._interpreter)].join(',');
        }).join(';');
    }

    function fingerprint() {
        var scene = SceneManager._scene;
        var fields = ['f=' + lastFrame, 'rng=' + rngCount(), 'scene=' + (scene ? scene.constructor.name : '-'),
                      'gfc=' + Graphics.frameCount,
                      /* cached images (files, not images of atlases, which a test run does not
                       * restore) and sounds */
                      'cache=' + Object.keys(ImageManager._imageCache._items || {}).filter(function(key) {
                          return key.indexOf(':') >= 0;
                      }).length + ',' +
                          Object.keys((AudioManager._cache && AudioManager._cache._items) || {}).length,
                      'keys=' + Object.keys(Input._currentState).filter(function(key) {
                          return Input._currentState[key];
                      }).sort().join(',')];
        if (typeof $gameMap !== 'undefined' && $gameMap && $gamePlayer && $gameMap.mapId()) {
            fields.push('map=' + $gameMap.mapId());
            fields.push('player=' + [$gamePlayer._x, $gamePlayer._y, $gamePlayer._realX, $gamePlayer._realY,
                                     $gamePlayer._direction, $gamePlayer.isTransferring() ? 1 : 0].join(','));
            fields.push('int=' + interpreterText($gameMap._interpreter));
            fields.push('ev=' + hash(eventsText()));
            fields.push('ce=' + hash(($gameMap._commonEvents || []).map(function(common) {
                return common ? interpreterText(common._interpreter) : '';
            }).join(';')));
            fields.push('sw=' + hash(JSON.stringify($gameSwitches._data)));
            fields.push('var=' + hash(JSON.stringify($gameVariables._data)));
            fields.push('ss=' + hash(JSON.stringify($gameSelfSwitches._data)));
            fields.push('msg=' + ($gameMessage.isBusy() ? 1 : 0) + ',' + $gameMessage._texts.length);
            fields.push('screen=' + [$gameScreen._brightness, $gameScreen._fadeOutDuration,
                                     $gameScreen._fadeInDuration].join(','));
            if (scene && scene._fadeDuration !== undefined)
                fields.push('fade=' + scene._fadeDuration + ',' + scene._fadeSign);
        }
        return fields.join(' ');
    }

    var afterFrame = window.__libtasAfterFrame;
    window.__libtasAfterFrame = function(frame) {
        lastFrame = frame;
        if (!loadedFrame)
            loadedFrame = frame;
        if (traceFd !== null) {
            try {
                trace(fingerprint());
            } catch (e) {
                trace('f=' + frame + ' error ' + e.message);
            }
        }
        if (afterFrame)
            afterFrame.apply(this, arguments);
    };

})();
