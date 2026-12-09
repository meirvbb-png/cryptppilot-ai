// Crypto Office: a manager agent routes work to role agents (Claude Code CLI, your own subscription).
// Read-only by design: no trading, no private keys.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const AG = path.join(ROOT, 'agents');
const PORT = +process.env.PORT || 8787;
const MARKET = path.join(ROOT, 'tools/market.mjs');
const TOOLS = `Bash(node ${MARKET}:*),WebSearch,WebFetch,Read`;
const jobs = new Map();

const agents = () => fs.readdirSync(AG).filter(d => fs.existsSync(path.join(AG, d, 'role.md'))).map(id => ({
  id, role: fs.readFileSync(path.join(AG, id, 'role.md'), 'utf8').split('\n')[0].replace(/^#\s*/, ''),
}));

function claude(prompt, { cwd = ROOT, system = '', tools = '' } = {}) {
  return new Promise((res, rej) => {
    const a = ['-p', prompt, '--output-format', 'text'];
    if (system) a.push('--append-system-prompt', system);
    if (tools) a.push('--allowedTools', tools);
    const p = spawn('claude', a, { cwd });
    let o = '', e = '';
    p.stdout.on('data', d => o += d); p.stderr.on('data', d => e += d);
    p.on('close', c => c === 0 ? res(o.trim()) : rej(new Error(e.slice(0, 300) || 'claude exit ' + c)));
  });
}

async function runJob(job) {
  try {
    const team = agents();
    job.status = 'planning';
    const plan = await claude(
      `You are the office manager of a crypto research office. Team: ${JSON.stringify(team)}.\nRequest: ${job.text}\n` +
      `Reply with ONLY JSON: {"assignments":[{"agent":"<id>","task":"<specific task>"}]} using 1-3 agents.`);
    const m = plan.match(/\{[\s\S]*\}/);
    const asg = (JSON.parse(m[0]).assignments || []).filter(x => team.some(t => t.id === x.agent));
    if (!asg.length) throw new Error('manager made no valid assignment');
    job.assignments = asg.map(x => ({ ...x, status: 'working', result: '' }));
    job.status = 'working';
    await Promise.all(job.assignments.map(async x => {
      const dir = path.join(AG, x.agent);
      try {
        const mem = fs.readFileSync(path.join(dir, 'memory.md'), 'utf8').slice(-2000);
        x.result = await claude(x.task, {
          cwd: dir, tools: TOOLS,
          system: fs.readFileSync(path.join(dir, 'role.md'), 'utf8') + `\nMarket data tool: node ${MARKET} price|klines|depth SYMBOL [INTERVAL] [LIMIT]. Use exactly this absolute path.\nYou are read-only: never place orders or ask for keys. Memory:\n` + mem,
        });
        x.status = 'done';
        fs.appendFileSync(path.join(dir, 'memory.md'), `\n## ${new Date().toISOString()} ${x.task}\n${x.result.slice(0, 600)}\n`);
      } catch (e) { x.status = 'failed'; x.result = e.message; }
    }));
    job.status = 'summarizing';
    job.report = await claude(
      `You are the office manager. The owner asked: ${job.text}\nTeam results:\n` +
      job.assignments.map(x => `### ${x.agent}\n${x.result}`).join('\n\n') +
      `\n\nWrite a short final answer in the owner's language, flag disagreements and uncertainty. This is research, not financial advice.`);
    job.status = 'done';
  } catch (e) { job.status = 'failed'; job.error = e.message; }
}

const send = (r, c, b, t = 'application/json') => { r.writeHead(c, { 'content-type': t }); r.end(typeof b === 'string' ? b : JSON.stringify(b)); };
http.createServer((req, res) => {
  const u = new URL(req.url, 'http://x');
  if (req.method === 'GET' && u.pathname === '/api/agents') return send(res, 200, agents());
  if (req.method === 'GET' && u.pathname === '/api/jobs') return send(res, 200, [...jobs.values()].reverse());
  if (req.method === 'POST' && u.pathname === '/api/ask') {
    let b = ''; req.on('data', d => b += d); req.on('end', () => {
      const text = (JSON.parse(b || '{}').text || '').trim().slice(0, 2000);
      if (!text) return send(res, 400, { error: 'empty' });
      const job = { id: String(Date.now()), text, status: 'queued', assignments: [] };
      jobs.set(job.id, job); runJob(job); send(res, 200, job);
    }); return;
  }
  if (req.method === 'GET') return send(res, 200, fs.readFileSync(path.join(ROOT, 'web/index.html')), 'text/html; charset=utf-8');
  send(res, 404, { error: 'not found' });
}).listen(PORT, '127.0.0.1', () => console.log('Crypto Office on http://127.0.0.1:' + PORT));
