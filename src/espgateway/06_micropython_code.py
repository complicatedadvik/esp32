# ===================================================================== MicroPython code ==
LS_CODE = """import os
def w(p):
    r=[]
    for e in os.ilistdir(p):
        fp=p.rstrip('/')+'/'+e[0]
        if e[1]==0x4000:
            r.append((fp,1,0)); r.extend(w(fp))
        else:
            r.append((fp,0,e[3] if len(e)>3 else 0))
    return r
print(repr(w('/')))
"""
RM_CODE = """import os
def rm(p):
    try:
        os.remove(p); return
    except OSError:
        pass
    for e in os.listdir(p): rm(p.rstrip('/')+'/'+e)
    os.rmdir(p)
rm(%r)
"""
MKDIRS_CODE = """import os
p=''
for d in %r.split('/'):
    if not d: continue
    p+='/'+d
    try: os.mkdir(p)
    except OSError: pass
"""
GET_CODE = """try:
    import ubinascii as bi
except ImportError:
    import binascii as bi
f=open(%r,'rb')
while True:
    d=f.read(512)
    if not d: break
    print(bi.hexlify(d).decode())
f.close()
"""
HASH_CODE = """import os, hashlib, binascii
def _h(p):
    try:
        s = os.stat(p)[6]
        f = open(p, 'rb'); d = hashlib.sha256()
        while True:
            b = f.read(1024)
            if not b: break
            d.update(b)
        f.close()
        return (s, binascii.hexlify(d.digest()).decode())
    except OSError:
        return None
print(repr({p: _h(p) for p in %r}))
"""
PUT_PRELUDE = """import os,binascii as _b
def _mk(d):
    p=''
    for x in d.split('/'):
        if x:
            p+='/'+x
            try: os.mkdir(p)
            except OSError: pass
"""


def put_plan(items, max_code=8192, chunk=1536):
    """Batch file writes into few big raw-paste scripts. items=[(remote, bytes)].
    -> [(code, bytes_done_after_this_script)]. Each chunk is encoded as repr() or base64, whichever is shorter."""
    import base64
    stmts = []
    for remote, data in items:
        d = remote.rsplit("/", 1)[0]
        head = ("_mk(%r);" % d if d else "") + "f=open(%r,'wb');w=f.write" % remote
        stmts.append((head, 0))
        for i in range(0, len(data), chunk):
            part = data[i:i + chunk]
            lit = repr(part)
            b64 = base64.b64encode(part).decode()
            enc = lit if len(lit) <= len(b64) + 24 else "_b.a2b_base64(%r)" % b64
            stmts.append(("w(%s)" % enc, len(part)))
        stmts.append(("f.close()", 0))
    scripts, cur, size, done = [], [PUT_PRELUDE], len(PUT_PRELUDE), 0
    for code, n in stmts:
        if size + len(code) > max_code and len(cur) > 1:
            scripts.append(("\n".join(cur), done))
            cur, size = [PUT_PRELUDE], len(PUT_PRELUDE)
        cur.append(code)
        size += len(code) + 1
        done += n
    if len(cur) > 1:
        scripts.append(("\n".join(cur), done))
    return scripts


def sha256_file_bytes(data):
    return hashlib.sha256(data).hexdigest()


