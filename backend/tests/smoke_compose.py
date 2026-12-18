"""Verify a disposable Docker Compose installation over its real HTTP API."""
import http.cookiejar
import json
import secrets
import subprocess
import urllib.error
import urllib.request
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4


base = 'http://127.0.0.1:8000'
email = f'ci-{uuid4().hex}@example.test'
password = secrets.token_urlsafe(24)
# Credentials travel over stdin and stay out of process arguments and logs.
seed = '''import json, sys
from app import create_app
from app.extensions import db, password_hasher
from app.models import User
credentials = json.load(sys.stdin)
with create_app().app_context():
    db.session.add(User(name="CI verification", email=credentials["email"],
        role="admin", password_hash=password_hasher.hash(credentials["password"])))
    db.session.commit()
'''
subprocess.run(['docker', 'compose', 'exec', '-T', 'app', 'python', '-c', seed],
               input=json.dumps({'email': email, 'password': password}), text=True, check=True)
client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
csrf = ''


def request(path, method='GET', payload=None, expected=200):
    global csrf
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(base + path, data=body, method=method,
        headers={'Content-Type': 'application/json', 'X-CSRFToken': csrf})
    try:
        response = client.open(req, timeout=20)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        content = response.read()
        assert response.status == expected, (path, response.status, content.decode())
        if response.headers.get_content_type() != 'application/json':
            return content
        result = json.loads(content)
        csrf = result.get('csrf_token', csrf)
        return result


request('/api/health')
request('/api/auth/session')
request('/api/auth/login', 'POST', {'email': email, 'password': password})
medicine = request('/api/medicines', 'POST', {'name': 'CI Paracetamol', 'strength': '500 mg', 'category': 'Analgesic', 'minimum_stock': 10}, 201)['id']
receipt = {'medicine_id': medicine, 'number': 'CI-1', 'quantity': 20, 'tax_category': 'STANDARD-RATED',
           'purchase_date': date.today().isoformat(),
           'expiry_date': (date.today() + timedelta(days=30)).isoformat(), 'request_key': str(uuid4())}
batch = request('/api/receipts', 'POST', receipt, 201)['id']
assert request('/api/receipts', 'POST', receipt)['replayed']
adjustment = {'batch_id': batch, 'quantity': 500, 'reason': 'CI adjustment',
              'request_key': str(uuid4())}
request('/api/adjustments', 'POST', adjustment, 400)
request('/api/adjustments', 'POST', {**adjustment, 'quantity': 0}, 400)
request('/api/adjustments', 'POST', {**adjustment, 'quantity': -21}, 409)
assert next(row for row in request('/api/batches')['batches'] if row['id'] == batch)['quantity'] == 20
assert request(f'/api/fefo/{medicine}')['batch']['id'] == batch
sale = {'batch_id': batch, 'quantity': 15, 'request_key': str(uuid4())}
request('/api/sales', 'POST', sale, 201)
assert request('/api/sales', 'POST', sale)['replayed']
request('/api/sales', 'POST', {**sale, 'quantity': 6, 'request_key': str(uuid4())}, 409)
stock = next(row for row in request('/api/medicines')['medicines'] if row['id'] == medicine)
assert stock['usable_stock'] == 5 and stock['low_stock']
assert request('/api/dashboard')['sold_today'] >= 15
assert request('/api/movements')['total'] >= 2
assert b'CI Paracetamol' in request('/api/reports?kind=stock&format=csv')
request(f'/api/medicines/{medicine}', 'PUT', {
    'name': 'CI Paracetamol', 'strength': '500 mg', 'category': 'Analgesic',
    'minimum_stock': 10, 'unit_price': '10.00',
})
second = request('/api/medicines', 'POST', {
    'name': 'CI Inventory Item', 'strength': '1 unit', 'category': 'General',
    'minimum_stock': 0, 'unit_price': '20.00',
}, 201)['id']
second_batch = request('/api/receipts', 'POST', {
    **receipt, 'medicine_id': second, 'number': 'CI-2', 'request_key': str(uuid4()),
}, 201)['id']
bill = {
    'request_key': str(uuid4()),
    'items': [
        {'batch_id': batch_id, 'quantity': 1, 'expected_pricing': request(f'/api/fefo/{product}')['pricing']}
        for product, batch_id in ((medicine, batch), (second, second_batch))
    ],
}
saved_bill = request('/api/invoices', 'POST', bill, 201)['invoice']
assert saved_bill['total_pkr'] == '30.00' and len(saved_bill['items']) == 2
assert request('/api/invoices', 'POST', bill)['replayed']
assert request(f"/api/invoices/{saved_bill['number']}")['invoice'] == saved_bill
assert request('/api/invoices?q=CI+Inventory')['invoices'][0]['number'] == saved_bill['number']

# Two independently signed-in counters race for the last unit in shared MySQL.
last_batch = request('/api/receipts', 'POST', {
    **receipt, 'medicine_id': second, 'number': 'LAST-UNIT', 'quantity': 1,
    'request_key': str(uuid4()),
}, 201)['id']
counter_emails = [f'counter-{uuid4().hex}@example.test' for _ in range(2)]
for counter_email in counter_emails:
    request('/api/users', 'POST', {
        'name': 'CI counter', 'email': counter_email, 'password': password, 'role': 'pharmacist',
    }, 201)
ready = Barrier(2, timeout=20)


def counter_sale(counter_email):
    counter = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    with counter.open(base + '/api/auth/session', timeout=15) as response:
        token = json.load(response)['csrf_token']
    login_request = urllib.request.Request(base + '/api/auth/login', method='POST',
        headers={'Content-Type': 'application/json', 'X-CSRFToken': token},
        data=json.dumps({'email': counter_email, 'password': password}).encode())
    with counter.open(login_request, timeout=15) as response:
        token = json.load(response)['csrf_token']
    attempt = urllib.request.Request(base + '/api/sales', method='POST',
        headers={'Content-Type': 'application/json', 'X-CSRFToken': token},
        data=json.dumps({'batch_id': last_batch, 'quantity': 1, 'request_key': str(uuid4())}).encode())
    ready.wait()
    try:
        with counter.open(attempt, timeout=20) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


with ThreadPoolExecutor(max_workers=2) as counters:
    assert sorted(counters.map(counter_sale, counter_emails)) == [201, 409]
request('/api/auth/logout', 'POST', {})
request('/api/medicines', expected=401)
assert b'<div id="root">' in request('/')
print('MySQL/Redis/Gunicorn HTTP workflow passed: login, receipts, FEFO, sales, retry protection, stock alerts, history, CSV, logout and frontend delivery.')
