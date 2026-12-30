let csrf;
export async function api(path, method = 'GET', data) {
  if (!csrf && path !== 'session' && !path.startsWith('auth/')) csrf = (await api('session')).csrf;
  const headers = {};
  if (method !== 'GET' && csrf) headers['X-CSRF-Token'] = csrf;
  const upload = data instanceof FormData;
  if (!upload && data) headers['Content-Type'] = 'application/json';
  const res = await fetch('/api/' + path, {
    method, headers, body: upload ? data : JSON.stringify(data)
  });
  if (res.status === 401 && !path.startsWith('auth/')) {
    window.location.href = '/live';
    throw Error('Owner sign-in required');
  }
  const obj = await res.json();
  if (!res.ok) throw Error(obj.message || res.statusText);
  return obj;
}

export function watch(id, refresh) {
  const events = new EventSource('/api/runs/' + id + '/events');
  let seq = 0, poll;
  events.onmessage = msg => {
    if (+msg.lastEventId <= seq) return;
    seq = +msg.lastEventId;
    refresh(JSON.parse(msg.data));
  };
  events.onerror = () => { poll ||= setInterval(() => refresh(null), 3000); };
  events.onopen = () => { clearInterval(poll); poll = null; };
  return () => { events.close(); clearInterval(poll); };
}
