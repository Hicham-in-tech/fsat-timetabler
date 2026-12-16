import csv, re, sys, collections, itertools
rows=list(csv.DictReader(open(sys.argv[1],encoding='utf-8')))
def tmin(s): h,m=s.split(':'); return int(h)*60+int(m)
def rnorm(r):
    r=r.lower().replace('salle tp info','salle info').replace('salle informatique','salle info').replace('tp ','')
    r=re.sub(r'^salle (\d+)$', r'salle td \1', r.strip()); r=re.sub(r'salle td 0?(\d+)', r'salle td \1', r)
    return [x.strip() for x in re.split(r'/', r) if x.strip()]
def tnorm(t):
    t=re.sub(r'\b(Pr|Prs|Dr|Mr|M|Mme|Mlle|Fr)\b\.?','',t)
    out=[]
    for p in re.split(r'/|&',t):
        p=re.sub(r'\b[A-Z][a-z]?\.\s*','',p.strip()).strip(' .')
        p=p.upper().replace('ENS029','ENS029').replace('ENS032','ENS032').replace('ENS021','ENS021').replace('ENS027','ENS027')
        if p: out.append(p)
    return out
ev=[]
for r in rows:
    if not r['enseignant'] and not r['salle']: continue
    ev.append(dict(r, a=tmin(r['debut']), b=tmin(r['fin']), rooms=rnorm(r['salle']), teachers=tnorm(r['enseignant'])))
def ov(x,y): return x['jour']==y['jour'] and x['a']<y['b'] and y['a']<x['b']
tc=[];rc=[]
for x,y in itertools.combinations(ev,2):
    if not ov(x,y): continue
    same_mod = x['intitule'].lower()[:12]==y['intitule'].lower()[:12]
    for t in set(x['teachers'])&set(y['teachers']):
        tc.append((t,x,y,same_mod))
    for rr in set(x['rooms'])&set(y['rooms']):
        if x['promotion']!=y['promotion'] or x['audience']!=y['audience']:
            rc.append((rr,x,y,same_mod))
def fmt(x): return f"{x['promotion']} {x['jour']} {x['debut']} {x['type']} {x['intitule'][:40]} [{x['audience']}] ({x['salle']})"
print('## Chevauchements enseignant :',len(tc))
for t,x,y,s in tc: print(f"- {t}: {fmt(x)}  <->  {fmt(y)}{'  [même module → séance mutualisée probable]' if s else ''}")
print('\n## Chevauchements salle :',len(rc))
for r,x,y,s in rc: print(f"- {r}: {fmt(x)}  <->  {fmt(y)}{'  [même module → mutualisée]' if s else ''}")
# chain rule
chains={'GI1':'GI3','GI3':'GI5','TC-PC1':'TC-CH3','BBE1':'BBE3','BBE3':'BBE5','TC-CH3':'CACQ5'}
chains2=[('TC-PC1','EEIA3'),('TC-CH3','SIE5'),('EEIA3','EEIA5')]
pairs=list(chains.items())+chains2
print('\n## Règle de non-chevauchement S1↔S3 / S3↔S5 (même parcours) :')
byp=collections.defaultdict(list)
for x in rows: byp[x['promotion']].append(dict(x,a=tmin(x['debut']),b=tmin(x['fin'])))
for p,q in pairs:
    n=sum(1 for x in byp[p] for y in byp[q] if ov(x,y))
    print(f"- {p} ↔ {q} : {n} paires de séances qui se chevauchent")
print('\n## Usage du créneau 12h-14h et du samedi :')
for p,L in byp.items():
    mid=sum(1 for x in L if x['a']<14*60 and x['b']>12*60 and x['a']>=12*60-1)
    sat_am=sum(1 for x in L if x['jour']=='SAM' and x['a']<12*60); sat_pm=sum(1 for x in L if x['jour']=='SAM' and x['a']>=14*60)
    slots=set()
    for x in L:
        t=x['a']
        while t < x['b']-15: slots.add((x['jour'], t//120)); t+=120 if x['grille']=='LICENCE' else 105
    days=collections.Counter(d for d,_ in slots)
    mx=max(days.values()) if days else 0
    print(f"- {p}: créneaux distincts occupés/semaine={len(slots)}, 12-14={mid}, samedi matin={sat_am}, samedi après-midi={sat_pm}, max créneaux/jour={mx} (≈{mx*2}h), jours actifs={len(days)}")
