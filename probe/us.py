import sys; sys.path.insert(0,"compare"); sys.argv=["x"]
import fetch_us as F
for t in ("NVDA","AAPL","TSM","JPM","HSBC","BABA","NVO","INTC","SNOW","BRK-B","TM","XOM","SPOT"):
    try:
        r,w=F.one(t); k=r["k"]; print(t,{x:k.get(x) for x in ("cap","per","fper","peg","eg","egs","ev","roe","ih","rv")},len(r["p"]))
    except Exception as e: print(t,"ERR",repr(e))
i=F.index_bars("^GSPC"); print(len(i["d"]),len(i["w"]),i["d"][-2:],i["w"][-3:])
