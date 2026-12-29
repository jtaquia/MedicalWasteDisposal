import io, unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pandas as pd
from modelo import *
from mapas import matriz_google,ruta_google,decode_polyline,html_google
BASE=Path(__file__).parent

class TestModelo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=leer_tabla(BASE/"data/centros_salud_ejemplo.csv","centros")
        cls.d=leer_tabla(BASE/"data/depositos_ejemplo.csv","depositos")
        l,a,b=parametros(cls.c,1,3,1)
        cls.l,cls.a,cls.b=l,a,b
        cls.cnt,cls.w,cls.t=demanda(l,a,b,180,42)
        cls.xy=np.vstack([cls.c[["latitud","longitud"]],cls.d[["latitud","longitud"]]])
        cls.km,cls.hr=distancias_geo(cls.xy)
        cls.s=muestras_periodo(cls.t[:2],a,b,1000,43)
        cls.p=cls.w[:2].sum(axis=0)
        cls.pool=crear_pool(cls.p,cls.s,cls.xy,cls.km,cls.hr,cls.d.NumCamiones.values,[180,225,260],[1.5,1.8,2.1])
        cls.table,cls.sol=resolver_escenarios(cls.pool,6,cls.d.NumCamiones.values,5)

    def test_csv_excel(self):
        for df,t,name in [(self.c,"centros","centros.xlsx"),(self.d,"depositos","depositos.xlsx")]:
            f=io.BytesIO();f.name=name;df.to_excel(f,index=False);f.seek(0)
            pd.testing.assert_frame_equal(leer_tabla(f,t),df,check_dtype=False)
    def test_datos_invalidos(self):
        f=io.BytesIO(b"ID_CentroSalud,latitud,longitud,PesoDesperdicio\nC1,300,-77,180\n");f.name="x.csv"
        with self.assertRaises(ValueError):leer_tabla(f,"centros")
    def test_poisson_gamma(self):
        self.assertAlmostEqual(self.l.sum()*3,1100)
        self.assertTrue((self.w>=0).all())
        np.testing.assert_array_equal(self.w,demanda(self.l,self.a,self.b,180,42)[1])
        sim=muestras_periodo(np.array([[10.]]),9,1/3,100000,91)
        self.assertAlmostEqual(float(sim.mean()),30,delta=.2)
        self.assertAlmostEqual(float(sim.var()),100,delta=2)
    def test_eoq(self):
        for k in range(3):
            o=curva_eoq(1100,180,[180,225,260][k],.45,.2,CAPACIDADES[k],2)
            self.assertAlmostEqual(o["Q_factible"],o["Q_numerico"],places=2)
            self.assertLessEqual(o["Q_factible"],o["Q_max"])
        b=curva_eoq(300,180,180,.45,.2,2000,2)
        self.assertEqual(b["Q_factible"],600)
    def test_rutas(self):
        self.assertEqual(len(self.table),55)
        self.assertEqual(len(self.sol),54)
        self.assertNotIn("1-0-0",self.sol)
        for sid,rutas in self.sol.items():
            self.assertEqual(sorted(i for r in rutas for i in r.centros),list(range(6)))
            self.assertEqual(len(rutas),sum(map(int,sid.split("-"))))
            for r in rutas:
                self.assertLessEqual(r.peso+0.,CAPACIDADES[r.tipo]+1e-8)
                self.assertLessEqual(r.plan,CAPACIDADES[r.tipo]+1e-8)
                self.assertLessEqual(r.horas,8.+1e-8)
            for j,maximo in enumerate(self.d.NumCamiones):
                self.assertLessEqual(sum(r.deposito==j for r in rutas),maximo)
    def test_inviable(self):
        p=crear_pool(np.ones(6)*5000,self.s,self.xy,self.km,self.hr,self.d.NumCamiones.values,[180,225,260],[1.5,1.8,2.1])
        df,sol=resolver_escenarios(p,6,self.d.NumCamiones.values,5)
        self.assertEqual(len(sol),0)
    def test_politica(self):
        r=politica_agregada(np.array([100,200,100]),150,10,2,.1,200,2)
        self.assertAlmostEqual(r["Carga_kg"],400)
        self.assertEqual(r["Viajes"],3)
        self.assertAlmostEqual(r["Costo_total"],r["Costo_fijo"]+r["Costo_variable"]+r["Costo_almacenamiento"])
    def test_maps_mock(self):
        matrix=[{"condition":"ROUTE_EXISTS","distanceMeters":1000,"duration":"120s","originIndex":i,"destinationIndex":j} for i in range(2) for j in range(2)]
        with patch("mapas._post",return_value=matrix):
            km,hr=matriz_google([[-12,-77],[-12.1,-77.1]],"CLAVE_SOLO_PRUEBA")
            self.assertAlmostEqual(km[0,1],1)
            self.assertAlmostEqual(hr[0,1],1/30)
            self.assertEqual(km[0,0],0)
        poly="_p~iF~ps|U_ulLnnqC_mqNvxq`@"
        self.assertEqual(len(decode_polyline(poly)),3)
        with patch("mapas._post",return_value={"routes":[{"distanceMeters":1000,"duration":"120s","polyline":{"encodedPolyline":poly}}]}):
            p,km,hr=ruta_google([[38.5,-120.2],[43.252,-126.453]],"CLAVE_SOLO_PRUEBA")
            self.assertEqual(km,1);self.assertEqual(len(p),3)
        html=html_google("CLAVE_SOLO_PRUEBA",[{"id":"</script>","lat":0,"lng":0,"depot":False,"desc":"x"}],[])
        self.assertIn("CLAVE_SOLO_PRUEBA",html)
        self.assertNotIn('"id": "</script>"',html)
    def test_vrpy_opcional(self):
        try:import vrpy
        except ImportError:self.skipTest("VRPy opcional no instalado")
        from vrpy_opcional import comparar_vrpy
        res=comparar_vrpy(self.sol["0-1-0"],self.p,self.km,self.hr,[180,225,260],[1.5,1.8,2.1],.25,8)
        self.assertEqual(len(res),1)
        self.assertEqual(sorted(res[0]["Centros_idx"]),list(range(6)))
        self.assertAlmostEqual(res[0]["Carga_kg"],self.p.sum())

if __name__=="__main__":unittest.main(verbosity=2)
