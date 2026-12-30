/**
 * AEROTEST OPS — Hash SPA Router & Navigation Registry
 * Clean deterministic route switching without overlapping View Transition ghosts.
 */

import { store } from './store.js';
import { clearAllToasts } from '../components/toast.js';

export const ROUTES = [
  { id: 'overview', label: 'Overview & Orchestrator', group: 'Workflow', icon: 'workflow', breadcrumb: ['Workspace', 'Orchestrator'] },
  { id: 'agent01', label: '01 · Story Intelligence', group: 'Workflow', icon: 'story', breadcrumb: ['Workflow', 'Agent 01 · Story Intelligence'] },
  { id: 'agent02', label: '02 · Test Design', group: 'Workflow', icon: 'table', breadcrumb: ['Workflow', 'Agent 02 · Test Design'] },
  { id: 'agent03', label: '03 · Automation Studio', group: 'Workflow', icon: 'code', breadcrumb: ['Workflow', 'Agent 03 · Automation Studio'] },
  { id: 'agent04', label: '04 · Test Execution', group: 'Workflow', icon: 'play', breadcrumb: ['Workflow', 'Agent 04 · Test Execution'] },
  { id: 'agent05', label: '05 · Reporting & Analytics', group: 'Workflow', icon: 'chart', breadcrumb: ['Workflow', 'Agent 05 · Reporting'] },
  { id: 'agent06', label: '06 · BugHunter', group: 'Workflow', icon: 'bug', breadcrumb: ['Workflow', 'Agent 06 · BugHunter'] },

  { id: 'approvals', label: 'Approval Center', group: 'Governance', icon: 'shieldCheck', breadcrumb: ['Governance', 'Approval Center'] },
  { id: 'traceability', label: 'Traceability Explorer', group: 'Governance', icon: 'gitBranch', breadcrumb: ['Governance', 'Traceability Explorer'] },
  { id: 'tokens', label: 'Token Analyzer', group: 'Governance', icon: 'cpu', breadcrumb: ['Governance', 'Token Analyzer'] },
  { id: 'history', label: 'Run History', group: 'Governance', icon: 'history', breadcrumb: ['Governance', 'Run History'] },

  { id: 'websites', label: 'Websites & Credentials', group: 'Environment', icon: 'globe', breadcrumb: ['Environment', 'Websites & Credentials'] },
  { id: 'doctor', label: 'Environment Doctor', group: 'Environment', icon: 'activity', breadcrumb: ['Environment', 'Environment Doctor'] },
  { id: 'settings', label: 'Settings', group: 'Environment', icon: 'settings', breadcrumb: ['Environment', 'Application Settings'] },
];

export function getRouteMeta(routeId) {
  return ROUTES.find((r) => r.id === routeId) || ROUTES[0];
}

export function navigateTo(routeId, options = {}) {
  const valid = ROUTES.some((r) => r.id === routeId) ? routeId : 'overview';
  const state = store.getState();

  if (state.ui.unsavedChanges && !options.force) {
    const ok = window.confirm('You have unsaved edits in the current workspace. Leave without saving?');
    if (!ok) return false;
  }

  const nextHash = `#/${valid}`;
  if (window.location.hash !== nextHash) {
    window.history.pushState(null, '', nextHash);
  }

  clearAllToasts();
  store.updateUi({
    route: valid,
    unsavedChanges: false,
    timerPopoverOpen: false,
    notificationDrawerOpen: false,
    orchestratorFullscreen: false,
  });

  const main = document.getElementById('workspace-main');
  if (main) main.scrollTop = 0;
  return true;
}

export function initRouter() {
  const syncFromHash = () => {
    const raw = (window.location.hash || '').replace(/^#\/?/, '').trim();
    if (!raw) return;
    const valid = ROUTES.some((r) => r.id === raw) ? raw : 'overview';
    if (store.getState().ui.route !== valid) {
      store.updateUi({ route: valid });
    }
  };
  window.addEventListener('hashchange', syncFromHash);
  syncFromHash();
}
