import re, csv, sys
src, out = sys.argv[1:3]
LIC = {'08':('08:00','09:45'),'10':('10:00','11:45'),'12':('12:00','13:45'),'14':('14:00','15:45'),'16':('16:00','17:45')}
promo=None; grid='LICENCE'; rows=[]
for line in open(src, encoding='utf-8'):
    line=line.rstrip()
    m=re.match(r'^== (.+?) ==', line)
    if m:
        t=m.group(1); grid='MASTER_830' if 'MACQ' in t else 'LICENCE'
        promo=re.split(r'[ (:]', t.replace('TC-PC1 ','TC-PC1').replace('TC-CH3 ','TC-CH3'))[0]
        if 'identique' in line: promo=None
        continue
    if not promo or not re.match(r'^(LUN|MAR|MER|JEU|VEN|SAM) ', line): continue
    day, rest = line[:3], line[4:]
    if grid=='MASTER_830':
        m=re.match(r'(AM|PM)(?: \([^)]*\))? (.*)', rest); half, body = m.groups()
        deb,fin = ('08:30','12:15') if half=='AM' else ('14:30','18:15'); nslots=2
    else:
        m=re.match(r'(\d\d)(?:-(\d\d))? (.*)', rest); h1,h2,body=m.groups()
        deb=LIC[h1][0]; fin=LIC[str(int(h2)-2).zfill(2)][1] if h2 else LIC[h1][1]
        nslots=(int(h2)-int(h1))//2 if h2 else 1
    parts=[p.strip() for p in body.split('|')]
    head=parts[0]
    mt=re.match(r'^(CM/TD/TP|CM/TD|CM/TP|TD/TP|CM|TD|TP|TPS)\b\s*(M\s?-?\d+[\w-]*|-M\d+\w*)?\s*(.*)$', head)
    typ, code, title = (mt.group(1), (mt.group(2) or '').replace(' ','').lstrip('-'), mt.group(3)) if mt else ('', '', head)
    aud = parts[1] if len(parts)>1 else ''
    room = parts[2] if len(parts)>2 else ''
    teach = parts[3] if len(parts)>3 else ''
    rem=''
    for sep in ['   (', '  (', ' (']:
        if sep in teach: teach, rem = teach.split(sep,1); rem='('+rem; break
    if len(parts)==1: rem='Ligne TP/rotation : enseignants, groupes et salles dans l\'intitulé'
    rows.append(dict(promotion=promo, grille=grid, jour=day, debut=deb, fin=fin, nb_creneaux=nslots, type=typ or 'TP',
                     code_module=code, intitule=title.strip(), audience=aud, salle=room, enseignant=teach.strip(), remarque=rem.strip()))
with open(out,'w',newline='',encoding='utf-8') as f:
    w=csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
import collections; print(len(rows), collections.Counter(r['promotion'] for r in rows))
