// Turn a chosen image file into a JPEG data URL no larger than maxDim on its
// longest side. Cover photos are stored as data URLs on the property and sent
// with every properties list, so a 4 MB phone photo is worth shrinking first.
export async function imageFileToDataUrl(file, { maxDim = 1600, quality = 0.82 } = {}) {
  const original = await new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result)
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(file)
  })

  let img
  try {
    img = await new Promise((resolve, reject) => {
      const el = new Image()
      el.onload = () => resolve(el)
      el.onerror = reject
      el.src = original
    })
  } catch {
    return original // not decodable here (e.g. HEIC on some browsers): keep as-is
  }

  const scale = Math.min(1, maxDim / Math.max(img.naturalWidth, img.naturalHeight))
  if (scale === 1 && file.size < 600 * 1024) return original

  const canvas = document.createElement('canvas')
  canvas.width = Math.round(img.naturalWidth * scale)
  canvas.height = Math.round(img.naturalHeight * scale)
  const ctx = canvas.getContext('2d')
  ctx.fillStyle = '#fff' // transparent PNGs become white, not black, as JPEG
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
  const out = canvas.toDataURL('image/jpeg', quality)
  return out.length < original.length ? out : original
}
