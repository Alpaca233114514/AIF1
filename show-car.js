import { Group } from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'

const { files, binary } = window.aif1Show
export const teams = files
const urls = new Map()

function part([start, end]) {
  return binary.subarray(start, end)
}

function modelURL(key) {
  if (!urls.has(key)) {
    const chunks = files[key].parts.map(part)
    urls.set(key, URL.createObjectURL(new Blob(chunks, {type:'model/gltf-binary'})))
  }
  return urls.get(key)
}

async function thumbnail(key) {
  const image = await createImageBitmap(new Blob([part(files[key].atlas)], {type:'image/png'}))
  const canvas = document.createElement('canvas')
  canvas.width = 320
  canvas.height = 180
  canvas.getContext('2d').drawImage(image, 1510, 380, 1240, 698, 0, 0, 320, 180)
  image.close()
  document.querySelector('[data-team="'+key+'"] img').src = canvas.toDataURL()
}

export async function createCar() {
  const car = new Group()
  const cache = new Map()
  const loader = new GLTFLoader()
  let requested
  for (const key of Object.keys(files)) thumbnail(key).catch(console.warn)
  async function setLivery(key) {
    requested = key
    if (!cache.has(key)) {
      cache.set(key, loader.loadAsync(modelURL(key)).then(({scene}) => {
        scene.traverse(o => {
          if (o.isMesh) o.castShadow = o.receiveShadow = true
          if (o.material?.name === 'AIF1_Wrap') o.material.map.anisotropy = 8
        })
        return scene
      }))
    }
    const next = await cache.get(key)
    if (requested !== key) return false
    car.clear().add(next)
    return true
  }
  return { car, setLivery, modelURL }
}
