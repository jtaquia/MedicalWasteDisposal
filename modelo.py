"""Núcleo no bayesiano: Poisson-Gamma, EOQ de recolección y rutas por MILP."""
from __future__ import annotations
import itertools
import math
from dataclasses import dataclass
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp, minimize_scalar
from scipy.sparse import coo_matrix, csr_matrix
from scipy.stats import norm

CAPACIDADES = np.array([2000, 3000, 3600], dtype=int)

def leer_tabla(origen, tipo):
    nombre = str(getattr(origen, "name", origen)).lower()
    if nombre.endswith(".xlsx"):
        df = pd.read_excel(origen, engine="openpyxl")
    else:
        df = pd.read_csv(origen, sep=None, engine="python", encoding="utf-8-sig")
    df.columns = [str(x).strip() for x in df.columns]
    clave, valor = ("ID_CentroSalud", "PesoDesperdicio") if tipo=="centros" else ("ID_Deposito", "NumCamiones")
    columnas = [clave, "latitud", "longitud", valor]
    faltan = set(columnas)-set(df.columns)
    if faltan:
        raise ValueError("Faltan columnas: "+", ".join(sorted(faltan)))
    df = df[columnas].copy()
    if df.empty or df[clave].isna().any() or df[clave].astype(str).str.strip().eq("").any():
        raise ValueError("Archivo vacío o identificadores vacíos")
    df[clave] = df[clave].astype(str).str.strip()
    if df[clave].duplicated().any():
        raise ValueError("Identificadores duplicados")
    for col in columnas[1:]:
        df[col] = pd.to_numeric(df[col], errors="raise")
    if not np.isfinite(df[columnas[1:]].to_numpy(float)).all():
        raise ValueError("Hay coordenadas/pesos no finitos")
    if (df.latitud.abs()>90).any() or (df.longitud.abs()>180).any() or (df[valor]<0).any():
        raise ValueError("Coordenadas o cantidades fuera de rango")
    if tipo=="depositos":
        if (df[valor]%1!=0).any():
            raise ValueError("NumCamiones debe ser entero")
        df[valor] = df[valor].astype(int)
        if df[valor].sum()==0:
            raise ValueError("No hay camiones disponibles.")
    return df.reset_index(drop=True)

def parametros(centros, dias_referencia, media_bolsa, sd_bolsa, total_objetivo=None):
    medias=centros.PesoDesperdicio.to_numpy(float)/dias_referencia
    if medias.sum()<=0:
        raise ValueError("La generación esperada total debe ser positiva.")
    if total_objetivo is not None:
        medias *= total_objetivo/medias.sum()
    return medias/media_bolsa, (media_bolsa/sd_bolsa)**2, sd_bolsa**2/media_bolsa

def demanda(lambdas, forma, escala, dias, seed, amplitud=0., tendencia=0.):
    """Suma exacta de N Gamma iid: Gamma(N*forma, escala). Sin redondeo de kg."""
    rng=np.random.default_rng(seed)
    t=np.arange(dias)
    factor=(1+amplitud*np.sin(2*np.pi*t/7))*(1+tendencia*t/max(1,dias-1))
    tasas=factor[:,None]*np.asarray(lambdas)[None,:]
    conteos=rng.poisson(tasas)
    pesos=np.zeros_like(tasas,dtype=float)
    mask=conteos>0
    pesos[mask]=rng.gamma(forma*conteos[mask],escala)
    return conteos,pesos,tasas

def muestras_periodo(tasas, forma, escala, n, seed):
    rng=np.random.default_rng(seed)
    cnt=rng.poisson(np.sum(tasas,axis=0),size=(n,tasas.shape[1]))
    out=np.zeros_like(cnt,dtype=float)
    mask=cnt>0
    out[mask]=rng.gamma(forma*cnt[mask],escala)
    return out

def curva_eoq(mu, H, K, v, h, cap, tmax, puntos=250):
    """Costo en soles por H días. h: S/kg/día; K: S/viaje."""
    if min(mu,H,K,h,cap,tmax)<=0 or v<0:
        raise ValueError("Los parámetros EOQ deben ser positivos (v >=0).")
    D=mu*H
    q_teor=math.sqrt(2*K*mu/h)
    q_max=min(cap,mu*tmax)
    def costo(q): return K*D/q + h*H*q/2 + v*D
    q_fact=min(q_teor,q_max)
    # Si el mínimo es una frontera, se evalúa explícitamente.
    numerical=minimize_scalar(costo,bounds=(q_max*1e-6,q_max),method="bounded")
    q_num=min([numerical.x,q_max],key=costo)
    q=np.linspace(max(1e-9,min(q_fact,q_teor)*.10),max(q_teor*1.4,q_max*1.1),puntos)
    q=np.unique(np.r_[q,q_fact,q_teor,q_max])
    df=pd.DataFrame({"Q_kg":q,"Costo fijo":K*D/q,"Almacenamiento":h*H*q/2,"Variable":v*D,"Total":costo(q),"Factible":q<=q_max+1e-8})
    return dict(Q_teorico=q_teor,Q_factible=q_fact,Q_numerico=q_num,T_factible=q_fact/mu,Costo=costo(q_fact),Q_max=q_max,curva=df)

def distancias_geo(coords, factor=1.25, velocidad=30.):
    coords=np.radians(np.asarray(coords,float))
    lat,lon=coords[:,0],coords[:,1]
    a=np.sin((lat[:,None]-lat)/2)**2+np.cos(lat[:,None])*np.cos(lat)*np.sin((lon[:,None]-lon)/2)**2
    km=2*6371.0088*np.arcsin(np.sqrt(np.clip(a,0,1)))*factor
    return km, km/velocidad

@dataclass(frozen=True)
class Ruta:
    deposito:int
    tipo:int
    centros:tuple
    distancia:float
    horas:float
    peso:float
    plan:float
    prob_exceso:float
    costo:float

def ruta_metricas(orden, deposito, n, km, horas, servicio):
    seq=(n+deposito,*orden,n+deposito)
    return (sum(km[a,b] for a,b in zip(seq,seq[1:])),
            sum(horas[a,b] for a,b in zip(seq,seq[1:]))+len(orden)*servicio)

def _ordenes_exactos(n, d, km):
    """Held-Karp: recorrido cerrado de distancia mínima por subconjunto."""
    depot=n+d
    dp={(1<<j,j):(float(km[depot,j]),(j,)) for j in range(n)}
    for mask in range(1,1<<n):
        for j in range(n):
            if not mask&(1<<j) or mask==1<<j: continue
            old=mask^(1<<j)
            opts=[(dp[old,k][0]+km[k,j],dp[old,k][1]+(j,)) for k in range(n) if old&(1<<k)]
            dp[mask,j]=min(opts,key=lambda x:x[0])
        yield min(((dp[mask,j][0]+km[j,depot],dp[mask,j][1]) for j in range(n) if mask&(1<<j)),key=lambda x:x[0])[1]

def _ordenes_heuristicos(n,d,km,coords,seed):
    """Pool de rutas: singleton, barridos, vecinos y segmentos; no certificado global."""
    rng=np.random.default_rng(seed+d)
    depot=n+d
    xy=np.asarray(coords)
    angle=np.arctan2(xy[:n,0]-xy[depot,0],xy[:n,1]-xy[depot,1])
    orders=[tuple(np.argsort(angle)),tuple(np.argsort(km[depot,:n]))]
    for start in np.argsort(km[depot,:n])[:min(n,12)]:
        seq=[int(start)]; rem=set(range(n))-{int(start)}
        while rem:
            j=min(rem,key=lambda x:km[seq[-1],x]);seq.append(j);rem.remove(j)
        orders.append(tuple(seq))
    for _ in range(4): orders.append(tuple(rng.permutation(n).tolist()))
    seen={}
    # Se conservan los órdenes más cortos de cada subconjunto.
    for order in orders:
        for seq in (order,tuple(reversed(order))):
            for i in range(n):
                for j in range(i+1,n+1):
                    path=seq[i:j]
                    key=frozenset(path)
                    dist=ruta_metricas(path,d,n,km,km*0,0)[0]
                    if key not in seen or dist<seen[key][0]:seen[key]=(dist,path)
    return (p for _,p in seen.values())

def crear_pool(pesos, sims, coords, km, horas, limites, K, ckm, nivel=.95, riesgo=True, servicio=.25, max_horas=8., seed=53):
    """Rutas con demanda realizada y reserva empírica de planificación; sin fraccionar centros."""
    n=len(pesos); rutas=[]
    for d,lim in enumerate(limites):
        if lim<=0:continue
        ordenes=_ordenes_exactos(n,d,km) if n<=9 else _ordenes_heuristicos(n,d,km,coords,seed)
        for orden in ordenes:
            ix=list(orden)
            peso=float(np.sum(pesos[ix]))
            if peso>CAPACIDADES[-1]+1e-8:continue
            simul=sims[:,ix].sum(axis=1)
            reservado=max(peso,float(np.quantile(simul,nivel,method="higher"))) if riesgo else peso
            if reservado>CAPACIDADES[-1]+1e-8:continue
            distance,duracion=ruta_metricas(orden,d,n,km,horas,servicio)
            if not np.isfinite(distance+duracion) or duracion>max_horas+1e-8:continue
            for k,cap in enumerate(CAPACIDADES):
                if reservado<=cap+1e-8:
                    rutas.append(Ruta(d,k,tuple(map(int,orden)),distance,duracion,peso,reservado,float(np.mean(simul>cap)),float(K[k]+ckm[k]*distance)))
    return rutas

def composiciones(max_trucks):
    return [(a,b,c) for a in range(max_trucks+1) for b in range(max_trucks+1-a) for c in range(max_trucks+1-a-b) if 1<=a+b+c<=max_trucks]

def resolver_escenarios(pool,n,limites,max_trucks,tiempo=2.,solo_homogenea=False,progreso=None):
    """Una MILP por composición exacta. Toda sede cubierta una vez. Un viaje por camión."""
    comps=sorted(composiciones(max_trucks),key=lambda c:(sum(c),c[::-1]))
    if solo_homogenea:comps=[c for c in comps if sum(x>0 for x in c)==1]
    registros=[]; soluciones={}
    m=len(pool); nd=len(limites)
    if m:
        ii=[];jj=[]
        for j,r in enumerate(pool):
            for i in (*r.centros,n+r.deposito,n+nd+r.tipo):ii.append(i);jj.append(j)
        A=coo_matrix((np.ones(len(ii)),(ii,jj)),shape=(n+nd+3,m)).tocsr()
        objetivo=np.asarray([r.costo for r in pool])
    for ix,comp in enumerate(comps):
        sid=f"{comp[0]}-{comp[1]}-{comp[2]}"
        row={"ID":sid,"2 t":comp[0],"3 t":comp[1],"3,6 t":comp[2],"Camiones":sum(comp),"Capacidad_kg":int(np.dot(comp,CAPACIDADES))}
        if m:
            lb=np.r_[np.ones(n),np.zeros(nd),comp];ub=np.r_[np.ones(n),limites,comp]
            res=milp(objetivo,integrality=np.ones(m),bounds=Bounds(0,1),constraints=LinearConstraint(A,lb,ub),options={"time_limit":float(tiempo),"mip_rel_gap":0.001})
            p=[] if res.x is None else [pool[j] for j in np.flatnonzero(res.x>.5)]
            cover=sorted(i for r in p for i in r.centros)
            typ=[sum(r.tipo==k for r in p) for k in range(3)]
            dep=[sum(r.deposito==d for r in p) for d in range(nd)]
            valido=cover==list(range(n)) and typ==list(comp) and all(a<=b for a,b in zip(dep,limites))
            if valido:
                soluciones[sid]=p
                row.update(Estado="Óptimo MILP/pool" if res.status==0 else "Factible MILP/pool (límite)",Costo_rutas=sum(r.costo for r in p),Distancia_km=sum(r.distancia for r in p),Carga_kg=sum(r.peso for r in p),Utilizacion=100*sum(r.peso for r in p)/row["Capacidad_kg"])
            else:row["Estado"]="Sin solución en pool" if res.status==2 else "Sin solución certificada (límite/error)"
        else:row["Estado"]="Sin rutas factibles"
        registros.append(row)
        if progreso:progreso((ix+1)/len(comps))
    return pd.DataFrame(registros),soluciones

def frente(tabla):
    df=tabla.copy()
    c=df.Costo_total.to_numpy();u=df.Utilizacion.to_numpy()
    df["Pareto"]=[not np.any((c<=c[i]+1e-8)&(u>=u[i]-1e-8)&((c<c[i]-1e-8)|(u>u[i]+1e-8))) for i in range(len(df))]
    def norm_min(a):
        return (a-a.min())/(a.max()-a.min()) if a.max()>a.min() else np.zeros_like(a)
    df["Costo_norm"]=norm_min(c);df["Ociosidad_norm"]=norm_min(100-u)
    return df

def detalle_rutas(rutas,centros,depositos,sims_test=None):
    rows=[]
    for idx,r in enumerate(rutas,1):
        d=depositos.iloc[r.deposito].ID_Deposito
        sec=[centros.iloc[i].ID_CentroSalud for i in r.centros]
        risk=float(np.mean(sims_test[:,list(r.centros)].sum(axis=1)>CAPACIDADES[r.tipo])) if sims_test is not None else None
        rows.append({"Ruta":idx,"Depósito":d,"Secuencia":" → ".join([d,*sec,d]),"Capacidad_kg":CAPACIDADES[r.tipo],"Carga_kg":r.peso,"Reserva_kg":r.plan,"Utilización_%":100*r.peso/CAPACIDADES[r.tipo],"Km_modelo":r.distancia,"Horas_estimadas":r.horas,"Costo_ruta_S":r.costo,"Prob_exceso_MC_validacion":risk})
    return pd.DataFrame(rows)

def politica_agregada(serie,q,K,v,h,cap,tmax):
    """Revisión cada día, retira todo al cierre por umbral o edad del lote.
    Viajes equivalentes enteros, división agregada ideal; no optimiza rutas."""
    inv=0.; edad=0; viajes=0; despachos=0; kg=0.; holding=0.; capacidad=0.
    for i,x in enumerate(np.asarray(serie,float)):
        holding+=h*(inv+x/2)
        inv+=x;edad+=1
        if inv>=q or edad>=tmax or i==len(serie)-1:
            if inv>0:
                trips=math.ceil(inv/cap)
                despachos+=1;viajes+=trips;capacidad+=trips*cap;kg+=inv
            inv=0.;edad=0
    return {"Umbral_kg":q,"Despachos":despachos,"Viajes":viajes,"Carga_kg":kg,
            "Costo_fijo":K*viajes,"Costo_variable":v*kg,"Costo_almacenamiento":holding,
            "Costo_total":K*viajes+v*kg+holding,"Utilizacion":100*kg/capacidad if capacidad else 0.}

def curva_politica(serie,K,v,h,cap,tmax,q_ref,puntos=100):
    grid=np.unique(np.r_[np.linspace(max(.01,min(cap*.01,q_ref)),cap,puntos),min(q_ref,cap)])
    return pd.DataFrame([politica_agregada(serie,q,K,v,h,cap,tmax) for q in grid])
