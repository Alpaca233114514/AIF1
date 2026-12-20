"""Weather allocations for Grip-20. Physics and schedule versions are independent."""
from hashlib import sha256
from random import Random
import re
import secrets

from .weather import VERSION, configuration

CUP = "cup-one-rain-1"
LEGACY_CUP = "cup-optional"
LADDER = VERSION+"-ladder-1"


def create():
    return secrets.token_hex(16)


def check_key(key):
    if not isinstance(key,str) or not re.fullmatch("[0-9a-f]{32}",key):
        raise ValueError("invalid weather draw key")


def ladder_weather(roll):
    if type(roll) is not int or not 0<=roll<100:
        raise ValueError("invalid ladder weather roll")
    return "dry" if roll<80 else "showers" if roll<92 else "rain"


def ladder_draw(index,key):
    check_key(key)
    if type(index) is not int or index<0:
        raise ValueError("invalid ladder weather index")
    rng = Random(f"{LADDER}:{index}:{key}")
    return configuration(ladder_weather(rng.randrange(100)),rng.getrandbits(63))


def draw(calendar,key,policy=CUP):
    """Return the public commitment and only the rounds with precipitation."""
    check_key(key)
    if len(calendar)!=len(set(calendar)) or len(calendar)<2 or policy not in (CUP,LEGACY_CUP):
        raise ValueError("invalid season weather inputs")
    identity = f"{VERSION}:{','.join(calendar)}:{key}"
    public = dict(version=VERSION)
    if policy==CUP:
        identity = f"{policy}:{identity}"
        public["policy"] = policy
    public["commitment"] = sha256(identity.encode()).hexdigest()
    rng = Random(identity)
    if policy==CUP:
        return public,{rng.choice(calendar):configuration("rain",rng.getrandbits(63))}
    # Previously sealed seasons keep their original draw and commitment.
    first,second = rng.sample(list(calendar),2)
    rounds = {first:configuration("rain",rng.getrandbits(63))}
    if rng.randrange(2):
        rounds[second] = configuration("showers",rng.getrandbits(63))
    return public,rounds


def conditions(rounds,track,policy):
    # Identical tyre stocks and forecast fields before a rain band comes into range.
    if track in rounds:
        return rounds[track]
    return configuration("dry",0) if policy==CUP else None


def validate(events,calendar,key=None,policy=None):
    if not events:
        return
    if len(events)>len(calendar):
        raise ValueError("unexpected extra season round")
    if key is None and len(events)==len(calendar):
        key = events[-1].get("weather_reveal")
    if not key:
        raise ValueError("season weather audit requires the locked draw")
    if policy is None:
        policy = events[0].get("weather_draw",{}).get("policy",LEGACY_CUP)
    public,rounds = draw(calendar,key,policy)
    for i,event in enumerate(events):
        last = i+1==len(calendar)
        if (event["track"]!=calendar[i] or event.get("mode")!="grand_prix"
                or event.get("weather_draw")!=public or "weather_ticket" in event
                or event.get("surface")!=conditions(rounds,calendar[i],policy)
                or ("weather_reveal" in event)!=last or last and event["weather_reveal"]!=key):
            raise ValueError("season weather draw mismatch")
