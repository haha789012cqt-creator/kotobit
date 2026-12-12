import gzip

from fastapi.testclient import TestClient

from app.main import create_app


def test_text_bundle_negotiates_precompressed_bytes_and_keeps_media_ranges_uncompressed(tmp_path, settings):
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text("<html></html>")
    js = ("export const message = '学习';\n" * 200).encode()
    (assets / "index-ABc123_4.js").write_bytes(js)
    encoded = gzip.compress(js,mtime=0)
    (assets / "index-ABc123_4.js.gz").write_bytes(encoded)
    (assets / "clip-ABc123_4.mp4").write_bytes(b"0123456789")
    with TestClient(create_app(dist)) as c:
        url="/assets/index-ABc123_4.js"
        zipped=c.get(url,headers={"Accept-Encoding":"br, gzip"})
        assert zipped.content == js and zipped.headers.get("content-encoding")=="gzip"
        assert int(zipped.headers["content-length"])==len(encoded)
        assert "javascript" in zipped.headers["content-type"] and "immutable" in zipped.headers["cache-control"]
        assert "Accept-Encoding" in zipped.headers["vary"]
        plain=c.get(url,headers={"Accept-Encoding":"gzip;q=0, identity"})
        assert "content-encoding" not in plain.headers and plain.content==js
        assert plain.headers["etag"] != zipped.headers["etag"]
        assert c.get(url,headers={"Accept-Encoding":"gzip","If-None-Match":zipped.headers["etag"]}).status_code==304
        partial=c.get("/assets/clip-ABc123_4.mp4",headers={"Range":"bytes=2-5","Accept-Encoding":"gzip"})
        assert partial.status_code==206 and partial.content==b"2345" and "content-encoding" not in partial.headers
        assert "no-cache" in c.get("/").headers["cache-control"]


def test_word_catalog_compresses_for_mobile_and_preserves_json(client):
    url="/api/words?limit=20"
    plain=client.get(url, headers={"Accept-Encoding":"identity"})
    zipped=client.get(url, headers={"Accept-Encoding":"gzip"})
    assert plain.json()==zipped.json()
    assert zipped.headers.get("content-encoding")=="gzip"
    assert int(zipped.headers["content-length"]) < len(plain.content)
    assert "private" in zipped.headers["cache-control"] and "Accept-Encoding" in plain.headers["vary"]
    assert "content-encoding" not in client.get(url,headers={"Accept-Encoding":"gzip;q=0"}).headers


def test_pdf_worker_and_fonts_use_correct_cached_mime_and_precompression(tmp_path,settings):
    assets=tmp_path/"dist"/"assets"
    assets.mkdir(parents=True)
    (assets.parent/"index.html").write_text("<html></html>")
    with TestClient(create_app(assets.parent)) as c:
        for ext,mime in [("wasm","application/wasm"),("ttf","font/ttf")]:
            asset=assets/("pdfium-xYz123aB."+ext)
            asset.write_bytes(b"sample"*1000)
            asset.with_name(asset.name+".gz").write_bytes(gzip.compress(asset.read_bytes()))
            res=c.get("/assets/"+asset.name,headers={"Accept-Encoding":"gzip"})
            assert res.headers.get("content-encoding")=="gzip" and res.content==asset.read_bytes()
            assert res.headers["content-type"]==mime and "immutable" in res.headers["cache-control"]
