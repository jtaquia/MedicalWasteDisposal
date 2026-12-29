"""Integración Google Maps/Routes. No usa ni guarda credenciales en archivos."""
import json
from urllib.parse import quote
import numpy as np
import requests

def waypoint(p):
    return {"location":{"latLng":{"latitude":float(p[0]),"longitude":float(p[1])}}}

def _post(path,key,body,mask):
    if not key.strip(): raise ValueError("Ingrese una clave de Routes API.")
    try:
        r=requests.post("https://routes.googleapis.com/"+path,headers={"X-Goog-Api-Key":key.strip(),"X-Goog-FieldMask":mask},json=body,timeout=45)
    except requests.RequestException:
        raise RuntimeError("No se pudo conectar a Google Routes API. Revise internet y configuración.") from None
    if r.status_code!=200:
        raise RuntimeError(f"Google Routes API devolvió HTTP {r.status_code}. Revise API habilitada, cuotas, facturación y restricciones de la clave.")
    try:return r.json()
    except ValueError:raise RuntimeError("Respuesta de Google Routes API no válida.") from None

def matriz_google(coords,key):
    """Distancias y tiempos dirigidos; 10x10 por petición. No sustituye errores silenciosamente."""
    n=len(coords);km=np.full((n,n),np.nan);hr=km.copy()
    for i in range(0,n,10):
        for j in range(0,n,10):
            origen=coords[i:i+10];dest=coords[j:j+10]
            body={"origins":[{"waypoint":waypoint(p)} for p in origen],"destinations":[{"waypoint":waypoint(p)} for p in dest],"travelMode":"DRIVE","routingPreference":"TRAFFIC_UNAWARE"}
            data=_post("distanceMatrix/v2:computeRouteMatrix",key,body,"originIndex,destinationIndex,distanceMeters,duration,status,condition")
            if not isinstance(data,list):raise RuntimeError("Google no retornó una lista de rutas.")
            for row in data:
                a=i+row.get("originIndex",0);b=j+row.get("destinationIndex",0)
                if a==b:km[a,b]=hr[a,b]=0;continue
                if row.get("condition")=="ROUTE_EXISTS" and not row.get("status",{}).get("code"):
                    km[a,b]=row.get("distanceMeters",0)/1000
                    hr[a,b]=float(row.get("duration","0s").rstrip("s"))/3600
    np.fill_diagonal(km,0);np.fill_diagonal(hr,0)
    if not np.isfinite(km).all() or not np.isfinite(hr).all():
        raise RuntimeError("La matriz Google está incompleta. Corrija coordenadas o elija explícitamente distancias estimadas.")
    return km,hr

def decode_polyline(s):
    out=[];idx=0;lat=lng=0
    while idx<len(s):
        values=[]
        for _ in range(2):
            shift=result=0
            while True:
                b=ord(s[idx])-63;idx+=1
                result|=(b&31)<<shift;shift+=5
                if b<32:break
            values.append(~(result>>1) if result&1 else result>>1)
        lat+=values[0];lng+=values[1];out.append([lat/1e5,lng/1e5])
    return out

def ruta_google(puntos,key):
    """Sigue el orden ya optimizado, sin reordenar paradas. Divide si hay >25 intermedios."""
    path=[];km=hr=0.
    for start in range(0,len(puntos)-1,25):
        chunk=puntos[start:start+26]
        body={"origin":waypoint(chunk[0]),"destination":waypoint(chunk[-1]),"intermediates":[waypoint(p) for p in chunk[1:-1]],"travelMode":"DRIVE","routingPreference":"TRAFFIC_UNAWARE","polylineQuality":"HIGH_QUALITY"}
        data=_post("directions/v2:computeRoutes",key,body,"routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline")
        if not data.get("routes"):raise RuntimeError("Google no encontró una ruta entre las paradas.")
        route=data["routes"][0]
        path.extend(decode_polyline(route["polyline"]["encodedPolyline"]))
        km+=route["distanceMeters"]/1000;hr+=float(route["duration"].rstrip("s"))/3600
    return path,km,hr

COLORS=["#007b83","#d85838","#334eac","#b17c19","#8853a2"]
def _json(x):
    return json.dumps(x,ensure_ascii=True).replace("<","\\u003c")

def html_google(key,markers,routes):
    """La clave de navegador se transmite a Google JS en tiempo de ejecución; no se persiste."""
    if not key.strip():raise ValueError("Ingrese una clave Maps JavaScript API.")
    return """<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<style>body{margin:0;font-family:Arial;color:#183749}#map{height:570px;width:100%}#status{padding:7px 12px;background:#e8f2f5;font:13px Arial} </style>
</head><body><div id="status">Cargando Google Maps…</div><div id="map"></div><script>
const markers="""+_json(markers)+""";const routes="""+_json(routes)+""";
window.gm_authFailure=()=>{document.getElementById('status').textContent='Google Maps rechazó la clave. Revise las restricciones, facturación y Maps JavaScript API.'};
window.initMap=function(){
 const map=new google.maps.Map(document.getElementById('map'),{center:{lat:-12.04,lng:-77.04},zoom:11,mapTypeControl:true,streetViewControl:false});
 const bounds=new google.maps.LatLngBounds();const info=new google.maps.InfoWindow();
 for (const m of markers) {
  const pos={lat:m.lat,lng:m.lng};bounds.extend(pos);
  const marker=new google.maps.Marker({position:pos,map,title:m.id,label:{text:m.id,color:'#fff',fontWeight:'bold'},icon:{path:google.maps.SymbolPath.CIRCLE,scale:m.depot?17:13,fillColor:m.depot?'#26364a':'#007b83',fillOpacity:1,strokeWeight:2,strokeColor:'#fff'}});
  marker.addListener('click',()=>{const el=document.createElement('div');el.textContent=m.desc;info.setContent(el);info.open({map,anchor:marker});});
 }
 for (const r of routes){
  const p=r.points.map(x=>({lat:x[0],lng:x[1]}));p.forEach(x=>bounds.extend(x));
  if(r.real) new google.maps.Polyline({map,path:p,strokeColor:r.color,strokeOpacity:.9,strokeWeight:5});
  else new google.maps.Polyline({map,path:p,strokeOpacity:0,icons:[{icon:{path:'M 0,-1 0,1',strokeOpacity:1,strokeColor:r.color,scale:3},offset:'0',repeat:'15px'}]});
 }
 if(markers.length)map.fitBounds(bounds,50);
 document.getElementById('status').textContent=routes.some(r=>!r.real)?'Líneas discontinuas: unión de puntos, no trazado vial.':'Mapa de ubicaciones y rutas seleccionadas';
};
</script><script async src="https://maps.googleapis.com/maps/api/js?key="""+quote(key.strip(),safe="")+"""&loading=async&callback=initMap&v=weekly&language=es&region=PE"></script></body></html>"""
