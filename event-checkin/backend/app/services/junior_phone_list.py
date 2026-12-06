"""One-off recipients. Parsing never creates guest or guardian records."""
import csv,io,re,hashlib
from fastapi import HTTPException

def parse(text):
 lines=[line for line in text.lstrip('\ufeff').splitlines() if line.strip()]
 if not lines:raise HTTPException(400,'Upload or paste at least one phone number')
 delimiter='\t' if '\t' in lines[0] else '|' if '|' in lines[0] else ','
 rows=list(csv.reader(io.StringIO('\n'.join(lines)),delimiter=delimiter))
 header=[v.strip().lower().replace('_',' ') for v in rows[0]]
 column=next((i for i,v in enumerate(header) if v in ('phone','phone number','mobile','mobile number')),None)
 if column is not None:rows=rows[1:]
 else:column=0
 if len(rows)>1000:raise HTTPException(400,'Use up to 1,000 rows per message')
 targets={};issues=[];duplicates=0
 for i,row in enumerate(rows,2 if any(v in ('phone','phone number','mobile','mobile number') for v in header) else 1):
  raw=row[column].strip() if column<len(row) else ''
  if not raw or all(c in '-: ' for c in raw):continue
  digits=re.sub(r'\D','',raw)
  number=None
  if not re.search(r'[^\d\s+().-]',raw):
   if len(digits)==10 and digits[0] in '23456789' and digits[3] in '23456789':number='+1'+digits
   elif len(digits)==11 and digits.startswith('1') and digits[1] in '23456789' and digits[4] in '23456789':number='+'+digits
   elif raw.startswith('+') and not digits.startswith('1') and 8<=len(digits)<=15 and digits[0]!='0':number='+'+digits
  if not number:issues.append({'target_id':'row-'+str(i),'name':'Row '+str(i),'reason':'Incomplete or invalid phone number: '+raw[:50]});continue
  key=hashlib.sha256(number.encode()).hexdigest()[:32]
  if key in targets:duplicates+=1;continue
  targets[key]={'id':key,'name':number,'phone':number,'email':None,'children':[],'sms':True,'whatsapp':True,'verified':True,'notify':True}
 return targets,issues,duplicates
