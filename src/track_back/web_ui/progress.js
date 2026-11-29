// Shows how close each Player is to the Target Song Count: the own progress
// line with the rainbow bar, and the race track with one row per Player.

import { animalOf, colorOf, playerChip } from './player-identity.js'

const state = {
  target: null,
  ownName: null,
  players: new Map(),
  winner: null
}

const countOf = name => state.players.get(name)?.count ?? 0

const setProgress = (el, count) =>
  el.style.setProperty('--progress', String(Math.min(1, count / state.target)))

const element = (tag, className, text) => {
  const el = document.createElement(tag)
  el.className = className
  if (text !== undefined) {
    el.textContent = text
  }
  return el
}

const decoration = (className, text) => {
  const el = element('span', className, text)
  el.setAttribute('aria-hidden', 'true')
  return el
}

// The checks only use the counts, so small targets where milestones coincide
// still get the most urgent text.
function milestone (count, target) {
  if (count >= target) {
    return 'Target reached! 🎉'
  }
  if (count === target - 1) {
    return 'One more song to win! 🔥'
  }
  if (4 * count >= 3 * target) {
    return 'Almost there!'
  }
  if (2 * count >= target) {
    return 'Halfway!'
  }
  return 'Just getting started'
}

function buildBar (count, target) {
  const bar = element('div', 'progress-bar')
  setProgress(bar, count)
  bar.setAttribute('role', 'progressbar')
  bar.setAttribute('aria-label', 'Your progress')
  bar.setAttribute('aria-valuemin', '0')
  bar.setAttribute('aria-valuemax', String(target))
  bar.setAttribute('aria-valuenow', String(count))
  bar.setAttribute('aria-valuetext', `${count} of ${target} Songs`)
  bar.append(element('div', 'progress-fill'), decoration('progress-rocket', '🚀'))
  return bar
}

function buildOwnLine (count, target) {
  const player = element('span', 'progress-player')
  player.append(playerChip(state.ownName), element('span', 'progress-name', state.ownName))

  const row = element('div', 'progress-row')
  row.append(
    player,
    buildBar(count, target),
    element('span', 'progress-count', `${count} / ${target}`),
    element('span', 'progress-milestone', milestone(count, target))
  )
  return row
}

function buildRaceRow (player) {
  const isOwn = player.name === state.ownName
  const isWinner = player.name === state.winner
  const row = element('li', 'race-row')
  row.style.setProperty('--runner-color', colorOf(player.name))
  row.classList.toggle('own', isOwn)
  row.classList.toggle('disconnected', !player.connected)
  if (isOwn) {
    row.setAttribute('aria-current', 'true')
  }

  const name = element('span', 'race-name', player.name)
  if (!player.connected) {
    name.append(element('span', 'race-sleeping', ' 💤'))
  }

  setProgress(row, player.count)

  const runner = decoration('race-runner', animalOf(player.name))
  const lane = element('span', 'race-lane')
  lane.append(runner)

  const goal = isWinner
    ? element('span', 'race-goal winner', '🏆')
    : decoration('race-goal', '🏁')

  row.append(name, lane, goal)
  return row
}

const byProgress = (a, b) =>
  b.count - a.count || a.name.localeCompare(b.name)

function render ({ bounce = false } = {}) {
  const box = document.getElementById('progress')
  const race = document.getElementById('race')
  if (!state.target) {
    box.replaceChildren()
    race.replaceChildren()
    return
  }
  const ownCount = countOf(state.ownName)

  box.classList.toggle('one-more', ownCount === state.target - 1)
  const line = buildOwnLine(ownCount, state.target)
  line.classList.toggle('bounce', bounce)
  box.replaceChildren(line)
  race.replaceChildren(...[...state.players.values()].sort(byProgress).map(buildRaceRow))
}

const setPlayer = (name, changes) => {
  const player = state.players.get(name) ?? { name, count: 0, connected: true }
  state.players.set(name, { ...player, ...changes })
}

export function setOwnName (name) {
  state.ownName = name
}

export function setAll ({ target, ownCount, others = [] }) {
  const grew = state.target !== null && ownCount > countOf(state.ownName)
  state.target = target
  state.players = new Map()
  setPlayer(state.ownName, { count: ownCount })
  for (const player of others) {
    setPlayer(player.name, {
      count: (player.song_list || []).length,
      connected: player.connected
    })
  }
  render({ bounce: grew })
}

export function setCount (name, count) {
  setPlayer(name, { count })
  render()
}

export function setConnected (name, connected) {
  setPlayer(name, { connected })
  render()
}

export function setWinner (name) {
  state.winner = name
  setPlayer(name, { count: Math.max(countOf(name), state.target ?? 0) })
  render()
}
