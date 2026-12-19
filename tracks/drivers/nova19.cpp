// Nova 19 | Grip-19 direct driving. Single-file C++17, no track files.
// The wire reader is shared in spirit with our legacy Nova driver.
#include <cstdio>
#include <algorithm>
#include <array>
#include <charconv>
#include <cmath>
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
        if (p < s.size())
            ++p;
    } else if (s[p] == '"') {
        ++p;
        while (p < s.size() && s[p] != '"') {
            if (s[p] == '\\')
                ++p;
            ++p;
        }
        if (p < s.size())
            ++p;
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
            if (key.size() == k.size() + 2 && key.substr(1, k.size()) == k)
                return {j + 1};
        }
        return {};
    }
    double num(double fallback = 0) const {
        auto t = text();
        if (t.empty())
            return fallback;
        double x;
        auto r = from_chars(t.data(), t.data() + t.size(), x);
        return r.ec == errc{} && r.ptr == t.data() + t.size() ? x : fallback;
    }
    string_view str() const {
        auto s = text();
        return s.size() >= 2 && s[0] == '"' ? s.substr(1, s.size() - 2) : string_view{};
    }
    bool yes() const { return text() == "true"; }
    bool set() const { return i >= 0 && text() != "null"; }
    double at(int j) const { return i >= 0 && i + j + 1 < end() ? Json{i + j + 1}.num() : 0.; }
};

double sq(double x) {
    return x * x;
}
double lim(double x, double bound) {
    return clamp(x, -bound, bound);
}
double mix(double a, double b, double t) {
    return a + (b - a) * t;
}
double blend(double x) {
    x = clamp(x, 0., 1.);
    return x * x * (3 - 2 * x);
}

struct Tuning {
    double opt = .93, space = 1.69, traction = .883, keep = .000002, smooth = .00036, electric = 26,
           iter = 3;
    double warm = .007, air = .035;
    double low = .143, pitch = .012, phase = -.02, beta = .136, accel = -.086, wind = .095, variance = .014,
           street = .21;
    double kerb = .67, cut = .30, factor = .82;
    double margin = 1.79, radius = 102., lateral = .915, braking = 1.;
    double kp = 4.1, kd = 4.15, delay = .168, brakeDelay = .104;
    double feedback = 7.4, stiffness = 15.;
    double threshold = 32., cutoff = 86.;
};

struct Road {
    double k = 0, half = 0, grade = 0, bump = .14, extra = 0;
    bool straight = false;
};
struct Line {
    double x = 0, theta = 0, k = 0, scale = 1;
};
struct Circuit {
    int n = 0;
    double L = 0, h = 0;
    double entry = -200, handoff = 350, solid = 460, inner = 3.9, exitInner = 3.9, side = -1;
    double exitSide = -1, exitCap = 96., commit = -60.;
    double firstSign = 0, firstApex = 0;
    bool narrow = false;
    vector<Road> road;
    vector<Line> racing, pits;
    int at(int i) const { return (i % n + n) % n; }
    int index(double s) const { return at(int(floor(s / h))); }
    double sample(double s) const { return s - floor(s / L) * L; }

    // Minimise integrated squared change of heading plus path length.
    // In Frenet coordinates the first variation of heading is x'. Thus the
    // local residual in metres is h^2 k + x[i-1] - 2 x[i] + x[i+1].
    // An overlapping section at both ends makes the solution periodic.
    vector<Line> solve(const Tuning &t, bool pit) const {
        const int pad = int(260 / h), m = n + 2 * pad;
        const double g = sq(h / t.radius);
        vector<double> lo(m), hi(m), x(m), f(m), d(m), b(m), e(m), z(m);
        for (int j = 0; j < m; j++) {
            int i = at(j - pad);
            double k = road[i].k, s = i * h;
            double w = road[i].half - t.margin;
            lo[j] = -w;
            hi[j] = w;
            // Keep the path in the uncompressed part of the road metric.
            if (k > .001)
                hi[j] = min(w, .177 / k);
            if (k < -.001)
                lo[j] = max(-w, .177 / k);
            if (pit) {
                double a = s - L - entry;
                bool in = a >= -29 && a < 18, out = s >= handoff - 13 && s < solid + 21;
                if (a > commit - 8 && a < commit + 4) {
                    double approach = inner - 1.32;
                    if (side > 0)
                        hi[j] = min(hi[j], approach);
                    else
                        lo[j] = max(lo[j], -approach);
                }
                if (in || out) {
                    // The protected exit applies to the inside wheel, not
                    // just the centre. A tunnel can switch the exit side.
                    double half = road[i].half;
                    double edge = in ? half - 1.28 : min(half - 1.13, .8 * half + .09);
                    double inside =
                        min(edge - .09, in ? inner + .8 : min(.8 * half, exitInner * 8 / 5.2) - .03);
                    double sign = in ? side : exitSide;
                    lo[j] = sign > 0 ? inside : -edge;
                    hi[j] = sign > 0 ? edge : -inside;
                }
            }
            x[j] = .5 * (lo[j] + hi[j]);
            f[j] = h * h * ((2 + g) * k - road[at(i - 1)].k - road[at(i + 1)].k);
        }
        // Log-barrier Newton steps. The Hessian is pentadiagonal, solved
        // by LDL^T in O(n) per iteration; no generic QP library at runtime.
        const double A = 6 + 2 * g + 1e-7, B = -4 - g;
        for (double mu = .003; mu > 1e-9; mu *= .12) {
            for (int it = 0; it < 9; it++) {
                for (int j = 0; j < m; j++) {
                    double u = 1 / (x[j] - lo[j]), v = 1 / (hi[j] - x[j]);
                    double grad = A * x[j] - f[j] + mu * (v - u);
                    if (j > 0)
                        grad += B * x[j - 1];
                    if (j > 1)
                        grad += x[j - 2];
                    if (j + 1 < m)
                        grad += B * x[j + 1];
                    if (j + 2 < m)
                        grad += x[j + 2];
                    double diag = A + mu * (u * u + v * v);
                    z[j] = -grad;
                    if (j >= 2) {
                        e[j] = 1 / d[j - 2];
                        diag -= e[j];
                        z[j] -= e[j] * z[j - 2];
                    }
                    if (j >= 1) {
                        double l = B - b[j - 1];
                        b[j] = l / d[j - 1];
                        diag -= l * b[j];
                        z[j] -= b[j] * z[j - 1];
                    }
                    d[j] = diag;
                }
                double step = 1, maxMove = 0;
                for (int j = m - 1; j >= 0; --j) {
                    z[j] /= d[j];
                    if (j + 1 < m)
                        z[j] -= b[j + 1] * z[j + 1];
                    if (j + 2 < m)
                        z[j] -= e[j + 2] * z[j + 2];
                    if (z[j] > 0)
                        step = min(step, .94 * (hi[j] - x[j]) / z[j]);
                    if (z[j] < 0)
                        step = min(step, .94 * (lo[j] - x[j]) / z[j]);
                    maxMove = max(maxMove, abs(z[j]));
                }
                for (int j = 0; j < m; j++)
                    x[j] += step * z[j];
                if (maxMove < .0004)
                    break;
            }
        }
        vector<Line> out(n);
        for (int i = 0; i < n; i++) {
            double a = x[i + pad];
            if (i < pad / 2)
                a = mix(x[i + n + pad], a, blend(.5 + double(i) / pad));
            if (i >= n - pad / 2)
                a = mix(a, x[i + pad - n], blend(.5 + double(i - n) / pad));
            out[i].x = a;
        }
        derive(out);
        return out;
    }
    // Recover the physical heading, path length per centreline metre and curvature.
    void derive(vector<Line> &out) const {
        vector<double> angles(n), scales(n);
        for (int i = 0; i < n; i++) {
            int j = at(i + 1);
            double slope = (out[j].x - out[i].x) / h;
            double r = max(.8, 1 - .25 * (road[i].k + road[j].k) * (out[i].x + out[j].x));
            angles[i] = atan2(slope, r);
            scales[i] = hypot(slope, r);
        }
        for (int i = 0; i < n; i++) {
            int j = at(i - 1);
            out[i].theta = .5 * (angles[i] + angles[j]);
            out[i].scale = .5 * (scales[i] + scales[j]);
            out[i].k = (road[i].k + (angles[i] - angles[j]) / h) / out[i].scale;
        }
    }
    void init(Json o, const Tuning &t) {
        L = o["length"].num();
        Json layout = o["layout"];
        for (int i = layout.i + 1; i < layout.end(); i = Json{i}.end())
            road.push_back({Json{i}.at(0), Json{i}.at(1)});
        n = int(road.size());
        if (!n || L <= 0) {
            road.clear();
            n = 0;
            return;
        }
        h = L / n;
        for (int i = 0; i < n; i++) {
            road[i].straight = true;
            for (int k = -4; k <= 25; k++)
                if (abs(road[at(i + k)].k) >= .0018) {
                    road[i].straight = false;
                    break;
                }
        }
        auto geo = o["car"]["pit"]["geometry"];
        if (geo.set()) {
            entry = geo["speed_start"].num();
            handoff = geo["handoff"].num();
        }
        // Estimate kerb taper using only the published curvature. A
        // narrow street circuit usually has shallower kerbs.
        double width = 0;
        for (auto &r : road)
            width += r.half / n;
        narrow = width < 6.1;
        auto paint = [&](int i) {
            double u = at(i) * h;
            if (u > L * .5)
                u -= L;
            if (geo.set() && u >= entry - 4. && u <= handoff + 4.)
                return false;
            return abs(road[at(i)].k) > .0025 || abs(road[at(i - 8)].k) > .005 ||
                   abs(road[at(i + 8)].k) > .005;
        };
        for (int i = 0; i < n; ++i) {
            int steps = 0;
            while (steps < 8 && paint(i - 1 - steps) && paint(i + steps))
                ++steps;
            road[i].extra = (narrow ? t.street : .94) * steps / 8;
        }
        if (geo.set()) {
            entry = geo["speed_start"].num();
            commit = geo["commit"].num() - entry;
            inner = geo["entry_inner"].num();
            exitInner = geo["exit_inner"].num();
            side = geo["side"].num();
            handoff = geo["handoff"].num();
            solid = geo["solid"].num();
            exitSide = geo["exit_side"].num(side);
            double bend = 0;
            for (double m = handoff; m < solid + 5; m += h)
                bend = max(bend, abs(road[index(m)].k));
            if (bend > .023)
                exitCap = sqrt(11.5 / bend);
        }
        for (int i = 0; i < n && i * h < 1100; i++) {
            if (abs(road[i].k) < .0052)
                continue;
            double peak = 0.;
            for (int j = i; j < min(n, i + int(85. / h)); j++) {
                if (abs(road[j].k) > peak) {
                    firstSign = road[j].k > 0 ? 1 : -1;
                    firstApex = h * j;
                    peak = abs(road[j].k);
                }
            }
            break;
        }
        racing = solve(t, false);
        if (geo.set())
            pits = solve(t, true);
    }
    Line point(const vector<Line> &line, double s) const {
        double u = s / h;
        int i = at(int(floor(u)));
        const auto &a = line[i], &b = line[at(i + 1)];
        double f = u - floor(u);
        return {mix(a.x, b.x, f), mix(a.theta, b.theta, f), mix(a.k, b.k, f), mix(a.scale, b.scale, f)};
    }
};

struct Tyre {
    array<double, 4> grip{};
    array<double, 4> skin{75, 75, 75, 75}, core{72, 72, 72, 72};
    double front = 1, rear = 1;
    void read(Json o) {
        Json c = o["car"], t = c["tyres"];
        static constexpr double peak[] = {.972, .991, 1.009, 1.028, 1.042};
        static constexpr double opt[] = {104, 101, 98, 95, 92};
        if (!t.set()) {
            // Sprint has no tyre telemetry. Estimate the skin and core
            // from wheel loads, axle work and slip on the medium set.
            int code = clamp(int(o["dry_softest"].num(4)) - 2, 1, 3);
            double tau = 14 - 2 * code, v = c["v"].num();
            double ay = abs(c["ay"].num());
            double force = c["ax"].num() + .001 * sq(v) + .15 + sq(ay) / (15 * (20 + .005 * v * v));
            double corner = min(2., ay / 25.), braking = clamp(-force / 32., 0., 1.2),
                   power = clamp(force / 16., 0., 1.3);
            Json loads = c["wheel_load"];
            double normal = loads.at(0) + loads.at(1) + loads.at(2) + loads.at(3);
            for (int i = 0; i < 4; ++i) {
                double load = 4 * loads.at(i) / max(1., normal);
                double stress =
                    load * (.52 + .8 * corner + (i < 2 ? .66 * braking : .42 * braking + .49 * power));
                double heat = stress - .38 * max(0., stress - 1.15);
                double target = 35 + min(1., v / 22.) * 31 + .16 * v + 35 * (heat - .48);
                if (o["turn"].num()) {
                    skin[i] += (target - skin[i]) * .1 / tau +
                               min(.42, v * .008) * load * c[i < 2 ? "slip_front" : "slip_rear"].num();
                    core[i] += (skin[i] - core[i]) * .05 / tau;
                }
                double temp = .62 * skin[i] + .38 * core[i];
                grip[i] =
                    peak[code] * (1. - min(.19, .00013 * sq(temp - opt[code])) - .065 * c["wear"].num());
            }
        } else {
            auto compound = t["compound"].str();
            int kind = compound == "SOFT" ? 1 : compound == "MEDIUM" ? 2 : 3;
            int code = clamp(int(o["dry_softest"].num(4)) - kind, 0, 4);
            bool wet = compound == "WET" || compound == "INTER";
            double mu = wet ? (compound == "WET" ? .92 : .85) : peak[code];
            double best = wet ? (compound == "WET" ? 96 : 98) : opt[code];
            if (!wet && o["surface"]["raining"].yes())
                mu *= .76;
            for (int i = 0; i < 4; i++) {
                double temp = .62 * t["temperature"].at(i) + .38 * t["core"].at(i);
                double left = t["life"].at(i);
                double loss = wet ? .045 * (1 - left) + .45 * pow(max(0., .36 - left), 1.65) +
                                        .82 * max(0., .15 - left)
                                  : .065 * (1 - left) + .19 * sq(max(0., 1 - left / .38));
                grip[i] = mu * max(wet ? .48 : .6,
                                   1. - min(.19, .00013 * sq(temp - best)) - loss - t["damage"].at(i));
                if (left <= 0)
                    grip[i] = wet ? .3 : mu * .6;
            }
        }
        front = (grip[0] + grip[1]) * .5;
        rear = (grip[2] + grip[3]) * .5;
    }
    double lateral(double k) const {
        double w = k > 0 ? .32 : .68;
        return min(mix(grip[1], grip[0], w), mix(grip[3], grip[2], w));
    }
};

struct Car {
    // Meridian 07 is the default when the design is not supplied.
    double mass = 822, drag = 1.89, wings = 1.44, floorLoad = 3.274, gap = 44, sensitivity = 1.71,
           movement = 8.34;
    double mu = 2.08, engine = 685, motor = 100, share = .48, spring = 0;
    bool spec = false;
    void init(Json o) {
        Json loads = o["car"]["wheel_load"];
        mass = (loads.at(0) + loads.at(1) + loads.at(2) + loads.at(3)) / 9.81;
        if (mass < 1)
            mass = 822;
        share = clamp((loads.at(0) + loads.at(1)) / (mass * 9.81), .44, .52);
        spec = o["rules"].str().find("constructor") == string_view::npos;
        if (spec) {
            mu = 2;
            engine = 620;
            drag = 1.4;
        } else if (abs(mass - 820.334) < .04 && abs(o["car"]["width"].num() - 1.99) < .001) {
            // The static loads and width identify our own chassis. These
            // coefficients are evaluated once from designs/nova19.json.
            wings = 1.346204;
            floorLoad = 2.7776385;
            gap = 46;
            sensitivity = 2.04;
            movement = 11.415;
            mu = 2.079973;
            engine = 675;
            motor = 140;
            drag = 1.353853;
            if (o["aero_model"].set())
                drag += .54 * (1.99 * .36 + 1.2 * .48 - 1.05);
        } else if (mass < 814) {
            wings = 1.30;
            floorLoad = 1.80;
            gap = 40;
            sensitivity = 1;
            movement = 6;
            engine = 650;
            drag = 1.64;
        }
    }
    double down(double vv, double bump) const {
        if (spec)
            return 1.44 * vv / mass;
        double clearance = gap - .6 * vv * (wings + floorLoad) / (780. + 360 * spring) - movement * bump;
        double d = clearance - (24 + 5 * sensitivity);
        double loss = d * sensitivity / (d < 0 ? 13 : 24);
        return .6 * vv / mass * (wings + floorLoad / (1 + loss * loss));
    }
    double resistance(double vv, double grade, bool straight) const {
        return (.6 * drag * vv * (straight ? .78 : 1.) + 120.) / mass + 9.81 * grade;
    }
};

// A path coordinate and scaled squared speed per knot. Every term
// touches at most three consecutive knots, so the Newton solve is banded.
namespace lap {
// Local forward derivatives. Only the previous, current and next
// knots enter the curvature and the change of kinetic energy.
#if defined(__GNUC__) || defined(__clang__)
#define LAP_INLINE inline __attribute__((always_inline))
#else
#define LAP_INLINE inline
#endif
constexpr int B = 6;
struct Jet {
    double f, g[B]{};
    Jet(double value = 0) : f(value) {}
    Jet(double value, int i) : f(value) { g[i] = 1.; }
};
LAP_INLINE Jet operator+(Jet a, Jet b) {
    for (int i = 0; i < B; i++)
        a.g[i] += b.g[i];
    a.f += b.f;
    return a;
}
LAP_INLINE Jet operator-(Jet a, Jet b) {
    for (int i = 0; i < B; i++)
        a.g[i] -= b.g[i];
    a.f -= b.f;
    return a;
}
LAP_INLINE Jet operator*(Jet a, Jet b) {
    for (int i = 0; i < B; i++)
        a.g[i] = a.g[i] * b.f + a.f * b.g[i];
    a.f *= b.f;
    return a;
}
LAP_INLINE Jet fn(Jet a, double f, double d) {
    for (double &x : a.g)
        x *= d;
    a.f = f;
    return a;
}
LAP_INLINE Jet inv(Jet a) {
    double x = 1. / a.f;
    return fn(a, x, -x * x);
}
LAP_INLINE Jet root(Jet a) {
    double x = sqrt(a.f);
    return fn(a, x, .5 / x);
}
LAP_INLINE Jet atanJ(Jet a) {
    return fn(a, atan(a.f), 1. / (1 + a.f * a.f));
}
LAP_INLINE Jet atLeast(Jet a, double b) {
    return a.f > b ? a : Jet(b);
}
LAP_INLINE Jet atMost(Jet a, double b) {
    return a.f < b ? a : Jet(b);
}

struct System {
    using Row = array<double, B>;
    vector<Row> mat;
    vector<double> rhs;
    double mu, rho, cost;
    int j;
    bool assemble;
    System(int n) : mat(n), rhs(n) {}
    LAP_INLINE void add(const Jet &a, double weight, double curve = 0.) {
        if (!assemble)
            return;
        for (int i = 0; i < B; i++) {
            double v = curve * a.g[i];
            rhs[j + i] -= weight * a.g[i];
            if (v != 0)
                for (int k = 0; k <= i; k++)
                    mat[j + i][i - k] += v * a.g[k];
        }
    }
    // Smooth inequality g <= 0. Minimise rho*(g+s)^2/2 - mu*log(s)
    // over positive slack s analytically. This also works from an
    // infeasible guess, including the first approach to a hairpin.
    LAP_INLINE double limit(const Jet &a) {
        double g = a.f, d = sqrt(g * g + 4 * mu / rho);
        double s = g < 0 ? .5 * (d - g) : (2 * mu / rho) / (d + g);
        double pressure = mu / s;
        cost += .5 * pressure * pressure / rho - mu * log(s);
        add(a, pressure, pressure / d);
        return pressure;
    }
    void fit(const Jet &a, double strength) {
        cost += .5 * strength * a.f * a.f;
        add(a, strength * a.f, strength);
    }
    // Lower triangle by diagonals, mat[i][k] = H[i][i-k].
    // Factorise in place and solve for the damped Gauss-Newton step.
    void solve() {
        int n = int(mat.size());
        for (int i = 0; i < n; i++) {
            for (int l = min(i, B - 1); l > 0; --l) {
                int k = i - l;
                double c = mat[i][l];
                double u = c * mat[k][0];
                mat[i][l] = u;
                rhs[i] -= u * rhs[k];
                for (int z = 1; z < l; ++z)
                    mat[i][l - z] -= c * mat[k + z][z];
                mat[i][0] -= u * c;
            }
            mat[i][0] = 1. / mat[i][0];
        }
        for (int i = n - 1; i >= 0; i--) {
            rhs[i] *= mat[i][0];
            for (int l = 1; l < B && l + i < n; l++)
                rhs[i] -= mat[i + l][l] * rhs[i + l];
        }
    }
};

#undef LAP_INLINE
struct Plan {
    const Circuit &c;
    const Car &car;
    const Tuning &t;
    const vector<Line> &original;
    int pad, n;
    double h;
    struct Cell {
        double road, width, prefer;
        bool open;
    };
    vector<Cell> cells;
    vector<double> z;
    System sys;
    Plan(const Circuit &layout, const Car &machine, const Tuning &options)
        : c(layout), car(machine), t(options), original(c.racing), pad(int(370 / c.h)), n(c.n + 2 * pad),
          h(c.h), cells(n), z(2 * n), sys(2 * n) {
        for (int i = 0; i < n; ++i) {
            int k = c.at(i - pad);
            const Road &r = c.road[k];
            cells[i] = {r.k, r.half - t.space + t.kerb * r.extra, original[k].x, r.straight};
            z[2 * i] = original[k].x;
        }
        double w = 7300;
        for (int i = n - 1; i >= 0; --i) {
            const auto &p = original[c.at(i - pad)];
            double lat = .94 * car.mu * (9.81 + car.down(w, .15));
            double force = min(44., lat) * sqrt(max(0., 1 - sq(w * p.k / lat)));
            w = min({w + 2 * h * p.scale * (force + car.resistance(w, 0, false)), lat / (1e-7 + abs(p.k)),
                     9200.});
            z[2 * i + 1] = .001 * w;
        }
        for (int i = 1; i < n; ++i) {
            double w = z[2 * i - 1] * 1000;
            double cap = car.engine * 1000 / (car.mass * max(35., sqrt(w)));
            z[2 * i + 1] =
                min(z[2 * i + 1], .001 * (w + 2 * h * (cap - car.resistance(w, 0, cells[i].open))));
        }
    }
    // a[2*i] is lateral position in m, a[2*i+1] is v^2 / 1000.
    // Integrate time along the displaced line. Differentiate travel,
    // turn radius, available grip, drag and required wheel work together.
    double loss(const vector<double> &a, bool calc) {
        sys.cost = 0;
        sys.assemble = calc;
        if (calc) {
            fill(sys.rhs.begin(), sys.rhs.end(), 0.);
            for (auto &row : sys.mat)
                row = {};
            for (int i = 0; i < 2 * n; i++)
                sys.mat[i][0] = i % 2 ? .0003 : .000045;
        }
        for (int i = 1; i + 1 < n; i++) {
            int j = 2 * i;
            sys.j = j - 2;
            Jet l(a[j - 2], 0), x(a[j], 2), r(a[j + 2], 4);
            Jet w(a[j + 1], 3), w1(a[j + 3], 5);
            if (w.f < .025 || w1.f < .025)
                return 1e100;
            const Cell &z = cells[i];
            Jet ll = (x - l) * (1 / h), rr = (r - x) * (1 / h);
            Jet m0 = atLeast(1 - (x + l) * (.25 * (cells[i - 1].road + z.road)), .8);
            Jet m1 = atLeast(1 - (r + x) * (.25 * (z.road + cells[i + 1].road)), .8);
            Jet metric = root(m1 * m1 + rr * rr);
            Jet imetric = inv(metric);
            Jet k = (z.road + (atanJ(rr * inv(m1)) - atanJ(ll * inv(m0))) * (1 / h)) * imetric;
            Jet v = root(w * 1000), dt = metric * h * inv(v);
            sys.cost += dt.f;
            sys.add(dt, 1);
            sys.add(w, 0, .75 * dt.f / (w.f * w.f));
            sys.add(rr, 0, dt.f);
            sys.limit((w - 9.216) * .2);
            sys.limit(x - z.width);
            sys.limit(-z.width - x);
            sys.limit(x * z.road - t.cut);
            sys.fit(x - z.prefer, t.keep);
            // Work in units of nominal lateral acceleration and wheel force.
            Jet down = fn(w, car.down(v.f * v.f, .15),
                          car.down(v.f * v.f + 500, .15) - car.down(v.f * v.f - 500, .15));
            Jet normal = (down + 9.81) * (car.mu * t.traction);
            Jet ay = w * k * 1000;
            Jet lat = ay * inv(normal);
            Jet rolling = w * (600 * car.drag * (z.open ? .78 : 1.) / car.mass) + 120. / car.mass;
            Jet ax = (w1 - w) * (500 / h) * imetric + rolling + lat * ay * (1. / 15.);
            // Drive is rear-only. Braking can draw on both axles.
            Jet traction = ax.f > 0 ? normal * .54 : atMost(normal, 46.) * .97;
            Jet longitudinal = ax * inv(traction);
            Jet drive = (car.engine * .965 + t.electric) * (1000 / car.mass) * inv(atLeast(v, 35.));
            drive = drive.f < 13.8 + .52 * down.f ? drive : 13.8 + down * .52;
            sys.limit((ax - drive) * .06);
            double dual = sys.limit(lat * lat + longitudinal * longitudinal - 1.);
            sys.add(lat, 0, 2 * dual);
            sys.add(longitudinal, 0, 2 * dual);
            sys.fit(lat, t.smooth);
            sys.fit(longitudinal, .00017);
        }
        return sys.cost;
    }
    vector<Line> run() {
        vector<double> next = z;
        for (int outer = 0; outer < int(t.iter); ++outer) {
            sys.rho = t.factor * min(24., .12 * pow(3., outer));
            sys.mu = max(.000012, .0014 * pow(.38, outer));
            for (int it = 0; it < 7; it++) {
                double start = loss(z, true);
                sys.solve();
                double rate = 1.;
                for (int i = 0; i < 2 * n; i++)
                    rate = min(rate, (i % 2 ? 1.18 : 1.5) / (1e-12 + abs(sys.rhs[i])));
                for (; rate > 1e-4; rate *= .5) {
                    for (int j = 0; j < 2 * n; j++)
                        next[j] = z[j] + rate * sys.rhs[j];
                    if (loss(next, false) < start - 1e-7)
                        break;
                }
                if (rate <= 1e-4)
                    break;
                z.swap(next);
            }
        }
        vector<Line> result = original;
        for (int i = 0; i < c.n; i++) {
            double x = z[2 * (pad + i)];
            if (i < pad / 2)
                x = mix(z[2 * (i + c.n + pad)], x, blend(.5 + double(i) / pad));
            if (i >= c.n - pad / 2)
                x = mix(x, z[2 * (i + pad - c.n)], blend(.5 + double(i - c.n) / pad));
            result[i].x = mix(result[i].x, x, t.opt);
        }
        c.derive(result);
        return result;
    }
};
} // namespace lap

// Invert one steering interval. Model the four actuator/tyre substeps in
// body coordinates. Position and road heading cancel out of beta dynamics.
// This lets us stabilise yaw under trail braking without a map of ideal inputs.
struct Balance {
    struct Axis {
        double front, rear, drive;
    };
    struct State {
        double beta, r, steer, fa, ra;
    };
    State initial;
    Axis loads[4];
    double v, a, b;
    static constexpr double dt = .025, inertia = 1.48 * 1.48;
    void init(Json c, const Car &car, const Tyre &tyre, double speed, double mu, double total, double force,
              double beta, double rate) {
        v = speed;
        a = 3.4 * (1 - car.share);
        b = 3.4 * car.share;
        initial = {beta, rate, c["steer"].num(), c["fy_front"].num(), c["fy_rear"].num()};
        Json wheel = c["wheel_load"];
        double load = total / mu;
        double front = (wheel.at(0) + wheel.at(1)) / car.mass;
        // Loading transfers to the front under braking. Estimate the
        // vertical response from the measured loads and the pitch moment.
        double demand = clamp(load * car.share - .079 * force, .18 * load, .78 * load);
        for (int i = 0; i < 4; i++) {
            double pitch = mix(front, demand, clamp(.94 * i, 0., 1.05));
            auto limit = [&](double n, double force, int axle) {
                double l = clamp(n * .5 - force * .164, 0., n), r = n - l;
                auto grip = [&](double w, int j) { return w * (1.105 - .42 * w / load) * tyre.grip[j]; };
                return (grip(l, axle) + grip(r, axle + 1)) * mu;
            };
            double f = limit(pitch, initial.fa, 0), r = limit(load - pitch, initial.ra, 2);
            loads[i] = {max(.5, f), max(.5, r), force};
        }
    }
    State predict(double wheel) const {
        State z = initial;
        double relax = v * dt / (1.45 + v * dt);
        double u = dt - a / v, w = dt + b / v;
        for (const auto &l : loads) {
            z.steer += lim((wheel - z.steer) * (.025 / .059), 1.7 * dt);
            double kf = 15 * relax * l.front, kr = 15 * relax * l.rear;
            double x = (1 - relax) * z.fa + kf * (z.steer - z.beta + u * z.r);
            double y = (1 - relax) * z.ra + kr * (-z.beta + w * z.r);
            double ff = 1 + kf * dt * (1 / v - u * a / inertia), fr = kf * dt * (1 / v + u * b / inertia);
            double rf = kr * dt * (1 / v - w * a / inertia), rr = 1 + kr * dt * (1 / v + w * b / inertia);
            double brake = .35 * max(0., -l.drive) / (l.front + l.rear);
            double gas = .35 * max(0., l.drive) / l.rear;
            double capF = l.front / sqrt(1 + brake * brake), capR = l.rear / sqrt(1 + sq(brake + gas));
            z.fa = lim((x * rr - y * fr) / (ff * rr - fr * rf), capF);
            z.ra = lim((y - rf * z.fa) / rr, capR);
            z.fa = lim((x - fr * z.ra) / ff, capF);
            z.r += dt * (a * z.fa - b * z.ra) / inertia;
            z.beta += dt * ((z.fa + z.ra) / v - z.r);
        }
        return z;
    }
    double steer(double desired, double betaTarget, double feedback, double stiffness) const {
        // Saturated front tyres can no longer generate more yaw. Penalise
        // excess lock explicitly so the wheel unwinds before the next apex.
        double lo = max(-.55, initial.steer - .24), hi = min(.55, initial.steer + .24);
        for (int i = 0; i < 13; i++) {
            double angle = .5 * (lo + hi);
            auto z = predict(angle);
            double slip = z.steer - z.beta - a * z.r / v;
            double error =
                z.r - desired - feedback * (z.beta - betaTarget) + stiffness * (slip - lim(slip, .064));
            if (error > 0)
                hi = angle;
            else
                lo = angle;
        }
        return .5 * (lo + hi);
    }
};

// Space is measured along the circuit, including on the Suzuka bridge.
// The only opponent history retained is their previous public observation.
struct Traffic {
    struct Rival {
        int id;
        double gap, x, speed, dx, closing, width, length, braking;
        int corridor;
    };
    struct Last {
        double x = 0, speed = 0;
        int turn = -2;
    };
    vector<Last> last;
    vector<Rival> nearby;
    int focus = -1, side = 0, hold = 0, yielding = -1;
    double sideGap = .32, approachTime = .221;
    double lane = 0, weight = 0, limit = 96, draft = 0, yellowLimit = 96;
    double blocked = 0, followLine = 0, relativeLane = 0;
    bool caution = false;
    void update(Json o, const Circuit &map, const vector<Line> &line, bool protectedLine) {
        Json c = o["car"], control = o["control"], cars = o["cars"];
        double v = c["v"].num(), x = c["left"].num(), s = c["s"].num(), u = c["lateral_v"].num();
        int seat = int(o["seat"].num()), turn = int(o["turn"].num());
        const auto &r = map.road[map.index(s)];
        double own = v / max(.8, 1 - x * r.k);
        bool yellow = c["race_flag"].str() == "YELLOW", dbl = c["race_flag"].str() == "DOUBLE_YELLOW";
        bool vsc = c["vsc_reference"].set();
        if (!yellow && !dbl)
            yellowLimit = 96;
        else if (yellowLimit == 96 || (dbl && yellowLimit > 40))
            yellowLimit = dbl ? clamp(.67 * v, 11.5, 38.) : clamp(.91 * v, 14., 62.);
        caution = yellow || dbl || vsc;
        limit = caution ? yellowLimit * min(1., 1 - r.k * x) : 96;
        if (vsc)
            limit = min(limit, max(4., (c["vsc_reference"].num() - 1. + lim(c["vsc_delta"].num() * 5, 4.)) *
                                           min(1., 1 - r.k * x)));
        draft = 0;
        nearby.clear();
        int give = -1, returnTicks = 45, blue = int(c["blue_for"].num(-1));
        Json orders = control["give_back"];
        for (int j = orders.i + 1; j < orders.end(); j = Json{j}.end())
            if (int(Json{j}["seat"].num()) == seat) {
                give = int(Json{j}["other"].num());
                returnTicks = int(Json{j}["ticks_left"].num(45));
            }
        int id = 0;
        for (int j = cars.i + 1; j < cars.end(); j = Json{j}.end(), id++) {
            Json a{j};
            if (id == seat || a["finish"].set() || a["flag"].str() == "RETIRED" ||
                a["flag"].str() == "BLACK")
                continue;
            if (a["lane"].set() && a["lane"].str() != "TRACK")
                continue;
            double gap = a["s"].num() - s;
            if (c["lane"].set())
                gap -= round(gap / map.L) * map.L;
            if (gap < -110 || gap > 165)
                continue;
            if (id >= int(last.size()))
                last.resize(id + 1);
            double ox = a["left"].num(), ov = a["v"].num();
            bool consecutive = last[id].turn + 1 == turn;
            double dx = consecutive ? lim((ox - last[id].x) * 10, 12.) : 0.;
            double braking = consecutive ? (last[id].speed - ov) * 10. : 0.;
            last[id] = {ox, ov, turn};
            double closing = own - ov / max(.8, 1 - map.road[map.index(s + gap)].k * ox);
            auto zone = a["corridor"].str();
            int side = zone == "EXIT" ? int(map.exitSide) : zone == "ENTRY" ? int(map.side) : 0;
            nearby.push_back({id, gap, ox, ov, dx, closing,
                              .5 * (c["width"].num(1.9) + a["width"].num(1.9)),
                              .5 * (c["length"].num(5.4) + a["length"].num(5.4)), braking, side});
            if (gap > 0 && !caution && v > 45 && !r.straight)
                draft = max(draft, .34 * blend((54. - gap) / 28.) * blend((v - 45.) / 14.));
            if (gap > 0 && !caution)
                draft = max(draft, max(0., 1 - abs(x - ox) / 2.8) * min(1., gap / 5.394) *
                                       sq(min({v, ov, 40.}) / 40.) * clamp((55 - gap) / 42, 0., 1.));
        }
        bool alongside = false;
        for (const auto &a : nearby)
            if (abs(a.gap) < a.length + 1.5)
                alongside = true;
        double margin = alongside ? 1.27 : 1.52;
        double room = r.half - margin;
        for (int k = 1; k <= 6; k++)
            room = min(room, map.road[map.index(s + v * .16 * k)].half - margin);
        double lo = -room, hi = room, nearest = 1e6;
        const Rival *target = nullptr;
        const Rival *pass = nullptr;
        const Rival *yield = nullptr;
        for (auto &a : nearby) {
            if (a.id == give || (give < 0 && !caution && a.id == blue && a.gap < 1))
                yield = &a;
            if (a.id == give) {
                double delta = max(10.5, (10. - a.gap) / max(.35, .1 * returnTicks - .85));
                double speed = (own - a.closing - delta) * max(.8, 1. - r.k * x);
                limit = min(limit, max(3., min(speed, a.speed - 8.)));
            }
            if (a.id == focus && a.gap >= -a.length - .5 && a.gap < max(15., v * .21 + max(0., a.closing)))
                pass = &a;
            // Estimate closing speed *after* the forthcoming braking zone.
            // A car at a hairpin apex is slow but seldom an obstacle to
            // a car still at Vmax on the approach.
            if (a.gap > 0 && a.gap < nearest && a.gap < max(20., .72 * v + .70 * max(0., a.closing))) {
                double expected = own;
                for (double d = 0; d < a.gap + 3; d += 4) {
                    auto &p = line[map.index(s + d)];
                    double speed = sqrt(18. / max(.002, abs(p.k) - .0046));
                    expected = min(expected, speed / max(.8, p.scale));
                }
                double relative = max(0., a.closing - .76 * (own - expected));
                if (a.gap < max({9., .117 * v, 6.9 + (r.straight ? 1.32 : .79) * relative})) {
                    target = &a;
                    nearest = a.gap;
                }
            }
            if (a.corridor && a.gap > -16 && a.gap < max(36., 1.32 * v)) {
                double edge = max(0., a.corridor * a.x - a.width - 1.77);
                if (a.corridor > 0)
                    hi = min(hi, edge);
                else
                    lo = max(lo, -edge);
            }
            // Leave room for a car closing from behind before unwinding the wheel.
            double predicted = a.gap - (a.gap < 0 ? .76 : .16) * a.closing;
            if (a.gap < 0 && abs(x - a.x) > 1.33 && a.gap > -a.length - 2.1 - .081 * v && a.closing < 5.)
                predicted = max(predicted, -a.length);
            bool overlap = a.gap >= -a.length - .06 || predicted >= -a.length;
            if (overlap && ((a.gap < 0 && v > 17 && a.closing < 4.) || abs(a.gap) < a.length + 1.6 ||
                            (a.gap > 0 && a.gap - .46 * a.closing < a.length + 1.3))) {
                double guard = a.width + (a.gap < 0 ? .95 : .53);
                double px = lim(a.x + .27 * a.dx, room);
                if (x - a.x > 1.05)
                    lo = max(lo, px + guard);
                if (x - a.x < -1.05)
                    hi = min(hi, px - guard);
            }
        }
        // Count sustained time in another car's wake, letting the estimate
        // decay between corners. A single pass cannot trigger a pit stop.
        bool queued = false;
        for (const auto &a : nearby)
            if (a.gap > 0 && a.gap < max(18., v * 1.15) && !a.corridor && a.speed > 6.)
                queued = true;
        blocked = clamp(blocked + (queued && !caution ? .1 : -.072), 0., 55.);
        if (!pass || (target && target->gap + 8 < pass->gap))
            pass = target;
        bool canPass = pass && !caution && !protectedLine;
        double normal = map.point(line, s + .6 * v).x;
        // Avoid starting a dive around the outside if the lead car will
        // occupy the apex through a very tight or narrow corner.
        double bend = 0;
        if (pass && pass->gap > pass->length + .65) {
            for (double d = 0; d < max(36., v * 1.4); d += 4)
                bend = max(bend, abs(map.road[map.index(s + d)].k));
            if (bend > .049 || (bend > .029 && room < 3.55)) {
                canPass = false;
                // On a very narrow apex a gap today gives no guarantee
                // that the whole car will fit a few ticks from now.
                double space = pass->gap - pass->length;
                if (space < max(19., v * .56))
                    limit = min(limit, max(3., pass->speed + 1.15 * (space - 2.65)));
            }
        }
        double request = normal;
        bool active = false;
        followLine = 0;
        if (yield && !protectedLine && (!caution || give >= 0) &&
            (give >= 0 || (v > 24 && abs(r.k) < .004 && yield->gap > -1.05 * v))) {
            // A single committed yielding lane. Never chase a car's moves from in front.
            if (yielding != yield->id) {
                side = x > yield->x + .6 ? 1 : x < yield->x - .6 ? -1 : x >= 0 ? 1 : -1;
                yielding = yield->id;
            }
            request = side * min(3.8, room);
            active = true;
            focus = -1;
            if (give < 0 && (abs(x - yield->x) > yield->width + .4 || yield->gap < -10))
                limit = min(limit, max(10., yield->speed - 3.));
        } else {
            yielding = -1;
            if (canPass) {
                auto &a = *pass;
                if (a.id != focus) {
                    double best = 1e9;
                    for (int sign : {-1, 1}) {
                        double centre = a.x + .28 * a.dx;
                        double aim = lim(centre + sign * (a.width + 1.18), room);
                        if ((aim - centre) * sign < a.width + .38 || aim < lo - .2 || aim > hi + .2)
                            continue;
                        if (abs(x - a.x) > 1.7 && a.gap < 12 && (x - a.x) * sign < 0)
                            continue;
                        double cost = .76 * abs(aim - x) + .35 * abs(aim - normal);
                        // Don't commit to a narrowing strip between another
                        // car and the wall at the end of a straight.
                        double corridor = room - sign * (a.x + .65 * a.dx);
                        cost += 3. * max(0., a.width + 1.25 - corridor);
                        for (auto &b : nearby)
                            if (b.id != a.id && b.gap > -10 && b.gap < a.gap + 8 &&
                                abs(b.x - aim) < b.width + .55)
                                cost += 12;
                        if (cost < best) {
                            side = sign;
                            best = cost;
                        }
                    }
                    focus = best < 12 ? a.id : -1;
                }
                if (focus >= 0) {
                    double width = a.width + 1.14 + sideGap;
                    double aim = lim(a.x + .32 * a.dx + side * width, room);
                    if ((aim - a.x) * side >= a.width + .2 || a.gap < 8) {
                        request = aim;
                        active = true;
                        // A rival following the same bend will move with
                        // the line. Hold the gap relative to their path,
                        // rather than aiming at a point they already left.
                        Line pt = map.point(line, s + a.gap);
                        relativeLane = a.x - pt.x + side * width;
                        followLine = .78 * blend((3.6 - abs(a.x - pt.x)) / 2.8) *
                                     blend((8. - abs(a.dx - a.speed * sin(pt.theta))) / 6.);
                    }
                }
            } else
                focus = -1;
        }
        for (const auto &a : nearby) {
            if (a.gap <= 0)
                continue;
            double closing = max(0., a.closing);
            double space = a.gap - a.length;
            double dt = clamp(max(0., space) / max(2., closing), .16, .54);
            double separation = x - a.x;
            double sideRoom = room - copysign(1., separation) * (a.x + .48 * a.dx);
            if (a.gap > a.length - .3 && a.gap < a.length + 4. && sideRoom < a.width + .38 &&
                abs(separation) < a.width + 1.4) {
                limit = min(limit, max(0., a.speed - 2.5 + .5 * space));
            }
            bool clear = abs(separation) > a.width + .37 &&
                         separation * (separation + dt * (u - a.dx)) > abs(separation) * (a.width + .16);
            // Under braking the leader may use its full grip for several
            // more ticks. Compare stopping distances, accounting for the
            // delay before our own braking force can build up.
            // Do not extrapolate a lead car through the wall when both
            // cars are already near the outside of a braking zone.
            double toCorner = lim(a.x + .37 * a.dx, room);
            bool converge = abs(x + .37 * u - toCorner) < a.width + .73;
            if (a.braking > 6. && space > 0 && space < max(21., .66 * v) &&
                (!clear || (space > 2. && converge))) {
                double decel = min(41., 17. + .0042 * v * v);
                double available = max(0., space - 2.1 - .083 * v);
                limit = min(limit, sqrt(sq(a.speed) + 2 * decel * available));
            }
            if (caution && a.gap < max(20., v * 1.4)) {
                limit = min(limit, max(0., a.speed + .9 * (a.gap - a.length - 2.)));
            }
            if (closing > 4. && space > 0 && space < max(27., v * 1.45)) {
                // Slow corners can absorb the entire gap during braking.
                // Plan for a lead car taking the turn slowly before we
                // cut across its path, even when initially offset.
                double peak = 0;
                for (double d = 0; d < a.gap + max(22., v * .54); d += 4.)
                    peak = max(peak, abs(map.road[map.index(s + d)].k));
                if (map.narrow && closing > 13. && a.braking > 3.5) {
                    // When an offset leader is slowing into a narrow turn,
                    // it may cross our line at the apex. Allow for steering
                    // and for downforce lost as both cars slow down.
                    double ahead = peak;
                    for (double d = a.gap + max(22., v * .54); d < a.gap + v; d += 4.)
                        ahead = max(ahead, abs(map.road[map.index(s + d)].k));
                    if (ahead > .027 || (ahead > .011 && room < 4.4)) {
                        double brake = min(33., 14.7 + .0024 * (.6 * v * v + .4 * sq(a.speed)));
                        limit = min(limit, sqrt(sq(a.speed) + 2 * brake * max(0., space - 2.2 - .12 * v)));
                    }
                }
                if (peak > .038 || (peak > .013 && room < 4.4 && v > 1.40 * a.speed)) {
                    double b = min(32., 13.5 + .0029 * v * v);
                    double left = max(0., space - 1.8 - .13 * v);
                    limit = min(limit, sqrt(sq(a.speed) + 2 * b * left));
                }
            }
            if (clear)
                continue;
            if (space < max(21., .55 * v + closing * .65)) {
                double gapReserve = 1.45 + .215 * closing + min(2.4, 55. * max(0., bend - .026));
                double nextSpeed = a.speed + .108 * clamp(-a.braking, 0., 14.) * blend(space / 1.2);
                double follow = nextSpeed + clamp((space - gapReserve) * 1.28, -10., 30.);
                if (space < .22 * closing + .55 && closing > 0)
                    follow = min(follow, max(a.speed - 2., v - 6.));
                limit = min(limit, max(0., follow));
            }
        }
        // From pole, establish a stable inside lane before the braking
        // zone. The overlap constraints below always take priority.
        if (seat == 0 && !nearby.empty() && !caution && !protectedLine && !yield &&
            s < map.firstApex - 105. && s > -160 && turn < 210) {
            request = map.firstSign * .72 * room;
            active = true;
            followLine = 0;
        }
        if (lo > hi) {
            // The safety buffer may not fit when side by side in a narrow
            // bend. Keep moving on the free edge, braking only for a car
            // in front. Stopping for a car behind would deadlock both.
            request = lo > room ? room : hi < -room ? -room : lim(x, room);
            active = true;
        } else if ((lo > -room || hi < room) && (request < lo || request > hi)) {
            request = clamp(request, lo, hi);
            active = true;
            followLine *= .4;
        }
        if (protectedLine) {
            weight = 0;
            hold = 0;
            focus = -1;
            return;
        }
        if (active) {
            hold = 2;
            lane = weight < .1 ? request : lane + lim(request - lane, 1.45);
            weight = min(1., weight + .32);
        } else if (hold > 0)
            --hold;
        else
            weight = max(0., weight - .135);
        lane = lim(lane, room);
    }
    // Fit a short, drivable line through a pass and back to the original
    // racing line. The first two points constrain position and heading.
    // The last two clamp the join. Penalise curvature in between, with
    // extra terms for lateral clearance and proximity to the track edge.
    vector<Line> manoeuvre;
    int recovery = 0;
    const vector<Line> &route(const Circuit &map, const vector<Line> &base, double s, double x, double v,
                              double u, bool protectedLine) {
        if (protectedLine)
            recovery = 0;
        if (weight > 0)
            recovery = map.road[map.index(s)].half < 5.9 ? 16 : 38;
        else if (recovery > 0) {
            --recovery;
            Line p = map.point(base, s);
            if (abs(x - p.x) < .38 && abs(u - v * sin(p.theta)) < 1.)
                recovery = 0;
        }
        if (!recovery)
            return base;
        constexpr int m = 118;
        double h = map.h;
        int first = map.index(s) - 1;
        auto cell = [&](int j) { return map.at(first + j); };
        double y[m], kt[m], goal[m], w[m], diag[m], sub[m], out[m], edge[m];
        double heading = lim(u / max(7., v), .55);
        double slope = heading / sqrt(1 - heading * heading) * max(.8, 1 - map.road[cell(1)].k * x);
        double d0 = -h - (s / h - floor(s / h)) * h;
        double approach = clamp(v * approachTime, 7.1, 21.);
        double returning = clamp(v * .5, 13., 42.);
        double reg = sq(sq(h / returning));
        for (int j = 0; j < m; ++j) {
            auto &r = map.road[cell(j)];
            const auto &p = base[cell(j)];
            double distance = d0 + j * h;
            edge[j] = r.half - 1.29;
            kt[j] = r.k * h * h;
            double traffic = weight * (1 - blend((distance - max(35., v * .86)) / 56.));
            double aim = mix(lane, p.x + relativeLane, followLine);
            goal[j] = mix(p.x, lim(aim, edge[j]), traffic);
            w[j] = mix(reg, sq(sq(h / approach)), traffic);
            if (j <= 1) {
                goal[j] = x + distance * slope;
                w[j] = 1e5;
            } else if (j >= m - 3) {
                goal[j] = p.x;
                w[j] = 1e5;
            }
            y[j] = goal[j];
        }
        for (int it = 0; it < 5; it++) {
            bool clear = true;
            for (int j = 0; j < m; j++) {
                double b = goal[j] * w[j], d = w[j] + 6;
                b += 2 * kt[j] - (j > 0 ? kt[j - 1] : 0) - (j < m - 1 ? kt[j + 1] : 0);
                if (j >= 2 && abs(y[j]) > edge[j]) {
                    double k = .14;
                    b += k * copysign(edge[j], y[j]);
                    d += k;
                    clear = false;
                }
                if (j >= 2) {
                    d -= 1 / diag[j - 2];
                    b -= out[j - 2] / diag[j - 2];
                }
                if (j >= 1) {
                    double l = -4 - sub[j - 1];
                    sub[j] = l / diag[j - 1];
                    d -= l * sub[j];
                    b -= sub[j] * out[j - 1];
                } else
                    sub[j] = 0;
                diag[j] = d;
                out[j] = b;
            }
            if (it > 0 && clear)
                break;
            for (int j = m - 1; j >= 0; --j) {
                y[j] = out[j] / diag[j];
                if (j + 1 < m)
                    y[j] -= sub[j + 1] * y[j + 1];
                if (j + 2 < m)
                    y[j] -= y[j + 2] / diag[j];
            }
        }
        manoeuvre = base;
        double angle = 0, scale = 1;
        for (int j = 0; j < m - 1; ++j) {
            double slope = (y[j + 1] - y[j]) / h;
            double metric = max(.8, 1 - .25 * (kt[j] + kt[j + 1]) * (y[j] + y[j + 1]) / (h * h));
            double a = atan2(slope, metric), q = hypot(slope, metric);
            if (j >= 1) {
                double f = .5 * (q + scale);
                manoeuvre[cell(j)] = {y[j], .5 * (angle + a), (kt[j] / (h * h) + (a - angle) / h) / f, f};
            }
            angle = a;
            scale = q;
        }
        return manoeuvre;
    }
};

struct Command {
    double pedal = 0, wheel = 0;
    int boost = 0, pit = 0, intent = 1;
};
struct Driver {
    Circuit map;
    Traffic traffic;
    Car car;
    Tyre tyre;
    Tuning t;
    string output;
    bool q = false, wet = false, multi = false;
    int seat = 0, laps = 0, soft = 0;
    struct Stint {
        int lap, compound;
    };
    vector<Stint> stints;
    double s = 0, x = 0, v = 0, u = 0, damage = 0, wake = 0;
    void start(Json o) {
        map.init(o, t);
        if (!map.n)
            return;
        car.init(o);

        map.racing = lap::Plan(map, car, t).run();
        seat = int(o["seat"].num());
        if (seat > 0) {
            traffic.approachTime = .28;
            traffic.sideGap = 1.12;
        }
        laps = int(o["total_laps"].num(1));
        multi = o["car"]["pit"].set();
        q = o["qualifying"].set();
        wet = o["surface"]["raining"].yes();
        soft = int(o["dry_softest"].num(4));
        if (wet)
            stints = {{0, 6}, {laps / 2, 6}};
        else if (laps > 12) {
            // Full races charge actual distance rather than 12-lap wear.
            auto lap = [&](double share) { return int(round(laps * share)); };
            if (soft <= 3)
                stints = {{0, 2}, {lap(.36), 1}, {lap(.64), 2}};
            else if (soft == 4)
                stints = {{0, 2}, {lap(.30), 3}, {lap(.70), 2}};
            else if (map.L > 5450)
                stints = {{0, 2}, {lap(.27), 3}, {lap(.635), 3}};
            else
                stints = {{0, 2}, {lap(.22), 3}, {lap(.50), 3}, {lap(.78), 2}};
        } else if (soft <= 3)
            stints = {{0, 2}, {5, 3}};
        else if (soft == 4)
            stints = {{0, 2}, {4, 3}, {8, 2}};
        else if (seat > 0)
            stints = {{0, 3}, {5, 3}, {9, 2}};
        else
            stints = {{0, 2}, {3, 3}, {7, 3}};
    }

    void survey(Json o) {
        Json pre = o["preview"];
        int i = map.index(s);
        for (int j = pre.i + 1; j < pre.end(); j = Json{j}.end(), i += 5) {
            double z = Json{j}.at(2);
            double bump = abs(z - map.road[map.at(i - 5)].grade) * 102.;
            for (int k = 0; k < 5; k++) {
                auto &r = map.road[map.at(i + k)];
                r.grade = z;
                if (j > pre.i + 1)
                    r.bump = clamp(bump, 0., 1.);
            }
        }
    }
    // Estimate the curvature ceiling and integrate backwards in v^2. Under
    // braking, pitch unloads the rear axle before the total friction circle
    // runs out. Leave a reserve that depends on the remaining lateral load.
    double envelope(const vector<Line> &line, double look, double stop, double limit) const {
        double y = (s + look) / map.h;
        int id = int(floor(y));
        int range = int(330 / map.h);
        double vv = 96 * 96, next = vv;
        // In a clear two-wide start the lateral line is known before the
        // first brake marker. Retain full margin for crowded starts.
        bool opening = seat > 0 && !q && !map.narrow && s < map.firstApex + 140. && !traffic.caution &&
                       traffic.nearby.size() == 1;
        double margin = opening ? .055 : .085;
        for (int j = range; j >= 0; j--) {
            int i = map.at(id + j);
            const auto &r = map.road[i];
            double d = (id + j) * map.h - s;
            const Line &p = line[i];
            double k = abs(p.k);
            double load = (1 - .65 * damage) * (1 - (.13 + t.air) * wake * clamp(1 - d / 120, 0., 1.));
            double mu = car.mu * tyre.lateral(p.k) * (1 - .092 * r.bump);
            auto lateral = [&](double speed2) {
                return mu * (9.81 + load * car.down(speed2, r.bump) * (r.straight ? 1. - t.wind : 1.));
            };
            double ay = lateral(vv), ratio = vv * k / ay;
            double friction = sqrt(max(0., 1. - ratio * ratio));
            double brake = min(46., ay) * (t.braking - t.low * blend((1024. - vv) / 784.)) *
                           min(friction, max(.03, (1 - ratio) * 2.55));
            if (stop < 500 && d <= stop)
                brake *= .9;
            double a = brake + car.resistance(vv, r.grade, false);
            next = vv;
            vv = min(sq(96.), vv + 2 * map.h * p.scale * a);
            double safety =
                (t.lateral - t.warm * blend((510. - s) / 260.) + t.variance * blend((.012 - k) / .009)) *
                (1. - t.pitch * blend((k - .032) / .052)) *
                (1 - margin * traffic.weight * clamp((156 - d) / 80., 0., 1.));
            if (k * vv > ay * safety) {
                double lo = 0, hi = vv;
                for (int b = 0; b < 11; b++) {
                    double mid = .5 * (lo + hi);
                    if (k * mid > safety * lateral(mid))
                        hi = mid;
                    else
                        lo = mid;
                }
                vv = lo;
            }
            if (d >= stop - 4.5 && d < stop + 22)
                vv = min(vv, sq(limit - 1.2));
        }
        return sqrt(max(1., mix(vv, next, y - id)));
    }

    int strategy(Json o) {
        if (!multi)
            return 0;
        auto c = o["car"];
        if (q)
            return c["lane"].str() == "GARAGE" ? 1 : 0;
        if (o["turn"].num() == 0)
            return stints.front().compound;
        if (c["lane"].str() != "TRACK")
            return 0;
        int lap = int(c["lap"].num()), stops = int(c["stops"].num());
        if (lap >= laps)
            return 0;
        if (!wet && laps == 12 && stops == 0 && traffic.blocked > 30. &&
            c["pit"]["entry_distance"].num() < 620) {
            // Escape the train with fresh tyres. Keep the normal, cheaper
            // strategy if clear air returns before reaching pit entry.
            if (soft <= 3 && lap == 4 && c["wear"].num() > .82)
                stints = {{0, 2}, {4, 1}, {7, 2}};
            if (soft == 4 && lap == 3)
                stints = {{0, 2}, {3, 3}, {7, 3}};
        }
        if (wet && stops == 0 && lap == 5 && traffic.blocked > 29. && c["wear"].num() < .731 &&
            c["pit"]["entry_distance"].num() < 360.)
            stints[1].lap = 5;
        if (stops + 1 < int(stints.size())) {
            auto &next = stints[stops + 1];
            // Avoid mirroring a slower car for an entire GP. Advance a stop
            // only after sustained traffic. Do not lengthen the final stint,
            // or move a short soft-tyre stint forward by more than one lap.
            if (laps > 12 && traffic.blocked > 32. && !traffic.caution && stops + 2 < int(stints.size()) &&
                c["pit"]["entry_distance"].num() < 540.) {
                int window = map.narrow && next.compound == 3 && stints.size() >= 4 ? 2 : 1;
                if (lap < next.lap && next.lap - lap <= window)
                    next.lap = lap;
            }
            bool near = lap + 1 == next.lap && c["pit"]["entry_distance"].num() < 420;
            bool worn = c["wear"].num() > .94;
            bool neutral = o["control"]["vsc"].yes() && stops + 2 < int(stints.size());
            if (lap >= next.lap || (near && (worn || neutral)))
                return next.compound;
        }
        return 0;
    }

    bool deploy(Json c, double pedal, double ay, double total) const {
        if (traffic.caution || pedal < .76 || v >= 95.)
            return false;
        double e = c["energy_kj"].num();
        bool attack = c["attack_ticks"].num() > 0;
        double remaining = map.L * laps - s;
        if (q) {
            remaining = map.L - map.sample(s);
            if (c["lap_type"].str() == "OUT" && remaining > 500 && e < 625)
                return false;
        }
        bool finish = remaining < 550;
        if (e < 2 || v < t.threshold || (!attack && !finish && v > t.cutoff))
            return false;
        // A full battery cannot improve an exit while rear lateral force
        // already consumes the available traction. Save it for unwinding.
        double rear = .565 * total;
        double headroom = sqrt(max(0., sq(rear) - sq(.52 * ay)));
        double combustion = car.engine * 960 / (car.mass * max(v, 35.));
        if (headroom < combustion * .98 && e < 755 && !finish)
            return false;
        if (!q && traffic.blocked > 2. && v > 67. && !attack && !finish && e < 270)
            return false;
        return true;
    }

    // Leave in clean air on a shared qualifying circuit. Do not wait
    // behind a stopped queue, or leave too late to start both attempts.
    bool joining = false;
    bool launch(Json o) {
        if (!seat || joining)
            return true;
        int now = int(o["turn"].num());
        if (!now)
            return false;
        Json session = o["qualifying"], cars = o["cars"];
        double first = 0, last = map.L;
        for (int j = cars.i + 1; j < cars.end(); j = Json{j}.end()) {
            Json a{j};
            if (a["lane"].str() == "GARAGE" || a["flag"].str() == "RETIRED")
                continue;
            first = max(first, a["s"].num());
            last = min(last, a["s"].num());
        }
        double lap = map.L / 56. + 8.;
        joining = last >= .69 * map.L || first >= .85 * map.L || now >= int(lap * 10.) ||
                  session["remaining_ms"].num() < (2.6 * lap + 53.) * 1000;
        return joining;
    }

    Command drive(Json o) {
        if (!map.n)
            start(o);
        Json c = o["car"], p = c["pit"];
        Command a;
        if (!map.n)
            return a;
        a.pit = strategy(o);
        if (q && c["lane"].str() == "GARAGE")
            a.intent = launch(o);
        if (multi && c["lane"].str() != "TRACK")
            return a;
        v = c["v"].num();
        s = c["s"].num();
        u = c["lateral_v"].num();
        x = c["left"].num();
        damage = c["aero_damage"].num();
        tyre.read(o);
        survey(o);
        double stop = p["entry_distance"].num(1e6), limit = p["speed_limit"].num(96);
        bool entry = !q && multi && (a.pit || p["requested"].num() || p["mandatory"].num()) &&
                     !p["denial"].set() && stop < 470 && stop > -15;
        bool out = p["phase"].str() == "EXIT_LANE" || p["phase"].str() == "MERGING";
        const auto &nominal = (entry || out) ? map.pits : map.racing;
        if (!entry)
            stop = 1e6;
        const auto &r = map.road[map.index(s)];
        traffic.update(o, map, nominal, entry || out);
        const auto &line = traffic.route(map, nominal, s, x, v, u, entry || out);
        wake = traffic.draft;
        Line here = map.point(line, s);
        double dsdt = v / max(.8, here.scale);
        double preview = s + (t.delay + t.phase * blend((36. - v) / 21.)) * dsdt;
        Line ahead = map.point(line, preview);
        double target = envelope(line, dsdt * t.brakeDelay, stop, limit);
        if (&line != &nominal && (traffic.weight > .05 || r.half < 5.9)) {
            double ref = envelope(nominal, dsdt * t.brakeDelay, stop, limit);
            if (r.half < 5.9)
                target = min(target, ref * 1.014);
            if (ref < 38.)
                target = min(target, ref * (.95 + .12 * blend((ref - 20.) / 18.)));
        }
        if (out && map.sample(s) < map.solid + 2)
            target = min(target, map.exitCap * sqrt(min(1., tyre.rear)));
        if (entry && stop < 6)
            target = min(target, limit - 1.2);
        target = min(target, traffic.limit);
        double vv = v * v;
        double vel = max(6., v);
        double course = asin(lim(u / vel, 1.));
        double err = here.x - x;
        double corr = lim((t.kp + traffic.weight * 2.2) * err +
                              (t.kd + traffic.weight * .85) * vel * (here.theta - course),
                          17.);
        double beta = course - c["yaw"].num(), yawRate = c["yaw_rate"].num();
        double mu = car.mu * (tyre.front + tyre.rear) * .5 * (1 - .09 * r.bump);
        double total = mu * (9.81 + (1 - .65 * damage) * (1 - .12 * wake) * car.down(vv, r.bump));
        double ay = lim((vv + t.accel * v * c["ax"].num()) * ahead.k + corr, .98 * total);
        if (!entry && !out && multi)
            for (auto &a : traffic.nearby) {
                if (!a.corridor || a.gap < -16. || a.gap > max(23., .92 * v))
                    continue;
                double side = a.corridor;
                // Give a car emerging from the pits the complete protected
                // strip, including the width of our inside tyres. Cover the
                // steering actuator delay before the gap closes.
                double safe = min(map.exitInner, side * a.x - a.width) - 1.58;
                double q = .68;
                double y = side * (x + u * q);
                if (y > safe && side * u > -.22) {
                    double road = vv * map.road[map.index(s + .12 * dsdt)].k;
                    double cap = min(.5 * total, side * road) + 2 * (safe - y) / (q * q);
                    ay = side * lim(min(side * ay, cap), .98 * total);
                }
            }
        if (traffic.recovery && abs(x) > r.half - 2.7) {
            // At the edge an anchored passing line may start outside the
            // available lane. Recover normal velocity before rejoining it.
            double sign = x >= 0 ? 1 : -1;
            double room = r.half - 1.35 - abs(x);
            double outward = sign * u;
            double ceiling = 2 * (room - .40 * outward) / .16;
            if (ceiling < 0) {
                double target = sign * vv * map.road[map.index(s + .10 * dsdt)].k + ceiling;
                ay = sign * lim(min(sign * ay, target), .98 * total);
            }
        }
        double rate = ay / vel;
        double betaTarget =
            3.4 * car.share * rate / vel - ay / (15 * total) + t.beta * c["ax"].num() * rate / (vel * 12.);
        double diff = beta - betaTarget;
        double wheel = 3.4 * rate / vel + .082 * (rate - yawRate) +
                       clamp(.34 + 12 * (abs(diff) - .035), .34, 1.) * diff;
        a.wheel = lim(wheel, .55);
        double resist = car.resistance(vv, r.grade, r.straight) + sq(ay) / (15 * total);
        double demand = (target - v) * 9.3 + resist;
        double thrust = min((car.engine + car.motor) * 1000 / (car.mass * max(35., v)), total * .55);
        a.pedal = lim(demand / (demand >= 0 ? thrust : min(46., total)), 1.);
        if (v > 10) {
            Balance model;
            double grip = car.mu * (1 - .09 * r.bump);
            double g = grip * (9.81 + car.down(vv, r.bump) * (1 - .65 * damage) * (1 - .12 * wake));
            double force = a.pedal * (a.pedal > 0 ? thrust : min(46., total));
            if (force > 0)
                force = min(force, sqrt(max(0., sq(.54 * total) - sq(c["fy_rear"].num()))));
            model.init(c, car, tyre, v, grip, g, force, beta, yawRate);
            double angle = model.steer(rate, betaTarget, t.feedback, t.stiffness);
            a.wheel = mix(a.wheel, angle, blend((v - 10) / 5));
        }
        a.boost = deploy(c, a.pedal, ay, total);
        return a;
    }
    const char *respond(string_view raw) {
        tokens.clear();
        size_t pos = 0;
        while (pos < raw.size() && raw[pos] <= ' ')
            ++pos;
        if (pos == raw.size())
            return "D 0 0 0 0";
        Json o{parse(raw, pos)};
        Command a = drive(o);
        char buf[96];
        if (q)
            snprintf(buf, sizeof buf, "D %.7f %.8f %d %d %d", a.pedal, a.wheel, a.boost, a.pit, a.intent);
        else
            snprintf(buf, sizeof buf, "D %.7f %.8f %d %d", a.pedal, a.wheel, a.boost, a.pit);
        output = buf;
        return output.c_str();
    }
};

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    tokens.reserve(20000);
    Driver bot;
    string line;
    while (getline(cin, line))
        if (!line.empty())
            cout << bot.respond(line) << '\n' << flush;
    return 0;
}
