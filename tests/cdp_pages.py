import urllib.request, json, sys, time
sys.stdout.reconfigure(encoding='utf-8')
for i in range(6):
    try:
        d = json.loads(urllib.request.urlopen('http://127.0.0.1:9222/json/list', timeout=10).read())
        print([(t.get('type'), t.get('url', '')[:90]) for t in d if t.get('type') == 'page'])
        break
    except Exception as e:
        print('try', i, 'err', e)
        time.sleep(5)
