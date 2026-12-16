// AIF1 | Nova v2 | C++17. Single process, no files or track-specific tables.
#include <algorithm>
#include <array>
#include <charconv>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <string>
#include <string_view>
#include <vector>

using namespace std;

// Read the compact JSON emitted by the referee. Each token knows the end
// of its subtree, so car, cars[i] and the top-level fields stay separate.
struct Token {
    string_view text;
    int next;
};
static vector<Token> tokens;
int parse(string_view s, size_t &p) {
    int i = int(tokens.size());
    size_t start = p;
    tokens.push_back({});
    if (s[p] == '{' || s[p] == '[') {
        ++p;
        while (p < s.size() && s[p] != '}' && s[p] != ']') {
            if (s[p] == ':' || s[p] == ',' || s[p] <= ' ')
                ++p;
            else
                parse(s, p);
        }
        if (p < s.size()) ++p;
    } else if (s[p] == '"') {
        ++p;
        while (p < s.size() && s[p] != '"') {
            if (s[p] == '\\') ++p;
            ++p;
        }
        if (p < s.size()) ++p;
    } else {
        while (p < s.size() && s[p] != ',' && s[p] != '}' && s[p] != ']' && s[p] > ' ')
            ++p;
    }
    tokens[i] = {s.substr(start, p - start), int(tokens.size())};
    return i;
}
struct Json {
    int i = -1;
    string_view text() const { return i < 0 ? string_view{} : tokens[i].text; }
    int end() const { return i < 0 ? 0 : tokens[i].next; }
    Json operator[](string_view k) const {
        for (int j = i + 1; j + 1 < end(); j = tokens[j + 1].next) {
            auto key = tokens[j].text;
            if (key.size() == k.size() + 2 && key.substr(1, k.size()) == k) return {j + 1};
        }
        return {};
    }
    double num(double fallback = 0) const {
        auto t = text();
        if (t.empty()) return fallback;
        double x;
        auto r = from_chars(t.data(), t.data() + t.size(), x);
        return r.ec == errc{} && r.ptr == t.data() + t.size() ? x : fallback;
    }
    bool active() const {
        auto lane = (*this)["lane"].text();
        return (*this)["finish"].text() == "null" && (*this)["flag"].text() != R"("BLACK")" &&
               (*this)["flag"].text() != R"("RETIRED")" && (lane.empty() || lane == R"("TRACK")");
    }
};

// Metres along the track, offset to the left, speed, lateral velocity and slip.
struct State {
    double s, x, v, u, slip;
};
struct Cmd {
    double v, x;
    int boost = 0, pit = 0;
};
struct Road {
    double k = 0, edge = 0, line = 0, grade = 0;
    bool straight = false;
    array<double, 17> vv{};
};
struct Bias {
    double v = 0, x = 0;
};
constexpr int H = 33; // 3.3 seconds at the 10 Hz control rate.
using Plan = array<Bias, H>;
struct Driver {
    int n = 0;
    double ds = 0, inv = 0, length = 0, base = 19.62, aero = .0036;
    bool multi = false, custom = false, n2 = false;
    double derate = 1;
    // N2 suspension compresses at speed, so the floor stalls on fast bends.
    // Compute the usable lateral acceleration from the fitted car geometry.
    static double n2Load(double vv) {
        double gap = 11. - .6 * vv * (1.572728793 + 2.997) / 780.;
        double loss = gap * 1.8 / (gap < 0 ? 13. : 24.);
        return vv * (1.248 / 830.344964) * (1.572728793 + 2.997 / (1 + loss * loss));
    }
    vector<Road> track;
    int wrap(int i) const { return (i % n + n) % n; }
    int ix(double s) const { return wrap(int(floor(s * inv))); }
    vector<double> smooth(const vector<double> &a, int h) const {
        vector<double> b(n);
        double t = 0;
        for (int j = -h; j <= h; ++j)
            t += a[wrap(j)];
        for (int i = 0; i < n; ++i) {
            b[i] = t / (2 * h + 1);
            t += a[wrap(i + h + 1)] - a[wrap(i - h)];
        }
        return b;
    }
    // Solve backwards from the next bend, subtracting lateral demand
    // from the tyre budget before computing the available braking force.
    void envelope(double g, int slot) {
        double vv = 9216;
        for (int j = n + int(360 * inv); j >= 0; --j) {
            int i = j % n;
            auto &r = track[i];
            auto &b = track[(i + 1) % n];
            double scale = clamp(1 - r.k * r.line, .8, 2.5);
            double k = abs(r.k) / scale;
            double stretch = 1.017 - .021 * clamp((k - .025) * 30., 0., 1.);
            double cap = base * g / max(.0001, k / (stretch * stretch) - aero * g);
            if (n2) {
                double lo = 0, hi = 9216;
                for (int it = 0; it < 15; it++) {
                    double m = (lo + hi) * .5;
                    if (k * m > (base + n2Load(m)) * g * stretch * stretch)
                        hi = m;
                    else
                        lo = m;
                }
                cap = lo;
            }
            vv = min(vv, cap);
            double a = abs((r.k + b.k) * .5) * vv / scale;
            double fraction = a / ((base + (n2 ? n2Load(vv) : aero * vv)) * g);
            double brake = min(46., 20. + .0045 * vv) * g * sqrt(max(0., 1. - fraction * fraction));
            double decel = .00102 * vv + .15 + brake * (multi ? .97 : 1.0);
            r.vv[slot] = vv = min({9216., cap, vv + 2 * decel * ds * scale});
        }
    }
    void init(Json o) {
        length = o["length"].num();
        multi = o["total_laps"].i >= 0;
        custom = o["car"]["temperature"].i >= 0;
        base = custom ? 20.4048 : 19.62;
        vector<double> curves, loads;
        Json layout = o["layout"];
        for (int j = layout.i + 1; j + 3 < layout.end(); j = tokens[j].next) {
            auto &r = track.emplace_back();
            r.k = Json{j + 1}.num();
            r.edge = min(9., Json{j + 2}.num());
            double v = Json{j + 3}.num();
            if (v > 38 && v < 75) loads.push_back(abs(r.k) - base / (v * v));
            curves.push_back(r.k);
        }
        n = int(track.size());
        if (!n) return;
        ds = length / n;
        inv = 1 / ds;
        if (custom && !loads.empty()) {
            sort(loads.begin(), loads.end());
            aero = clamp(loads[loads.size() * 9 / 10], .001, .008);
        }
        // Identify the intended 60 kW motor from the public boost reserve.
        auto car = o["car"];
        n2 = custom && aero > .0054 &&
             (car["boost"].num() < .001 || abs(car["energy_kj"].num() - 6 * car["boost"].num()) < .01);
        vector<double> k = smooth(curves, max(1, int(10 * inv)));
        for (int i = 0; i < n; ++i) {
            Road &r = track[i];
            r.line = (r.edge - .33) * tanh(k[i] * 365);
            r.straight = true;
            for (int j = -4; j <= 25; ++j)
                if (abs(curves[wrap(i + j)]) >= .0018) r.straight = false;
        }
        // Minimise weighted deviation from the inside line and steering
        // effort. The weights favour slow apexes over short kinks.
        envelope(1., 0);
        vector<double> line(n), w(n), desired(n), cost(n);
        for (int i = 0; i < n; ++i) {
            double speed = sqrt(track[i].vv[0]);
            w[i] = .08 + min(3., abs(k[i]) * 95.) * min(1.5, 40. / speed);
            line[i] = desired[i] = track[i].line;
            cost[i] = pow(clamp(speed * .25, 3., 17.) * inv, 2);
        }
        for (int pass = 0; pass < 54; ++pass) {
            for (int q = 0; q < n; q++) {
                int i = (pass & 1) ? q : n - 1 - q, a = wrap(i - 1), b = wrap(i + 1);
                double x = (w[i] * desired[i] + cost[a] * line[a] + cost[i] * line[b]) /
                           (w[i] + cost[a] + cost[i]);
                line[i] = clamp(x, .32 - track[i].edge, track[i].edge - .32);
            }
        }
        line = smooth(line, max(1, int(4 * inv)));
        for (int i = 0; i < n; ++i)
            track[i].line = line[i];
        for (int j = 0; j < 17; ++j)
            envelope(.30 + .05 * j, j);
        track.push_back(track[0]);
    }
    int gi = 0;
    double gf = 0, brakeGrip = 1, corner[2] = {1, 1}, down = .0036, tyreDrive = 1, damage = 0;
    double finish = 0, entry = 0, pitSpeed = 0, entrySide = 0;
    bool boxing = false, corridor = false;
    void observeGrip(Json o, Json c, double v) {
        double estimate = multi ? o["brake"].num() / min(46., 20. + .0045 * v * v) : pow(1 - c["wear"].num(), 2);
        brakeGrip = o["brake_grip"].num(estimate);
        corner[0] = corner[1] = brakeGrip;
        tyreDrive = 1;
        Json tyres = c["tyres"]["grip"];
        if (multi && tyres.end() == tyres.i + 5) {
            double a = Json{tyres.i + 1}.num(), b = Json{tyres.i + 2}.num();
            double l = Json{tyres.i + 3}.num(), r = Json{tyres.i + 4}.num();
            corner[0] = .34 * (a + l) + .16 * (b + r);
            corner[1] = .16 * (a + l) + .34 * (b + r);
            tyreDrive = .5 * (l + r);
        }
        damage = c["aero_damage"].num();
        derate = 1. - clamp((c["temperature"].num() - 108.) * .018, 0., .45);
        down = aero * (1 - .65 * damage);
        double g =
            clamp((.55 * brakeGrip + .225 * (corner[0] + corner[1])) * (1 - .32 * damage), .30, 1.10);
        double slot = (g - .30) * 20.;
        gi = clamp(int(slot), 0, 15);
        gf = slot - gi;
    }
    inline double pos(double s) const {
        double p = s * inv;
        if (p < 0 || p >= n) p -= floor(p / n) * n;
        return p >= n ? 0. : p;
    }
    inline double limit(double s) const {
        double p = pos(s);
        int i = int(p);
        auto &a = track[i].vv;
        auto &b = track[i + 1].vv;
        double v2 = (a[gi] * (1 - gf) + a[gi + 1] * gf) * (1 - (p - i)) +
                    (b[gi] * (1 - gf) + b[gi + 1] * gf) * (p - i);
        return sqrt(v2);
    }
    inline double aim(double s) const {
        double p = pos(s);
        int i = int(p);
        return track[i].line + (p - i) * (track[i + 1].line - track[i].line);
    }
    inline Cmd policy(const State &z, Bias b) const {
        int i = int(pos(z.s));
        double d = z.v * .10 / clamp(1 - z.x * track[i].k, .8, 2.5);
        double target = limit(z.s + d) + b.v;
        double line = aim(z.s + .43 * z.v) + b.x;
        if (finish - z.s < d + 3) target = 96;
        if (boxing && z.s < entry) {
            double rem = entry - z.s;
            target = min(target, sqrt(pitSpeed * pitSpeed + 20 * brakeGrip * max(0., rem - 14.)));
            if (rem < 110 && !corridor) line = entrySide * 2.7;
        }
        double room = min(track[i].edge, track[ix(z.s + d + 1)].edge) - .18;
        return {clamp(target, 0., 96.), clamp(line, -room, room)};
    }
    // Four 25 ms substeps, predicting solo motion from public telemetry.
    // Air resistance, output and future tyre grip are estimates on custom cars.
    inline double advance(State &z, Cmd a) const {
        bool straight = z.v >= 34 && track[int(pos(z.s))].straight && a.v >= z.v - .1;
        double worst = 0, edge = 0;
        for (int q = 4; q > 0; --q) {
            double p = pos(z.s);
            int i = int(p);
            auto &r = track[i];
            double k = r.k + (p - i) * (track[i + 1].k - r.k);
            double ratio = clamp(1 - z.x * k, .8, 2.5);
            double vv = z.v * z.v;
            double drag = (n2 ? .14452 : .15) +
                          vv * (n2 ? .001204 : .00105) * (straight ? .78 : 1.) * (1 + .65 * damage) +
                          9.81 * r.grade;
            double load = (n2 ? n2Load(vv) * (1 - .65 * damage) : vv * down) * (straight ? .70 : 1.);
            double available = (base + load) * corner[k > 0];
            double bend = (vv - z.u * z.u) * k / ratio;
            double maxU = min(5.5, .24 * z.v);
            double want = clamp(19 * (a.x - z.x) - 8 * z.u, -11., 11.);
            double lateral =
                clamp(bend + 40 * (clamp(z.u + .025 * want, -maxU, maxU) - z.u), -available, available);
            double nextU = clamp(z.u + .025 * (lateral - bend), -z.v, z.v);
            double use = abs(lateral) / available;
            double spare = sqrt(max(0., 1 - use * use));
            double overload = max(0., abs(bend) / available - 1);
            worst = max(worst, overload);
            z.slip = clamp(max(overload, z.slip - 1. / 120), 0., 1.);
            bool off = abs(z.x) > r.edge;
            edge = max(edge, abs(z.x) - r.edge);
            double scrub = min(36., 32. * max(use - .97, overload)) + (off ? 6. : 0.);
            double desired = (a.v - z.v) * 40 / q + drag;
            double kw = a.boost && desired > drag ? 720. : 620.;
            double thrust = min(kw * 1.25 / max(35., z.v), (.89 + kw / 1800. + (kw - 620) / 1000.) *
                                                               (9.81 + .21 * load) * tyreDrive);
            if (n2) {
                double electric = a.boost && desired > drag ? 60. : 0.;
                kw = (675. + electric) * derate;
                thrust = min(kw * 1.20432 / max(35., z.v), (.89 + kw / 1800. + electric / 1000.) *
                                                               (9.81 + (.42 / 2.08) * load) * tyreDrive);
            }
            double force = clamp(desired, -min(46., 20. + .0045 * vv) * brakeGrip * spare,
                                 thrust * (1 - .72 * z.slip) * spare);
            double v1 = clamp(z.v + .025 * (force - drag - scrub), 0., 96.);
            nextU = clamp(nextU, -v1, v1);
            double dx = (z.u + nextU) * .0125, travel = (z.v + v1) * .0125;
            z.x += dx;
            z.s += sqrt(max(0., travel * travel - dx * dx)) / (off ? max(1., ratio) : ratio);
            z.u = nextU;
            z.v = v1;
        }
        return edge * (.09 + .20 * edge) + (multi ? .17 : .004) * max(0., worst - .04) +
               (multi && (worst > .069 || edge > .0001) ? .105 : 0.);
    }

    Plan warm{};
    double energy = 0;
    unsigned seed = 49177;
    unsigned rng() {
        seed ^= seed << 13;
        seed ^= seed >> 17;
        return seed ^= seed << 5;
    }
    inline double score(State z, const Plan &plan, double endS, double scale) const {
        double loss = 0;
        for (int i = 0; i < H; ++i) {
            auto a = policy(z, plan[i]);
            a.boost = (energy > 8 && a.v > z.v + .45 && z.v < 75);
            double prior = z.s;
            loss += advance(z, a);
            if (z.s >= finish || (boxing && z.s >= entry)) {
                double stop = boxing ? entry : finish;
                double extra = boxing && z.v > pitSpeed + .18 ? 5. : 0.;
                // Match the horizon speed credit so crossing the line early
                // never forfeits the entire terminal-speed term.
                return (stop - endS) * scale + .022 / scale +
                       .10 * (H - i - 1 + (z.s - stop) / max(.01, z.s - prior)) - loss - extra;
            }
        }
        double ideal = limit(z.s), extra = z.v - ideal;
        // Only credit exit speed that can be carried into the next section.
        double open = clamp((limit(z.s + .8 * z.v) - z.v + 3.) / 14., 0., 1.);
        double exit = min(0., extra) * .009 + z.v * .022 - .026 * max(0., extra - 1.5) * (1 - open);
        double dx = z.x + .20 * z.u - aim(z.s + .20 * z.v);
        return (z.s - endS) * scale + exit - loss - .0025 * dx * dx - .00045 * z.u * z.u - .14 * z.slip;
    }
    Cmd optimise(const State &z) {
        // Compare all rollouts at a common terminal distance and speed.
        State ref = z;
        for (int t = 0; t < H; ++t) {
            auto a = policy(ref, {});
            a.boost = (energy > 8 && a.v > ref.v + .45 && ref.v < 75);
            advance(ref, a);
        }
        double scale = 1. / max(16., ref.v);
        Plan best{};
        double high = score(z, best, ref.s, scale);
        auto attempt = [&](const Plan &p) {
            double value = score(z, p, ref.s, scale);
            if (value > high + 1e-6) {
                best = p;
                high = value;
            }
        };
        attempt(warm);
        for (double v : {2.5, -2.2, 5.}) {
            Plan p{};
            for (int k = 0; k < 16; ++k)
                p[k].v = v;
            attempt(p);
        }
        // Mutate contiguous blocks so both braking points and sustained
        // steering changes are reachable with a fixed amount of work.
        // Keep a fixed work budget even on the longest multi-lap courses.
        for (int i = 0; i < (multi ? 12 : 32); ++i) {
            Plan p = best;
            unsigned r = rng();
            int begin = i % 3 == 0 ? 0 : int(r % 17);
            int end = min(23, begin + 2 + int((r >> 6) % 8));
            double sign = (r & 32768) ? 1. : -1.;
            bool speed = r & 65536;
            double amp = (i < 13 ? 1.8 : i < 24 ? .72 : .34) * sign;
            for (int j = begin; j < end; ++j) {
                if (speed)
                    p[j].v = clamp(p[j].v + amp * 1.55, -9., 12.);
                else
                    p[j].x = clamp(p[j].x + amp, -5., 5.);
            }
            attempt(p);
        }
        for (int i = 0; i < H - 1; ++i)
            warm[i] = best[i + 1];
        warm[H - 1] = {};
        return policy(z, best[0]);
    }
    array<int, 22> side{};
    array<double, 22> last{};
    string flag;
    double caution = 96;
    // 0 keeps the current request, 1/2/3 choose soft/medium/hard.
    // The N2 heats and wears its tyres faster, so split its run into thirds.
    int tyres(Json o, Json c) const {
        if (!o["turn"].num()) return 2;
        double laps = o["total_laps"].num(), lap = c["lap"].num();
        auto pit = c["pit"];
        if (lap >= laps || pit["entry_distance"].num() <= 0 || pit["requested"].num() ||
            pit["entry_distance"].num() > 600)
            return 0;
        double wear = c["wear"].num();
        if (n2 && laps >= 10) {
            if (c["stops"].num() < 2 && (lap >= round((1 + c["stops"].num()) * laps / 3.) || wear > .82))
                return 3;
        } else if (!c["stops"].num())
            return (lap >= round(.41 * laps) || wear > .82) ? 3 : 0;
        if (wear < .86) return 0;
        auto stock = c["available_sets"];
        if (laps - lap < .16 * laps && stock["SOFT"].num()) return 1;
        if (stock["HARD"].num()) return 3;
        return stock["MEDIUM"].num() ? 2 : (stock["SOFT"].num() ? 1 : 0);
    }
    Cmd drive(Json o) {
        if (!n) init(o);
        Json c = o["car"];
        if (!n || !c.active()) {
            side.fill(0);
            warm = {};
            return {};
        }
        double s = c["s"].num(), v = c["v"].num(), x = c["left"].num(), u = c["lateral_v"].num();
        State z{s, x, v, u, c["slip"].num()};
        energy = c["energy_kj"].num();
        observeGrip(o, c, v);
        double laps = o["total_laps"].num(1);
        finish = length * laps;
        int pit = multi ? tyres(o, c) : 0;
        auto lane = c["pit"];
        corridor = lane["target_left"].num()!=0;
        boxing = multi && o["turn"].num() > 0 && (pit || lane["requested"].num() || lane["mandatory"].num()) &&
                 (c["lap"].num() < laps || lane["mandatory"].num()) && lane["entry_distance"].num() > 0;
        entry = s + lane["entry_distance"].num();
        entrySide = o["pit_side"].num(-1);
        pitSpeed = lane["speed_limit"].num() - .32;
        Json path = o["preview"];
        for (int a = path.i + 1, b = ix(s); a + 3 < path.end(); a = tokens[a].next, b += 5) {
            double grade = Json{a + 3}.num();
            for (int j = 0; j < 5; ++j)
                track[(b + j) % n].grade = grade;
        }
        auto race = c["race_flag"].text();
        bool yellow = !race.empty() && race != R"("GREEN")";
        bool vsc = c["vsc_reference"].num() > 0;
        bool doubleY = race == R"("DOUBLE_YELLOW")";
        if (race != flag) {
            flag = string(race);
            caution = max(6., v * (doubleY ? .64 : .88));
        }
        bool useSearch = s > 20 && !yellow && !vsc && finish - s > 12 && (!boxing || entry - s > 160);
        Cmd a;
        if (useSearch)
            a = optimise(z);
        else {
            warm = {};
            a = policy(z, {});
        }
        if (s < 18) a.x = x;
        if (yellow) a.v = min(a.v, min(caution, doubleY ? 27. : 42.));
        if (vsc)
            a.v = min(a.v, max(4., c["vsc_reference"].num() - 1.6 + min(0., c["vsc_delta"].num() * 10)));
        double bound = track[ix(s)].edge - .18;
        double lo = -bound, hi = bound;
        bool chase = false;
        double emergency = 0;
        bool braking = false;
        // Choose a side of the entire group when there is no car-width gap.
        // Re-evaluate while still far enough back to move across safely.
        double leftmost = -100, rightmost = 100;
        int pack = 0;
        Json rivals = o["cars"];
        int self = int(o["seat"].num()), id = 0;
        for (int j = rivals.i + 1, k = 0; j < rivals.end(); j = tokens[j].next, ++k) {
            Json other{j};
            if (k == self || !other.active()) continue;
            double gap = other["s"].num() - s;
            if (multi) gap = remainder(gap, length);
            if (gap > 6.7 && gap < max(28., v * .70)) {
                ++pack;
                leftmost = max(leftmost, other["left"].num());
                rightmost = min(rightmost, other["left"].num());
            }
        }
        double apex = aim(s + max(50., v * 1.5));
        int pass = 0;
        if (pack >= 2 && leftmost - rightmost < 5.25) {
            pass = (x + .85 * apex > (leftmost + rightmost) * .5) ? 1 : -1;
            if (bound - (pass > 0 ? leftmost : -rightmost) < 2.44) pass *= -1;
            if (bound - (pass > 0 ? leftmost : -rightmost) < 2.44) pass = 0;
        }
        auto orders = o["control"]["give_back"];
        array<bool, 22> yieldTo{};
        for (int j = orders.i + 1; j < orders.end(); j = tokens[j].next) {
            Json order{j};
            int other = int(order["other"].num(-1));
            if (order["seat"].num(-1) == self && other >= 0 && other < 22) yieldTo[other] = true;
        }
        for (int j = rivals.i + 1; j < rivals.end() && id < 22; j = tokens[j].next, ++id) {
            Json other{j};
            if (id == self || !other.active()) {
                side[id] = 0;
                continue;
            }
            double y = other["left"].num(), ov = other["v"].num(), gap = other["s"].num() - s;
            if (yieldTo[id]) a.v = min(a.v, max(5., ov - 6.));
            double rawDrift = (y - last[id]) * 10;
            double drift = clamp(rawDrift, -5.5, 5.5);
            last[id] = y;
            if (multi) gap = remainder(gap, length);
            double dx = x - y, closing = v - ov;
            double body = .5 * (other["length"].num(5.394) + c["length"].num(5.394));
            double width = .5 * (other["width"].num(2) + c["width"].num(2));
            if (gap > 0 && gap < max(v, 30.)) chase = true;
            if (gap < -body - 2. - max(0., -closing * .5) ||
                gap > max({20., v * .58, body + closing * 1.55})) {
                side[id] = 0;
                continue;
            }
            // A car sliding towards the outside wall can cause an immediate
            // yellow. Keep some longitudinal separation before it spins.
            bool runaway = abs(rawDrift) > 6. && y * rawDrift > 0 && abs(y) > .64 * bound &&
                           abs(rawDrift) < 25 && abs(dx) > width + 1. && s > 20;
            if (runaway && gap > 0 && gap < 5. && ov > 2 && !yellow) {
                a.v = min(a.v, max(4., v - 3.));
                braking = true;
                emergency =
                    clamp(x + (8 * u - clamp(v * v * track[ix(s)].k, -11., 11.)) / 19., -bound, bound);
            }
            if ((yellow || vsc) && gap > 0 && ov >= 2) {
                double k = track[ix(s)].k;
                double pace = ov * clamp(1 - k * x, .8, 1.2) / clamp(1 - k * y, .8, 2.5);
                a.v = min(a.v, pace + .8 * (gap - 4.));
                // Release lateral load for emergency braking beside a slower rival.
                if (gap < 4 && v > pace && abs(dx) > width + 1) {
                    braking = true;
                    emergency = clamp(x + (8 * u - clamp(v * v * k, -11., 11.)) / 19., -bound, bound);
                }
            }
            if (abs(dx) > width - .25 || gap < body + 1.) side[id] = dx > 0 ? 1 : -1;
            if (!side[id] || (gap > body + 1 && abs(dx) < width && bound - side[id] * y < width + .2)) {
                side[id] = (abs(dx) > .55 ? dx : a.x - y) > 0 ? 1 : -1;
                if (bound - side[id] * y < width + .3) side[id] *= -1;
            }
            if (pass && gap > 6.7 && gap < max(28., v * .70)) side[id] = pass;
            double space = width + .62 + clamp(drift * side[id] * .38, 0., 1.6);
            if (side[id] > 0)
                lo = max(lo, y + space);
            else
                hi = min(hi, y - space);
            if (gap >= body - .01 && (abs(dx) < width + .46 || lo > hi)) {
                double room = gap - body - 1.25;
                a.v = min(a.v, max(2.5, ov + min(1.17 * room, sqrt(26. * max(0., room)))));
            }
        }
        a.x = lo <= hi ? clamp(a.x, lo, hi) : clamp(x, -bound, bound);
        if (braking) a.x = emergency;
        if (boxing && entry - s < 150)
            a.v = min(a.v, sqrt(pitSpeed * pitSpeed + 20 * brakeGrip * max(0., entry - s - 14.)));
        if (multi && lane["target_left"].num()!=0) {
            double mix = lane["merge"].num(-1);
            if (mix >= 0) {
                if (lane["blocked"].num()) mix = 0;
                a.x = (1-mix)*lane["target_left"].num()+mix*a.x;
            } else if (boxing && entry-s<300) {
                double u = clamp((120-entry+s)/105.,0.,1.);
                if (!lane["blocked"].num()) a.x += (lane["target_left"].num()-a.x)*u*u*u*(10-15*u+6*u*u);
                a.v = min(a.v,sqrt(pow(pitSpeed-.3,2)+20*brakeGrip*max(0.,entry-s-14.)));
            }
        }
        // Reserve lateral grip for turn-in. The search uses a simplified yaw
        // model and can otherwise enter a tight bend sideways under braking.
        Json speeds = o["limits"];
        double step = o["stride"].num(), distance = 0.;
        for (int j = speeds.i + 1; j < speeds.end(); j = tokens[j].next, distance += step) {
            double limit = Json{j}.num();
            if (limit < 34.) {
                double room = max(0., distance - 11.);
                a.v = min(a.v, sqrt(.96 * .96 * limit * limit + 60. * brakeGrip * room));
            }
        }
        if (v < 8. && abs(c["yaw"].num()) > 1.) a.v = 0.;
        a.v = clamp(a.v, 0., 96.);
        double reserve = clamp((v - 48.) * 9., 0., 300.);
        if (chase) reserve *= .6;
        a.boost = !yellow && !vsc && a.v > v + .48 && energy > 0 &&
                  (finish - s < 350 || (energy > reserve && v < 83));
        a.pit = pit;
        return a;
    }
};
int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    cout << fixed << setprecision(5);
    Driver driver;
    tokens.reserve(18000);
    string line;
    while (getline(cin, line)) {
        if (line.empty()) continue;
        tokens.clear();
        size_t p = 0;
        Json root{parse(line, p)};
        auto a = driver.drive(root);
        cout << a.v << ' ' << a.x << ' ' << a.boost;
        if (driver.multi) cout << ' ' << a.pit;
        cout << '\n' << flush;
    }
}
