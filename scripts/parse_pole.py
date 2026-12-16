import csv, re, sys, collections
src, out_long, out_rooms = sys.argv[1:4]
rows = list(csv.reader(open(src, encoding='utf-8')))
FSAT = re.compile(r'^(GI|BBE|CACQ|SIE|EEIA|BDIA|TC-PC|TC-CH|MACQ)', re.I)
def norm(n):
    n=re.sub(r'\s+',' ',n.replace(' Vide','').replace('+DS','')).strip()
    return re.sub(r'^S TD','Salle TD',n)
def blocks(hdr_row, slot_row):
    # returns list of (room, col, slot)
    res=[]; room=None
    for c in range(1, len(hdr_row)):
        if hdr_row[c].strip(): room = hdr_row[c].strip()
        s = slot_row[c].strip() if c < len(slot_row) else ''
        if room and s: res.append((room, c, s))
    return res
long=[]; rooms=collections.OrderedDict()
for h in (0, 9):
    hdr, slots = rows[h], rows[h+1]
    half = 'Matin' if h==0 else 'Après-midi'
    cols = blocks(hdr, slots)
    for room,c,s in cols:
        e=rooms.setdefault(norm(room), [set(), False]); e[0].add(s.replace('_','-')); e[1]=e[1] or '+DS' in room
    for r in rows[h+2:h+8]:
        day = r[0].strip()
        for room,c,s in cols:
            v = r[c].strip() if c < len(r) else ''
            if not v: continue
            owners = [x.strip() for x in v.split('/')]
            fsat = [o for o in owners if FSAT.match(o)]
            ext = [o for o in owners if not FSAT.match(o)]
            long.append(dict(jour=day, demi_journee=half, creneau=s.replace('_','-'),
                             salle=norm(room), occupant=v,
                             proprietaire='FSAT' if fsat and not ext else ('EXTERNE' if ext and not fsat else 'MIXTE')))
with open(out_long,'w',newline='',encoding='utf-8') as f:
    w=csv.DictWriter(f, fieldnames=list(long[0])); w.writeheader(); w.writerows(long)
def rtype(n):
    n=n.lower()
    if n.startswith('amphi'): return 'AMPHI'
    if 'info' in n: return 'SALLE_INFO'
    if 'labo' in n: return 'LABO'
    if 'tp' in n: return 'SALLE_TP'
    if 'atelier' in n: return 'ATELIER'
    return 'SALLE_TD'
with open(out_rooms,'w',newline='',encoding='utf-8') as f:
    w=csv.writer(f); w.writerow(['code_salle','nom','type','capacite','equipements','salle_examen_DS','partagee_pole','creneaux_declares'])
    for n,(s,ds) in rooms.items():
        code=re.sub(r'[^A-Z0-9]+','_',n.upper()).strip('_')
        w.writerow([code, n, rtype(n), '', '', 'OUI' if ds else 'NON','OUI',' '.join(sorted(s))])
c=collections.Counter(x['proprietaire'] for x in long)
print(len(rooms),'salles;',len(long),'occupations;',dict(c))
ext=collections.Counter(o for x in long if x['proprietaire']!='FSAT' for o in x['occupant'].split('/'))
print('codes externes:', sorted(set(re.sub(r'\s*\d.*','',k.strip()) for k in ext if not FSAT.match(k.strip()))))
