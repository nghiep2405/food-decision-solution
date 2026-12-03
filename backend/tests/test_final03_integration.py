"""FINAL-03 API integration on the real application, with a fake OCR provider."""
import json
from io import BytesIO
from types import SimpleNamespace
from pathlib import Path
from tempfile import SpooledTemporaryFile

import pytest
from fastapi import HTTPException, UploadFile
from PIL import Image
from starlette.datastructures import Headers

from app.data.database import connect_database, initialize_database
from app.data.seed_db import seed_database
from app.features.menu import ai_client, ocr_service, router as menu_router


def upload_file(data):
    stream = SpooledTemporaryFile(max_size=len(data) + 1)
    stream.write(data)
    stream.seek(0)
    return UploadFile(
        file=stream,
        filename='menu.png',
        size=len(data),
        headers=Headers({'content-type': 'image/png'}),
    )


def run_immediate(coroutine):
    """Drive this endpoint coroutine without an event loop; its UploadFile is in memory."""
    try:
        coroutine.send(None)
    except StopIteration as stopped:
        return stopped.value
    raise AssertionError('The endpoint unexpectedly performed asynchronous I/O.')


@pytest.fixture
def demo(tmp_path, monkeypatch):
    path = tmp_path / 'demo.db'
    initialize_database(path)
    with connect_database(path) as conn:
        seed_database(conn)
        row = conn.execute('SELECT id, restaurant_id FROM menu_versions WHERE is_active=1 LIMIT 1').fetchone()
    monkeypatch.setenv('FOOD_DECISION_DB_PATH', str(path))
    for k, v in {'API_URL':'https://example.invalid', 'API_KEY':'fake', 'MODEL':'fake'}.items():
        monkeypatch.setenv('FACULTY_AI_'+k, v)
    monkeypatch.setattr(menu_router, 'UPLOAD_DIR', tmp_path/'uploads')
    monkeypatch.setattr(menu_router, 'RESULT_DIR', tmp_path/'runs')
    image = BytesIO()
    Image.new('RGB', (100, 100), 'white').save(image, 'PNG')
    return path, row['restaurant_id'], row['id'], image.getvalue()


def test_verify_cors_preflight(monkeypatch):
    # Main imports review reliability, which requires pyvi.
    pytest.importorskip('pyvi')
    from app.core.config import get_settings
    from app.main import create_app
    monkeypatch.setenv('APP_CORS_ORIGINS', 'http://localhost:5173')
    get_settings.cache_clear()
    try:
        app = create_app()
    finally:
        get_settings.cache_clear()
    cors = next(middleware for middleware in app.user_middleware if middleware.cls.__name__ == 'CORSMiddleware')
    assert 'PATCH' in cors.kwargs['allow_methods']


@pytest.mark.parametrize('method', ['visual', 'text_pipeline'])
def test_crop_to_active_and_audit(demo, monkeypatch, method):
    path, restaurant, old, image = demo
    def fake(data, restaurant_id, version_id, capture=None, **kwargs):
        assert Image.open(BytesIO(data)).size == (50, 60)
        capture['raw_response'] = {'fake': True}
        return ocr_service.normalize_menu_output({'items':[{'dishName':'Com ga','variants':[{'name':'Thuong','price':350000}]}]}, restaurant_id, version_id)
    monkeypatch.setattr(menu_router, 'extract_menu_visual', fake)
    monkeypatch.setattr(menu_router, 'extract_menu_text_pipeline', fake)
    draft = run_immediate(menu_router.upload_menu_for_ocr(
        restaurant_id=restaurant,
        method=method,
        crop=json.dumps(dict(x=10,y=10,width=50,height=60)),
        image=upload_file(image),
    ))
    version = draft['menu_version_id']; run_id = draft['ocr_run_id']
    assert menu_router.get_restaurant_menu(restaurant).menu_version_id == old
    item = draft['menu']['items'][0]; variant = item['variants'][0]
    payload = {'verifiedBy':'demo','confirmReplace':True,'items':[{'id':item['id'],'name':'Cơm gà','category':'Cơm','variants':[{'id':variant['id'],'name':'Thường','price':35000,'currency':'VND'}]}]}
    result = menu_router.confirm_menu(version, menu_router.VerifyMenuRequest.model_validate(payload))
    active = menu_router.get_restaurant_menu(restaurant)
    assert active.menu_version_id == result['menu']['menuVersionId']
    assert active.verification_status.value == 'verified'
    assert active.items[0].variants[0].price == 35000
    assert result['verifiedAt'] and result['verifiedBy'] == 'demo'
    with connect_database(path) as conn:
        run = conn.execute('SELECT * FROM ocr_runs WHERE id=?',(run_id,)).fetchone()
        assert run['method'] == method and run['model_version'] == 'fake'
        assert run['prompt_version'] == ('visual-v1' if method=='visual' else 'text-v1')
        assert json.loads(Path(run['raw_response_path']).read_text()) == {'fake':True}
        assert conn.execute('SELECT COUNT(*) FROM menu_versions WHERE id IN (?,?)',(old,version)).fetchone()[0] == 2


def test_failed_ocr_retains_raw_and_old_menu(demo, monkeypatch):
    path, restaurant, old, image = demo
    def fail(*args, capture=None, **kwargs):
        capture['raw_response'] = {'choices':[{'message':{'content':'invalid JSON'}}]}
        raise ValueError('invalid JSON')
    monkeypatch.setattr(menu_router,'extract_menu_visual',fail)
    with pytest.raises(HTTPException) as exc_info:
        run_immediate(menu_router.upload_menu_for_ocr(
            restaurant_id=restaurant,
            method='visual',
            crop=None,
            image=upload_file(image),
        ))
    assert exc_info.value.status_code == 502
    assert menu_router.get_restaurant_menu(restaurant).menu_version_id == old
    with connect_database(path) as conn:
        row = conn.execute("SELECT * FROM ocr_runs WHERE status='failed'").fetchone()
        assert json.loads(Path(row['raw_response_path']).read_text())['choices'][0]['message']['content'] == 'invalid JSON'


def test_text_client_captures_response_before_parsing(monkeypatch):
    for k,v in {'API_URL':'https://example.invalid','API_KEY':'fake','MODEL':'fake'}.items():
        monkeypatch.setenv('FACULTY_AI_'+k,v)
    import httpx
    original = httpx.Client
    raw = {'choices':[{'message':{'content':'invalid JSON'}}]}
    monkeypatch.setattr(ai_client.httpx,'Client',lambda **kwargs: original(transport=httpx.MockTransport(lambda req:httpx.Response(200,json=raw))))
    capture = {}
    with pytest.raises(ValueError):
        ai_client.structure_menu_text('Cơm gà',capture=capture)
    assert capture['raw_response'] == raw


def test_system_tesseract_languages(monkeypatch):
    monkeypatch.setattr(ocr_service,'find_tesseract_command',lambda:'/usr/bin/tesseract')
    monkeypatch.setattr(ocr_service,'find_tessdata_directory',lambda command:None)
    monkeypatch.setattr(ocr_service.subprocess,'run',lambda *args,**kwargs: SimpleNamespace(stdout='List of available languages (2):\neng\nvie\n'))
    assert ocr_service.tesseract_languages_available('vie+eng')
    assert not ocr_service.tesseract_languages_available('fra')
