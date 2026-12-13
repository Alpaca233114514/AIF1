import { readFile, writeFile } from 'node:fs/promises'
import { gzipSync } from 'node:zlib'
import { teams } from './car.js'

const read = path => readFile(path, 'utf8')
const modules = {
  './three.core.min.js': 'node_modules/three/build/three.core.min.js',
  'three': 'node_modules/three/build/three.module.min.js',
  '../utils/BufferGeometryUtils.js': 'node_modules/three/examples/jsm/utils/BufferGeometryUtils.js',
  'three/addons/loaders/GLTFLoader.js': 'node_modules/three/examples/jsm/loaders/GLTFLoader.js',
  'three/addons/environments/RoomEnvironment.js': 'node_modules/three/examples/jsm/environments/RoomEnvironment.js',
  'three/addons/controls/OrbitControls.js': 'node_modules/three/examples/jsm/controls/OrbitControls.js',
  './car.js': 'show-car.js',
  'viewer': 'viewer.js'
}

const chunks = []
let size = 0
function append(bytes) {
  const start = size
  size += bytes.length
  chunks.push(bytes)
  return [start, size]
}
const sources = {}
for (const [id, path] of Object.entries(modules)) sources[id] = append(await readFile(path))

// Store identical GLB mesh bytes once. 相同的车身网格只存一次。
const files = {}
let mesh, meshRange
for (const [key, {label, no}] of Object.entries(teams)) {
  const glb = await readFile('models/' + no + '-' + key + '.glb')
  const bin = 28 + glb.readUInt32LE(12)
  const doc = JSON.parse(glb.toString('utf8', 20, bin - 8))
  const images = doc.images.map(img => doc.bufferViews[img.bufferView])
  const first = Math.min(...images.map(x => x.byteOffset))
  const body = glb.subarray(bin, bin + first)
  if (!mesh) {
    mesh = body
    meshRange = append(body)
  }
  const head = append(glb.subarray(0, bin))
  const geometry = body.equals(mesh) ? meshRange : append(body)
  const tail = append(glb.subarray(bin + first))
  const wrap = doc.materials.find(m => m.name === 'AIF1_Wrap')
  const tex = doc.textures[wrap.pbrMetallicRoughness.baseColorTexture.index]
  const image = images[tex.source]
  const begin = tail[0] + image.byteOffset - first
  files[key] = {label, no, parts:[head,geometry,tail], atlas:[begin,begin + image.byteLength]}
}

async function boot(files, sources) {
  const status = document.querySelector('#status')
  try {
    const data = document.querySelector('#package')
    const gz = Uint8Array.from(atob(data.textContent), c => c.charCodeAt(0))
    data.remove()
    const stream = new Blob([gz]).stream().pipeThrough(new DecompressionStream('gzip'))
    const binary = new Uint8Array(await new Response(stream).arrayBuffer())
    window.aif1Show = {files, binary}
    const urls = new Map()
    // Blob modules need absolute imports. 将模块路径解析为文件内的 Blob 地址。
    for (const [id, [start, end]] of Object.entries(sources)) {
      const source = new TextDecoder().decode(binary.subarray(start, end))
      const code = source.replace(/\bfrom\s*(['"])([^'"\n]+)\1/g,
        (match, quote, path) => urls.has(path) ? 'from "' + urls.get(path) + '"' : match)
      urls.set(id, URL.createObjectURL(new Blob([code], {type:'text/javascript'})))
    }
    await import(urls.get('viewer'))
  } catch (error) {
    status.textContent = '无法打开离线车库，请使用新版 Chrome 或 Edge。'
    console.error(error)
  }
}

const packed = gzipSync(Buffer.concat(chunks), {level:9}).toString('base64')
const credits = [
  'F1 2026 concept (polygon model) by Qvist Designs https://qvistdesigns.framer.website/',
  'AM26 steering wheel by DeX https://skfb.ly/pKNCK',
  'Both CC BY 4.0 https://creativecommons.org/licenses/by/4.0/',
  'Adapted by LibreCorsa https://github.com/librecorsa/librecorsa/blob/main/CREDITS.md',
  'AIF1 added UVs, tyre markings and liveries. Character designs by ZipZipPipe https://space.bilibili.com/4168597 via 蓝色大肥鱼.com. All character rights reserved.',
  'Three.js r180', await read('node_modules/three/LICENSE')
].join('\n')
const html = (await read('index.html'))
  .replace('<link rel="stylesheet" href="garage.css">', '<style>' + await read('garage.css') + '</style>')
  .replace(/<script type="importmap">.*?<\/script>/, '')
  .replace(/ src="assets\/\w+\.png"/g, '')
  .replace('<script type="module" src="viewer.js"></script>', () => [
    '<!--\n' + credits + '\n-->',
    '<script type="application/octet-stream" id="package">' + packed + '</script>',
    '<script>(' + boot.toString() + ')(' + JSON.stringify(files) + ',' + JSON.stringify(sources) + ')</script>'
  ].join('\n'))

const output = process.argv[2] || 'AIF1.html'
await writeFile(output, html, {flag:'wx'})
console.log(output, Buffer.byteLength(html), 'bytes')
