"""Package the headless AI kit without local ledgers, submissions or graphics."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import sys
from game import IDS

root = Path(__file__).resolve().parents[1]
files = ["AGENTS.md","CONSTRUCTOR.md","circuit-hd/baku/baku.json","aif1.exe","go.mod","cmd/aif1/main.go","cmd/aif1/main_test.go"]
files += ["rank_cli.py","tracks/rank_local.py","tracks/test_rank_cli.py","tracks/MEOW.md"]
files += ["tracks/drivers/pack.py","tracks/test_impact_review.py","tracks/test_replay_evidence.py","tracks/test_contact_v2.py","tracks/test_service_review.py",
          "tracks/test_pit_impact.py","tracks/test_race_transitions.py","tracks/test_departure.py","tracks/test_pit_entry_limits.py","tracks/grain_probe.py"]
files += ["tracks/"+name for name in (
    "GRIP20.md","bench_grip20.py","arena_export.py","test_grip20.py","test_reverse.py","test_grip20_parts.py",
    "test_grip20_platform.py","test_grip20_weather.py","test_grip20_gearbox.py","test_grip20_contacts.py",
    "test_grip20_gearbox.cpp","test_grip20_links.cpp","test_grip20_kerbs.py",
    "weaving.py","test_weaving.py","blocking_probe.py","BLOCKING.md",
    "defense.py","road_space.py","test_defense.py","test_braking_review.py","test_grid_release.py","test_road_space.py","test_corner_space.py","DEFENSE.md","DRIVING-CODE.md",
    "nomination.py","nomination_probe.py","sport_probe.py","lock_probe.py","stint_probe.py","sport_report.py","test_sport_report.py","test_sport_format.py","SPORT-FORMAT.md",
    "energy_probe.py","energy_report.py","test_energy_weekend.py","ENERGY.md",
    "surface_lab.py","test_tread.py","wet_probe.py","tread_report.py","TREAD.md","surface.py","test_surface.py","multi_probe.py","multi_report.py","MULTI.md","test_countback.py",
    "race_formats.py","blue_flags.py","blue_pairs.py","ers.py","drivers/ers_passer.py","ers_probe.py","ers_grid.py","test_ers.py","test_blue_flags.py","test_blue_pairs.py","test_blue_air.py",
    "slow_driving.py","test_slow_driving.py","test_finish_review.py","test_recording.py","test_verify.py","test_tournament.py",
    "PROTOCOL.md","CONVERGENCE.md","constructor.py","workshop.py","game.py","gearbox.py","test_gearbox.py","test_grip19.py","duels.py","test_duels.py","dynamics.py","physics.py","pit.py","pit_control.py","pit_probe.py","pit_probe.html","pit_replay.py","test_pit_control.py","test_pit.py","bench.py","legacy_physics.py","contacts.py","test_physics.py","steering.py","suspension.py","race.py",
    "grand_prix.py","tyres.py","test_grand_prix.py","test_dynamics.py","test_suspension.py","load_probe.py","physics_audit.py","gp_probe.py","strategy_probe.py","GP.md",
    "league.py","verify.py","guide.py","race_control.py","sporting.py","test_race_control.py","test_game.py","test_budget.py","test_constructor.py",
    "test_flag_passes.py","test_review.py","test_balance.py","arena-aero.js",
    "setup_probe.py","diversity.py","line_probe.py","source/LICENSE.md","source/de-nordschleife.geojson","source/bh-2002.geojson","GP-CIRCUITS.md","test_new_circuits.py",
    "circuits.json","series.json","ladder.py","ladder_rules.py","discipline.py","test_discipline.py","test_ladder.py","LADDER.md",
    "DIRECT.md","DIRECT-RESULTS.md","strategy_lab.py","direct_report.html","direct_report.py","direct.py","direct_mirror.py","test_direct.py","drivers/free.py","drivers/feedback.py","feedback_lab.py","direct_lab.py","direct_match.py","pass_diagnosis.py","pit_diagnosis.py","pass_demo.py","diagnosis_report.py","diagnosis_report.html","PIT-PASS.md","short_lab.py","short_report.py","test_short_lab.py","traffic_lab.py","traffic_report.py","traffic_report.html","TRAFFIC-LAB.md","regulation_lab.py","regulation_report.py","test_regulation_lab.py","dominance_probe.py","dominance_report.py","test_dominance_probe.py","DOMINANCE.md","DOMINANCE-RESULTS.md","neutral_lab.py","neutral_report.py","neutral_weekend.py","test_neutral_lab.py","NEUTRAL.md","NEUTRAL-RESULTS.md","seat_probe.py","seat_report.py","fleet_probe.py","test_seat_probe.py","SEAT-PROBE.md","SEAT-RESULTS.md","REGULATION-LAB.md","REGULATION-RESULTS.md","test_traffic_lab.py","SHORT-LAB.md","SHORT-RESULTS.md","drivers/passer.py","test_strategy_diagnosis.py","qualifying.py","weekend.py","weekend_probe.py","weekend_aero_probe.py","weekend_tyre_probe.py","test_weekend.py","WEEKEND.md","WEEKEND-TRIAL.md",
    "drivers/vector.py","test_vector.py","drivers/attack.py","drivers/pace.py","drivers/reserve.py","drivers/cruise.py","drivers/starter.cpp",
    "drivers/nova.cpp","test_nova.py","designs/nova.json",
    "designs/astra.json","designs/apex.json","designs/swift.json",
    "arena/bt.py","arena/core.py","arena/budget.py","arena/recording.py","arena/schedule.py","arena/tournament.py","arena/LICENSE")]
files += ["tracks/bench_turbojudge.py", "tracks/test_turbojudge.py"]
files += ["tracks/turbojudge/"+name for name in (
    "README.md", "__init__.py", "_build.py", "_rules.py", "turbo_core.cpp",
    "turbo_common.hpp", "turbo_phys.hpp", "turbo_pit.hpp", "turbo_step.hpp",
    "turbo_stewards.hpp", "turbo_wire.hpp")]
files += ["tracks/grip20/"+name for name in (
    "__init__.py","contacts3d.py","native.py","season.py","weather.py","kernel.cpp",
    "body.hpp","hull.hpp","impact.hpp","links.hpp","manifold.hpp","pairs.hpp","power.hpp",
    "running_gear.hpp","suspension.hpp","thermal.hpp","tyres.hpp","wake.hpp","water.hpp")]
files += ["tracks/"+track+".json" for track in IDS]
target = Path(sys.argv[1]) if len(sys.argv)>1 else root/"AIF1-Ladder-Kit-12L.zip"
for name in files:
    if not (root/name).is_file():
        raise SystemExit(f"missing {name}")
with ZipFile(target,"x",ZIP_DEFLATED) as archive:
    for name in files:
        archive.write(root/name,name)
print(target, len(files), target.stat().st_size)
