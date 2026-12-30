/**
 * AEROTEST OPS — Prompt Validator & Target URL Intelligence
 * Strictly scoped for Agent 01. Never echoes raw secrets in findings.
 */

import { SECRET_PATTERNS, redactSecrets } from './sanitize.js';

const KNOWN_SITE_MAP = [
  { pattern: /\b(shopstream|checkout\s*portal|e-?commerce\s*staging)\b/i, url: 'https://staging.shopstream.example.com/checkout', name: 'ShopStream Staging Checkout', confidence: 0.94 },
  { pattern: /\b(finvault|banking\s*portal|wire\s*transfer)\b/i, url: 'https://uat.finvault.example.com/login', name: 'FinVault UAT Portal', confidence: 0.92 },
  { pattern: /\b(medcare|patient\s*portal|appointment\s*booking)\b/i, url: 'https://qa.medcare.example.com/appointments', name: 'MedCare QA Portal', confidence: 0.91 },
  { pattern: /\b(saucedemo|swag\s*labs)\b/i, url: 'https://www.saucedemo.com', name: 'SauceDemo Sandbox', confidence: 0.95 },
  { pattern: /\b(orangehrm)\b/i, url: 'https://opensource-demo.orangehrmlive.com', name: 'OrangeHRM Demo', confidence: 0.93 },
];

export function isValidHttpUrl(str) {
  if (!str || !String(str).trim()) return false;
  try {
    const parsed = new URL(str.trim());
    return parsed.protocol === 'http:' || parsed.protocol === 'https:';
  } catch {
    return false;
  }
}

export function resolveTargetWebsite(promptText, explicitUrl, savedWebsites = []) {
  const trimmedUrl = (explicitUrl || '').trim();
  if (trimmedUrl) {
    if (isValidHttpUrl(trimmedUrl)) {
      const matchedProfile = savedWebsites.find((w) => trimmedUrl.startsWith(w.url));
      return {
        status: 'resolved',
        url: trimmedUrl,
        source: 'explicit_url',
        label: matchedProfile ? matchedProfile.name : new URL(trimmedUrl).hostname,
        confidence: 1.0,
      };
    }
    return {
      status: 'invalid',
      url: trimmedUrl,
      source: 'explicit_url',
      label: 'Invalid URL format (must begin with https:// or http://)',
      confidence: 0,
    };
  }

  // Check if URL is directly embedded in prompt
  const urlMatch = String(promptText || '').match(/https?:\/\/[^\s"'<>]+/i);
  if (urlMatch && isValidHttpUrl(urlMatch[0])) {
    return {
      status: 'resolved',
      url: urlMatch[0],
      source: 'extracted_from_prompt',
      label: new URL(urlMatch[0]).hostname,
      confidence: 0.96,
    };
  }

  // Check saved website profiles by name
  const lower = String(promptText || '').toLowerCase();
  for (const site of savedWebsites) {
    if (lower.includes(site.name.toLowerCase()) || lower.includes(site.environment.toLowerCase() + ' ' + site.name.toLowerCase())) {
      return {
        status: 'resolved',
        url: site.url,
        source: 'matched_website_profile',
        label: `${site.name} (${site.environment})`,
        confidence: 0.9,
      };
    }
  }

  // Known demonstration domains
  for (const entry of KNOWN_SITE_MAP) {
    if (entry.pattern.test(promptText || '')) {
      return {
        status: 'resolved',
        url: entry.url,
        source: 'inferred_from_prompt',
        label: entry.name,
        confidence: entry.confidence,
      };
    }
  }

  return {
    status: 'ambiguous',
    url: '',
    source: 'unresolved',
    label: 'Target website could not be reliably identified from the prompt',
    confidence: 0,
  };
}

export function validatePromptInput({ promptText, explicitUrl, mode = 'prompt', savedWebsites = [] }) {
  const text = String(promptText || '');
  const issues = [];
  let hasSecrets = false;

  // 1. Secret scanning — NEVER include raw matched text in issue objects
  for (const rule of SECRET_PATTERNS) {
    rule.regex.lastIndex = 0;
    const matches = text.match(rule.regex);
    if (matches && matches.length > 0) {
      hasSecrets = true;
      issues.push({
        severity: 'critical',
        code: rule.id,
        title: `${rule.label} detected (${matches.length} occurrence${matches.length > 1 ? 's' : ''})`,
        detail: 'Sensitive credentials must not be sent directly in prompts. Redact or move them to the Credentials Manager.',
      });
    }
  }

  // 2. URL resolution & validation
  const urlResolution = resolveTargetWebsite(text, explicitUrl, savedWebsites);
  if (urlResolution.status === 'invalid') {
    issues.push({
      severity: 'error',
      code: 'invalid_url',
      title: 'Invalid Target URL',
      detail: 'Provide a valid http:// or https:// URL before running Story Intelligence.',
    });
  } else if (mode === 'jira' && !explicitUrl?.trim()) {
    issues.push({
      severity: 'warning',
      code: 'missing_jira_url',
      title: 'Target URL is mandatory in Jira Mode',
      detail: 'Specify the application URL under test for the selected Jira user story.',
    });
  } else if (mode === 'prompt' && text.trim().length > 10 && urlResolution.status === 'ambiguous') {
    issues.push({
      severity: 'warning',
      code: 'ambiguous_target',
      title: 'Target website could not be reliably identified',
      detail: 'Clarify the target application URL or pick one of your configured Website Profiles.',
    });
  }

  // 3. Objective & ambiguity checks (prompt mode)
  if (mode === 'prompt' && text.trim().length > 0) {
    if (text.trim().length < 28) {
      issues.push({
        severity: 'warning',
        code: 'too_short',
        title: 'Prompt is brief / underspecified',
        detail: 'Include user role, workflow steps, and expected pass/fail behavior for stronger acceptance criteria.',
      });
    }
    const hasObjectiveVerb = /\b(verify|test|validate|check|ensure|assert|login|checkout|submit|reject|error|boundary|search|filter|upload|create|delete)\b/i.test(text);
    if (!hasObjectiveVerb) {
      issues.push({
        severity: 'warning',
        code: 'missing_objective',
        title: 'Testing objective is unclear',
        detail: 'State what should be verified (positive path, negative validation, or boundary cases).',
      });
    }
    if (/\b(everything|all pages|whole site|test it all|do whatever)\b/i.test(text)) {
      issues.push({
        severity: 'warning',
        code: 'ambiguous_scope',
        title: 'Ambiguous test scope detected',
        detail: 'Narrow the scope to specific user journeys (e.g., checkout promo codes & CVV validation) for deterministic test suites.',
      });
    }
  }

  const sanitizedPreview = redactSecrets(text);
  const status = issues.some((i) => i.severity === 'critical' || i.severity === 'error')
    ? 'critical'
    : issues.length > 0
      ? 'warning'
      : text.trim().length > 0
        ? 'clean'
        : 'idle';

  return {
    status,
    hasSecrets,
    issues,
    urlResolution,
    sanitizedPreview,
    canProceed: !issues.some((i) => i.severity === 'critical' || i.severity === 'error'),
  };
}

export function generateRewrittenPrompt(rawText, urlResolution) {
  const safe = redactSecrets(rawText || '').trim();
  const target = urlResolution?.url || 'https://staging.shopstream.example.com/checkout';
  return (
    `Target Application: ${target}\n` +
    `Objective: Validate end-to-end user journey described below with positive, negative, and boundary test coverage.\n` +
    `Scope: ${safe || 'Verify checkout authentication, promo code validation, payment rejection on invalid CVV, and order confirmation.'}\n` +
    `Constraints: Use credential profile from Credentials Manager (no inline secrets). Assert expected validation errors for negative scenarios.`
  );
}
