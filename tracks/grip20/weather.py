"""Deterministic, race-clock weather for Grip-20. Unitless water depths are 0..1."""
import json
from math import floor
from random import Random

from direct import DirectRace
from tyres import NAMES, Tyres

VERSION = "surface-3"
CELLS = 64
LANES = 3
WET_DISTANCE = 100.


def unit(x):
    return min(1.,max(0.,x))


def configuration(weather,seed):
    if weather not in ("dry","rain","showers") or type(seed) is not int or not 0<=seed<2**63:
        raise ValueError("dynamic weather requires dry, rain or showers and an unsigned 63-bit seed")
    return dict(version=VERSION,weather=weather,seed=seed)


class Film:
    """One field per race. Rain, drying and tyre displacement update together once per second."""
    def __init__(self,track,length,laps,weather,seed,rules):
        self.config = configuration(weather,seed)
        self.rules = rules
        self.rules.cells_per_m = CELLS/length
        self.removed = [0]*(CELLS*LANES)
        self.declared = False
        self.wet_seconds = 0
        self.second = 0
        if weather=="dry":
            self.start = self.end = 0
            self.refresh(0)
            return
        rng = Random(f"{VERSION}:{track}:{weather}:{seed}")
        broad = weather=="rain"
        # Duration uses the circuit and scheduled distance, never the leader
        # or the number of entrants. A late start cannot move the shower.
        duration = length*laps/52.
        self.start = (-135 if broad and rng.random()<.27 else
                      round(duration*rng.uniform(.06,.18) if broad else duration*rng.uniform(.15,.34)))
        self.end = max(0,self.start)+round(duration*(rng.uniform(.34,.49) if broad else rng.uniform(.12,.24)))
        self.centre = rng.random()
        self.width = rng.uniform(.72,1.) if broad else rng.uniform(.15,.42)
        self.intensity = rng.uniform(.72,1.) if broad else rng.uniform(.34,.66)
        self.drift = rng.choice((-1.,1.))*rng.uniform(.16,.54)
        self.wind = rng.uniform(-.11,.11)
        self.drain = [[rng.uniform(.8,1.14) for _ in range(LANES)] for _ in range(CELLS)]
        for s in range(self.start,0):
            self.update(s)
        self.refresh(0)

    @property
    def depth(self):
        return self.rules.water

    def cloud(self,second,i):
        if second<self.start or second>=self.end:
            return 0.
        t = (second-self.start)/(self.end-self.start)
        centre = self.centre+self.drift*t
        distance = abs((i/CELLS-centre+.5)%1.-.5)
        width = self.width*(.72+.28*min(1.,5.*t,6.*(1.-t)))
        edge = unit((.5*width-distance)/min(.11,width*.25))
        pulse = .8+.2*abs(1.-(t*6.)%2.)
        return self.intensity*pulse*edge*min(1.,(second-self.start)/28.,(self.end-second)/25.)

    def update(self,second):
        if self.end==0:
            return
        wet = 0
        for i,row in enumerate(self.depth):
            rain = self.cloud(second,i)
            for j in range(LANES):
                w = row[j]
                add = .013*rain*(1.-.36*w)*(1.+(j-1)*self.wind)
                drain = self.drain[i][j]*(.00115+.002*w+.003*w*w)*(1.-.7*rain)
                # Integer accumulation makes the field invariant to visit order.
                displacement = min(.045,self.removed[3*i+j]*1.e-6)*w
                row[j] = unit(w+add-drain-displacement)
            wet += sum(row)/3>=.28
        self.removed[:] = [0]*(CELLS*LANES)
        self.wet_seconds = self.wet_seconds+1 if wet>=CELLS//4 else 0
        if self.wet_seconds>=20:
            self.declared = True

    def rain_map(self,sec):
        return tuple(round(100*self.cloud(sec,i)) for i in range(0,CELLS,4))

    def refresh(self,second):
        self.second = second
        self.rain = self.rain_map(second)
        self.forecast = (self.rain_map(second+60),self.rain_map(second+120))
        self.map = tuple(tuple(round(100*w) for w in self.depth[i]) for i in range(0,CELLS,4))
        self.average = round(sum(sum(row) for row in self.depth)/(CELLS*3),5)
        # The wire has a shared map for the whole second, followed by the
        # current car's three samples. Neither the private seed nor the
        # trajectory of another seat belongs in this prefix.
        self.prefix = '"surface":'+json.dumps(self.conditions(),separators=(",",":"))[:-1]+","

    def step(self,turn):
        if turn%10==0:
            self.update(turn//10-1)
            self.refresh(turn//10)

    def sample(self,s,left,width):
        cell = s*self.rules.cells_per_m
        i = floor(cell)
        t = cell-i
        v = min(1.,abs(left)/max(1.,.6*width))
        def lane(k):
            row = self.depth[k%CELLS]
            return row[1]+v*(row[2 if left>0 else 0]-row[1])
        return lane(i)*(1.-t)+lane(i+1)*t

    def passage(self,s,left,width,ds,kind):
        if self.end==0 or ds<=0. or abs(left)>width:
            return
        at = (s+.5*ds)*self.rules.cells_per_m
        i = floor(at)
        t = at-i
        d = min(1.,abs(left)/max(1.,.6*width))
        lane = 2 if left>0 else 0
        amount = ds*self.rules.cells_per_m*(4100 if kind>=5 else 2900)
        for sector,weight in ((i,1.-t),(i+1,t)):
            k = (sector%CELLS)*3
            self.removed[k+1] += round(amount*weight*(1.-d))
            self.removed[k+lane] += round(amount*weight*d)

    def conditions(self):
        # Snapshot copies, so an observation cannot modify another seat or an old frame.
        return dict(version=VERSION,raining=any(self.rain),water=self.average,
                    declared_wet=self.declared,second=self.second,rain=list(self.rain),
                    depth=[list(x) for x in self.map],
                    rain_60=list(self.forecast[0]),rain_120=list(self.forecast[1]))


class WeatherRace(DirectRace):
    pit_codes = DirectRace.pit_codes+("5","6")
    starting_tyres = (1,2,3,5,6)

    def __init__(self,*args,weather,weather_seed,**kwargs):
        super().__init__(*args,**kwargs)
        if not self.refined or self.mode not in ("short","gp") or self.carry is not None:
            raise ValueError("dynamic weather requires a fresh Grip-20 short or GP race")
        self.weather = weather
        self.film = Film(self.track["id"],self.length,self.laps,weather,weather_seed,self.engine.grid.rules)
        for c,stock in zip(self.cars,self.stock):
            stock.extend([0,4,3])
            c["wet_distance"] = 0.

    def make_tyre(self,kind):
        if kind==5:
            return Tyres(kind,name="INTER",spec=(.914,210.,83.,9.))
        if kind==6:
            return Tyres(kind,name="WET",spec=(.80,250.,76.,8.))
        return super().make_tyre(kind)

    def tyre_eligible(self,c):
        return (self.optional_stop or len(set(c["used"]).intersection(NAMES))>=2 or
                (self.film.declared and c["wet_distance"]>=WET_DISTANCE))

    def header(self):
        return dict(super().header(),surface=dict(self.film.config))

    def frame(self):
        return dict(super().frame(),surface=self.film.conditions())

    def _observe(self,i,*,include_preview):
        obs = super()._observe(i,include_preview=include_preview)
        car = obs["car"]
        car["available_sets"].update(INTER=self.stock[i][4],WET=self.stock[i][5])
        surface = obs["surface"] = self.film.conditions() if include_preview else {}
        c = self.cars[i]
        def water(d):
            s = c["s"]+d
            return round(self.film.sample(s,c["left"],self.rows[self.index(s)][7]),5)
        surface.update(local=water(0.),ahead_100=water(100.),ahead_300=water(300.))
        return obs

    def encode(self,i):
        return super().encode(i).replace('"surface":{',self.film.prefix,1)

    def check_entry(self,i,ds,initial=None,old_left=None):
        c = self.cars[i]
        s = c["s"]
        width = self.rows[self.index(s)][7]
        y = self.engine.grid.outputs[i]
        if ds>0. and sum(y.mean_load)>0.:
            kind = self.rubber[i].kind
            self.film.passage(s,c["left"],width,ds,kind)
            if self.film.declared and kind>=5 and sum(y.water)>=4*.18:
                c["wet_distance"] += ds
        super().check_entry(i,ds,initial,old_left)

    def complete_tick(self,previous,yellow,traces=None):
        result = super().complete_tick(previous,yellow,traces)
        self.film.step(self.turn+1)
        return result
