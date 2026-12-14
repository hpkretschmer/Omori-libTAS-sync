"""ctypes wrapper of molesim_c.so: CStepper has the interface of molesim.Stepper (start, copy, run_to_battle,
battle), with the frame loop in C."""
import ctypes as C, os
import molesim as ms
HERE = os.path.dirname(os.path.abspath(__file__))
_SO, _SRC = os.path.join(HERE, 'molesim_c.so'), os.path.join(HERE, 'molesim_c.c')
if not os.path.exists(_SO) or os.path.getmtime(_SO) < os.path.getmtime(_SRC):
    import subprocess
    subprocess.check_call(['gcc', '-O2', '-shared', '-fPIC', '-o', _SO, _SRC, '-lm'])
LIB = C.CDLL(_SO)


class Walker(C.Structure):
    _fields_ = [('x', C.c_int), ('y', C.c_int), ('rx', C.c_double), ('ry', C.c_double), ('d', C.c_int), ('stop', C.c_int)]


class State(C.Structure):
    _fields_ = [('pos', C.c_int), ('i', C.c_long), ('count', C.c_int), ('pad', C.c_int), ('w', Walker * 3)]


class CTimeline(C.Structure):
    _fields_ = [('n', C.c_int), ('pre', C.POINTER(C.c_int)), ('pre_roll', C.POINTER(C.c_int)),
                ('dx', C.POINTER(C.c_double)), ('dy', C.POINTER(C.c_double)), ('frozen', C.POINTER(C.c_ubyte)),
                ('step', C.POINTER(C.c_ubyte)), ('check', C.POINTER(C.c_byte)), ('battle', C.POINTER(C.c_int)),
                ('post', C.POINTER(C.c_int)), ('pw', C.c_int), ('ph', C.c_int), ('pass_', C.POINTER(C.c_ubyte)),
                ('dpf', C.c_double)]


class CManip(C.Structure):
    _fields_ = [('pos', C.c_int), ('ins', C.c_int), ('pat', C.POINTER(C.c_int)), ('patlen', C.c_int),
                ('ref', C.POINTER(C.c_int)), ('reflen', C.c_int)]


LIB.run_to_battle.restype = C.c_int
LIB.run_to_battle.argtypes = [C.POINTER(CTimeline), C.POINTER(C.c_double), C.c_long, C.c_long, C.POINTER(State),
                              C.POINTER(CManip), C.c_int]


class Tab(C.Structure):
    _fields_ = [('cri', C.c_double), ('n', C.c_int), ('m', C.c_int), ('normal', C.c_int * 256), ('crit', C.c_int * 256)]


class Fight(C.Structure):
    _fields_ = [('ok', C.c_int), ('block', C.c_int), ('tofu', C.c_int), ('crits', C.c_int), ('actions', C.c_int),
                ('omori', C.c_int), ('dmg', C.c_int * 3), ('crit', C.c_int * 3)]


LIB.run_manips_until.restype = C.c_int
LIB.run_manips_until.argtypes = [C.POINTER(CTimeline), C.POINTER(C.c_double), C.c_long, C.c_long, C.POINTER(State),
                                 C.POINTER(CManip), C.c_int, C.c_int]
LIB.run_until.restype = C.c_int
LIB.run_until.argtypes = [C.POINTER(CTimeline), C.POINTER(C.c_double), C.c_long, C.c_long, C.POINTER(State), C.c_int]
LIB.fight.restype = C.c_int
LIB.fight.argtypes = [C.POINTER(C.c_double), C.c_long, C.c_long, C.POINTER(Tab), C.c_int, C.c_long, C.c_int,
                      C.POINTER(Fight)]
LIB.set_happy_guard.argtypes = [C.c_int]


# the map stage search in C (stage_dfs, 2026-12-14)
class DPoint(C.Structure):
    _fields_ = [('pos', C.c_int), ('start', C.c_int), ('count', C.c_int)]


class DOpt(C.Structure):
    _fields_ = [('m', CManip), ('cost', C.c_int), ('gid', C.c_int)]


LIB.suffix_stats.argtypes = [C.POINTER(C.c_long), C.POINTER(C.c_long)]
LIB.set_suffix.argtypes = [C.c_int]
LIB.set_suffix(0 if os.environ.get('MOLE_SUFFIX') == '0' else 1)   # MOLE_SUFFIX=0: no suffix cache (checks)


def suffix_stats():
    h, m = C.c_long(), C.c_long()
    LIB.suffix_stats(C.byref(h), C.byref(m))
    return h.value, m.value


LEAF_CB = C.CFUNCTYPE(None, C.POINTER(State), C.c_long, C.c_int, C.POINTER(C.c_int), C.c_int)
LIB.stage_dfs.restype = C.c_long
LIB.stage_dfs.argtypes = [C.POINTER(CTimeline), C.POINTER(C.c_double), C.c_long, C.c_long, C.POINTER(State), C.c_int,
                          C.POINTER(DPoint), C.c_int, C.POINTER(DOpt), C.c_int, C.c_int, C.c_int,
                          C.POINTER(C.c_byte), C.c_long, C.c_long, LEAF_CB]


def set_happy(mode):
    LIB.set_happy_guard(1 if mode == 'guard' else 0)
    ms.set_happy(mode)


TABS = [('541', 'OMORI', 'now'), ('541', 'KEL', 'now'), ('541', 'AUBREY', 'now'),
        ('542', 'OMORI', 'now'), ('542', 'KEL', 'now'), ('542', 'AUBREY', 'now'),
        ('543', 'OMORI', 'now'), ('543', 'AUBREY', 'ANGRY'), ('543', 'HERO', 'ANGRY')]


def make_tabs(tables):
    out = (Tab * len(TABS))()
    for k, (t, a, e) in enumerate(TABS):
        d = tables[t][a][e]
        out[k].cri = d['cri']; out[k].n = len(d['normal']); out[k].m = len(d['crit'])
        for i, row in enumerate(d['normal']):
            for j, x in enumerate(row): out[k].normal[i * len(row) + j] = x
        for i, row in enumerate(d['crit']):
            for j, x in enumerate(row): out[k].crit[i * len(row) + j] = x
    return out


def arr(ctype, xs):
    return (ctype * len(xs))(*xs)


class CTl:
    """the timeline as C arrays (kept alive here)"""
    def __init__(self, tl):
        F = tl.frames
        n = len(F)
        self.keep = []
        def k(a):
            self.keep.append(a); return a
        pre = k(arr(C.c_int, [f[1] for f in F]))
        roll = k(arr(C.c_int, [f[2][0] if f[2] else -1 for f in F]))
        assert all(len(f[2]) <= 1 for f in F)
        dx = k(arr(C.c_double, [w[0] for f in F for w in f[3]]))
        dy = k(arr(C.c_double, [w[1] for f in F for w in f[3]]))
        fr = k(arr(C.c_ubyte, [1 if w[2] else 0 for f in F for w in f[3]]))
        step = k(arr(C.c_ubyte, [1 if f[4] else 0 for f in F]))
        check = k(arr(C.c_byte, [-1 if f[5] is None else f[5] for f in F]))
        battle = k(arr(C.c_int, [f[6] or 0 for f in F]))
        post = k(arr(C.c_int, [f[7] for f in F]))
        P = tl.P
        pas = k(arr(C.c_ubyte, [P.bits[y][x] for y in range(P.h) for x in range(P.w)]))
        self.t = CTimeline(n, pre, roll, dx, dy, fr, step, check, battle, post, P.w, P.h, pas, ms.DPF)
        self.tabs = make_tabs(tl.tables)


class CStepper:
    def __init__(self, tl, v, ctl=None):
        self.tl, self.v = tl, v
        self.ctl = ctl or CTl(tl)
        self.vals = (C.c_double * len(v.vals))(*v.vals)
        self.first = v.first
        self.mcache = {}

    def start(self, arrival):
        st = State()
        st.pos = 0
        st.i = arrival + 2 + ms.FILTERS
        st.count = ms.roll_count(self.v, arrival)
        for k, s in enumerate(self.tl.walkers0):
            w = ms.walker_state(s)
            st.w[k] = Walker(w[0], w[1], w[2], w[3], w[4], w[5])
        return st

    def copy(self, st):
        s = State()
        C.pointer(s)[0] = st
        return s

    _one = {}      # (pos, ins, id(pattern)) -> (CManip, keep-alive arrays): one per manip option, shared

    def cmanips(self, manips):
        """the C array of a combination (built per call: caching every combination took ~1 GB per worker)"""
        items = []
        for pos, ins, pat, ref in sorted(manips, key=lambda m: m[0]):
            k = (pos, ins, id(pat), id(ref))
            c = CStepper._one.get(k)
            if c is None:
                pa = arr(C.c_int, pat or [0]); ra = arr(C.c_int, ref or [0])
                c = (CManip(pos, ins, pa, len(pat), ra, len(ref)), pa, ra, pat, ref)
                CStepper._one[k] = c
            items.append(c[0])
        return (CManip * max(1, len(items)))(*items), len(items), None, None

    def run_to_battle(self, st, manips=()):
        marr, nm, _, _ = self.cmanips(manips) if manips else (None, 0, None, None)
        r = LIB.run_to_battle(C.byref(self.ctl.t), self.vals, self.first, len(self.vals), C.byref(st),
                              marr, nm)
        return (r, st.i) if r else None

    def run_manips_until(self, st, manips, stop):
        """advances st with manips (inserts at their positions from st.pos on, overrides of earlier ones too) up to
        timeline position stop (not processed); returns a battle (troop, S) if one came first"""
        marr, nm, _, _ = self.cmanips(manips) if manips else (None, 0, None, None)
        r = LIB.run_manips_until(C.byref(self.ctl.t), self.vals, self.first, len(self.vals), C.byref(st), marr, nm, stop)
        return (r, st.i) if r else None

    def run_until(self, st, stop):
        """advances st without manips to timeline position stop; returns a battle (troop, S) if one came first"""
        r = LIB.run_until(C.byref(self.ctl.t), self.vals, self.first, len(self.vals), C.byref(st), stop)
        return (r, st.i) if r else None

    _plans = {}    # id(plist) -> (DPoint array, DOpt array, [(P, option name, cost)] per DOpt, keep-alive)

    def plan(self, plist):
        """the C tables of a map stage's points [(P, pos, [(cost, name, (pos, ins, pattern, ref))])], cached"""
        k = id(plist)
        p = CStepper._plans.get(k)
        if p is None or p[3] is not plist:
            pts, opts, info, gids = [], [], [], {}
            for P, pos, olist in plist:
                pts.append(DPoint(pos, len(opts), len(olist)))
                for cost, name, m in olist:
                    c = self.cmanips([m])[0][0]
                    gid = gids.setdefault((m[0], m[1], id(m[2])), len(gids))
                    opts.append(DOpt(c, cost, gid))
                    info.append(('%d:%s' % (P, name), cost))
            pa = (DPoint * max(1, len(pts)))(*pts); oa = (DOpt * max(1, len(opts)))(*opts)
            p = (pa, len(pts), oa, plist, info)
            CStepper._plans[k] = p
        return p

    def stage_dfs(self, st, troop, plist, maxn, budget, memo, varr, vbase, on_leaf):
        """molesearch.map_stage_dfs in C: on_leaf(state, S, names, cost) for each leaf that reaches troop and is not
        marked 0 in varr (bytes per S from vbase; -1 = unknown). Returns the number of simulations."""
        pa, npts, oa, _, info = self.plan(plist)
        err = []

        def cb(xp, S, depth, optp, cost):
            if err:
                return
            try:
                x = State.from_buffer_copy(xp.contents)
                on_leaf(x, S, tuple(info[optp[a]][0] for a in range(depth)), depth, cost)
            except BaseException as e:      # (ctypes would only print it)
                err.append(e)
        f = LEAF_CB(cb)
        n = LIB.stage_dfs(C.byref(self.ctl.t), self.vals, self.first, len(self.vals), C.byref(st), troop, pa, npts, oa,
                          maxn, budget, 1 if memo else 0, varr, vbase, len(varr), f)
        if err:
            raise err[0]
        return n

    def battle(self, st, troop, S, L, happy=None):
        if happy is not None:
            LIB.set_happy_guard(1 if happy == 'guard' else 0)
        f = Fight()
        if not LIB.fight(self.vals, self.first, len(self.vals), self.ctl.tabs, troop, S, L, C.byref(f)):
            return {'ok': False}
        st.i = S + f.block
        n = f.actions if troop != 543 else f.actions - 1
        r = dict(ok=True, block=f.block, tofu=bool(f.tofu), omori=f.omori, crits=f.crits,
                 dmg=list(f.dmg)[:n], crit=[bool(c) for c in list(f.crit)[:n]], drop=S + f.block - 25)
        r['turns' if troop == 543 else 'attacks'] = f.actions
        return r

    @staticmethod
    def key(st):
        return bytes(st)
