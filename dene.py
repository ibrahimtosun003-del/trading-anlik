import json,sys,time,ceviri as c
t0=time.time()
for b in json.load(open('ornek.json')):
    t=time.time();r,h=c.cevir(b)
    print('#EN',b);print('#TR',r if r else 'YOK (%s) son: %s'%(h,c.sor(b,h)),'[%.1f]'%(time.time()-t),flush=True)
print('#SN %.0f'%(time.time()-t0))
