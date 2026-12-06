import json

km = json.load(open('kickoff_map.json', encoding='utf-8'))
for k, v in km.items():
    print('km.', k, type(v).__name__, (len(v) if isinstance(v, (list, dict)) else v))
