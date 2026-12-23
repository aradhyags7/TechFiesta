"""Fit and apply historical max-absolute scales to Genome fingerprints."""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from math import isfinite

from ..spectra.inputs import _timestamp_key
from ..spectra.pipeline import _validator
from .fingerprint import DescriptorValue, RawFingerprint


@dataclass(frozen=True)
class ReferenceFingerprint:
    fingerprint: RawFingerprint
    available_at: str


@dataclass(frozen=True)
class FingerprintVector:
    """Comparable values with the context needed to interpret their layout."""

    ring_id: str
    snapshot_id: str
    as_of: str
    currency: str
    run_id: str | None
    layout_version: str
    descriptor_version: str
    descriptor_names: tuple[str, ...]
    values: tuple[float | None, ...]

    @property
    def vector(self) -> tuple[float, ...]:
        """Return descriptor values followed by corresponding availability flags."""
        values = tuple(value if value is not None else 0.0 for value in self.values)
        flags = tuple(float(value is not None) for value in self.values)
        return values + flags


@dataclass(frozen=True)
class NormalizedFingerprint:
    raw: RawFingerprint
    descriptor_version: str
    values: tuple[float | None, ...]

    @property
    def comparison_vector(self) -> FingerprintVector:
        raw = self.raw
        return FingerprintVector(
            raw.ring_id, raw.snapshot_id, raw.as_of, raw.currency, raw.run_id,
            raw.descriptor_version, self.descriptor_version,
            tuple(name for name, _ in raw.descriptors), self.values,
        )

    @property
    def vector(self) -> tuple[float, ...]:
        return self.comparison_vector.vector


@dataclass(frozen=True)
class GenomeNormalizer:
    layout_version: str
    currency: str
    fit_cutoff: str
    descriptor_names: tuple[str, ...]
    scales: tuple[float | None, ...]
    reference_ids: tuple[tuple[str, str], ...]

    @property
    def descriptor_version(self) -> str:
        # This digest identifies the scale and layout, not the network itself.
        profile = (
            "maxabs-mask-1", self.layout_version, self.currency, self.fit_cutoff,
            self.descriptor_names, self.scales,
        )
        serialized = json.dumps(profile, separators=(",", ":"), allow_nan=False)
        digest = sha256(serialized.encode("utf-8")).hexdigest()
        return f"{self.layout_version}-maxabs-mask-1-{digest}"

    def transform(self, fingerprint: RawFingerprint) -> NormalizedFingerprint:
        """Apply the frozen scale at a snapshot on or after the fit cutoff."""
        values = _compatible_values(
            fingerprint, self.layout_version, self.currency, self.descriptor_names
        )
        if _utc_key(fingerprint.as_of) < _utc_key(self.fit_cutoff):
            raise ValueError("fingerprint snapshot precedes normalization fit cutoff")
        projected = tuple(
            value / scale if value is not None and scale is not None else None
            for value, scale in zip(values, self.scales, strict=True)
        )
        if any(value is not None and not isfinite(value) for value in projected):
            raise ValueError("normalization produced a non-finite descriptor")
        return NormalizedFingerprint(fingerprint, self.descriptor_version, projected)


def _utc_key(timestamp: str) -> tuple[datetime, str]:
    _validator("common/timestamp").validate({"schema_version": "1.0.0", "value": timestamp})
    return _timestamp_key(timestamp)


def _compatible_values(
    fingerprint: RawFingerprint, version: str, currency: str, names: tuple[str, ...]
) -> tuple[DescriptorValue, ...]:
    if fingerprint.descriptor_version != version:
        raise ValueError("fingerprint descriptor version differs from the normalization layout")
    if fingerprint.currency != currency:
        raise ValueError("fingerprint currency differs from the normalization currency")
    if tuple(name for name, _ in fingerprint.descriptors) != names:
        raise ValueError("fingerprint descriptor order differs from the normalization layout")
    values = tuple(value for _, value in fingerprint.descriptors)
    if any(
        value is not None and (type(value) not in (int, float) or not isfinite(value))
        for value in values
    ):
        raise ValueError("fingerprint descriptors must be finite numbers or missing")
    return values


def fit_normalizer(
    references: Iterable[ReferenceFingerprint], *, fit_cutoff: str
) -> GenomeNormalizer:
    """Fit from earlier snapshots whose evidence was available at the cutoff."""
    cutoff = _utc_key(fit_cutoff)
    samples = tuple(references)
    if not samples:
        raise ValueError("normalization requires at least one historical reference")
    first = samples[0].fingerprint
    names = tuple(name for name, _ in first.descriptors)
    if not names or len(set(names)) != len(names):
        raise ValueError("normalization requires unique descriptor names")

    seen = set()
    maxima: list[float | None] = [None] * len(names)
    for reference in samples:
        fingerprint = reference.fingerprint
        key = fingerprint.ring_id, fingerprint.snapshot_id
        if key in seen:
            raise ValueError(f"duplicate normalization reference: {key}")
        seen.add(key)
        as_of = _utc_key(fingerprint.as_of)
        available = _utc_key(reference.available_at)
        if as_of >= cutoff:
            raise ValueError(f"reference snapshot must precede normalization fit cutoff: {key}")
        if not as_of <= available <= cutoff:
            raise ValueError(f"reference evidence was not available within the fit window: {key}")
        values = _compatible_values(fingerprint, first.descriptor_version, first.currency, names)
        for index, value in enumerate(values):
            if value is not None:
                magnitude = float(abs(value))
                maximum = maxima[index]
                maxima[index] = magnitude if maximum is None else max(maximum, magnitude)

    scales = tuple((maximum or 1.0) if maximum is not None else None for maximum in maxima)
    return GenomeNormalizer(
        first.descriptor_version, first.currency, fit_cutoff, names, scales, tuple(sorted(seen))
    )
