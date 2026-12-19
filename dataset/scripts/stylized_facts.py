"""Compare aggregate stylised facts of a finsynth release with SAML-D (local file). Usage: python -I stylized_facts.py saml | python -I stylized_facts.py fs RELEASE_DIR. Paths for SAML-D are hard-coded to /tmp/saml_x/SAML-D.csv; edit."""
import csv,sys,collections,math,json
def stats(rows_iter):
    amt=[]; out=collections.defaultdict(set); inn=collections.defaultdict(set); n=0; lab=0; fmt=collections.Counter(); hour=collections.Counter(); amt_first=collections.Counter()
    for ts,s,d,a,f,l in rows_iter:
        n+=1; lab+=l; amt.append(a); out[s].add(d); inn[d].add(s); fmt[f]+=1; hour[int(ts[11:13])]+=1
        amt_first[str(a)[0] if a>0 else '0']+=1
    amt.sort()
    q=lambda xs,p: xs[int(p*(len(xs)-1))]
    od=sorted(len(v) for v in out.values()); idg=sorted(len(v) for v in inn.values())
    return {"n":n,"illicit_share":round(lab/n,5),"amount_q":{p:round(q(amt,p),1) for p in (.1,.5,.9,.99,.999)},
            "out_degree_q":{p:q(od,p) for p in (.5,.9,.99,.999)},"in_degree_q":{p:q(idg,p) for p in (.5,.9,.99,.999)},"accounts_sending":len(od),
            "max_out":od[-1],"max_in":idg[-1],"fmt":{k:round(v/n,3) for k,v in fmt.items()},
            "benford_first_digit":{k:round(amt_first[k]/n,3) for k in "123456789"},"night_share_0_6h":round(sum(hour[h] for h in range(0,6))/n,3)}
def saml():
    with open('/tmp/saml_x/SAML-D.csv') as f:
        for r in csv.DictReader(f): yield r['Date']+'T'+r['Time'],r['Sender_account'],r['Receiver_account'],float(r['Amount']),r['Payment_type'],int(r['Is_laundering'])
def fs(path):
    with open(path+'/aml/transactions.csv') as f:
        for r in csv.DictReader(f): yield r['ts'],r['src_account'],r['dst_account'],float(r['amount']),r['payment_format'],int(r['label'])
which=sys.argv[1]
print(json.dumps(stats(saml() if which=='saml' else fs(sys.argv[2])),indent=0))
