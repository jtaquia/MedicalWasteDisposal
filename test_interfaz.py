from streamlit.testing.v1 import AppTest
from pathlib import Path
import os
os.chdir(Path(__file__).parent)
app=AppTest.from_file("app.py",default_timeout=120).run()
assert not app.exception,app.exception
app.button(key="solve").click().run()
assert not app.exception,app.exception
print("AppTest: pantalla inicial y optimización sin excepciones")
for m in app.metric:print(f"{m.label}: {m.value}")
