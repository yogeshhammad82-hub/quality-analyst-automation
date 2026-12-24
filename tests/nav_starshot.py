import json, urllib.request, sys
sys.stdout.reconfigure(encoding='utf-8')
import websocket

targets = json.loads(urllib.request.urlopen('http://127.0.0.1:9222/json/list', timeout=10).read())
blank = [t for t in targets if t.get('type') == 'page' and t.get('url') == 'about:blank']
assert blank, 'no about:blank tab'
ws = websocket.create_connection(blank[0]['webSocketDebuggerUrl'], timeout=10)
ws.settimeout(10)
ws.send(json.dumps({'id': 1, 'method': 'Page.navigate',
                    'params': {'url': 'https://starshot.scilliance.com/?broker=true'}}))
print(ws.recv()[:300])
ws.close()
print('navigated')
