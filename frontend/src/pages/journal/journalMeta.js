import { Annoyed, Battery, BatteryFull, BatteryLow, BatteryMedium, BatteryWarning, Frown, Laugh, Meh, Smile } from 'lucide-react'

export const MOODS = [
  { value: 1, label: 'Rough', icon: Frown },
  { value: 2, label: 'Meh', icon: Annoyed },
  { value: 3, label: 'Okay', icon: Meh },
  { value: 4, label: 'Good', icon: Smile },
  { value: 5, label: 'Great', icon: Laugh },
]

export const ENERGY = [
  { value: 1, label: 'Drained', icon: BatteryWarning },
  { value: 2, label: 'Low', icon: BatteryLow },
  { value: 3, label: 'Steady', icon: Battery },
  { value: 4, label: 'Charged', icon: BatteryMedium },
  { value: 5, label: 'Buzzing', icon: BatteryFull },
]

export const PRESET_TAGS = ['great sleep', 'sore', 'work stress', 'travel', 'sick', 'race', 'rest day', 'heat']

/**
 * Overlay layers for the month grid. Each layer tints cells with ONE hue whose strength
 * encodes magnitude (sequential), so the calendar never becomes a rainbow.
 */
export const LAYERS = {
  training: {
    label: 'Training', color: 'var(--series-1)',
    value: (day, max) => (max ? day.load / max : 0),
    describe: day => (day.training_seconds ? `${Math.round(day.training_seconds / 60)} min training` : 'Rest day'),
  },
  steps: {
    label: 'Steps', color: 'var(--series-3)',
    value: day => (day.steps && day.step_goal ? Math.min(1, day.steps / day.step_goal) : 0),
    describe: day => (day.steps != null ? `${day.steps.toLocaleString()} steps${day.step_goal_met ? ', goal met' : ''}` : 'No steps'),
  },
  sleep: {
    label: 'Sleep', color: 'var(--series-7)',
    value: day => (day.sleep_score ? Math.max(0, (day.sleep_score - 40) / 60) : 0),
    describe: day => (day.sleep_score != null ? `sleep score ${Math.round(day.sleep_score)}` : 'No sleep score'),
  },
  mood: {
    label: 'Mood', color: 'var(--series-4)',
    value: day => (day.entry?.mood ? day.entry.mood / 5 : 0),
    describe: day => (day.entry?.mood ? `mood ${MOODS[day.entry.mood - 1].label.toLowerCase()}` : 'No mood logged'),
  },
}
