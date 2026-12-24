import json, urllib.request, sys
sys.stdout.reconfigure(encoding='utf-8')
import websocket

targets = json.loads(urllib.request.urlopen('http://127.0.0.1:9222/json/list', timeout=10).read())
pages = [t for t in targets if t.get('type') == 'page']
print('pages:', [(t['url'][:80], t.get('title', '')[:40]) for t in pages])
for t in pages:
    ws = websocket.create_connection(t['webSocketDebuggerUrl'], timeout=10)
    ws.settimeout(5)
    try:
        ws.send(json.dumps({'id': 1, 'method': 'Runtime.evaluate', 'params': {
            'expression': 'JSON.stringify({href: location.href, title: document.title, text: (document.body ? document.body.innerText.slice(0, 350) : "")})',
            'returnByValue': True}}))
        r = json.loads(ws.recv())
        v = ((r.get('result') or {}).get('result') or {}).get('value')
        print('\nEVAL =>', (v or '')[:700])
    except Exception as e:
        print('EVAL ERR', e)
    finally:
        ws.close()
