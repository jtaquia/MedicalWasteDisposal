from streamlit.testing.v1 import AppTest
from pathlib import Path
import os
os.chdir(Path(__file__).parent)
app=AppTest.from_file("app.py",default_timeout=120).run()
assert not app.exception,app.exception
base=next(m.value for m in app.metric if m.label=="Generación media esperada")
app.radio(key="valid_fuente").set_value("Demostración sintética de 180 días").run()
app.selectbox(key="val_B").set_value(99).run()
app.button(key="validar_demanda").click().run()
assert not app.exception,app.exception
checks=[x for x in app.checkbox if x.key and x.key.startswith("val_usar_")]
assert len(checks)==1
checks[0].check().run()
assert not app.exception,app.exception
new=next(m.value for m in app.metric if m.label=="Generación media esperada")
assert base!=new,(base,new)
app.button(key="solve").click().run()
assert not app.exception,app.exception
assert any(m.label=="Composición recomendada" for m in app.metric)
print("AppTest · validación y transferencia al EOQ y MILP: correcto")
print("Media anterior:",base,"→ media calibrada:",new)
for m in app.metric:
    if m.label in ("Composición recomendada","Costo del bloque","Utilización efectiva"):print(m.label,m.value)
