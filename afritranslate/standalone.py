from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from .backend.app import make_app
app=FastAPI()
app.mount('/afritranslate',make_app())
@app.get('/')
def home():return RedirectResponse('/afritranslate/')
