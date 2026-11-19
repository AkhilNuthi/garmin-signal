import { Sparkles } from 'lucide-react'
import { usePredictions } from '../../api/hooks.js'
import { Card, CardHeader, InfoTip, Pill } from '../../components/ui/index.jsx'
import { formatDate } from '../../lib/format.js'
import { illnessLevel, latestByTarget, servedBy, skillPercent } from '../../lib/predictions.js'
import page from '../page.module.css'
import styles from './recovery.module.css'

const SCENARIOS = [['rest', 'Rest day'], ['typical', 'Typical session'], ['hard', 'Hard session']]
const METRICS = [['hrv_ms', 'HRV', 'ms'], ['resting_hr', 'Resting HR', 'bpm']]
const LEVEL_TONE = { normal: 'var(--status-good)', watch: 'var(--status-warning)', alert: 'var(--status-critical)' }

/** Tomorrow's recovery forecast from the ML service; renders nothing until forecasts exist. */
export function TomorrowCard() {
  const predictions = usePredictions()
  const items = predictions.data?.items
  const recovery = latestByTarget(items, 'recovery_next_day')
  const illness = latestByTarget(items, 'illness_signal')
  const anyRecovery = Object.keys(recovery).length > 0
  if (!anyRecovery && !illness.illness_signal) return null

  const sample = Object.values(recovery)[0]
  return (
    <Card>
      <CardHeader kicker="Forecast" title={sample ? `Tomorrow morning · ${formatDate(sample.target_date)}` : 'Forecast'} actions={
        <InfoTip label="How these forecasts work">
          From the Signal ML service. Every candidate is backtested on your own history. A model is shown only if it beats the best simple baseline by at least 10% with honest ranges; otherwise the baseline is. Ranges are 80% conformal intervals. Not medical advice.
        </InfoTip>
      } />
      <div className={page.stackLg}>
        {anyRecovery && <div className={page.grid2}>{METRICS.map(([key, label, unit]) => <Metric key={key} rows={recovery} prefix={key} label={label} unit={unit} />)}</div>}
        {illness.illness_signal && <IllnessRow signal={illness} />}
      </div>
    </Card>
  )
}

function Metric({ rows, prefix, label, unit }) {
  const typical = rows[`${prefix}_typical`] ?? rows[`${prefix}_rest`]
  if (!typical) return null
  const served = servedBy(typical.model_version)
  const skill = skillPercent(typical.baseline_skill)
  const fmt = v => Math.round(v)
  return (
    <div className={page.stack}>
      <div className={page.between}>
        <b>{label}</b>
        <Pill dot={served.isBaseline ? 'var(--muted)' : 'var(--status-good)'} title={typical.model_version}>
          <Sparkles size={11} /> {served.isBaseline ? `Baseline: ${served.label}` : served.label}
        </Pill>
      </div>
      {served.isBaseline ? (
        <>
          <div className={styles.forecastValue}>{fmt(typical.point)} <small>{unit}</small></div>
          <span className={page.muted}>80% range {fmt(typical.lo)}–{fmt(typical.hi)} {unit}</span>
          <span className={page.note}>No model has beaten {served.label} by 10% on your data yet, so your training plan doesn't change this forecast.</span>
        </>
      ) : (
        <ul className={styles.scenarios}>
          {SCENARIOS.map(([key, name]) => rows[`${prefix}_${key}`] && (
            <li key={key}>
              <span className={page.muted}>{name}</span>
              <b className="num">{fmt(rows[`${prefix}_${key}`].point)} {unit}</b>
              <span className={page.small}>{fmt(rows[`${prefix}_${key}`].lo)}–{fmt(rows[`${prefix}_${key}`].hi)}</span>
            </li>
          ))}
        </ul>
      )}
      {skill != null && <span className={page.small}>In backtests, {skill}% less error than "same as today".</span>}
    </div>
  )
}

function IllnessRow({ signal }) {
  const score = signal.illness_signal.point
  const level = illnessLevel(score)
  const parts = Object.entries(signal).filter(([k]) => k.startsWith('illness_z_')).map(([k, v]) => `${k.replace('illness_z_', '').replace('_ln', '').replace('_', ' ')} ${v.point >= 0 ? '+' : ''}${v.point.toFixed(1)}`)
  return (
    <div className={page.between}>
      <span>Illness / overreaching signal <span className={page.muted}>· {formatDate(signal.illness_signal.target_date)}</span></span>
      <Pill dot={LEVEL_TONE[level]} title={`Robust z-scores vs your last 60 days (worse = positive): ${parts.join(', ')}`}>
        {level} · {score.toFixed(1)}
      </Pill>
    </div>
  )
}
