//=============================================================================
// Max Crit: best-case damage for testing damage routes
//-----------------------------------------------------------------------------
// Each action of a party member on an enemy:
//   - is a critical hit, if the skill can crit at all (damage.critical in
//     the database, so e.g. not for skills that never crit), by forcing the
//     critical flag in YEP_DamageCore's damage step 6 (modifyCritical), the
//     step that YEP_X_CriticalControl's forced crits use too
//   - rolls the highest damage variance: damage + amp instead of
//     damage + randomInt(amp + 1) + randomInt(amp + 1) - amp
//
// The game still makes the same Math.random calls (the critical roll and
// both variance rolls are made, only their result is ignored), so the
// enemies' actions and the rest of the battle use the same random numbers
// as without the mod, until the different damage changes what happens
// (e.g. an enemy dies a turn earlier).
//
// Not changed: hit and evasion (a miss or evasion stays one), damage
// formulas that roll their own random numbers, enemies' actions, and
// actions on party members (healing).
//
// Environment variable:
//   MAXCRIT_HIT=1   also make these actions always hit and never be evaded.
//                   This changes the number of random numbers when the
//                   action would have missed (no evasion roll after a
//                   miss), so later rolls shift.
//
// Only for testing: a movie made with it does not sync without it. The
// TAS Display's battle forecast (key 5) shows the forced outcome as its
// damage ranges, and reports a "wrong forecast" for hits that would not
// have been critical.
//=============================================================================

(function() {
    'use strict';

    var env = (typeof process !== 'undefined') ? process.env : {};
    var FORCE_HIT = env.MAXCRIT_HIT === '1';

    function boosted(action, target) {
        var subject = action.subject();
        return !!(subject && subject.isActor() && target && target.isEnemy());
    }

    /* The action and target whose damage is being computed */
    var current = null;

    var makeDamageValue = Game_Action.prototype.makeDamageValue;
    Game_Action.prototype.makeDamageValue = function(target, critical) {
        var previous = current;
        current = boosted(this, target) ? this : null;
        try {
            return makeDamageValue.call(this, target, critical);
        } finally {
            current = previous;
        }
    };

    var modifyCritical = Game_Action.prototype.modifyCritical;
    Game_Action.prototype.modifyCritical = function(critical, baseDamage, target) {
        critical = modifyCritical.call(this, critical, baseDamage, target);
        if (current === this && this.item().damage.critical)
            critical = true;
        return critical;
    };

    var applyVariance = Game_Action.prototype.applyVariance;
    Game_Action.prototype.applyVariance = function(damage, variance) {
        if (current !== this)
            return applyVariance.call(this, damage, variance);
        /* Same rolls as the game's applyVariance, with the highest result */
        var amp = Math.floor(Math.max(Math.abs(damage) * variance / 100, 0));
        Math.randomInt(amp + 1);
        Math.randomInt(amp + 1);
        return damage >= 0 ? damage + amp : damage - amp;
    };

    if (FORCE_HIT) {
        var itemHit = Game_Action.prototype.itemHit;
        Game_Action.prototype.itemHit = function(target) {
            return boosted(this, target) ? 1 : itemHit.call(this, target);
        };
        var itemEva = Game_Action.prototype.itemEva;
        Game_Action.prototype.itemEva = function(target) {
            return boosted(this, target) ? 0 : itemEva.call(this, target);
        };
    }
})();
