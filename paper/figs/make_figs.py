import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt, numpy as np
plt.rcParams.update({'font.size':8,'font.family':'serif','axes.spines.top':False,'axes.spines.right':False})
# Fig: verifier vs outcome recheck per class (synthetic, regression suite)
cls=['ashraya','svarupa','vyapyatva','kalatita','badhita','viruddha','savyabh.','satprat.','anupalab.']
out=[0,0,0,0,25.7,100,0,100,0]
fig,ax=plt.subplots(figsize=(3.4,2.2))
x=np.arange(9); w=.38
ax.bar(x-w/2,[100]*9,w,label='Nyaya-Verify',color='#2b6c9e')
ax.bar(x+w/2,out,w,label='Outcome recheck',color='#d98a2b')
ax.set_xticks(x); ax.set_xticklabels(cls,rotation=45,ha='right'); ax.set_ylabel('Detection (%)'); ax.set_ylim(0,108)
ax.legend(frameon=False,loc='upper center',ncol=2,fontsize=7,bbox_to_anchor=(.5,1.18))
plt.tight_layout(); plt.savefig('figs/fig_baseline.pdf'); plt.close()
# Fig: zero-miss Wilson lower bound
z2=1.959964**2
n=np.logspace(1,3.3,200)
fig,ax=plt.subplots(figsize=(3.4,2.2))
ax.plot(n,100*n/(n+z2),color='#2b6c9e',label='Wilson 95% lower bound')
ax.axhline(98,color='#b33',ls='--',lw=.8); ax.text(11,98.3,'98% target',color='#b33',fontsize=7)
for nn,lab in [(150,'n=150: 97.5%'),(189,'n=189: 98.0%')]:
    ax.plot([nn],[100*nn/(nn+z2)],'o',color='k',ms=3)
ax.annotate('n=150\n97.5%',(150,97.5),xytext=(35,93.5),fontsize=7,arrowprops=dict(arrowstyle='-',lw=.5))
ax.annotate('n=189\n98.0%',(189,98.0),xytext=(330,94.5),fontsize=7,arrowprops=dict(arrowstyle='-',lw=.5))
ax.set_xscale('log'); ax.set_xlabel('Instances per class, zero misses (assumed independent)'); ax.set_ylabel('Lower bound (%)'); ax.set_ylim(70,100.5)
plt.tight_layout(); plt.savefig('figs/fig_bound.pdf'); plt.close()
# Fig: case-record results
cl=['badhita','kalatita','anupalab.','satprat.']; n_=[159,150,150,148]; lb=[97.6,97.5,97.5,97.5]
fig,ax=plt.subplots(figsize=(3.4,1.9))
ax.bar(cl,n_,color='#2b6c9e'); 
for i,v in enumerate(n_): ax.text(i,v+2,f'{v}/{v}',ha='center',fontsize=7)
ax.set_ylabel('Oracle-confirmed\nfaults (all flagged)'); ax.set_ylim(0,185)
plt.tight_layout(); plt.savefig('figs/fig_casrec.pdf'); plt.close()
# Fig: upadhi comparison
m=['Nyaya\nupadhi','Opus\njudge','depth-2\ntree','stats\nsubgroup','rule-\ntrace']
caught=[71,59,60,54,0]; fa=[4,27,3,1,0]
fig,ax=plt.subplots(figsize=(3.4,2.2)); x=np.arange(5); w=.38
ax.bar(x-w/2,[100*c/72 for c in caught],w,color='#2b6c9e',label='Faults caught (of 72)')
ax.bar(x+w/2,[100*f/117 for f in fa],w,color='#d98a2b',label='False alarms (of 117 clean)')
ax.set_xticks(x); ax.set_xticklabels(m); ax.set_ylabel('%'); ax.set_ylim(0,125)
ax.legend(frameon=False,fontsize=6.5,loc='upper right',ncol=1)
plt.tight_layout(); plt.savefig('figs/fig_upadhi.pdf'); plt.close()
