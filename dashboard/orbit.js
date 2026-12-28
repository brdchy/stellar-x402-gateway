// Orthographic planet with seeded surface noise, a grazing light and inclined orbits.
;(() => {
  const canvas = document.querySelector('#planet'),
    c = canvas.getContext('2d')
  let seed = 16913
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  const tau = Math.PI * 2,
    cx = 371,
    cy = 136,
    radius = 100
  c.scale(2, 2)
  function line(x, y, x2, y2, color, width = 0.6) {
    c.strokeStyle = color
    c.lineWidth = width
    c.beginPath()
    c.moveTo(x, y)
    c.lineTo(x2, y2)
    c.stroke()
  }
  function dot(x, y, r, color) {
    c.fillStyle = color
    c.beginPath()
    c.arc(x, y, r, 0, tau)
    c.fill()
  }
  for (let x = 11; x < 660; x += 40) line(x, 0, x, 280, '#e1c4a111')
  for (let y = 16; y < 280; y += 40) line(0, y, 660, y, '#e1c4a111')
  for (let i = 0; i < 720; i++)
    dot(rand() * 660, rand() * 280, rand() ** 4 + 0.2, 'rgba(239,227,204,' + rand() * 0.65 + ')')
  for (const [x, y] of [
    [131, 216],
    [211, 56],
    [571, 176],
    [611, 56],
    [91, 96],
    [251, 256],
  ]) {
    line(x - 4, y, x + 4, y, '#d7c6bb99')
    line(x, y - 4, x, y + 4, '#d7c6bb99')
  }
  const halo = c.createRadialGradient(cx - 38, cy - 23, 65, cx - 30, cy - 20, 210)
  halo.addColorStop(0, '#ff6c225e')
  halo.addColorStop(0.42, '#e46e251a')
  halo.addColorStop(1, '#e46e2500')
  dot(cx - 30, cy - 20, 211, halo)
  const orbits = [
    [303, 52, -0.3, '#fda66a9a'],
    [232, 76, -0.3, '#e4d8c578'],
    [185, 84, 0.52, '#d2d7e462'],
    [143, 138, -0.3, '#e9ad8046'],
  ]
  function arc([a, b, angle, color], front) {
    c.beginPath()
    c.strokeStyle = color
    c.lineWidth = 0.85
    c.ellipse(cx, cy, a, b, angle, front ? 0 : Math.PI, front ? Math.PI : tau)
    c.stroke()
  }
  orbits.forEach((o) => arc(o, false))
  const grid = Float32Array.from({ length: 65536 }, rand)
  function noise(x, y) {
    const ix = Math.floor(x),
      iy = Math.floor(y),
      u = x - ix,
      v = y - iy
    const a = iy * 256 + ix
    return (
      (grid[a & 65535] * (1 - u) + grid[(a + 1) & 65535] * u) * (1 - v) +
      (grid[(a + 256) & 65535] * (1 - u) + grid[(a + 257) & 65535] * u) * v
    )
  }
  const size = radius * 4
  const pixels = c.getImageData(cx * 2 - size / 2, cy * 2 - size / 2, size, size)
  for (let i = 0; i < size * size; i++) {
    const x = (((i % size) + 0.5) * 2) / size - 1,
      y = ((Math.floor(i / size) + 0.5) * 2) / size - 1
    const z2 = 1 - x * x - y * y
    if (z2 < 0) continue
    const z = Math.sqrt(z2),
      u = Math.atan2(x, z),
      v = Math.asin(y)
    const t = u * 0.9 - v * 0.4,
      s = v * 0.9 + u * 0.4
    let grain = 0
    for (let k = 4; k <= 256; k *= 2)
      grain += (noise(t * k, s * k * 1.6) - 0.5) * Math.pow(4 / k, 0.39)
    const light = Math.max(0, -0.8 * x - 0.51 * y + 0.12 * z + grain * 0.16)
    const edge = (1 - z) ** 3.4
    const sun = Math.min(
      1,
      light ** 0.8 * (0.92 + grain * 0.43 + (rand() - 0.5) * 0.49) + edge * 0.85,
    )
    const detail = Math.cos(t * 134) + Math.cos(s * 134) > 1.12 ? 1 : 0
    const shade = detail * (16 + sun * 38) + rand() * 8
    pixels.data.set(
      [
        14 + shade + sun * 290,
        14 + shade * 0.58 + sun ** 1.4 * 141,
        17 + shade * 0.4 + sun ** 2 * 64,
        255,
      ],
      i * 4,
    )
  }
  c.putImageData(pixels, cx * 2 - size / 2, cy * 2 - size / 2)
  c.beginPath()
  c.arc(cx, cy, radius, 0, tau)
  c.strokeStyle = '#ff995caa'
  c.lineWidth = 0.85
  c.stroke()
  orbits.forEach((o, i) => {
    if (i < 3) arc(o, true)
  })
  for (const [idx, angle, r, fill] of [
    [0, 2.52, 4, '#ff9457'],
    [1, 0.76, 3.8, '#ffb484'],
    [2, 3.63, 2.7, '#eee5d9'],
    [0, 5.64, 2.3, '#ffe8cc'],
  ]) {
    const [a, b, rot] = orbits[idx],
      dx = a * Math.cos(angle),
      dy = b * Math.sin(angle)
    const x = cx + dx * Math.cos(rot) - dy * Math.sin(rot),
      y = cy + dx * Math.sin(rot) + dy * Math.cos(rot)
    dot(x, y, r * 3, fill + '15')
    dot(x, y, r * 1.7, '#0e0e10')
    dot(x, y, r, fill)
    c.strokeStyle = fill + '80'
    c.beginPath()
    c.arc(x, y, r * 1.85, 0, tau)
    c.stroke()
  }
})()
