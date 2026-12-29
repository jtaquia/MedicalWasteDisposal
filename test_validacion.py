import unittest
from io import BytesIO
import numpy as np
import pandas as pd
from validacion import *
from modelo import curva_eoq, demanda, muestras_periodo
class ValidacionTest(unittest.TestCase):
    ids=['C1','C2','C3']
    def test_ajuste_bootstrap_y_transferencia(self):
        d=demo(self.ids)
        f,c,w,b=preparar(d,self.ids)
        r=validar(f,c,w,self.ids,B=99)
        self.assertEqual(r['nt'],125)
        self.assertEqual(r['nv'],55)
        np.testing.assert_allclose(r['lam'],c[:125].mean(0))
        self.assertAlmostEqual(r['forma']*r['escala'],3,delta=.2)
        self.assertTrue(r['pruebas'].p_bootstrap.between(0,1).all())
        self.assertEqual(r['bootstrap_ok'],99)
        c2,w2,t=demanda(r['lam'],r['forma'],r['escala'],10000,42)
        self.assertAlmostEqual(w2.sum(1).mean(),r['lam'].sum()*r['forma']*r['escala'],delta=2)
        q=curva_eoq(w2.sum(1).mean(),180,180,.45,.2,2000,2)
        self.assertGreater(q['Q_factible'],0)
        self.assertEqual(muestras_periodo(t[:2],r['forma'],r['escala'],500,33).shape,(500,3))
    def test_rechazo_no_poisson(self):
        rng=np.random.default_rng(33)
        x=rng.negative_binomial(1,1/20,size=(180,3))
        y=np.zeros(x.shape);p=x>0;y[p]=rng.gamma(x[p]*9,1/3)
        r=validar(pd.date_range('2025-01-01',periods=180),x,y,self.ids,B=199)
        self.assertEqual(r['pruebas'].iloc[0].Resultado,'Rechazo')
        self.assertFalse(r['habilitado'])
    def test_siete_dias(self):
        f,c,w,b=preparar(demo(self.ids,7),self.ids)
        r=validar(f,c,w,self.ids,B=19)
        self.assertFalse(r['habilitado'])
        self.assertTrue(any('Muestra insuficiente' in a for a in r['alertas']))
    def test_integridad(self):
        d=demo(self.ids,8)
        for bad in [d.iloc[1:],pd.concat([d,d.iloc[:1]]),d.assign(NumeroBolsas=.5),d.assign(Peso_kg=0),d.assign(ID_CentroSalud='X')]:
            with self.assertRaises(ValueError):preparar(bad,self.ids)
    def test_bolsas_y_excel(self):
        rng=np.random.default_rng(12)
        filas=[]
        for t in pd.date_range('2025-01-01',periods=30):
            for centro in self.ids:
                for j in range(3):filas.append([t,centro,str(j),rng.gamma(9,1/3)])
        b=pd.DataFrame(filas,columns=BAGS)
        d=b.groupby(['Fecha',ID]).Peso_kg.agg(NumeroBolsas='size',Peso_kg='sum').reset_index()
        f,c,w,bb=preparar(d,self.ids,b)
        self.assertEqual(len(bb),len(b))
        r=validar(f,c,w,self.ids,b,B=19)
        self.assertTrue(np.isfinite(r['individual']['p']))
        with self.assertRaises(ValueError):preparar(d,self.ids,b.iloc[:-1])
        bio=BytesIO();d.to_excel(bio,index=False);bio.seek(0);bio.name='diario.xlsx'
        self.assertEqual(len(leer_historico(bio,DAILY)),len(d))
    def test_cdf_atom(self):
        np.testing.assert_allclose(cdf_compuesta([0.,10000.],2,9,1/3),[np.exp(-2),1],atol=1e-8)
if __name__=='__main__':unittest.main()
