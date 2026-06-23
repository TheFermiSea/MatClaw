#!/usr/bin/env python3
"""Comprehensive complex-tensor analysis of bulk NbOCl2 SHG (yambo RT, IPA+scissor).
Data: ~/NbOCl2_analysis/data/{g636,g949}/order_*  +  bse/eps_{x,y,z}
Columns of o-nl.YPP-X_probe_order_n:  E[eV], Im(x),Re(x), Im(y),Re(y), Im(z),Re(z)
E axis = FUNDAMENTAL hbar*omega (source-verified). cm/stV -> pm/V via /2.38721e-9.
Field along y -> (x,y,z) columns = cartesian response components chi_{x,yy}, chi_{y,yy}, chi_{z,yy}.
"""
import numpy as np, os
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

D=os.path.expanduser("~/NbOCl2_analysis/data"); F=os.path.expanduser("~/NbOCl2_analysis/fig")
os.makedirs(F,exist_ok=True)
K=2.38721e-9                      # cm/statvolt -> /K = pm/V
EG_I, EG_D = 1.85, 1.93          # GW+SOC indirect / direct QP gap (eV)

def load2(tag):
    d=np.loadtxt(f"{D}/{tag}/order_2",comments='#'); E=d[:,0]
    return E,(d[:,2]+1j*d[:,1])/K,(d[:,4]+1j*d[:,3])/K,(d[:,6]+1j*d[:,5])/K  # xyy,yyy,zyy
def loadN(tag,n):
    d=np.loadtxt(f"{D}/{tag}/order_{n}",comments='#'); E=d[:,0]
    return E,(d[:,2]+1j*d[:,1])/K,(d[:,4]+1j*d[:,3])/K,(d[:,6]+1j*d[:,5])/K

E6,xyy6,yyy6,zyy6=load2("g636")
E9,xyy9,yyy9,zyy9=load2("g949")
RED,BLU,GRY="#c0392b","#2980b9","#7f8c8d"

def gapmarks(ax):
    ax.axvline(EG_I,ls="--",c="0.5",lw=1)         # one-photon w=Eg
    ax.axvline(EG_I/2,ls=":",c="0.6",lw=1)        # two-photon 2w=Eg -> w=Eg/2
    yl=ax.get_ylim()[1]
    ax.text(EG_I+.02,yl*.92,r"$\hbar\omega=E_g$",fontsize=7,c="0.4",rotation=90,va="top")
    ax.text(EG_I/2+.02,yl*.92,r"$2\hbar\omega=E_g$",fontsize=7,c="0.45",rotation=90,va="top")

# ---- FIG 1: chi_yyy full complex (Re, Im, |.|, phase); 9x4x9 vs 6x3x6 ----
fig,ax=plt.subplots(2,2,figsize=(11,7.2)); fig.suptitle(r"Bulk NbOCl$_2$  $\chi^{(2)}_{yyy}(2\omega;\omega,\omega)$  — full complex response (IPA, G0W0+SOC scissor)",fontsize=12)
for a,(q,lab) in zip(ax.flat,[("re","Re $\\chi^{(2)}_{yyy}$  (pm/V)"),("im","Im $\\chi^{(2)}_{yyy}$  (pm/V)"),("abs","$|\\chi^{(2)}_{yyy}|$  (pm/V)"),("arg","arg $\\chi^{(2)}_{yyy}$  (rad)")]):
    f=dict(re=np.real,im=np.imag,abs=np.abs,arg=np.angle)[q]
    a.plot(E9,f(yyy9),"-o",c=RED,ms=4,lw=2,label="9×4×9 (324 k)")
    a.plot(E6,f(yyy6),"--s",c=BLU,ms=3,lw=1.4,label="6×3×6 (108 k)")
    a.set_xlabel(r"$\hbar\omega$ (eV)"); a.set_ylabel(lab); a.grid(alpha=.25)
    if q!="arg": gapmarks(a)
    a.axhline(0,c="0.7",lw=.6)
ax.flat[0].legend(frameon=False,fontsize=9)
fig.tight_layout(rect=[0,0,1,.96]); fig.savefig(f"{F}/fig1_chi_yyy_complex.png",dpi=150); plt.close(fig)

# ---- FIG 2: all components |chi| overview, both grids ----
fig,ax=plt.subplots(1,2,figsize=(12,4.8),sharey=True)
for a,(E,xy,yy,zy,t) in zip(ax,[(E6,xyy6,yyy6,zyy6,"6×3×6 (108 k)"),(E9,xyy9,yyy9,zyy9,"9×4×9 (324 k)")]):
    a.plot(E,np.abs(yy),"-o",c=RED,ms=4,lw=2,label=r"$|\chi_{yyy}|$ (allowed)")
    a.plot(E,np.abs(xy),"-s",c=BLU,ms=4,lw=1.7,label=r"$|\chi_{xyy}|$ (C$_2$-forbidden!)")
    a.plot(E,np.abs(zy),"-^",c=GRY,ms=3,lw=1.3,label=r"$|\chi_{zyy}|$ (forbidden, $\approx$0)")
    a.set_title(t); a.set_xlabel(r"$\hbar\omega$ (eV)"); a.grid(alpha=.25); gapmarks(a)
ax[0].set_ylabel(r"$|\chi^{(2)}|$ (pm/V)"); ax[0].legend(frameon=False,fontsize=9)
fig.suptitle(r"NbOCl$_2$ SHG tensor (y-field): $\chi_{xyy}$ grows with k — diagnosed: k-grid not closed under C$_2$ (N$_1\neq$N$_2$, 50%$\to$97% unpaired)",fontsize=10.5)
fig.tight_layout(rect=[0,0,1,.95]); fig.savefig(f"{F}/fig2_components_overview.png",dpi=150); plt.close(fig)

# ---- FIG 3: chi_xyy investigation (Re/Im/|.|) + ratio to chi_yyy ----
fig,ax=plt.subplots(1,3,figsize=(15,4.6))
ax[0].plot(E9,np.real(xyy9),"-o",c=RED,ms=4,label="Re 9×4×9"); ax[0].plot(E9,np.imag(xyy9),"-o",c=BLU,ms=4,label="Im 9×4×9")
ax[0].plot(E6,np.real(xyy6),"--s",c=RED,ms=3,alpha=.6,label="Re 6×3×6"); ax[0].plot(E6,np.imag(xyy6),"--s",c=BLU,ms=3,alpha=.6,label="Im 6×3×6")
ax[0].set_title(r"$\chi_{xyy}$ real & imag"); ax[0].legend(frameon=False,fontsize=8); ax[0].axhline(0,c="0.7",lw=.6)
ax[1].plot(E9,np.abs(xyy9),"-o",c="#8e44ad",ms=4,label="9×4×9"); ax[1].plot(E6,np.abs(xyy6),"--s",c="#8e44ad",ms=3,alpha=.6,label="6×3×6")
ax[1].set_title(r"$|\chi_{xyy}|$ — grows 18.5$\to$36 pm/V with k"); ax[1].legend(frameon=False,fontsize=8)
r9=np.abs(xyy9)/np.abs(yyy9); r6=np.abs(xyy6)/np.abs(yyy6)
ax[2].plot(E9,r9,"-o",c="#16a085",ms=4,label="9×4×9"); ax[2].plot(E6,r6,"--s",c="#16a085",ms=3,alpha=.6,label="6×3×6")
ax[2].axhline(np.median(r9[(E9>1.5)&(E9<3)]),c="0.4",ls=":",lw=1)
ax[2].set_title(r"ratio $|\chi_{xyy}|/|\chi_{yyy}|$ — ~const $\approx$1/3"); ax[2].set_ylim(0,1); ax[2].legend(frameon=False,fontsize=8)
for a in ax: a.set_xlabel(r"$\hbar\omega$ (eV)"); a.grid(alpha=.25)
fig.suptitle(r"NbOCl$_2$ $\chi_{xyy}$ (nominally C$_2$-forbidden): structured, k-growing, $\propto\chi_{yyy}$ — artifact-vs-physics probe",fontsize=11)
fig.tight_layout(rect=[0,0,1,.95]); fig.savefig(f"{F}/fig3_chi_xyy_investigation.png",dpi=150); plt.close(fig)

# ---- FIG 4: Kramers-Kronig consistency on chi_yyy (Re reconstructed from Im) ----
def kk_re(E,Im):
    # discrete principal-value KK: Re(w)= (2/pi) P int_0^inf w' Im(w')/(w'^2-w^2) dw'
    Re=np.zeros_like(E)
    for i,w in enumerate(E):
        m=np.arange(len(E))!=i
        Re[i]=(2/np.pi)*np.trapezoid((E[m]*Im[m])/(E[m]**2-w**2),E[m])
    return Re
ReKK=kk_re(E9,np.imag(yyy9))
fig,a=plt.subplots(figsize=(7.6,4.8))
a.plot(E9,np.real(yyy9),"-o",c=RED,ms=4,label=r"Re $\chi_{yyy}$ (yambo)")
a.plot(E9,ReKK,"--",c="k",lw=1.6,label=r"Re from KK(Im) + const")
a.set_xlabel(r"$\hbar\omega$ (eV)"); a.set_ylabel("pm/V"); a.grid(alpha=.25); a.axhline(0,c="0.7",lw=.6)
a.set_title("Kramers–Kronig causality check on $\\chi^{(2)}_{yyy}$ (finite-window)"); a.legend(frameon=False,fontsize=9)
fig.tight_layout(); fig.savefig(f"{F}/fig4_kk_check.png",dpi=150); plt.close(fig)

# ---- FIG 5: SHG vs BSE absorption + gap resonances ----
by=np.loadtxt(f"{D}/bse/eps_y",comments='#'); bx=np.loadtxt(f"{D}/bse/eps_x",comments='#'); bz=np.loadtxt(f"{D}/bse/eps_z",comments='#')
fig,a1=plt.subplots(figsize=(8.4,5))
a1.plot(E9,np.abs(yyy9),"-o",c=RED,ms=4,lw=2,label=r"$|\chi^{(2)}_{yyy}|$ (SHG, QP-aligned)")
a1.plot(E9,np.imag(yyy9),"-",c="#e67e22",lw=1.3,alpha=.8,label=r"Im $\chi^{(2)}_{yyy}$")
a1.set_xlabel(r"$\hbar\omega$ (eV)"); a1.set_ylabel(r"$\chi^{(2)}$ (pm/V)"); a1.grid(alpha=.25)
SHIFT=1.025   # QP_direct - KS_direct: align BSE (KS axis) onto the QP/SHG axis
a2=a1.twinx()
a2.plot(by[:,0]+SHIFT,by[:,1],c=BLU,lw=1.5,label=r"Im $\varepsilon_{yy}$ (BSE+SEX, QP-aligned +1.025 eV)")
a2.set_ylabel(r"Im $\varepsilon_{yy}$ (BSE absorption)",c=BLU); a2.tick_params(axis='y',colors=BLU)
gapmarks(a1)
a1.axvline(2.0,ls="-.",c="#27ae60",lw=1)   # 2hw=4.0 eV = QP-JDOS max (two-photon p->d)
a1.text(2.02,a1.get_ylim()[1]*.55,r"$2\hbar\omega=4.0$ eV"+"\n(JDOS max, p$\\to$d)",fontsize=7,c="#1e8449",rotation=90,va="center")
l1,la1=a1.get_legend_handles_labels(); l2,la2=a2.get_legend_handles_labels()
a1.legend(l1+l2,la1+la2,frameon=False,fontsize=8,loc="upper left")
a1.set_title("SHG vs optical absorption (BSE shifted +1.025 eV to QP axis); peak at two-photon p$\\to$d JDOS resonance")
fig.tight_layout(); fig.savefig(f"{F}/fig5_shg_vs_absorption.png",dpi=150); plt.close(fig)

# ---- FIG 6: THG (order_3) |chi3| overview ----
E9t,x3,y3,z3=loadN("g949",3)
fig,a=plt.subplots(figsize=(7.6,4.6))
for c,lab,col in [(y3,"y-comp",RED),(x3,"x-comp",BLU),(z3,"z-comp",GRY)]:
    a.plot(E9t,np.abs(c),"-o",ms=3,c=col,label=lab)
a.set_xlabel(r"$\hbar\omega$ (eV)"); a.set_ylabel(r"$|\chi^{(3)}|$ (a.u.)"); a.grid(alpha=.25)
a.set_title("Third-harmonic $\\chi^{(3)}$ (order_3), y-field — completeness"); a.legend(frameon=False,fontsize=8)
fig.tight_layout(); fig.savefig(f"{F}/fig6_thg.png",dpi=150); plt.close(fig)

# ---- numeric summary ----
print("=== SUMMARY ===")
for tag,E,xy,yy,zy in [("6x3x6",E6,xyy6,yyy6,zyy6),("9x4x9",E9,xyy9,yyy9,zyy9)]:
    i=np.argmax(np.abs(yy))
    print(f"{tag}: |chi_yyy|peak={np.abs(yy)[i]:.1f}@{E[i]:.2f}eV  Re={yy[i].real:.1f} Im={yy[i].imag:.1f}  "
          f"|xyy|max={np.abs(xy).max():.1f}  |zyy|max={np.abs(zy).max():.2f}  ratio_xyy/yyy={np.abs(xy).max()/np.abs(yy)[i]:.3f}")
m=(E9>1.5)&(E9<3.0)
print(f"chi_xyy/chi_yyy median (1.5-3eV): 9x4x9={np.median((np.abs(xyy9)/np.abs(yyy9))[m]):.3f}  6x3x6={np.median((np.abs(xyy6)/np.abs(yyy6))[(E6>1.5)&(E6<3)]):.3f}")
kkres=np.std(np.real(yyy9)-(ReKK-np.mean(ReKK)+np.mean(np.real(yyy9))))/np.std(np.real(yyy9))
print(f"KK relative residual (std): {kkres:.2f}")
print("figs ->",sorted(os.listdir(F)))
