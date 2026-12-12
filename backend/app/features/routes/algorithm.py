"""Deterministic routing utilities."""


def decode_polyline(encoded: str, precision: int = 5) -> list[list[float]]:
    if not isinstance(encoded, str) or not encoded.strip():
        raise ValueError("Encoded polyline must be a non-empty string.")
    if precision <= 0:
        raise ValueError("Precision must be a positive integer.")

    coordinates: list[list[float]] = []
    index = 0
    lat = 0
    lng = 0
    length = len(encoded)
    factor = 10**precision

    while index < length:
        for is_lng in (False, True):
            shift = 0
            result = 0
            while True:
                if index >= length:
                    raise ValueError("Truncated encoded polyline.")
                byte = ord(encoded[index]) - 63
                index += 1
                if byte < 0 or byte > 63:
                    raise ValueError("Invalid character in encoded polyline.")
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break

            delta = ~(result >> 1) if (result & 1) else (result >> 1)
            if is_lng:
                lng += delta
            else:
                lat += delta

        lat_val = round(lat / factor, precision)
        lng_val = round(lng / factor, precision)
        if not (-90.0 <= lat_val <= 90.0 and -180.0 <= lng_val <= 180.0):
            raise ValueError("Decoded coordinates are out of range.")
        coordinates.append([lat_val, lng_val])

    if len(coordinates) < 2:
        raise ValueError("Decoded polyline must contain at least 2 points.")

    return coordinates