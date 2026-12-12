import os, secrets, math
from datetime import datetime, timezone
from typing import Literal
from fastapi import FastAPI, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import yfinance as yf
import pandas as pd
app = FastAPI(title='FutureGPT Yahoo Finance', version='1.0.0')
auth = HTTPBearer(auto_error=False)
def authorize(c: HTTPAuthorizationCredentials | None = Depends(auth)):
    key = os.getenv('API_TOKEN')
    if not key: raise HTTPException(503, 'API_TOKEN not configured')
    if not c or not secrets.compare_digest(c.credentials, key): raise HTTPException(401, 'Unauthorized')

def indicators(df):
    c = df.Close
    df = df.copy()
    df['MA20'] = c.rolling(20).mean()
    df['MA50'] = c.rolling(50).mean()
    df['MACD'] = c.ewm(span=12, adjust=False, min_periods=12).mean()-c.ewm(span=26, adjust=False,min_periods=26).mean()
    df['MACD_signal'] = df.MACD.ewm(span=9,adjust=False,min_periods=9).mean()
    df['MACD_hist'] = df.MACD-df.MACD_signal
    hi,lo = df.High.rolling(14).max(),df.Low.rolling(14).min()
    df['Williams_R'] = -100*(hi-c)/(hi-lo).replace(0,float('nan'))
    return df

def clean(x):
    try: return float(x) if math.isfinite(float(x)) else None
    except (ValueError,TypeError): return None

@app.get('/health')
def health(): return {'status':'ok','upstream_verified':False}

@app.get('/history', dependencies=[Depends(authorize)])
def history(symbol: str, interval: Literal['1h','1d']='1h'):
    if len(symbol)>32 or not symbol: raise HTTPException(400,'Invalid symbol')
    try:
        t=yf.Ticker(symbol)
        raw=t.history(period='60d' if interval=='1h' else '1y',interval=interval,auto_adjust=False,raise_errors=True)
        if raw.empty: raise ValueError('No data')
        raw=raw.sort_index().dropna(subset=['Close','High','Low'])
        if len(raw)<60: raise ValueError('Insufficient history for indicators')
        df=indicators(raw)
        now=datetime.now(timezone.utc)
        bars=[]
        for ts,row in df.tail(100).iterrows():
            bars.append({'timestamp':ts.isoformat(),**{k:clean(row[k]) for k in ['Open','High','Low','Close','Volume','MA20','MA50','MACD','MACD_signal','MACD_hist','Williams_R']}})
        return {'source':'Yahoo Finance via yfinance (unofficial)','symbol':symbol,'interval':interval,'retrieved_at_utc':now.isoformat(),'latest_bar_timestamp':bars[-1]['timestamp'],'delay_status':'unknown; bar timestamp is not a verified live quote','latest_bar_may_be_incomplete':True,'contract_rollover':'Not verified; continuous/front-month tickers may roll. Verify actual exchange contract separately.','bars':bars}
    except Exception as e:
        raise HTTPException(502, f'Yahoo data unavailable or insufficient ({type(e).__name__})') from None
