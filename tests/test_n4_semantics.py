"""Logical records only: no archive, native tool, or checksum needed for rejection tests."""
from copy import deepcopy
from decimal import Decimal
import unittest

from release.n4_v2.verify_report import load, reconcile_allure, reconcile_extent, reconcile_source


class SemanticRecords(unittest.TestCase):
    keys = ('SYN-Accept', 'SYN-Reject')
    span = {'SYN-Accept': (1000, 2125), 'SYN-Reject': (3000, 4000)}

    def setUp(self):
        first, second = self.keys
        self.log = [dict(test=first, status='passed', at=Decimal('2.125'), duration=Decimal('1.125')),
                    dict(test=second, status='passed', at=4, duration=1)]
        self.doc = dict(id='offline-chromium', started=0, ended=5, results=dict(zip(self.keys, self.log)))
        self.tsv = 'SYN-Accept\tPASS\t1.125 seconds\t1000\t2125\nSYN-Reject\tPASS\t1.000 seconds\t3000\t4000'
        self.events = [dict(run='synthetic-portability', attempt=('offline-chromium' if i else None),
                            test=test, correlation=f'{i:032x}', timestamp=f'2026-01-02T00:00:0{i}Z', agent=agent, event=state)
                       for i,(agent,state,test) in enumerate([
                           ('agent04','started',None), ('execution','passed',first), ('execution','passed',second),
                           ('agent04','completed',None), ('agent05','started',None), ('agent05','completed',None),
                           ('agent06','started',None), ('agent06','completed',None)])]

    def test_source_projection(self):
        self.assertEqual(reconcile_source(self.doc,self.tsv,self.log,self.events),self.span)
        for old,new in [('SYN-Reject','SYN-Accept'), ('PASS','FAIL'), ('1.125','1.124'), ('1000\t','1001\t'), ('2125','2126')]:
            with self.subTest(field=old), self.assertRaisesRegex(ValueError,'TSV'):
                reconcile_source(self.doc,self.tsv.replace(old,new,1),self.log,self.events)
        with self.assertRaisesRegex(ValueError,'Duplicate JSON'):
            load('{"SYN-Accept":1,"SYN-Accept":2}')
        with self.assertRaisesRegex(ValueError,'Execution records'):
            reconcile_source(self.doc,self.tsv,self.log[:1]+self.log,self.events)

    def test_log_contract(self):
        for index,field,value in [(2,'correlation',self.events[1]['correlation']), (1,'correlation',''),
                (0,'attempt','offline-chromium'), (4,'attempt',None), (3,'run','elsewhere'), (2,'test',self.keys[0]),
                (6,'timestamp',self.events[0]['timestamp']), (-1,'event','failed')]:
            events=deepcopy(self.events); events[index][field]=value
            with self.subTest(index=index,field=field), self.assertRaises(ValueError):
                reconcile_source(self.doc,self.tsv,self.log,events)
        for events in [self.events[:-1], self.events+[self.events[-1]], self.events[:4]+self.events[5:6]+self.events[4:5]+self.events[6:]]:
            with self.assertRaises(ValueError): reconcile_source(self.doc,self.tsv,self.log,events)

    def test_spark_projection(self):
        def row(key, start, stop, duration):
            return f'''<li class="test-item" status="pass"><p class="name">{key}</p>
                <span>12:00:0{start} AM</span> / <span>{duration}</span><h5 class="test-status text-pass">{key}</h5>
                <span class='badge badge-success'>01.01.1970 12:00:0{start} AM</span>
                <span class='badge badge-danger'>01.01.1970 12:00:0{stop} AM</span>
                <span class='badge badge-default'>{duration}</span><span class="badge pass-bg log float-right">Pass</span>
                <tr class="event-row"><td><span class="badge log pass-bg">Pass</span></td><td>12:00:0{stop} AM</td>
                <td>1.{duration[-3:]} seconds</td></tr></li>'''
        first,second=self.keys
        rows=[row(first,1,2,'00:00:01:125'),row(second,3,4,'00:00:01:000')]
        dashboard='''<p>Started</p><h3>1970-01-01 00:00:01.000 UTC</h3><p>Ended</p><h3>1970-01-01 00:00:04.000 UTC</h3>
            <p>Tests Passed</p><h3>2</h3><p>Tests Failed</p><h3>0</h3><b>2</b> tests passed</small></div><div><small><b>0</b> tests failed,
            <b>0</b> skipped, <b>0</b> others</small><script>var timeline = {"SYN-Accept":1.125,"SYN-Reject":1}</script>'''
        html=''.join(rows)+dashboard
        reconcile_extent(html,self.span)
        for old,new in [(rows[1],rows[0]), ('00:01.000 UTC','00:01.001 UTC'), ('00:04.000 UTC','00:03.999 UTC'),
                        ('2</h3>','1</h3>'), ('>0</b> skipped','>1</b> skipped'), ('1.125,','1.126,'),
                        ('01.01.1970 12:00:01','01.01.1970 12:00:02'), ('01.01.1970 12:00:04','01.01.1970 12:00:05')]:
            with self.subTest(field=old), self.assertRaises(ValueError): reconcile_extent(html.replace(old,new),self.span)

    def test_allure_projection(self):
        raw=[dict(fullName=k,name=f'test_requirement[{k}]',status='passed',start=a,stop=b) for k,(a,b) in self.span.items()]
        cases=[dict(**r,time=dict(start=r['start'],stop=r['stop'],duration=r['stop']-r['start'])) for r in raw]
        summary=dict(statistic=dict(total=2,passed=2,broken=0,failed=0,unknown=0,skipped=0),
                     time=dict(start=1000,stop=4000,duration=3000,minDuration=1000,maxDuration=1125,sumDuration=2125))
        reconcile_allure(raw,cases,summary,self.span)
        for field in ('start','stop','duration'):
            bad=deepcopy(cases); bad[0]['time'][field]+=1
            with self.subTest(field=field), self.assertRaises(ValueError): reconcile_allure(raw,bad,summary,self.span)
        for section,field in [('statistic','failed'),('time','start')]:
            bad=deepcopy(summary); bad[section][field]+=1
            with self.assertRaises(ValueError): reconcile_allure(raw,cases,bad,self.span)
