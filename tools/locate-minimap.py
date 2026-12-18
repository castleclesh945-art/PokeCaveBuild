#!/usr/bin/env python3
"""Locate a cropped minimap in a reference image for the same floor."""
import argparse
import json

import cv2
import numpy as np


def locate(reference, crop):
    height, width = crop.shape
    if min(height, width) < 16 or any(a > b for a, b in zip(crop.shape, reference.shape)):
        return None

    center_x, center_y = width // 2, height // 2
    mask = np.ones(crop.shape, dtype=np.uint8)
    radius_x, radius_y = max(2, width // 10), max(2, height // 10)
    mask[center_y - radius_y:center_y + radius_y + 1,
         center_x - radius_x:center_x + radius_x + 1] = 0
    visible = mask != 0
    if np.std(crop[visible]) < 8:
        return None

    errors = cv2.matchTemplate(reference, crop, cv2.TM_SQDIFF, mask=mask)
    errors /= np.count_nonzero(visible)
    errors[~np.isfinite(errors)] = np.inf
    np.maximum(errors, 0, out=errors)
    position = np.unravel_index(np.argmin(errors), errors.shape)
    y, x = map(int, position)
    error = float(np.sqrt(errors[position]))
    if error > 12:
        return None

    # A similar match even one pixel away leaves the exact position ambiguous.
    errors[position] = np.inf
    alternative = float(np.sqrt(errors.min()))
    if alternative - error < 2.5:
        return None
    return {"x_px": x + center_x, "y_px": y + center_y, "rmse": round(error, 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", help="Reference map image in PNG or another OpenCV-readable format")
    parser.add_argument("crop", help="Image cropped to the minimap interior")
    parser.add_argument("--zoom", type=float, default=1.0,
                        help="Capture pixels per reference-map pixel (default: 1)")
    args = parser.parse_args()
    if not np.isfinite(args.zoom) or args.zoom <= 0:
        parser.error("Zoom must be positive and finite.")
    reference = cv2.imread(args.reference, cv2.IMREAD_GRAYSCALE)
    crop = cv2.imread(args.crop, cv2.IMREAD_GRAYSCALE)
    if reference is None or crop is None:
        parser.error("Both inputs must be readable images.")
    if args.zoom != 1:
        scaled_shape = np.asarray(crop.shape) / args.zoom
        if (not np.all(np.isfinite(scaled_shape)) or min(scaled_shape) < 15.5
                or np.any(scaled_shape > np.asarray(reference.shape))):
            parser.error("The crop dimensions at this zoom must fit inside the reference.")
        height, width = map(round, scaled_shape)
        crop = cv2.resize(crop, (width, height), interpolation=cv2.INTER_NEAREST_EXACT)
    match = locate(reference, crop)
    print(json.dumps({"match": match}, ensure_ascii=False))
    return 0 if match is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())
