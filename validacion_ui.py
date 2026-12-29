"""Interfaz de la etapa previa. Los parámetros solo se transfieren mediante selección expresa."""
import hashlib
import io
import json
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from scipy.stats import poisson
import streamlit as st
from validacion import DAILY, BAGS, leer_historico, preparar, validar, demo

def _csv(df):
    return df.to_csv(index=False).encode("utf-8-sig")

def _excel(diario,bolsas):
    buff=io.BytesIO()
    with pd.ExcelWriter(buff,engine="openpyxl") as wr:
        diario.to_excel(wr,index=False,sheet_name="Historico_diario")
        bolsas.to_excel(wr,index=False,sheet_name="Pesos_bolsas")
    return buff.getvalue()

def etapa_validacion(centros):
    ids=centros.ID_CentroSalud.astype(str).tolist()
    with st.expander("0 · Validación estadística de la demanda",expanded=True):
        st.markdown("**Antes de simular y optimizar:** compruebe si la frecuencia diaria y el peso son compatibles con Poisson compuesto con marcas Gamma positivas.")
        fuente=st.radio("Origen de la demanda histórica",["Sin histórico (simulación parametrizada)","Demostración sintética de 180 días","Archivo histórico observado"],key="valid_fuente",horizontal=True)
        st.caption("Unidad de observación: centro × día calendario. Defina una bolsa cerrada y pesada como evento y mantenga el mismo tipo de residuo, protocolo de pesaje y exposición. Los datos faltantes no son días con cero generación.")
        with st.expander("Formato y plantillas de medición"):
            st.code("Fecha,ID_CentroSalud,NumeroBolsas,Peso_kg\nAAAA-MM-DD,"+ids[0]+",<entero>,<kg>",language="text")
            st.write("Una fila para cada centro y cada día; cero bolsas y cero kg si realmente no hubo generación. No registre como generación el peso retirado por el camión. En Excel, primera hoja del archivo correspondiente.")
            dtemp=pd.DataFrame({"Fecha":["AAAA-MM-DD"]*len(ids),"ID_CentroSalud":ids,"NumeroBolsas":[None]*len(ids),"Peso_kg":[None]*len(ids)})
            btemp=pd.DataFrame(columns=BAGS)
            st.download_button("Plantilla diaria CSV",_csv(dtemp),"plantilla_historico_diario.csv",mime="text/csv",key="val_tpl")
            st.download_button("Plantilla pesos individuales CSV",_csv(btemp),"plantilla_pesos_bolsas.csv",mime="text/csv",key="val_btpl")
            st.download_button("Plantillas Excel (dos hojas)",_excel(dtemp,btemp),"plantillas_validacion.xlsx",mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",key="val_xtpl")
            st.caption("Si usa la plantilla Excel, guarde cada hoja como un archivo separado (primera hoja) para cargar ambas. Solo los totales en kg, sin conteos, no permiten esta descomposición de la demanda.")
        if fuente.startswith("Sin"):
            st.info("Se mantiene el escenario anterior. El modelo es un supuesto paramétrico, no validado con observaciones.")
            return None
        b=None
        if fuente.startswith("Demostración"):
            st.warning("Datos generados por el propio modelo Poisson-Gamma; sirven para probar el procedimiento, no para demostrar la distribución de un hospital real.")
            d=demo(ids)
            st.download_button("Descargar histórico sintético",_csv(d),"historico_sintetico_180_dias.csv",mime="text/csv",key="val_demo_csv")
            firma_arch=hashlib.sha256(_csv(d)).hexdigest()
        else:
            f=st.file_uploader("Histórico diario observado (CSV/XLSX)",type=["csv","xlsx"],key="val_diario")
            fb=st.file_uploader("Pesos por bolsa (CSV/XLSX, opcional)",type=["csv","xlsx"],key="val_bolsas")
            tol=st.number_input("Tolerancia de conciliación (kg por centro/día)",min_value=.001,max_value=5.,value=.01,step=.01,format="%.3f",key="val_tol")
            if f is None:
                st.info("Cargue el histórico con fechas, centros, número de bolsas y peso total en kg.")
                return None
            try:
                firma_arch=hashlib.sha256(f.getvalue()+(fb.getvalue() if fb else b"")+str(tol).encode()).hexdigest()
                f.seek(0);d=leer_historico(f,DAILY)
                if fb:
                    fb.seek(0);b=leer_historico(fb,BAGS)
            except Exception as e:
                st.error("Error de lectura: "+str(e));return None
        try:
            fechas,c,w,b=preparar(d,ids,b,tolerancia=tol if fuente.startswith("Archivo") else .01)
        except Exception as e:
            st.error("Validación de integridad: "+str(e));return None
        a1,a2,a3=st.columns(3)
        a1.metric("Días observados",len(fechas));a2.metric("Registros centro-día",c.size);a3.metric("Media de la red (kg/día)",f"{w.sum(1).mean():,.2f}")
        st.caption(f"Intervalo: {fechas[0].date()} a {fechas[-1].date()}. Se recomienda 90–180 días representativos, sin asumir que una duración fija garantiza potencia. Siete días permiten descripción, no una conclusión robusta.")
        st.dataframe(pd.DataFrame({"Centro":ids,"Media bolsas/día":c.mean(0),"Media kg/día":w.mean(0),"Desv. kg/día":w.std(0)}).round(3),hide_index=True,width="stretch")
        v1,v2,v3,v4=st.columns(4)
        fr=v1.slider("Fracción de entrenamiento",.5,.9,.7,.05,key="val_fr")
        alpha=v2.selectbox("Significancia α", [.05,.01,.10],key="val_alpha")
        B=v3.selectbox("Réplicas bootstrap",[99,199,399,999],index=1,key="val_B")
        nivel=v4.selectbox("Intervalo predictivo",[.95,.90,.99],key="val_nivel")
        firma=hashlib.sha256(json.dumps([firma_arch,ids,fuente,fr,alpha,B,nivel]).encode()).hexdigest()
        if st.button("Ejecutar validación estadística",type="primary",key="validar_demanda"):
            st.session_state.pop("valid_result",None)
            try:
                with st.spinner("Ajustando parámetros y recalibrando las pruebas por bootstrap paramétrico…"):
                    r=validar(fechas,c,w,ids,b,fr,B,alpha,nivel=nivel)
                st.session_state["valid_result"]=(firma,r)
            except Exception as e:
                st.error("No se pudo validar: "+str(e))
        guardado=st.session_state.get("valid_result")
        if not guardado or guardado[0]!=firma:
            st.info("Pulse Ejecutar validación. Los cambios de datos o configuración invalidan los resultados anteriores.")
            return None
        r=guardado[1]
        if r["habilitado"]:
            st.success("No se detectaron rechazos en las pruebas principales ni alertas de las reglas operativas. Compatibilidad provisional; no equivale a demostrar el modelo.")
        else:
            st.warning("Diagnóstico con alertas. No se recomienda tratar el modelo como validado.")
            for aviso in r["alertas"]:st.write("• "+aviso)
        st.caption(f"Entrenamiento: {r['nt']} días (hasta {fechas[r['nt']-1].date()}); prueba: {r['nv']} días (desde {fechas[r['nt']].date()}). Bootstrap válido: {r['bootstrap_ok']}/{r['B']}. Resolución mínima del p-valor: 1/(B válido + 1).")
        if len(r["pruebas"])/(r["bootstrap_ok"]+1)>alpha:
            st.warning("La resolución del bootstrap y la corrección múltiple limitan la posibilidad de detectar rechazos a esta significancia; aumente las réplicas.")
        a,th=r["forma"],r["escala"]
        m1,m2,m3=st.columns(3)
        m1.metric("Forma Gamma α",f"{a:.4f}")
        m2.metric("Escala Gamma θ (kg)",f"{th:.4f}")
        m3.metric("Peso medio por bolsa (kg)",f"{a*th:.4f}")
        st.latex(r"\hat\lambda_i=\overline{N}_i,\quad D_{it}\mid N_{it}=n\sim\mathrm{Gamma}(n\alpha,\theta),\quad E[D_i]=\lambda_i\alpha\theta,\quad Var[D_i]=\lambda_i\alpha(\alpha+1)\theta^2")
        st.markdown("#### Contrastes de distribución (entrenamiento)")
        st.dataframe(r["pruebas"].round(4),hide_index=True,width="stretch")
        st.caption("H₀: cada distribución especificada es compatible con el modelo ajustado. KS por centro (máximo sobre centros), PIT aleatorizado para la masa en cero, bootstrap con reajuste y corrección Holm entre contrastes. p ajustado menor que α: rechazo. No rechazo no demuestra independencia ni que el modelo sea verdadero.")
        if r["individual"] is None:
            st.info("Sin pesos individuales: el ajuste usa la suma Gamma condicional al conteo. No comprueba directamente la distribución ni independencia entre pesos de bolsas individuales.")
        else:
            ind=r["individual"]
            st.caption(f"Pesos individuales de entrenamiento analizados: {ind['n']} (máximo 5 000, submuestra reproducible). Ajuste individual α={ind['forma']:.4g}, θ={ind['escala']:.4g}. Diagnóstico adicional; calibración logística usa el ajuste condicional del panel.")
        st.markdown("#### Diagnósticos por centro y evaluación fuera de muestra")
        cols=["Centro","Lambda_bolsas_dia","Dispersion_var_media","Kg_por_bolsa_train","Media_modelo_kg","p_Ljung_conteo_Holm","p_Ljung_peso_Holm","p_Spearman_N_PIT_Holm","Media_kg_prueba","MAE_kg","RMSE_kg","MAE_base_media_train_kg","Cobertura_kg_pct","Cobertura_conteos_pct"]
        st.dataframe(r["por_centro"][cols].round(3),hide_index=True,width="stretch")
        st.caption(f"Dispersión cercana a 1 es orientativa. Ljung–Box aproximado (hasta 7 retardos, ajuste Holm) detecta autocorrelación, no toda dependencia; Spearman N–PIT es un diagnóstico aproximado de asociación frecuencia–peso. NaN significa no evaluable. Cobertura esperada ≈ {nivel:.0%}, no exacta (conteos discretos); MAE de referencia: media de kg de entrenamiento. Revise especialmente tendencias, calendario y diferencias de pesos entre centros. No se reajusta con prueba.")
        sel=st.selectbox("Centro para diagnóstico",ids,key="val_centro")
        i=ids.index(sel);pc=r["por_centro"].iloc[i];nt=r["nt"]
        fig=go.Figure()
        fig.add_scatter(x=fechas[:nt],y=w[:nt,i],name="Entrenamiento observado",line=dict(color="#8094a5"))
        fig.add_scatter(x=fechas[nt:],y=np.full(r["nv"],pc.Limite_superior_kg),line=dict(width=0),showlegend=False)
        fig.add_scatter(x=fechas[nt:],y=np.full(r["nv"],pc.Limite_inferior_kg),fill="tonexty",fillcolor="rgba(0,132,125,.15)",name=f"Intervalo predictivo {nivel:.0%}",line=dict(width=0))
        fig.add_scatter(x=fechas[nt:],y=w[nt:,i],name="Prueba observada",line=dict(color="#da913c"))
        fig.add_scatter(x=fechas,y=np.full(len(fechas),pc.Media_modelo_kg),name="Media ajustada",line=dict(color="#00847d",dash="dash"))
        fig.update_layout(template="plotly_white",title="Validación temporal · "+sel,yaxis_title="kg/día",height=360)
        st.plotly_chart(fig,width="stretch",key="val_serie")
        l,rcol=st.columns(2)
        fig=go.Figure()
        fig.add_histogram(x=r["draws"][:,i],histnorm="probability density",name="Poisson-Gamma simulado",opacity=.6,nbinsx=30)
        fig.add_histogram(x=w[nt:,i],histnorm="probability density",name="Prueba observada",opacity=.7,nbinsx=20)
        fig.update_layout(barmode="overlay",title="Peso diario: prueba vs modelo",xaxis_title="kg",yaxis_title="Densidad",template="plotly_white",height=350)
        l.plotly_chart(fig,width="stretch",key="val_hist")
        # PIT uniforme esperado si el modelo es adecuado; no usa prueba para ajuste.
        uu=np.sort(r["u"][:,i]); pp=(np.arange(len(uu))+.5)/len(uu)
        fig=go.Figure()
        fig.add_scatter(x=pp,y=uu,mode="markers",name="PIT compuesto")
        fig.add_scatter(x=[0,1],y=[0,1],mode="lines",name="Uniforme",line=dict(dash="dash",color="gray"))
        fig.update_layout(title="Q–Q del PIT (entrenamiento)",xaxis_title="Cuantil uniforme",yaxis_title="PIT observado",template="plotly_white",height=350)
        rcol.plotly_chart(fig,width="stretch",key="val_qq")
        # Distribución de frecuencias en entrenamiento y ajuste Poisson.
        obs_n=c[:nt,i]
        lo=int(min(obs_n.min(),poisson.ppf(.001,r["lam"][i])))
        hi=int(max(obs_n.max(),poisson.ppf(.999,r["lam"][i])))
        if hi-lo<=500:
            xx=np.arange(lo,hi+1)
            freq=np.array([(obs_n==v).mean() for v in xx])
            ff=go.Figure()
            ff.add_bar(x=xx,y=freq,name="Frecuencia observada (train)")
            ff.add_scatter(x=xx,y=poisson.pmf(xx,r["lam"][i]),mode="lines+markers",name="Poisson ajustada")
            ff.update_layout(template="plotly_white",title="Distribución de conteos por día",xaxis_title="Número de bolsas",yaxis_title="Probabilidad",height=330)
            st.plotly_chart(ff,width="stretch",key="val_conteo")
        if len(ids)>1:
            with st.expander("Dependencia entre centros (exploratoria)"):
                corr=pd.DataFrame(w[:nt],columns=ids).corr(method="spearman")
                st.dataframe(corr.round(3),width="stretch")
                st.caption("Correlaciones de Spearman de pesos diarios, sin contraste formal. El generador presupone independencia entre centros; correlaciones relevantes pueden cambiar el riesgo agregado de la flota.")
        st.download_button("Descargar pruebas (CSV)",_csv(r["pruebas"]),"pruebas_validacion.csv",mime="text/csv",key="val_test_csv")
        st.download_button("Descargar diagnóstico y parámetros por centro (CSV)",_csv(r["por_centro"].assign(Forma_Gamma=a,Escala_Gamma=th,Origen=fuente,Inicio=fechas[0].date(),Corte=fechas[nt].date(),Fin=fechas[-1].date())),"parametros_validacion.csv",mime="text/csv",key="val_params_csv")
        st.markdown("#### Transferir a optimización")
        st.caption("Se usarán λ por centro y Gamma común ajustadas solo con entrenamiento. Se desactivan el reescalado, los pesos manuales, la tendencia y la variación semanal de la barra lateral; la demanda simulada será estacionaria. Los costos, restricciones y capacidades permanecen editables.")
        # Incluye firma en la clave para invalidar confirmaciones previas al cambiar archivos.
        uso=st.checkbox("Usar parámetros ajustados en el punto óptimo y ruteo"+(" (solo sensibilidad exploratoria; diagnóstico con alertas)" if not r["habilitado"] else ""),key="val_usar_"+firma,disabled=False)
        if uso:
            origen=fuente + (" · con alertas (exploratorio)" if not r["habilitado"] else " · compatibilidad provisional")
            return r["lam"],a,th,origen,firma
        st.info("Se conserva la simulación manual hasta activar la transferencia.")
        return None
