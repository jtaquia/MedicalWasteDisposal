"""Validación frecuentista Poisson-Gamma; ajuste con entrenamiento y prueba cronológica."""
from __future__ import annotations
import numpy as np
import pandas as pd
from scipy import stats, special
from scipy.optimize import minimize_scalar

ID = "ID_CentroSalud"
DAILY = ["Fecha", ID, "NumeroBolsas", "Peso_kg"]
BAGS = ["Fecha", ID, "ID_Bolsa", "Peso_kg"]

def leer_historico(origen, columnas):
    if str(getattr(origen, "name", origen)).lower().endswith(".xlsx"):
        df = pd.read_excel(origen, dtype={ID: str, "ID_Bolsa": str})
    else:
        df = pd.read_csv(origen, sep=None, engine="python", encoding="utf-8-sig",
                         dtype={ID: str, "ID_Bolsa": str})
    df.columns = df.columns.astype(str).str.strip()
    faltan = set(columnas) - set(df.columns)
    if faltan:
        raise ValueError("Faltan columnas: " + ", ".join(sorted(faltan)) +
                         ". Para separar frecuencia y peso se necesitan conteos.")
    return df[columnas].copy()

def _normalizar(df, columnas):
    if df.empty or df[columnas].isna().any().any():
        raise ValueError("Archivo vacío o valores ausentes. Registre explícitamente los días con cero bolsas y kg.")
    df = df[columnas].copy()
    df["Fecha"] = pd.to_datetime(df.Fecha, errors="raise").dt.normalize()
    df[ID] = df[ID].astype(str).str.strip()
    df["Peso_kg"] = pd.to_numeric(df.Peso_kg, errors="raise")
    if df[ID].eq("").any() or not np.isfinite(df.Peso_kg).all() or (df.Peso_kg<0).any():
        raise ValueError("Identificadores vacíos o pesos negativos/no finitos.")
    return df

def preparar(diario, ids, bolsas=None, tolerancia=.01):
    """Panel balanceado por día calendario. No sustituye datos faltantes por ceros."""
    ids = list(map(str, ids))
    d = _normalizar(diario, DAILY)
    if set(d[ID]) != set(ids):
        raise ValueError("Los IDs del histórico deben coincidir con todos los centros cargados; "
                         f"faltan {sorted(set(ids)-set(d[ID]))}; sobran {sorted(set(d[ID])-set(ids))}.")
    d["NumeroBolsas"] = pd.to_numeric(d.NumeroBolsas, errors="raise")
    n=d.NumeroBolsas.to_numpy(float)
    if not np.isfinite(n).all() or np.any(n<0) or np.any(n%1!=0) or np.any(n>100000):
        raise ValueError("Número de bolsas: entero de 0 a 100 000 por centro/día.")
    d["NumeroBolsas"]=n.astype(int)
    if ((d.NumeroBolsas==0)!=(d.Peso_kg==0)).any():
        raise ValueError("Cero bolsas debe corresponder a cero kg y cada bolsa a peso positivo.")
    if d.duplicated(["Fecha",ID]).any():
        raise ValueError("Hay registros diarios duplicados. Una fila por fecha y centro.")
    fechas=pd.date_range(d.Fecha.min(),d.Fecha.max(),freq="D")
    if len(fechas)>3650:
        raise ValueError("Intervalo máximo admitido: 3650 días.")
    if len(d)!=len(fechas)*len(ids):
        raise ValueError("Faltan días o centros: se exige un panel diario completo, incluidos los días con generación cero.")
    c=d.pivot(index="Fecha",columns=ID,values="NumeroBolsas").reindex(index=fechas,columns=ids).to_numpy(int)
    w=d.pivot(index="Fecha",columns=ID,values="Peso_kg").reindex(index=fechas,columns=ids).to_numpy(float)
    b=None
    if bolsas is not None:
        b=_normalizar(bolsas,BAGS)
        b["ID_Bolsa"]=b.ID_Bolsa.astype(str).str.strip()
        if b.ID_Bolsa.eq("").any() or b.duplicated(["Fecha",ID,"ID_Bolsa"]).any() or (b.Peso_kg<=0).any():
            raise ValueError("Pesos individuales positivos e IDs únicos por fecha y centro.")
        ag=b.groupby(["Fecha",ID]).Peso_kg.agg(["size","sum"])
        idx=pd.MultiIndex.from_frame(d[["Fecha",ID]])
        if not ag.index.isin(idx).all():
            raise ValueError("Hay bolsas de fechas o centros no presentes en el histórico.")
        ag=ag.reindex(idx,fill_value=0)
        if not np.array_equal(ag["size"].to_numpy(),d.NumeroBolsas.to_numpy()) or not np.allclose(ag["sum"],d.Peso_kg,atol=tolerancia,rtol=0):
            raise ValueError(f"Los conteos y sumas de bolsas no concilian con el histórico (tolerancia: {tolerancia:g} kg/día).")
    return fechas,c,w,b

def ajustar(c,w):
    """MLE: lambda_i por centro; marcas Gamma comunes con verosimilitud condicional."""
    lam=c.mean(axis=0)
    pos=c>0
    n=c[pos].astype(float); y=w[pos]
    if len(y)<3 or n.sum()==0:
        raise ValueError("No hay suficientes observaciones con generación positiva para ajustar Gamma.")
    def nll(loga):
        a=np.exp(loga); k=n*a; theta=y.sum()/k.sum()
        return -np.sum((k-1)*np.log(y)-y/theta-special.gammaln(k)-k*np.log(theta))
    fit=minimize_scalar(nll,bounds=(np.log(.001),np.log(10000)),method="bounded")
    if not fit.success or not np.isfinite(fit.fun):
        raise ValueError("No convergió el ajuste Gamma.")
    a=float(np.exp(fit.x)); th=float(y.sum()/(n.sum()*a))
    return lam,a,th

def simular(lam,a,th,dias,rng):
    c=rng.poisson(lam,size=(dias,len(lam)))
    w=np.zeros(c.shape,float); p=c>0
    w[p]=rng.gamma(c[p]*a,th)
    return c,w

def ks_uniforme(z):
    z=np.sort(np.asarray(z)); n=len(z)
    return float(max(np.max(np.arange(1,n+1)/n-z),np.max(z-np.arange(n)/n))) if n else np.nan

def ks_conteo(x,lam):
    u,n=np.unique(x,return_counts=True)
    emp=np.cumsum(n)/len(x)
    return float(max(np.max(abs(emp-stats.poisson.cdf(u,lam))),
                     np.max(abs(emp-n/len(x)-stats.poisson.cdf(u-1,lam)))))

def cdf_compuesta(x,lam,a,th):
    """CDF por mezcla, suma Poisson con masa omitida <= 2e-10."""
    x=np.asarray(x,dtype=float)
    if lam==0:return np.ones(x.shape)
    lo=max(1,int(stats.poisson.ppf(1e-10,lam)))
    hi=max(lo,int(stats.poisson.ppf(1-1e-10,lam)))
    k=np.arange(lo,hi+1); p=stats.poisson.pmf(k,lam)
    F=np.full(x.shape,np.exp(-lam))
    # Limita memoria al evaluar varios miles de días.
    for j in range(0,len(x),256):
        F[j:j+256]+=np.sum(p[:,None]*special.gammainc(a*k[:,None],x[None,j:j+256]/th),axis=0)
    return np.clip(F,0,1)

def _pits(c,w,lam,a,th,rng):
    z=np.full(w.shape,np.nan)
    pos=c>0
    z[pos]=special.gammainc(c[pos]*a,w[pos]/th)
    u=np.column_stack([cdf_compuesta(w[:,i],l,a,th) for i,l in enumerate(lam)])
    # PIT aleatorizado únicamente en el átomo de cero.
    zero=w==0
    u[zero]=rng.random(zero.sum())*np.broadcast_to(np.exp(-lam),w.shape)[zero]
    return z,u

def _estadisticos(c,w,lam,a,th,rng):
    z,u=_pits(c,w,lam,a,th,rng)
    ck=np.array([ks_conteo(c[:,i],l) for i,l in enumerate(lam)])
    gk=np.array([ks_uniforme(z[:,i][np.isfinite(z[:,i])]) for i in range(c.shape[1])])
    mk=np.array([ks_uniforme(u[:,i]) for i in range(c.shape[1])])
    return np.array([max(ck),np.nanmax(gk),max(mk)]),ck,gk,mk,z,u

def holm(p):
    p=np.asarray(p,float); q=np.full(p.shape,np.nan); ix=np.flatnonzero(np.isfinite(p))
    ix=ix[np.argsort(p[ix])]
    if len(ix):q[ix]=np.minimum(1,np.maximum.accumulate(p[ix]*np.arange(len(ix),0,-1)))
    return q

def _ljung(x):
    x=np.asarray(x,float); n=len(x)
    if n<20 or np.var(x)==0:return np.nan
    x=x-x.mean(); m=min(7,n//5)
    ac=np.array([x[k:]@x[:-k]/(x@x) for k in range(1,m+1)])
    return float(stats.chi2.sf(n*(n+2)*np.sum(ac**2/(n-np.arange(1,m+1))),m))

def _individual(b, corte, B, rng):
    if b is None:return None
    x=b.loc[b.Fecha<corte,"Peso_kg"].to_numpy()
    if len(x)<10 or np.std(x)==0:return {"n":len(x),"p":np.nan,"forma":np.nan,"escala":np.nan}
    # Muestra aleatoria reproducible para el diagnóstico de bolsas; no altera MLE del panel.
    if len(x)>5000:x=rng.choice(x,5000,replace=False)
    a,_,th=stats.gamma.fit(x,floc=0)
    k=ks_uniforme(stats.gamma.cdf(x,a,scale=th)); excede=0
    for _ in range(B):
        s=rng.gamma(a,th,len(x)); aa,_,tt=stats.gamma.fit(s,floc=0)
        excede+=ks_uniforme(stats.gamma.cdf(s,aa,scale=tt))>=k
    return {"n":len(x),"p":(excede+1)/(B+1),"forma":a,"escala":th}

def validar(fechas,c,w,ids,bolsas=None,fraccion=.7,B=199,signif=.05,seed=584,nivel=.95):
    """Bootstrap paramétrico con reajuste; máximo KS por centros (3 familias)."""
    if not 0.5<=fraccion<=.9 or B<19 or not 0<signif<1:
        raise ValueError("Configuración de validación fuera de rango.")
    dias=len(fechas); nt=int(dias*fraccion); nv=dias-nt
    if nt<3 or nv<1:raise ValueError("Se necesitan al menos 5 días para resumen y partición.")
    rng=np.random.default_rng(seed)
    tr,wt=c[:nt],w[:nt]
    lam,a,th=ajustar(tr,wt)
    obs,ck,gk,mk,z,u=_estadisticos(tr,wt,lam,a,th,rng)
    exc=np.zeros(3,int); ok=0
    for _ in range(B):
        cc,ww=simular(lam,a,th,nt,rng)
        try:ll,aa,tt=ajustar(cc,ww)
        except ValueError:continue
        ss,*_=_estadisticos(cc,ww,ll,aa,tt,rng)
        if np.isfinite(ss).all():
            exc+=ss>=obs; ok+=1
    ps=(exc+1)/(ok+1) if ok else np.full(3,np.nan)
    individual=_individual(bolsas,fechas[nt],B,rng)
    nombres=["Frecuencia Poisson (máximo KS discreto)","Peso dado N: Gamma (máximo KS de PIT)",
             "Peso diario Poisson-Gamma (máximo KS de PIT)"]
    pp=list(ps); estad=list(obs)
    if individual is not None:
        nombres.append("Peso individual Gamma (KS, ajuste individual)");pp.append(individual["p"]);estad.append(np.nan)
    # Corrige por pruebas principales; max por centros ya controla esa dimensión en cada prueba.
    qa=holm(pp)
    pruebas=pd.DataFrame({"Prueba":nombres,"Estadistico":estad,"p_bootstrap":pp,"p_Holm":qa})
    pruebas["Resultado"]=np.where(~np.isfinite(qa),"No evaluable",np.where(qa<signif,"Rechazo","No rechazo"))
    # Diagnóstico temporal aproximado; corrección conjunta por centros y series.
    temp=np.array([[_ljung(tr[:,i]),_ljung(wt[:,i])] for i in range(len(ids))])
    temp_adj=holm(temp.ravel()).reshape(temp.shape)
    # Asociación aproximada del PIT condicional con el conteo, no prueba de independencia individual.
    pc=[]
    for i in range(len(ids)):
        mask=tr[:,i]>0
        if mask.sum()<20 or np.unique(tr[mask,i]).size<2 or np.unique(z[mask,i]).size<2:pc.append(np.nan)
        else:pc.append(float(stats.spearmanr(tr[mask,i],z[mask,i]).pvalue))
    pc_adj=holm(pc)
    # Pronóstico fijo, sin reajuste sobre prueba. Monte Carlo con muestra independiente.
    draws_n,draws=simular(lam,a,th,20000,rng)
    p=(1-nivel)/2
    low,hi=np.quantile(draws,[p,1-p],axis=0)
    ln,hn=np.quantile(draws_n,[p,1-p],axis=0)
    pred=lam*a*th; obs_w=w[nt:]; obs_n=c[nt:]
    out=pd.DataFrame({"Centro":ids,"Lambda_bolsas_dia":lam,
        "Media_conteo_train":tr.mean(0),"Var_conteo_train":tr.var(0,ddof=1),
        "Dispersion_var_media":np.divide(tr.var(0,ddof=1),lam,out=np.full(lam.shape,np.nan),where=lam>0),
        "Media_kg_train":wt.mean(0),"Kg_por_bolsa_train":np.divide(wt.sum(0),tr.sum(0),out=np.full(lam.shape,np.nan),where=tr.sum(0)>0),
        "Media_modelo_kg":pred,"SD_modelo_kg":np.sqrt(lam*a*(a+1)*th**2),
        "KS_conteo":ck,"KS_condicional":gk,"KS_compuesto":mk,
        "p_Ljung_conteo_Holm":temp_adj[:,0],"p_Ljung_peso_Holm":temp_adj[:,1],"p_Spearman_N_PIT_Holm":pc_adj,
        "Media_kg_prueba":obs_w.mean(0),"MAE_kg":np.abs(obs_w-pred).mean(0),
        "RMSE_kg":np.sqrt(((obs_w-pred)**2).mean(0)),
        "MAE_base_media_train_kg":np.abs(obs_w-wt.mean(0)).mean(0),
        "Limite_inferior_kg":low,"Limite_superior_kg":hi,
        "Cobertura_kg_pct":100*((obs_w>=low)&(obs_w<=hi)).mean(0),
        "Cobertura_conteos_pct":100*((obs_n>=ln)&(obs_n<=hn)).mean(0)})
    alertas=[]
    if dias<30 or nt<20 or nv<7:alertas.append("Muestra insuficiente para habilitar calibración: mínimo operativo 30 días, 20 de entrenamiento y 7 de prueba; no garantiza potencia.")
    if (lam<=0).any() or (tr>0).sum(0).min()<10:alertas.append("Algún centro tiene menos de diez días positivos en entrenamiento; Gamma por centro no evaluable con solidez.")
    if a<.0011 or a>9990:alertas.append("El parámetro Gamma alcanza un límite numérico; ajuste inestable.")
    if ok<.95*B:alertas.append("Bootstrap incompleto; no se recomienda calibrar.")
    if (~np.isfinite(qa)).any():alertas.append("Alguna prueba principal no pudo evaluarse.")
    if (qa<signif).any():alertas.append("Se rechazó al menos una hipótesis distributiva (Holm).")
    if (temp_adj<signif).any():alertas.append("Autocorrelación detectada (Ljung–Box aproximado); considerar tasas dinámicas por calendario.")
    if (pc_adj<signif).any():alertas.append("Asociación entre conteo y PIT del peso condicional; revisar independencia frecuencia–peso.")
    return dict(dias=dias,nt=nt,nv=nv,fechas=fechas,lam=lam,forma=a,escala=th,pruebas=pruebas,
                por_centro=out,alertas=alertas,habilitado=not alertas,bootstrap_ok=ok,B=B,
                individual=individual,draws=draws,draws_n=draws_n,c=c,w=w,z=z,u=u,nivel=nivel)

def demo(ids,dias=180,seed=581):
    rng=np.random.default_rng(seed); fechas=pd.date_range("2025-01-01",periods=dias)
    lam=np.linspace(12,24,len(ids)); a=9.; th=1/3
    c,w=simular(lam,a,th,dias,rng)
    return pd.DataFrame({"Fecha":np.repeat(fechas,len(ids)),ID:np.tile(ids,dias),
                         "NumeroBolsas":c.ravel(),"Peso_kg":w.ravel()})
