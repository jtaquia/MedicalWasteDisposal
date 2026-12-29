# Optimización logística de residuos médicos
Aplicación Streamlit de investigación para generación estocástica Poisson compuesta, cantidad económica de recolección y optimización multiobjetivo de flota heterogénea. Basada en el manuscrito suministrado "Multi-objective optimization of medical waste collection considering economic collection quantity, vehicle capacity utilization and sanitary storage constraints" y sus CSV de ejemplo. Sin inferencia bayesiana.

**Versión 2:** se incorpora la etapa 0 de validación estadística y calibración frecuentista; se preserva el modo de simulación anterior.

## Instalación en Anaconda Prompt (Windows)
1. Descomprimir el ZIP. Abra **Anaconda Prompt** y navegue a la carpeta que contiene app.py.
```bat
conda create -n residuos_medicos python=3.11 -y
conda activate residuos_medicos
cd /d "C:\ruta\residuos_streamlit"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m streamlit run app.py
```
2. Abra el enlace localhost que muestra Streamlit (por defecto http://localhost:8501).
3. Opcional: para comparar escenarios con VRPy, instale `python -m pip install -r requirements-vrpy.txt`. La optimización principal NO depende de VRPy/cspy. Si falla la instalación opcional, siga usando SciPy. En el entorno Linux de prueba se ejecutaron VRPy 0.5.1 y cspy 1.0.4 con PuLP 3.3.2; no se usó Python 3.13. En Windows, si cspy no dispone de wheel compatible, pruebe en un entorno separado y mantenga el núcleo SciPy.
4. Pruebas: `python -m unittest -v test_modelo test_validacion`. Ejecute también `python test_interfaz_validacion.py` para probar el nuevo flujo. La prueba VRPy se omite si la librería no está instalada. `python test_interfaz.py` comprueba inicio y optimización con archivos de ejemplo (sin llamada externa).

## Archivos de entrada
CSV UTF-8 (coma o punto y coma; coordenadas y kg en formato numérico) o Excel .xlsx (primera hoja).
Se adjuntan los CSV originales, sin modificaciones. La aplicación los usa si no se carga un archivo.

Centros:
```csv
ID_CentroSalud,latitud,longitud,PesoDesperdicio
C1,-12.055,-77.045,180
```
Depósitos:
```csv
ID_Deposito,latitud,longitud,NumCamiones
D1,-12.072,-77.050,4
```
* No se requieren direcciones ni geocodificación si ya se tienen latitud/longitud.
* Los CSV no especifican el periodo de PesoDesperdicio. El supuesto editable por defecto es que son kg por día. Los seis centros suman 1.100 kg/día. Cambie el periodo de referencia, o reescale a 300 kg/día para reproducir el ejemplo teórico del artículo (manteniendo sus proporciones).
* NumCamiones es el total disponible por depósito, sin desglose por capacidad. Se presupone que cada depósito puede disponer de cualquiera de los tres tipos hasta ese límite. Si su flota real tiene inventario por tipo, amplíe la restricción correspondiente antes de uso operativo.
* Los ID deben ser únicos en cada archivo. Los depósitos son origen y retorno de los viajes; no se modelan centros de tratamiento separados ni la capacidad de descarga.
* No se admiten cargas negativas, coordenadas inválidas ni depósitos con número fraccionario de camiones. Máximo de la interfaz: 100 centros y 15 depósitos.

## Google Maps (opcional; clave ingresada en la interfaz)
1. En Google Cloud Console cree o seleccione un proyecto, habilite facturación y habilite **Maps JavaScript API**.
2. Cree una clave de navegador restringida a Maps JavaScript API y a su origen web permitido (para prueba local, localhost:8501 o el origen que Google reporte). Ingrésela en la barra lateral, campo "Clave Maps JavaScript API (mapa)". El mapa muestra centros, depósitos y rutas del escenario.
3. Para trazados viales y/o una matriz vial de distancias habilite **Routes API**. Cree una segunda clave restringida a Routes API y a la IP del servidor donde corre Streamlit (según su despliegue). Ingrésela en "Clave Routes API (matriz y trazados viales)".
4. Por defecto se usa Haversine multiplicada por un factor vial (estimación, no calles). Si elige Google Routes API y pulsa Optimizar, se consulta la matriz dirigida en bloques de 10 x 10. El número aproximado de elementos facturados es (centros + depósitos)^2. Una respuesta incompleta produce un error explícito, no una sustitución silenciosa.
5. Seleccione una composición en la pestaña Mapa y pulse "Obtener trazados viales Google del escenario". Se consulta computeRoutes manteniendo la secuencia optimizada y se dibujan las polilíneas. Si optimizó con Haversine, obtener estos trazados NO vuelve a calcular los costos ni cambia la solución.
6. Sin clave de navegador hay un plano local de coordenadas. Con clave de navegador pero sin trazados reales se dibujan líneas discontinuas (no representan calles). Utilice ambas claves para visualizar calles y optimizar con distancias viales.
7. Las claves no están escritas en archivos, ni se incluyen en CSV ni resultados exportados. Permanecen en memoria de la sesión; la clave del navegador se ve necesariamente en las solicitudes del navegador a Google. Proteja por API y origen, no comparta una clave sin restricciones y configure cuotas/presupuestos. Las llamadas de Google pueden generar cargos. Las ubicaciones y coordenadas se envían a Google cuando se utiliza el servicio.
Documentación:
- https://developers.google.com/maps/documentation/javascript/get-api-key
- https://developers.google.com/maps/documentation/routes/compute_route_matrix
- https://developers.google.com/maps/documentation/routes/reference/rest/v2/TopLevel/computeRoutes

## Secuencia de trabajo
1. Cargue centros y depósitos. Configure horizonte (180 días), periodo de referencia, peso por bolsa, semilla y opcionalmente variación semanal/tendencia.
**Etapa 0.** Antes de las pestañas, abra Validación estadística de la demanda. Cargue un histórico observado o elija la demo (sintética). Ejecute los contrastes; elija transferir explícitamente los parámetros si corresponde. Si no se hace, se mantiene el modo manual.
2. En Datos y demanda examine la serie, los histogramas y descargue la simulación.
3. En Punto óptimo de recogida examine la curva económica, el mínimo teórico y el factible. La sensibilidad estocástica evalúa un umbral de recojo en la trayectoria sintética, con cierre del lote al llegar a Q o al máximo de días.
4. Seleccione intervalo de 1 o 2 días y día inicial de la acumulación. Habilite 3 días únicamente como supuesto excepcional debidamente sustentado. Defina máximo de 1–5 camiones, duración, servicio y costos. El intervalo de visita es una discretización; no certifica edad real de cada residuo.
5. En Optimización multiobjetivo pulse Optimizar. Se enumeran composiciones exactas de vehículos activos de 2.000, 3.000, 3.600 kg (hasta 55 para cinco camiones); todos los centros se visitan una vez por ciclo, sin dividir la cantidad de un centro, máximo un viaje por camión. Se respetan disponibilidades por depósito y capacidad nominal. Si carga/tiempo impiden atender todas las sedes, se informa sin solución.
6. Ajuste el peso costo/utilización. Se calcula la frontera no dominada de soluciones encontradas y el score de costo y ociosidad normalizados. No se necesita volver a resolver para cambiar el peso.
7. Seleccione la composición en Mapa y rutas, examine secuencia, peso, reserva, costo, km, horas y riesgo estimado. Descargue resultados. Opcionalmente compare VRPy por depósito; si VRPy mixto falla, se intenta por depósito y tipo, y se informa el modo. VRPy no impone la reserva de planificación y no sustituye el MILP.

## Formulación
Generación: N_it ~ Poisson(lambda_it); X ~ Gamma(forma=(media/desv)^2, escala=desv^2/media). D_it=sum(X). Se simula la suma exactamente mediante Gamma(N*forma, escala); N=0 da kg=0. Eventos y centros independientes bajo parámetros dados; en modo manual no se ajusta a datos históricos; en modo calibrado se estima una tasa constante independiente por centro y Gamma común. La tasa base manual se deriva de PesoDesperdicio/periodo/media_bolsa. Los resultados son **sintéticos**, aunque los algoritmos se ejecutan realmente.

Cantidad económica determinística de referencia, desde el artículo adjunto:
CT(Q)=K*mu*H/Q + h*H*Q/2 + v*mu*H
Q*=sqrt(2*K*mu/h); Qfact=min(Q*, capacidad, mu*Tmax). h: S/ por kg/día; K: S/ por viaje; v: S/ por kg; H: días; mu: kg/día. La minimización numérica con SciPy verifica el mínimo continuo, evaluando la frontera. Esta curva considera un flujo agregado y no incorpora distancia ni errores de pronóstico; no debe confundirse con ruteo.
La sensibilidad de umbral tiene una revisión diaria, retiros completos al cierre y ceil(peso/capacidad) viajes agregados enteros; puede requerir más vehículos que la flota y dividir el peso idealmente. Se utiliza solo como evaluación de umbrales, no plan operativo ni certificación de mínimo global.

Ruteo y multiobjetivo: para cada conjunto de rutas candidatas (depósito→centros→mismo depósito), costo K + c_km*distancia. Selección de rutas por set partitioning MILP con SciPy/HiGHS, cobertura exactamente una vez, conteos por depósito, conteos por capacidad. Las cargas realizadas no superan capacidad. Si reserva activada, también se exige que el percentil empírico de cargas de la ruta (Monte Carlo de planificación) no exceda capacidad. El riesgo estimado se revisa con otra muestra independiente. No se autoriza ninguna sobrecarga real; ante contingencia debe replanificarse.
Para cada composición de flota, el costo variable por kg y almacenamiento del bloque son comunes a las rutas; h usa generación a mitad del día y retiro al final del bloque. Utilización = carga total / suma de capacidades activas. Dada la composición, carga y capacidad son fijas; minimizar costo dentro de ella es suficiente para evaluar ambos objetivos. Costo proyectado del horizonte = costo del bloque / intervalo * horizonte; NO un ruteo multiperiodo de 180 días.
Hasta 9 centros se generan todos los subconjuntos y su recorrido de mínima distancia en cada depósito por Held–Karp; una restricción de duración puede excluir un subconjunto cuyo otro orden sea factible. Desde 10 se trabaja con rutas candidatas de barrido/vecinos, por lo que no hay garantía global. Una solución es óptima del pool dentro de tolerancia MILP (0,1% del gap) o factible al límite de tiempo. La frontera se refiere a las soluciones encontradas. Se mantiene bloque fijo, no se simulan enrutamientos operativos de todo el horizonte.
Google DRIVE no garantiza vialidad para transporte de residuos peligrosos; verifique vías autorizadas. No se incluyen horarios específicos de los establecimientos ni pausas del conductor, restricciones de volumen/embalaje, tratamiento final, inventario por tipo en cada depósito o matriz temporal dependiente de tráfico. No se certifica cumplimiento legal ni aptitud sanitaria.

## Verificación realizada (versión original, modo manual)
- Se usaron seis centros y dos depósitos de los adjuntos. Supuesto: pesos por día, semilla 42, 180 días, bolsa media 3 kg y desviación 1 kg, sin estacionalidad/tendencia, intervalo 2 días, distancia Haversine × 1,25, velocidad 30 km/h, servicio 15 minutos, duración máxima 8 horas, 1.000 muestras de reserva y 2.000 muestras de verificación.
- 55 composiciones evaluadas, 54 factibles en el pool (un solo camión de 2 t no pudo atender los 2.359,269 kg realizados). Composición recomendada por peso 0,5/0,5: un camión de 3 t, utilización 78,6423%, recorrido 26,4663 km estimados, costo rutas S/ 272,64 y costo total del bloque S/ 1.800,34. Las cifras corresponden a la ejecución, no a datos operativos.
- Pruebas unitarias: CSV y XLSX, datos inválidos, media/varianza Poisson-Gamma, EOQ, cobertura/capacidad y disponibilidad, sin solución, política agregada y llamadas Google simuladas, comparación VRPy. Ver test_resultado.txt.
- AppTest de Streamlit: inició y ejecutó el caso de ejemplo sin excepciones de Python. Google Maps/Routes se ha implementado según documentación oficial y probado con respuestas simuladas; NO se hizo una llamada real sin clave ni se verificaron las restricciones/facturación de una cuenta Google.
- Python 3.12.16 Linux; versiones comprobadas: Streamlit 1.69.0, NumPy 2.3.5, pandas 2.2.3, SciPy 1.17.0, Plotly 7.2.0, openpyxl 3.1.5, requests 2.34.2. Windows no fue ejecutado en este entorno.


## Nueva etapa 0: validación estadística y calibración de la demanda

### Datos requeridos
- Histórico diario CSV o XLSX: Fecha (AAAA-MM-DD), ID_CentroSalud, NumeroBolsas, Peso_kg. Registre generación, no cantidad recogida. Una fila por centro por cada día calendario, incluidos los ceros efectivamente observados. No sustituya datos faltantes por ceros. Los IDs deben coincidir con todos los centros de entrada.
- Pesos individuales opcionales CSV/XLSX: Fecha, ID_CentroSalud, ID_Bolsa, Peso_kg. Cada bolsa es un evento. Deben conciliarse todos los conteos y pesos por fecha y centro con el panel diario (tolerancia ajustable). Use el mismo alcance de residuos, pesaje y definición de evento en todos los días. La hoja de un XLSX cargado debe ser la primera.
- Plantillas descargables en la interfaz o carpeta data. El archivo historico_sintetico_180_dias.csv no es un registro real; fue generado con Poisson-Gamma, λ de 12 a 24 bolsas/día según centro, Gamma(forma=9, escala=1/3 kg). No extrapolar al hospital HAB. No se puede verificar la distribución real a partir del promedio de siete días del artículo.
- Si solo se dispone del peso diario, sin conteos, la aplicación solicita los conteos: no identifica por separado frecuencia y distribución de pesos con esta estrategia. Se muestran resúmenes de históricos válidos antes de ejecutar pruebas. Recomendación: 90–180 días representativos. Regla operativa de advertencia: menos de 30 días, 20 de entrenamiento o 7 de prueba; no es un cálculo de potencia.

### Método
1. Partición cronológica por fechas (70/30 por defecto), misma fecha de corte en todos los centros. No se usa prueba para estimar parámetros.
2. Frecuencia: N_it ~ Poisson(λ_i), λ_i = media del conteo en entrenamiento. Se usa tasa homogénea, sin tendencia ni estacionalidad al transferir.
3. Marcas: X_ij ~ Gamma(α,θ) con parámetros comunes. Condicional a N=n>0, D_it ~ Gamma(n·α,θ). Se maximiza la verosimilitud condicional con SciPy; para cada α, θ = suma de pesos / (α·suma de conteos). El ajuste conjunto usa los totales diarios y sus conteos. Si se facilitan bolsas individuales, se compara adicionalmente un ajuste Gamma individual; el ajuste operativo de marcas sigue siendo el condicional del panel.
4. Contrastes principales: KS discreto para la frecuencia; KS de PIT uniforme para el peso condicionado al conteo; KS de PIT uniforme para distribución compuesta diaria. Para la última se calcula la CDF por mezcla de Poisson y Gamma, incluida la masa P(D=0)=exp(-λ) y PIT aleatorizado en cero. Se toma el máximo estadístico de los centros por familia. Se simula bajo el modelo estimado, se reestima en cada réplica y se calcula p=(1+excedencias)/(1+réplicas válidas). Con marcas individuales, KS de Gamma con reajuste en cada réplica (máximo 5 000 bolsas de entrenamiento, muestreo aleatorio reproducible). Corrección Holm entre pruebas principales. No se aplica el p-valor KS clásico tras ajustar parámetros.
5. Temporalidad: Ljung–Box aproximado para conteo y peso por centro (hasta 7 retardos), ajuste Holm; Spearman aproximado entre N y PIT condicional, ajuste Holm por centros; correlación entre centros exploratoria. Estos diagnósticos no demuestran independencia. Si hay tendencias o diferencias importantes entre centros/tipos de residuos, se debe revisar Poisson homogénea, usar tasas por día/estación o modelos alternativos (p.ej. binomial negativa para sobredispersión), antes de calibrar operativamente. No se ajustan esas alternativas automáticamente.
6. Prueba cronológica: 20 000 muestras Monte Carlo independientes de pronóstico por centro, intervalo predictivo configurable, cobertura de pesos/conteos, MAE, RMSE y MAE de media histórica como referencia. La cobertura puede diferir del nivel nominal, especialmente con pocas fechas y conteos discretos; no es una prueba formal ni un criterio automático de selección. No incorpora incertidumbre de estimación de parámetros.
7. Interpretación: un rechazo sugiere revisar el supuesto; no rechazo no demuestra Poisson compuesto. La interfaz marca alertas por muestra insuficiente, rechazos o inestabilidad, permite una transferencia explícita para sensibilidad exploratoria (etiquetada), y mantiene modo manual si no se selecciona.
8. Transferencia: las λ_i y α,θ ajustadas determinan E[D_i]=λ_i αθ, Var[D_i]=λ_i α(α+1)θ². Se recalculan todas las curvas Q*, escenarios de demanda, reserva y ruteo; se desactivan al calcular los valores manuales de demanda, reescalado, estacionalidad y tendencia. Las series futuras siguen siendo simulaciones. El ajuste no cambia las restricciones de flota de 2/3/3,6 t, 1–5 camiones, ni los demás parámetros de costos y almacenamiento.

### Verificación de la versión 2
Consulte test_resultado_v2.txt y resultado_interfaz_v2.txt. Los resultados en resultados_validacion_demo son de una ejecución reproducible del histórico sintético de 180 días, no del HAB ni de otros establecimientos reales. Las pruebas de validación no equivalen a certificar un modelo real ni su cumplimiento sanitario. No se llamó a Google en estas verificaciones.

Ejecución de la actualización: Python 3.12 / Streamlit 1.52.2 (Linux). Las 15 pruebas unitarias se ejecutaron correctamente, incluida la comparación VRPy opcional. AppTest confirmó la simulación manual (1 100 kg/día) y la transferencia del histórico sintético (325,154 kg/día). En la configuración por defecto el caso calibrado produce 1 camión de 2 t, costo del bloque S/ 649,58, utilización 33,41%; no son resultados reales. Se verificó también que un histórico sintético con sobredispersión rechaza la hipótesis Poisson y que siete días generan alerta. Los logs de interfaz se incluyen; Windows no se ejecutó en el entorno de prueba.
