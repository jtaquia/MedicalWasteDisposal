from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components
from modelo import (CAPACIDADES,leer_tabla,parametros,demanda,muestras_periodo,curva_eoq,distancias_geo,
                    crear_pool,resolver_escenarios,frente,detalle_rutas,curva_politica)
from mapas import matriz_google,ruta_google,html_google,COLORS
from validacion_ui import etapa_validacion

st.set_page_config(page_title="Residuos médicos | Optimización logística",page_icon="🚚",layout="wide")
BASE=Path(__file__).resolve().parent
st.title("Optimización logística de residuos médicos")
st.caption("Poisson compuesto • cantidad económica de recogida • selección de flota y rutas")
st.markdown("Modelo no bayesiano. Datos de entrada editables, escenarios reproducibles y optimización por costo y utilización.")

def csv(df):return df.to_csv(index=False).encode("utf-8-sig")

def figstyle(fig):
    fig.update_layout(template="plotly_white",margin=dict(l=20,r=20,t=35,b=20),legend=dict(orientation="h",y=-.19))
    return fig

with st.sidebar:
    st.header("Configuración")
    st.subheader("1 · Datos")
    fc=st.file_uploader("Centros de salud",type=["csv","xlsx"],key="fc")
    fd=st.file_uploader("Depósitos",type=["csv","xlsx"],key="fd")
    st.caption("Si no carga archivos, se usan los dos CSV adjuntos al proyecto.")
    st.subheader("2 · Generación")
    horizonte=st.number_input("Días de simulación y horizonte de costo",min_value=7,max_value=730,value=180,step=1)
    ref=st.number_input("PesoDesperdicio corresponde a (días)",min_value=1.,max_value=365.,value=1.,step=1.)
    escalar=st.checkbox("Reescalar generación total (kg/día)",value=False)
    media_obj=st.number_input("Generación total objetivo (kg/día)",min_value=1.,value=300.,step=10.,disabled=not escalar)
    mu_b=st.number_input("Peso medio por bolsa (kg)",min_value=.1,max_value=50.,value=3.,step=.25)
    sd_b=st.number_input("Desviación del peso (kg)",min_value=.05,max_value=50.,value=1.,step=.1)
    amp=st.slider("Variación semanal de la tasa",0.,.8,0.,.05)
    tendencia=st.slider("Cambio de tasa al final del horizonte",-.7,1.,0.,.05)
    seed=st.number_input("Semilla aleatoria",min_value=0,max_value=2**31-100,value=42,step=1)
    st.subheader("3 · Restricciones")
    especial=st.checkbox("Escenario excepcional de 72 h debidamente sustentado",value=False)
    tmax=3 if especial else 2
    periodo=st.selectbox("Intervalo entre visitas (días)",list(range(1,tmax+1)),index=1)
    comienzo=st.number_input("Día inicial del bloque a recoger",1,int(horizonte-periodo+1),1,1)
    max_trucks=st.slider("Máximo de camiones activos",1,5,5)
    hom=st.checkbox("Solo flotas homogéneas",value=False)
    horas_max=st.number_input("Duración máxima de ruta (h)",min_value=.5,max_value=24.,value=8.,step=.5)
    minutos=st.number_input("Servicio por centro (min)",min_value=0.,max_value=120.,value=15.,step=5.)
    reserva=st.checkbox("Reserva estocástica de capacidad",value=True)
    nivel=st.slider("Confianza de planificación",.80,.99,.95,.01,disabled=not reserva)
    nsim=st.number_input("Muestras Monte Carlo de planificación",min_value=200,max_value=5000,value=1000,step=200)
    st.subheader("4 · Costos (S/)")
    st.caption("K=180, v=0,45, h=0,20 del ejemplo del artículo. Otros valores son supuestos ajustables.")
    with st.expander("Costos por tipo de camión",expanded=False):
        K=[];ckm=[]
        for i,cap in enumerate(CAPACIDADES):
            st.markdown(f"**Camión {cap/1000:g} t**")
            K.append(st.number_input(f"Costo fijo por viaje ({cap} kg)",min_value=1.,value=[180.,225.,260.][i],step=10.,key=f"K{i}"))
            ckm.append(st.number_input(f"Costo por km ({cap} kg)",min_value=0.,value=[1.5,1.8,2.1][i],step=.1,key=f"c{i}"))
    v=st.number_input("Costo por kg recolectado",min_value=0.,value=.45,step=.05)
    h=st.number_input("Almacenamiento por kg/día",min_value=.001,value=.20,step=.05,format="%.3f")
    st.subheader("5 · Distancias y Google Maps")
    modo=st.radio("Distancias para optimizar",["Haversine ajustada (estimación)","Google Routes API (vial)"])
    factor=st.number_input("Factor vial aproximado",min_value=1.,max_value=3.,value=1.25,step=.05,disabled=modo.startswith("Google"))
    velocidad=st.number_input("Velocidad media (km/h)",min_value=5.,max_value=100.,value=30.,step=5.,disabled=modo.startswith("Google"))
    api_map=st.text_input("Clave Maps JavaScript API (mapa)",type="password",help="Solo en la sesión. Una clave de navegador es visible para su navegador; restrínjala por sitio y API.")
    api_route=st.text_input("Clave Routes API (matriz y trazados viales)",type="password",help="Opcional con distancias estimadas. Use una clave de servidor distinta, restringida a Routes API/IP. No se escribe en archivos.")
    if modo.startswith("Google"):st.warning("La matriz realiza consultas facturables a Google al pulsar Optimizar. Revise límites y cuotas.")
    tiempo=st.number_input("Límite MILP por composición (segundos)",min_value=.2,max_value=30.,value=2.,step=.5)

try:
    centros=leer_tabla(fc or BASE/"data/centros_salud_ejemplo.csv","centros")
    depositos=leer_tabla(fd or BASE/"data/depositos_ejemplo.csv","depositos")
    if len(centros)>100 or len(depositos)>15:raise ValueError("Esta versión admite hasta 100 centros y 15 depósitos.")
except Exception as e:
    st.error("Revise los datos: "+str(e));st.stop()

calibracion=etapa_validacion(centros)
origen="Simulación parametrizada (sin calibración)"
firma_validacion=None
try:
    if calibracion is None:
        lambdas,forma,escala=parametros(centros,ref,mu_b,sd_b,media_obj if escalar else None)
    else:
        lambdas,forma,escala,origen,firma_validacion=calibracion
        mu_b=forma*escala;sd_b=np.sqrt(forma)*escala
        amp=tendencia=0.
    counts,weights,tasas=demanda(lambdas,forma,escala,int(horizonte),int(seed),amp,tendencia)
except Exception as e:
    st.error("Revise los datos: "+str(e));st.stop()

st.caption("Demanda utilizada en todas las etapas: **"+origen+"**")
n=len(centros);nd=len(depositos)
coords=np.vstack([centros[["latitud","longitud"]].to_numpy(),depositos[["latitud","longitud"]].to_numpy()])
limites=depositos.NumCamiones.to_numpy(int)
max_real=min(max_trucks,int(limites.sum()),n)
i0=int(comienzo)-1;t=int(periodo)
bloque=weights[i0:i0+t];peso=bloque.sum(axis=0)
mu_total=float(tasas.mean(axis=0).sum()*mu_b)
mean_bloque=float(tasas[i0:i0+t].sum()*mu_b)
# Identificador de configuración: no contiene claves.
firma=hashlib.sha256(json.dumps([centros.to_json(),depositos.to_json(),horizonte,ref,escalar,media_obj,mu_b,sd_b,amp,tendencia,seed,t,comienzo,max_trucks,hom,horas_max,minutos,reserva,nivel,nsim,K,ckm,v,h,modo,factor,velocidad,tiempo,especial,lambdas.tolist(),forma,escala,firma_validacion],default=str).encode()).hexdigest()
resultado=st.session_state.get("resultado")
if resultado and resultado["firma"]!=firma:resultado=None

a,b,c,d=st.columns(4)
a.metric("Centros / depósitos",f"{n} / {nd}")
b.metric("Generación media esperada",f"{mu_total:,.1f} kg/día")
c.metric("Bloque simulado",f"{peso.sum():,.1f} kg",f"{t} días")
d.metric("Camiones disponibles",f"{limites.sum()}","máximo activo: "+str(max_real))

tab1,tab2,tab3,tab4=st.tabs(["Datos y demanda","Punto óptimo de recogida","Optimización multiobjetivo","Mapa y rutas"])

with tab1:
    st.subheader("Datos de entrada")
    c1,c2=st.columns([1.4,1])
    with c1:
        cp=centros.copy();cp["lambda_bolsas_día"]=lambdas;cp["Media_kg_día"]=lambdas*mu_b
        st.dataframe(cp,width="stretch",hide_index=True)
        st.download_button("Descargar plantilla centros CSV",csv(centros),"centros_salud.csv",mime="text/csv")
    with c2:
        st.dataframe(depositos,width="stretch",hide_index=True)
        st.download_button("Descargar plantilla depósitos CSV",csv(depositos),"depositos.csv",mime="text/csv")
    if calibracion is not None:
        st.info("Se usan los parámetros estimados en entrenamiento, no PesoDesperdicio ni parámetros manuales. Las series que siguen son simuladas con el modelo ajustado.")
    else:
        st.info(f"Se interpreta PesoDesperdicio como kg generados en {ref:g} día(s){' y se reescala al objetivo' if escalar else ''}. No son observaciones históricas ni demandas verificadas. Cambie el intervalo de referencia si corresponde a otra medición.")
    st.latex(r"N_{it}\sim\mathrm{Poisson}(\lambda_{it}),\quad X_{ij}\sim\mathrm{Gamma}(\alpha,\theta),\quad D_{it}=\sum_{j=1}^{N_{it}}X_{ij}")
    st.caption(f"Gamma (forma–escala): α={forma:.4g}, θ={escala:.4g}; la tasa es estacionaria en modo ajustado; en modo manual puede variar por semana y tendencia. La suma de N pesos Gamma se genera exactamente mediante Gamma(N α, θ).")
    dias=np.arange(1,int(horizonte)+1)
    diario=pd.DataFrame({"Día":dias,"Kg simulados":weights.sum(axis=1),"Kg esperados":tasas.sum(axis=1)*mu_b})
    fig=go.Figure()
    fig.add_scatter(x=dias,y=diario["Kg simulados"],name="Poisson compuesto",line=dict(color="#00847d"))
    fig.add_scatter(x=dias,y=diario["Kg esperados"],name="Media esperada",line=dict(color="#d98b39",dash="dash"))
    fig.update_layout(xaxis_title="Día",yaxis_title="kg/día",title="Generación diaria de la red")
    st.plotly_chart(figstyle(fig),width="stretch")
    l,r=st.columns(2)
    with l:
        st.plotly_chart(figstyle(px.histogram(diario,x="Kg simulados",nbins=25,title="Distribución de la generación diaria",color_discrete_sequence=["#00847d"])),width="stretch")
    with r:
        sel=st.selectbox("Centro para visualizar",centros.ID_CentroSalud.tolist())
        idx=int(centros.index[centros.ID_CentroSalud==sel][0])
        st.plotly_chart(figstyle(px.line(x=dias,y=weights[:,idx],labels={"x":"Día","y":"kg"},title=f"Generación simulada · {sel}")),width="stretch")
    largo=pd.DataFrame({"Dia":np.repeat(dias,n),"ID_CentroSalud":np.tile(centros.ID_CentroSalud.to_numpy(),len(dias)),"Lambda":tasas.ravel(),"Bolsas":counts.ravel(),"Peso_kg":weights.ravel()})
    sumario=pd.DataFrame({"Centro":centros.ID_CentroSalud,"Media teórica (kg/día)":tasas.mean(axis=0)*mu_b,"Media simulada":weights.mean(axis=0),"Desv. simulada":weights.std(axis=0),"Carga bloque_kg":peso,"Percentil 95 diario":np.quantile(weights,.95,axis=0)})
    st.dataframe(sumario.round(3),width="stretch",hide_index=True)
    st.download_button("Descargar demanda simulada (CSV)",csv(largo),"demanda_poisson_compuesta.csv",mime="text/csv")

with tab2:
    st.subheader("Cantidad económica de recolección")
    st.markdown("Referencia analítica de la red como un flujo agregado de un solo camión. Es una curva continua por tipo, independiente del ruteo específico.")
    st.latex(r"CT(Q)=\frac{K\mu H}{Q}+\frac{hHQ}{2}+v\mu H,\quad Q^*=\sqrt{\frac{2K\mu}{h}}")
    st.latex(r"Q^*_{fact}=\min(Q^*,C_k,\mu T_{max}),\quad t^*=Q^*_{fact}/\mu")
    opt=[curva_eoq(mu_total,horizonte,K[k],v,h,CAPACIDADES[k],tmax) for k in range(3)]
    tabla_o=pd.DataFrame([{"Camión_t":cap/1000,"Q* económico_kg":o["Q_teorico"],"Q* factible medio_kg":o["Q_factible"],"Q* SciPy_kg":o["Q_numerico"],"Intervalo_días":o["T_factible"],"Costo_horizonte_S":o["Costo"],"Límite_kg":o["Q_max"]} for cap,o in zip(CAPACIDADES,opt)])
    st.dataframe(tabla_o.round(2),hide_index=True,width="stretch")
    tipo=st.radio("Tipo de camión para la curva",range(3),format_func=lambda k:f"{CAPACIDADES[k]/1000:g} t",horizontal=True)
    o=opt[tipo];df=o["curva"]
    fig=go.Figure()
    for col,color in [("Costo fijo","#2a75a9"),("Almacenamiento","#d18e39"),("Variable","#87949d"),("Total","#007b83")]:
        fig.add_scatter(x=df.Q_kg,y=df[col],name=col,line=dict(color=color,width=3 if col=="Total" else 1.5))
    # Rango de inviabilidad del modelo medio; sombreado y puntos.
    fig.add_vrect(x0=o["Q_max"],x1=df.Q_kg.max(),fillcolor="#d9534f",opacity=.08,line_width=0,annotation_text="Fuera del límite medio")
    fig.add_vline(x=o["Q_teorico"],line_dash="dot",line_color="#999",annotation_text="Q* teórico")
    fig.add_scatter(x=[o["Q_factible"]],y=[o["Costo"]],mode="markers",name="Óptimo factible",marker=dict(size=12,color="#007b83",symbol="diamond"))
    fig.update_layout(xaxis_title="Cantidad por viaje (kg)",yaxis_title=f"Costo (S/) en {horizonte} días")
    st.plotly_chart(figstyle(fig),width="stretch")
    st.caption("La cantidad económica es una referencia determinística basada en la media de Poisson compuesto. La ocupación y capacidad de una realización se verifican en ruteo; el costo por km se incorpora allí. No se interpreta Q* como garantía de cumplimiento ni como política estocástica óptima global.")
    st.download_button("Descargar puntos óptimos",csv(tabla_o),"puntos_optimos.csv",mime="text/csv")
    st.subheader("Sensibilidad estocástica del umbral de recolección")
    st.markdown("Sobre los días simulados se compara la política de recoger al alcanzar Q o el máximo de días, lo que ocurra primero, con revisión diaria. Se retira todo al cierre del ciclo y se cuenta el número entero de viajes requeridos por capacidad.")
    mc=curva_politica(weights.sum(axis=1),K[tipo],v,h,CAPACIDADES[tipo],tmax,o["Q_factible"])
    best_mc=mc.loc[mc.Costo_total.idxmin()]
    xx,yy,zz=st.columns(3)
    xx.metric("Umbral de menor costo evaluado",f"{best_mc.Umbral_kg:,.1f} kg")
    yy.metric("Costo simulado agregado",f"S/ {best_mc.Costo_total:,.2f}")
    zz.metric("Viajes equivalentes",f"{int(best_mc.Viajes)}")
    fmc=px.line(mc,x="Umbral_kg",y="Costo_total",markers=True,labels={"Umbral_kg":"Umbral Q (kg)","Costo_total":f"Costo total (S/) en {horizonte} días"})
    fmc.add_scatter(x=[best_mc.Umbral_kg],y=[best_mc.Costo_total],mode="markers",marker=dict(size=12,color="#d18e39",symbol="diamond"),name="Mínimo de grilla")
    st.plotly_chart(figstyle(fmc),width="stretch")
    st.caption("Evaluación ejecutada sobre una trayectoria sintética; el mínimo se limita a la grilla evaluada y puede haber empates. Los viajes son una cota agregada ideal que permite dividir el peso entre viajes: no verifica rutas, disponibilidad de camiones o fraccionamiento de centros. La comparación multiobjetivo posterior sí incluye esas restricciones por bloque. No es una política estocástica óptima global.")
    st.download_button("Descargar sensibilidad estocástica",csv(mc),"sensibilidad_umbral.csv",mime="text/csv")

with tab3:
    st.subheader("Optimización multiobjetivo: costo versus utilización")
    st.markdown(f"Bloque de días **{comienzo}–{comienzo+t-1}** · peso realizado **{peso.sum():,.1f} kg** · esperado **{mean_bloque:,.1f} kg**. Se requiere visitar todos los centros, sin fraccionar su carga y con retorno al depósito.")
    st.caption("Se busca la mejor ruta dentro de un conjunto de rutas candidatas, para cada composición exacta de 1 a 5 camiones activos (según disponibilidad). Cada camión hace un viaje por ciclo; no se mezclan cargas de depósitos ni se autorizan sobrecargas.")
    st.latex(r"\min C=\sum_r (K_{k(r)}+c_{k(r)}d_r)y_r+vQ+hI,\qquad\max U=\frac{Q}{\sum_r C_{k(r)}y_r}")
    if n>9:st.info("Para más de 9 centros, las rutas candidatas se generan por heurísticas; una composición sin solución en el pool no prueba inviabilidad global.")
    else:st.caption("Hasta 9 centros: se enumeran subconjuntos y su recorrido cerrado de menor distancia por depósito (Held–Karp). Si las restricciones de duración descartan ese recorrido, podría existir otro orden factible.")
    if st.button("Optimizar escenarios de flota",type="primary",key="solve"):
        st.session_state.pop("resultado",None);st.session_state.pop("trazados",None);st.session_state.pop("vrpy_result",None)
        resultado=None
        try:
            with st.spinner("Construyendo matriz y escenarios Poisson compuesto…"):
                if modo.startswith("Google"):km,hrs=matriz_google(coords,api_route)
                else:km,hrs=distancias_geo(coords,factor,velocidad)
                draws=muestras_periodo(tasas[i0:i0+t],forma,escala,int(nsim),int(seed)+1)
                val=muestras_periodo(tasas[i0:i0+t],forma,escala,max(2000,int(nsim)),int(seed)+2)
                pool=crear_pool(peso,draws,coords,km,hrs,limites,K,ckm,nivel,reserva,minutos/60,horas_max,int(seed))
            bar=st.progress(0.,text="Evaluando composiciones con SciPy MILP…")
            escenarios,sols=resolver_escenarios(pool,n,limites,max_real,tiempo,hom,lambda p:bar.progress(p,text="Resolviendo composiciones de flota…"))
            bar.empty()
            # Inventario acumulado: generación en la mitad del día y retiro al cierre del bloque.
            holding=float(h*np.sum(bloque*np.arange(t-.5,0,-1)[:,None]))
            variable=float(v*peso.sum())
            fact=escenarios[escenarios.ID.isin(sols)].copy()
            if len(fact):
                fact["Costo_almacenamiento"]=holding;fact["Costo_variable"]=variable
                fact["Costo_total"]=fact.Costo_rutas+holding+variable
                fact["Costo_diario_proyectado"]=fact.Costo_total/t
                fact["Costo_horizonte_proyectado"]=fact.Costo_diario_proyectado*horizonte
                fact=frente(fact)
            resultado=dict(firma=firma,esc=escenarios,sols=sols,fact=fact,km=km,hrs=hrs,val=val,pool=len(pool),modo=modo)
            st.session_state["resultado"]=resultado
        except Exception as e:
            st.error(f"No se pudo completar la optimización: {e}")
    if resultado is None:
        st.info("Pulse Optimizar escenarios de flota para resolver el bloque con los parámetros actuales.")
    else:
        st.write(f"Rutas candidatas: **{resultado['pool']}** · composiciones evaluadas: **{len(resultado['esc'])}** · factibles encontradas: **{len(resultado['sols'])}**")
        fact=resultado["fact"]
        if fact.empty:
            st.warning("No se encontró una composición factible. Revise las cargas individuales, reserva, duración, cantidad de camiones o intervalo. No se descartan centros ni se acepta sobrecarga.")
        else:
            peso_c=st.slider("Peso del objetivo costo (utilización = 1 − peso)",0.,1.,.5,.05)
            fact=fact.copy();fact["Score"]=peso_c*fact.Costo_norm+(1-peso_c)*fact.Ociosidad_norm
            best=fact.sort_values(["Score","Costo_total","Utilizacion"],ascending=[True,True,False]).iloc[0]
            l,m,r=st.columns(3);l.metric("Composición recomendada",f"{int(best['2 t'])} / {int(best['3 t'])} / {int(best['3,6 t'])}")
            m.metric("Costo del bloque",f"S/ {best.Costo_total:,.2f}")
            r.metric("Utilización efectiva",f"{best.Utilizacion:.2f}%")
            st.caption("Normalización min–max sobre composiciones factibles del mismo bloque. El costo del horizonte es una proyección de repetir el bloque, no un resultado de 180 días de ruteo.")
            fig=px.scatter(fact,x="Costo_total",y="Utilizacion",color="Pareto",size="Camiones",hover_data=["ID","Capacidad_kg","Distancia_km","Carga_kg"],labels={"Costo_total":"Costo por ciclo (S/)","Utilizacion":"Utilización (%)"},color_discrete_map={True:"#007b83",False:"#a4afbc"})
            p=fact[fact.Pareto].sort_values("Costo_total")
            fig.add_scatter(x=p.Costo_total,y=p.Utilizacion,mode="lines+markers",name="Frontera observada",line=dict(color="#007b83",dash="dot"))
            fig.add_scatter(x=[best.Costo_total],y=[best.Utilizacion],mode="markers",marker=dict(size=14,color="#d18e39",symbol="star"),name="Recomendada")
            st.plotly_chart(figstyle(fig),width="stretch")
            st.dataframe(fact.sort_values("Score").round(3),width="stretch",hide_index=True)
            st.download_button("Descargar comparación multiobjetivo",csv(fact),"escenarios_factibles.csv",mime="text/csv")
            st.caption("La reserva empírica se estima usando muestras de planificación; se verifica adicionalmente con una muestra independiente. El riesgo real no se garantiza solo por Monte Carlo.")
        with st.expander("Estado de todas las composiciones (incluidas las no resueltas)"):
            st.dataframe(resultado["esc"].round(3),hide_index=True,width="stretch")
            st.download_button("Descargar estados de escenarios",csv(resultado["esc"]),"escenarios_todos.csv",mime="text/csv")

with tab4:
    st.subheader("Ubicaciones y rutas")
    markers=[{"id":str(x.ID_CentroSalud),"lat":float(x.latitud),"lng":float(x.longitud),"depot":False,"desc":f"{x.ID_CentroSalud} | {peso[i]:.1f} kg en el bloque"} for i,x in centros.iterrows()]
    markers+=[{"id":str(x.ID_Deposito),"lat":float(x.latitud),"lng":float(x.longitud),"depot":True,"desc":f"{x.ID_Deposito} | disponibles: {x.NumCamiones}"} for _,x in depositos.iterrows()]
    maproutes=[];sid=None
    if resultado and resultado["sols"]:
        fact=resultado["fact"].copy()
        wt=st.session_state.get("peso_obj",.5)  # La recomendación se recalcula desde el control anterior.
        try:wt=peso_c
        except NameError:pass
        fact["Score"]=wt*fact.Costo_norm+(1-wt)*fact.Ociosidad_norm
        bestid=fact.sort_values(["Score","Costo_total","Utilizacion"],ascending=[True,True,False]).iloc[0].ID
        options=["Recomendado"]+fact.sort_values("Score").ID.tolist()
        eleccion=st.selectbox("Composición a visualizar (2 t – 3 t – 3,6 t)",options)
        sid=bestid if eleccion=="Recomendado" else eleccion
        rutas=resultado["sols"][sid]
        detalle=detalle_rutas(rutas,centros,depositos,resultado["val"])
        st.dataframe(detalle.round(3),hide_index=True,width="stretch")
        st.download_button("Descargar rutas seleccionadas",csv(detalle),"rutas_seleccionadas.csv",mime="text/csv")
        st.caption("Prob_exceso_MC_validacion: fracción de muestras independientes que superan la capacidad, no probabilidad garantizada. Km_modelo depende de la matriz utilizada.")
        paths=[coords[[n+r.deposito,*r.centros,n+r.deposito]].tolist() for r in rutas]
        if st.button("Obtener trazados viales Google del escenario",disabled=not bool(api_route),help="Consulta facturable por ruta, conserva el orden optimizado."):
            try:
                with st.spinner("Consultando Google Routes API…"):
                    data=[ruta_google(p,api_route) for p in paths]
                st.session_state["trazados"]=(firma,sid,data)
            except Exception as e:st.error(str(e))
        tr=st.session_state.get("trazados")
        real=bool(tr and tr[:2]==(firma,sid))
        if real:
            vals=tr[2]
            st.dataframe(pd.DataFrame({"Ruta":np.arange(1,len(vals)+1),"Km Google":[z[1] for z in vals],"Horas conducción Google":[z[2] for z in vals]}).round(2),hide_index=True)
            st.caption("El trazado vial no modifica la solución ni el costo ya calculado. Para optimizar con distancias viales, seleccione la matriz Google antes de resolver.")
        for j,p in enumerate(paths):
            maproutes.append({"points":tr[2][j][0] if real else p,"real":real,"color":COLORS[j%len(COLORS)],"nombre":f"Ruta {j+1}"})
        with st.expander("Comparación complementaria con VRPy (opcional)"):
            st.caption("Fija los centros y la composición de cada depósito que entregó el MILP; compara costo de rutas con VRPy sobre demanda realizada, redondeada hacia arriba. No vuelve a optimizar asignación entre depósitos ni reserva probabilística. Si VRPy mixto no resuelve, se intenta por depósito y tipo; la tabla identifica el modo.")
            if st.button("Comparar con VRPy"):
                try:
                    from vrpy_opcional import comparar_vrpy
                    with st.spinner("Ejecutando VRPy por depósito…"):
                        out=comparar_vrpy(rutas,peso,resultado["km"],resultado["hrs"],K,ckm,minutos/60,horas_max)
                    st.session_state["vrpy_result"]=(firma,sid,out)
                except Exception as e:
                    st.error("VRPy no produjo una comparación válida. Revise requirements-vrpy.txt. "+str(e))
            vr=st.session_state.get("vrpy_result")
            if vr and vr[:2]==(firma,sid):
                st.dataframe(pd.DataFrame(vr[2]),width="stretch")
                st.write(f"Costo rutas VRPy: S/ {sum(x['Costo_S'] for x in vr[2]):,.2f}")
    if api_map:
        components.html(html_google(api_map,markers,maproutes),height=610,scrolling=False)
        if maproutes and not all(r["real"] for r in maproutes):st.warning("Google Maps muestra líneas discontinuas entre paradas; no son carreteras. Use el botón de trazados viales para dibujar carreteras reales.")
    else:
        st.info("Introduzca su clave Maps JavaScript API para mostrar Google Maps. Mientras tanto se muestra un plano de coordenadas sin cartografía externa.")
        fig=go.Figure()
        for r in maproutes:
            pts=np.asarray(r["points"]);fig.add_scatter(x=pts[:,1],y=pts[:,0],mode="lines",name=r["nombre"],line=dict(color=r["color"],dash="solid" if r["real"] else "dash"))
        for dep in [False,True]:
            ms=[p for p in markers if p["depot"]==dep]
            fig.add_scatter(x=[p["lng"] for p in ms],y=[p["lat"] for p in ms],text=[p["id"] for p in ms],mode="markers+text",textposition="top center",name="Depósitos" if dep else "Centros",marker=dict(size=12,color="#26364a" if dep else "#007b83",symbol="square" if dep else "circle"))
        fig.update_layout(xaxis_title="Longitud",yaxis_title="Latitud",height=540);fig.update_yaxes(scaleanchor="x",scaleratio=1)
        st.plotly_chart(figstyle(fig),width="stretch")
    if maproutes:
        st.markdown(" · ".join(f"{r['nombre']}" for r in maproutes))
    st.caption("El mapa representa ubicaciones de entrada. Los CSV originales son ejemplos y no certifican la existencia o autorización de establecimientos/depositos. Google DRIVE representa tránsito general, no restricciones específicas de transporte peligroso.")

st.divider()
st.caption("Modelo de investigación a partir del manuscrito adjunto: Multi-objective optimization of medical waste collection considering economic collection quantity, vehicle capacity utilization and sanitary storage constraints. Los intervalos entre visitas son una aproximación por días; la operación debe verificar horarios individuales, antigüedad real de residuos, autorización y capacidad efectiva.")
