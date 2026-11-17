import {
  Activity, Bike, Dumbbell, Footprints, HeartPulse, Mountain, PersonStanding, Waves, Volleyball, Feather, Leaf,
} from 'lucide-react'

// Colour follows the sport (never its rank) and uses the validated categorical order,
// so stacked charts keep adjacent slots distinguishable for colour-vision deficiency.
// The CSS custom properties are defined per theme in styles/tokens.css.
const SPORTS = {
  Run: { icon: Footprints, slot: 1 },
  Football: { icon: Volleyball, slot: 2 },
  Badminton: { icon: Feather, slot: 3 },
  Walk: { icon: PersonStanding, slot: 4 },
  Hike: { icon: Mountain, slot: 5 },
  Ride: { icon: Bike, slot: 6 },
  Strength: { icon: Dumbbell, slot: 7 },
  Racquet: { icon: Feather, slot: 7 },
  Swim: { icon: Waves, slot: 7 },
  Yoga: { icon: Leaf, slot: 7 },
  Cardio: { icon: HeartPulse, slot: 8 },
}
const FALLBACK = { icon: Activity, slot: 0 }

/** @param {string} sport */
export function sportMeta(sport) {
  const meta = SPORTS[sport] ?? FALLBACK
  return { ...meta, color: meta.slot ? `var(--series-${meta.slot})` : 'var(--series-other)' }
}

/** Stable stacking order: categorical slot, then name. @param {string[]} sports */
export function orderSports(sports) {
  return [...sports].sort((a, b) => (sportMeta(a).slot || 99) - (sportMeta(b).slot || 99) || a.localeCompare(b))
}
