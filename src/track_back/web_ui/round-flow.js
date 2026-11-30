// Turns the game's server messages into what the Player sees: the new Song to
// place, the result of a Guess, the Timeline after a Rejoin and the Winner.
// After a wrong Guess it pauses, and a guess request arriving meanwhile waits.

import { playerChip } from './player-identity.js'
import * as progress from './progress.js'
import * as screen from './screen.js'
import { resolveServerUrl } from './server-client.js'

const WRONG_GUESS_DISPLAY_TIME = 2000
const FADE_DURATION = 1000
const FALLBACK_COVER = 'dummy-cover/cover1.webp'
const DUMMY_COVERS = [
  'dummy-cover/cover1.webp',
  'dummy-cover/cover2.webp',
  'dummy-cover/cover3.webp',
  'dummy-cover/cover4.webp',
  'dummy-cover/cover5.webp',
  'dummy-cover/cover6.webp'
]

// Spotify sends a full URL, Apple Music a path on the server.
const coverSrc = song => {
  const url = song.album_cover_url
  return url ? resolveServerUrl(url) : FALLBACK_COVER
}

const yearBadge = year => {
  const badge = document.createElement('span')
  badge.className = 'year-badge'
  badge.textContent = year
  return badge
}

const buildSongEntry = (song, extraClass = '') => {
  const entry = document.createElement('div')
  entry.className = extraClass ? `song-entry ${extraClass}` : 'song-entry'

  const cover = document.createElement('img')
  cover.className = 'song-cover'
  cover.alt = 'cover'
  cover.onerror = () => {
    cover.onerror = null
    cover.src = FALLBACK_COVER
  }
  cover.src = coverSrc(song)

  const details = document.createElement('div')
  details.className = 'song-details'
  const title = document.createElement('strong')
  title.textContent = song.title
  details.append(
    title,
    document.createElement('br'),
    `by ${song.artist}`
  )

  entry.append(yearBadge(song.release_year), cover, details)
  return entry
}

const buildNewSongEntry = () => {
  const entry = document.createElement('div')
  entry.className = 'song-entry highlight'
  entry.id = 'new-song'

  const cover = document.createElement('img')
  cover.className = 'song-cover'
  cover.alt = 'cover'
  cover.src = DUMMY_COVERS[Math.floor(Math.random() * DUMMY_COVERS.length)]

  const details = document.createElement('div')
  details.className = 'song-details'
  const hint = document.createElement('strong')
  hint.textContent = 'Drag the song to the right place in the timeline.'
  details.append(hint)

  entry.append(yearBadge('?'), cover, details)
  return entry
}

const showProgress = data =>
  progress.setAll({
    target: data.target_song_count,
    ownCount: (data.song_list || []).length,
    others: data.other_players
  })

const CONFETTI_PIECES = 80
const CONFETTI_TIME = 4000
const CONFETTI_COLORS = [
  'var(--rainbow-pink)', 'var(--rainbow-orange)', 'var(--rainbow-yellow)',
  'var(--rainbow-teal)', 'var(--rainbow-blue)', 'var(--rainbow-purple)'
]

function celebrate () {
  if (prefersReducedMotion()) {
    return
  }
  const confetti = document.createElement('div')
  confetti.className = 'confetti'
  confetti.setAttribute('aria-hidden', 'true')
  for (let i = 0; i < CONFETTI_PIECES; i++) {
    const piece = document.createElement('span')
    piece.className = 'confetti-piece'
    piece.style.left = `${Math.random() * 100}%`
    piece.style.backgroundColor = CONFETTI_COLORS[i % CONFETTI_COLORS.length]
    piece.style.animationDelay = `${Math.random() * 0.8}s`
    piece.style.animationDuration = `${2 + Math.random() * 1.5}s`
    piece.style.setProperty('--drift', `${(Math.random() - 0.5) * 40}vw`)
    piece.style.setProperty('--spin', `${Math.round(Math.random() * 1080)}deg`)
    confetti.append(piece)
  }
  document.body.append(confetti)
  setTimeout(() => confetti.remove(), CONFETTI_TIME)
}

const prefersReducedMotion = () =>
  window.matchMedia('(prefers-reduced-motion: reduce)').matches

// How far the Timeline must scroll to show the row, including the room its
// scroll-margin-top asks for above it; 0 if it is already in view.
function scrollNeededFor (row, timeline) {
  const view = timeline.getBoundingClientRect()
  const top = view.top + timeline.clientTop
  const bottom = top + timeline.clientHeight
  const box = row.getBoundingClientRect()
  const above = box.top - parseFloat(getComputedStyle(row).scrollMarginTop) - top
  const below = box.bottom - bottom
  if (above < 0) {
    return above
  }
  return below > 0 ? Math.min(below, above) : 0
}

// Scrolls the Timeline, never the page, as little as needed to show the row.
function revealInTimeline (row) {
  if (!row) {
    return
  }
  const timeline = document.getElementById('songTimeline')
  const delta = scrollNeededFor(row, timeline)
  if (delta !== 0) {
    timeline.scrollTo({
      top: timeline.scrollTop + delta,
      behavior: prefersReducedMotion() ? 'auto' : 'smooth'
    })
  }
}

function showTimeline (list) {
  screen.showScreen('playing')
  document
    .getElementById('songTimeline')
    .replaceChildren(...list.map(s => buildSongEntry(s)))
}

// Created once; enabled for each Round until its Guess is sent. A Guess that
// could not be sent, or that the server answered with an error, puts the new
// Song back so the Player can guess again.
function createDragDrop (sendGuess, logError) {
  const timeline = document.getElementById('songTimeline')
  const newSongContainer = document.getElementById('newSongContainer')
  let sentSong = null

  const sortables = [
    new Sortable(timeline, {
      group: 'songs',
      animation: 150,
      sort: true,
      disabled: true,
      draggable: '.song-entry',
      filter: ':not(#new-song)',
      preventOnFilter: true,
      scroll: true,
      scrollSensitivity: 80,
      scrollSpeed: 10,
      onAdd: evt => {
        if (evt.item.id === 'new-song') {
          setEnabled(false)
          // A sent Guess leaves the dropped Song in place until its result
          // redraws the Timeline.
          if (sendGuess(evt.newIndex)) {
            sentSong = evt.item
          } else {
            putBack(evt.item)
            logError('❌ Not connected to the server. Place the Song again once reconnected.')
          }
        }
      },
      onStart: () => {
        timeline.classList.add('drag-active')
      },
      onEnd: () => {
        timeline.classList.remove('drag-active')
      }
    }),
    new Sortable(newSongContainer, {
      group: 'songs',
      sort: false,
      disabled: true
    })
  ]

  function setEnabled (enabled) {
    for (const sortable of sortables) {
      sortable.option('disabled', !enabled)
    }
  }

  function putBack (song) {
    newSongContainer.appendChild(song)
    setEnabled(true)
  }

  // Once a Guess result or a new Round redraws the Timeline, the sent Song is gone.
  function retrySentGuess () {
    if (sentSong && timeline.contains(sentSong)) {
      putBack(sentSong)
    }
    sentSong = null
  }

  return { setEnabled, retrySentGuess }
}

function showWrongGuess (data) {
  const timeline = document.getElementById('songTimeline')
  const guessedIndex = Number(data.last_index ?? 0)

  const wrongSongEl = buildSongEntry(data.last_song || {}, 'wrong-guess')

  const children = timeline.children
  if (guessedIndex >= 0 && guessedIndex < children.length) {
    timeline.insertBefore(wrongSongEl, children[guessedIndex])
  } else {
    timeline.appendChild(wrongSongEl)
  }
  revealInTimeline(wrongSongEl)

  setTimeout(() => {
    wrongSongEl.classList.add('fade-out')
    setTimeout(() => {
      wrongSongEl.remove()
    }, FADE_DURATION)
  }, WRONG_GUESS_DISPLAY_TIME)
}

// `sendGuess(index)` sends the Player's Guess to the server and returns
// whether it could be sent.
export function createRoundFlow ({ log, logError, sendGuess }) {
  const dragDrop = createDragDrop(sendGuess, logError)
  let paused = false
  let queuedGuessRequest = null
  let pauseTimer = null
  let over = false

  function guessRequest (data) {
    if (over) {
      return
    }
    // The race stays live while a wrong Guess is still on screen.
    showProgress(data)
    if (paused) {
      queuedGuessRequest = data
      return
    }
    showNewSong(data)
  }

  function showNewSong (data) {
    showTimeline(data.song_list || [])

    document.getElementById('newSongContainer').replaceChildren(buildNewSongEntry())
    screen.showScreen('playing', { newSong: true })
    dragDrop.setEnabled(true)
  }

  function pauseAfterWrongGuess () {
    paused = true
    pauseTimer = setTimeout(() => {
      paused = false
      if (queuedGuessRequest) {
        const data = queuedGuessRequest
        queuedGuessRequest = null
        showNewSong(data)
      }
    }, WRONG_GUESS_DISPLAY_TIME + FADE_DURATION)
  }

  function guessResult (data) {
    const list = data.song_list || []
    showProgress(data)
    if (data.game_over && data.winner) {
      progress.setWinner(data.winner)
    }
    if (data.result === 'correct') {
      log(`✅ Guess was correct: ${data.message}`)
    } else {
      log(`❌ Guess was wrong: ${data.message}`)
    }

    screen.showScreen('playing')
    const timeline = document.getElementById('songTimeline')
    timeline.replaceChildren(...list.map(s => buildSongEntry(s)))

    if (data.result === 'wrong') {
      showWrongGuess(data)
      pauseAfterWrongGuess()
    } else {
      revealInTimeline(timeline.children[Number(data.last_index ?? 0)])
    }
  }

  // The server answered the sent Guess, if any, with an error instead of a result.
  function guessFailed () {
    if (!over) {
      dragDrop.retrySentGuess()
    }
  }

  function rejoin (data) {
    showTimeline(data.song_list || [])
    showProgress(data)
    log('👋🏻 Welcome back! Waiting for the others to guess.')
  }

  function gameOver ({ winner, winnerIsYou }) {
    over = true
    clearTimeout(pauseTimer)
    queuedGuessRequest = null
    dragDrop.setEnabled(false)
    log(`🏁 Game Over! Winner: ${winner}`, winnerIsYou ? undefined : winner)
    progress.setWinner(winner)
    if (winnerIsYou) {
      celebrate()
    }
    screen.showScreen('gameOver')
    document.getElementById('winnerHeader').replaceChildren(
      ...(winnerIsYou
        ? ['🎉 You win! 🎉', document.createElement('br'), playerChip(winner), ' 🏆']
        : ['Game over.', document.createElement('br'), `${winner} won the game.`])
    )
  }

  return { guessRequest, guessResult, guessFailed, rejoin, gameOver }
}
