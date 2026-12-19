"""Coordinates are always (latitude, longitude), in decimal degrees."""
from decimal import Decimal, InvalidOperation
from math import asin, cos, radians, sin, sqrt

from django.urls import reverse
from django.utils import timezone


EARTH_RADIUS_KM = 6371


def coordinates(lat, lon):
    try:
        lat, lon = Decimal(str(lat)), Decimal(str(lon))
        if (lat.is_finite() and lon.is_finite() and -90 <= lat <= 90
                and -180 <= lon <= 180):
            return round(lat, 6), round(lon, 6)
    except (InvalidOperation, ValueError, TypeError):
        pass
    raise ValueError('Choose a valid latitude and longitude.')


def point(record):
    try:
        return list(map(float, coordinates(record.latitude, record.longitude)))
    except ValueError:
        return None


def calculate_distance(lat1, lon1, lat2, lon2):
    """Straight-line kilometres on a spherical Earth, rounded to two decimals."""
    lat1, lon1, lat2, lon2 = map(radians, map(float, (lat1, lon1, lat2, lon2)))
    haversine = (
        sin((lat2 - lat1) / 2) ** 2
        + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    )
    # Floating-point error near antipodal points can push the value above 1.
    angle = 2 * asin(sqrt(min(1, max(0, haversine))))
    return round(EARTH_RADIUS_KM * angle, 2)


def location_data(data):
    lat, lon = coordinates(data.get('latitude'), data.get('longitude'))
    source = data.get('source', 'manual')
    if source not in ('gps', 'manual'):
        raise ValueError('Unknown location source.')
    accuracy = None
    if source == 'gps' and data.get('accuracy') not in (None, ''):
        try:
            accuracy = float(data['accuracy'])
        except (ValueError, TypeError, OverflowError):
            raise ValueError('Invalid GPS accuracy.')
        if not 0 <= accuracy <= 40075000:
            raise ValueError('Invalid GPS accuracy.')
    return dict(latitude=lat, longitude=lon, location_source=source,
                location_accuracy_m=accuracy, location_updated_at=timezone.now())


def save_location(user, data):
    for key, value in data.items():
        setattr(user, key, value)
    user.save(update_fields=list(data))


def browsing_location(request):
    temporary = request.session.get('browse_point')
    if temporary:
        if temporary['expires'] > timezone.now().timestamp():
            return temporary
        request.session.pop('browse_point', None)
    user = request.user
    return dict(point=point(user), saved=True, source=user.location_source,
                accuracy=user.location_accuracy_m, updated=user.location_updated_at)


def provider_marker(profile, service, origin):
    pin = point(profile.user)
    profile.distance_km = None
    profile.outside_radius = False
    if not pin:
        return None
    # Use the same public approximation for the map and distance comparisons.
    pin = [round(value, 3) for value in pin]
    if origin:
        profile.distance_km = calculate_distance(*origin, *pin)
        profile.outside_radius = bool(profile.service_radius_km and
                                      profile.distance_km > profile.service_radius_km)
    return {
        'id': profile.user_id,
        'area': profile.service_area or profile.city,
        'point': pin,
        'distance': profile.distance_km,
        'name': profile.user.get_full_name() or profile.user.username,
        'url': reverse('provider_detail', args=[service.pk, profile.user_id]),
    }
