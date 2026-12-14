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
