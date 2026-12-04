def sentence_embedder(model="sentence-transformers/all-MiniLM-L6-v2"):
    from sentence_transformers import SentenceTransformer
    encoder=SentenceTransformer(model,revision="1110a243fdf4706b3f48f1d95db1a4f5529b4d41")
    return lambda texts: encoder.encode(texts,normalize_embeddings=True)
