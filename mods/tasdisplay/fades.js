//=============================================================================
// TAS Display: see-through fades (key 6)
//-----------------------------------------------------------------------------
// While shown, screen fades are drawn at part of their strength (default
// 50%), so the game stays visible while the screen is faded out, e.g. when
// a glitch keeps a fade from ending. On at first, like the other
// components (TAS_DISPLAY without "fades" turns it off); key 6 turns it on
// and off.
//
// Covered:
//   - the screen's brightness: Fadeout/Fadein Screen and
//     $gameScreen.startFadeOut/startFadeIn (the black fade sprite of the
//     map and battle spritesets)
//   - the fades of scenes (Scene_Base.startFadeIn/startFadeOut, black or
//     white, e.g. of transfers with a fade)
//   - the screen tint ($gameScreen.startTint, Tint Screen): the red, green
//     and blue of the tone are scaled down, so a fade to white (OMORI's
//     transfers with fade type 1 tint to 255,255,255) or to black by tint
//     shows the map through it. The gray (saturation) is not changed.
// Not covered: pictures used as overlays, and the flash of the screen.
//
// Only the drawing changes: $gameScreen and the fade sprites keep their
// values (the fade sprite's own opacity, which scene fades count on, stays
// as the game sets it; the mod sets the opacity of the color inside it), so
// movies sync with and without it.
//
// While a fade is active, the box shows it: the brightness, the tint and the
// opacity of the scene fade, with "(shown at 50%)".
//
// Environment variable:
//   FADE_OPACITY   strength of the fades while see-through, in percent
//                  (default 50; 0 hides them)
//=============================================================================

(function() {
    'use strict';

    var percent = parseFloat(TasDisplay.env('FADE_OPACITY', '50'));
    if (!(percent >= 0 && percent <= 100))
        percent = 50;
    var FACTOR = percent / 100;

    /* Whether the fades are see-through (the component is shown) */
    var active = false;

    //-------------------------------------------------------------------------
    // Fade sprites: the color inside the ScreenSprite gets the factor, the
    // ScreenSprite's opacity stays the game's
    //-------------------------------------------------------------------------

    /* Called for each sprite before each drawing. A fade sprite is the
     * _fadeSprite of its parent (a scene or a spriteset). Marking them when
     * they are created would miss the map's: OMORI BASE calls the
     * createScreenSprites of Spriteset_Base that it saved before this mod
     * loads. */
    var updateTransform = ScreenSprite.prototype.updateTransform;
    ScreenSprite.prototype.updateTransform = function() {
        var parent = this.parent;
        if (parent && parent._fadeSprite === this && this._graphics)
            this._graphics.alpha = active ? FACTOR : 1;
        return updateTransform.apply(this, arguments);
    };

    //-------------------------------------------------------------------------
    // Tint: the tone filter (or the tone sprite without WebGL) gets the
    // scaled tone, the spriteset keeps the game's
    //-------------------------------------------------------------------------

    function withScaledTone(spriteset, draw) {
        var tone = spriteset._tone;
        if (active && tone)
            spriteset._tone = [tone[0] * FACTOR, tone[1] * FACTOR, tone[2] * FACTOR, tone[3]];
        try {
            return draw();
        } finally {
            spriteset._tone = tone;
        }
    }

    var updateWebGLToneChanger = Spriteset_Base.prototype.updateWebGLToneChanger;
    Spriteset_Base.prototype.updateWebGLToneChanger = function() {
        var self = this, args = arguments;
        return withScaledTone(this, function() {
            return updateWebGLToneChanger.apply(self, args);
        });
    };

    var updateCanvasToneChanger = Spriteset_Base.prototype.updateCanvasToneChanger;
    Spriteset_Base.prototype.updateCanvasToneChanger = function() {
        var self = this, args = arguments;
        return withScaledTone(this, function() {
            return updateCanvasToneChanger.apply(self, args);
        });
    };

    /* After turning on or off: the spriteset sets its tone again on its
     * next update (it only does when the tone changes) */
    function refreshTone() {
        var scene = SceneManager._scene;
        var spriteset = scene && scene._spriteset;
        if (spriteset && spriteset._tone)
            spriteset._tone = [NaN, NaN, NaN, NaN];
    }

    //-------------------------------------------------------------------------
    // Display
    //-------------------------------------------------------------------------

    function round(value) {
        return Math.round(value);
    }

    /* The active fades, as text */
    function fadeLines() {
        var parts = [];
        if (window.$gameScreen) {
            var brightness = $gameScreen.brightness();
            if (brightness < 255)
                parts.push('brightness ' + round(brightness) + '/255');
            var tone = $gameScreen.tone();
            if (tone && (tone[0] || tone[1] || tone[2] || tone[3]))
                parts.push('tint ' + tone.map(round).join(','));
        }
        var scene = SceneManager._scene;
        var sprite = scene && scene._fadeSprite;
        if (sprite && sprite.opacity > 0) {
            var white = sprite._red === 255 && sprite._green === 255 && sprite._blue === 255;
            parts.push('scene fade ' + (white ? 'white ' : '') + round(sprite.opacity) + '/255');
        }
        if (!parts.length)
            return [];
        return ['fade: ' + parts.join(', ') + ' (shown at ' + percent + '%)'];
    }

    function update(shown) {
        if (shown !== active) {
            active = shown;
            refreshTone();
        }
        return shown ? fadeLines() : [];
    }

    TasDisplay.register({ id: 'fades', key: 6, title: 'fades', area: 'left', update: update });
})();
