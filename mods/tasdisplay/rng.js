//=============================================================================
// TAS Display: RNG tracer (key 2)
//-----------------------------------------------------------------------------
// Shows how many times the game used its random number generator
// (Math.random) in the current frame, the values it got, and where the calls
// came from.
//
// All randomness of the game comes from Math.random. The libTAS fork seeds it
// with the initial time (the V8 flag --random-seed in the app manifest), so
// it is one sequence of numbers, and its state is the number of calls since
// boot, shown as "total" (without the call before this mod was loaded).
//
// Sources:
//   ev 12,1,23        map event 12, page 1, line 23 of its commands
//   CE 104,7          common event 104, line 7
//   troop 5,2,3       battle event of troop 5, page 2, line 3
//   text ev 12,1,23   message added by the command at ev 12,1,23,
//                     e.g. its letter sounds
//   ev 3,1,5 > CE 104,7  common event 104 called at ev 3,1,5
//   ev 12 move        autonomous movement of map event 12 (e.g. random)
//   ev 12 route 4     command 4 of a move route of event 12 (player and
//                     followers are "player" and "follower N")
// followed by the name of the function that called Math.random, e.g.
// "Game_Action.makeDamageValue". Lines are numbered as in the editor, from 1.
//
// Prediction: the display also shows the seed and the next values, computed
// from the seed as V8 does, and checks each call against them.
//
// Hotkey G: writes the next RNG_DUMP_COUNT (default 100000) values to
// RNG_DUMP_FILE (default rng_dump.txt in the game folder), one "index value"
// per line, as tools/rngtool.py dump. The values are computed, so the game's
// random numbers stay the same. Shift+G calls Math.random for real instead:
// make a savestate before and load it after.
//
// Environment variables:
//   RNG_TRACE_LOG    file to which every frame with calls is written, with
//                    each call ("#index value source")
//   RNG_DUMP_FILE, RNG_DUMP_COUNT   see the hotkey
//=============================================================================

(function() {
    'use strict';

    var MAX_LINES = 12;
    var MAX_VALUES = 6;

    var fs = TasDisplay.fs;
    var path = TasDisplay.path;
    var env = TasDisplay.env;
    var log = TasDisplay.logger('RNG_TRACE_LOG');

    var originalRandom = Math.random;

    /* Number of calls since this mod was loaded */
    var total = 0;

    /* Calls of the current frame, by source: their number, and the first
     * MAX_VALUES values */
    var frameCalls = new Map();

    function addCalls(source, count, value) {
        var calls = frameCalls.get(source);
        if (!calls) {
            calls = { count: 0, values: [] };
            frameCalls.set(source, calls);
        }
        calls.count += count;
        if (value !== undefined && calls.values.length < MAX_VALUES)
            calls.values.push(value);
    }
    var frameCount = 0;

    /* Lines of the calls of the current frame, for the log */
    var frameCallLines = [];

    //-------------------------------------------------------------------------
    // Prediction
    //-------------------------------------------------------------------------

    /* Seed of Math.random: the libTAS fork gives V8 the flag
     * --random-seed=<initial time> in the app manifest. Null without it. */
    var seed = null;
    try {
        var seedMatch = /--random-seed=(-?\d+)/.exec(nw.App.manifest['js-flags'] || '');
        if (seedMatch)
            seed = parseInt(seedMatch[1], 10);
    } catch (e) {
        seed = null;
    }

    /* Math.random of V8 6.5 (Runtime_GenerateRandomNumbers) is xorshift128+,
     * starting from the state (seed, seed): each value is the low 52 bits of
     * state0 + state1, divided by 2^52. V8 generates 62 values at once into a
     * cache of 64 doubles, returns them from the end, and keeps state0 and
     * state1 as doubles in the last 2 entries. Storing a double replaces a
     * NaN by the canonical NaN, so a state whose bits are a NaN becomes
     * 0x7FF8000000000000 after its block. 64-bit numbers are pairs of 32-bit
     * numbers [high, low] here (there is no BigInt in this V8). */
    var BLOCK = 62;
    var TWO32 = 4294967296;

    function shl(x, n) {
        return [((x[0] << n) | (x[1] >>> (32 - n))) >>> 0, (x[1] << n) >>> 0];
    }
    function shr(x, n) {
        return [x[0] >>> n, ((x[1] >>> n) | (x[0] << (32 - n))) >>> 0];
    }
    function xor(a, b) {
        return [(a[0] ^ b[0]) >>> 0, (a[1] ^ b[1]) >>> 0];
    }

    /* One step of V8's XorShift128 on state [s0, s1] */
    function step(state) {
        var a = state[0], b = state[1];
        a = xor(a, shl(a, 23));
        a = xor(a, shr(a, 17));
        a = xor(a, b);
        a = xor(a, shr(b, 26));
        state[0] = b;
        state[1] = a;
    }

    function output(state) {
        var low = state[0][1] + state[1][1];
        var carry = low >= TWO32 ? 1 : 0;
        var high = (state[0][0] + state[1][0] + carry) & 0xFFFFF;
        return (high * TWO32 + (low % TWO32)) / 4503599627370496;
    }

    /* The state as V8 stores it: a NaN becomes the canonical NaN */
    function stored(x) {
        var exponent = (x[0] >>> 20) & 0x7FF;
        var mantissa = (x[0] & 0xFFFFF) || x[1];
        return (exponent === 0x7FF && mantissa) ? [0x7FF80000, 0] : x;
    }

    /* Generates the next block from `state` (changed to the state that V8
     * stores after it), in the order of return */
    function generateBlock(state) {
        var block = [];
        for (var i = 0; i < BLOCK; i++) {
            step(state);
            block.push(output(state));
        }
        state[0] = stored(state[0]);
        state[1] = stored(state[1]);
        return block.reverse();
    }

    /* The prediction: the block that contains the next calls, its first
     * index, and the state after it. The sequence starts at the first call
     * ever, before this mod was loaded, so the first call that the mod sees
     * tells where it is. */
    var prediction = null;
    /* Why there is no prediction, '' while there is one or before the first
     * call */
    var predictionMessage = (seed === null) ? 'no seed (needs the libTAS fork with --random-seed)' : '';

    function findPrediction(index, value) {
        var high = seed < 0 ? 0xFFFFFFFF : 0;
        var state = [[high, seed >>> 0], [high, seed >>> 0]];
        for (var b = 0; b < 100; b++) {
            var block = generateBlock(state);
            var k = block.indexOf(value);
            if (k >= 0) {
                prediction = { index: index - k, state: state, block: block };
                return;
            }
        }
        predictionMessage = 'the values do not come from the seed ' + seed;
    }

    /* Advances `cursor` to the block that contains `index` */
    function advance(cursor, index) {
        while (index >= cursor.index + BLOCK) {
            cursor.index += BLOCK;
            cursor.block = generateBlock(cursor.state);
        }
    }

    function checkPrediction(index, value) {
        if (predictionMessage)
            return;
        if (!prediction)
            findPrediction(index, value);
        if (!prediction)
            return;
        advance(prediction, index);
        if (prediction.block[index - prediction.index] !== value) {
            prediction = null;
            predictionMessage = 'prediction wrong at #' + index;
            frameCallLines.push('  ' + predictionMessage);
        }
    }

    /* `count` predicted values from `index`, without changing the prediction
     * (which must stay at the block of the next call: the battle forecast
     * asks for values further on) */
    function predictedValues(index, count) {
        var cursor = {
            index: prediction.index,
            state: [prediction.state[0].slice(), prediction.state[1].slice()],
            block: prediction.block
        };
        var values = [];
        for (var i = index; i < index + count; i++) {
            advance(cursor, i);
            values.push(cursor.block[i - cursor.index]);
        }
        return values;
    }

    /* For the other components (the battle forecast): the index of the next
     * call, predicted values from an index (null without a prediction) and
     * why there is no prediction. They do not call Math.random. */
    TasDisplay.rng = window.RngTracer = {
        nextIndex: function() {
            return total + 1;
        },
        predict: function(index, count) {
            return prediction ? predictedValues(index, count) : null;
        },
        status: function() {
            return prediction ? '' : (predictionMessage || 'waiting for the first call');
        },
        /* Calls Math.random `count` times, logged as one entry with the
         * source `source` (the TAS Snap mod catches up with the RNG of an
         * in-game savestate this way). This one calls Math.random. */
        advance: function(count, source) {
            if (count <= 0)
                return;
            var first = total + 1;
            for (var i = 0; i < count; i++) {
                var value = originalRandom();
                total++;
                checkPrediction(total, value);
            }
            addCalls(source, count);
            frameCallLines.push('  #' + first + '-#' + total + ' ' + source + ' (' + count + ' calls)');
        }
    };

    //-------------------------------------------------------------------------
    // Hotkey
    //-------------------------------------------------------------------------

    var KEY_G = 71;

    /* Message shown after the hotkey, until the frame `noticeUntil` */
    var notice = '';
    var noticeUntil = 0;

    function showNotice(text) {
        notice = text;
        noticeUntil = frameCount + 300;
    }

    function dumpValues(real) {
        var count = Math.max(1, parseInt(env('RNG_DUMP_COUNT', '100000'), 10) || 100000);
        var file = env('RNG_DUMP_FILE', path ? path.join(TasDisplay.gameFolder, 'rng_dump.txt') : '');
        if (!fs || !file) {
            showNotice('G: cannot write files');
            return;
        }
        var first = total + 1;
        var values;
        if (real || !prediction) {
            real = true;
            values = [];
            for (var i = 0; i < count; i++) {
                var value = originalRandom();
                total++;
                checkPrediction(total, value);
                values.push(value);
            }
            addCalls('hotkey G', count);
            frameCallLines.push('  #' + first + '-#' + total + ' hotkey G (' + count + ' calls)');
        } else {
            values = predictedValues(first, count);
        }
        var lines = values.map(function(value, i) {
            return (first + i) + ' ' + value.toPrecision(17);
        });
        try {
            fs.writeFileSync(file, lines.join('\n') + '\n');
        } catch (e) {
            showNotice('G: cannot write ' + file + ': ' + e.message);
            return;
        }
        var bound = (Input.keyMapper && Input.keyMapper[KEY_G]) ? '\nwarning: G is bound to "' + Input.keyMapper[KEY_G] + '" in the game' : '';
        if (real)
            showNotice('G: called Math.random ' + count + ' times (#' + first + '-#' + total + '),\nwrote the values to ' + file + '\nload your savestate!' + bound);
        else
            showNotice('G: wrote ' + count + ' predicted values (#' + first + '-) to\n' + file + ', RNG unchanged' + bound);
    }

    document.addEventListener('keydown', function(event) {
        if (event.keyCode !== KEY_G || event.repeat || event.ctrlKey || event.altKey || event.metaKey)
            return;
        dumpValues(event.shiftKey);
    });

    //-------------------------------------------------------------------------
    // Sources
    //-------------------------------------------------------------------------

    /* Names of minified code are short, or have a short object name, like
     * "n.shuffle" */
    function isMinified(name) {
        var dot = name.indexOf('.');
        return (name.length <= 2) || (dot >= 0 && dot <= 2);
    }

    /* Name of the function that called Math.random, skipping helpers that
     * only wrap it. For minified code (e.g. filters of the PIXI library),
     * the first caller that is not minified is added. */
    var skippedFunctions = { 'Math.randomInt': true };
    function callerName() {
        var sites = TasDisplay.callerSites(tracedRandom);
        var i = 0;
        while (i < sites.length && skippedFunctions[sites[i].getFunctionName()])
            i++;
        if (i >= sites.length)
            return '?';
        var name = TasDisplay.siteName(sites[i]);
        if (isMinified(name)) {
            for (var j = i + 1; j < sites.length; j++) {
                var caller = sites[j].getFunctionName();
                if (caller && !isMinified(caller))
                    return name + ' < ' + caller;
            }
        }
        return name;
    }

    function tracedRandom() {
        var value = originalRandom.apply(this, arguments);
        total++;
        var source = callerName();
        var chain = TasDisplay.contextChain();
        if (chain)
            source = chain + ' ' + source;
        addCalls(source, 1, value);
        checkPrediction(total, value);
        if (log.enabled)
            frameCallLines.push('  #' + total + ' ' + value.toPrecision(17) + ' ' + source);
        return value;
    }
    Math.random = tracedRandom;

    //-------------------------------------------------------------------------
    // Display
    //-------------------------------------------------------------------------

    function frameLines() {
        var entries = Array.from(frameCalls.entries());
        entries.sort(function(a, b) { return b[1].count - a[1].count; });
        var count = 0;
        entries.forEach(function(entry) { count += entry[1].count; });
        var lines = ['RNG +' + count + '  total ' + total + (seed !== null ? '  seed ' + seed : '')];
        if (prediction) {
            lines.push('next ' + predictedValues(total + 1, 5).map(function(v) {
                return v.toFixed(4);
            }).join(' '));
        } else {
            lines.push(predictionMessage || 'waiting for the first call');
        }
        if (notice && frameCount < noticeUntil)
            lines.push(notice);
        entries.forEach(function(entry, i) {
            if (i >= MAX_LINES)
                return;
            /* The values that were rolled, before the source, which may be
             * too long for the display */
            var calls = entry[1];
            var values = calls.values.map(function(v) { return v.toFixed(4); }).join(' ');
            if (calls.count > calls.values.length && calls.values.length > 0)
                values += ' ...';
            lines.push(calls.count + (values ? ' [' + values + ']' : '') + ' ' + entry[0]);
        });
        if (entries.length > MAX_LINES)
            lines.push('+' + (entries.length - MAX_LINES) + ' more sources');
        return lines;
    }

    function logFrame(lines) {
        if (!log.enabled || frameCalls.size === 0)
            return;
        lines = lines.filter(function(line) { return line.indexOf('\n') < 0; });
        var scene = SceneManager._scene ? SceneManager._scene.constructor.name : '-';
        var map = window.$gameMap ? $gameMap.mapId() : 0;
        var text = 'update ' + frameCount + ' ' + scene + ' map ' + map + ' | ' + lines.join(' | ');
        if (frameCallLines.length > 0)
            text += '\n' + frameCallLines.join('\n');
        log(text);
    }

    /* The calls of the last update of the scene, and of what ran since the
     * previous one (e.g. callbacks of loaded files) */
    function update(shown) {
        frameCount++;
        var lines = frameLines();
        logFrame(lines.slice(0, 1).concat(lines.slice(2)));
        frameCalls.clear();
        frameCallLines = [];
        return shown ? lines.join('\n').split('\n') : [];
    }

    TasDisplay.register({ id: 'rng', key: 2, title: 'RNG', area: 'right', update: update });
})();
