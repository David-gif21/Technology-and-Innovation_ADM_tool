"""Package an approved ADM measurement in a standalone Dynamo graph."""
from pathlib import Path
import json
import math
import uuid


def graph_text(record):
    if record.get('format') != 'adm.sketch-movement' or record.get('format_version') != 1:
        raise ValueError('Choose a movement JSON exported by ADM.')
    distance = float(record['movement_mm'])
    if not math.isfinite(distance) or distance < 0.1:
        raise ValueError('Movement must be a finite distance of at least 0.1 mm.')
    number = format(distance, '.10f').rstrip('0').rstrip('.')
    template = Path(__file__).with_name('ADM template.dyn').read_text(encoding='utf-8')
    graph = json.loads(template.replace('__ADM_DISTANCE__', number))
    graph['Uuid'] = str(uuid.uuid4())
    graph['Name'] = 'ADM - move wall ' + number + ' mm'
    graph['Description'] = 'Approved sketch measurement. Select one wall and confirm the direction before applying.'
    graph['ADMMeasurement'] = record
    graph['View']['Dynamo']['RunType'] = 'Manual'
    return json.dumps(graph, indent=2)
