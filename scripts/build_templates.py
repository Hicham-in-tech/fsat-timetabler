import csv, re, sys, collections, unicodedata
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.worksheet.datavalidation import DataValidation
base = sys.argv[1]
F='Arial'
H=Font(name=F,bold=True,color='FFFFFF'); HF=PatternFill('solid',fgColor='4F46E5')
D=Font(name=F,italic=True,color='6B7280',size=9); DF=PatternFill('solid',fgColor='EEF2FF')
EX=Font(name=F,color='0000FF'); N=Font(name=F)
SHEETS = {
 'Parametres':[('cle*','Clé du paramètre'),('valeur*','Valeur')],
 'Grilles':[('code_grille*','LICENCE, MASTER_830…'),('index*','1..n'),('debut*','HH:MM'),('fin*','HH:MM'),('demi_journee*','AM/PM'),('est_midi','OUI/NON')],
 'Departements':[('code*','Code'),('nom*','Nom')],
 'Filieres':[('code*','GI, BBE…'),('nom*','Intitulé'),('niveau*','LICENCE/MASTER'),('departement*','Code département'),('couleur','#RRGGBB')],
 'Promotions':[('code*','GI3, TC-PC1…'),('nom*','Intitulé'),('filiere','Vide si tronc commun'),('semestre*','1..6'),('effectif','Recommandé (défaut 60 + avertissement)'),('grille*','Code grille'),('tronc_commun','OUI/NON'),('filieres_alimentees','Codes séparés par ;'),('max_creneaux_jour','Défaut 4')],
 'Groupes':[('promotion*','Code promotion'),('code*','G1, G2…'),('effectif','Recommandé')],
 'Liens_Parcours':[('de_promotion*','Ex. GI1'),('vers_promotion*','Ex. GI3'),('type','DETTE')],
 'Enseignants':[('code*','Identifiant unique'),('titre','Pr., Dr., Mme…'),('nom*','Nom'),('prenom','Prénom / initiale'),('email','Email'),('departement','Code'),('anciennete_annees','Années'),('priorite','1..5 (vide = calculée)'),('max_creneaux_jour','Optionnel'),('max_creneaux_semaine','Optionnel'),('vacataire','OUI/NON')],
 'Indisponibilites':[('enseignant*','Code enseignant'),('jour*','LUN..SAM'),('debut*','HH:MM'),('fin*','HH:MM'),('motif','Texte')],
 'Preferences':[('enseignant*','Code'),('type*','JOUR_PREFERE / JOUR_A_EVITER / CRENEAU_PREFERE / CRENEAU_A_EVITER'),('jour','LUN..SAM'),('creneau_index','1..5'),('strict','OUI/NON')],
 'Salles':[('code*','Identifiant'),('nom*','Nom affiché'),('type*','AMPHI, SALLE_TD, SALLE_INFO, SALLE_TP_PHYSIQUE, SALLE_TP_CHIMIE, LABO, ATELIER'),('capacite','Recommandé (défaut par type)'),('equipements','Séparés par ;'),('salle_examen','OUI/NON (+DS)'),('partagee_pole','OUI/NON'),('active','OUI/NON')],
 'Dispo_Salles':[('salle*','Code'),('jour*','LUN..SAM'),('debut*','HH:MM'),('fin*','HH:MM'),('statut*','OUVERTE/FERMEE')],
 'Reservations_Externes':[('salle*','Code'),('jour*','LUN..SAM'),('debut*','HH:MM'),('fin*','HH:MM'),('occupant*','Ex. CHAR1')],
 'Modules':[('promotion*','Code'),('code*','M232…'),('intitule*','Intitulé'),('h_cm','Heures'),('h_td','Heures'),('h_tp','Heures'),('redoublants','OUI/NON'),('coordinateur','Code enseignant')],
 'Besoins_Seances':[('promotion*','Code'),('module*','Code module'),('type*','CM/TD/TP/CM_TD/TD_TP/CM_TD_TP'),('audience*','PROMO ou G1+G2'),('enseignants*','Codes séparés par ;'),('nb_par_semaine*','Entier'),('duree_creneaux*','1 ou 2'),('types_salle_acceptes*','Séparés par ;'),('equipements_requis','Séparés par ;'),('salle_imposee','Code salle'),('salle_preferee','Code salle'),('rotation','OUI/NON'),('groupes_rotation','G1;G2;G3;G4'),('cle_mutualisation','Même clé = séance unique'),('semaine_debut','1 par défaut')],
 'Seances_Verrouillees':[('promotion*','Code'),('module*','Code'),('type*','CM/TD/TP…'),('audience*','PROMO / G1+G2'),('jour*','LUN..SAM'),('debut*','HH:MM'),('salle','Code salle')],
}
LISEZ = ["FSAT Timetabler — modèle d'import","",
"Ligne 1 : noms techniques des colonnes (NE PAS MODIFIER). Ligne 2 : description (ignorée). Données à partir de la ligne 3.",
"Les colonnes marquées * sont obligatoires. Texte bleu = exemple / donnée à vérifier.",
"Ordre conseillé : Grilles → Salles → Enseignants → Filieres → Promotions → Groupes → Liens_Parcours → Modules → Besoins_Seances.",
"Séance mutualisée : une ligne par promotion dans Besoins_Seances avec la même cle_mutualisation.",
"TD par demi-promotion : une ligne audience G1+G2, une autre G3+G4.",
"TP de 4 h : duree_creneaux = 2. TP en rotation : rotation = OUI et groupes_rotation = G1;G2;G3;G4.",
"Indisponibilités = contraintes dures. Préférences = contraintes souples pondérées par la priorité (ancienneté).",
"Jours : LUN, MAR, MER, JEU, VEN, SAM. Heures : HH:MM."]
def make(path, data, note=None):
    wb=Workbook(); ws=wb.active; ws.title='LISEZ-MOI'
    for i,l in enumerate(LISEZ+([ '',note] if note else []),1):
        c=ws.cell(i,1,l); c.font=Font(name=F,bold=(i==1),size=14 if i==1 else 10)
    ws.column_dimensions['A'].width=120
    for name,cols in SHEETS.items():
        s=wb.create_sheet(name)
        for j,(h,d) in enumerate(cols,1):
            a=s.cell(1,j,h); a.font=H; a.fill=HF
            b=s.cell(2,j,d); b.font=D; b.fill=DF; b.alignment=Alignment(wrap_text=True,vertical='top')
            s.column_dimensions[a.column_letter].width=max(14,min(40,len(d)+4))
        s.freeze_panes='A3'
        rows=data.get(name,[])
        for i,r in enumerate(rows,3):
            for j,v in enumerate(r,1): s.cell(i,j,v).font=EX if data.get('_example') else N
        # validations
        heads=[h.rstrip('*') for h,_ in cols]
        def dv(col, lst):
            if col in heads:
                L=s.cell(1,heads.index(col)+1).column_letter
                v=DataValidation(type='list',formula1='"'+','.join(lst)+'"',allow_blank=True); s.add_data_validation(v); v.add(f'{L}3:{L}2000')
        for c in ('jour',): dv(c,['LUN','MAR','MER','JEU','VEN','SAM'])
        for c in ('tronc_commun','vacataire','salle_examen','partagee_pole','active','redoublants','rotation','strict','est_midi'): dv(c,['OUI','NON'])
        dv('niveau',['LICENCE','MASTER']); dv('demi_journee',['AM','PM']); dv('statut',['OUVERTE','FERMEE'])
        dv('type',['CM','TD','TP','CM_TD','TD_TP','CM_TD_TP'] if name in('Besoins_Seances','Seances_Verrouillees') else (['JOUR_PREFERE','JOUR_A_EVITER','CRENEAU_PREFERE','CRENEAU_A_EVITER'] if name=='Preferences' else ['AMPHI','SALLE_TD','SALLE_INFO','SALLE_TP_PHYSIQUE','SALLE_TP_CHIMIE','LABO','ATELIER','BIBLIOTHEQUE']))
    wb.save(path)

# ---------- example row template ----------
ex={'_example':True,
 'Parametres':[['annee','2026-2027'],['semestre_parite','IMPAIR'],['date_debut','2026-09-21'],['date_fin','2027-01-15']],
 'Grilles':[['LICENCE',1,'08:00','09:45','AM','NON']],
 'Departements':[['INFO','Informatique']],
 'Filieres':[['GI','Génie Informatique','LICENCE','INFO','#4F46E5']],
 'Promotions':[['GI3','Génie Informatique S3','GI',3,60,'LICENCE','NON','',4]],
 'Groupes':[['GI3','G1',30]],'Liens_Parcours':[['GI1','GI3','DETTE']],
 'Enseignants':[['ENS007_K','Pr.','ENS007','K.','',"MATH",12,'','','','NON']],
 'Indisponibilites':[['ENS007_K','MER','08:00','12:00','Réunion']],
 'Preferences':[['ENS007_K','JOUR_PREFERE','LUN','','NON']],
 'Salles':[['AMPHI_5','Amphi 5','AMPHI',200,'projector','NON','OUI','OUI']],
 'Dispo_Salles':[['AMPHI_5','SAM','14:00','18:00','FERMEE']],
 'Reservations_Externes':[['AMPHI_1','LUN','08:00','10:00','MD1/LEA1']],
 'Modules':[['GI3','M236','Probabilités et statistiques',21,21,0,'OUI','ENS007_K']],
 'Besoins_Seances':[['GI3','M236','CM','PROMO','ENS007_K',1,1,'AMPHI','','','AMPHI_5','NON','','',1]],
 'Seances_Verrouillees':[['GI3','M236','CM','PROMO','MAR','08:00','AMPHI_5']]}
make(f'{base}/FSAT_import_modele_vierge.xlsx', ex)

# ---------- real data ----------
def strip(s): return ''.join(c for c in unicodedata.normalize('NFD',s) if unicodedata.category(c)!='Mn')
obs=list(csv.DictReader(open(f'{base}/../emplois_fsat_2026_2027/seances_observees_2026_2027.csv',encoding='utf-8')))
rooms=list(csv.DictReader(open(f'{base}/../reference/salles_pole.csv',encoding='utf-8')))
occ=list(csv.DictReader(open(f'{base}/../reference/pole_occupations_long.csv',encoding='utf-8')))
DAY={'LUN':'LUN','MAR':'MAR','MER':'MER','JEU':'JEU','VEN':'VEN','SAM':'SAM'}
CAPDEF={'AMPHI':200,'SALLE_TD':40,'SALLE_INFO':30,'SALLE_TP':24,'LABO':24,'ATELIER':20}
salles=[[r['code_salle'],r['nom'],'SALLE_TP_PHYSIQUE' if r['type']=='SALLE_TP' else r['type'],None,'',r['salle_examen_DS'],'OUI','OUI'] for r in rooms]
salles+= [['SALLE_12_TP_PHYSIQUE','Salle 12 TP physique','SALLE_TP_PHYSIQUE',None,'','NON','NON','OUI'],
          ['SALLE_TP_CHIMIE','Salle TP chimie','SALLE_TP_CHIMIE',None,'','NON','NON','OUI']]
codes={r[0] for r in salles}
def room_code(raw):
    out=[]
    for p in re.split(r'/',raw):
        p=p.strip().lower()
        if not p: continue
        p=p.replace('salle tp info','salle info').replace('salle informatique','salle info')
        m=re.match(r'(?:salle )?(?:td )?0?(\d+)$',p)
        if m: c=f'SALLE_TD_{int(m.group(1))}'
        elif p.startswith('amphi'): c='AMPHI_'+re.sub(r'\D','',p)
        elif 'info' in p: c='SALLE_INFO_'+re.sub(r'\D','',p)
        elif re.match(r'salle (\d+) tp', p): c='SALLE_'+re.match(r'salle (\d+)',p).group(1)+('_TP' if p.startswith('salle 9') else '_TP_PHYSIQUE')
        elif 'tp chimie' in p: c='SALLE_TP_CHIMIE'
        else: c=re.sub(r'[^A-Z0-9]+','_',strip(p).upper()).strip('_')
        out.append(c)
    return out
ext=[]
for o in occ:
    if o['proprietaire']=='FSAT': continue
    a,b=o['creneau'].split('-'); a=int(a.rstrip('H')); b=int(b.rstrip('H'))
    code=re.sub(r'[^A-Z0-9]+','_',o['salle'].upper()).strip('_')
    ext.append([code,o['jour'],f'{a:02d}:00',f'{b:02d}:00',o['occupant']])
teachers={}
def tcodes(raw):
    res=[]
    raw=re.sub(r'\b(Prs?|Dr|Mr|M|Mme|Mlle)\b\.?\s*','',raw)
    for p in re.split(r'/|&',raw):
        p=p.strip(' .')
        if not p: continue
        m=re.match(r'^((?:[A-Z][A-Za-z]?\.\s*)*)(.*)$',p)
        ini=re.sub(r'[^A-Z]','',m.group(1)); last=m.group(2).strip().upper()
        last={'ENS029':'ENS029','ENS032':'ENS032','ENS021':'ENS021','ENS027':'ENS027','JALOUL':'ENS048','BOUMDYAN':'ENS012','HDIRIM':'ENS045'}.get(last.replace(' ',''),last)
        if len(last)<=2: continue
        code=re.sub(r'[^A-Z0-9]+','_',strip(last))
        t=teachers.setdefault(code,{'last':last,'ini':set()})
        if ini: t['ini'].add(ini)
        res.append(code)
    return res
progs={'GI':('Génie Informatique','LICENCE','#4F46E5'),'BBE':('Biosciences, Biotechnologie et Environnement','LICENCE','#16A34A'),
 'CACQ':('Chimie Analytique et Contrôle Qualité','LICENCE','#D97706'),'SIE':("Sciences et Ingénierie de l'Eau",'LICENCE','#0891B2'),
 'EEIA':('Efficacité Énergétique Industrielle et Agricole','LICENCE','#EA580C'),'BDIA':('Big Data et Intelligence Artificielle (TN)','MASTER','#7C3AED'),
 'MACQ':("Méthode d'analyse et contrôle de qualité (TN)",'MASTER','#DB2777')}
promos=[('GI1','GI',1,'NON',''),('GI3','GI',3,'NON',''),('GI5','GI',5,'NON',''),('BBE1','BBE',1,'NON',''),('BBE3','BBE',3,'NON',''),('BBE5','BBE',5,'NON',''),
 ('TC-PC1','',1,'OUI','SIE;CACQ;EEIA'),('TC-CH3','',3,'OUI','SIE;CACQ'),('EEIA3','EEIA',3,'NON',''),('CACQ5','CACQ',5,'NON',''),('SIE5','SIE',5,'NON',''),('EEIA5','EEIA',5,'NON',''),
 ('BDIA1-TN','BDIA',1,'NON',''),('BDIA3','BDIA',3,'NON',''),('MACQ1','MACQ',1,'NON',''),('MACQ3-TN','MACQ',3,'NON','')]
P=[[c,(progs[f][0] if f else ('Tronc commun SIE+CACQ+EEIA' if c=='TC-PC1' else 'Tronc commun chimie SIE+CACQ'))+f' S{s}',f,s,None,'MASTER_830' if c.startswith('MACQ') else 'LICENCE',tc,fa,4] for c,f,s,tc,fa in promos]
groups=[]
for c,*_ in promos:
    ng=4 if c in('GI1','BBE1','TC-PC1') else (2 if c=='GI5' else (3 if c in('TC-CH3','EEIA3','CACQ5','SIE5','EEIA5','BBE3','BBE5') else 1))
    for i in range(1,ng+1): groups.append([c,f'G{i}',None])
links=[['GI1','GI3','DETTE'],['GI3','GI5','DETTE'],['BBE1','BBE3','DETTE'],['BBE3','BBE5','DETTE'],['TC-PC1','TC-CH3','DETTE'],['TC-PC1','EEIA3','DETTE'],['TC-CH3','CACQ5','DETTE'],['TC-CH3','SIE5','DETTE'],['EEIA3','EEIA5','DETTE'],['BDIA1-TN','BDIA3','DETTE'],['MACQ1','MACQ3-TN','DETTE']]
# modules & besoins
mods=collections.OrderedDict(); bes=collections.OrderedDict(); share=collections.defaultdict(list)
for r in obs:
    p=r['promotion'] if r['promotion']!='BDIA1-TN' else 'BDIA1-TN'
    if r['type']=='TPS' or (r['type']=='TP' and not r['enseignant']):
        title='TP (à préciser)'; code='TP'; teach=[]
    else:
        title=re.sub(r'\s+',' ',r['intitule']).strip(' .') or '(à préciser)'
        code=r['code_module'] or 'X_'+re.sub(r'[^A-Z0-9]+','_',strip(title).upper())[:18].strip('_')
        teach=tcodes(r['enseignant'])
    mods.setdefault((p,code),[p,code,title,None,None,None,'NON',teach[0] if teach else ''])
    typ=r['type'].replace('/','_').replace('TPS','TP')
    aud=r['audience'].replace('Grp','G').replace('Gr','G').replace(' & ','+').replace(' ','') if r['audience'] and r['audience']!='Promo' else 'PROMO'
    if re.search(r'rotation|G1\.\.',aud): aud='PROMO'
    roomtypes=('SALLE_TP_PHYSIQUE' if typ=='TP' and 'physique' in title.lower() else None) or {'CM':'AMPHI;SALLE_TD','TD':'SALLE_TD;AMPHI;SALLE_INFO','TP':'SALLE_INFO' if p.startswith(('GI','BDIA')) else 'SALLE_TP_PHYSIQUE;SALLE_TP_CHIMIE;LABO'}.get(typ.split('_')[0],'SALLE_TD;AMPHI;SALLE_INFO')
    rc=room_code(r['salle']) if r['salle'] else []
    key=(p,code,typ,aud,';'.join(teach),int(r['nb_creneaux']))
    if key in bes: bes[key][5]+=1; continue
    rot='OUI' if 'rotation' in (r['audience']+r['remarque']).lower() else 'NON'
    bes[key]=[p,code,typ,aud,';'.join(teach),1,int(r['nb_creneaux']),roomtypes,'', '', rc[0] if rc else '', rot,'G1;G2;G3;G4' if rot=='OUI' else '', '', 1]
    share[(r['jour'],r['debut'],strip(title.lower())[:14],';'.join(teach))].append(key)
for k,keys in share.items():
    ps={kk[0] for kk in keys}
    if len(ps)>1 and k[3]:
        sk='MUT_'+re.sub(r'[^A-Z0-9]+','_',strip(k[2]).upper()).strip('_')+'_'+k[0]+k[1][:2]
        for kk in keys: bes[kk][13]=sk
ens=[[c,'',v['last'],'/'.join(sorted(v['ini'])),'','',None,'','','','NON'] for c,v in sorted(teachers.items())]
for k in bes.values():
    for c in k[4].split(';'):
        if c and c not in teachers: print('missing',c)
real={'Parametres':[['annee','2026-2027'],['semestre_parite','IMPAIR'],['date_debut','2026-09-21'],['date_fin','2027-01-15'],['source','Annonce FSAT n°62 (18/09/2026) + tableau du pôle']],
 'Grilles':[['LICENCE',1,'08:00','09:45','AM','NON'],['LICENCE',2,'10:00','11:45','AM','NON'],['LICENCE',3,'12:00','13:45','AM','OUI'],['LICENCE',4,'14:00','15:45','PM','NON'],['LICENCE',5,'16:00','17:45','PM','NON'],
            ['MASTER_830',1,'08:30','10:15','AM','NON'],['MASTER_830',2,'10:30','12:15','AM','NON'],['MASTER_830',3,'14:30','16:15','PM','NON'],['MASTER_830',4,'16:30','18:15','PM','NON']],
 'Departements':[['DEP_INFO','Informatique'],['DEP_BIO','Biologie'],['DEP_CHIMIE','Chimie'],['DEP_PHYS','Physique'],['DEP_MATH','Mathématiques']],
 'Filieres':[[k,v[0],v[1],{'GI':'DEP_INFO','BDIA':'DEP_INFO','BBE':'DEP_BIO','CACQ':'DEP_CHIMIE','MACQ':'DEP_CHIMIE','SIE':'DEP_CHIMIE','EEIA':'DEP_PHYS'}[k],v[2]] for k,v in progs.items()],
 'Promotions':P,'Groupes':groups,'Liens_Parcours':links,'Enseignants':ens,'Salles':salles,'Reservations_Externes':ext,
 'Modules':list(mods.values()),'Besoins_Seances':list(bes.values())}
make(f'{base}/FSAT_import_donnees_reelles_2026_2027.xlsx', real,
 note="Données pré-remplies par rétro-ingénierie des 19 emplois du temps publiés (annonce 62) et du tableau du pôle. À COMPLÉTER/VÉRIFIER : effectifs, capacités des salles, nombre de groupes, départements des enseignants, ancienneté et préférences, salles de TP (lignes 'TP (à préciser)'), homonymes (ex. ENS046). Les clés de mutualisation MUT_* ont été déduites des séances identiques (même module, même enseignant, même créneau) entre promotions.")
print('modules',len(mods),'besoins',len(bes),'enseignants',len(ens),'salles',len(salles),'ext',len(ext),'mutualisees',sum(1 for b in bes.values() if b[13]))
