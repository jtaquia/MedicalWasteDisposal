"""Comparación VRPy por depósito, con asignación y flota fijadas por el MILP."""
import math
from modelo import CAPACIDADES, ruta_metricas

def _comparar(rutas,peso,km,horas,K,ckm,servicio,max_horas):
    import networkx as nx
    from vrpy import VehicleRoutingProblem
    n=len(peso); resultado=[]
    for d in sorted({r.deposito for r in rutas}):
        base=[r for r in rutas if r.deposito==d]
        ids=sorted({i for r in base for i in r.centros})
        tipos_conf=[k for k in range(3) if any(r.tipo==k for r in base)]
        num=[sum(r.tipo==k for r in base) for k in tipos_conf]
        # VRPy exige Source/Sink, demandas enteras, arcos con listas para mixed_fleet.
        G=nx.DiGraph()
        G.add_node("Source",demand=0);G.add_node("Sink",demand=0)
        for i in ids:G.add_node(i,demand=int(math.ceil(float(peso[i]))))
        def arco(a,b):
            ia=n+d if a=="Source" else a;ib=n+d if b=="Sink" else b
            costs=[max(.00001,float(km[ia,ib])*float(ckm[k])) for k in tipos_conf]
            G.add_edge(a,b,cost=costs,time=int(math.ceil(60*(horas[ia,ib]+(servicio if b!="Sink" else 0)))))
        for i in ids:
            arco("Source",i);arco(i,"Sink")
            for j in ids:
                if i!=j:arco(i,j)
        # En homogeneous VRPy se mantiene lista de capacidad de un elemento y mixed_fleet.
        vrp=VehicleRoutingProblem(G,load_capacity=[int(CAPACIDADES[k]) for k in tipos_conf],fixed_cost=[float(K[k]) for k in tipos_conf],num_vehicles=num,mixed_fleet=True,use_all_vehicles=True,duration=int(max_horas*60))
        vrp.solve(initial_routes=[["Source",*r.centros,"Sink"] for r in base],cspy=False,pricing_strategy="Exact",time_limit=15)
        routes=vrp.best_routes
        types=vrp.best_routes_type
        if not routes:raise RuntimeError("VRPy no devolvió rutas.")
        seen=[];counts=[0]*len(tipos_conf)
        for rid,seq in routes.items():
            idx=types[rid];k=tipos_conf[idx];counts[idx]+=1
            order=tuple(i for i in seq if i not in ("Source","Sink"))
            if not order:continue
            carga=float(sum(peso[i] for i in order));dist,hr=ruta_metricas(order,d,n,km,horas,servicio)
            if carga>CAPACIDADES[k]+1e-6 or hr>max_horas+1e-6:raise RuntimeError("VRPy devolvió ruta fuera de límites.")
            seen.extend(order)
            resultado.append({"Depósito_idx":d,"Tipo_t":CAPACIDADES[k]/1000,"Centros_idx":list(order),"Carga_kg":carga,"Km":dist,"Horas":hr,"Costo_S":K[k]+ckm[k]*dist})
        if sorted(seen)!=ids or counts!=num:raise RuntimeError("La solución VRPy no conserva cobertura/composición.")
    return resultado

def comparar_vrpy(rutas,peso,km,horas,K,ckm,servicio,max_horas):
    """Si VRPy mixto no resuelve, prueba por depósito y tipo, sin reasignación de tipo."""
    try:
        out=_comparar(rutas,peso,km,horas,K,ckm,servicio,max_horas)
        for row in out: row["Modo"]="VRPy por depósito"
        return out
    except Exception as original:
        out=[]
        try:
            for k in sorted({r.tipo for r in rutas}):
                out.extend(_comparar([r for r in rutas if r.tipo==k],peso,km,horas,K,ckm,servicio,max_horas))
        except Exception:
            raise RuntimeError("VRPy no resolvió ni por depósito mixto ni por tipo; el resultado MILP permanece válido.") from original
        for row in out: row["Modo"]="VRPy por depósito y tipo (alternativa)"
        return out
