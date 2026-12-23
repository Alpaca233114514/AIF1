// Zenith Hybrid S1 | Grip-20, direct-1
// Adapted from https://arena.meowllm.top/api/rank/games/aif1/spec (ed8bc9c0)
// and https://github.com/Alpaca233114514/AIF1 tracks/drivers/{free.py,nova19.cpp}
// Alpaca233114514, Apache-2.0. Modified line, speed envelope, traffic and stint strategy.
#include <algorithm>
#include <charconv>
#include <cmath>
#include <cstdio>
#include <iostream>
#include <string>
#include <string_view>
#include <vector>
using namespace std;

// ---------- 读一行 JSON：每个记号知道自己的子树到哪里结束，按名字取字段 ----------
struct Token { string_view text; int next; };
static vector<Token> tokens;
static int parse(string_view s, size_t& p) {
    const int i = int(tokens.size());
    const size_t start = p;
    tokens.push_back({});
    if (s[p] == '{' || s[p] == '[') {
        ++p;
        while (p < s.size() && s[p] != '}' && s[p] != ']') {
            if (s[p] == ':' || s[p] == ',' || s[p] <= ' ') ++p;
            else parse(s, p);
        }
        ++p;
    } else if (s[p] == '"') {
        for (++p; p < s.size() && s[p] != '"'; ++p)
            if (s[p] == '\\') ++p;
        ++p;
    } else {
        while (p < s.size() && s[p] != ',' && s[p] != '}' && s[p] != ']' && s[p] > ' ') ++p;
    }
    tokens[size_t(i)] = {s.substr(start, min(p, s.size()) - start), int(tokens.size())};
    return i;
}
struct Json {
    int i = -1;
    bool has() const { return i >= 0 && tokens[size_t(i)].text != "null"; }
    int end() const { return i < 0 ? 0 : tokens[size_t(i)].next; }
    Json operator[](string_view key) const {
        for (int j = i + 1; i >= 0 && j + 1 < end(); j = tokens[size_t(j) + 1].next) {
            const auto t = tokens[size_t(j)].text;
            if (t.size() == key.size() + 2 && t.substr(1, key.size()) == key) return {j + 1};
        }
        return {};
    }
    double num(double fallback = 0) const {
        if (i < 0) return fallback;
        const auto t = tokens[size_t(i)].text;
        double x = fallback;
        from_chars(t.data(), t.data() + t.size(), x);
        return x;
    }
    bool is(string_view s) const {
        return i >= 0 && tokens[size_t(i)].text.size() == s.size() + 2 && tokens[size_t(i)].text.substr(1, s.size()) == s;
    }
    vector<Json> items() const {
        vector<Json> out;
        for (int j = i + 1; i >= 0 && j < end(); j = tokens[size_t(j)].next) out.push_back({j});
        return out;
    }
};

static double lim(double x, double bound) { return clamp(x, -bound, bound); }

struct Driver {
    vector<double> line, bendK;
    int rival = -1, side = 0;
    bool rainPlan = false;
    int n = 0;
    double length = 0, ds = 0, exit_cap = 96;
    vector<double> k;
    vector<vector<double>> wide, compact;
    bool attacking = false, longFirstStint = false;
    static constexpr double factors[4] = {.72, .86, 1., 1.12};

    void init(Json o) {
        for (Json row : o["layout"].items()) k.push_back(row.items()[0].num());
        n = int(k.size());
        length = o["length"].num();
        ds = length / n;
        line.assign(n,0.);
        bendK.resize(n);
        const Json track = o["track"];
        // 排位使用全宽走线，正赛按中心线曲率制动，留出避让空间。
        // Plan a wide qualifying line and reserve lateral room for race traffic.
        const bool qualifying = o["qualifying"].has();
        const bool tight = track.is("barcelona") || track.is("suzuka");
        const int span = (tight || track.is("shanghai") || track.is("monza")) ? 2 : 4;
        const double w = (tight || track.is("monaco")) ? 1. : .985;
        planLine(span, w);
        buildProfile(wide, bendK);
        if (!qualifying) buildProfile(compact, k);
        setupExit(o);
    }

    void buildProfile(vector<vector<double>>& profile, const vector<double>& curvature) {
        for (double f : factors) {
            vector<double> table(size_t(n), 0.);
            double v2 = 96. * 96.;
            for (int j = n + int(450 / ds); j > 0; --j) {
                const size_t i = size_t((j - 1) % n);
                const double c = fabs(curvature[i]), cap = 19.6 * f / max(.0001, c - .00244 * f);
                const double used = min(.99, c * v2 / (19 + .003 * v2));
                const double brake = min(30., 13.6 + .0025 * v2) * f * sqrt(max(.25, 1. - used * used));
                v2 = table[i] = min({cap, 96. * 96., v2 + 2 * ds * brake});
            }
            profile.push_back(table);
        }
    }

    void setupExit(Json o) {
        const Json g = o["car"]["pit"]["geometry"];
        for (int i = int(g["handoff"].num() / ds); g.has() && i < min(n, int(g["solid"].num() / ds) + 4); ++i)
            if (fabs(k[size_t(i)]) > .045) exit_cap = 14.;
    }

    // 由粗到细均衡邻段曲率。 Relax curvature on progressively finer grids.
    void planLine(int span, double w) {
        for (int step : {16,8,4,2,1}) {
            double h=step*ds;
            vector<double> base(n);
            for(int i=0;i<n;i++){
                double a=0;
                for(int j=1-step;j<step;j++) a+=k[(n+i+j)%n]*(step-abs(j));
                base[i]=a*ds*ds;
            }
            auto curveAt=[&](int i){return base[i]+line[(i+step)%n]+line[(i+n-step)%n]-2*line[i];};
            for(int rep=0;rep<60;++rep) for(int i=0;i<n;i++) {
                double mid=line[i]+(2*curveAt(i)-w*(curveAt((i+step)%n)+curveAt((i+n-step)%n)))/(4+2*w);
                double bound=4.0;
                line[i]=lim(mid/(1.+h*h*.000002),bound);
            }
        }
        for(int r=0;r<2;r++){
            auto old=line;
            for(int i=0;i<n;++i){
                line[i]=0;
                for(int j=-span;j<=span;j++) line[i]+=old[(n+i+j)%n]/(2*span+1);
            }
        }
        for(int i=0;i<n;i++){
            double z=1.-k[i]*line[i];
            bendK[i]=k[i]/max(.7,z)+(line[(i+1)%n]+line[(i+n-1)%n]-2*line[i])/(ds*ds*z*z);
        }
    }

    struct Nearby { double gap, left, speed; bool lapping; };
    double lastAim = 0;
    bool planning = false;
    int recoveryTicks = 0;
    double previousYawRate = 0;

    // 只搜索短时车流冲突。 Roll out lateral targets and lift levels over the next 1.6 seconds.
    void choose(const vector<Nearby>& cars, double x, double vx, double v, double half,
                double lo, double hi, bool yield, double& aim, double& speed) {
        double best = 1e20, chosen = aim, limit = speed;
        for (double target : {aim, x, -3.6, -1.8, 0., 1.8, 3.6}) {
            target = clamp(target, lo, hi);
            for (double lift : {0., 2.5, 5.}) {
                const double cap = lift ? min(speed, v-lift) : speed;
                double y=x, dy=vx, u=v, distance=0.;
                double score = .28*abs(target-aim) + .22*abs(target-x) + .25*lift;
                if (planning) score += .6*abs(target-lastAim);
                for (int step=1;step<=16;++step) {
                    const double t = .1*step;
                    dy += .1*lim(4.4*(target-y)-4.2*dy, 11.);
                    y += .1*dy;
                    u += .1*clamp((cap-u)*2., -10., 5.);
                    distance += .1*u;
                    score += 8.*max(0.,abs(y)-half+1.5);
                    for (const auto& car : cars) {
                        const double ds = car.gap + car.speed*t - distance;
                        const double dx = abs(y-car.left);
                        const double overlap = max(0., 1.-abs(ds)/8.);
                        score += overlap * (6.*max(0.,3.3-dx) + 50.*max(0.,2.15-dx));
                        if (yield && car.lapping && step==16)
                            score += .6*max(0.,8.-ds) + .9*max(0.,3.5-dx);
                    }
                }
                if (score < best) { best=score; chosen=target; limit=cap; }
            }
        }
        aim=chosen;
        speed=limit;
        lastAim=aim;
    }

    string drive(Json o) {
        const Json c = o["car"], pit = c["pit"];
        const bool q = o["qualifying"].has(), on_track = c["lane"].is("TRACK");
        const Json track = o["track"];
        const bool narrow = track.is("monaco"), longStraight = track.is("monza");
        const bool oneStop = track.is("suzuka") || track.is("silverstone") || track.is("barcelona") || track.is("miami");
        const double lap = c["lap"].num(), stops = c["stops"].num();
        // 后排硬胎长跑错开中胎车流。 Offset the first stop on circuits with a viable seven-lap hard stint.
        const bool offset = track.is("barcelona") || track.is("miami");
        if (!q && !o["turn"].num()) longFirstStint = offset && c["s"].num() < -16;
        int tyre = 0;
        if (q) tyre = c["lane"].is("GARAGE") ? 1 : 0;
        else if (!o["turn"].num()) tyre = oneStop && !longFirstStint ? 2 : 3;
        else if (on_track) {
            if (!stops && lap >= (longFirstStint ? 7 : oneStop ? 5 : 4)) tyre = oneStop && !longFirstStint ? 3 : 2;
            if (!oneStop && stops == 1 && lap >= 8) tyre = 3;
        }
        const Json surface = o["surface"], stock = c["available_sets"];
        const bool wet = c["compound"].is("WET");
        const double water = max({surface["local"].num(), surface["ahead_100"].num(), surface["ahead_300"].num()});
        if (!q && on_track && surface["version"].is("surface-3")) {
            // 预报与积水使用不同换胎阈值。 Hysteresis prevents repeated tyre changes.
            double rain = 0;
            for (auto key : {"rain", "rain_60", "rain_120"}) {
                auto cells = surface[key].items();
                double sum = 0;
                for (Json cell : cells) sum += cell.num();
                if (!cells.empty()) rain = max(rain, sum / cells.size());
            }
            const double depth = surface["water"].num();
            if (wet) {
                rainPlan = true;
                tyre = 0;
                if (lap < 12 && depth < .22 && rain < 9) tyre = stock["HARD"].num() ? 3 : 2;
                else if (lap < 12 && c["wear"].num() > .51 && stock["WET"].num()) tyre = 6;
            } else if ((depth > .22 || rain > 23) && stock["WET"].num() && lap < 12) {
                tyre = 6;
            } else if (rainPlan) {
                tyre = 0;
                if (lap < 12 && c["wear"].num() > .69) tyre = stock["HARD"].num() ? 3 : 2;
            }
        }
        double pace = track.is("shanghai") ? .982 : track.is("suzuka") ? .996 :
                      track.is("barcelona") ? .986 : 1.012;
        if (narrow) pace = q ? .9724 : .965;
        if (longStraight) pace = q ? 1.01 : 1.075;
        if (q) {
            // 避开首批车流，给两次飞驰圈留出时间。 Leave a gap behind the initial qualifying train.
            if (c["lane"].is("GARAGE") && o["turn"].num()<550) return "D 0 0 0 1 0";
            pace += (track.is("barcelona") || track.is("suzuka")) ? -.018 : .004;
        } else {
            pace -= .12*max(0.,c["wear"].num()-.46);
        }
        if (!on_track) {
            recoveryTicks = 0;
            previousYawRate = 0;
            return answer(0, 0, 0, tyre, q);
        }

        const double v = c["v"].num(), x = c["left"].num(), s = c["s"].num(), side_v = c["lateral_v"].num(), yaw = c["yaw"].num();
        const double wear = c["wear"].num(), half = o["halfWidth"].num();
        const double pos = fmod(s + length, length);
        const double u = (s + .155 * v) / ds;
        const auto at = [&](double t) { return size_t(((int(floor(t)) % n) + n) % n); };
        const size_t i = at(u), i2 = at(u + 1);
        const double curve = k[i] + (u - floor(u)) * (k[i2] - k[i]);
        const double grip = 1. - .36 * c["aero_damage"].num() - .07 * wear - .65 * max(0., wear - .65);
        const double level = clamp((grip - .72) / .14, 0., 2.99);
        const size_t j = size_t(level);
        // 直道上用两个距离阈值避免频繁切线。 Hysteresis keeps the path stable in a pack.
        const auto field = o["cars"].items();
        const bool straightRoad = fabs(curve)<.0015 && fabs(k[at(u+.45*v/ds)])<.002;
        const bool silverstone = track.is("silverstone");
        const bool cautiousRain = silverstone || longStraight;
        if (!q && straightRoad) {
            double clear = length;
            int index = 0;
            for (Json car : field) {
                if (index++ == int(o["seat"].num()) || !car["lane"].is("TRACK") ||
                    car["flag"].is("BLACK") || car["flag"].is("RETIRED")) continue;
                double gap = fmod(car["s"].num()-s+100*length,length);
                if (gap > length-10.) gap=0;
                clear=min(clear,gap);
            }
            const bool dry = !wet && water < .01 && surface["water"].num()<.005;
            const bool shorterGap = longFirstStint || track.is("miami") || narrow;
            const double room = shorterGap ? (attacking ? 65. : 110.) : (attacking ? 85. : 145.);
            // 迈阿密长距离硬胎末段保留转向余量。 Ease off on worn hards in Miami.
            const bool wornHard = track.is("miami") && c["compound"].is("HARD") && wear>.58;
            attacking = dry && !wornHard && !longStraight && !silverstone && clear > room && c["aero_damage"].num()<.035
                && pit["phase"].is("RACING") && c["race_flag"].is("GREEN");
        }
        if (pit["phase"].is("EXIT_LANE")) attacking = false;
        const bool wideLine = q || attacking;
        const auto& profile = wideLine ? wide : compact;
        if (attacking) {
            pace = narrow ? .9724 : pace + .12*max(0.,wear-.46);
            pace -= (narrow ? .008 : .022) + .12*max(0.,wear-.46) + .14*max(0.,wear-.48);
        }
        if (narrow && pos>1000 && pos<1410) pace *= .84;
        double speed = pace * sqrt((1 - level + double(j)) * profile[j][i] + (level - double(j)) * profile[j + 1][i]);
        const size_t ahead = at(u + .27*v/ds);
        // 出弯预瞄仅用于提前给油。 Preview acceleration without delaying braking.
        const double future = pace*sqrt((1-level+j)*profile[j][ahead]+(level-j)*profile[j+1][ahead]);
        speed += clamp(future-speed,0.,4.5);
        if (wet) speed = min((cautiousRain ? .71 : .77) * speed, ((cautiousRain ? 55. : 57.) - 32.*wear)/sqrt(max(.1, water)));
        else if (water > .012) {
            // 干胎进入局部积水前平滑减速。 Ramp down on slicks before a wet patch.
            const double caution = min(1., (water-.012)/.045);
            const double loss = cautiousRain ? .078 + .39*water : .059 + .385*water;
            speed = min(speed * (1. - caution*loss), (cautiousRain ? 20. : 21.) / sqrt(water));
        }

        double aim = wideLine ? line[at(s/ds)] : (narrow ? .65 : 1.9)*tanh(k[at((s+.52*v)/ds)]*200);

        // 并排时保留横向空间。 Hold a corridor while side by side.
        const bool canPlan = !q && v>20 && water<.02 && straightRoad && !wet &&
            c["race_flag"].is("GREEN") && !c["vsc_reference"].has() && pit["phase"].is("RACING");
        vector<Nearby> nearby;
        bool yield = false, conflict = false;
        double lo = 1.6-half, hi = half-1.6;
        const double ideal = aim;
        double margin = 0.;
        bool emergency = false;
        bool held = false;
        int seat = 0;
        for (Json other : field) {
            if (seat++ == int(o["seat"].num()) || !other["lane"].is("TRACK") || other["flag"].is("BLACK") || other["flag"].is("RETIRED")) continue;
            const double gap = fmod(other["s"].num() - s + 100 * length, length), ox = other["left"].num();
            const double rel = gap > length/2 ? gap-length : gap;
            const double closing = v-other["v"].num(), dx=x-ox;
            if (canPlan && rel > -80 && rel < 85) {
                const bool lapping = c["blue_for"].has() && int(c["blue_for"].num()) == seat-1;
                nearby.push_back({rel,ox,other["v"].num(),lapping});
                yield |= lapping && rel > -max(18.,-2.*closing+10.);
                conflict |= rel>5 && closing>4 && rel<8+1.25*closing && fabs(dx)<3.;
            }
            if (rel < -7 || rel > max(65.,1.65*v)) continue;
            if (!q) {
                const bool pullOut = !longStraight && !silverstone && straightRoad && v>30 && closing>0 && rel>8 && rel<.75*v &&
                                     fabs(k[at(u+1.1*v/ds)])<.003 && !narrow && water<.02;
                if (pullOut || rel < max(12.,.48*v+1.55*closing)) {
                    bool left = fabs(dx)>.65 || rel<8 ? dx>0 : ox<=0;
                    if (left) lo=max(lo,ox+3.05);
                    else hi=min(hi,ox-3.05);
                }
                if (rel>4.7 && fabs(dx)<2.55) {
                    speed=min(speed,other["v"].num()+.92*(rel-6.8-.10*v));
                    if (closing>2 && rel<7+.17*v+1.1*closing) speed=min(speed,v-4.);
                }
                continue;
            }
            const double ov = other["v"].num();
            const double brakeGap = max(0.,v*v-ov*ov)/34.;
            const bool alongside = rel < 7.;
            const bool straight = fabs(curve)<.004 && fabs(k[at(u+1.5*v/ds)])<.006;
            // 超车时固定一侧，避免两车并行时来回变线。 Keep the chosen side until clear.
            if (rival < 0 && straight && v>25 && o["turn"].num()>85 &&
                closing>-.5 && rel>7 && rel<max(32.,.65*v) && !narrow) {
                rival = seat-1;
                side = fabs(dx)>.9 ? (dx>0 ? 1 : -1) : (ox<=0 ? 1 : -1);
            }
            const bool pass = rival==seat-1 && rel<52 && (straight || rel<10);
            held |= pass;
            if (rel > 0 && rel < 15+.65*v)
                margin = max(margin, straight ? 0. : .035);
            if (alongside || pass) {
                bool left = alongside ? dx>0 : side>0;
                if (left) lo=max(lo,ox+3.1);
                else hi=min(hi,ox-3.1);
            }
            // 弯前按相对制动距离留出跟车空间。 Use differential braking distance before committing to a pass.
            if (rel>4.5 && (fabs(dx)<2.8 || (!straight && rel>8))) {
                const double target = 6.8 + (pass ? .07 : .14)*v;
                speed=min(speed,ov+.85*(rel-target));
                if (closing>1 && rel<target+brakeGap+.12*v) {
                    speed=min(speed,v-4.);
                    emergency |= rel<6.+brakeGap+.15*v;
                }
            }
        }
        if (!held) rival = -1;
        aim=lo<=hi ? clamp(aim,lo,hi) : x;
        // 蓝旗让行需留足直道，避免在刹车区并排。 Avoid inviting a pass into the braking zone.
        if (yield) {
            for (double ahead = .6; ahead <= 2.41; ahead += .3)
                if (fabs(k[at(u+ahead*v/ds)])>.004) yield=false;
        }
        const bool search = (yield || conflict) && lo<=hi && fabs(k[at(u+.9*v/ds)])<.005;
        if (search) choose(nearby,x,side_v,v,half,lo,hi,yield,aim,speed);
        planning = search;
        if (fabs(aim-ideal)>.8) margin=max(margin, .035);
        if (fabs(x-ideal)>2.0 || fabs(yaw)>.22) margin=max(margin,.07);
        if (q && margin>0 && fabs(curve)>.002) speed *= 1.-margin;
        if (c["race_flag"].is("YELLOW") || c["race_flag"].is("DOUBLE_YELLOW")) speed = min(speed, 32.);
        if (c["vsc_reference"].has()) speed = min(speed, c["vsc_reference"].num() - 1);
        double follow = 1.;
        if (pit.has()) {
            const double d = pit["entry_distance"].num();
            const bool asked = tyre > 0 || tokens[size_t(max(0, pit["requested"].i))].text == "true" || pit["requested"].num() > 0;
            if (pit["phase"].is("EXIT_LANE")) {
                follow = 0;
                speed = min(speed, narrow ? 10. : q && track.is("silverstone") ? 17. : exit_cap);
                aim = pit["side"].num() * (narrow ? half - 1.04 : min(half - 1.12, .805 * half));
            } else if (asked && d > 0 && d < 280 && !pit["denial"].has()) {
                const double w = min(1., (280 - d) / 175);
                follow = 1-w;
                aim += w * w * (3 - 2 * w) * (pit["side"].num() * min(half - 1.1, pit["min_offset"].num() + 1.3) - aim);
                speed *= 1 - w * (1 - sqrt(max(.6, 1-max(0.,curve*aim))));
                speed = min(speed, sqrt(pow(pit["speed_limit"].num() - .9, 2) + (q ? 24 : 26) * max(0., d - (q ? 11 : 9))));
            }
        }

        // 方向：跟住目标线，同时压住横摆
        const double vel = max(7., v), bend = curve / max(.8, 1 - curve * x);
        // 进站时逐渐退出走线前馈。 Fade path feedforward on pit approach.
        const double tangent = (line[at(s/ds+2)] - line[at(s/ds-2)]) / (4*ds);
        const double correction = bendK[i] - curve / max(.8, 1 - curve*line[i]);
        const double rate = !wideLine ? bend * v + lim(4.4 * (aim - x) - 4.2 * side_v, 13.) / vel
                               : (bend + follow*correction)*v +
                            lim(7.*(aim-x) + 4.8*(follow*tangent*v-side_v), 15.)/vel;
        const double diff = side_v / vel - yaw - (1.77 * rate / vel - rate * v / (15 * (19. + .003 * v * v) * grip));
        double wheel = atan(3.4 * rate / vel) + .08 * (rate - c["yaw_rate"].num()) + lim(.34 + max(0., fabs(diff) - .035) * 12, 1.) * diff;

        // 踏板：刹车给转向留抓地，后轮打滑先收油
        double pedal = lim((speed - v) * (speed > v ? .42 : .28) + .00007 * v * v, 1.);
        int boost = pedal > .7 && v < 88;
        const auto slip = c["slip_ratio"].items();
        double low = 0, spin = 0;
        for (size_t w = 0; w < slip.size(); ++w) { low = min(low, slip[w].num()); if (w >= 2) spin = max(spin, slip[w].num()); }
        if (pedal < 0) {
            double most = min(.62, .32 + .000053 * v * v) * max(.55, 1. - fabs(c["ay"].num()) * .019);
            if (emergency) most=max(most,min(.67,.38+.00006*v*v));
            if (low < -.16) most *= .45;
            pedal = max(pedal, -most);
        } else {
            double most = !wideLine ? min(1., .79 + .006*v) - min(.33, fabs(c["ay"].num())*.017)
                             : min(1., .89 + .006*v) - min(.26, fabs(c["ay"].num())*.010);
            if (spin > .14 || fabs(yaw) > .22) most *= .35;
            pedal = min(pedal, most);
            boost = boost && pedal > .78 && spin < .09;
        }
        // 侧滑超限时提前回正，避免反打过头。 Unwind early as yaw rate reverses during a slide.
        const double yawRate = c["yaw_rate"].num();
        const double error = yawRate - rate, change = yawRate - previousYawRate;
        previousYawRate = yawRate;
        // 横摆对应的加速度超出抓地能力才接管。 Ignore normal steering in tight corners.
        const bool unstable = fabs(yawRate) > 1.35 &&
                              fabs(yawRate)*v > 1.6*(19. + .003*v*v)*grip;
        if (!q && v > 23 && unstable && (fabs(diff) > .15 || (fabs(error) > 1.35 && fabs(diff) > .095)))
            recoveryTicks = 7;
        if (v <= 8) recoveryTicks = 0;
        if (recoveryTicks > 0) {
            --recoveryTicks;
            const double target = atan(3.4*rate/vel) + diff;
            wheel = lim(target - .04*error - (v < 46 ? .22 : .12)*lim(change, 1.), .55);
            pedal = clamp(pedal, -.1, .16);
            boost = 0;
        }
        if (search && yield) boost=0;
        if (wet && pedal > 0) { pedal *= cautiousRain ? .68 : .76; boost = 0; }
        if (!wet && water > .085 && pedal > 0) {
            pedal *= max(.48, 1.-.65*water);
            boost = 0;
        }
        return answer(pedal, lim(wheel, .55), boost, tyre, q);
    }

    static string answer(double pedal, double wheel, int boost, int tyre, bool q) {
        char b[96];
        snprintf(b, sizeof b, q ? "D %.6f %.7f %d %d 1" : "D %.6f %.7f %d %d", pedal, wheel, boost, tyre);
        return b;
    }
};

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    Driver bot;
    string line;
    while (getline(cin, line)) {
        if (line.empty()) continue;
        tokens.clear();
        size_t p = 0;
        const Json o{parse(line, p)};
        if (o["turn"].num() == 0) { bot = Driver{}; bot.init(o); }
        cout << bot.drive(o) << '\n' << flush;
    }
}
