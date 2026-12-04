def sentence_embedder(model="sentence-transformers/all-MiniLM-L6-v2"):
    from sentence_transformers import SentenceTransformer
    encoder=SentenceTransformer(model,revision="1110a243fdf4706b3f48f1d95db1a4f5529b4d41")
    return lambda texts: encoder.encode(texts,normalize_embeddings=True)

def onnx_embedder(directory):
    """Local pinned MiniLM ONNX assets, no network needed after download."""
    from pathlib import Path
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer
    path=Path(directory)
    tokenizer=Tokenizer.from_file(str(path/"tokenizer.json"))
    tokenizer.enable_truncation(max_length=256)
    tokenizer.enable_padding()
    options=ort.SessionOptions()
    options.intra_op_num_threads=2
    session=ort.InferenceSession(str(path/"model.onnx"),sess_options=options,providers=["CPUExecutionProvider"])
    def embed(texts):
        vectors=[]
        for i in range(0,len(texts),16):
            batch=tokenizer.encode_batch(texts[i:i+16])
            mask=np.asarray([b.attention_mask for b in batch],dtype=np.int64)
            data={"input_ids":np.asarray([b.ids for b in batch],dtype=np.int64),"attention_mask":mask,"token_type_ids":np.asarray([b.type_ids for b in batch],dtype=np.int64)}
            out=session.run(None,{inp.name:data[inp.name] for inp in session.get_inputs()})[0]
            vectors.append((out*mask[:,:,None]).sum(axis=1)/np.maximum(mask.sum(axis=1,keepdims=True),1))
        return np.ascontiguousarray(np.concatenate(vectors),dtype=np.float32)
    return embed
