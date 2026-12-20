#include "grip20/power.hpp"
#include <cassert>

using namespace grip20;

// Feed a single substep the same road speed and rear axle state in both revisions.
int main() {
    Machine m{};
    m.mass = 800.;
    m.engine = 620.;
    m.motor = 100.;
    Rules r{};
    double kmh[] = {105,142,177,211,242,274,305,355};
    for (int i=0;i<8;++i) r.shift_speed[i]=kmh[i]/3.6;
    r.shift_rpm=12000.;
    r.idle=3800.;
    r.shift_ms=175.;
    r.coupled=1.;
    for (int gear=1;gear<=8;++gear) {
        double limit=r.shift_speed[gear-1];
        auto sample=[&](double road,double left,double right,double pedal=1.,
                        double hold=0.,int lift=-1) {
            Input a{};
            a.gear=gear;
            a.hold=hold;
            a.speed=road*limit;
            Body b{};
            b.wheel[2].omega=left*limit/Radius;
            b.wheel[3].omega=right*limit/Radius;
            Output out{};
            double load[4]={2500.,2500.,2500.,2500.};
            if (lift>=0) load[lift]=0.;
            powertrain(m,r,a,out,b,load,a.speed,2000.,pedal);
            return a;
        };
        auto up=sample(.98,.996,1.012);
        assert(up.gear==min(8,gear+1));
        if (gear<8) {
            assert(up.shift==150. && up.hold==175.);
            assert(up.from_rpm==11760.);
        } else {
            assert(!up.shift && !up.hold);
        }
        // A single spinning wheel, touchdown, coasting and braking must never
        // initiate an early shift. The nominal speed trigger still works.
        assert(sample(.98,.98,.98).gear==gear);
        assert(sample(.98,.97,1.10).gear==gear);
        assert(sample(.98,1.10,.97).gear==gear);
        assert(sample(.98,1.40,1.40).gear==gear);
        assert(sample(.98,-1.01,-1.01).gear==gear);
        assert(sample(.98,1.01,1.01,1.,0.,2).gear==gear);
        assert(sample(.98,1.01,1.01,1.,0.,3).gear==gear);
        assert(sample(.98,1.01,1.01,0.).gear==gear);
        assert(sample(.98,1.01,1.01,-.2).gear==gear);
        assert(sample(1.01,1.04,1.04,-.2).gear==gear);
        assert(sample(.98,1.01,1.01,1.,25.).gear==gear);
        assert(sample(1.01,.97,.97,0.).gear==min(8,gear+1));
        assert(sample(1.01,1.04,1.04,1.,25.).gear==gear);
        r.coupled=0.;
        assert(sample(.98,.996,1.012).gear==gear);
        r.coupled=1.;
        if (gear>1) {
            double previous=r.shift_speed[gear-2]/limit;
            assert(sample(.79*previous,0.,0.,0.).gear==gear-1);
            assert(sample(.79*previous,0.,0.,-.5).gear==gear);
            assert(sample(.73*previous,0.,0.,-.5).gear==gear-1);
        }
        assert(sample(0.,1.3,1.3).gear==1);
    }
}
