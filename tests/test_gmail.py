import ssl,secrets,threading
from unittest.mock import patch
from email.parser import BytesParser
from email.policy import default
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
from test_personal import service,app,m,db,automation,pytest
from backend import gmail_smtp as g

def test_tls():
    with patch.object(g.smtplib,'SMTP') as factory:
        smtp=factory.return_value
        smtp.ehlo.return_value=(250,b'')
        smtp.has_extn.return_value=False
        with pytest.raises(db.Problem):g.verify(dict(address='example@gmail.com',appPassword=secrets.token_hex(8)))
        smtp.login.assert_not_called()
        smtp.has_extn.return_value=True
        smtp.starttls.side_effect=ssl.SSLCertVerificationError()
        with pytest.raises(db.Problem):g.verify(dict(address='example@gmail.com',appPassword=secrets.token_hex(8)))
        smtp.login.assert_not_called()
        ctx=smtp.starttls.call_args.kwargs['context']
        assert ctx.verify_mode==ssl.CERT_REQUIRED and ctx.check_hostname
        smtp.starttls.side_effect=None
        smtp.starttls.return_value=(220,b'')
        smtp.noop.return_value=(250,b'')
        account=g.verify(dict(address='example@gmail.com',appPassword=secrets.token_hex(8)))
        assert smtp.login.called and not smtp.sendmail.called

def test_review(service):
    owner=db.uid()
    message=dict(recipient='reader@example.invalid',body='Test only',subject='Hello',template='daily',testOnly=True)
    fake=dict(address='example@gmail.com',secret=secrets.token_hex(8))
    with patch.object(g,'verify',return_value=fake),patch.object(g,'submit',return_value=dict(status='smtp_accepted_delivery_unverified')) as submit:
        m.process(owner,service,'gmail',dict(confirmed=True))
        preview=m.process(owner,service,'preview',message)
        assert preview['provider']=='gmail' and service['run_id'] not in preview['html']
        with pytest.raises(db.Problem):m.process(owner,service,'send_mail',dict(id=preview['id']))
        with pytest.raises(db.Problem):m.process(owner,service,'send_mail',dict(id='stale',approved=True))
        submit.assert_not_called()
        approval=dict(id=preview['id'],approved=True)
        result=m.process(owner,service,'send_mail',approval)
        assert result['status']=='smtp_accepted_delivery_unverified'
        with pytest.raises(db.Problem):m.process(owner,service,'send_mail',approval)
        assert submit.call_count==1
        msg=BytesParser(policy=default).parsebytes(submit.call_args.args[2])
        assert 'From' in msg and 'X-Unsent' not in msg and msg['To']==message['recipient']
        preview=m.process(owner,service,'preview',message)
        m.process(owner,service,'disconnect',{})
        with pytest.raises(db.Problem):m.process(owner,service,'send_mail',dict(id=preview['id'],approved=True))

def test_gmail_remains_session_bound_until_disconnect(service):
    owner=db.uid()
    fake=dict(address='example@gmail.com',secret=secrets.token_hex(8))
    with patch.object(g,'verify',return_value=fake):
        m.process(owner,service,'gmail',dict(confirmed=True))
    with patch.object(m.time,'time',return_value=m.time.time()+86400):
        assert m.process(owner,service,'state',{})['provider']=='gmail'
        assert not m.process(db.uid(),service,'state',{})['connected']
        m.process(owner,service,'disconnect',{})
        assert not m.process(owner,service,'state',{})['connected']

def test_masked(service):
    server=make_server('127.0.0.1',0,app,threaded=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    host='http://127.0.0.1:'+str(server.server_port)
    try:
        with sync_playwright() as pw,patch.object(g,'verify',return_value=dict(address='example@gmail.com',secret=secrets.token_hex(8))),patch.object(g,'submit') as submit:
            b=pw.chromium.launch(env=automation.safe_env())
            page=b.new_page(service_workers='block')
            # The Windows headless shell denies system notifications. Capture
            # dispatches in this isolated browser without posting to Windows.
            page.add_init_script("""window.alertEvents=[];
              window.Notification=class {
                static permission='granted';
                static async requestPermission(){return this.permission;}
                constructor(title,options){window.alertEvents.push(options.body);}
              };""")
            page.route('**/*',lambda rt:rt.continue_() if rt.request.url.startswith(host+'/') else rt.abort())
            page.set_default_timeout(15000)
            page.goto(host+'/live')
            page.click('[data-side-nav="connections"]')
            expect(page.locator('#personal-template option')).to_have_count(10)
            for sel in ('#gmail-address','#gmail-app'):
                assert page.get_attribute(sel,'type')=='password'
                page.fill(sel,secrets.token_hex(8))
            page.click('#gmail-verify')
            expect(page.locator('#test-type')).to_contain_text('Test only')
            assert not page.input_value('#gmail-address') and not page.input_value('#gmail-app')
            assert page.locator('#personal-attach').is_disabled()
            page.fill('#personal-to','reader@example.invalid')
            page.click('#personal-preview')
            expect(page.locator('#personal-summary')).to_contain_text('GMAIL')
            page.once('dialog',lambda d:d.dismiss())
            page.click('#send_mail')
            submit.assert_not_called()
            assert page.evaluate('Notification.permission')=='granted'
            page.click('#desktop-opt')
            page.wait_for_function("!document.querySelector('#desktop-opt').disabled")
            assert 'enabled' in page.inner_text('#personal-result'),page.inner_text('#personal-result')
            expect(page.locator('#desktop-opt')).to_have_text('Disable desktop alerts')
            page.click('[data-side-nav="overview"]')
            page.evaluate("""async () => (await import('/static/js/personalMail.js'))
              .notifyRunEvent('test',{type:'report.generated',seq:1})""")
            assert 'report.generated' in page.evaluate('alertEvents')
            page.reload()
            page.click('[data-side-nav="connections"]')
            expect(page.locator('#personal-account')).to_contain_text('Gmail verified')
            expect(page.locator('#desktop-opt')).to_have_text('Disable desktop alerts')
            page.click('#desktop-opt')
            expect(page.locator('#desktop-opt')).to_have_text('Enable desktop alerts')
            page.evaluate("""async () => (await import('/static/js/personalMail.js'))
              .notifyRunEvent('test',{type:'report.generated',seq:2})""")
            assert not page.evaluate('alertEvents')
            page.click('#gmail-disconnect')
            expect(page.locator('#personal-account')).to_contain_text('No mailbox')
            b.close()
    finally:server.shutdown()
