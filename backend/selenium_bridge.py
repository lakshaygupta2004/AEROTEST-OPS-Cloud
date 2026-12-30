"""Observe ChromeDriver's own Chrome. Only the generated runner may publish a port."""
import json
import re
from playwright.sync_api import sync_playwright, Error
from .observer import Observer
from .target_scope import install_guard, scoped_documents


def read_marker(path, stop, done):
    # Windows can briefly deny reads while the runner replaces handshake markers.
    for attempt in range(10):
        try:
            return path.read_text(encoding="utf8")
        except FileNotFoundError:
            return None
        except PermissionError:
            if attempt == 9:
                raise
            if stop.is_set() or done.wait(.02):
                return None


class ReviewedSteps:
    def __init__(self, cases):
        self.cases, self.case, self.step, self.pending = cases, None, 0, None

    def boundary(self, marker):
        match = re.fullmatch(r'([A-Za-z][A-Za-z0-9_-]{0,48}) ([1-9][0-9]?)',marker)
        if not match or self.pending:
            raise ValueError('Invalid reviewed boundary')
        case, step = match[1], int(match[2])
        actions = self.cases.get(case, ())
        if self.case not in (None,case) or step != self.step+1 or step > len(actions):
            raise ValueError('Unreviewed action sequence')
        self.case, self.step = case, step
        action = actions[step-1]
        if action['operation'] in ('vault_login','click_dismiss','click_accept'):
            self.pending = (marker, action)

    def consume(self, marker):
        if self.pending is None or marker != self.pending[0]:
            raise ValueError('Unexpected scoped action')
        _, action = self.pending
        self.pending = None
        return action


def scoped_action(context, page, documents, relay, action, timeout):
    if context.pages != [page] or page.url not in documents:
        raise ValueError('Scoped action requires one approved top-level page')
    control = page.locator(action['selector'])
    if action['operation'] == 'vault_login':
        if not relay.login or not relay.credential or relay.session:
            raise ValueError('Missing or already consumed login authorization')
        relay.login_armed = True
        try:
            with page.expect_response(lambda r:r.url == relay.login and r.status == 204,timeout=timeout):
                control.click(timeout=timeout)
            if not relay.session:
                raise ValueError('Unconfirmed synthetic login')
        finally:
            relay.login_armed = False
    elif action['operation'] == 'click_dismiss':
        dismissed = []
        def dismiss(dialog):
            dismissed.append(dialog.type in ('alert','confirm'))
            dialog.dismiss()
        page.once('dialog',dismiss)
        control.click(timeout=timeout)
        if dismissed != [True]:
            raise ValueError('Expected one native alert or confirmation')
    else:
        raise ValueError('Unsupported scoped action')


def observe(folder, url, stop, done, lines, review=None, vault_value=None):
    def publish(frame):
        if frame.get("step") and not lines.full():
            lines.put("STUDIO "+json.dumps(frame))

    def wait():
        return stop.is_set() or done.wait(.06)

    with sync_playwright() as pw:
        while not wait():
            address=folder/".driver"
            port=read_marker(address,stop,done)
            if port is None:
                continue
            if not re.fullmatch("[0-9]{1,5}",port):
                raise ValueError("Invalid driver port")
            browser=pw.chromium.connect_over_cdp("http://127.0.0.1:"+port,timeout=8000)
            obs=None
            try:
                context=browser.contexts[0]
                if review is not None:
                    scope = review['policy']
                    steps = ReviewedSteps(review['cases'])
                else:
                    config=json.loads((folder/'config.json').read_text(encoding='utf8'))
                    scope=json.loads((folder/'owner-scope.json').read_text(encoding='utf8')) if config.get('scoped') else None
                    if vault_value or scope and 'login' in scope:
                        raise ValueError('Missing host review for private Studio run')
                    steps = None
                managed=scope and scope.get('mode')
                if managed:
                    from .web_policy import web_guard,controlled_action,documents as approved_documents
                    if not steps:raise ValueError('Missing host review')
                    documents=approved_documents(url,scope)
                    relay=web_guard(context,url,scope,vault_value)
                else:
                    documents = scoped_documents(url,scope) if scope else ()
                    relay = install_guard(context,url,scope,vault_value)
                page = context.pages[0]
                if managed:pass
                elif scope and 'login' in scope:
                    def private_login_route(route):
                        try:
                            permitted = (relay.login_armed and context.pages == [page] and
                                         route.request.frame == page.main_frame and page.url in documents)
                        except Error:
                            permitted = False
                        if permitted:
                            return relay.handle(route)
                        route.abort()
                    context.route(relay.login,private_login_route)
                else:
                    obs=Observer(page,url,publish,scoped=documents)
                    obs.png=True
                address.unlink()
                boundary=folder/".boundary"
                while browser.is_connected() and not address.exists() and not wait():
                    (obs.page if obs else page).wait_for_timeout(45)
                    message=read_marker(boundary,stop,done)
                    marker=folder/'.scoped-action'
                    action_marker=read_marker(marker,stop,done)
                    if action_marker is not None:
                        if not steps or message is not None or stop.is_set() or done.is_set():
                            raise ValueError('Missing reviewed boundary')
                        action=steps.consume(action_marker)
                        if managed:
                            controlled_action(relay,context.pages[-1],action,review['timeout']*1000)
                        else:scoped_action(context,page,documents,relay,action,review['timeout']*1000)
                        marker.unlink()
                    elif message is not None:
                        if steps:
                            steps.boundary(message)
                            if managed:
                                if relay.block:raise ValueError('Scoped request blocked')
                                action=steps.cases[steps.case][steps.step-1]
                                relay.armed=None
                                if action['operation'] in ('fill','click','select','press'):
                                    relay.interacted=True
                                if action['operation']=='click':
                                    relay.arm(dict(action,selector=scope['controls'][action['selector']][0]))
                        if obs:
                            test,step=message.split()
                            obs.boundary(test,int(step),None,folder,lambda:stop.is_set() or done.is_set())
                        boundary.unlink()
                    elif getattr(obs,"step",None):
                        try:
                            obs.frame()
                        except Error:
                            if browser.is_connected() and not address.exists():
                                obs.log(error="Frame unavailable")
                        if browser.is_connected():
                            obs.page.wait_for_timeout(110)
            except Error:
                if browser.is_connected() and (obs is None or not obs.original.is_closed()):
                    raise
            finally:
                if browser.is_connected():
                    browser.close()
