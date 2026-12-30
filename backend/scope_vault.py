"""Resolve only a reviewed, site-bound reference for one local child process."""
import json
import os
import re

from cryptography.fernet import Fernet, InvalidToken
from . import db


def resolve(r, scope, *, discovery=False):
    db.eligible(r, 3 if discovery else 4)
    login = scope['login']
    site = r['inputs'].get('website_id')
    db.require(site and site == scope.get('website_id',login.get('website_id')), 'Credential website mismatch', 403)
    if discovery or scope.get('mode'):
        from .web_access import consent
        db.require(scope.get('mode')=='authenticated' and consent(r)==scope,'Review authenticated scope first',403)
    if not discovery:
        reviewed = r['automation']['body']['files'].get('owner-scope.json')
        db.require(reviewed and json.loads(reviewed) == scope, 'Unreviewed credential reference', 403)
    with db.connection() as connection:
        rows = connection.execute("SELECT kind,body FROM profiles WHERE (kind='credentials' AND id=?) OR (kind='websites' AND id=?)", (login['credential_ref'],site))
        profiles = {kind:json.loads(body) for kind,body in rows}
    credential = profiles.get('credentials', {})
    db.require(credential.get('website_id') == site and profiles.get('websites',{}).get('url') == r['inputs']['url'], 'Missing site-bound credential', 403)
    try:
        from . import local_vault
        vkey = local_vault.get_vault_key()
        db.require(vkey, 'Vault handoff unavailable', 403)
        value = Fernet(vkey).decrypt(credential['cipher'].encode()).decode('ascii')
    except (KeyError, ValueError, TypeError, InvalidToken):
        raise db.Problem('Vault handoff unavailable', 403) from None
    if scope.get("mode"):
        try:
            fields=json.loads(value)
            db.require(isinstance(fields,dict) and set(fields)==set(login["fields"]) and
                       all(isinstance(s,str) and 1<=len(s)<=256 and not any(ord(ch)<32 for ch in s) for s in fields.values()),
                       "Check the approved account profile",403)
            return json.dumps(fields,ensure_ascii=True)
        except ValueError:
            raise db.Problem("Check the approved account profile",403) from None
    db.require(re.fullmatch(r'[A-Za-z0-9._~-]{1,512}', value), 'Unsupported synthetic bearer format', 403)
    return value
