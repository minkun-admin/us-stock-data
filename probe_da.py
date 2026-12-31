import sys,time; sys.path.insert(0,"compare")
import fetch_kr_dart as F, re
C=F.corp_codes(); T=[0]; g=F.get
def get(*a,**k):
    s=time.time(); r=g(*a,**k); T[0]+=time.time()-s; return r
F.get=get
for c in ("015760","348210","036460","030200","017670"):
    for fs in ("CFS",):
        rows=F.api("fnlttSinglAcntAll.json",corp_code=C[c],bsns_year=2026,reprt_code="11014",fs_div=fs).get("list",[])
        print("R BS",c,F.debt_of(C[c],2026,"11014"),[(r["account_nm"],r["thstrm_amount"]) for r in rows if r["sj_div"]=="BS" and re.search("부채|차입|사채|현금|금융상품|비지배",r["account_nm"])][:26],flush=True)
for c in "348210 196170 012330 051910 017670 030200 034730 003550 011200 326030".split():
    T[0]=0; s=time.time()
    try: v=F.da_of(C[c],"2025")
    except Exception as e: v=repr(e)
    print("R",c,v,"받기",round(T[0],1),"전체",round(time.time()-s,1),flush=True)
