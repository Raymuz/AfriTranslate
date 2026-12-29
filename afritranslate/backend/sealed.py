"""Open only the pinned private G52 bundle. Never serve model files through the UI."""
import base64, hashlib, json, os, tempfile
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

IDENTITY='d3ac9f0129a4c25d6ed863ed4d4370e6354abbe3829f0bfbf7799f088ecc9ee4'
SECRET='AFRITRANSLATE_G52_A989F996B9174FE6'
FILES=('model_manifest.json','deployment/model.pt','deployment/tokenizer.json','deployment/decoding.json','deployment/routing.json')
def restore_private(native,model,tokenizer):
    root=Path(__file__).resolve().parents[1]/'sealed'
    secret=base64.b64decode(os.environ[SECRET],validate=True)
    cipher=AESGCM(secret)
    with tempfile.TemporaryDirectory(prefix='afri-native-') as work:
        dest=Path(work)
        for name in FILES:
            data=(root/(name.split('/')[-1]+'.bin')).read_bytes()
            body=cipher.decrypt(data[:12],data[12:],(IDENTITY+'/'+name).encode())
            expected=IDENTITY if name==FILES[0] else hashes[name.split('/')[-1]]
            if hashlib.sha256(body).hexdigest()!=expected:raise ValueError('Unrecognized model artifact')
            if name==FILES[0]:
                hashes=json.loads(body)
                if (set(hashes)!={p.split('/')[-1] for p in FILES[1:]} or
                    hashes['model.pt']!=model or hashes['tokenizer.json']!=tokenizer):
                    raise ValueError('Unexpected native manifest')
            p=dest/name
            p.parent.mkdir(exist_ok=True)
            p.write_bytes(body)
            del body,data
        return native.restore(dest,hashes,os.getenv('AFRI_CPU_ONLY')=='1')
