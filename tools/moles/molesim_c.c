/* C version of molesim.Stepper.run_to_battle: the map 95 frame loop (random walkers, encounter counter, fixed
 * calls, textbox manips). Same arithmetic as molesim.py (IEEE doubles), checked against it by cmolecheck.py.
 * Build: gcc -O2 -shared -fPIC -o molesim_c.so molesim_c.c -lm */
#include <math.h>
#include <string.h>

#define GW 640.0
#define GH 480.0
#define TILE 32.0

typedef struct {
    int x, y;
    double rx, ry;
    int d, stop;
} Walker;

typedef struct {
    int pos;          /* next timeline frame */
    long i;           /* next RNG index */
    int count;        /* encounter count */
    int pad;
    Walker w[3];
} State;

typedef struct {
    int n;                    /* frames */
    const int *pre;           /* fixed calls before the walkers */
    const int *pre_roll;      /* offset of an encounter roll in pre, or -1 */
    const double *dx, *dy;    /* camera at each walker update [n*3] */
    const unsigned char *frozen;  /* map tag shown [n*3] */
    const unsigned char *step;
    const signed char *check; /* -1 none, 0 no event running, 1 event running */
    const int *battle;        /* troop or 0 */
    const int *post;
    int pw, ph;
    const unsigned char *pass;    /* passability bits per tile (2,4,6,8 -> bits 0..3) */
    double dpf;
} Timeline;

typedef struct {
    int pos, ins;
    const int *pat; int patlen;
    const int *ref; int reflen;
} Manip;

static const double *V;
static long VFIRST, VLEN;

static inline double val(long i) {
    long k = i - VFIRST;
    if (k < 0 || k >= VLEN) return 0.999999;   /* out of the table: caller makes the table large enough */
    return V[k];
}

static inline int can(const Timeline *t, int x, int y, int d) {
    if (x < 0 || y < 0 || x >= t->pw || y >= t->ph) return 0;
    int bit = d == 2 ? 0 : d == 4 ? 1 : d == 6 ? 2 : 3;
    return (t->pass[y * t->pw + x] >> bit) & 1;
}

static inline int roll_count(long i) {
    return (int)floor(30.0 * val(i)) + (int)floor(30.0 * val(i + 1)) + 1;
}

static long walker_update(const Timeline *t, Walker *w, long i, double dx, double dy, int frozen) {
    if (w->rx == w->x && w->ry == w->y) {
        w->stop += 1;
        double px = (w->rx - dx) * TILE + TILE / 2 - GW / 2;
        double py = (w->ry - dy) * TILE + TILE / 2 - GH / 2;
        if (!frozen && w->stop > 0 && -GW <= px && px <= GW && -GH <= py && py <= GH) {
            int k = (int)floor(6.0 * val(i)); i++;
            if (k <= 1) {
                int nd = 2 + (int)floor(4.0 * val(i)) * 2; i++;
                if (can(t, w->x, w->y, nd)) {
                    w->d = nd;
                    w->x += (nd == 6) - (nd == 4);
                    w->y += (nd == 2) - (nd == 8);
                    w->stop = 0;
                }
            } else if (k <= 4) {
                if (can(t, w->x, w->y, w->d)) {
                    w->x += (w->d == 6) - (w->d == 4);
                    w->y += (w->d == 2) - (w->d == 8);
                }
                w->stop = 0;
            } else {
                w->stop = 0;
            }
        }
    }
    if (w->rx != w->x || w->ry != w->y) {
        double s = t->dpf;
        if (w->x < w->rx) w->rx = fmax(w->rx - s, (double)w->x);
        if (w->x > w->rx) w->rx = fmin(w->rx + s, (double)w->x);
        if (w->y < w->ry) w->ry = fmax(w->ry - s, (double)w->y);
        if (w->y > w->ry) w->ry = fmin(w->ry + s, (double)w->y);
    }
    return i;
}

/* one frame n; inserted: a copy of the frame inserted by a manip (no pre calls, no step, no battle).
 * Returns the troop if the frame starts a battle (st->i is then the battle's first index), else 0. */
static int frame(const Timeline *t, State *st, int n, int post, int inserted) {
    long i = st->i;
    int count = st->count;
    if (!inserted) {
        if (t->pre_roll[n] >= 0) count = roll_count(i + t->pre_roll[n]);
        i += t->pre[n];
    }
    for (int k = 0; k < 3; k++)
        i = walker_update(t, &st->w[k], i, t->dx[n * 3 + k], t->dy[n * 3 + k], t->frozen[n * 3 + k]);
    if (t->step[n] && !inserted) count -= 1;
    if (t->check[n] == 0 && count <= 0) { count = roll_count(i); i += 2; }
    st->i = i; st->count = count;
    if (t->battle[n] && !inserted) return t->battle[n];
    st->i += post;
    return 0;
}

/* Advances st to the next battle frame (returns the troop, st->i = S) or the end (returns 0). manips sorted
 * by pos. */
/* as run_to_battle, but stops before timeline position `stop` (not processed); manips before st->pos keep
 * their overrides (inserts are done when their position is reached) */
int run_manips_until(const Timeline *t, const double *values, long first, long len, State *st,
                     const Manip *m, int nm, int stop) {
    V = values; VFIRST = first; VLEN = len;
    while (st->pos < t->n && st->pos < stop) {
        int n = st->pos;
        for (int a = 0; a < nm; a++) {
            if (m[a].pos != n) continue;
            for (int j = 0; j < m[a].ins; j++)
                frame(t, st, n, j < m[a].patlen ? m[a].pat[j] : 0, 1);
        }
        int post = t->post[n];
        for (int a = 0; a < nm; a++) {
            int j = n - m[a].pos;
            if (j >= 0 && j < m[a].reflen) {
                int ij = m[a].ins + j;
                post += -m[a].ref[j] + (ij < m[a].patlen ? m[a].pat[ij] : m[a].ref[j]);
            }
        }
        int r = frame(t, st, n, post, 0);
        st->pos = n + 1;
        if (r) return r;
    }
    return 0;
}

int run_to_battle(const Timeline *t, const double *values, long first, long len, State *st,
                  const Manip *m, int nm) {
    return run_manips_until(t, values, first, len, st, m, nm, t->n);
}

/* ---------------- the fights (as molesim.angry/happy/sad) ---------------- */
typedef struct {
    double cri;
    int n, m;           /* sizes of the normal and critical tables (amp + 1) */
    int normal[256];    /* n*n */
    int crit[256];      /* m*m */
} Tab;

typedef struct {
    int ok, block, tofu, crits, actions, omori;
    int dmg[3], crit[3];
} Fight;

static int attack_(const Tab *t, long i, int *crit) {
    *crit = val(i + 4) < t->cri;
    if (*crit) return t->crit[(int)floor(t->m * val(i + 5)) * t->m + (int)floor(t->m * val(i + 6))];
    return t->normal[(int)floor(t->n * val(i + 5)) * t->n + (int)floor(t->n * val(i + 6))];
}

static void victory_(Fight *f, long S, long end, int den) {
    f->ok = 1;
    f->block = (int)(end + 2 + 24 - S);
    f->tofu = val(end + 1) * den < 1;
}

static int HAPPY_GUARD = 0;
void set_happy_guard(int g) { HAPPY_GUARD = g; }

/* tabs: 541 OMORI, KEL, AUBREY; 542 OMORI, KEL, AUBREY; 543 OMORI (SAD), AUBREY (ANGRY), HERO (ANGRY) */
int fight(const double *values, long first, long len, const Tab *tabs, int troop, long S, int L, Fight *f) {
    V = values; VFIRST = first; VLEN = len;
    memset(f, 0, sizeof *f);
    int hp = 42, c;
    if (troop == 541) {
        long O = S + 38 + L + 2 + 4;
        f->omori = (int)O;
        int o = attack_(&tabs[0], O, &c); hp -= o; f->dmg[0] = o; f->crit[0] = c;
        if (val(O + 8) < 0.5) return 0;                 /* the mole attacks */
        long i = O + 11;
        int k = attack_(&tabs[1], i, &c); hp -= k; f->dmg[1] = k; f->crit[1] = c;
        f->actions = 2;
        if (hp > 0) {
            i += 7;
            int a = attack_(&tabs[2], i, &c); hp -= a; f->dmg[2] = a; f->crit[2] = c;
            f->actions = 3;
        }
        if (hp > 0) return 0;
        victory_(f, S, i + 7, 5);
    } else if (troop == 542 && HAPPY_GUARD) {
        /* KEL guards first (6 calls), then OMORI and AUBREY attack */
        long O = S + 52 + L + 6, i = O;
        f->omori = (int)O;
        int o = attack_(&tabs[3], i, &c); hp -= o; f->dmg[0] = o; f->crit[0] = c;
        i += 7;
        int a = attack_(&tabs[5], i, &c); hp -= a; f->dmg[1] = a; f->crit[1] = c;
        f->actions = 2;
        if (hp > 0) return 0;
        victory_(f, S, i + 7, 3);
    } else if (troop == 542) {
        long O = S + 52 + L, i = O;
        f->omori = (int)O;
        for (int a = 0; a < 3; a++) {
            int d = attack_(&tabs[3 + a], i, &c); hp -= d; f->dmg[a] = d; f->crit[a] = c;
            f->actions = a + 1;
            if (hp <= 0) break;
            i += 7;
        }
        if (hp > 0) return 0;
        victory_(f, S, i + 7, 3);
    } else {
        long O = S + 39 + L + 2;
        f->omori = (int)O;
        int o = attack_(&tabs[6], O, &c);
        int j = (int)floor(o * 0.3); if (j > 21) j = 21;
        int oh = o - j; hp -= oh; f->dmg[0] = oh; f->crit[0] = c;
        long i = O + 15;
        int a = attack_(&tabs[7], i, &c); hp -= a; f->dmg[1] = a; f->crit[1] = c;
        f->actions = 3;
        if (hp > 0) {
            i += 7;
            int h = attack_(&tabs[8], i, &c); hp -= h; f->dmg[2] = h; f->crit[2] = c;
            f->actions = 4;
        }
        if (hp > 0) return 0;
        victory_(f, S, i + 7, 5);
    }
    f->crits = f->crit[0] + f->crit[1] + f->crit[2];
    return 1;
}

/* advances st without manips up to timeline position `stop` (not processed) or a battle frame (processed,
 * returns the troop) */
int run_until(const Timeline *t, const double *values, long first, long len, State *st, int stop) {
    V = values; VFIRST = first; VLEN = len;
    while (st->pos < t->n && st->pos < stop) {
        int n = st->pos;
        int r = frame(t, st, n, t->post[n], 0);
        st->pos = n + 1;
        if (r) return r;
    }
    return 0;
}

/* ---------------- the map stage search in C (2026-12-14), as molesearch.map_stage_dfs ----------------
 * Depth first over the manip points in timeline order with prefix sharing, at most maxn manips, options of a
 * point sorted by cost (pruned when cost > budget), and the memo of nodes (state, manips still taking effect,
 * number of manips) -> cheapest cost. A leaf (every node: the run to the battle with the chosen manips) is
 * passed to cb if it reaches `troop` and viable[S - vbase] is not 0 (-1 = not known yet: Python decides). */
#include <stdlib.h>
#include <stdint.h>

#define DMAX 8
typedef struct { int pos, start, count; } DPoint;
typedef struct { Manip m; int cost, gid; } DOpt;
typedef void (*leaf_cb)(State *x, long S, int depth, const int *opt, int cost);

typedef struct { State s; int depth; int act[DMAX]; } MKey;

typedef struct {
    const Timeline *t; const double *values; long first, len;
    int troop, maxn, budget, use_memo;
    const DPoint *pts; int np; const DOpt *opts;
    const signed char *viable; long vbase, vlen;
    leaf_cb cb;
    Manip chosen[DMAX]; int copt[DMAX];
    long count;
    MKey *keys; int *mcost; unsigned char *used; long cap, size;
    uint64_t fp;
} DCtx;

/* suffix cache, one per process: the state when the last manip stopped taking effect -> the battle (troop,
 * final state). Valid for one random number table (cleared when another one is used) and at most SMAX states
 * (cleared when full: memory) */
static State *skey, *sval; static int *sr; static unsigned char *sused; static long scap, ssize;
static uint64_t sfp;     /* the random numbers' fingerprint the cache belongs to */

/* fingerprint of the random numbers of a table (absolute indices 27000..33000 sampled: map 95 runs there; the
 * tables of one seed agree on them whatever their first index) */
static uint64_t vfingerprint(const double *values, long first, long len) {
    uint64_t h = 1469598103934665603ULL;
    for (long i = 27000; i < 33000; i += 97) {
        long k = i - first;
        double v = (k >= 0 && k < len) ? values[k] : -1.0;
        const unsigned char *p = (const unsigned char *)&v;
        for (int a = 0; a < 8; a++) { h ^= p[a]; h *= 1099511628211ULL; }
    }
    return h;
}
#define SMAX (1L << 20)

long SUFFIX_HITS = 0, SUFFIX_MISSES = 0;
int SUFFIX_ON = 1;
void suffix_stats(long *h, long *m) { *h = SUFFIX_HITS; *m = SUFFIX_MISSES; }
void set_suffix(int on) { SUFFIX_ON = on; }

static uint64_t shash(const State *k) {
    const unsigned char *p = (const unsigned char *)k;
    uint64_t h = 1469598103934665603ULL;
    for (size_t a = 0; a < sizeof(State); a++) { h ^= p[a]; h *= 1099511628211ULL; }
    return h;
}

static void sclear(void) {
    free(skey); free(sval); free(sr); free(sused);
    skey = sval = NULL; sr = NULL; sused = NULL; scap = ssize = 0;
}

static void sgrow(void) {
    long ncap = scap ? scap * 2 : 1024;
    State *nk = malloc(ncap * sizeof(State)), *nv = malloc(ncap * sizeof(State));
    int *nr = malloc(ncap * sizeof(int)); unsigned char *nu = calloc(ncap, 1);
    for (long a = 0; a < scap; a++) {
        if (!sused[a]) continue;
        long b = shash(&skey[a]) & (ncap - 1);
        while (nu[b]) b = (b + 1) & (ncap - 1);
        nu[b] = 1; nk[b] = skey[a]; nv[b] = sval[a]; nr[b] = sr[a];
    }
    free(skey); free(sval); free(sr); free(sused);
    skey = nk; sval = nv; sr = nr; sused = nu; scap = ncap;
}

static uint64_t mhash(const MKey *k) {
    const unsigned char *p = (const unsigned char *)k;
    uint64_t h = 1469598103934665603ULL;
    for (size_t a = 0; a < sizeof(MKey); a++) { h ^= p[a]; h *= 1099511628211ULL; }
    return h;
}

static void mgrow(DCtx *c) {
    long ncap = c->cap ? c->cap * 2 : 1024;
    MKey *nk = malloc(ncap * sizeof(MKey)); int *nc = malloc(ncap * sizeof(int));
    unsigned char *nu = calloc(ncap, 1);
    for (long a = 0; a < c->cap; a++) {
        if (!c->used[a]) continue;
        long b = mhash(&c->keys[a]) & (ncap - 1);
        while (nu[b]) b = (b + 1) & (ncap - 1);
        nu[b] = 1; nk[b] = c->keys[a]; nc[b] = c->mcost[a];
    }
    free(c->keys); free(c->mcost); free(c->used);
    c->keys = nk; c->mcost = nc; c->used = nu; c->cap = ncap;
}

/* 1: skip the node (the same key was reached at no higher cost) */
static int memo_check(DCtx *c, const MKey *k, int cost) {
    if (2 * (c->size + 1) > c->cap) mgrow(c);
    long b = mhash(k) & (c->cap - 1);
    while (c->used[b]) {
        if (memcmp(&c->keys[b], k, sizeof(MKey)) == 0) {
            if (c->mcost[b] <= cost) return 1;
            c->mcost[b] = cost;
            return 0;
        }
        b = (b + 1) & (c->cap - 1);
    }
    c->used[b] = 1; c->keys[b] = *k; c->mcost[b] = cost; c->size++;
    return 0;
}

static void dleaf(DCtx *c, const State *s, int depth, int cost) {
    State x; memcpy(&x, s, sizeof(State));
    int r;
    c->count++;
    if (SUFFIX_ON) {
        /* run while a manip still takes effect (inserts at pos, overrides up to pos + reflen), then the rest of
         * the run depends on the state only: cached */
        int end = s->pos;
        for (int a = 0; a < depth; a++) {
            int e = c->chosen[a].pos + (c->chosen[a].reflen > 1 ? c->chosen[a].reflen : 1);
            if (e > end) end = e;
        }
        r = run_manips_until(c->t, c->values, c->first, c->len, &x, c->chosen, depth, end);
        if (!r && x.pos < c->t->n) {
            if (c->fp != sfp || ssize >= SMAX) {
                sclear(); sfp = c->fp;
            }
            if (2 * (ssize + 1) > scap) sgrow();
            long b = shash(&x) & (scap - 1);
            while (sused[b] && memcmp(&skey[b], &x, sizeof(State)) != 0) b = (b + 1) & (scap - 1);
            if (sused[b]) {
                SUFFIX_HITS++;
                r = sr[b]; x = sval[b];
            } else {
                SUFFIX_MISSES++;
                sused[b] = 1; skey[b] = x; ssize++;
                r = run_manips_until(c->t, c->values, c->first, c->len, &x, c->chosen, 0, c->t->n);
                sval[b] = x; sr[b] = r;
            }
        }
    } else
        r = run_manips_until(c->t, c->values, c->first, c->len, &x, c->chosen, depth, c->t->n);
    if (r != c->troop) return;
    long S = x.i;
    long k = S - c->vbase;
    if (k >= 0 && k < c->vlen && c->viable[k] == 0) return;
    c->cb(&x, S, depth, c->copt, cost);
}

static void ddfs(DCtx *c, const State *s, int i0, int depth, int cost) {
    if (c->use_memo) {
        MKey k; memset(&k, 0, sizeof(k));
        memcpy(&k.s, s, sizeof(State));
        k.depth = depth;
        int na = 0;
        for (int a = 0; a < DMAX; a++) k.act[a] = -1;
        for (int a = 0; a < depth; a++) {
            const Manip *m = &c->chosen[a];
            if (m->pos + m->reflen > s->pos || m->pos >= s->pos) k.act[na++] = c->opts[c->copt[a]].gid;
        }
        if (memo_check(c, &k, cost)) return;
    }
    dleaf(c, s, depth, cost);
    if (depth >= c->maxn) return;
    State cur; memcpy(&cur, s, sizeof(State));
    for (int j = i0; j < c->np; j++) {
        int pos = c->pts[j].pos;
        if (cur.pos > pos) continue;
        if (run_manips_until(c->t, c->values, c->first, c->len, &cur, c->chosen, depth, pos)) return;
        for (int o = c->pts[j].start; o < c->pts[j].start + c->pts[j].count; o++) {
            if (cost + c->opts[o].cost > c->budget) break;
            c->chosen[depth] = c->opts[o].m; c->copt[depth] = o;
            ddfs(c, &cur, j + 1, depth + 1, cost + c->opts[o].cost);
        }
    }
}

/* returns the number of simulations to the battle (leaves) */
long stage_dfs(const Timeline *t, const double *values, long first, long len, const State *st, int troop,
               const DPoint *pts, int np, const DOpt *opts, int maxn, int budget, int use_memo,
               const signed char *viable, long vbase, long vlen, leaf_cb cb) {
    DCtx c; memset(&c, 0, sizeof(c));
    c.t = t; c.values = values; c.first = first; c.len = len; c.troop = troop; c.maxn = maxn > DMAX ? DMAX : maxn;
    c.budget = budget; c.use_memo = use_memo; c.pts = pts; c.np = np; c.opts = opts;
    c.viable = viable; c.vbase = vbase; c.vlen = vlen; c.cb = cb;
    c.fp = vfingerprint(values, first, len);
    if (budget >= 0) ddfs(&c, st, 0, 0, 0);
    free(c.keys); free(c.mcost); free(c.used);
    return c.count;
}
