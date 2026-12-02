"""Image measurements use original-image pixels throughout."""
from pathlib import Path
import sys
import math
import hashlib
from datetime import datetime, timezone
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packages'))
import cv2
import numpy as np


def reference_geometry(points):
    points = np.asarray(points, dtype=float)
    if points.shape != (2, 2) or not np.isfinite(points).all():
        raise ValueError('Choose two valid points on the original centreline.')
    delta = points[1] - points[0]
    length = float(np.linalg.norm(delta))
    if length < 10:
        raise ValueError('Choose points farther apart for a reliable reference.')
    direction = delta / length
    normal = np.array([-direction[1], direction[0]])
    return points, direction, normal, length


def calibrate(points, real_length):
    try:
        real_length = float(real_length)
    except (ValueError, TypeError):
        raise ValueError('Enter the known dimension as a number in millimetres.')
    if not math.isfinite(real_length) or real_length <= 0:
        raise ValueError('The known dimension must be greater than zero.')
    _, _, _, pixels = reference_geometry(points)
    return real_length / pixels


def candidate_from_pixels(pixels, original, method='red colour detection'):
    reference, direction, normal, length = reference_geometry(original)
    points = np.asarray(pixels, dtype=np.float32).reshape(-1, 2)
    if len(points) < 2 or not np.isfinite(points).all():
        raise ValueError('A candidate needs at least two valid points.')
    vx, vy, _, _ = cv2.fitLine(points, cv2.DIST_L2, 0, 0.01, 0.01).reshape(-1)
    alignment = float(np.clip(abs(np.dot([vx, vy], direction)), 0, 1))
    angle = math.degrees(math.acos(alignment))
    if angle > 8:
        raise ValueError('This mark is angled more than 8° from the original wall. Version 1 supports a parallel move.')
    distances = (points - reference[0]) @ normal
    offset = float(np.median(distances))
    target = reference + normal * offset
    span = float(np.ptp(points @ direction))
    return {'offset_px': offset, 'target_points_px': target.tolist(),
            'angle_degrees': angle, 'span_px': span, 'method': method,
            'stroke_spread_px': float(np.percentile(distances, 95) - np.percentile(distances, 5))}


def detect_red(image, original):
    _, direction, normal, length = reference_geometry(original)
    rgb = np.asarray(image.convert('RGB'))
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    # Red crosses the end of the hue range. Keep both ends.
    mask = cv2.inRange(hsv, (0, 95, 65), (12, 255, 255))
    mask |= cv2.inRange(hsv, (168, 95, 65), (179, 255, 255))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    candidates = []
    for label in range(1, count):
        if stats[label, cv2.CC_STAT_AREA] < 30:
            continue
        ys, xs = np.where(labels == label)
        points = np.column_stack((xs, ys))
        if np.ptp(points @ direction) < max(30, length * 0.2):
            continue
        try:
            candidate = candidate_from_pixels(points, original)
        except ValueError:
            continue
        candidates.append(candidate)
    candidates.sort(key=lambda item: item['span_px'], reverse=True)
    return candidates


def build_export(image_path, image, calibration_points, known_mm, original, candidate):
    scale = calibrate(calibration_points, known_mm)
    distance = abs(candidate['offset_px']) * scale
    if distance < 0.1:
        raise ValueError('The proposed movement is effectively zero. Choose another target line.')
    return {
        'format': 'adm.sketch-movement', 'format_version': 1,
        'revision_id': str(uuid.uuid4()),
        'approved_at_utc': datetime.now(timezone.utc).isoformat(),
        'source_image': str(image_path),
        'source_image_sha256': hashlib.sha256(Path(image_path).read_bytes()).hexdigest(),
        'image_width_px': image.width, 'image_height_px': image.height,
        'calibration_points_px': calibration_points, 'known_length_mm': float(known_mm),
        'scale_mm_per_pixel': scale, 'original_points_px': original,
        'interpreted_target_points_px': candidate['target_points_px'],
        'movement_mm': distance, 'signed_image_offset_px': candidate['offset_px'],
        'interpretation_method': candidate['method'],
        'detected_angle_degrees': candidate['angle_degrees'],
        'direction_confirmation_required_in_revit': True,
        'model_applied': False,
        'scope': 'One parallel centreline move. File export only. Requires a compatible Dynamo importer.'
    }

