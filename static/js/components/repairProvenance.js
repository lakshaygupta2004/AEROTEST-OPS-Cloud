const id = /^[a-f0-9]{32}$/;
const hash = /^[a-f0-9]{64}$/;
const caseId = /^[A-Za-z][A-Za-z0-9_-]{0,48}$/;
const safe = (value, pattern) => typeof value === 'string' && pattern.test(value) ? value : 'Unavailable';
const positive = (value) => Number.isSafeInteger(value) && value > 0;

export function repairProvenance(run) {
  const attempts = run.attempts || [];
  if (!attempts.length) return 'No execution attempt recorded.';
  const a = attempts.findLast(item => Object.values(item.results || {}).some(v => v?.status === 'failed'));
  if (!a) return 'No failed cases recorded.';
  const approved = ['documents', 'automation'].every(key => {
    const gate = run.approvals?.[key], artifact = run[key];
    return gate?.status === 'approved' && positive(artifact?.revision) && gate.revision === artifact.revision &&
      hash.test(artifact.hash) && gate.hash === artifact.hash;
  });
  const current = a === attempts.at(-1) && a.status === 'completed' && id.test(a.id) && id.test(run.run_id) &&
    approved && a.revision === run.automation.revision && a.hash === run.automation.hash;
  const lines = [current ? 'Current failure · latest completed attempt, approved revision'
    : 'Not current · historical, incomplete, or no longer approved',
    `Run: ${safe(run.run_id, id)}`, `Attempt: ${safe(a.id, id)}`, `Revision: ${positive(a.revision) ? a.revision : 'Unavailable'}`,
    `Hash: ${safe(a.hash, hash)}`];
  for (const [key, result] of Object.entries(a.results)) {
    if (result?.status !== 'failed') continue;
    // Runners emit exception class names. Never show free-form messages, logs or action values here.
    const error = safe(result.error, /^(?:[A-Z][a-zA-Z0-9]{0,60}(?:Error|Exception)|Error|Exception)$/);
    lines.push(`Case: ${safe(key, caseId)} · Step: ${positive(result.step) ? result.step : 'Unavailable'} · Error: ${error}`);
  }
  return lines.join('\n');
}
