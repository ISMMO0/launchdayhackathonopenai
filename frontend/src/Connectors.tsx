import { useState } from 'react'
import { Check, Copy } from 'lucide-react'

const PATH_KEY = 'fieldwork.repoPath'
const TOOLS = [
  { name: 'list_projects', args: 'limit, offset', text: 'Lists saved research projects with their status and demo or live label.' },
  { name: 'get_project', args: 'project_id', text: 'Returns one report: competitors, sourced findings, progress and analysis.' },
]

function storedPath() {
  try {
    return localStorage.getItem(PATH_KEY) ?? ''
  } catch {
    return ''
  }
}

function CopyBlock({ label, text }: { label: string; text: string }) {
  const [copied, setCopied] = useState(false)
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 1600)
    } catch {
      setCopied(false)
    }
  }
  return (
    <div className="code-block">
      <div className="code-head">
        <span>{label}</span>
        <button type="button" className="ghost-link" onClick={copy}>
          {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}{copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre><code>{text}</code></pre>
    </div>
  )
}

export function Connectors() {
  const [path, setPath] = useState(storedPath)
  const backend = (path.trim().replace(/\/+$/, '') || '/absolute/path/to/repo') + '/backend'
  const args = ['run', '--directory', backend, '--locked', 'python', '-m', 'launchday.mcp_server']
  const desktop = JSON.stringify({ mcpServers: { fieldwork: { command: 'uv', args } } }, null, 2)
  const cli = `claude mcp add fieldwork -- uv ${args.map(arg => arg.includes(' ') ? `"${arg}"` : arg).join(' ')}`

  function updatePath(value: string) {
    setPath(value)
    try {
      localStorage.setItem(PATH_KEY, value)
    } catch {
      // The snippet still updates without saved storage.
    }
  }

  return (
    <section className="connectors" aria-labelledby="connectors-title">
      <header className="connectors-head">
        <h1 id="connectors-title">Connectors</h1>
        <p>Bring your saved research into an AI assistant. FirstLaunch ships a local MCP server that reads the same database as this app.</p>
      </header>

      <article className="connector">
        <div className="connector-summary">
          <div className="connector-title">
            <h2>FirstLaunch research</h2>
            <span className="status status-complete"><span />Available</span>
          </div>
          <p>Ask Claude, Cursor or any MCP client about markets you have mapped, and it answers from your saved, sourced findings.</p>
          <ul className="connector-facts">
            <li><strong>Read-only</strong>It opens SQLite read-only and cannot start research or change data.</li>
            <li><strong>Local</strong>Runs over stdio on your machine. There is no HTTP listener.</li>
            <li><strong>Same data</strong>Uses the app’s database. Start the app once before connecting.</li>
          </ul>
          <h3>Tools</h3>
          <ul className="tool-list">
            {TOOLS.map(tool => (
              <li key={tool.name}><code>{tool.name}({tool.args})</code><span>{tool.text}</span></li>
            ))}
          </ul>
        </div>

        <div className="connector-setup">
          <label htmlFor="repo-path">Where is this repository on your computer?</label>
          <input id="repo-path" value={path} onChange={event => updatePath(event.target.value)} spellCheck={false}
            autoComplete="off" placeholder="/Users/you/Desktop/OPENAILAUNCHDAYHACK" />
          <CopyBlock label="Claude Code" text={cli} />
          <CopyBlock label="Claude Desktop or Cursor config" text={desktop} />
          <p className="connector-note">
            Using a custom database? Give the MCP client the same absolute <code>RESEARCH_DB</code> as the web app.
          </p>
        </div>
      </article>
    </section>
  )
}
