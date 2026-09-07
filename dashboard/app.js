const state = { events: [], filter: null };
const $ = (id) => document.getElementById(id);
const title = (value) => value.replace('_agent', '').replaceAll('_', ' ');
const formatTime = (value) => {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'unknown';
  const minutes = Math.max(0, Math.round((Date.now() - date.getTime()) / 60000));
  return minutes < 1 ? 'just now' : `${minutes} min ago`;
};
const statusMarkup = (decision) => `<span class="status status-${decision}"><span class="status-dot"></span>${decision.replace('_', ' ')}</span>`;

function render(data) {
  state.events = data.events;
  $('source-badge').textContent = data.source === 'clickhouse' ? 'LIVE CLICKHOUSE' : data.source.includes('simulation') ? 'DEMO + SIMULATION' : 'DEMO STREAM';
  $('source-badge').style.color = data.source === 'clickhouse' ? 'var(--green)' : 'var(--amber)';
  $('source-badge').style.background = data.source === 'clickhouse' ? 'var(--green-soft)' : 'var(--amber-soft)';
  $('updated-at').textContent = `Updated ${formatTime(data.updated_at)}`;
  $('total-requests').textContent = data.totals.requests;
  $('average-risk').textContent = data.totals.avg_risk.toFixed(2);
  $('average-risk-bar').style.width = `${Math.min(100, data.totals.avg_risk * 100)}%`;
  $('step-up-count').textContent = data.counts.step_up;
  $('deny-count').textContent = data.counts.deny;
  renderApprovals(data.pending_approvals || []);
  const total = Math.max(1, data.totals.requests);
  const allowPercent = Math.round((data.counts.allow / total) * 100);
  $('allow-percent').textContent = `${allowPercent}%`;
  const allowStop = (data.counts.allow / total) * 100;
  const stepStop = allowStop + (data.counts.step_up / total) * 100;
  $('decision-donut').style.background = `conic-gradient(var(--green) 0 ${allowStop}%, var(--amber) ${allowStop}% ${stepStop}%, var(--red) ${stepStop}% 100%)`;
  $('decision-legend').innerHTML = [['allow', 'Allowed', 'var(--green)'], ['step_up', 'Held', 'var(--amber)'], ['deny', 'Blocked', 'var(--red)']].map(([key, label, color]) => `<div class="legend-row"><span class="legend-label"><span class="legend-dot" style="background:${color}"></span>${label}</span><span class="legend-value">${data.counts[key]}</span></div>`).join('');
  $('risk-list').innerHTML = data.events.filter((event) => event.decision !== 'allow').sort((a, b) => b.risk_score - a.risk_score).slice(0, 3).map((event) => `<div class="risk-item" data-request="${event.request_id}"><div class="risk-top"><span class="risk-title">${title(event.agent_id)} / ${event.resource_type.replaceAll('_', ' ')}</span><span class="risk-score">${Math.round(event.risk_score * 100)} / 100</span></div><div class="risk-meta">${event.resource_project} · ${event.risk_reasons[0] || 'Policy review required'}</div><div class="factor-stack">${(event.risk_factors || []).map((factor) => `<div class="factor-row"><span>+${String(factor.points).padStart(2, '0')} ${factor.label}</span><span>${factor.evidence}</span></div>`).join('')}</div></div>`).join('') || '<div class="empty">No requests require attention.</div>';
  $('agent-grid').innerHTML = data.agents.map((agent) => `<div class="agent-card" data-risk="${agent.avg_risk > .5 ? 'high' : 'normal'}"><div class="agent-name">${title(agent.agent_id)}</div><div class="agent-stats"><span><strong>${agent.events}</strong>events</span><span><strong>${agent.avg_risk.toFixed(2)}</strong>avg risk</span><span><strong>${agent.last_decision.replace('_', ' ')}</strong>latest</span></div><div class="baseline-list">${(agent.baseline || []).map((item) => `<div><span>${item.label}</span><b>${item.percent}%</b></div>`).join('')}</div>${agent.anomalies ? `<div class="anomaly-note">${agent.anomalies} anomalous request${agent.anomalies === 1 ? '' : 's'}</div>` : ''}</div>`).join('');
  renderTable();
}

function renderApprovals(approvals) {
  $('approval-count').textContent = `${approvals.length} pending`;
  $('approval-list').innerHTML = approvals.map((approval) => `<div class="approval-item"><div class="approval-details"><div class="approval-title"><strong>${title(approval.agent_id)}</strong><span class="risk-score">${Math.round(approval.risk_score * 100)} / 100</span></div><div class="approval-meta">${approval.action} ${approval.tool_name} · ${Object.values(approval.args || {}).join(' · ')}</div><div class="approval-reasons">${(approval.reasons || []).join(' · ')}</div></div><div class="approval-actions"><button class="approve-button" data-approval-action="approve" data-request-id="${approval.request_id}">Approve</button><button class="deny-button" data-approval-action="deny" data-request-id="${approval.request_id}">Deny</button></div></div>`).join('') || '<div class="empty">No requests are waiting for review.</div>';
}

async function decideApproval(requestId, action, button) {
  button.disabled = true;
  try {
    const response = await fetch(`/api/approvals/${encodeURIComponent(requestId)}/${action}`, { method: 'POST' });
    if (!response.ok) throw new Error(`Approval request failed: ${response.status}`);
    await refresh();
  } catch (error) {
    console.error('Approval action failed', error);
    button.disabled = false;
    $('approval-count').textContent = 'Action failed';
  }
}

function renderTable() {
  const events = state.filter ? state.events.filter((event) => event.decision === state.filter) : state.events;
  $('event-table').innerHTML = events.map((event) => `<tr><td>${statusMarkup(event.decision)}</td><td><strong>${title(event.agent_id)}</strong></td><td>${event.resource_type.replaceAll('_', ' ')}<br><span class="mono">${event.resource_id}</span></td><td class="mono">${event.resource_project}</td><td class="mono">${event.risk_score.toFixed(2)}</td><td class="mono">${formatTime(event.event_time)}</td></tr>`).join('') || '<tr><td colspan="6" class="empty">No matching events.</td></tr>';
}

async function refresh() {
  $('refresh').textContent = '…';
  try {
    const response = await fetch('/api/dashboard', { cache: 'no-store' });
    render(await response.json());
  } catch (error) {
    console.error('Dashboard refresh failed', error);
    $('source-badge').textContent = 'OFFLINE';
  } finally { $('refresh').textContent = '↻'; }
}
$('refresh').addEventListener('click', refresh);
$('clear-filter').addEventListener('click', () => { state.filter = null; renderTable(); });
$('approval-list').addEventListener('click', (event) => {
  const button = event.target.closest('[data-approval-action]');
  if (button) decideApproval(button.dataset.requestId, button.dataset.approvalAction, button);
});
$('decision-legend').addEventListener('click', (event) => { const row = event.target.closest('.legend-row'); if (!row) return; const labels = { Allowed: 'allow', Held: 'step_up', Blocked: 'deny' }; state.filter = labels[row.querySelector('.legend-label').textContent.trim()]; renderTable(); });
refresh();
setInterval(refresh, 30000);
