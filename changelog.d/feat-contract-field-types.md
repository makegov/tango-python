### Internal / Infra

- **The shape overlay generator reads the response field types the API contract publishes**: `scripts/generate_shape_overlay.py` types each field from the contract's `field_types` and each expand's list-ness from its `many` before falling back to the observed type map and the field's name, so fields prod has not been observed sending stop being typed by name alone; with today's vendored contract, which publishes no types yet, the generated overlay is unchanged.
