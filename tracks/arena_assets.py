"""Build the trusted 3D runtime for a hosted Arena page or a self-contained preview."""
import argparse
import base64
import gzip
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
THREE = ROOT.parent / "node_modules" / "three"
EXAMPLES = THREE / "examples/jsm"
HD = ROOT.parent / "circuit-hd"
MODULES = {
    "three.core.min.js": THREE / "build/three.core.min.js",
    "three.js": THREE / "build/three.module.min.js",
    "BufferGeometryUtils.js": EXAMPLES / "utils/BufferGeometryUtils.js",
    "loader.js": EXAMPLES / "loaders/GLTFLoader.js",
    "meshopt.js": EXAMPLES / "libs/meshopt_decoder.module.js",
    "orbit.js": EXAMPLES / "controls/OrbitControls.js",
    "room.js": EXAMPLES / "environments/RoomEnvironment.js",
    "guardrails.mjs": ROOT / "guardrails.mjs",
    "model.mjs": ROOT / "model.mjs",
    "png.mjs": ROOT / "arena-texture.js",
    "surfaces.mjs": HD / "surfaces.mjs",
    "city.mjs": HD / "baku/city.mjs",
    "circuit.mjs": HD / "model.mjs",
    "detail.js": HD / "detail.js",
    "shadows.js": ROOT / "shadows.js",
    "motion.js": ROOT / "motion.js",
    "camera.js": ROOT / "camera.js",
    "arena-3d.js": ROOT / "arena-3d.js",
}


def sources():
    aliases = {n[:-3]: "./" + n for n in ("three.js", "loader.js", "meshopt.js", "orbit.js", "room.js")}
    aliases["../utils/BufferGeometryUtils.js"] = "./BufferGeometryUtils.js"
    aliases["../tracks/guardrails.mjs"] = "./guardrails.mjs"
    aliases["./baku/city.mjs"] = "./city.mjs"

    def rewrite(match):
        name = match[2]
        return 'from "' + aliases[name] + '"' if name in aliases else match[0]

    for name, path in MODULES.items():
        yield name, re.sub(r"""\bfrom\s*(['"])([^'"\n]+)\1""", rewrite, path.read_text("utf8"))


def assets():
    yield "chassis.glb", (ROOT.parent / "assets/chassis.glb").read_bytes()
    for track in json.loads((ROOT / "circuits.json").read_text("utf8")):
        yield track + ".json", (ROOT / (track + ".json")).read_bytes()


def credits():
    mit = (THREE / "LICENSE").read_text("utf8")
    return "\n\n".join([
        "Three.js https://github.com/mrdoob/three.js\n" + mit,
        "Meshoptimizer https://github.com/zeux/meshoptimizer\n"
        "Copyright (c) 2016-2024 Arseny Kapoulkine\n\n" + mit[mit.index("Permission is hereby granted"):],
        "F1 2026 concept by Qvist Designs https://qvistdesigns.framer.website/ and AM26 steering wheel "
        "by DeX https://skfb.ly/pKNCK, CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ "
        "via LibreCorsa https://github.com/librecorsa/librecorsa/blob/main/CREDITS.md. "
        "AIF1 applies seat colors, steering, suspension and wing animation.",
        "Circuit layouts https://github.com/bacinger/f1-circuits\n" + (ROOT / "source/LICENSE.md").read_text("utf8")
    ])


def build(destination):
    destination.mkdir(parents=True, exist_ok=False)
    for name, source in sources():
        (destination / name).write_text(source, "utf8")
    for name, data in assets():
        (destination / name).write_bytes(data)
    (destination / "CREDITS.txt").write_text(credits(), "utf8")


def offline():
    def block(name, raw):
        encoded = base64.b64encode(gzip.compress(raw, compresslevel=5, mtime=0)).decode("ascii")
        return f'<script id="aif1-{name}" type="application/octet-stream">{encoded}</script>'

    code = json.dumps(dict(sources()), separators=(",", ":")).encode()
    files = [block("modules", code), *(block(name, data) for name, data in assets())]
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
  let modulePromise
  async function load() {
    const modules = JSON.parse(new TextDecoder().decode(await unpack('modules')))
    const urls = new Map()
    try {
      for (const [name,src] of Object.entries(modules)) {
        const js = src.replace(/\bfrom\s*(['"])([^'"\n]+)\1/g,
          (all,q,ref) => urls.has(ref) ? 'from "'+urls.get(ref)+'"' : all)
        urls.set('./'+name, URL.createObjectURL(new Blob([js], {type:'text/javascript'})))
      }
      return await import(urls.get('./arena-3d.js'))
    } finally {
      for (const url of urls.values()) URL.revokeObjectURL(url)
    }
  }
  document.querySelector('aif1-arena').viewer3D = async options => {
    modulePromise ??= load().catch(error=>{modulePromise=null;throw error})
    return (await modulePromise).createViewer(options,unpack)
  }
}
</script>""")
    return "\n".join(files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new aif1-3d directory beside aif1-arena.js")
    build(parser.parse_args().directory)
