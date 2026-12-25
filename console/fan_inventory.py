"""Operator-maintained physical fan mappings. No hardware writes or inference."""


def fan_inventory(config, readings):
    by_id = {f.get('id'): f for f in readings if f.get('id')}
    result = []
    for entry in config.get('fan_inventory', []):
        if not isinstance(entry, dict) or not entry.get('header'):
            continue
        sensor_id = entry.get('sensor_id')
        sensor = by_id.get(sensor_id) if sensor_id and entry.get('sensor_verified') is True else None
        result.append({
            'header': entry['header'],
            'physical_header': entry.get('physical_header'),
            'fan': entry.get('fan'),
            'connector_pins': entry.get('connector_pins'),
            'connection_status': entry.get('connection_status', 'Unverified'),
            'cooling_zone': entry.get('cooling_zone'),
            'zone_status': entry.get('zone_status', 'Unverified'),
            'rpm': sensor.get('rpm') if sensor else None,
            'sensor_id': sensor_id,
            'sensor_verified': entry.get('sensor_verified') is True,
        })
    return result
