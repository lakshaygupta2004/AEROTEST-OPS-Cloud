"""Personal Gmail submission. No message data or credentials in logs or exceptions."""
from contextlib import contextmanager
import re,smtplib,ssl
from .db import Problem,require

@contextmanager
def transport():
    smtp=None
    try:
        context=ssl.create_default_context()
        context.minimum_version=ssl.TLSVersion.TLSv1_2
        require(context.check_hostname and context.verify_mode==ssl.CERT_REQUIRED,'Certificate verification required',503)
        smtp=smtplib.SMTP('smtp.gmail.com',587,local_hostname='[127.0.0.1]',timeout=10)
        require(smtp.ehlo()[0]==250 and smtp.has_extn('starttls'),'Gmail STARTTLS is unavailable. No sign-in attempted.',502)
        require(smtp.starttls(context=context)[0]==220,'Gmail TLS handshake failed',502)
        require(smtp.ehlo()[0]==250 and smtp.has_extn('auth'),'Gmail authentication unavailable over TLS',502)
        yield smtp
    except Problem:raise
    except smtplib.SMTPAuthenticationError:
        raise Problem('Gmail rejected sign-in. Check the Gmail address and app password.',403) from None
    except smtplib.SMTPDataError as exc:
        if getattr(exc,'smtp_code',None)==552:
            raise Problem('Gmail blocked this attachment (Gmail prohibits .js files inside .zip archives). Select "Verified ExtentReports ZIP (Gmail-safe self-contained offline)" instead.',422) from None
        raise Problem('Gmail rejected message content. Check attachment type and size.',502) from None
    except ssl.SSLError:
        raise Problem('TLS certificate or handshake failed. Check network policy.',502) from None
    except (OSError,smtplib.SMTPServerDisconnected):
        if smtp is None:
            raise Problem('Gmail SMTP unavailable. The connection to smtp.gmail.com:587 failed before sign-in. No email was sent.',502) from None
        raise Problem('Gmail SMTP unavailable or response unconfirmed. Check network policy and Sent Mail before retrying.',502) from None
    except Exception:
        raise Problem('Gmail SMTP unavailable or response unconfirmed. Check network policy and Sent Mail before retrying.',502) from None
    finally:
        if smtp:
            try:smtp.close()
            except Exception:pass

def verify(data):
    address=data.get('address')
    secret=data.get('appPassword')
    require(isinstance(address,str) and re.fullmatch(r'[a-zA-Z0-9.]{1,64}@gmail\.com',address,re.ASCII|re.I),'Enter a personal Gmail address')
    require(isinstance(secret,str) and re.fullmatch('[A-Za-z0-9]{16}',secret.replace(' ','')),'Enter the 16-character Google app password')
    secret=secret.replace(' ','')
    with transport() as smtp:
        smtp.login(address,secret)
        require(smtp.noop()[0]==250,'Gmail could not confirm the authenticated session',502)
    return dict(address=address,secret=secret)

def submit(account,recipient,message):
    with transport() as smtp:
        smtp.login(account['address'],account['secret'])
        require(not smtp.sendmail(account['address'],[recipient],message),'Recipient refused',502)
    return dict(status='smtp_accepted_delivery_unverified')
