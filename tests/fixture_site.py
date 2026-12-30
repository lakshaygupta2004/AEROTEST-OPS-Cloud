"""Synthetic QA target. Never mounted on the application."""
from flask import Flask

fixture=Flask(__name__)


@fixture.get("/")
def home():
    return """<!doctype html><title>Synthetic QA target</title>
    <style>body{font:21px system-ui;margin:10%;color:#193047}input,button{padding:12px;font:inherit}output{display:block;margin:20px 0}</style>
    <small>LOCAL TEST FIXTURE</small><h1>Check a quantity</h1>
    <input id="quantity" aria-label="Quantity"><button id="check"
    onclick="document.querySelector('#result').textContent=Number(document.querySelector('#quantity').value)>0?'Accepted':'Rejected'">Check</button>
    <output id="result"></output><output id="alternate"></output><input name="code"><input name="duplicate"><input name="duplicate">"""


if __name__=="__main__":
    fixture.run(host="127.0.0.1",port=5099)
