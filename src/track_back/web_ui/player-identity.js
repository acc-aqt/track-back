// A Player's animal and colour, the same on the race track, in the
// Notifications and on the Start button.

const ANIMALS = ['🦊', '🐸', '🐼', '🦄', '🐙', '🐝', '🐧', '🦖', '🐯', '🐨', '🦉', '🐢']
const COLORS = [
  '#FF5D8F', '#FF9F1C', '#FFD23F', '#3BCEAC', '#0EAD69',
  '#4CC9F0', '#4361EE', '#9B5DE5', '#F15BB5', '#00BBF9'
]

// The same Username gets the same animal and colour on every client.
const hashName = name =>
  [...name].reduce((hash, char) => (hash * 31 + char.codePointAt(0)) >>> 0, 7)

export const animalOf = name => ANIMALS[hashName(name) % ANIMALS.length]
export const colorOf = name =>
  COLORS[Math.floor(hashName(name) / ANIMALS.length) % COLORS.length]

export function playerChip (name) {
  const chip = document.createElement('span')
  chip.className = 'player-chip'
  chip.textContent = animalOf(name)
  chip.style.setProperty('--player-color', colorOf(name))
  chip.setAttribute('aria-hidden', 'true')
  return chip
}
