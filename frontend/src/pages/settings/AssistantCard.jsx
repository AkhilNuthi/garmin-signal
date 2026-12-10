import { useState } from 'react'
import { Bot, Copy, Download, Eye, EyeOff, KeyRound, MemoryStick, RefreshCw, Trash2 } from 'lucide-react'
import { useAgentToken, useClearAnthropicKey, useLlmStatus, usePullModel, useRotateAgentToken, useSaveAnthropicKey, useSavePreferences, useUnloadModel } from '../../api/hooks.js'
import { useMode } from '../../app/providers/ModeProvider.jsx'
import { useToast } from '../../app/providers/ToastProvider.jsx'
import { Button, Card, CardHeader, Field, Pill, Segmented, inputClass } from '../../components/ui/index.jsx'
import page from '../page.module.css'
import styles from './settings.module.css'

const PROVIDERS = [['ollama', 'Local (Ollama)'], ['anthropic', 'Claude API'], ['off', 'Off']]
const CLAUDE_MODELS = [['claude-opus-5-5', 'Opus 5.5'], ['claude-sonnet-5-5', 'Sonnet 5.5'], ['claude-haiku-5-5', 'Haiku 5.5']]

function useCopy() {
  const { notify } = useToast()
  return (text, what) => navigator.clipboard?.writeText(text).then(() => notify(`${what} copied`), () => notify('Copy failed', 'error'))
}

/** Which language model answers Ask Signal and writes weekly reports, plus MCP access for AI assistants. */
export function AssistantCard({ settings }) {
  return (
    <Card id="assistant">
      <CardHeader kicker="AI" title="AI assistants" actions={<Bot size={16} />} />
      <div className={page.stackLg}>
        <ModelSection settings={settings} />
        <McpSection />
      </div>
    </Card>
  )
}

function ModelSection({ settings }) {
  const save = useSavePreferences()
  const status = useLlmStatus()
  const unload = useUnloadModel()
  const { notify } = useToast()
  const assistant = settings.assistant ?? { provider: 'ollama', models: {} }
  const provider = assistant.provider
  const [ollamaModel, setOllamaModel] = useState(assistant.models?.ollama ?? '')
  const onError = e => notify(e.message, 'error')
  const choose = value => save.mutate({ llm_provider: value }, { onSuccess: () => status.refetch(), onError })

  const s = status.data
  const pill = !s ? null : s.privacy === null ? <Pill>Off</Pill>
    : s.reachable && !s.error ? <Pill tone="good" dot="var(--status-good)" title={s.loaded ? `${s.gpu_percent}% of the model is in GPU memory` : undefined}>
      Ready · {s.model}{s.loaded ? ` · ${s.gpu_percent}% GPU` : ''}</Pill>
      : <Pill dot="var(--status-warning)">Needs setup</Pill>

  return (
    <div className={page.stack}>
      <div className={page.between}><b>Ask Signal and weekly reports</b>{pill}</div>
      <Segmented label="Language model" options={PROVIDERS} value={provider} onChange={choose} />
      {provider === 'ollama' && (
        <>
          <p className={page.small}>Runs on this computer with <a href="https://ollama.com" target="_blank" rel="noreferrer">Ollama</a>. Nothing leaves the computer.</p>
          <LocalModelPicker presets={s?.presets ?? []} current={assistant.models?.ollama ?? ollamaModel} onSaved={setOllamaModel} />
        </>
      )}
      {provider === 'anthropic' && <ClaudeSection settings={settings} />}
      {s?.error && provider !== 'off' && <p className={`${page.small} ${styles.error}`}>{s.error}</p>}
      {provider === 'ollama' && s?.gpu_hint && <p className={page.note}>{s.gpu_hint}</p>}
      {provider === 'ollama' && s?.loaded && (
        <div className={page.row}>
          <span className={page.small}>{s.model} is loaded ({formatBytes(s.size_bytes)}). Ollama frees it after {s.keep_alive ?? '10m'} without questions, or when you choose Off.</span>
          <Button size="small" variant="ghost" icon={MemoryStick} disabled={unload.isPending}
            onClick={() => unload.mutate(undefined, { onSuccess: () => notify('GPU memory freed. The next question reloads the model.'), onError })}>
            Free GPU memory now</Button>
        </div>
      )}
    </div>
  )
}

function formatBytes(bytes) {
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`
}

/** Pick the local model: Signal's compact planner, a large model, or any Ollama tag; download it with progress. */
function LocalModelPicker({ presets, current, onSaved }) {
  const save = useSavePreferences()
  const pull = usePullModel()
  const status = useLlmStatus()
  const { notify } = useToast()
  const preset = presets.find(p => p.model === current)
  const [picked, setChoice] = useState(null)  // null until the person picks: follow the saved model as presets load
  const [typed, setCustom] = useState(null)
  const choice = picked ?? preset?.key ?? 'custom'
  const custom = typed ?? (preset ? '' : current)
  const [progress, setProgress] = useState(null)
  const onError = e => notify(e.message, 'error')
  const selected = choice === 'custom' ? null : presets.find(p => p.key === choice)
  const model = (selected?.model ?? custom).trim()
  const options = [...presets.map(p => [p.key, p.label]), ['custom', 'Custom']]
  const saveModel = () => save.mutate({ ollama_model: model }, { onSuccess: () => { onSaved(model); notify('Model saved') }, onError })
  const download = () => {
    setProgress({ status: 'starting' })
    pull.mutate({ model, onProgress: setProgress }, {
      onSuccess: () => { setProgress(null); notify(`${model} downloaded`) },
      onError: e => { setProgress(null); onError(e) },
    })
  }
  const missing = status.data?.error?.includes("isn't downloaded") && status.data?.model === current
  const percent = progress?.total ? Math.round((100 * (progress.completed ?? 0)) / progress.total) : null
  return (
    <div className={page.stack}>
      <Segmented label="Local model" options={options} value={choice} onChange={setChoice} />
      {selected && <p className={page.small}><code>{selected.model}</code>: {selected.note}</p>}
      {choice === 'custom' && (
        <Field label="Ollama model"><input className={inputClass} value={custom} placeholder="e.g. qwen3:8b" onChange={e => setCustom(e.target.value)} /></Field>
      )}
      <div className={page.row}>
        <Button disabled={save.isPending || !model || model === current} onClick={saveModel}>Use this model</Button>
        {selected?.pullable !== false && (
          <Button variant={missing ? 'primary' : 'ghost'} icon={Download} disabled={pull.isPending || !model} onClick={download}>
            {pull.isPending ? (percent != null ? `Downloading… ${percent}%` : 'Downloading…') : 'Download'}</Button>
        )}
      </div>
      {selected?.pullable === false && <p className={page.note}>Not available to download yet. {selected.hint}</p>}
      {progress && <p className={page.note} role="status">{progress.status}{percent != null ? ` (${percent}%)` : ''}</p>}
    </div>
  )
}

function ClaudeSection({ settings }) {
  const save = useSavePreferences()
  const saveKey = useSaveAnthropicKey()
  const clearKey = useClearAnthropicKey()
  const { notify } = useToast()
  const [key, setKey] = useState('')
  const source = settings.assistant?.anthropic_key_source
  const onError = e => notify(e.message, 'error')
  return (
    <div className={page.stack}>
      <p className={`${page.small} ${styles.error}`}>
        Privacy: with Claude, your questions and the numbers that answer them are sent to Anthropic. Nothing is sent unless you choose Claude.
      </p>
      <Segmented label="Claude model" options={CLAUDE_MODELS} value={settings.assistant?.models?.anthropic}
        onChange={value => save.mutate({ anthropic_model: value }, { onError })} />
      {source === 'env' ? (
        <p className={page.small}>The API key comes from <code>ANTHROPIC_API_KEY</code> in the environment.</p>
      ) : source === 'app' ? (
        <div className={page.row}>
          <Pill tone="good" dot="var(--status-good)">API key saved</Pill>
          <Button size="small" variant="ghost" icon={Trash2} disabled={clearKey.isPending}
            onClick={() => clearKey.mutate(undefined, { onSuccess: () => notify('API key removed'), onError })}>Remove</Button>
        </div>
      ) : (
        <form className={styles.formRow} onSubmit={e => { e.preventDefault(); saveKey.mutate(key.trim(), { onSuccess: () => { setKey(''); notify('API key saved') }, onError }) }}>
          <Field label="Claude API key"><input className={inputClass} type="password" value={key} autoComplete="off" placeholder="sk-ant-…" onChange={e => setKey(e.target.value)} /></Field>
          <Button type="submit" variant="primary" icon={KeyRound} disabled={saveKey.isPending || key.trim().length < 20}>{saveKey.isPending ? 'Checking…' : 'Save key'}</Button>
        </form>
      )}
    </div>
  )
}

function McpSection() {
  const { isDemo } = useMode()
  const token = useAgentToken(!isDemo)
  const rotate = useRotateAgentToken()
  const copy = useCopy()
  const { notify } = useToast()
  const [show, setShow] = useState(false)
  const origin = window.location.origin
  const demoCommand = `claude mcp add --transport http signal-demo ${origin}/mcp-demo/`
  if (isDemo) {
    return (
      <div className={page.stack}>
        <b>Use Signal from Claude and other AI assistants (MCP)</b>
        <p className={page.small}>Switch to your own data to get a private access token. The demo athlete is open to any MCP client:</p>
        <CopyLine text={demoCommand} onCopy={() => copy(demoCommand, 'Command')} />
      </div>
    )
  }
  const data = token.data
  const masked = data ? `${data.token.slice(0, 6)}${'•'.repeat(18)}` : '…'
  const command = data ? `claude mcp add --transport http signal ${data.mcp_url} --header "Authorization: Bearer ${data.token}"` : ''
  const desktop = data ? JSON.stringify({ mcpServers: { signal: { command: 'npx', args: ['mcp-remote', data.mcp_url, '--header', `Authorization: Bearer ${data.token}`] } } }, null, 2) : ''
  return (
    <div className={page.stack}>
      <b>Use Signal from Claude and other AI assistants (MCP)</b>
      <p className={page.small}>
        Gives an assistant read-only access to your data through the Model Context Protocol. The assistant you connect decides where
        the data goes from there, so only connect ones you trust.
      </p>
      <div className={page.row}>
        <code className={styles.token}>{show ? data?.token : masked}</code>
        <Button size="small" variant="ghost" iconOnly icon={show ? EyeOff : Eye} aria-label={show ? 'Hide token' : 'Show token'} onClick={() => setShow(v => !v)} />
        <Button size="small" variant="ghost" icon={RefreshCw} disabled={rotate.isPending}
          onClick={() => rotate.mutate(undefined, { onSuccess: () => notify('New token made. Update your assistants.'), onError: e => notify(e.message, 'error') })}>Rotate</Button>
      </div>
      <div className={page.row}>
        <Button size="small" icon={Copy} disabled={!data} onClick={() => copy(command, 'Claude Code command')}>Copy Claude Code command</Button>
        <Button size="small" icon={Copy} disabled={!data} onClick={() => copy(desktop, 'Claude Desktop config')}>Copy Claude Desktop config</Button>
      </div>
      <p className={page.note}>Also available: the demo athlete at <code>{origin}/mcp-demo/</code>, with no token.</p>
    </div>
  )
}

function CopyLine({ text, onCopy }) {
  return (
    <div className={page.row}>
      <code className={styles.token}>{text}</code>
      <Button size="small" variant="ghost" iconOnly icon={Copy} aria-label="Copy" onClick={onCopy} />
    </div>
  )
}
