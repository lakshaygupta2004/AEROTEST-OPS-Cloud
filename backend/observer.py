"""Shared by manual sessions and the generated Playwright runner."""
import base64
import json
import time
import re
from pathlib import Path

DOM = """el => {
 const path=[], css=[];
 for(let n=el;n;n=n.parentElement){
  const tag=n.localName;
  if(!/^[a-z][a-z0-9-]{0,48}$/.test(tag))return null;
  const siblings=[...n.parentElement?.children||[]].filter(x=>x.localName===tag);
  const i=siblings.indexOf(n)+1||1;
  path.unshift(tag+'['+i+']');css.unshift(tag+':nth-of-type('+i+')')
 }
 const locator=css.join(' > '),xpath='/'+path.join('/'),rect=el.getBoundingClientRect();
 const role=el.getAttribute('role')||({button:'button',input:'textbox',a:'link',select:'combobox',textarea:'textbox',output:'status'})[el.localName];
 return {tag:el.localName,css:locator,xpath,depth:path.length,
 box:[rect.x,rect.y,rect.width,rect.height],
 cssMatches:document.querySelectorAll(locator).length,
 xpathMatches:document.evaluate(xpath,document,null,7,null).snapshotLength,
 role:/^(button|textbox|checkbox|combobox|link|status|radio|heading|navigation|main|list|listitem|dialog|alert|switch|searchbox|spinbutton)$/.test(role)?role:null,disabled:el.matches(':disabled'),
 ariaLabelPresent:el.hasAttribute('aria-label'),required:el.matches(':required'),
 expanded:el.getAttribute('aria-expanded')==='true'}
}"""


class Observer:
    def __init__(self, page, url, send, scoped=()):
        self.scoped = scoped
        self.page = self.original = page
        self.url, self.send = url, send
        self.manual = False
        self.tabs = []
        self.highlight = None
        self.events = []
        self.attach(page)

    def log(self, **fields):
        self.events = (self.events + [dict(at=time.time(), **fields)])[-40:]

    def attach(self, page):
        self.tabs.append(page)
        page.set_default_timeout(3500)
        def popup(child):
            if self.scoped and len(self.tabs) < 4:
                self.attach(child)
                self.page = child
            else:
                child.close()
        page.on('popup', popup)
        page.on("console", lambda m: self.log(console=m.type, location=m.location.get("lineNumber")))
        page.on("pageerror", lambda e: self.log(error=type(e).__name__))
        def identify(q):
            if not hasattr(q,"trace_id"):
                self.sequence=getattr(self,"sequence",0)+1
                q.trace_id=self.sequence
            return q.trace_id
        page.on("request", lambda q: self.log(id=identify(q),request=q.resource_type, target=q.url==self.url))
        page.on("response", lambda r: self.log(id=identify(r.request),status=r.status, resource=r.request.resource_type))
        page.on("requestfailed", lambda q: self.log(id=identify(q),failed=q.resource_type,reason=q.failure if re.fullmatch("net::ERR_[A-Z_]+",q.failure or "") else "blocked or unavailable"))
        page.on("requestfinished",lambda q:self.log(id=identify(q),resource=q.resource_type, durationMs=q.timing["responseEnd"]))

    def control(self, cmd):
        op = cmd["op"]
        if self.scoped and op not in ('observe','inspect'):
            self.log(blocked='Owner-scoped run is observe only')
            return
        p = self.page
        if op in ("observe","interactive"):
            self.manual = op=="interactive"
            if not self.manual:
                self.page=self.original
                self.page.bring_to_front()
            self.log(mode=op)
        elif op=="inspect":
            x,y=cmd["x"],cmd["y"]
            self.highlight=p.evaluate("""([x,y])=>{
              const el=document.elementFromPoint(x,y); if(!el)return null;
              const r=el.getBoundingClientRect();
              return {...("""+DOM+""")(el),box:[r.x,r.y,r.width,r.height]}
            }""",[x,y])
        elif not self.manual:
            self.log(blocked="Observe mode")
        elif op=="click":
            p.mouse.click(cmd["x"],cmd["y"])
        elif op=="wheel":
            p.mouse.wheel(0,cmd["delta"])
        elif op=="key":
            if p.evaluate("()=>document.activeElement.matches('input[type=password],[autocomplete*=password]')"):
                return
            p.keyboard.press(cmd["key"])
        elif op=="resize":
            p.set_viewport_size(dict(width=cmd["width"],height=cmd["height"]))
        elif op=="new" and len(self.tabs)<4:
            self.page=p.context.new_page()
            self.attach(self.page)
            self.page.goto(self.url)
        elif op=="next":
            self.page=self.tabs[(self.tabs.index(p)+1)%len(self.tabs)]
        elif op=="close" and p!=self.original:
            self.tabs.remove(p)
            p.close()
            self.page=self.original
        elif op in ("reload","back","forward","home"):
            {"back":p.go_back,"forward":p.go_forward,"home":lambda:p.goto(self.url),"reload":p.reload}[op]()
        if op in ("new","next","close") and self.manual:
            self.page.bring_to_front()
        if self.manual and op not in ("inspect","interactive"):
            self.log(action=op)
        if op!="inspect":
            self.highlight=None

    def frame(self):
        p=self.page
        if self.scoped and p.url not in self.scoped:
            return
        png=getattr(self,"png",False)
        image=p.screenshot(type="png" if png else "jpeg",quality=None if png else 58,timeout=3000,
                           mask=[p.locator("input,textarea,[contenteditable],iframe")])
        self.send(dict(format="png" if png else "jpeg",test=getattr(self,"test",None),step=getattr(self,"step",None),jpeg=base64.b64encode(image).decode(),at=time.time(),events=self.events,
                       tab=self.tabs.index(p)+1,tabs=len(self.tabs),interactive=self.manual,
                       element=self.highlight,viewport=p.viewport_size or p.evaluate("()=>({width:innerWidth,height:innerHeight})"),
                       dom=p.locator("body,main,form,section,nav,div,button,input,output,select,textarea,a,[role]").evaluate_all(
                           "els=>els.slice(0,60).map("+DOM+").filter(Boolean)")))

    def boundary(self, test, step, record,folder=Path("."),cancelled=lambda:False):
        """Pause only between actions. Losing the controller aborts the test."""
        self.test,self.step=test,step
        end=time.monotonic()+.38
        deadline=end+90
        while True:
            if cancelled():
                raise InterruptedError()
            control=folder/".control"
            if control.exists():
                cmd=json.loads(control.read_text(encoding="utf8"))
                control.unlink()
                self.control(cmd)
            self.frame()
            if record and not self.manual:
                record(test,step)
                record=None
            if not self.manual and time.monotonic()>=end:
                break
            if time.monotonic()>deadline:
                raise TimeoutError("Handover expired")
            self.page.wait_for_timeout(115)
