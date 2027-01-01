"""Build the trusted 3D runtime for a hosted Arena page or a self-contained preview."""
import argparse
import functools
import subprocess
import base64
import gzip
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
THREE = ROOT.parent / "node_modules" / "three"
MESHOPT = THREE.parent / "meshoptimizer"
EXAMPLES = THREE / "examples/jsm"
HD = ROOT.parent / "circuit-hd"
MODULES = {
    "three.core.min.js": THREE / "build/three.core.min.js",
    "three.js": THREE / "build/three.module.min.js",
    "BufferGeometryUtils.js": EXAMPLES / "utils/BufferGeometryUtils.js",
    "loader.js": EXAMPLES / "loaders/GLTFLoader.js",
    "meshopt.js": EXAMPLES / "libs/meshopt_decoder.module.js",
    "meshoptimizer.js": MESHOPT / "meshopt_simplifier.module.js",
    "orbit.js": EXAMPLES / "controls/OrbitControls.js",
    "room.js": EXAMPLES / "environments/RoomEnvironment.js",
    "guardrails.mjs": ROOT / "guardrails.mjs",
    "model.mjs": ROOT / "model.mjs",
    "png.mjs": ROOT / "arena-texture.js",
    "surfaces.mjs": HD / "surfaces.mjs",
    "city.mjs": HD / "baku/city.mjs",
    "circuit.mjs": HD / "model.mjs",
    "detail.js": HD / "detail.js",
    "stream.js": HD / "stream.js",
    "temporal.js": HD / "temporal.js",
    "fuhd.js": HD / "fuhd.js",
    "shadows.js": ROOT / "shadows.js",
    "car-detail.js": ROOT / "car-detail.js",
    "tyre-wear.js": ROOT / "tyre-wear.js",
    "motion.js": ROOT / "motion.js",
    "camera.js": ROOT / "camera.js",
    "instruments.js": ROOT / "instruments.js",
    "hud.js": ROOT / "hud.js",
    "paint.js": ROOT.parent / "paint.js",
    "autumn.js": ROOT.parent / "itasha" / "autumn.js",
    "fantasque.js": ROOT.parent / "itasha" / "fantasque.js",
    "arena-3d.js": ROOT / "arena-3d.js",
}
GARAGE = {"legacy.js": ROOT.parent / "legacy.js", "liveries.js": ROOT.parent / "liveries.js",
          "arena-aero.js": ROOT / "arena-aero.js",
          "arena-garage.js": ROOT / "arena-garage.js"}


def artwork(folder):
    if folder is None:
        return {}
    if folder.is_file() and folder.suffix.lower() == ".html":
        # 只取车衣数据，不执行页面或复制原画。 Read baked textures only, never executable HTML.
        panels = {}
        pattern = re.compile(rb'<script type="application/octet-stream" id="wrap-([a-z-]+)">([A-Za-z0-9+/=]+)</script>')
        with folder.open("rb") as page:
            for line in page:
                match = pattern.fullmatch(line.rstrip())
                if match:
                    data = gzip.decompress(base64.b64decode(match[2], validate=True))
                    if not data.startswith(b"RIFF") or data[8:12] != b"WEBP":
                        raise ValueError("无效的车库车衣")
                    panels[match[1].decode() + "-atlas"] = data
        if not panels:
            raise ValueError("车库没有烘焙车衣，请重新打包")
        return panels
    if not folder.is_dir():
        raise ValueError("车衣目录不存在")
    panels = {p.stem: p.read_bytes() for p in folder.glob("*.webp") if re.fullmatch("[a-z-]+", p.stem)}
    if not panels:
        raise ValueError(f"{folder} 中没有可用的 <车衣键>.webp")
    return panels


def sources():
    aliases = {n[:-3]: "./" + n for n in ("three.js", "loader.js", "meshopt.js", "meshoptimizer.js", "orbit.js", "room.js")}
    aliases["../utils/BufferGeometryUtils.js"] = "./BufferGeometryUtils.js"
    aliases["three/addons/utils/BufferGeometryUtils.js"] = "./BufferGeometryUtils.js"
    aliases["../tracks/guardrails.mjs"] = "./guardrails.mjs"
    aliases["./baku/city.mjs"] = "./city.mjs"

    def rewrite(match):
        name = match[2]
        return 'from "' + aliases[name] + '"' if name in aliases else match[0]

    for name, path in MODULES.items():
        yield name, re.sub(r"""\bfrom\s*(['"])([^'"\n]+)\1""", rewrite, path.read_text("utf8"))


def assets():
    yield "chassis.glb", (ROOT.parent / "assets/chassis-low.glb").read_bytes()
    for key, number in (("yakumo", "08"), ("saigyouji", "09")):
        yield key + ".glb", (ROOT.parent / "assets" / number / "s01.glb").read_bytes()
    for key, number in (("duet", "52"), ("wink", "53"), ("lindverne", "66"), ("geminitwins", "27")):
        yield key + ".glb", (ROOT.parent / "models" / f"{number}-{key}.glb").read_bytes()
    for track in json.loads((ROOT / "circuits.json").read_text("utf8")):
        yield track + ".json", (ROOT / (track + ".json")).read_bytes()


def credits():
    mit = (THREE / "LICENSE").read_text("utf8")
    return "\n\n".join([
        "Three.js https://github.com/mrdoob/three.js\n" + mit,
        "Meshoptimizer https://github.com/zeux/meshoptimizer\n" + (MESHOPT / "LICENSE.md").read_text("utf8"),
        "F1 2026 concept by Qvist Designs https://qvistdesigns.framer.website/ and AM26 steering wheel "
        "by DeX https://skfb.ly/pKNCK, CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ "
        "via LibreCorsa https://github.com/librecorsa/librecorsa/blob/main/CREDITS.md. "
        "AIF1 applies livery UVs, steering, suspension and wing animation.",
        "Yakumo 08 and Saigyouji 09 by Subitto, original S01 models. See docs/s01.md.\n"
        "Adachi 00 livery by soyo174. 安達としまむら ©Moke Yuzuhara/Hitoma Iruma 2020.\n"
        "Nightfall 52 and Sakura 53 by @wenhe-p (https://github.com/wenhe-p), original GLBs from AIF1 PR #93.\n"
        "Lindverne 66 by @yumegrid (https://github.com/yumegrid), original GLB from AIF1 PR #101.\n"
        "GeminiTwins 27 livery by @sumimumu (https://github.com/sumimumu), original GLB.\n"
        "Irréel 45 by renellis-dev, procedural artwork.\n"
        "Community panels 71-74 by Alpaca233114514. Livery credits are listed per design in liveries.js. Optional local art is separately licensed.\n"
        + (ROOT.parent / "docs/meow-LICENSE.txt").read_text("utf8"),
        "Nordschleife © OpenStreetMap contributors, ODbL https://www.openstreetmap.org/copyright",
        "Circuit layouts https://github.com/bacinger/f1-circuits\n" + (ROOT / "source/LICENSE.md").read_text("utf8")
    ])


@functools.lru_cache(maxsize=1)
def studio_template():
    # 只打包车库程序与车体，站点车衣单独传入。 Never collect local art implicitly.
    script = """import {buildGarage,communityPanels} from './garage/pack.mjs'
    process.stdout.write(JSON.stringify([await buildGarage({arena:true}),await communityPanels()]))"""
    html, panels = json.loads(subprocess.check_output(["node", "--input-type=module", "-e", script], cwd=ROOT.parent))
    return html.encode(), panels


def build(destination, art=None):
    destination.mkdir(parents=True, exist_ok=False)
    (destination / "arena-newyear.js").write_bytes((ROOT / "arena-newyear.js").read_bytes())
    if isinstance(art, dict):
        panels = art
    else:
        panels = {key + ".webp": data for key, data in artwork(art).items()}
    template, builtin = studio_template()
    for name, data in builtin.items():
        if name.endswith(".png") or name not in panels:
            panels[name] = base64.b64decode(data)
    for name, data in panels.items():
        if name != "404.webp" and not re.fullmatch(r"[a-z-]+\.(?:webp|png)", name):
            raise ValueError(f"无效的车衣文件名 {name}")
        (destination / name).write_bytes(data)
    manifest = json.dumps({Path(name).stem: name for name in panels})
    (destination / "art.js").write_text("export const art=" + manifest, "utf8")
    encoded = base64.b64encode(template).decode("ascii")
    (destination / "garage.js").write_text(f'export default "{encoded}"', "utf8")
    for name, path in GARAGE.items():
        (destination / name).write_bytes(path.read_bytes())
    for name, source in sources():
        (destination / name).write_text(source, "utf8")
    for name, data in assets():
        (destination / name).write_bytes(data)
    (destination / "CREDITS.txt").write_text(credits(), "utf8")


def offline(art=None):
    def block(name, raw):
        encoded = base64.b64encode(gzip.compress(raw, compresslevel=5, mtime=0)).decode("ascii")
        return f'<script id="aif1-{name}" type="application/octet-stream">{encoded}</script>'

    code = json.dumps(dict(sources()), separators=(",", ":")).encode()
    panels = {key: "data:image/webp;base64," + base64.b64encode(data).decode()
              for key, data in artwork(art).items()}
    html, builtin = studio_template()
    for name, data in builtin.items():
        key, fmt = name.split(".")
        if fmt == "png" or key not in panels:
            panels[key] = f"data:image/{fmt};base64," + data
    garage = {"art.js": "export const art=" + json.dumps(panels),
              **{name: path.read_text("utf8") for name, path in GARAGE.items()}}
    party = {"arena-newyear.js": (ROOT / "arena-newyear.js").read_text("utf8")}
    files = [block("modules", code), block("garage", json.dumps(garage).encode()),
             block("newyear", json.dumps(party).encode()),
             *(block(name, data) for name, data in assets())]
    template = base64.b64encode(html).decode("ascii")
    files.append(f'<script id="aif1-studio" type="application/octet-stream">{template}</script>')
    files.append("<!--\n" + credits() + "\n-->")
    files.append(r"""<script>
{
  const unpack = async (name,signal) => {
    signal?.throwIfAborted()
    const raw = atob(document.getElementById('aif1-'+name).textContent)
    const bytes = new Uint8Array(raw.length)
    for (let i=0; i<raw.length; i++) bytes[i] = raw.charCodeAt(i)
    return new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()
  }
  let modulePromise, garagePromise
  async function load(bundle,entry) {
    const modules = JSON.parse(new TextDecoder().decode(await unpack(bundle)))
    const urls = new Map()
    try {
      for (const [name,src] of Object.entries(modules)) {
        const js = src.replace(/\bfrom\s*(['"])([^'"\n]+)\1/g,
          (all,q,ref) => urls.has(ref) ? 'from "'+urls.get(ref)+'"' : all)
        urls.set('./'+name, URL.createObjectURL(new Blob([js], {type:'text/javascript'})))
      }
      return await import(urls.get('./'+entry))
    } finally {
      for (const url of urls.values()) URL.revokeObjectURL(url)
    }
  }
  const arena = document.querySelector('aif1-arena')
  arena.loadNewYear = () => load('newyear','arena-newyear.js')
  arena.loadGarage = () => garagePromise ??= load('garage','arena-garage.js').catch(error=>{garagePromise=null;throw error})
  arena.viewer3D = async options => {
    modulePromise ??= load('modules','arena-3d.js').catch(error=>{modulePromise=null;throw error})
    return (await modulePromise).createViewer(options,unpack)
  }
}
</script>""")
    return "\n".join(files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new aif1-3d directory beside aif1-arena.js")
    build(parser.parse_args().directory)
