const $ = (id) => document.getElementById(id)
const paths = {
  terminal: 'M3 5l7 7-7 7M13 19h8',
  external: 'M6 18L18 6M7 6h11v11',
  down: 'M6 9l6 6 6-6',
  right: 'M9 6l6 6-6 6',
  play: 'M6 4l13 8-13 8Z',
  send: 'M21 3L3 10l8 3 3 8 7-18ZM11 13L21 3',
  lock: 'M5 10h14v11H5zM8 10V7a4 4 0 018 0v3M12 14v3',
  stellar: 'M4 13a8 8 0 0114-6M6 17a8 8 0 0014-6M2 15L22 5M2 19L22 9',
  shield: 'M12 2l8 3v6q0 7-8 11-8-4-8-11V5zM8.5 12l2.5 2.5 5-5',
  check: 'M21 12a9 9 0 11-18 0 9 9 0 0118 0ZM8 12l3 3 5-6',
  close: 'M5 5l14 14M19 5L5 19',
  layers: 'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  wallet: 'M20 8H5a2 2 0 010-4h13v4M3 6v12a2 2 0 002 2h15V8M21 12h-4a2 2 0 000 4h4z',
  bot: 'M12 8V4H9M4 8h16v12H4zM1 13v3m22-3v3M9 13v2m6-2v2',
  clock: 'M21 12a9 9 0 11-18 0 9 9 0 0118 0ZM12 7v5l3 2',
  copy: 'M9 9h11v12H9zM5 15H3V3h11v2',
  pulse: 'M2 12h5l3-9 4 18 3-9h5',
  chart: 'M3 3v18h18M7 15l4-5 3 3 6-8',
  text: 'M5 3h10l4 4v14H5zM9 9h4M9 13h6M9 17h4',
}
function icon(name) {
  if (name === 'github')
    return '<svg viewBox="0 0 16 16" fill="currentColor"><path d="M8 0a8 8 0 00-2.53 15.59c.4.07.55-.17.55-.38v-1.49c-2.23.48-2.7-.94-2.7-.94-.36-.92-.89-1.17-.89-1.17-.73-.5.06-.49.06-.49.8.06 1.22.83 1.22.83.72 1.22 1.88.87 2.34.66.07-.52.28-.87.51-1.07-1.78-.2-3.65-.89-3.65-3.96 0-.88.31-1.59.83-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.22 2.2.82A7.7 7.7 0 018 3.86c.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.52.56.83 1.27.83 2.15 0 3.08-1.87 3.75-3.66 3.95.29.25.55.74.55 1.5v2.18c0 .21.14.46.55.38A8 8 0 008 0Z"/></svg>'
  return (
    '<svg viewBox="0 0 24 24" fill="' +
    (name === 'play' ? 'currentColor' : 'none') +
    '" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="' +
    paths[name] +
    '"/></svg>'
  )
}
document.querySelectorAll('[data-icon]').forEach((i) => (i.innerHTML = icon(i.dataset.icon)))
const stages = [
  ['send', 'GET'],
  ['lock', '402'],
  ['stellar', 'Stellar Tx'],
  ['shield', 'Proof'],
  ['check', '200 OK'],
]
let historyItems = []
const nodes = stages.map(([image, title], idx) => {
  const li = document.createElement('li')
  li.innerHTML =
    '<button disabled><span class="node">' + icon(image) + '</span>' + title + '</button>'
  li.firstChild.onclick = () => {
    if (!historyItems[idx] || busy) return
    $('output').hidden = false
    $('state').textContent = historyItems[idx].title
    $('result').textContent = historyItems[idx].content
    nodes.forEach((el, i) => el.classList.toggle('viewed', i === idx))
  }
  document.querySelector('.steps').append(li)
  return li
})
const endpoints = {
  '/api/v1/price-feed': ['Price feed', 'chart'],
  '/api/v1/summarize': ['Summarize', 'text'],
  '/api/v1/agent-audit': ['Agent audit', 'shield'],
  '/api/v1/health': ['Health check', 'pulse'],
}
const expert = 'https://stellar.expert/explorer/testnet/'
const short = (s) => (s.length > 16 ? s.slice(0, 7) + '…' + s.slice(-5) : s)
const amount = (n) => Number((n / 1e7).toFixed(7)).toString()
const wait = (ms) => new Promise((r) => setTimeout(r, ms))
let statusData,
  busy = false,
  maxRows = 6,
  selected,
  runningSync = false
function choose(path) {
  if (busy) return
  selected = path
  $('path').value = path
  $('cost').textContent = amount(statusData.providers[path]) + ' XLM'
  document.querySelectorAll('.route').forEach((button) => {
    button.classList.toggle('selected', button.value === path)
    button.setAttribute('aria-pressed', String(button.value === path))
  })
  $('output').hidden = true
  $('summary').hidden = !path.endsWith('summarize')
  historyItems = []
  nodes.forEach((el) => {
    el.className = ''
    el.firstChild.disabled = true
  })
}
function init(data) {
  for (const [path, [name, image]] of Object.entries(endpoints)) {
    if (!data.providers[path]) continue
    $('path').add(new Option(path, path))
    const button = document.createElement('button')
    button.className = 'route'
    button.value = path
    button.innerHTML =
      '<span class="tile">' +
      icon(image) +
      '</span><span><b>' +
      name +
      '</b><small>' +
      path +
      '</small></span><span class="price">' +
      amount(data.providers[path]) +
      ' XLM</span><i>' +
      icon('right') +
      '</i>'
    button.onclick = () => {
      choose(path)
      $('console').scrollIntoView()
    }
    $('routes').append(button)
  }
  $('count').textContent = $('path').length
  choose($('path').value)
  $('path').onchange = () => choose($('path').value)
  $('contract').href = expert + 'contract/' + data.contract_id
  $('contract').textContent = 'Contract ' + short(data.contract_id) + ' ↗'
  $('agent').onclick = async () => {
    try {
      await navigator.clipboard.writeText(statusData.agent)
      $('agent').textContent = 'Copied'
    } catch {
      window.prompt('Public address', statusData.agent)
    }
  }
}
function drawBudget(data) {
  $('agent').textContent = short(data.agent) + ' '
  $('agent').insertAdjacentHTML('beforeend', icon('copy'))
  $('bars').replaceChildren()
  for (const [asset, b] of Object.entries(data.budgets)) {
    const row = document.createElement('div')
    row.className = 'meter'
    const title = document.createElement('b'),
      num = document.createElement('span'),
      bar = document.createElement('progress')
    title.textContent = asset
    num.textContent = b
      ? amount(b.spent_today) + ' / ' + amount(b.daily_limit) + ' ' + asset
      : 'Unavailable'
    bar.max = b?.daily_limit || 1
    bar.value = b?.spent_today || 0
    bar.setAttribute('aria-label', asset + ' spent today')
    row.append(title, num, bar)
    $('bars').append(row)
  }
  const remaining = 86400 - (Math.floor(Date.now() / 1000) % 86400)
  $('remaining').textContent =
    Math.floor(remaining / 3600) + 'h ' + (Math.floor(remaining / 60) % 60) + 'm left'
}
function drawRows() {
  const filter = $('filter').value
  const rows = statusData.receipts.filter((r) => !filter || r.asset === filter)
  $('rows').replaceChildren()
  const real = statusData.network === 'testnet'
  for (const r of rows.slice(0, maxRows)) {
    const tr = $('rows').insertRow()
    const time = new Date(r.paid_at * 1000)
    tr.insertCell().textContent = time.toISOString().slice(11, 19)
    tr.title = time.toUTCString()
    tr.insertCell().textContent = r.provider_id
    tr.insertCell().textContent = amount(r.amount) + ' ' + r.asset
    const agent = tr.insertCell()
    agent.textContent = short(r.agent)
    agent.title = r.agent
    const link = document.createElement(real ? 'a' : 'span')
    if (real) {
      link.href = expert + 'tx/' + r.tx_hash
      link.target = '_blank'
      link.rel = 'noopener'
    }
    link.textContent = short(r.tx_hash) + (real ? ' ↗' : '')
    tr.insertCell().append(link)
    const label = document.createElement('em')
    label.textContent = real ? 'Verified' : 'Simulated'
    tr.insertCell().append(label)
  }
  if (!rows.length) {
    const td = $('rows').insertRow().insertCell()
    td.colSpan = 6
    td.textContent = filter
      ? 'No receipts for this asset.'
      : 'Run the flow to see your first receipt.'
  }
  $('more').hidden = rows.length <= maxRows
}
$('more').onclick = () => {
  maxRows += 10
  drawRows()
}
$('filter').onchange = () => {
  maxRows = 6
  drawRows()
}
async function sync() {
  if (runningSync) return
  runningSync = true
  try {
    const response = await fetch('/status', { signal: AbortSignal.timeout(10000) })
    if (!response.ok) throw Error('Offline')
    const data = await response.json()
    const first = !statusData
    statusData = data
    if (first) init(data)
    const real = data.network === 'testnet'
    const fresh = Date.now() / 1000 - data.synced_at < 45
    document.body.classList.toggle('offline', !fresh)
    $('network').textContent = real ? 'Stellar Testnet' : 'Local demo'
    $('ledger').textContent = data.ledger
      ? 'LEDGER ' + data.ledger.toLocaleString('en-US')
      : real
        ? 'SYNCING'
        : 'SIMULATION'
    $('live').textContent = fresh ? 'Live' : 'Syncing'
    $('wallet').textContent = real
      ? data.playground
        ? 'Testnet wallet'
        : 'CLI wallet required'
      : 'Simulated wallet'
    $('run').disabled = busy || !data.playground
    drawBudget(data)
    drawRows()
  } catch {
    document.body.classList.add('offline')
    $('network').textContent = 'Disconnected'
    $('live').textContent = 'Offline'
    $('run').disabled = true
  } finally {
    runningSync = false
  }
}
function display(step, title, content) {
  historyItems[Math.min(step, 4)] = { title, content }
  $('state').textContent = title
  $('result').textContent = content
  nodes.forEach((el, i) => (el.className = i < step ? 'done' : i === step ? 'active' : ''))
}
$('close').onclick = () => {
  $('output').hidden = true
}
$('run').onclick = async () => {
  if (busy) return
  busy = true
  historyItems = []
  $('summary').disabled = true
  const url =
    selected +
    (!$('summary').hidden && $('summary').value
      ? '?text=' + encodeURIComponent($('summary').value)
      : '')
  $('run').disabled = $('path').disabled = $('close').disabled = true
  nodes.forEach((el) => (el.firstChild.disabled = true))
  $('run').querySelector('span').textContent = 'Running…'
  $('prooflink').hidden = true
  $('state').className = ''
  $('output').hidden = false
  const real = statusData.network === 'testnet'
  try {
    display(0, 'Sending request', 'GET ' + selected)
    const res = await fetch(url)
    if (res.status !== 402) throw Error((await res.json()).detail || 'Expected 402')
    const q = JSON.parse(res.headers.get('X-Payment-Required'))
    await wait(340)
    display(
      1,
      '402 Payment Required',
      'X-Payment-Required · ' + amount(q.amount) + ' ' + q.asset + ' · nonce ' + q.nonce,
    )
    const { token, ...safe } = q
    historyItems[1].content = 'X-Payment-Required\n' + JSON.stringify(safe, null, 2)
    await wait(1050)
    const proof = { nonce: q.nonce, token: q.token }
    display(
      2,
      real ? 'Settling on Stellar Testnet' : 'Simulating transfer',
      'record_receipt  →  ' +
        short(q.contract_id) +
        '\n' +
        amount(q.amount) +
        ' ' +
        q.asset +
        '  →  ' +
        short(q.recipient),
    )
    const paid = await fetch('/playground/pay', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Orbit402': 'playground' },
      body: JSON.stringify(proof),
    })
    const tx = await paid.json()
    if (!paid.ok) throw Error(tx.detail)
    proof.tx_hash = tx.tx_hash
    historyItems[2].content += '\nTx  ' + tx.tx_hash
    if (!real) await wait(700)
    if (real) {
      $('prooflink').href = expert + 'tx/' + tx.tx_hash
      $('prooflink').hidden = false
    }
    display(3, 'Verifying payment proof', 'X-Payment-Proof · ' + tx.tx_hash)
    const retry = await fetch(url, { headers: { 'X-Payment-Proof': JSON.stringify(proof) } })
    const response = await retry.json()
    await wait(760)
    if (!retry.ok) throw Error(response.detail)
    display(
      5,
      '200 OK · ' + (real ? 'Payment verified' : 'Demo complete'),
      JSON.stringify(response.data, null, 2),
    )
    historyItems[2].content += '\nLedger  ' + (response.receipt.ledger || 'Simulated')
    historyItems[4].content = JSON.stringify(response, null, 2)
    nodes.forEach((el) => {
      el.firstChild.disabled = false
      el.firstChild.title = 'Inspect this step'
    })
    if (response.receipt.agent === statusData.agent) {
      statusData.budgets.XLM = response.receipt
      drawBudget(statusData)
    }
  } catch (err) {
    $('state').className = 'error'
    $('state').textContent = 'Request stopped'
    $('result').textContent = err.message
    nodes.forEach((el) => el.classList.remove('active'))
  } finally {
    busy = false
    $('summary').disabled = $('path').disabled = $('close').disabled = false
    $('run').querySelector('span').textContent = 'Try 402 Flow'
    $('run').disabled = false
    await sync()
  }
}
sync()
setInterval(sync, 5000)
