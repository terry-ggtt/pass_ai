"""Fetch the public, pinned Chinese ONNX model over plain HTTPS when Hub transport stalls."""
from pathlib import Path
from hashlib import sha256
import httpx

REVISION='46fbe35fd4374a00fee7de77dfddaeb6dd6a2c59'
DEST=Path('data/models/bge-small-zh-v1.5')


def download():
    """Download five public model files, verify ONNX SHA-256 against Hub metadata, then write completion marker."""
    DEST.mkdir(parents=True,exist_ok=True)
    names=['config.json','special_tokens_map.json','tokenizer_config.json','tokenizer.json','model_optimized.onnx']
    with httpx.Client(timeout=httpx.Timeout(60,connect=15),follow_redirects=True) as client:
        for name in names:
            target=DEST/name
            if target.exists() and target.stat().st_size>0:
                print(name,'already downloaded',flush=True)
                continue
            url=f'https://huggingface.co/Qdrant/bge-small-zh-v1.5/resolve/{REVISION}/{name}'
            initial=client.head(url,follow_redirects=False)
            expected=initial.headers.get('x-linked-etag','').strip('"')
            temporary=target.with_suffix(target.suffix+'.part')
            hasher=sha256()
            received=0
            with client.stream('GET',url) as response:
                if response.status_code!=200:
                    raise ValueError(f'Model download HTTP {response.status_code}')
                with temporary.open('wb') as output:
                    for chunk in response.iter_bytes(chunk_size=1024*1024):
                        output.write(chunk)
                        hasher.update(chunk)
                        received+=len(chunk)
                        if name.endswith('.onnx'):
                            print('Model MB:',received//(1024*1024),flush=True)
            if name.endswith('.onnx') and (len(expected)!=64 or hasher.hexdigest()!=expected):
                raise ValueError('Model checksum mismatch or missing authoritative digest')
            temporary.replace(target)
            print(name,'complete',flush=True)
    (DEST/'PASSAI_REVISION').write_text(REVISION,encoding='ascii')


if __name__=='__main__':
    download()
